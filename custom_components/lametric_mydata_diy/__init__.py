"""LaMetric My Data DIY integration."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_WEBHOOK_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant, ServiceCall, State
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CURRENT_TIME,
    CONF_DURATION,
    CONF_ENABLED,
    CONF_ENTITY_ID,
    CONF_FORMAT,
    CONF_FRAME_COUNT,
    CONF_HIDE_WHEN,
    CONF_ICON,
    CONF_PREFIX,
    CONF_SUFFIX,
    DEFAULT_FRAME_COUNT,
    DEFAULT_FRAMES,
    DEFAULT_TIME_ICON,
    DOMAIN,
    FORMAT_CURRENT,
    FORMAT_ENERGY,
    FORMAT_PERCENT,
    FORMAT_POWER,
    FORMAT_TEMPERATURE,
    FORMAT_TIME,
    FORMAT_VOLTAGE,
    HIDE_WHEN_EMPTY,
    HIDE_WHEN_NEVER,
    HIDE_WHEN_ZERO,
    HIDE_WHEN_ZERO_OR_EMPTY,
    MAX_FRAME_COUNT,
    NUMBER_FORMATS,
    SERVICE_REFRESH,
    frame_key,
)
from .util import (
    format_compact_number,
    format_energy,
    format_power,
    normalize_current,
    normalize_energy_to_wh,
    normalize_power_to_w,
    normalize_temperature,
    normalize_voltage,
    parse_float,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


Unsub = Callable[[], None]
DATA_WRITERS = "writers"


def _is_empty_state(raw: str | None) -> bool:
    """Return whether the raw state should be treated as empty."""
    normalized = str(raw or "").strip().lower()
    return normalized in {"", "unknown", "unavailable", "none", "null"}


def _is_zero_state(raw: str | None) -> bool:
    """Return whether the raw state is a numeric zero."""
    value = parse_float(raw, None)
    return value is not None and abs(value) < 1e-9


def _format_value(state: State | None, value_format: str) -> str:
    raw = state.state if state else None

    if value_format == FORMAT_TIME:
        return dt_util.now().strftime("%H:%M")

    if value_format in NUMBER_FORMATS:
        number = parse_float(raw, None)
        if number is None:
            return "--"
        return f"{number:z.{NUMBER_FORMATS[value_format]}f}"

    if value_format == FORMAT_POWER:
        unit = state.attributes.get("unit_of_measurement") if state else None
        watts = normalize_power_to_w(raw, unit)
        return format_power(watts) if watts is not None else "--"

    if value_format == FORMAT_PERCENT:
        percent = parse_float(raw, None)
        if percent is None:
            return "--"
        return f"{round(percent):.0f}%"

    if value_format == FORMAT_ENERGY:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        energy_wh = normalize_energy_to_wh(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if energy_wh is None:
            return "--"
        return format_energy(energy_wh)

    if value_format == FORMAT_TEMPERATURE:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = normalize_temperature(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return "--"
        value, unit = normalized
        return format_compact_number(value, unit)

    if value_format == FORMAT_VOLTAGE:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = normalize_voltage(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return "--"
        value, unit = normalized
        return format_compact_number(value, unit)

    if value_format == FORMAT_CURRENT:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = normalize_current(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return "--"
        value, unit = normalized
        return format_compact_number(value, unit)

    if raw in (None, "", "unknown", "unavailable"):
        return "--"

    return str(raw)


def _apply_affixes(value: str, prefix: str, suffix: str) -> str:
    """Apply optional prefix and suffix to a formatted value."""
    return f"{prefix}{value}{suffix}"


def _should_hide_frame(state: State | None, frame: dict[str, Any]) -> bool:
    """Return whether a frame should be omitted from the payload."""
    if _frame_uses_current_time(frame):
        return False

    hide_when = frame[CONF_HIDE_WHEN]
    if hide_when == HIDE_WHEN_NEVER:
        return False

    raw = state.state if state else None
    is_empty = _is_empty_state(raw)
    is_zero = _is_zero_state(raw)

    if hide_when == HIDE_WHEN_ZERO:
        return is_zero
    if hide_when == HIDE_WHEN_EMPTY:
        return is_empty
    if hide_when == HIDE_WHEN_ZERO_OR_EMPTY:
        return is_zero or is_empty

    return False


def _entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return merged entry config from data and options."""
    config = dict(entry.data)
    config.update(entry.options)
    return config


def _domain_data(hass: HomeAssistant) -> dict[str, Any]:
    """Return integration runtime storage."""
    return hass.data.setdefault(
        DOMAIN,
        {
            DATA_WRITERS: {},
        },
    )


def _commit_lock(hass: HomeAssistant) -> asyncio.Lock:
    """Serialize entry changes with setup and teardown."""
    return _domain_data(hass).setdefault("commit_lock", asyncio.Lock())


def _writers(hass: HomeAssistant) -> dict[str, LaMetricFeedWriter]:
    """Return all active writers."""
    return _domain_data(hass)[DATA_WRITERS]


def _frame_config(config: dict[str, Any], index: int) -> dict[str, Any]:
    """Extract one frame config from flattened config-entry data."""
    defaults = DEFAULT_FRAMES[index - 1]
    return {
        CONF_ENABLED: bool(
            config.get(frame_key(index, CONF_ENABLED), defaults[CONF_ENABLED])
        ),
        CONF_CURRENT_TIME: bool(
            config.get(frame_key(index, CONF_CURRENT_TIME), defaults[CONF_CURRENT_TIME])
        ),
        CONF_ENTITY_ID: config.get(
            frame_key(index, CONF_ENTITY_ID), defaults[CONF_ENTITY_ID]
        ),
        CONF_ICON: int(config.get(frame_key(index, CONF_ICON), defaults[CONF_ICON])),
        CONF_DURATION: int(
            config.get(frame_key(index, CONF_DURATION), defaults[CONF_DURATION])
        ),
        CONF_FORMAT: config.get(frame_key(index, CONF_FORMAT), defaults[CONF_FORMAT]),
        CONF_HIDE_WHEN: config.get(
            frame_key(index, CONF_HIDE_WHEN), defaults[CONF_HIDE_WHEN]
        ),
        CONF_PREFIX: str(
            config.get(frame_key(index, CONF_PREFIX), defaults[CONF_PREFIX])
        ),
        CONF_SUFFIX: str(
            config.get(frame_key(index, CONF_SUFFIX), defaults[CONF_SUFFIX])
        ),
    }


def _frame_uses_current_time(frame: dict[str, Any]) -> bool:
    """Return whether a frame should render the current time."""
    return bool(frame[CONF_CURRENT_TIME] or frame[CONF_FORMAT] == FORMAT_TIME)


def render_frame(hass: HomeAssistant, frame: dict[str, Any]) -> dict[str, Any] | None:
    """Render a single visible frame for both the feed and editor."""
    if not frame[CONF_ENABLED]:
        return None
    clock = _frame_uses_current_time(frame)
    state = None
    if not clock:
        if not frame[CONF_ENTITY_ID]:
            return None
        state = hass.states.get(frame[CONF_ENTITY_ID])
        if _should_hide_frame(state, frame):
            return None
    value = _format_value(state, FORMAT_TIME if clock else frame[CONF_FORMAT])
    result = {
        "text": _apply_affixes(value, frame[CONF_PREFIX], frame[CONF_SUFFIX]),
        "duration": frame[CONF_DURATION],
    }
    icon = frame[CONF_ICON] or (DEFAULT_TIME_ICON if clock else 0)
    if icon > 0:
        result["icon"] = icon
    return result


def render_payload(hass: HomeAssistant, config: dict[str, Any]) -> dict[str, Any]:
    """Build the public feed without editor metadata."""
    count = max(
        1, min(MAX_FRAME_COUNT, int(config.get(CONF_FRAME_COUNT, DEFAULT_FRAME_COUNT)))
    )
    return {
        "frames": [
            result
            for idx in range(1, count + 1)
            if (result := render_frame(hass, _frame_config(config, idx))) is not None
        ]
    }


class LaMetricFeedWriter:
    """Manage feed generation for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the writer."""
        self.hass = hass
        self.entry = entry
        self._unsubs: list[Unsub] = []
        self._delayed_unsub: Unsub | None = None
        self._started_unsub: Unsub | None = None
        self.last_source_change: str | None = None
        self.last_publication: str | None = None
        self.last_http_request: str | None = None

        self.visible_frames = 0
        self._lock = asyncio.Lock()
        self._stopped = False
        self._last_payload: dict[str, Any] | None = None

    @property
    def publication_lock(self) -> asyncio.Lock:
        """Keep the snapshot consistent during an options commit."""
        return self._lock

    @property
    def config(self) -> dict[str, Any]:
        """Return merged config."""
        return _entry_config(self.entry)

    async def async_handle(
        self, hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> web.Response:
        """Return the snapshot only through the local webhook."""
        self.last_http_request = dt_util.utcnow().isoformat()
        return web.json_response(
            await self.async_get_payload(), headers={"Cache-Control": "no-store"}
        )

    @property
    def frame_count(self) -> int:
        """Return the number of configured frames to render."""
        return max(
            1,
            min(
                MAX_FRAME_COUNT,
                int(self.config.get(CONF_FRAME_COUNT, DEFAULT_FRAME_COUNT)),
            ),
        )

    @property
    def tracked_entities(self) -> list[str]:
        """Return all entity IDs used by the feed."""
        entities: list[str] = []
        for idx in range(1, self.frame_count + 1):
            frame = _frame_config(self.config, idx)
            if not frame[CONF_ENABLED]:
                continue
            if _frame_uses_current_time(frame):
                continue
            entity_id = frame[CONF_ENTITY_ID]
            if entity_id and entity_id not in entities:
                entities.append(entity_id)
        return entities

    @property
    def has_time_frames(self) -> bool:
        """Return whether any active frame renders the current time."""
        for idx in range(1, self.frame_count + 1):
            frame = _frame_config(self.config, idx)
            if frame[CONF_ENABLED] and _frame_uses_current_time(frame):
                return True
        return False

    async def async_start(self) -> None:
        """Start tracking entity changes."""
        if self.tracked_entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass,
                    self.tracked_entities,
                    self._handle_state_change,
                )
            )
        if self.has_time_frames:
            self._unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._handle_time_tick,
                    second=0,
                )
            )
        self._started_unsub = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STARTED,
            self._handle_started,
        )
        await self.async_refresh()

    async def async_stop(self) -> None:
        """Stop listeners."""
        self._stopped = True
        if self._delayed_unsub:
            self._delayed_unsub()
            self._delayed_unsub = None
        if self._started_unsub:
            self._started_unsub()
            self._started_unsub = None
        while self._unsubs:
            self._unsubs.pop()()

    async def async_refresh(self, *, force: bool = False) -> None:
        """Update the in-memory snapshot when the rendered frames change."""
        async with self._lock:
            if self._stopped:
                return
            payload = render_payload(self.hass, self.config)
            if not force and payload == self._last_payload:
                return
            self.last_publication = dt_util.utcnow().isoformat()
            self.visible_frames = len(payload["frames"])
            self._last_payload = payload

    async def async_get_payload(self) -> dict[str, Any]:
        """Return the latest payload, rendering it on demand if needed."""
        if self._last_payload is None:
            await self.async_refresh()
        if self._last_payload is None:
            raise RuntimeError("payload not available")
        return self._last_payload

    async def _handle_state_change(self, event: Event) -> None:
        """Update feed when a tracked entity changes."""
        self.last_source_change = event.time_fired.isoformat()
        await self.async_refresh()

    async def _handle_time_tick(self, now: Any) -> None:
        """Refresh time-based frames once per minute."""
        del now
        await self.async_refresh()

    async def _handle_started(self, event: Event) -> None:
        """Delay first write slightly after startup."""
        del event
        self._started_unsub = None

        async def _delayed_write(_now: Any) -> None:
            self._delayed_unsub = None
            await self.async_refresh()

        self._delayed_unsub = async_call_later(self.hass, 15, _delayed_write)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Expose the editor when HA has a frontend."""

    if "frontend" in hass.config.components:
        from .panel import async_register

        await async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up LaMetric My Data DIY from a config entry."""
    if DOMAIN + "/gallery" in hass.data:
        from .panel import async_show_panel

        await async_show_panel(hass)
    async with _commit_lock(hass):
        writer = LaMetricFeedWriter(hass, entry)
        webhook_id = entry.data[CONF_WEBHOOK_ID]
        webhook.async_register(
            hass,
            DOMAIN,
            entry.title,
            webhook_id,
            writer.async_handle,
            allowed_methods=["GET"],
            local_only=True,
        )
        entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))
        try:
            await writer.async_start()
        except (Exception, asyncio.CancelledError):
            await writer.async_stop()
            raise
        _writers(hass)[entry.entry_id] = writer
        entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH):

        async def _handle_refresh(call: ServiceCall) -> None:
            entry_id = call.data.get("entry_id")
            writers = _writers(hass)
            if entry_id:
                writer = writers.get(entry_id)
                if writer is not None:
                    await writer.async_refresh(force=True)
                return
            for item in list(writers.values()):
                await item.async_refresh(force=True)

        hass.services.async_register(DOMAIN, SERVICE_REFRESH, _handle_refresh)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    async with _commit_lock(hass):
        writer = _writers(hass)[entry.entry_id]
        await writer.async_stop()
        _writers(hass).pop(entry.entry_id)

    if not _writers(hass) and hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        hass.services.async_remove(DOMAIN, SERVICE_REFRESH)

    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clear the migration notice and remove the last sidebar link."""
    ir.async_delete_issue(hass, DOMAIN, f"legacy_feed_{entry.entry_id}")
    if DOMAIN + "/gallery" in hass.data and not any(
        e.entry_id != entry.entry_id for e in hass.config_entries.async_entries(DOMAIN)
    ):
        from homeassistant.components import frontend

        frontend.async_remove_panel(hass, "lametric-displays", warn_if_unknown=False)


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries to the current data shape."""
    if entry.version > 1:
        return False

    data = dict(entry.data)
    options = dict(entry.options)
    legacy_http = options.get("delivery_mode", data.get("delivery_mode")) == "http"
    for settings in (data, options):
        settings.pop("delivery_mode", None)
        settings.pop("http_slug", None)
        settings.pop("display_origin", None)
    old_paths = {settings.pop("output_path", None) for settings in (data, options)}
    options.pop(CONF_WEBHOOK_ID, None)
    if not data.get(CONF_WEBHOOK_ID):
        data[CONF_WEBHOOK_ID] = webhook.async_generate_id()
        paths = sorted(path for path in old_paths if path)
        if not paths and not legacy_http:
            paths = ["www/lametric/my_data_diy.json"]
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"legacy_feed_{entry.entry_id}",
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="legacy_http" if legacy_http else "legacy_feed",
            translation_placeholders={"name": entry.title, "paths": ", ".join(paths)},
        )
    data.setdefault(CONF_FRAME_COUNT, DEFAULT_FRAME_COUNT)
    for idx, defaults in enumerate(DEFAULT_FRAMES, start=1):
        for key, default in defaults.items():
            data.setdefault(frame_key(idx, key), default)
    hass.config_entries.async_update_entry(
        entry, data=data, options=options, version=1, minor_version=5
    )
    return True

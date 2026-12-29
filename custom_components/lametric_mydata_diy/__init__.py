"""LaMetric My Data DIY integration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_WEBHOOK_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant, ServiceCall, State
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
    SERVICE_REFRESH,
    frame_key,
)

Unsub = Callable[[], None]


def _parse_float(raw: str | None, default: float | None = 0.0) -> float | None:
    try:
        return float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return default


def _normalize_energy_to_wh(raw: str | None, unit: Any) -> float | None:
    """Convert a supported energy value to Wh."""
    factors = {
        "wh": 1,
        "kwh": 1_000,
        "mwh": 1_000_000,
        "gwh": 1_000_000_000,
    }
    normalized_unit = str(unit or "").strip().lower().replace(" ", "")
    factor = factors.get(normalized_unit)
    if factor is None:
        return None

    value = _parse_float(raw, None)
    if value is None:
        return None

    return value * factor


def _normalize_temperature(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported temperature value to a display tuple."""
    normalized_unit = str(unit or "").strip().lower().replace(" ", "")
    display_unit = {
        "°c": "°C",
        "c": "°C",
        "°f": "°F",
        "f": "°F",
    }.get(normalized_unit)
    if display_unit is None:
        return None

    value = _parse_float(raw, None)
    if value is None:
        return None

    return value, display_unit


def _normalize_voltage(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported voltage value to volts."""
    normalized_unit = str(unit or "").strip().lower().replace(" ", "")
    factor = {
        "v": 1,
        "mv": 0.001,
    }.get(normalized_unit)
    if factor is None:
        return None

    value = _parse_float(raw, None)
    if value is None:
        return None

    return value * factor, "V"


def _normalize_current(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported current value to amps."""
    normalized_unit = str(unit or "").strip().lower().replace(" ", "")
    factor = {
        "a": 1,
        "ma": 0.001,
    }.get(normalized_unit)
    if factor is None:
        return None

    value = _parse_float(raw, None)
    if value is None:
        return None

    return value * factor, "A"


def _format_energy(energy_wh: float) -> str:
    """Format an energy value using compact units."""
    magnitude = abs(energy_wh)
    if magnitude >= 1_000_000_000:
        return f"{energy_wh / 1_000_000_000:.1f}GWh"
    if magnitude >= 1_000_000:
        return f"{energy_wh / 1_000_000:.1f}MWh"
    if magnitude >= 1_000:
        return f"{energy_wh / 1_000:.1f}kWh"
    return f"{round(energy_wh):.0f}Wh"


def _format_compact_number(value: float, unit: str) -> str:
    """Format a unit-bearing value with at most one decimal place."""
    rounded = round(value, 1)
    if rounded.is_integer():
        return f"{int(rounded)}{unit}"
    return f"{rounded:.1f}{unit}"


def _is_empty_state(raw: str | None) -> bool:
    """Return whether the raw state should be treated as empty."""
    normalized = str(raw or "").strip().lower()
    return normalized in {"", "unknown", "unavailable", "none", "null"}


def _is_zero_state(raw: str | None) -> bool:
    """Return whether the raw state is a numeric zero."""
    value = _parse_float(raw, None)
    return value is not None and abs(value) < 1e-9


def _format_value(state: State | None, value_format: str) -> str:
    raw = state.state if state else None

    if value_format == FORMAT_TIME:
        return dt_util.now().strftime("%H:%M")

    if value_format == FORMAT_POWER:
        watts = _parse_float(raw, 0.0)
        if watts >= 1000:
            return f"{watts / 1000:.1f}kW"
        return f"{round(watts):.0f}W"

    if value_format == FORMAT_PERCENT:
        percent = _parse_float(raw, -1.0)
        if percent < 0:
            return "--%"
        return f"{round(percent):.0f}%"

    if value_format == FORMAT_ENERGY:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        energy_wh = _normalize_energy_to_wh(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if energy_wh is None:
            return str(raw)
        return _format_energy(energy_wh)

    if value_format == FORMAT_TEMPERATURE:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = _normalize_temperature(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return str(raw)
        value, unit = normalized
        return _format_compact_number(value, unit)

    if value_format == FORMAT_VOLTAGE:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = _normalize_voltage(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return str(raw)
        value, unit = normalized
        return _format_compact_number(value, unit)

    if value_format == FORMAT_CURRENT:
        if raw in (None, "", "unknown", "unavailable"):
            return "--"
        normalized = _normalize_current(
            raw,
            state.attributes.get("unit_of_measurement") if state else None,
        )
        if normalized is None:
            return str(raw)
        value, unit = normalized
        return _format_compact_number(value, unit)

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


class LaMetricFeed:
    """Manage feed generation for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the in-memory feed."""
        self.hass = hass
        self.entry = entry
        self.payload: dict[str, list[dict[str, Any]]] = {"frames": []}
        self._unsubs: list[Unsub] = []
        self._delayed_unsub: Unsub | None = None
        self._started_unsub: Unsub | None = None

    @property
    def config(self) -> dict[str, Any]:
        """Return merged config."""
        return _entry_config(self.entry)

    async def async_handle(
        self, hass: HomeAssistant, webhook_id: str, request: web.Request
    ) -> web.Response:
        """Serve the most recent snapshot only through the registered local webhook."""
        return web.json_response(self.payload, headers={"Cache-Control": "no-store"})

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
        if self._delayed_unsub:
            self._delayed_unsub()
            self._delayed_unsub = None
        if self._started_unsub:
            self._started_unsub()
            self._started_unsub = None
        while self._unsubs:
            self._unsubs.pop()()

    async def async_refresh(self) -> None:
        """Refresh the snapshot without touching the filesystem."""
        payload = {"frames": []}
        for idx in range(1, self.frame_count + 1):
            frame = _frame_config(self.config, idx)
            if not frame[CONF_ENABLED]:
                continue
            if not _frame_uses_current_time(frame) and not frame[CONF_ENTITY_ID]:
                continue
            state = None
            value_format = frame[CONF_FORMAT]
            if not _frame_uses_current_time(frame):
                state = self.hass.states.get(frame[CONF_ENTITY_ID])
                if _should_hide_frame(state, frame):
                    continue
            else:
                value_format = FORMAT_TIME

            value = _format_value(state, value_format)
            payload_frame = {
                "text": _apply_affixes(value, frame[CONF_PREFIX], frame[CONF_SUFFIX]),
                "duration": frame[CONF_DURATION],
            }
            if _frame_uses_current_time(frame) and frame[CONF_ICON] == 0:
                payload_frame["icon"] = DEFAULT_TIME_ICON
            elif frame[CONF_ICON] > 0:
                payload_frame["icon"] = frame[CONF_ICON]
            payload["frames"].append(payload_frame)

        self.payload = payload

    async def _handle_state_change(self, event: Event) -> None:
        """Update feed when a tracked entity changes."""
        await self.async_refresh()

    async def _handle_time_tick(self, now: Any) -> None:
        """Refresh time-based frames once per minute."""
        del now
        await self.async_refresh()

    async def _handle_started(self, event: Event) -> None:
        """Refresh once more after startup."""
        del event
        self._started_unsub = None

        async def _delayed_refresh(_now: Any) -> None:
            self._delayed_unsub = None
            await self.async_refresh()

        self._delayed_unsub = async_call_later(self.hass, 15, _delayed_refresh)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up LaMetric My Data DIY from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    feed = LaMetricFeed(hass, entry)
    webhook_id = entry.data[CONF_WEBHOOK_ID]
    webhook.async_register(
        hass,
        DOMAIN,
        entry.title,
        webhook_id,
        feed.async_handle,
        allowed_methods=["GET"],
        local_only=True,
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))
    try:
        await feed.async_start()
    except BaseException:
        await feed.async_stop()
        raise
    hass.data[DOMAIN][entry.entry_id] = feed

    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH):

        async def _handle_refresh(call: ServiceCall) -> None:
            entry_id = call.data.get("entry_id")
            feeds: dict[str, LaMetricFeed] = hass.data[DOMAIN]
            if entry_id:
                feed = feeds.get(entry_id)
                if feed is not None:
                    await feed.async_refresh()
                return
            for item in feeds.values():
                await item.async_refresh()

        hass.services.async_register(DOMAIN, SERVICE_REFRESH, _handle_refresh)

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    feed: LaMetricFeed = hass.data[DOMAIN].pop(entry.entry_id)
    await feed.async_stop()

    if not hass.data[DOMAIN] and hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        hass.services.async_remove(DOMAIN, SERVICE_REFRESH)

    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries to the current data shape."""
    if entry.version > 1:
        return False

    data = dict(entry.data)
    options = dict(entry.options)
    # Before 0.4 the output path could be overridden in options.
    old_paths = {settings.pop("output_path", None) for settings in (data, options)}
    options.pop(CONF_WEBHOOK_ID, None)
    if not data.get(CONF_WEBHOOK_ID):
        data[CONF_WEBHOOK_ID] = webhook.async_generate_id()
        paths = sorted(path for path in old_paths if path) or [
            "www/lametric/my_data_diy.json"
        ]
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"legacy_feed_{entry.entry_id}",
            is_fixable=False,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="legacy_feed",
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

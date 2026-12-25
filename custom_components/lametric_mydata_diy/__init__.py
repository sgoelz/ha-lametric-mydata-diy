"""LaMetric My Data DIY integration."""

from __future__ import annotations

import asyncio
import errno
import json
import logging
import os
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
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
    CONF_DELIVERY_MODE,
    CONF_DURATION,
    CONF_ENABLED,
    CONF_ENTITY_ID,
    CONF_FORMAT,
    CONF_FRAME_COUNT,
    CONF_HIDE_WHEN,
    CONF_HTTP_SLUG,
    CONF_ICON,
    CONF_OUTPUT_PATH,
    CONF_PREFIX,
    CONF_SUFFIX,
    DEFAULT_DELIVERY_MODE,
    DEFAULT_FRAME_COUNT,
    DEFAULT_FRAMES,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_TIME_ICON,
    DELIVERY_MODE_FILE,
    DELIVERY_MODE_HTTP,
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
    HTTP_VIEW_BASE,
    MAX_FRAME_COUNT,
    NUMBER_FORMATS,
    SERVICE_REFRESH,
    frame_key,
)
from .util import (
    default_http_slug,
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

_LOGGER = logging.getLogger(__name__)
Unsub = Callable[[], None]
DATA_WRITERS = "writers"
DATA_HTTP_VIEW_REGISTERED = "http_view_registered"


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
            DATA_HTTP_VIEW_REGISTERED: False,
        },
    )


def _commit_lock(hass: HomeAssistant) -> asyncio.Lock:
    """Serialize entry changes with setup and teardown, including first write."""
    return _domain_data(hass).setdefault("commit_lock", asyncio.Lock())


def _writers(hass: HomeAssistant) -> dict[str, LaMetricFeedWriter]:
    """Return all active writers."""
    return _domain_data(hass)[DATA_WRITERS]


def _http_slug_from_config(config: dict[str, Any], fallback_entry_id: str) -> str:
    """Return the configured HTTP slug or a generated fallback."""
    return default_http_slug(
        config.get(CONF_HTTP_SLUG) or config.get("title") or fallback_entry_id,
        fallback_entry_id,
    )


def _unique_http_slug(
    hass: HomeAssistant,
    preferred_slug: str,
    exclude_entry_id: str | None = None,
) -> str:
    """Return a unique HTTP slug across config entries."""
    used_slugs: set[str] = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id == exclude_entry_id:
            continue
        config = _entry_config(entry)
        used_slugs.add(_http_slug_from_config(config, entry.entry_id))

    if preferred_slug not in used_slugs:
        return preferred_slug

    index = 2
    while f"{preferred_slug}-{index}" in used_slugs:
        index += 1
    return f"{preferred_slug}-{index}"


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


def _write_payload(
    target: Path, payload: dict[str, Any], *, exclusive: bool = False
) -> None:
    """Write payload atomically."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_name(f"{target.name}.{uuid4().hex}.tmp")
    try:
        temp_path.write_text(
            json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8"
        )
        if exclusive:
            # Atomically claim a new name without ever replacing an existing file.
            try:
                os.link(temp_path, target)
            except OSError as err:
                if err.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
                    raise
                # Mounts without hard links still support exclusive creation.
                with target.open("x", encoding="utf-8") as file:
                    file.write(temp_path.read_text(encoding="utf-8"))
        else:
            temp_path.replace(target)
    finally:
        temp_path.unlink(missing_ok=True)


def _resolve_output_path(hass: HomeAssistant, raw_path: Any) -> Path:
    """Resolve an output path and keep writes confined to /config/www."""
    relative = str(raw_path or DEFAULT_OUTPUT_PATH).strip().lstrip("/")
    normalized = PurePosixPath(relative)
    if not normalized.parts or normalized.parts[0] != "www":
        raise ValueError("output path must stay inside /config/www")
    if ".." in normalized.parts:
        raise ValueError("output path must stay inside /config/www")
    if normalized.suffix != ".json":
        raise ValueError("output path must end with .json")

    base_path = Path(hass.config.path("www")).resolve()
    target_path = Path(hass.config.path(normalized.as_posix())).resolve(strict=False)
    if target_path != base_path and base_path not in target_path.parents:
        raise ValueError("output path resolved outside /config/www")

    return target_path


def _checked_target(hass: HomeAssistant, raw_path: str, others: list[str]) -> Path:
    """Check resolved paths in the executor, including aliases under www."""
    target = _resolve_output_path(hass, raw_path)
    for other in others:
        try:
            candidate = _resolve_output_path(hass, other)
        except ValueError:
            continue
        if target == candidate:
            raise ValueError("output_path_not_unique")
    return target


async def async_checked_target(
    hass: HomeAssistant, raw_path: str, exclude: str | None = None
) -> Path:
    """Snapshot other file feeds before dispatching filesystem operations."""
    paths = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id == exclude:
            continue
        config = _entry_config(entry)
        if config.get(CONF_DELIVERY_MODE, DEFAULT_DELIVERY_MODE) == DELIVERY_MODE_FILE:
            paths.append(config.get(CONF_OUTPUT_PATH, DEFAULT_OUTPUT_PATH))
    return await hass.async_add_executor_job(_checked_target, hass, raw_path, paths)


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
        self.last_error: str | None = None
        self.visible_frames = 0
        self._lock = asyncio.Lock()
        self._stopped = False
        self._last_payload: dict[str, Any] | None = None

    @property
    def publication_lock(self) -> asyncio.Lock:
        """Drain in-flight writes before an options commit changes delivery."""
        return self._lock

    @property
    def config(self) -> dict[str, Any]:
        """Return merged config."""
        return _entry_config(self.entry)

    @property
    def delivery_mode(self) -> str:
        """Return the configured payload delivery mode."""
        return str(self.config.get(CONF_DELIVERY_MODE, DEFAULT_DELIVERY_MODE))

    @property
    def http_path(self) -> str:
        """Return the direct HTTP endpoint path for this feed."""
        return f"{HTTP_VIEW_BASE}/{self.http_slug}"

    @property
    def http_slug(self) -> str:
        """Return the configured HTTP slug for this feed."""
        return _http_slug_from_config(self.config, self.entry.entry_id)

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
        await self.async_write_payload()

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
        async with self._lock:
            if self.last_error:
                ir.async_delete_issue(self.hass, DOMAIN, self.entry.entry_id)

    async def async_write_payload(self, *, force: bool = False) -> None:
        """Serialize publication and cache only successfully delivered frames."""
        async with self._lock:
            if self._stopped:
                return
            payload = render_payload(self.hass, self.config)
            if not force and payload == self._last_payload:
                return
            if self.delivery_mode == DELIVERY_MODE_FILE:
                try:
                    path = await async_checked_target(
                        self.hass,
                        self.config.get(CONF_OUTPUT_PATH, DEFAULT_OUTPUT_PATH),
                        self.entry.entry_id,
                    )
                    await self.hass.async_add_executor_job(
                        _write_payload, path, payload
                    )
                except (OSError, ValueError, RuntimeError) as err:
                    self._last_payload = None
                    error = (
                        "target_conflict"
                        if str(err) == "output_path_not_unique"
                        else "write_failed"
                    )
                    if self.last_error != error:
                        self.last_error = error
                        _LOGGER.error(
                            "Cannot publish feed %s: %s", self.entry.entry_id, err
                        )
                        ir.async_create_issue(
                            self.hass,
                            DOMAIN,
                            self.entry.entry_id,
                            is_fixable=False,
                            severity=ir.IssueSeverity.ERROR,
                            translation_key=error,
                            translation_placeholders={"feed": self.entry.title},
                        )
                    return
            if self.last_error:
                ir.async_delete_issue(self.hass, DOMAIN, self.entry.entry_id)
                self.last_error = None
            self.last_publication = dt_util.utcnow().isoformat()
            self.visible_frames = len(payload["frames"])
            self._last_payload = payload

    async def async_get_payload(self) -> dict[str, Any]:
        """Return the latest payload, rendering it on demand if needed."""
        if self._last_payload is None:
            await self.async_write_payload()
        if self._last_payload is None:
            raise RuntimeError("payload not available")
        return self._last_payload

    async def _handle_state_change(self, event: Event) -> None:
        """Update feed when a tracked entity changes."""
        self.last_source_change = event.time_fired.isoformat()
        await self.async_write_payload()

    async def _handle_time_tick(self, now: Any) -> None:
        """Refresh time-based frames once per minute."""
        del now
        await self.async_write_payload()

    async def _handle_started(self, event: Event) -> None:
        """Delay first write slightly after startup."""
        del event
        self._started_unsub = None

        async def _delayed_write(_now: Any) -> None:
            self._delayed_unsub = None
            await self.async_write_payload()

        self._delayed_unsub = async_call_later(self.hass, 15, _delayed_write)


def _find_http_writer(hass: HomeAssistant, slug: str) -> LaMetricFeedWriter | None:
    """Return the HTTP-mode writer for a slug or legacy entry ID path."""
    for writer in _writers(hass).values():
        if writer.delivery_mode != DELIVERY_MODE_HTTP:
            continue
        if slug in {writer.http_slug, writer.entry.entry_id}:
            return writer
    return None


class LaMetricMyDataDIYFeedView(HomeAssistantView):
    """Serve a LaMetric feed directly over HTTP."""

    url = f"{HTTP_VIEW_BASE}/{{slug}}"
    name = f"api:{DOMAIN}:feed"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the HTTP view."""
        self.hass = hass

    async def get(self, request: web.Request, slug: str | None = None) -> web.Response:
        """Return the current payload for one HTTP-mode feed."""
        del request
        slug = slug or ""
        writer = _find_http_writer(self.hass, slug)
        if writer is None:
            raise web.HTTPNotFound()

        try:
            payload = await writer.async_get_payload()
        except RuntimeError as err:
            raise web.HTTPServiceUnavailable(text=str(err)) from err

        response = web.json_response(payload, headers={"Cache-Control": "no-store"})
        writer.last_http_request = dt_util.utcnow().isoformat()
        return response


def _ensure_http_view_registered(hass: HomeAssistant) -> None:
    """Register the direct feed HTTP view once per runtime."""
    data = _domain_data(hass)
    if data[DATA_HTTP_VIEW_REGISTERED]:
        return
    hass.http.register_view(LaMetricMyDataDIYFeedView(hass))
    data[DATA_HTTP_VIEW_REGISTERED] = True


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Expose the editor when HA has a frontend."""
    _ensure_http_view_registered(hass)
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
                    await writer.async_write_payload(force=True)
                return
            for item in list(writers.values()):
                await item.async_write_payload(force=True)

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
    """Remove only the sidebar link when the last sequence is deleted."""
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
    updated = False

    if CONF_DELIVERY_MODE not in data:
        data[CONF_DELIVERY_MODE] = DEFAULT_DELIVERY_MODE
        updated = True

    if CONF_FRAME_COUNT not in data:
        data[CONF_FRAME_COUNT] = DEFAULT_FRAME_COUNT
        updated = True

    for idx, defaults in enumerate(DEFAULT_FRAMES, start=1):
        for key, default in defaults.items():
            flat_key = frame_key(idx, key)
            if flat_key not in data:
                data[flat_key] = default
                updated = True

    if CONF_HTTP_SLUG not in data and CONF_HTTP_SLUG not in options:
        data[CONF_HTTP_SLUG] = _unique_http_slug(
            hass,
            _http_slug_from_config(_entry_config(entry), entry.entry_id),
            exclude_entry_id=entry.entry_id,
        )
        updated = True

    if updated or entry.minor_version < 4:
        hass.config_entries.async_update_entry(
            entry,
            data=data,
            options=options,
            version=1,
            minor_version=4,
        )

    return True

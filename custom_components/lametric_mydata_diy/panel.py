"""Admin-only display editor. All writes go through the native flows."""

import asyncio
from collections import Counter
from pathlib import Path

import voluptuous as vol
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.components import frontend, panel_custom
from homeassistant.components import websocket_api as ws
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers import config_validation as cv

from . import render_frame
from .config_flow import (
    LaMetricMyDataDIYConfigFlow,
    LaMetricMyDataDIYOptionsFlow,
    PanelDraft,
    _suggest,
)
from .const import DOMAIN, FORMAT_OPTIONS, HIDE_WHEN_OPTIONS, MAX_FRAME_COUNT
from .icons import async_catalog, async_thumbnail

ASSET = "/lametric-mydata-panel.js"
TEXT = vol.All(str, vol.Length(max=1024))
ICON = vol.All(int, vol.Range(min=0, max=999999))
ROWS = vol.All(
    [
        {
            vol.Required("entity_id"): vol.Any("", cv.entity_id),
            vol.Required("enabled"): bool,
            vol.Required("current_time"): bool,
            vol.Required("icon"): ICON,
            vol.Required("duration"): vol.All(int, vol.Range(min=1000)),
            vol.Required("format"): vol.In(FORMAT_OPTIONS),
            vol.Required("hide_when"): vol.In(HIDE_WHEN_OPTIONS),
            vol.Required("prefix"): TEXT,
            vol.Required("suffix"): TEXT,
        }
    ],
    vol.Length(max=MAX_FRAME_COUNT),
)
SETTINGS = {
    vol.Required("title"): TEXT,
    vol.Required("address"): TEXT,
}


def _model(hass, entry=None):
    flow = (
        LaMetricMyDataDIYOptionsFlow(entry) if entry else LaMetricMyDataDIYConfigFlow()
    )
    flow.hass = hass
    return flow.panel_data()


@ws.websocket_command({vol.Required("type"): DOMAIN + "/load"})
@ws.require_admin
@ws.async_response
async def load(hass, connection, msg):
    entries = hass.config_entries.async_entries(
        DOMAIN, include_disabled=False, include_ignore=False
    )
    connection.send_result(
        msg["id"], {"feeds": [_model(hass, e) for e in entries], "blank": _model(hass)}
    )


@ws.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/preview",
        vol.Required("rows"): ROWS,
        vol.Optional("source"): cv.entity_id,
    }
)
@ws.require_admin
@ws.async_response
async def preview(hass, connection, msg):
    connection.send_result(
        msg["id"],
        {
            "frames": [render_frame(hass, row) for row in msg["rows"]],
            "suggestion": _suggest(hass.states.get(msg["source"]))
            if "source" in msg
            else {},
        },
    )


def _empty_slots(rows):
    """Existing enabled placeholders render nothing until given a source."""
    return sum(
        1
        for row in rows
        if row["enabled"]
        and not row["entity_id"]
        and not row["current_time"]
        and row["format"] != "time"
    )


def _long_durations(rows):
    """Only carry forward legacy values above the normal ten-second limit."""
    return Counter(row["duration"] for row in rows if row["duration"] > 10000)


async def async_save(hass, msg):
    """Use a private initial input and complete only the expected menu."""
    entry_id = msg["entry_id"]
    rows = msg["rows"]
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry_id and (
        not entry
        or entry.domain != DOMAIN
        or entry.disabled_by is not None
        or entry.source == config_entries.SOURCE_IGNORE
        or entry.modified_at.isoformat() != msg["revision"]
    ):
        return {"error": "stale_edit"}

    # Compare against persisted rows, independent of the current display order.
    previous = _model(hass, entry)["rows"] if entry else []
    if not rows or _empty_slots(rows) > _empty_slots(previous):
        return {"error": "choose_source"}
    if _long_durations(rows) - _long_durations(previous):
        return {"error": "duration_invalid"}

    data = {"_panel": PanelDraft(rows, msg["revision"], msg.get("connection"))}
    if entry_id:
        manager = hass.config_entries.options
        result = await manager.async_init(entry_id, data=data)
    else:
        manager = hass.config_entries.flow
        result = await manager.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}, data=data
        )
    try:
        if (
            result.get("step_id") in ("confirm", "rotation", "empty")
            and "save" in result["menu_options"]
        ):
            result = await manager.async_configure(
                result["flow_id"], {"next_step_id": "save"}
            )
        if result["type"] == "create_entry":
            return {"entry_id": entry_id or result["result"].entry_id}
        return {
            "error": result.get("reason")
            or (result.get("errors") or {}).get("base", "save_failed"),
        }
    finally:
        if result["type"] not in ("abort", "create_entry"):
            manager.async_abort(result["flow_id"])


@ws.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/save",
        vol.Required("rows"): ROWS,
        vol.Required("entry_id"): TEXT,
        vol.Required("revision"): TEXT,
        vol.Optional("connection"): SETTINGS,
    }
)
@ws.require_admin
@ws.async_response
async def save(hass, connection, msg):
    connection.send_result(msg["id"], await async_save(hass, msg))


@ws.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/gallery",
        vol.Optional("icon"): ICON,
        vol.Optional("animated", default=False): bool,
    }
)
@ws.require_admin
@ws.async_response
async def gallery(hass, connection, msg):
    cache = hass.data[DOMAIN + "/gallery"]
    if "icon" in msg:
        icon = msg["icon"]
        animated = msg["animated"]
        key = (icon, animated)
        async with cache["slots"]:
            images = cache["images"]
            if key not in images:
                img = await async_thumbnail(hass, icon, animated=animated)
                if img:
                    if len(images) >= 256:
                        images.pop(next(iter(images)))
                    images[key] = img
            connection.send_result(msg["id"], images.get(key, ""))
        return
    async with cache["lock"]:
        if not cache.get("catalog"):
            try:
                cache["catalog"] = await async_catalog(hass)
            except (TimeoutError, ClientError, ValueError, TypeError, RecursionError):
                cache["catalog"] = []
        connection.send_result(msg["id"], cache["catalog"])


async def async_register(hass):
    hass.data[DOMAIN + "/gallery"] = {
        "slots": asyncio.Semaphore(4),
        "lock": asyncio.Lock(),
        "images": {},
    }
    for cmd in (load, preview, save, gallery):
        ws.async_register_command(hass, cmd)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(ASSET, str(Path(__file__).with_name("panel.js")), False)]
    )


async def async_show_panel(hass):
    """Keep the sidebar item across reloads."""
    if frontend.async_panel_exists(hass, "lametric-displays"):
        return
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path="lametric-displays",
        webcomponent_name="lametric-displays",
        sidebar_title="LaMetric",
        sidebar_icon="mdi:clock-digital",
        module_url=ASSET + "?v=0.6.0b3",
        require_admin=True,
        config_panel_domain=DOMAIN,
    )

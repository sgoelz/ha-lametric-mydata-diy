"""Export only operational metadata, never feed contents or locations."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import _writers


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    """Report observations since the last reload."""
    writer = _writers(hass).get(entry.entry_id)
    if writer is None:
        return {"loaded": False}
    return {
        "loaded": True,
        "mode": writer.delivery_mode,
        "configured_frames": writer.frame_count,
        "published_frames": writer.visible_frames,
        "last_source_change": writer.last_source_change,
        "last_publication": writer.last_publication,
        "last_http_request": writer.last_http_request,
        "error": writer.last_error,
    }

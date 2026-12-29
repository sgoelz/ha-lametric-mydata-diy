"""Integration checks for the admin panel and native flow boundary."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.exceptions import Unauthorized
from homeassistant.setup import async_setup_component

from custom_components.lametric_mydata_diy import panel
from custom_components.lametric_mydata_diy.const import DEFAULT_FRAMES, DOMAIN


@pytest.mark.parametrize(
    "command", [panel.load, panel.preview, panel.gallery, panel.save]
)
def test_admin_only(command):
    with pytest.raises(Unauthorized):
        command(None, SimpleNamespace(user=SimpleNamespace(is_admin=False)), {})


async def test_panel(hass, enable_custom_integrations, tmp_path, hass_ws_client):
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "frontend", {})
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_ws_client(hass)

    async def call(name, **data):
        await client.send_json_auto_id({"type": DOMAIN + "/" + name, **data})
        return await client.receive_json()

    hass.states.async_set("sensor.pv", "12", {"unit_of_measurement": "W"})
    draft = (await call("load"))["result"]["blank"]
    draft.pop("url")
    draft["connection"]["address"] = "http://homeassistant.local:8123"
    row = dict(DEFAULT_FRAMES[0], entity_id="sensor.pv", format="number_2", suffix=" W")
    draft["rows"] = [row]
    assert (await call("preview", rows=[row]))["result"]["frames"][0][
        "text"
    ] == "12.00 W"
    assert not (await call("preview", rows=[row] * 9))["success"]
    assert not (await call("preview", rows=[dict(row, duration=-1)]))["success"]
    with patch.object(panel, "async_thumbnail", return_value="thumb") as lookup:
        for _ in range(2):
            assert (await call("gallery", icon=123))["result"] == "thumb"
        lookup.assert_awaited_once_with(hass, 123, animated=False)
        await call("gallery", icon=123, animated=True)
        lookup.assert_awaited_with(hass, 123, animated=True)
        assert lookup.await_count == 2
    assert set(draft["connection"]) == {"title", "address"}
    assert not (
        await call(
            "save",
            **{**draft, "connection": dict(draft["connection"], webhook_id="override")},
        )
    )["success"]
    created = await call("save", **draft)
    assert created["result"]["entry_id"]
    await hass.async_block_till_done()
    assert panel.frontend.async_panel_exists(hass, "lametric-displays")
    feed = (await call("load"))["result"]["feeds"][0]
    url = feed.pop("url")
    assert url.startswith("http://homeassistant.local:8123/api/webhook/")
    assert not (tmp_path / "www").exists()
    from custom_components.lametric_mydata_diy import _writers

    async def current():
        return (await _writers(hass)[feed["entry_id"]].async_get_payload())["frames"][
            0
        ]["text"]

    assert await current() == "12.00 W"
    feed.pop("connection")
    feed["rows"][0]["suffix"] = " k"
    changed = await call("save", **feed)
    assert changed["result"] == created["result"]
    await hass.async_block_till_done()
    assert (await call("save", **feed))["result"] == {"error": "stale_edit"}
    assert await current() == "12.00 k"
    assert (await call("load"))["result"]["feeds"][0]["url"] == url
    assert panel.frontend.async_panel_exists(hass, "lametric-displays")
    await hass.config_entries.async_remove(feed["entry_id"])
    assert not panel.frontend.async_panel_exists(hass, "lametric-displays")


async def test_catalog_accepts_only_ids_and_labels(hass):
    from unittest.mock import AsyncMock, MagicMock

    from custom_components.lametric_mydata_diy import icons

    async def chunks(size):
        yield json.dumps(
            {
                "data": [
                    {"id": 35, "title": "Sun", "url": "https://example.invalid/"},
                    {"id": False, "title": "bad"},
                    {"id": -5, "title": "bad"},
                    {"id": 4, "title": None},
                ]
            }
        ).encode()

    session = MagicMock()
    response = AsyncMock()
    response.status = 200
    response.content.iter_chunked = MagicMock(side_effect=chunks)
    session.get.return_value.__aenter__.return_value = response
    with patch.object(icons, "async_get_clientsession", return_value=session):
        assert await icons.async_catalog(hass) == [[35, "Sun"]]
        assert session.get.call_args.kwargs == {"allow_redirects": False}
        assert session.get.call_args.args[0].startswith(
            "https://developer.lametric.com/api/v2/icons?"
        )

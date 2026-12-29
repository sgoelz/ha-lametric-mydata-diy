"""Existing feeds must retain frame overrides and switch to local webhooks after upgrade."""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.components import webhook
from homeassistant.const import CONF_WEBHOOK_ID
from homeassistant.helpers import issue_registry as ir
from homeassistant.util.aiohttp import MockRequest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy.const import DOMAIN


@pytest.mark.parametrize("release", ["0.2.2", "0.2.3", "0.3.0", "0.3.1"])
async def test_existing_feed(
    hass, enable_custom_integrations, tmp_path, release, hass_client_no_auth
):
    """Cover the fields available in each published config entry format."""
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set("sensor.roof", "1530")
    data = {
        "title": "Roof",
        "output_path": "www/old/roof.json",
        "frame_count": 1,
        "frame_1_entity_id": "sensor.roof",
        "frame_1_enabled": True,
        "frame_1_format": "power",
        "frame_1_duration": 4500,
        "frame_1_icon": 77,
        "frame_1_prefix": "PV ",
        "frame_1_suffix": "",
        "frame_2_entity_id": "sensor.reserve",
        "frame_2_enabled": False,
    }
    if release != "0.2.2":
        data["frame_1_current_time"] = False
    if release in ("0.3.0", "0.3.1"):
        data["frame_1_hide_when"] = "zero"

    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=2,
        title="Roof",
        data=data,
        options={"frame_1_icon": 88},
    )
    entry.add_to_hass(hass)
    path = tmp_path / data["output_path"]
    path.parent.mkdir(parents=True)
    path.write_text("unrelated file")
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await hass_client_no_auth()
    hook = entry.data[CONF_WEBHOOK_ID]
    url = webhook.async_generate_path(hook)
    assert "output_path" not in entry.data
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"legacy_feed_{entry.entry_id}")
    assert issue.translation_placeholders["paths"] == data["output_path"]
    assert hook not in str(issue.translation_placeholders)

    async def read():
        response = await client.get(url)
        assert response.status == 200
        assert response.headers["Cache-Control"] == "no-store"
        return await response.json()

    expected = {"frames": [{"icon": 88, "text": "PV 1.5kW", "duration": 4500}]}
    assert await read() == expected

    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    key = result["flow_id"]
    assert result["step_id"] == "rotation"
    assert (
        result["description_placeholders"]["detail_1"] == "PV 1.5kW · 4.5 s · Icon 88"
    )
    result = await flow.async_configure(key, {"next_step_id": "row_1"})
    assert result["step_id"] == "edit"
    result = await flow.async_configure(key, result["data_schema"]({}))
    assert result["step_id"] == "review"
    result = await flow.async_configure(key, {"next_step_id": "rotation"})
    assert result["step_id"] == "rotation"
    result = await flow.async_configure(key, {"next_step_id": "save"})
    data.pop("output_path")
    assert {**data, "frame_1_icon": 88}.items() <= result["data"].items()
    assert CONF_WEBHOOK_ID not in result["data"]
    await hass.async_block_till_done()
    assert await read() == expected
    if release in ("0.3.0", "0.3.1"):
        hass.states.async_set("sensor.roof", "0")
        await hass.async_block_till_done()
        assert await read() == {"frames": []}
    await hass.config_entries.async_unload(entry.entry_id)
    assert not await (await client.get(url)).read()
    assert path.read_text() == "unrelated file"
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.data[CONF_WEBHOOK_ID] == hook
    await hass.config_entries.async_remove(entry.entry_id)
    assert not await (await client.get(url)).read()


async def test_new_feeds(
    hass, enable_custom_integrations, tmp_path, hass_client_no_auth
):
    hass.config.config_dir = str(tmp_path)
    hass.config.internal_url = "http://homeassistant.local:8123"
    hass.states.async_set("sensor.test", "10")
    urls = []
    for n in range(2):
        manager = hass.config_entries.flow
        r = await manager.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        key = r["flow_id"]
        await manager.async_configure(key, {"sources": ["sensor.test"]})
        await manager.async_configure(key, {"next_step_id": "connection"})
        await manager.async_configure(
            key, {"title": "Feed", "address": hass.config.internal_url}
        )
        r = await manager.async_configure(key, {"next_step_id": "save"})
        await hass.async_block_till_done()
        hook = r["result"].data[CONF_WEBHOOK_ID]
        assert len(hook) == 64
        path = webhook.async_generate_path(hook)
        assert (
            r["description_placeholders"]["url"]
            == "http://homeassistant.local:8123" + path
        )
        urls.append(path)
    assert urls[0] != urls[1]
    client = await hass_client_no_auth()
    assert (await (await client.get(urls[0])).json())["frames"][0]["text"] == "10"
    hass.states.async_set("sensor.test", "42")
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert (await (await client.get(urls[1])).json())["frames"][0]["text"] == "42"
    assert not (tmp_path / "www").exists()
    assert (await client.post(urls[0])).status == 405
    assert (await client.put(urls[0])).status == 405
    assert not await (await client.get("/api/webhook/guess")).read()
    for remote in ("203.0.113.1", None):
        response = await webhook.async_handle_webhook(
            hass, hook, MockRequest(b"", "test", remote=remote)
        )
        assert not response.body
    with patch.object(webhook, "is_cloud_connection", return_value=True):
        response = await webhook.async_handle_webhook(
            hass, hook, MockRequest(b"", "test", remote="192.168.0.2")
        )
        assert not response.body
    assert not any(
        "sensor." in str(v)
        for k, v in r["data"].items()
        if k.endswith("_entity_id") and k != "frame_1_entity_id"
    )


async def test_legacy_overridden_path_and_address_fallback(
    hass, enable_custom_integrations, tmp_path
):
    """Report both old paths and keep the secret only in entry data."""
    from homeassistant.helpers.network import NoURLAvailableError

    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=2,
        title="Clock",
        data={
            "output_path": "www/original.json",
            "frame_count": 1,
            "frame_1_current_time": True,
        },
        options={"output_path": "www/custom.json", "frame_1_icon": 99},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"legacy_feed_{entry.entry_id}")
    assert (
        issue.translation_placeholders["paths"] == "www/custom.json, www/original.json"
    )
    assert "output_path" not in entry.options
    assert not (tmp_path / "www").exists()
    hook = entry.data[CONF_WEBHOOK_ID]
    with patch(
        "custom_components.lametric_mydata_diy.config_flow.get_url",
        side_effect=NoURLAvailableError,
    ):
        form = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(
        form["flow_id"], {"next_step_id": "connection"}
    )
    assert form["data_schema"].schema["address"]
    hass.config_entries.options.async_abort(form["flow_id"])
    await hass.config_entries.async_reload(entry.entry_id)
    assert entry.data[CONF_WEBHOOK_ID] == hook
    from custom_components.lametric_mydata_diy import _writers

    assert (await _writers(hass)[entry.entry_id].async_get_payload())["frames"][0][
        "icon"
    ] == 99
    await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, "refresh")

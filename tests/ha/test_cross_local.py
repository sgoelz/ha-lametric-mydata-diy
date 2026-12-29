from unittest.mock import patch

from homeassistant.helpers.network import NoURLAvailableError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy.const import DOMAIN
from custom_components.lametric_mydata_diy.panel import _model, async_save


async def test_manual_local_origin(hass, enable_custom_integrations):
    address = "http://ha.local:8123"
    e = MockConfigEntry(
        domain=DOMAIN,
        title="Energy",
        version=1,
        minor_version=4,
        data={
            "display_origin": address,
            "delivery_mode": "file",
            "frame_count": 1,
            "frame_1_entity_id": "sensor.pv",
        },
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    with patch(
        "custom_components.lametric_mydata_diy.config_flow.get_url",
        side_effect=NoURLAvailableError,
    ):
        model = _model(hass, e)
        ok = model["url"].startswith(address + "/api/webhook/")
        draft = {k: v for k, v in model.items() if k != "url"}
        draft["connection"]["address"] = address
        result = await async_save(hass, draft)
        assert result.get("entry_id") == e.entry_id
        await hass.async_block_till_done()
        assert _model(hass, e)["url"].startswith(address + "/api/webhook/")
    await hass.config_entries.async_unload(e.entry_id)
    assert ok, "manual address lost during upgrade"


async def test_stable_rename_preserves_feed(
    hass, enable_custom_integrations, hass_client_no_auth
):
    from homeassistant.components import webhook

    hass.config.internal_url = "http://ha.local:8123"
    hook = webhook.async_generate_id()
    e = MockConfigEntry(
        domain=DOMAIN,
        title="Energy",
        version=1,
        minor_version=5,
        data={
            "webhook_id": hook,
            "frame_count": 1,
            "frame_1_entity_id": "sensor.pv",
            "frame_1_format": "raw",
        },
    )
    e.add_to_hass(hass)
    hass.states.async_set("sensor.pv", "20")
    assert await hass.config_entries.async_setup(e.entry_id)
    draft = _model(hass, e)
    url = draft.pop("url")
    draft["connection"]["title"] = "Roof"
    draft["rows"][0]["suffix"] = " W"
    result = await async_save(hass, draft)
    await hass.async_block_till_done()
    assert result.get("entry_id") == e.entry_id
    assert e.title == "Roof"
    assert _model(hass, e)["url"] == url
    client = await hass_client_no_auth()
    response = await client.get(webhook.async_generate_path(hook))
    assert (await response.json())["frames"][0]["text"] == "20 W"
    await hass.config_entries.async_unload(e.entry_id)


async def test_disabled_entry_not_advertised(
    hass, enable_custom_integrations, hass_ws_client
):
    from homeassistant.components import webhook
    from homeassistant.config_entries import ConfigEntryDisabler
    from homeassistant.setup import async_setup_component

    hass.config.internal_url = "http://ha.local:8123"
    assert await async_setup_component(hass, "frontend", {})
    assert await async_setup_component(hass, DOMAIN, {})
    e = MockConfigEntry(
        domain=DOMAIN,
        title="Disabled",
        version=1,
        minor_version=5,
        disabled_by=ConfigEntryDisabler.USER,
        data={
            "webhook_id": webhook.async_generate_id(),
            "frame_count": 1,
            "frame_1_entity_id": "sensor.pv",
        },
    )
    e.add_to_hass(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": DOMAIN + "/load"})
    models = (await client.receive_json())["result"]["feeds"]
    usable = any(
        m["entry_id"] == e.entry_id and m["url"] and not m.get("disabled")
        for m in models
    )
    assert not usable, "Disabled feed advertised as available"


async def test_blank_stable_slot(hass, enable_custom_integrations):
    from homeassistant.components import webhook

    hass.config.internal_url = "http://ha.local:8123"
    e = MockConfigEntry(
        domain=DOMAIN,
        title="Energy",
        version=1,
        minor_version=5,
        data={
            "webhook_id": webhook.async_generate_id(),
            "frame_count": 2,
            "frame_1_entity_id": "sensor.pv",
            "frame_1_enabled": True,
            "frame_2_enabled": True,
            "frame_2_entity_id": "",
            "frame_2_format": "percent",
        },
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    draft = _model(hass, e)
    draft.pop("url")
    draft["rows"][0]["suffix"] = " W"
    result = await async_save(hass, draft)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(e.entry_id)
    assert not result.get("error")

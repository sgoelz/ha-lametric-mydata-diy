"""Upgrade the beta or stable release without losing the rotation."""

import pytest
from homeassistant.components import webhook
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy.const import DOMAIN
from custom_components.lametric_mydata_diy.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.lametric_mydata_diy.panel import _model


@pytest.mark.parametrize("mode", ["file", "http", "stable"])
async def test_feed_upgrade(
    hass, enable_custom_integrations, hass_client_no_auth, tmp_path, mode
):
    hass.config.config_dir = str(tmp_path)
    hass.config.internal_url = "http://homeassistant.local:8123"
    hass.states.async_set("sensor.price", "3.45")
    stable = mode == "stable"
    settings = (
        {"webhook_id": webhook.async_generate_id()}
        if stable
        else {
            "delivery_mode": mode,
            "http_slug": "house",
            "output_path": "www/test.json",
        }
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=5 if stable else 4,
        data={
            **settings,
            "frame_count": 2,
            "frame_1_entity_id": "sensor.price",
            "frame_2_current_time": True,
        },
        options={
            "frame_1_icon": 2809,
            "frame_1_format": "number_2",
            "frame_1_duration": 4500,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hook = entry.data["webhook_id"]
    assert entry.minor_version == 5
    assert not {"output_path", "http_slug", "delivery_mode"}.intersection(entry.data)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"legacy_feed_{entry.entry_id}")
    if stable:
        assert hook == settings["webhook_id"] and issue is None
    else:
        assert issue.translation_key == (
            "legacy_http" if mode == "http" else "legacy_feed"
        )
    model = _model(hass, entry)
    path = webhook.async_generate_path(hook)
    assert model.pop("url") == hass.config.internal_url + path
    assert hook not in str(model)
    client = await hass_client_no_auth()
    frames = (await (await client.get(path)).json())["frames"]
    assert frames[0] == {"text": "3.45", "icon": 2809, "duration": 4500}
    assert len(frames) == 2
    assert (await client.get("/api/lametric_mydata_diy/house")).status == 404
    assert not (tmp_path / "www/test.json").exists()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["last_http_request"] and hook not in str(diagnostics)
    options = hass.config_entries.options
    flow = await options.async_init(entry.entry_id)
    result = await options.async_configure(flow["flow_id"], {"next_step_id": "save"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert "webhook_id" not in entry.options
    assert (await (await client.get(path)).json())["frames"][0] == frames[0]
    await hass.config_entries.async_remove(entry.entry_id)
    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, f"legacy_feed_{entry.entry_id}")
        is None
    )

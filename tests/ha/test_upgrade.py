"""Existing feeds must retain their output URL and frame overrides after upgrade."""

import json

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy.const import DOMAIN


@pytest.mark.parametrize("release", ["0.2.2", "0.2.3", "0.3.0", "0.3.1"])
async def test_existing_feed(hass, enable_custom_integrations, tmp_path, release):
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
    assert await hass.config_entries.async_setup(entry.entry_id)
    path = tmp_path / data["output_path"]
    expected = {"frames": [{"icon": 88, "text": "PV 1.5kW", "duration": 4500}]}
    assert json.loads(path.read_text()) == expected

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
    assert {**data, "frame_1_icon": 88}.items() <= result["data"].items()
    await hass.async_block_till_done()
    assert json.loads(path.read_text()) == expected
    if release in ("0.3.0", "0.3.1"):
        hass.states.async_set("sensor.roof", "0")
        await hass.async_block_till_done()
        assert json.loads(path.read_text()) == {"frames": []}
    await hass.config_entries.async_unload(entry.entry_id)

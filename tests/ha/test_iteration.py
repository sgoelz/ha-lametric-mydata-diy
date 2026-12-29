"""Regression cases for the independent beta audit."""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy import _format_value
from custom_components.lametric_mydata_diy.config_flow import _origin
from custom_components.lametric_mydata_diy.const import DOMAIN
from custom_components.lametric_mydata_diy.util import (
    normalize_current,
    normalize_energy_to_wh,
    normalize_voltage,
)


async def submit(flow, key, action):
    return await flow.async_configure(
        key, {"next_step_id": action} if isinstance(action, str) else action
    )


async def test_old_flow(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Old",
        data={
            "output_path": "www/test.json",
            "frame_count": 1,
            "frame_1_entity_id": "sensor.pv",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    flow = hass.config_entries.options
    a, b = [(await flow.async_init(entry.entry_id))["flow_id"] for _ in range(2)]
    r = await submit(flow, a, "connection")
    data = {"title": "Old"}
    if "address" in r["data_schema"].schema:
        data["address"] = "http://homeassistant.local:8123"
    await submit(flow, a, data)
    await submit(flow, a, "save")
    await hass.async_block_till_done()

    r = await submit(flow, b, "save")
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)
    assert "webhook_id" not in entry.options
    assert not (tmp_path / "www/test.json").exists()
    assert r["reason"] == "stale_edit"


async def test_existing_without_origin(hass, enable_custom_integrations):
    entry = MockConfigEntry(domain=DOMAIN, data={"frame_count": 1})
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    with patch(
        "custom_components.lametric_mydata_diy.config_flow.get_url",
        return_value="http://localhost",
    ):
        key = (await flow.async_init(entry.entry_id))["flow_id"]
    r = await submit(flow, key, "connection")
    assert "address" in r["data_schema"].schema
    flow.async_abort(key)


async def test_change_and_clear(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set("sensor.old", "25")
    hass.states.async_set("sensor.new", "26", {"unit_of_measurement": "°C"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "frame_count": 1,
            "frame_1_entity_id": "sensor.old",
            "frame_1_format": "number_2",
            "frame_1_icon": 77,
            "frame_1_prefix": "P ",
            "frame_1_suffix": " ct",
        },
    )
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    key = (await flow.async_init(entry.entry_id))["flow_id"]
    await submit(flow, key, "row_1")
    review = await submit(
        flow,
        key,
        {
            "source": "sensor.new",
            "format": "number_2",
            "icon": "77",
            "details": {"hide_when": "never"},
        },
    )
    assert "New source" in review["description_placeholders"]["changed"]
    r = await submit(flow, key, "rotation")
    assert r["description_placeholders"]["detail_1"].startswith("26.00 ·")
    assert "Icon 77" in r["description_placeholders"]["detail_1"]
    await submit(flow, key, "save")
    await hass.async_block_till_done()
    assert entry.options["frame_1_suffix"] == entry.options["frame_1_prefix"] == ""
    reopened = await flow.async_init(entry.entry_id)
    assert reopened["description_placeholders"]["detail_1"].startswith("26.00 ·")
    flow.async_abort(reopened["flow_id"])


@pytest.mark.parametrize(
    "origin", ["http://...", "https://ha.local:0", "http://ha..local"]
)
def test_origin_rejected(origin):
    assert not _origin(origin)


def test_si():
    assert normalize_energy_to_wh("1", "mWh") == 0.001
    assert normalize_energy_to_wh("1", "MWh") == 1e6
    assert normalize_energy_to_wh("1e308", "kWh") is None
    assert normalize_current("1", "MA") == (1e6, "A")
    assert normalize_voltage("1", "MV") == (1e6, "V")
    assert normalize_current("1", "mA") == (0.001, "A")
    assert normalize_voltage("1", "mV") == (0.001, "V")


async def test_negative_percent(hass):
    hass.states.async_set("sensor.delta", "-12", {"unit_of_measurement": "%"})
    assert _format_value(hass.states.get("sensor.delta"), "percent") == "-12%"


async def test_invalid_percent(hass, enable_custom_integrations):
    hass.states.async_set("sensor.delta", "abc", {"unit_of_measurement": "%"})
    flow = hass.config_entries.flow
    key = (
        await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    )["flow_id"]
    r = await submit(flow, key, {"sources": ["sensor.delta"]})
    assert "Check value or unit" in r["description_placeholders"]["detail_1"]
    flow.async_abort(key)


@pytest.mark.parametrize(
    ("unit", "fmt", "expected"),
    [
        ("mA", "current", "20mA"),
        ("mV", "voltage", "20mV"),
        ("mW", "power", "20mW"),
        ("mWh", "energy", "20mWh"),
        ("x", "voltage", "--"),
    ],
)
async def test_small_units(hass, unit, fmt, expected):
    hass.states.async_set("sensor.test", "20", {"unit_of_measurement": unit})
    assert _format_value(hass.states.get("sensor.test"), fmt) == expected


def test_legacy_units_are_unambiguous():
    for unit in ("kWh", "kwh", "KWh", "k wh"):
        assert normalize_energy_to_wh("3200", unit) == 3200000
    assert normalize_energy_to_wh("1", "wh") == 1
    assert normalize_voltage("1", "v") == (1, "V")
    assert normalize_current("1", "a") == (1, "A")
    assert normalize_energy_to_wh("1", "v") is None
    assert normalize_energy_to_wh("1", "mwh") is None
    assert normalize_current("1", "ma") is None

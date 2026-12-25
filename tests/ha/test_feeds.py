"""Integration tests with real HA flows, event handling and HTTP middleware."""

import json
from unittest.mock import patch

from homeassistant import config_entries
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy import _write_payload
from custom_components.lametric_mydata_diy.const import DOMAIN

URL = "/api/lametric_mydata_diy/pv"
FILE = {
    "title": "Solar",
    "frame_count": 1,
    "delivery_mode": "file",
    "output_path": "www/pv.json",
}


async def test_preview_and_switch(
    hass, enable_custom_integrations, tmp_path, hass_client
):
    hass.config.config_dir = str(tmp_path)
    path = tmp_path / "www/pv.json"
    hass.states.async_set("sensor.pv", "1.2", {"unit_of_measurement": "kW"})
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})

    async def submit(data):
        return await flow.async_configure(r["flow_id"], data)

    assert r["step_id"] == "add"
    r = await submit({"sources": ["sensor.pv"]})
    assert r["step_id"] == "rotation"
    assert "1.2kW" in r["description_placeholders"]["detail_1"]
    hass.states.async_set("sensor.pv", "unavailable")
    r = await submit({"next_step_id": "refresh"})
    assert "--" in r["description_placeholders"]["detail_1"]
    hass.states.async_set("sensor.pv", "1200")
    await submit({"next_step_id": "connection"})
    r = await submit({"next_step_id": "file"})
    data = {"title": "Solar", "advanced": {"output_path": "www/pv.json"}}
    if "address" in r["data_schema"].schema:
        data["address"] = "http://homeassistant.local:8123"
    r = await submit(data)
    assert r["step_id"] == "confirm_file"
    assert r["description_placeholders"]["url"].endswith("/local/pv.json")
    assert not path.exists()
    r = await submit({"next_step_id": "save"})
    entry = r["result"]
    await hass.async_block_till_done()
    payload = json.loads(path.read_text())
    assert payload["frames"][0]["text"] == "1.2kW"
    flow = hass.config_entries.options
    r = await flow.async_init(entry.entry_id)
    assert r["step_id"] == "rotation"
    r = await submit({"next_step_id": "connection"})
    assert r["step_id"] == "current"
    r = await submit({"next_step_id": "http"})
    data = {"title": "Solar", "advanced": {"http_slug": "pv"}}
    if "address" in r["data_schema"].schema:
        data["address"] = "http://homeassistant.local:8123"
    r = await submit(data)
    assert r["step_id"] == "confirm_http"
    assert entry.options == {}
    await submit({"next_step_id": "save"})
    await hass.async_block_till_done()
    client = await hass_client()
    response = await client.get(URL)
    assert response.status == 200
    legacy = f"/api/{DOMAIN}/{entry.entry_id}"
    assert await (await client.get(legacy)).json() == payload
    assert (await client.get(legacy, headers={"Authorization": ""})).status == 401
    assert await response.json() == payload
    assert (await client.get(URL, headers={"Authorization": ""})).status == 401
    assert (await client.get(URL + "-missing")).status == 404
    await hass.config_entries.async_unload(entry.entry_id)
    assert (await client.get(URL)).status == 404


async def test_conflict(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    key = r["flow_id"]

    async def submit(data):
        return await flow.async_configure(key, data)

    await submit({"sources": ["sensor.pv"]})
    r = await submit({"next_step_id": "row_1"})
    r = await submit({"details": {"hide_when": "empty"}})
    assert r["step_id"] == "review"
    r = await flow.async_configure(key, {"next_step_id": "rotation"})
    assert r["step_id"] == "empty"
    assert r["description_placeholders"]["count"] == "0"
    assert "hidden" in r["description_placeholders"]["detail_1"]
    await submit({"next_step_id": "connection"})
    r = await submit({"next_step_id": "file"})
    data = {"title": "Solar", "advanced": {"output_path": "www/pv.json"}}
    if "address" in r["data_schema"].schema:
        data["address"] = "http://homeassistant.local:8123"
    r = await submit(data)
    assert r["step_id"] == "confirm_file"
    MockConfigEntry(domain=DOMAIN, data=FILE).add_to_hass(hass)
    r = await submit({"next_step_id": "save"})
    assert r["errors"] == {"base": "output_path_not_unique"}
    assert not (tmp_path / "www/pv.json").exists()


async def test_refresh(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    path = tmp_path / "www/pv.json"
    hass.states.async_set("sensor.pv", "1500")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **FILE,
            "frame_1_entity_id": "sensor.pv",
            "frame_1_enabled": True,
            "frame_1_format": "power",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    with patch(
        "custom_components.lametric_mydata_diy._write_payload", wraps=_write_payload
    ) as write:
        hass.states.async_set("sensor.pv", "1501")
        await hass.async_block_till_done()
        write.assert_not_called()
        for value in range(20):
            hass.states.async_set("sensor.pv", str(value))
        await hass.async_block_till_done()
        assert json.loads(path.read_text())["frames"][0]["text"] == "19W"
        path.unlink()
        await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
        assert path.exists()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_failure_and_recovery(hass, enable_custom_integrations, tmp_path):
    from homeassistant.helpers import issue_registry as ir

    from custom_components.lametric_mydata_diy.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data=FILE)
    entry.add_to_hass(hass)
    with patch(
        "custom_components.lametric_mydata_diy._write_payload",
        side_effect=PermissionError,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, entry.entry_id)
    status = await async_get_config_entry_diagnostics(hass, entry)
    assert status["error"] == "write_failed"
    assert status["last_publication"] is None
    assert "pv.json" not in json.dumps(status)
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert not registry.async_get_issue(DOMAIN, entry.entry_id)
    status = await async_get_config_entry_diagnostics(hass, entry)
    assert status["last_publication"] and status["error"] is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_two_feeds_and_legacy_migration(
    hass, enable_custom_integrations, tmp_path
):
    """Keep legacy options and isolate publications across entries."""
    hass.config.config_dir = str(tmp_path)
    entries = []
    for name in ("pv", "grid"):
        hass.states.async_set(f"sensor.{name}", "10")
        data = {
            "frame_count": 1,
            "frame_1_entity_id": f"sensor.{name}",
            "frame_1_format": "power",
            "frame_1_icon": 22,
            "frame_1_duration": 4000,
            "frame_1_hide_when": "zero",
        }
        entry = MockConfigEntry(
            domain=DOMAIN,
            data=data,
            options={"output_path": f"www/{name}.json"},
            minor_version=2,
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        assert entry.minor_version == 4
        assert data.items() <= entry.data.items()
        entries.append(entry)
    hass.states.async_set("sensor.pv", "0")
    await hass.async_block_till_done()
    assert json.loads((tmp_path / "www/pv.json").read_text()) == {"frames": []}
    assert json.loads((tmp_path / "www/grid.json").read_text()) == {
        "frames": [{"text": "10W", "icon": 22, "duration": 4000}]
    }
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)

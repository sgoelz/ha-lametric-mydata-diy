"""Regression cases for the panel after an upgrade."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy import _writers
from custom_components.lametric_mydata_diy.const import DOMAIN
from custom_components.lametric_mydata_diy.panel import ROWS, _model, async_save

DETECTED = "http://homeassistant.local:8123"
OVERRIDE = "http://192.168.1.20:8123"


@pytest.fixture
async def upgraded(hass, enable_custom_integrations, tmp_path):
    """Set up a synthetic pre-webhook entry."""
    hass.config.config_dir = str(tmp_path)
    hass.config.internal_url = DETECTED
    hass.states.async_set("sensor.demo", "7")

    async def _setup(**data):
        entry = MockConfigEntry(
            domain=DOMAIN,
            version=1,
            minor_version=2,
            title="Demo",
            data={
                "output_path": "www/demo.json",
                "frame_1_entity_id": "sensor.demo",
                **data,
            },
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _setup


async def _save(hass, entry, model, **extra):
    result = await async_save(
        hass,
        {
            "entry_id": entry.entry_id,
            "revision": model["revision"],
            "rows": ROWS(model["rows"]),
            **extra,
        },
    )
    await hass.async_block_till_done()
    return result


async def _texts(hass, entry):
    payload = await _writers(hass)[entry.entry_id].async_get_payload()
    return [frame["text"] for frame in payload["frames"]]


async def test_unused_migrated_slots_do_not_block_save(hass, upgraded):
    """Blank slots from older entries must not block editing."""
    entry = await upgraded()
    model = _model(hass, entry)
    assert len(model["rows"]) == 4
    assert await _texts(hass, entry) == ["7"]

    model["rows"][0]["suffix"] = " x"
    assert await _save(hass, entry, model) == {"entry_id": entry.entry_id}
    assert await _texts(hass, entry) == ["7 x"]


async def test_loaded_duration_is_accepted_by_panel(hass, upgraded):
    """Keep stored durations available to preview and save."""
    entry = await upgraded(frame_count=1, frame_1_duration=15000)
    payload = await _writers(hass)[entry.entry_id].async_get_payload()
    assert payload["frames"][0]["duration"] == 15000

    rows = _model(hass, entry)["rows"]
    # The preview and save commands both validate with ROWS.
    assert ROWS(rows) == rows


async def test_address_and_title_survive_later_row_edit(hass, upgraded):
    """Keep the saved connection settings across edits."""
    entry = await upgraded(frame_count=1)
    hook = entry.data["webhook_id"]
    connection = {"title": "Renamed", "address": OVERRIDE}
    result = await _save(hass, entry, _model(hass, entry), connection=connection)
    assert result == {"entry_id": entry.entry_id}

    model = _model(hass, entry)
    model["rows"][0]["suffix"] = " y"
    assert await _save(hass, entry, model) == {"entry_id": entry.entry_id}

    model = _model(hass, entry)
    assert model["connection"] == connection
    assert model["url"].startswith(OVERRIDE + "/")
    assert entry.title == "Renamed"
    assert entry.data["webhook_id"] == hook
    assert await _texts(hass, entry) == ["7 y"]


async def test_reorder_preserves_placeholders_and_legacy_duration(hass, upgraded):
    entry = await upgraded(frame_count=2, frame_1_duration=15000)
    model = _model(hass, entry)
    model["rows"].reverse()
    assert await _save(hass, entry, model) == {"entry_id": entry.entry_id}
    model = _model(hass, entry)
    assert model["rows"][1]["duration"] == 15000
    model["rows"][0]["duration"] = 15000
    assert await _save(hass, entry, model) == {"error": "duration_invalid"}
    model["rows"][0]["duration"] = 3000
    model["rows"][1]["duration"] = 4500
    assert await _save(hass, entry, model) == {"entry_id": entry.entry_id}
    assert _model(hass, entry)["rows"][1]["duration"] == 4500


async def test_new_blank_or_long_display_rejected(hass, upgraded):
    entry = await upgraded(frame_count=1)
    model = _model(hass, entry)
    row = model["rows"][0]
    model["rows"].append(dict(row, entity_id=""))
    assert await _save(hass, entry, model) == {"error": "choose_source"}
    model["rows"].pop()
    row["duration"] = 15000
    assert await _save(hass, entry, model) == {"error": "duration_invalid"}
    assert await _texts(hass, entry) == ["7"]


@pytest.mark.parametrize("seconds", ["15.0", "4.5"])
async def test_native_legacy_duration(hass, upgraded, seconds):
    entry = await upgraded(frame_count=1, frame_1_duration=15000)
    manager = hass.config_entries.options
    flow = await manager.async_init(entry.entry_id)
    key = flow["flow_id"]
    form = await manager.async_configure(key, {"next_step_id": "row_1"})
    assert form["data_schema"]({})["duration"] == "15.0"
    review = await manager.async_configure(key, {"duration": seconds})
    assert review["step_id"] == "review"
    await manager.async_configure(key, {"next_step_id": "rotation"})
    result = await manager.async_configure(key, {"next_step_id": "save"})
    assert result["data"]["frame_1_duration"] == round(float(seconds) * 1000)
    await hass.async_block_till_done()


async def test_disabled_entry_rejects_stale_panel_save(hass, upgraded):
    from homeassistant.config_entries import ConfigEntryDisabler

    entry = await upgraded(frame_count=1)
    model = _model(hass, entry)
    await hass.config_entries.async_set_disabled_by(
        entry.entry_id, ConfigEntryDisabler.USER
    )
    await hass.async_block_till_done()
    model["rows"][0]["suffix"] = "modified"
    assert await _save(hass, entry, model) == {"error": "stale_edit"}
    assert not entry.options


@pytest.mark.parametrize(
    "address", ["http://ha.local:8123", "http://ha.local:8123/invalid", None]
)
async def test_manual_origin_option_wins_when_valid(
    hass, enable_custom_integrations, address
):
    hass.config.internal_url = DETECTED
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo",
        version=1,
        minor_version=4,
        data={
            "display_origin": "http://old.local",
            "frame_count": 1,
            "frame_1_current_time": True,
        },
        options={"display_origin": address},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    model = _model(hass, entry)
    expected = DETECTED if not address or address.endswith("invalid") else address
    assert model["connection"]["address"] == expected
    assert model["url"].startswith(expected + "/api/webhook/")


async def test_enabling_empty_slot_requires_source(hass, upgraded):
    entry = await upgraded(frame_count=2, frame_2_enabled=False)
    model = _model(hass, entry)
    model["rows"][1]["enabled"] = True
    assert await _save(hass, entry, model) == {"error": "choose_source"}


async def test_legacy_websocket_round_trip(
    hass, enable_custom_integrations, hass_ws_client
):
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "frontend", {})
    hass.config.internal_url = DETECTED
    hass.states.async_set("sensor.demo", "7")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo",
        version=1,
        minor_version=4,
        data={
            "frame_count": 2,
            "frame_1_entity_id": "sensor.demo",
            "frame_1_duration": 15000,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await hass_ws_client(hass)

    async def call(command, **params):
        await client.send_json_auto_id({"type": DOMAIN + "/" + command, **params})
        reply = await client.receive_json()
        assert reply["success"]
        return reply["result"]

    model = (await call("load"))["feeds"][0]
    url = model.pop("url")
    model["rows"][0]["suffix"] = " W"
    preview = (await call("preview", rows=model["rows"]))["frames"]
    assert preview[0]["duration"] == 15000 and preview[1] is None
    assert await call("save", **model) == {"entry_id": entry.entry_id}
    await hass.async_block_till_done()
    saved = (await call("load"))["feeds"][0]
    assert saved["url"] == url
    assert saved["rows"] == model["rows"]
    assert await _texts(hass, entry) == ["7 W"]

"""Exercise the editor through HA's flow manager, without any real device."""

from io import BytesIO
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from PIL import Image
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lametric_mydata_diy.config_flow import _origin
from custom_components.lametric_mydata_diy.const import DOMAIN
from custom_components.lametric_mydata_diy.icons import _thumbnail, async_thumbnail


async def test_rotation_and_icon(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set(
        "sensor.pv", "1520", {"friendly_name": "Solar", "unit_of_measurement": "W"}
    )
    hass.states.async_set("sensor.store", "48", {"unit_of_measurement": "%"})
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    key = r["flow_id"]

    async def submit(action):
        return await flow.async_configure(
            key, {"next_step_id": action} if isinstance(action, str) else action
        )

    with patch(
        "custom_components.lametric_mydata_diy.config_flow.async_thumbnail",
        return_value="",
    ) as lookup:
        r = await submit({})
        assert r["errors"] == {"base": "choose_source"}
        r = await submit({"sources": ["sensor.pv", "sensor.store"], "clock": True})
        assert r["description_placeholders"]["row_1"] == "Solar"
        assert "1.5kW" in r["description_placeholders"]["detail_1"]
        assert "48%" in r["description_placeholders"]["detail_2"]
        await submit("row_2")
        r = await submit(
            {
                "position": "1",
                "duration": 4.5,
                "icon": "custom",
                "details": {"prefix": "B "},
            }
        )
        assert r["step_id"] == "custom_icon"
        assert (await submit({"icon": 2.5}))["errors"] == {"icon": "invalid_icon"}
        r = await submit({"icon": 123})
        assert r["step_id"] == "review"
        r = await submit("rotation")
        assert r["description_placeholders"]["detail_1"] == "B 48% · 4.5 s · Icon 123"
        lookup.assert_not_called()
        await submit("row_1")
        await submit({})
        r = await submit("icon")
        assert r["step_id"] == "no_icon"
        lookup.assert_awaited_once_with(hass, 123)
        await submit("review")
        await submit("rotation")
        await submit("remove")
        r = await submit({"item": "2"})
        assert r["description_placeholders"]["total"] == "2"
        await submit("add")
        r = await submit({"sources": ["sensor.pv"] * 7})
        assert r["errors"]["base"] == "too_many"
        await submit({"sources": ["sensor.pv"]})
        await submit("connection")
        r = await submit("file")
        data = {"title": "Test"}
        if "address" in r["data_schema"].schema:
            data["address"] = "http://homeassistant.local:8123"
        await submit(data)
        assert not list(tmp_path.rglob("*.json"))
        r = await submit("save")
        assert r["data"]["frame_count"] == 3
        assert r["data"]["frame_1_icon"] == 123
        assert r["data"]["frame_2_current_time"]
        assert r["data"]["frame_3_entity_id"] == "sensor.pv"
        await hass.async_block_till_done()
        await hass.config_entries.async_unload(r["result"].entry_id)


async def test_abandon_existing_rotation(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    config = {
        "frame_count": 6,
        "output_path": "www/existing.json",
        "frame_6_entity_id": "sensor.removed",
        "frame_6_enabled": True,
        "frame_6_hide_when": "empty",
        "frame_7_entity_id": "sensor.spare",
    }
    for i in range(1, 6):
        config[f"frame_{i}_entity_id"] = "sensor.grid"
        config[f"frame_{i}_enabled"] = True
    hass.states.async_set("sensor.grid", "0")
    entry = MockConfigEntry(domain=DOMAIN, data=config)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    path = tmp_path / "www/existing.json"
    previous = path.read_bytes()
    flow = hass.config_entries.options
    r = await flow.async_init(entry.entry_id)
    key = r["flow_id"]
    labels = r["description_placeholders"]
    assert labels["count"] == "5"
    assert labels["row_6"] == "sensor.removed"
    assert "missing" in labels["detail_6"].lower()
    await flow.async_configure(key, {"next_step_id": "row_1"})
    await flow.async_configure(key, {"icon": "custom"})
    await flow.async_configure(key, {"icon": 433})
    flow.async_abort(key)
    assert not entry.options
    assert path.read_bytes() == previous
    r = await flow.async_init(entry.entry_id)
    result = await flow.async_configure(r["flow_id"], {"next_step_id": "save"})
    assert result["data"]["frame_7_entity_id"] == "sensor.spare"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "value",
    [
        "http://127.0.0.1:8123",
        "http://localhost",
        "http://[::1]",
        "http://a:b@example.org",
        "http://example.org/a",
        "https://example.org?q=1",
        "file:///tmp/x",
    ],
)
def test_origin(value):
    assert _origin(value) == ""


def test_thumbnail():
    stream = BytesIO()
    Image.new("RGBA", (8, 8), "green").save(stream, "PNG")
    assert _thumbnail(stream.getvalue()).startswith("data:image/png;base64,")
    stream = BytesIO()
    Image.new("RGB", (32, 32)).save(stream, "PNG")
    assert _thumbnail(stream.getvalue()) == ""


async def test_thumbnail_offline(hass):
    with patch(
        "custom_components.lametric_mydata_diy.icons.async_get_clientsession"
    ) as client:
        client.return_value.get.side_effect = TimeoutError
        assert not await async_thumbnail(hass, 0)
        client.assert_not_called()
        assert not await async_thumbnail(hass, 389)
        client.return_value.get.assert_called_once_with(
            "https://developer.lametric.com/content/apps/icon_thumbs/389.png",
            allow_redirects=False,
        )


async def test_manual_origin_and_multiple_feeds(
    hass, enable_custom_integrations, tmp_path
):
    """No loopback fallback and no collision with the first installation."""
    hass.config.config_dir = str(tmp_path)
    MockConfigEntry(
        domain=DOMAIN,
        data={"title": "First", "output_path": "www/lametric/my_data_diy.json"},
    ).add_to_hass(hass)
    flow = hass.config_entries.flow
    with patch(
        "custom_components.lametric_mydata_diy.config_flow.get_url",
        return_value="http://localhost:8123",
    ):
        result = await flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
    key = result["flow_id"]
    await flow.async_configure(key, {"clock": True})
    await flow.async_configure(key, {"next_step_id": "connection"})
    result = await flow.async_configure(key, {"next_step_id": "file"})
    assert "address" in result["data_schema"].schema
    result = await flow.async_configure(
        key, {"title": "Clock", "address": "http://127.0.0.1"}
    )
    assert result["errors"]["base"] == "address_invalid"
    result = await flow.async_configure(
        key, {"title": "Clock", "address": "http://homeassistant.local:8123/"}
    )
    url = "http://homeassistant.local:8123/local/lametric/my_data_diy_2.json"
    assert result["description_placeholders"]["url"] == url
    result = await flow.async_configure(key, {"next_step_id": "save"})
    entry = result["result"]
    await hass.async_block_till_done()
    assert (tmp_path / "www/lametric/my_data_diy_2.json").exists()
    opts = hass.config_entries.options
    r = await opts.async_init(entry.entry_id)
    current = await opts.async_configure(r["flow_id"], {"next_step_id": "connection"})
    assert current["description_placeholders"]["url"] == url
    opts.async_abort(r["flow_id"])
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("raw", "places", "expected"),
    [
        ("27.4300", 0, "27"),
        ("-9.83", 1, "-9.8"),
        ("27,431", 2, "27.43"),
        ("27.43", 3, "27.430"),
        ("-0.001", 2, "0.00"),
        ("unknown", 2, "--"),
        ("NaN", 1, "--"),
        ("inf", 0, "--"),
    ],
)
async def test_precision(hass, raw, places, expected):
    from custom_components.lametric_mydata_diy import render_payload

    hass.states.async_set("sensor.price", raw)
    config = {
        "frame_count": 1,
        "frame_1_entity_id": "sensor.price",
        "frame_1_enabled": True,
        "frame_1_hide_when": "never",
        "frame_1_format": f"number_{places}",
    }
    assert render_payload(hass, config)["frames"][0]["text"] == expected


async def test_price_and_icon_choices(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set("sensor.price", "27,431")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "frame_count": 2,
            "frame_1_entity_id": "sensor.price",
            "frame_1_enabled": True,
            "frame_2_entity_id": "sensor.price",
            "frame_2_enabled": True,
            "output_path": "www/prices.json",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    flow = hass.config_entries.options
    key = (await flow.async_init(entry.entry_id))["flow_id"]

    async def submit(action):
        return await flow.async_configure(
            key, {"next_step_id": action} if isinstance(action, str) else action
        )

    await submit("row_2")
    r = await submit(
        {
            "position": "1",
            "duration": 4.5,
            "icon": "389",
            "format": "number_2",
            "details": {
                "prefix": "P ",
                "suffix": "ct",
                "hide_when": "zero",
            },
        }
    )
    r = await submit("rotation")
    assert r["description_placeholders"]["detail_1"] == "P 27.43ct · 4.5 s · Battery"
    assert "27,431" in r["description_placeholders"]["detail_2"]
    await submit("row_1")
    r = await submit({"position": "2", "icon": "0", "duration": 8})
    assert "icon" not in r["menu_options"]
    await submit("edit")
    await submit({"duration": 7})
    r = await submit("discard")
    assert r["description_placeholders"]["detail_1"] == "P 27.43ct · 4.5 s · Battery"
    await submit("row_1")
    await submit({"position": "2", "icon": "0"})
    r = await submit("rotation")
    assert "P 27.43ct" in r["description_placeholders"]["detail_2"]
    result = await submit("save")
    assert result["data"]["frame_2_hide_when"] == "zero"
    await hass.async_block_till_done()
    import json

    frames = json.loads((tmp_path / "www/prices.json").read_text())["frames"]
    assert frames[1] == {"text": "P 27.43ct", "duration": 4500}
    assert frames[0]["text"] == "27,431"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_clock_zero_icon_and_position_bounds(hass, enable_custom_integrations):
    flow = hass.config_entries.flow
    result = await flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    key = result["flow_id"]
    await flow.async_configure(key, {"sources": ["sensor.test"], "clock": True})
    result = await flow.async_configure(key, {"next_step_id": "row_2"})
    schema = result["data_schema"].schema
    assert [item["value"] for item in schema["position"].config["options"]] == [
        "1",
        "2",
    ]
    assert any(
        option["label"] == "Default clock"
        for option in schema["icon"].config["options"]
    )
    with patch(
        "custom_components.lametric_mydata_diy.config_flow.async_thumbnail",
        return_value="",
    ) as lookup:
        await flow.async_configure(key, {"icon": "custom", "position": "1"})
        await flow.async_configure(key, {"icon": 0})
        lookup.assert_not_called()
        await flow.async_configure(key, {"next_step_id": "icon"})
        lookup.assert_awaited_once_with(hass, 7645)
        await flow.async_configure(key, {"next_step_id": "review"})
    result = await flow.async_configure(key, {"next_step_id": "rotation"})
    assert "Clock" in result["description_placeholders"]["detail_1"]
    flow.async_abort(key)


async def test_local_preview_and_refresh(hass, enable_custom_integrations):
    """The preview is local and renders the same value as the rotation."""
    from custom_components.lametric_mydata_diy.icons import display_preview

    hass.states.async_set("sensor.pv", "1530", {"unit_of_measurement": "W"})
    flow = hass.config_entries.flow
    key = (
        await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    )["flow_id"]
    await flow.async_configure(key, {"sources": ["sensor.pv"]})
    with patch(
        "custom_components.lametric_mydata_diy.icons.async_get_clientsession"
    ) as client:
        edit = await flow.async_configure(key, {"next_step_id": "row_1"})
        assert edit["description_placeholders"]["display"] == display_preview(
            "1.5kW", 27464
        )
        schema = edit["data_schema"].schema
        assert "preview_icon" not in schema and "format" in schema
        assert any(
            o == {"value": "27464", "label": "Solar"}
            for o in schema["icon"].config["options"]
        )
        result = await flow.async_configure(
            key, {"icon": "0", "format": "number_1", "details": {"suffix": " W"}}
        )
        assert result["description_placeholders"]["display"] == display_preview(
            "1530.0 W", 0
        )
        assert "icon" not in result["menu_options"]
        client.assert_not_called()
    flow.async_abort(key)


def test_animation_preserves_timing_and_pixel_art():
    from base64 import b64decode

    from custom_components.lametric_mydata_diy.icons import _animation

    data = BytesIO()
    red = Image.new("RGB", (8, 8), "red")
    blue = Image.new("RGB", (8, 8), "blue")
    red.save(data, "GIF", save_all=True, append_images=[blue], duration=[100, 250])
    uri = _animation(data.getvalue())
    assert uri.startswith("data:image/gif;base64,")
    with Image.open(BytesIO(b64decode(uri.split(",")[1]))) as image:
        assert image.n_frames == 2
        assert image.info["loop"] == 0
        for i, (delay, color) in enumerate([(100, (255, 0, 0)), (250, (0, 0, 255))]):
            image.seek(i)
            assert image.info["duration"] == delay
            assert image.convert("RGB").getpixel((1, 1)) == color
    assert _thumbnail(data.getvalue()).startswith("data:image/png;base64,")


@pytest.mark.parametrize("size,count", [(9, 2), (8, 1), (8, 121)])
def test_animation_limits(size, count):
    from custom_components.lametric_mydata_diy.icons import _animation

    images = [Image.new("RGB", (size, size), (i, 0, 0)) for i in range(count)]
    data = BytesIO()
    images[0].save(data, "GIF", save_all=True, append_images=images[1:])
    assert not _animation(data.getvalue())


async def test_animation_falls_back_to_png(hass):
    with patch(
        "custom_components.lametric_mydata_diy.icons._fetch_thumbnail",
        side_effect=["", "png"],
    ) as fetch:
        assert await async_thumbnail(hass, 389, animated=True) == "png"
        assert [c.args[2] for c in fetch.await_args_list] == ["gif", "png"]

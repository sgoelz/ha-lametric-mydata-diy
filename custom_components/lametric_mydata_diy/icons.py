"""Opt-in LaMetric thumbnail lookup for the editor only."""

import asyncio
from base64 import b64encode
from io import BytesIO

from aiohttp import ClientError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from PIL import Image

GALLERY = "https://developer.lametric.com/icons"
_LIMIT = 65536


def _thumbnail(data: bytes) -> str:
    """Decode a small raster and display its first frame on a dark background."""
    with Image.open(BytesIO(data), formats=["PNG", "GIF"]) as source:
        if source.size != (8, 8):
            return ""
        icon = Image.new("RGBA", (10, 10), "#111619")
        icon.alpha_composite(source.convert("RGBA"), (1, 1))
        output = BytesIO()
        icon.resize((100, 100), Image.Resampling.NEAREST).save(output, "PNG")
        return "data:image/png;base64," + b64encode(output.getvalue()).decode("ascii")


def _animation(data: bytes) -> str:
    """Rebuild small GIFs without forwarding remote metadata to the frontend."""
    with Image.open(BytesIO(data), formats=["GIF"]) as source:
        if source.size != (8, 8):
            return ""
        frames, delays = [], []
        for index in range(121):
            try:
                source.seek(index)
            except EOFError:
                break
            if index == 120 or source.size != (8, 8):
                return ""
            frame = Image.new("RGBA", (10, 10), "#111619")
            frame.alpha_composite(source.convert("RGBA"), (1, 1))
            frames.append(frame.convert("RGB"))
            delays.append(max(20, int(source.info.get("duration", 100))))
        if len(frames) < 2:
            return ""
        output = BytesIO()
        frames[0].save(
            output,
            "GIF",
            save_all=True,
            append_images=frames[1:],
            duration=delays,
            loop=0,
            optimize=True,
        )
        if output.tell() > _LIMIT:
            return ""
        return "data:image/gif;base64," + b64encode(output.getvalue()).decode("ascii")


async def async_thumbnail(
    hass: HomeAssistant, icon: int, *, animated: bool = False
) -> str:
    """Keep the native editor static and fall back to PNG for still icons."""
    if not 1 <= icon <= 999999:
        return ""
    if animated:
        image = await _fetch_thumbnail(hass, icon, "gif")
        if image:
            return image
    return await _fetch_thumbnail(hass, icon, "png")


async def _fetch_thumbnail(hass: HomeAssistant, icon: int, extension: str) -> str:
    url = f"https://developer.lametric.com/content/apps/icon_thumbs/{icon}.{extension}"
    try:
        async with asyncio.timeout(5):
            async with async_get_clientsession(hass).get(
                url, allow_redirects=False
            ) as response:
                if response.status != 200 or (response.content_length or 0) > _LIMIT:
                    return ""
                data = bytearray()
                async for chunk in response.content.iter_chunked(4096):
                    data.extend(chunk)
                    if len(data) > _LIMIT:
                        return ""
        decoder = _animation if extension == "gif" else _thumbnail
        return await hass.async_add_executor_job(decoder, bytes(data))
    except (
        TimeoutError,
        ClientError,
        OSError,
        EOFError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ):
        return ""


def display_preview(text: str, icon: int) -> str:
    """Draw a local illustration. Never turn sensor text into Markdown."""
    from PIL import ImageDraw, ImageFont

    image = Image.new("RGB", (272, 60), "#10171b")
    draw = ImageDraw.Draw(image)
    for x in range(3, 272, 5):
        for y in range(3, 60, 5):
            draw.point((x, y), fill="#26353b")
    if icon == 27464:
        draw.ellipse((21, 20, 41, 40), fill="#ffd34e")
        for x, y in ((0, 16), (16, 0), (12, 12), (-12, 12)):
            for sign in (-1, 1):
                draw.line(
                    (
                        31 + x * sign,
                        30 + y * sign,
                        31 + int(x * 1.25) * sign,
                        30 + int(y * 1.25) * sign,
                    ),
                    fill="#ffd34e",
                    width=3,
                )
    elif icon == 389:
        draw.rounded_rectangle((11, 19, 48, 41), radius=3, outline="#8ee3b2", width=3)
        draw.rectangle((50, 25, 53, 35), fill="#8ee3b2")
        draw.line((30, 24, 30, 36), fill="#8ee3b2", width=3)
        draw.line((24, 30, 36, 30), fill="#8ee3b2", width=3)
    elif icon == 2056:
        draw.rounded_rectangle((26, 10, 36, 44), radius=5, outline="#ff936d", width=3)
        draw.ellipse((22, 33, 40, 51), fill="#ff936d")
        draw.line((31, 22, 31, 40), fill="#ff936d", width=3)
    elif icon == 7645:
        draw.ellipse((12, 11, 50, 49), outline="#7bdaff", width=3)
        draw.line((31, 17, 31, 30, 41, 35), fill="#7bdaff", width=3)
    elif icon:
        draw.text(
            (10, 30),
            f"#{icon}",
            font=ImageFont.load_default(size=12),
            anchor="lm",
            fill="#9bdafe",
        )
    left = 72 if icon else 16
    font = ImageFont.load_default(size=32)
    value = " ".join(text.splitlines())[:100]
    if draw.textlength(value, font=font) > 260 - left:
        font = ImageFont.load_default(size=20)
        if draw.textlength(value, font=font) > 260 - left:
            while value and draw.textlength(value + "...", font=font) > 260 - left:
                value = value[:-1]
            value += "..."
    draw.text((left, 30), value, font=font, anchor="lm", fill="white")
    output = BytesIO()
    image.save(output, "PNG")
    return "data:image/png;base64," + b64encode(output.getvalue()).decode("ascii")


async def async_catalog(hass: HomeAssistant) -> list:
    """Fetch a fixed public listing. Never forward a query or a supplied URL."""
    import json

    url = "https://developer.lametric.com/api/v2/icons?page=0&page_size=2000&order=popular&fields=id,title,type"
    async with asyncio.timeout(8):
        async with async_get_clientsession(hass).get(
            url, allow_redirects=False
        ) as response:
            if response.status != 200:
                return []
            data = bytearray()
            async for chunk in response.content.iter_chunked(8192):
                data.extend(chunk)
                if len(data) > 512000:
                    return []
    result = json.loads(data)
    if not isinstance(result, dict) or not isinstance(result.get("data"), list):
        return []
    return [
        [item["id"], item["title"][:80]]
        for item in result["data"][:2000]
        if isinstance(item, dict)
        and type(item.get("id")) is int
        and 0 < item["id"] <= 999999
        and isinstance(item.get("title"), str)
    ]

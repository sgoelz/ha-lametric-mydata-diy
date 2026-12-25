"""Utility helpers for LaMetric My Data DIY."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any


def parse_float(raw: str | None, default: float | None = 0.0) -> float | None:
    """Parse a float from a Home Assistant state string."""
    try:
        value = float(str(raw).replace(",", "."))
        return value if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def normalize_power_to_w(raw: str | None, unit: Any) -> float | None:
    """Convert explicit SI power units, preserving legacy unitless watts."""
    factor = {"": 1, "W": 1, "kW": 1000, "MW": 1_000_000, "mW": 0.001}.get(
        str(unit or "").strip()
    )
    value = parse_float(raw, None)
    if value is None or factor is None:
        return None
    watts = value * factor
    return watts if math.isfinite(watts) else None


def normalize_energy_to_wh(raw: str | None, unit: Any) -> float | None:
    """Convert a supported energy value to Wh."""
    return _scale(
        raw, unit, {"mWh": 0.001, "Wh": 1, "kWh": 1000, "MWh": 1e6, "GWh": 1e9}
    )


def _scale(raw: str | None, unit: Any, factors: dict[str, float]) -> float | None:
    """Accept legacy case variants only for units with unambiguous prefixes."""
    key = str(unit or "").strip().replace(" ", "")
    aliases = {"wh": "Wh", "kwh": "kWh", "gwh": "GWh", "v": "V", "a": "A"}
    factor = factors.get(aliases.get(key.lower(), key))
    value = parse_float(raw, None)
    if value is None or factor is None:
        return None
    scaled = value * factor
    return scaled if math.isfinite(scaled) else None


def normalize_temperature(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported temperature value to a display tuple."""
    normalized_unit = str(unit or "").strip().lower().replace(" ", "")
    display_unit = {
        "°c": "°C",
        "c": "°C",
        "°f": "°F",
        "f": "°F",
    }.get(normalized_unit)
    if display_unit is None:
        return None

    value = parse_float(raw, None)
    if value is None:
        return None

    return value, display_unit


def normalize_voltage(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported voltage value to volts."""
    value = _scale(raw, unit, {"mV": 0.001, "V": 1, "MV": 1e6})
    return (value, "V") if value is not None else None


def normalize_current(raw: str | None, unit: Any) -> tuple[float, str] | None:
    """Convert a supported current value to amps."""
    value = _scale(raw, unit, {"mA": 0.001, "A": 1, "MA": 1e6})
    return (value, "A") if value is not None else None


def format_energy(energy_wh: float) -> str:
    """Format an energy value using compact units."""
    magnitude = abs(energy_wh)
    if magnitude >= 1_000_000_000:
        return f"{energy_wh / 1_000_000_000:.1f}GWh"
    if magnitude >= 1_000_000:
        return f"{energy_wh / 1_000_000:.1f}MWh"
    if magnitude >= 1_000:
        return f"{energy_wh / 1_000:.1f}kWh"
    if 0 < magnitude < 1:
        return format_compact_number(energy_wh * 1000, "mWh")
    return f"{round(energy_wh):.0f}Wh"


def format_compact_number(value: float, unit: str) -> str:
    """Format a unit-bearing value with at most one decimal place."""
    if unit in ("A", "V") and 0 < abs(value) < 1:
        value, unit = value * 1000, "m" + unit
    rounded = round(value, 1)
    if rounded.is_integer():
        return f"{int(rounded)}{unit}"
    return f"{rounded:.1f}{unit}"


def format_power(watts: float) -> str:
    """Format a power value using W or kW while preserving the sign."""
    if 0 < abs(watts) < 1:
        return format_compact_number(watts * 1000, "mW")
    if abs(watts) >= 1000:
        return f"{watts / 1000:.1f}kW"
    return f"{round(watts):.0f}W"


def slugify_http_value(raw: Any) -> str:
    """Convert arbitrary user input into a URL-safe HTTP slug."""
    normalized = unicodedata.normalize("NFKD", str(raw or ""))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")


def default_http_slug(raw: Any, fallback: str = "lametric-feed") -> str:
    """Return a usable default HTTP slug."""
    slug = slugify_http_value(raw)
    return slug or fallback

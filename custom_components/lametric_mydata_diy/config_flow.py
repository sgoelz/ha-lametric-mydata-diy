"""Config flow for LaMetric My Data DIY."""

from __future__ import annotations

import re
from collections.abc import Mapping
from contextlib import AsyncExitStack
from copy import deepcopy
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote, urlsplit

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.http import current_request
from homeassistant.data_entry_flow import section
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.helpers.translation import async_get_translations

from . import (
    _commit_lock,
    _entry_config,
    _frame_config,
    _frame_uses_current_time,
    _http_slug_from_config,
    _is_empty_state,
    _is_zero_state,
    _write_payload,
    _writers,
    async_checked_target,
    render_frame,
)
from .const import (
    CONF_DELIVERY_MODE,
    CONF_DURATION,
    CONF_ENABLED,
    CONF_ENTITY_ID,
    CONF_FORMAT,
    CONF_FRAME_COUNT,
    CONF_HIDE_WHEN,
    CONF_HTTP_SLUG,
    CONF_ICON,
    CONF_OUTPUT_PATH,
    CONF_PREFIX,
    CONF_SUFFIX,
    CONF_TITLE,
    DEFAULT_DELIVERY_MODE,
    DEFAULT_FRAME_COUNT,
    DEFAULT_FRAMES,
    DEFAULT_OUTPUT_PATH,
    DEFAULT_TIME_ICON,
    DEFAULT_TITLE,
    DELIVERY_MODE_FILE,
    DELIVERY_MODE_HTTP,
    DOMAIN,
    FORMAT_OPTIONS,
    FORMAT_RAW,
    FORMAT_TIME,
    FRAME_PRESET_VALUES,
    HIDE_WHEN_OPTIONS,
    HTTP_VIEW_BASE,
    MAX_FRAME_COUNT,
    frame_key,
)
from .icons import GALLERY, async_thumbnail, display_preview
from .util import default_http_slug, slugify_http_value


def _normalize_title(raw: Any, fallback: str = DEFAULT_TITLE) -> str:
    """Normalize a feed title."""
    title = str(raw or "").strip()
    return title or fallback


def _normalize_output_path(raw: Any) -> str:
    """Normalize and validate the output path inside /config."""
    value = str(raw or "").strip().lstrip("/")
    if not value:
        raise vol.Invalid("output_path_required")
    normalized = PurePosixPath(value)
    if not normalized.parts or normalized.parts[0] != "www":
        raise vol.Invalid("output_path_must_be_inside_www")
    if ".." in normalized.parts:
        raise vol.Invalid("output_path_must_be_inside_www")
    if normalized.suffix != ".json":
        raise vol.Invalid("output_path_must_end_with_json")
    return normalized.as_posix()


def _coerce_frame_count(raw: Any) -> int:
    """Coerce the configured frame count into the supported range."""
    try:
        value = int(raw)
    except (TypeError, ValueError) as err:
        raise vol.Invalid("frame_count_invalid") from err
    return max(1, min(MAX_FRAME_COUNT, value))


def _defaults_from_mapping(mapping: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return defaults merged with hardcoded fallbacks."""
    defaults: dict[str, Any] = {
        CONF_DELIVERY_MODE: DEFAULT_DELIVERY_MODE,
        "display_origin": "",
        CONF_TITLE: DEFAULT_TITLE,
        CONF_OUTPUT_PATH: DEFAULT_OUTPUT_PATH,
        CONF_FRAME_COUNT: DEFAULT_FRAME_COUNT,
    }
    if mapping:
        defaults.update(mapping)
    defaults.setdefault(
        CONF_HTTP_SLUG,
        default_http_slug(defaults.get(CONF_TITLE), "lametric-feed"),
    )

    for idx, frame in enumerate(DEFAULT_FRAMES, start=1):
        for key, value in frame.items():
            defaults.setdefault(frame_key(idx, key), value)

    return defaults


def _normalize_http_slug(raw: Any) -> str:
    """Normalize and validate an HTTP endpoint slug."""
    value = str(raw or "").strip()
    if not value:
        raise vol.Invalid("http_slug_required")
    slug = slugify_http_value(value)
    if not slug:
        raise vol.Invalid("http_slug_invalid")
    return slug


def _suggest(state):
    """Prefer units the renderer supports, with device class as a fallback."""
    if state is None:
        return {}
    unit = state.attributes.get("unit_of_measurement")
    preset = {
        "W": "power",
        "kW": "power",
        "MW": "power",
        "mW": "power",
        "mWh": "energy",
        "Wh": "energy",
        "kWh": "energy",
        "MWh": "energy",
        "GWh": "energy",
        "%": "battery_percent",
        "°C": "temperature",
        "°F": "temperature",
        "A": "current",
        "mA": "current",
        "V": "voltage",
        "mV": "voltage",
        "MV": "voltage",
        "MA": "current",
    }.get(unit)
    device_class = state.attributes.get("device_class")
    if unit == "%" and device_class != "battery":
        return {CONF_FORMAT: "percent", CONF_ICON: 0}
    if not unit:
        preset = device_class
        if preset == "battery":
            preset = "battery_percent"
    return FRAME_PRESET_VALUES.get(preset, {})


def _origin(raw):
    """Only display an HTTP(S) origin with no credentials, path or query."""
    try:
        parts = urlsplit(raw.strip())
        host = parts.hostname
        if (
            not host
            or parts.scheme not in ("http", "https")
            or parts.path not in ("", "/")
            or parts.username is not None
            or parts.query
            or parts.fragment
        ):
            return ""
        if host.rstrip(".").split(".")[-1] == "localhost" or any(
            c not in "abcdefghijklmnopqrstuvwxyz0123456789-.:_" for c in host
        ):
            return ""
        try:
            ip = ip_address(host)
        except ValueError:
            if ":" in host or host.replace(".", "").isdigit():
                return ""
        else:
            if ip.is_loopback or ip.is_unspecified or ip.is_multicast:
                return ""
        if parts.port == 0 or parts.netloc.endswith(":"):
            return ""
        if ":" not in host and any(
            not label or label.startswith("-") or label.endswith("-")
            for label in host.removesuffix(".").split(".")
        ):
            return ""
        if ":" in host:
            host = f"[{host}]"
        return f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return ""


def _number(low, high, step=1, unit=None):
    config = NumberSelectorConfig(
        min=low, max=high, step=step, mode=NumberSelectorMode.BOX
    )
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


def _choice(values, key):
    return SelectSelector(
        SelectSelectorConfig(
            options=values, translation_key=key, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _inline(value: str) -> str:
    """Use a Markdown code span longer than any run in the display text."""
    fence = "`" * (1 + max((len(run) for run in re.findall(r"`+", value)), default=0))
    return f"{fence} {' '.join(value.splitlines())} {fence}"


def _free_path(target: Path, occupied: set[Path]) -> str:
    for number in range(2, 102):
        candidate = target.with_name(f"{target.stem}_{number}.json")
        if (
            candidate not in occupied
            and not candidate.exists()
            and not candidate.is_symlink()
        ):
            return candidate.name
    return target.name


def _reserve_file(target: Path) -> None:
    _write_payload(target, {"frames": []}, exclusive=True)


@dataclass
class PanelDraft:
    """Validated internal input, never accepted from native form submissions."""

    rows: list[dict]
    revision: str
    connection: dict | None
    path_suggestion: str | None = None


class _FeedSteps:
    """Keep edits private to this flow until the explicit final action."""

    _editing: config_entries.ConfigEntry | None = None
    _pending: dict[str, Any] | None = None
    _address = ""
    _index = 1

    def _begin(self):
        if self._pending is not None:
            return
        data = _defaults_from_mapping(
            _entry_config(self._editing) if self._editing else None
        )
        if self._editing:
            self._revision = self._snapshot()
            data[CONF_TITLE] = self._editing.title
            data[CONF_HTTP_SLUG] = _http_slug_from_config(
                _entry_config(self._editing), self._editing.entry_id
            )
        self._pending = data
        self._original = dict(data)
        self._count = (
            _coerce_frame_count(data[CONF_FRAME_COUNT]) if self._editing else 0
        )
        self._rows = [_frame_config(data, i) for i in range(1, self._count + 1)]
        if not self._editing:
            others = [
                _entry_config(e) for e in self.hass.config_entries.async_entries(DOMAIN)
            ]
            number = 1
            while any(
                d.get(CONF_OUTPUT_PATH, DEFAULT_OUTPUT_PATH) == data[CONF_OUTPUT_PATH]
                or d.get(CONF_HTTP_SLUG) == data[CONF_HTTP_SLUG]
                for d in others
            ):
                number += 1
                data[CONF_TITLE] = f"{DEFAULT_TITLE} {number}"
                data[CONF_OUTPUT_PATH] = f"www/lametric/my_data_diy_{number}.json"
                data[CONF_HTTP_SLUG] = default_http_slug(data[CONF_TITLE])
        try:
            self._address = _origin(
                get_url(self.hass, allow_external=False, allow_cloud=False)
            )
        except NoURLAvailableError:
            pass
        self._detected_address = self._address
        self._address = _origin(data.get("display_origin", "")) or self._address

    def panel_data(self):
        """Return the same defaults and targets as the native editor."""
        self._begin()
        return {
            "rows": self._rows,
            "revision": self._editing.modified_at.isoformat() if self._editing else "",
            "entry_id": self._editing.entry_id if self._editing else "",
            "url": self._url() if self._address else "",
            "connection": {
                "address": self._address,
                **{
                    k: self._pending[k]
                    for k in (
                        CONF_TITLE,
                        CONF_DELIVERY_MODE,
                        CONF_HTTP_SLUG,
                        CONF_OUTPUT_PATH,
                    )
                },
            },
        }

    async def _panel_start(self, draft):
        if self._editing and draft.revision != self._editing.modified_at.isoformat():
            return self.async_abort(reason="stale_edit")
        self._rows = draft.rows
        self._panel_draft = draft
        menu = await self.async_step_rotation()
        if not draft.connection:
            return menu if self._editing else self.async_abort(reason="address_invalid")
        settings = draft.connection
        return await self._destination(
            settings[CONF_DELIVERY_MODE],
            {
                CONF_TITLE: settings[CONF_TITLE],
                "address": settings["address"],
                "advanced": settings,
            },
        )

    def _draft(self):
        data = dict(self._pending)
        data[CONF_FRAME_COUNT] = len(self._rows)
        for i, row in enumerate(self._rows, 1):
            for key, value in row.items():
                data[frame_key(i, key)] = value
        for i in range(len(self._rows) + 1, self._count + 1):
            for key, value in DEFAULT_FRAMES[i - 1].items():
                data[frame_key(i, key)] = False if key == CONF_ENABLED else value
        return data

    def _snapshot(self):
        entry = self.hass.config_entries.async_get_entry(self._editing.entry_id)
        if entry is not self._editing:
            return None
        return (
            entry.title,
            deepcopy(dict(entry.data)),
            deepcopy(dict(entry.options)),
            entry.modified_at,
        )

    def _new_file(self, data):
        return data[CONF_DELIVERY_MODE] == DELIVERY_MODE_FILE and (
            not self._editing
            or self._original[CONF_DELIVERY_MODE] != DELIVERY_MODE_FILE
            or self._original[CONF_OUTPUT_PATH] != data[CONF_OUTPUT_PATH]
        )

    async def _check_target(self, data: dict[str, Any]) -> Path | None:
        exclude = self._editing.entry_id if self._editing else None
        if data[CONF_DELIVERY_MODE] == DELIVERY_MODE_HTTP:
            for entry in self.hass.config_entries.async_entries(DOMAIN):
                if entry.entry_id == exclude:
                    continue
                other = _entry_config(entry)
                if other.get(CONF_DELIVERY_MODE) == DELIVERY_MODE_HTTP and data[
                    CONF_HTTP_SLUG
                ] in {_http_slug_from_config(other, entry.entry_id), entry.entry_id}:
                    raise vol.Invalid("http_slug_not_unique")
            return
        try:
            return await async_checked_target(
                self.hass, data[CONF_OUTPUT_PATH], exclude
            )
        except (ValueError, RuntimeError, OSError) as err:
            if str(err) == "output_path_not_unique":
                raise vol.Invalid("output_path_not_unique") from err
            raise vol.Invalid("output_path_invalid") from err

    async def async_step_add(self, user_input=None):
        """Pick only the content. The feed address is generated independently."""
        errors = {}
        left = MAX_FRAME_COUNT - len(self._rows)
        if user_input is not None:
            sources = list(user_input.get("sources", []))
            if user_input.get("clock"):
                sources.append(None)
            if not sources:
                errors["base"] = "choose_source"
            elif len(sources) > left:
                errors["base"] = "too_many"
            else:
                for source in sources:
                    row = dict(DEFAULT_FRAMES[0])
                    row[CONF_ENABLED] = True
                    row[CONF_ENTITY_ID] = source or ""
                    row.update(
                        _suggest(self.hass.states.get(source))
                        if source
                        else FRAME_PRESET_VALUES["clock"]
                    )
                    self._rows.append(row)
                return await self.async_step_rotation()
        return self.async_show_form(
            step_id="add",
            last_step=False,
            errors=errors,
            description_placeholders={"left": str(left)},
            data_schema=vol.Schema(
                {
                    vol.Optional("sources"): EntitySelector(
                        EntitySelectorConfig(multiple=True)
                    ),
                    vol.Optional("clock", default=False): BooleanSelector(),
                }
            ),
        )

    def _summary(self, index):
        """Describe a reading with the same rendering rules as a published feed."""
        row = self._rows[index - 1]
        clock = _frame_uses_current_time(row)
        entity = row[CONF_ENTITY_ID]
        state = self.hass.states.get(entity) if entity and not clock else None
        name = state.name if state else entity
        rendered = render_frame(self.hass, row)
        info = {
            "name": name,
            "duration": f"{row[CONF_DURATION] / 1000:g}",
            "icon": str(row[CONF_ICON] or (DEFAULT_TIME_ICON if clock else "–")),
        }
        if not row[CONF_ENABLED]:
            status = "disabled"
        elif clock:
            status = "clock"
        elif state is None:
            status = "missing" if entity else "blank"
        elif _is_empty_state(state.state):
            status = "unavailable"
        elif not rendered and _is_zero_state(state.state):
            status = "zero"
        else:
            status = "normal"
        if rendered:
            info["value"] = " ".join(rendered["text"].splitlines())
            if (
                status == "normal"
                and row[CONF_FORMAT] != FORMAT_RAW
                and rendered["text"] == row[CONF_PREFIX] + "--" + row[CONF_SUFFIX]
            ):
                status = "invalid"
        return status, info, bool(rendered)

    async def async_step_rotation(self, user_input=None):
        request = current_request.get()
        preferred = request.headers.get("Accept-Language", "") if request else ""
        language = (
            self.context.get("language")
            or preferred.split(",")[0].split("-")[0]
            or self.hass.config.language
        )
        if language not in ("de", "en"):
            language = self.hass.config.language
        translations = await async_get_translations(
            self.hass, language, "selector", [DOMAIN]
        )

        def word(key):
            return translations.get(
                f"component.{DOMAIN}.selector.status.options.{key}", key
            )

        self._words = {
            key: word(key)
            for key in (
                "old_file",
                "changed_source",
                "hidden",
                "missing",
                "disabled",
                "zero",
                "unavailable",
                "blank",
                "invalid",
                "custom",
                "default",
                "none",
                "place",
            )
        }
        self._icon_labels = {
            str(FRAME_PRESET_VALUES[key][CONF_ICON]): word(key)
            for key in ("clock", "power", "battery_percent", "temperature")
        }
        self._directions = {-1: word("up"), 0: word("current_slot"), 1: word("down")}
        self._names = {}
        labels = {}
        visible = 0
        menu = []
        for i in range(1, len(self._rows) + 1):
            status, info, shown = self._summary(i)
            visible += shown
            key = f"row_{i}"
            menu.append(key)
            labels[key] = (
                word("clock") if status == "clock" else info["name"] or word("blank")
            )
            self._names[i] = labels[key]
            parts = []
            if shown:
                parts.append(info["value"][:100])
            if status not in ("normal", "clock", "blank"):
                parts.append(word(status))
            if not shown:
                parts.append(word("hidden"))
            else:
                parts.append(info["duration"] + " s")
                if info["icon"] != "–":
                    parts.append(
                        self._icon_labels.get(info["icon"], "Icon " + info["icon"])
                    )
            labels[f"detail_{i}"] = " · ".join(parts)
        if len(self._rows) < MAX_FRAME_COUNT:
            menu.append("add")
        if len(self._rows) > 1:
            menu.append("remove")
        menu.extend(["refresh", "connection"])
        if self._editing:
            menu.append("save")
        else:
            menu.insert(0, menu.pop())
        labels["draft"] = (
            word("draft")
            if not self._editing or self._draft() != self._original
            else ""
        )
        labels["access"] = word(self._pending[CONF_DELIVERY_MODE])
        labels["count"] = str(visible)
        labels["total"] = str(len(self._rows))
        return self.async_show_menu(
            step_id="rotation" if visible else "empty",
            menu_options=menu,
            description_placeholders=labels,
        )

    async def async_step_refresh(self, user_input=None):
        return await self.async_step_rotation()

    async def _open(self, index):
        self._before = list(self._rows)
        self._opening_source = self._rows[index - 1][CONF_ENTITY_ID]
        self._index = index
        return await self.async_step_edit()

    async def async_step_row_1(self, user_input=None):
        return await self._open(1)

    async def async_step_row_2(self, user_input=None):
        return await self._open(2)

    async def async_step_row_3(self, user_input=None):
        return await self._open(3)

    async def async_step_row_4(self, user_input=None):
        return await self._open(4)

    async def async_step_row_5(self, user_input=None):
        return await self._open(5)

    async def async_step_row_6(self, user_input=None):
        return await self._open(6)

    async def async_step_row_7(self, user_input=None):
        return await self._open(7)

    async def async_step_row_8(self, user_input=None):
        return await self._open(8)

    async def async_step_edit(self, user_input=None):
        row = self._rows[self._index - 1]
        clock = _frame_uses_current_time(row)
        if user_input is not None:
            changed = dict(row)
            details = user_input.get("details", {})
            if not clock:
                changed[CONF_FORMAT] = user_input[CONF_FORMAT]
            if "details" in user_input:
                for key in (CONF_PREFIX, CONF_SUFFIX):
                    changed[key] = details.get(key, "")
            changed.update(details)
            changed[CONF_DURATION] = round(user_input[CONF_DURATION] * 1000)
            custom = user_input[CONF_ICON] == "custom"
            if not custom:
                changed[CONF_ICON] = int(user_input[CONF_ICON])
            changed[CONF_ENABLED] = user_input.get(CONF_ENABLED, True)
            if not clock:
                entity = user_input.get("source", "")
                changed[CONF_ENTITY_ID] = entity
            self._rows.pop(self._index - 1)
            self._index = int(user_input.get("position", self._index))
            self._rows.insert(self._index - 1, changed)
            if custom:
                return await self.async_step_custom_icon()
            return await self.async_step_review()
        schema = {}
        if not clock:
            source = row[CONF_ENTITY_ID]
            field = (
                vol.Required("source", default=source)
                if source
                else vol.Optional("source")
            )
            schema[field] = EntitySelector()
        icons = dict(self._icon_labels)
        if clock:
            icons.pop(str(DEFAULT_TIME_ICON))
            icons[
                str(DEFAULT_TIME_ICON if row[CONF_ICON] == DEFAULT_TIME_ICON else 0)
            ] = self._words["default"]
        else:
            icons["0"] = self._words["none"]
        options = [{"value": value, "label": label} for value, label in icons.items()]
        if str(row[CONF_ICON]) not in icons:
            options.append(
                {"value": str(row[CONF_ICON]), "label": f"#{row[CONF_ICON]}"}
            )
        options.append({"value": "custom", "label": self._words["custom"]})
        schema[vol.Required(CONF_ICON, default=str(row[CONF_ICON]))] = SelectSelector(
            SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
        )
        if not clock:
            schema[vol.Required(CONF_FORMAT, default=row[CONF_FORMAT])] = _choice(
                [f for f in FORMAT_OPTIONS if f != FORMAT_TIME], "value_format"
            )
        schema[vol.Required(CONF_DURATION, default=row[CONF_DURATION] / 1000)] = (
            _number(1, 10, 0.5, "s")
        )
        if len(self._rows) > 1:
            positions = []
            for slot in range(1, len(self._rows) + 1):
                direction = self._directions.get(slot - self._index, "")
                label = f"{self._words['place']} {slot}"
                if direction:
                    label += f" · {direction}"
                positions.append({"value": str(slot), "label": label})
            schema[vol.Required("position", default=str(self._index))] = SelectSelector(
                SelectSelectorConfig(
                    options=positions, mode=SelectSelectorMode.DROPDOWN
                )
            )
        if not row[CONF_ENABLED]:
            schema[vol.Optional(CONF_ENABLED, default=False)] = BooleanSelector()
        fields = {}
        if not clock:
            fields[vol.Required(CONF_HIDE_WHEN, default=row[CONF_HIDE_WHEN])] = _choice(
                HIDE_WHEN_OPTIONS, "hide_when"
            )
        for key in [CONF_PREFIX, CONF_SUFFIX]:
            fields[vol.Optional(key, description={"suggested_value": row[key]})] = (
                TextSelector()
            )
        schema[vol.Optional("details")] = section(
            vol.Schema(fields), {"collapsed": True}
        )
        return self.async_show_form(
            step_id="edit",
            data_schema=vol.Schema(schema),
            last_step=False,
            description_placeholders=await self._preview(),
        )

    async def _preview(self):
        status, info, shown = self._summary(self._index)
        row = self._rows[self._index - 1]
        icon = row[CONF_ICON] or (
            DEFAULT_TIME_ICON if _frame_uses_current_time(row) else 0
        )
        value = info["value"] if shown else self._words["hidden"]
        image = await self.hass.async_add_executor_job(
            display_preview, value, icon if shown else 0
        )
        return {
            "display": image,
            "source": _inline(
                self._icon_labels[str(DEFAULT_TIME_ICON)]
                if _frame_uses_current_time(row)
                else info["name"] or self._words["blank"]
            ),
            "text": _inline(value),
            "reason": self._words.get(status, ""),
            "seconds": info["duration"],
            "slot": str(self._index),
            "total": str(len(self._rows)),
        }

    async def async_step_custom_icon(self, user_input=None):
        row = self._rows[self._index - 1]
        if user_input is not None and float(user_input[CONF_ICON]).is_integer():
            row[CONF_ICON] = int(user_input[CONF_ICON])
            return await self.async_step_review()
        return self.async_show_form(
            step_id="custom_icon",
            errors={CONF_ICON: "invalid_icon"} if user_input is not None else {},
            last_step=False,
            data_schema=vol.Schema(
                {vol.Required(CONF_ICON, default=row[CONF_ICON]): _number(0, 999999)}
            ),
            description_placeholders={"gallery": GALLERY},
        )

    async def async_step_review(self, user_input=None):
        row = self._rows[self._index - 1]
        menu = ["rotation", "edit"]
        if row[CONF_ICON] or _frame_uses_current_time(row):
            menu.append("icon")
        menu.append("discard")
        preview = await self._preview()
        preview["changed"] = (
            self._words["changed_source"]
            if row[CONF_ENTITY_ID] != self._opening_source
            else ""
        )
        return self.async_show_menu(
            step_id="review",
            menu_options=menu,
            description_placeholders=preview,
        )

    async def async_step_discard(self, user_input=None):
        self._rows = self._before
        return await self.async_step_rotation()

    async def async_step_icon(self, user_input=None):
        icon = int(self._rows[self._index - 1][CONF_ICON]) or DEFAULT_TIME_ICON
        image = await async_thumbnail(self.hass, icon)
        return self.async_show_menu(
            step_id="icon" if image else "no_icon",
            menu_options=["review", "edit", "discard"],
            description_placeholders={
                "icon": str(icon),
                "image": image,
                "gallery": GALLERY,
            },
        )

    async_step_no_icon = async_step_icon

    async def async_step_remove(self, user_input=None):
        if user_input is not None:
            self._rows.pop(int(user_input["item"]) - 1)
            return await self.async_step_rotation()
        options = [
            {"value": str(i), "label": f"{i}. {self._names[i]}"}
            for i in range(1, len(self._rows) + 1)
        ]
        return self.async_show_form(
            step_id="remove",
            last_step=False,
            data_schema=vol.Schema(
                {
                    vol.Required("item"): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    def _url(self):
        if self._pending[CONF_DELIVERY_MODE] == DELIVERY_MODE_HTTP:
            return f"{self._address}{HTTP_VIEW_BASE}/{self._pending[CONF_HTTP_SLUG]}"
        return (
            self._address
            + "/local/"
            + quote(self._pending[CONF_OUTPUT_PATH].removeprefix("www/"))
        )

    async def async_step_connection(self, user_input=None):
        if self._editing and not self._address:
            return self.async_show_menu(
                step_id="missing_address", menu_options=["file", "http", "rotation"]
            )
        return self.async_show_menu(
            step_id="current" if self._editing else "connection",
            menu_options=["file", "http", "rotation"],
            description_placeholders={"url": self._url()},
        )

    async def async_step_file(self, user_input=None):
        return await self._destination(DELIVERY_MODE_FILE, user_input)

    async def async_step_http(self, user_input=None):
        return await self._destination(DELIVERY_MODE_HTTP, user_input)

    async def _destination(self, mode, user_input, errors=None):
        data = self._pending
        file = mode == DELIVERY_MODE_FILE
        target = CONF_OUTPUT_PATH if file else CONF_HTTP_SLUG
        errors = errors or {}
        if user_input is not None:
            advanced = user_input.get("advanced", {})
            address = _origin(
                user_input.get("address", advanced.get("address", self._address))
            )
            try:
                if not address:
                    raise vol.Invalid("address_invalid")
                raw = advanced.get(target, data[target])
                path = (
                    _normalize_output_path(raw) if file else _normalize_http_slug(raw)
                )
                candidate = {
                    **data,
                    CONF_DELIVERY_MODE: mode,
                    CONF_TITLE: _normalize_title(user_input[CONF_TITLE]),
                    target: path,
                    "display_origin": address
                    if address != self._detected_address
                    else "",
                }
                await self._check_target(candidate)
            except vol.Invalid as err:
                errors["base"] = str(err)
            else:
                self._pending = candidate
                self._address = address
                return await self.async_step_confirm()
        supplied = user_input or {}
        advanced = supplied.get("advanced", {})
        schema = {
            vol.Required(
                CONF_TITLE, default=supplied.get(CONF_TITLE, data[CONF_TITLE])
            ): TextSelector()
        }
        suggestion = advanced.get(target, data[target])
        if file and errors.get("base") in ("file_exists", "output_path_not_unique"):
            full = Path(self.hass.config.path(_normalize_output_path(suggestion)))
            occupied = {
                Path(
                    self.hass.config.path(
                        _entry_config(entry).get(CONF_OUTPUT_PATH, DEFAULT_OUTPUT_PATH)
                    )
                )
                for entry in self.hass.config_entries.async_entries(DOMAIN)
            }
            free = await self.hass.async_add_executor_job(_free_path, full, occupied)
            suggestion = PurePosixPath(suggestion).with_name(free).as_posix()
            if hasattr(self, "_panel_draft"):
                self._panel_draft.path_suggestion = suggestion
        address = supplied.get("address", advanced.get("address", self._address))
        advanced = {vol.Required(target, default=suggestion): TextSelector()}
        if not self._address:
            schema[
                vol.Required("address", description={"suggested_value": address})
            ] = TextSelector()
        else:
            advanced[vol.Required("address", default=address)] = TextSelector()
        schema[vol.Optional("advanced")] = section(
            vol.Schema(advanced), {"collapsed": bool(self._address and not errors)}
        )
        return self.async_show_form(
            step_id=mode, data_schema=vol.Schema(schema), last_step=False, errors=errors
        )

    async def async_step_confirm(self, user_input=None):
        mode = self._pending[CONF_DELIVERY_MODE]
        warning = ""
        if (
            self._editing
            and self._original[CONF_DELIVERY_MODE] == DELIVERY_MODE_FILE
            and (
                mode != DELIVERY_MODE_FILE
                or self._pending[CONF_OUTPUT_PATH] != self._original[CONF_OUTPUT_PATH]
            )
        ):
            warning = (
                self._words["old_file"]
                + " "
                + _inline(self._original[CONF_OUTPUT_PATH])
            )
        return self.async_show_menu(
            step_id="confirm_" + mode,
            menu_options=["save", "connection", "rotation"],
            description_placeholders={"url": self._url(), "warning": warning},
        )

    async_step_empty = async_step_rotation
    async_step_current = async_step_connection
    async_step_missing_address = async_step_connection
    async_step_confirm_file = async_step_confirm
    async_step_confirm_http = async_step_confirm

    async def async_step_save(self, user_input=None):
        data = self._draft()
        if (
            self._editing
            and any(
                data[k] != self._original[k]
                for k in (CONF_DELIVERY_MODE, CONF_OUTPUT_PATH, CONF_HTTP_SLUG)
            )
            and self.cur_step["step_id"] in ("rotation", "empty")
        ):
            return await self.async_step_confirm()
        async with _commit_lock(self.hass), AsyncExitStack() as stack:
            if self._editing:
                writer = _writers(self.hass).get(self._editing.entry_id)
                if writer:
                    await stack.enter_async_context(writer.publication_lock)
                if self._snapshot() != self._revision:
                    return self.async_abort(reason="stale_edit")
            return await self._commit(data)

    async def _commit(self, data):
        try:
            target = await self._check_target(data)
            if self._editing and self._snapshot() != self._revision:
                return self.async_abort(reason="stale_edit")
            if target is not None and self._new_file(data):
                # Empty reservation contains no readings. HA setup publishes the feed.
                await self.hass.async_add_executor_job(_reserve_file, target)
        except FileExistsError:
            return await self._destination(
                DELIVERY_MODE_FILE, None, {"base": "file_exists"}
            )
        except OSError:
            return await self._destination(
                DELIVERY_MODE_FILE, None, {"base": "write_failed"}
            )
        except vol.Invalid as err:
            return await self._destination(
                data[CONF_DELIVERY_MODE], None, {"base": str(err)}
            )
        if self._editing:
            if self._snapshot() != self._revision:
                return self.async_abort(reason="stale_edit")
            if self._editing.title != data[CONF_TITLE]:
                self.hass.config_entries.async_update_entry(
                    self._editing, title=data[CONF_TITLE]
                )
            return self.async_create_entry(data=data)
        return self.async_create_entry(
            title=data[CONF_TITLE],
            data=data,
            description=data[CONF_DELIVERY_MODE],
            description_placeholders={"url": self._url()},
        )


class LaMetricMyDataDIYConfigFlow(_FeedSteps, config_entries.ConfigFlow, domain=DOMAIN):
    """Create a rotation before choosing its delivery settings."""

    VERSION = 1
    MINOR_VERSION = 4

    @staticmethod
    def async_get_options_flow(config_entry):
        return LaMetricMyDataDIYOptionsFlow(config_entry)

    async def async_step_user(self, user_input=None):
        self._begin()
        if user_input and isinstance(user_input.get("_panel"), PanelDraft):
            return await self._panel_start(user_input["_panel"])
        return await self.async_step_add(user_input)


class LaMetricMyDataDIYOptionsFlow(_FeedSteps, config_entries.OptionsFlow):
    """Open the existing rotation directly."""

    def __init__(self, config_entry):
        self._editing = config_entry

    async def async_step_init(self, user_input=None):
        self._begin()
        if user_input and isinstance(user_input.get("_panel"), PanelDraft):
            return await self._panel_start(user_input["_panel"])
        return await self.async_step_rotation()

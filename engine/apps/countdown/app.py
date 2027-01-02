from __future__ import annotations

import calendar
import logging
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from PIL import Image, ImageFilter

from canvas.base import Canvas
from app_base import DisplayApp
from apps.countdown.backgrounds import BACKGROUNDS, BUSY_BACKGROUNDS
from grid import SizeConstraints
from libraries.canvas_utils.library import blit, parse_color
from libraries.text_renderer.library import render_text, can_fit_text, draw_status_message
from libraries.location.library import LocationLibrary
from libraries.timezones.library import resolve_zone
from libraries.holidays.library import (
    holiday_icon_img,
    holiday_icons,
    holiday_name,
    list_holidays,
    next_anniversary,
    next_occurrence,
)

logger = logging.getLogger(__name__)

_HOLIDAY_OPTIONS: list[dict[str, Any]] = list_holidays()
_HOLIDAY_ENUM: list[str] = ["none"] + [h["id"] for h in _HOLIDAY_OPTIONS]
_HOLIDAY_LABELS: dict[str, str] = {"none": "None (custom event)"}
_HOLIDAY_LABELS.update({h["id"]: h["name"] for h in _HOLIDAY_OPTIONS})

_BIRTHDAY = "birthday"  # catalog entry whose date comes from the user

# Full-screen background animations offered per holiday; the first is the default.
_HOLIDAY_BACKGROUNDS: dict[str, list[str]] = {
    _BIRTHDAY: ["confetti", "fireworks"],
    "new_year": ["confetti", "fireworks"],
    "valentines": ["hearts"],
    "st_patricks": ["clovers"],
    "easter": ["easter"],
    "mardi_gras": ["mardi_gras_confetti"],
    "memorial_day": ["waving_flag"],
    "independence_day": ["fireworks", "waving_flag"],
    "bastille_day": ["waving_french_flag"],
    "halloween": ["halloween_mix", "ghosts", "witches", "bats", "skulls"],
    "day_of_the_dead": ["sugar_skulls"],
    "christmas": ["snow", "stars"],
}

_DEFAULT_POST_DURATION: dict[str, int] = {"days": 1}
# Units of the duration settings, with a cap that keeps date arithmetic in range.
_DURATION_LIMITS: dict[str, int] = {
    "years": 100, "months": 1200, "days": 36500, "hours": 876_000, "minutes": 52_560_000, "seconds": 3_153_600_000,
}

_UNIT_ORDER: list[str] = ["years", "days", "hours", "minutes", "seconds"]
_UNIT_SECONDS: dict[str, int] = {"days": 86400, "hours": 3600, "minutes": 60, "seconds": 1}
_UNIT_SUFFIX: dict[str, str] = {"years": "y", "days": "d", "hours": "h", "minutes": "m", "seconds": "s"}


_TEXT_SHADE = 205  # how far (of 255) a busy background is dimmed behind the text

_ROTATE = "rotate"  # graphic choice that cycles through all of a holiday's icons
_DEFAULT_ROTATE_SECONDS = 6.0


def _holiday_field_properties() -> dict[str, Any]:
    """`<holiday_id>_icon` and `_background` enum fields for holidays that have them.

    Each is shown only when that holiday is selected (`x-show-if`) — sidesteps
    the lack of cascading/dependent enums in AppForm with one small field per
    holiday, generated straight from the curated dataset.
    """
    fields: dict[str, Any] = {}
    for entry in _HOLIDAY_OPTIONS:
        icons = entry.get("icons")
        if icons:
            fields[f"{entry['id']}_icon"] = {
                "type": "string",
                "title": f"{entry['name']} graphic",
                "enum": [ic["id"] for ic in icons] + [_ROTATE, "none"],
                "x-enum-labels": {
                    **{ic["id"]: ic["label"] for ic in icons},
                    _ROTATE: "Rotate through all",
                    "none": "None",
                },
                "x-show-if": {"field": "holiday", "equals": entry["id"]},
                "default": icons[0]["id"],
            }
        backgrounds = _HOLIDAY_BACKGROUNDS.get(entry["id"])
        if backgrounds:
            fields[f"{entry['id']}_background"] = {
                "type": "string",
                "title": "Background animation",
                "enum": [*backgrounds, "none"],
                "x-enum-labels": {**{b: BACKGROUNDS[b][0] for b in backgrounds}, "none": "None"},
                "x-show-if": {"field": "holiday", "equals": entry["id"]},
                "default": backgrounds[0],
            }
    return fields


def _parse_duration(raw: Any, default: dict[str, int]) -> dict[str, int]:
    """A duration setting, e.g. {"days": 30}, with bad or missing units as 0."""
    source = raw if isinstance(raw, dict) else default
    duration = {}
    for unit, limit in _DURATION_LIMITS.items():
        try:
            duration[unit] = max(0, min(limit, int(source.get(unit) or 0)))
        except (TypeError, ValueError, OverflowError):
            duration[unit] = 0
    return duration


def _shift(when: datetime, duration: dict[str, int], sign: int) -> datetime:
    """`when` moved by `duration`, later (sign=1) or earlier (sign=-1).

    Years and months follow the calendar; a month without the day uses its last one.
    """
    months = when.year * 12 + when.month - 1 + sign * (12 * duration["years"] + duration["months"])
    year, month = divmod(months, 12)
    day = min(when.day, calendar.monthrange(year, month + 1)[1])
    rest = timedelta(**{unit: duration[unit] for unit in ("days", "hours", "minutes", "seconds")})
    return when.replace(year=year, month=month + 1, day=day) + sign * rest


def _clip_text(text: str, size: int, max_w: int) -> str:
    while text:
        if render_text(text, (255, 255, 255), size).width <= max_w:
            return text
        text = text[:-1]
    return ""


def _fit_size(sample: str, max_size: int, max_width: int, min_size: int = 6) -> int:
    """Largest font size <= max_size at which `sample` fits within max_width."""
    size = max(min_size, max_size)
    while size > min_size and not can_fit_text(max_width, size, sample):
        size -= 1
    return size


def _dim(color: tuple[int, int, int], factor: float = 0.6) -> tuple[int, int, int]:
    return tuple(max(0, int(c * factor)) for c in color)  # type: ignore[return-value]


def _decompose(now: datetime, target: datetime, units: list[str]) -> list[tuple[str, int]]:
    """Break `target - now` into the selected units, coarsest first.

    The largest selected unit absorbs every coarser unit that *isn't*
    selected — e.g. `units=["hours","minutes"]` on a 3-day delta yields
    `[("hours", 74), ("minutes", 12)]`, not days+hours+minutes. "years" is
    handled calendar-aware (via repeated `replace(year=...)`, with a Feb-29
    fallback to Feb 28) so a delta of "exactly one year" reads as `1y 0d`
    rather than an off-by-one approximation from fixed-length arithmetic.
    """
    selected = [u for u in _UNIT_ORDER if u in units] or ["days"]

    parts: list[tuple[str, int]] = []
    cursor = now
    if "years" in selected:
        years = 0
        while True:
            try:
                candidate = cursor.replace(year=cursor.year + 1)
            except ValueError:
                candidate = cursor.replace(month=2, day=28, year=cursor.year + 1)
            if candidate > target:
                break
            cursor = candidate
            years += 1
        parts.append(("years", years))

    sub_units = [u for u in selected if u != "years"]
    remaining = max(0, int((target - cursor).total_seconds()))

    if sub_units:
        for unit in sub_units:
            unit_seconds = _UNIT_SECONDS[unit]
            value, remaining = divmod(remaining, unit_seconds) if unit != sub_units[-1] else (remaining // unit_seconds, 0)
            parts.append((unit, value))
    elif not parts:
        parts.append(("seconds", remaining))

    return parts


def _format_countdown(parts: list[tuple[str, int]]) -> str:
    """Render decomposed parts compactly, e.g. "1y 32d 04h 12m".

    Sub-day units are zero-padded; leading zero-valued units are dropped
    (but at least one — the smallest selected — is always kept).
    """
    trimmed = list(parts)
    while len(trimmed) > 1 and trimmed[0][1] == 0:
        trimmed = trimmed[1:]

    chunks = []
    for unit, value in trimmed:
        suffix = _UNIT_SUFFIX[unit]
        if unit in ("years", "days"):
            chunks.append(f"{value}{suffix}")
        else:
            chunks.append(f"{value:02d}{suffix}")
    return " ".join(chunks)


class CountdownApp(DisplayApp):
    id: ClassVar[str] = "countdown"
    name: ClassVar[str] = "Countdown"
    description: ClassVar[str] = (
        "A live countdown to a holiday, a birthday or a custom event — pick from a curated "
        "world-holiday catalog (each with its own animated graphics) or "
        "set your own name, date, and colors"
    )
    icon: ClassVar[str] = (Path(__file__).parent / "icon.svg").read_text()
    libraries: ClassVar[list[str]] = ["holidays", "location"]
    hides_itself: ClassVar[bool] = True  # see should_display
    size_constraints: ClassVar[SizeConstraints] = SizeConstraints(min_width=64, min_height=32)
    global_config_schema: ClassVar[dict[str, Any]] = {}
    config_schema: ClassVar[dict[str, Any]] = {
        "type": "object",
        "title": "Countdown",
        "properties": {
            "holiday": {
                "type": "string",
                "title": "Holiday",
                "description": "Pick a holiday or a birthday, or choose None to set up a custom event below",
                "enum": _HOLIDAY_ENUM,
                "x-enum-labels": _HOLIDAY_LABELS,
                "default": "none",
            },
            "event_name": {
                "type": "string",
                "title": "Event name",
                "default": "",
                "x-show-if": {"field": "holiday", "equals": "none"},
            },
            "target_datetime": {
                "type": "string",
                "title": "Event date & time",
                "x-input-type": "datetime",
                "default": "",
                "x-show-if": {"field": "holiday", "equals": "none"},
            },
            "birthday_name": {
                "type": "string",
                "title": "Whose birthday (optional)",
                "default": "",
                "x-show-if": {"field": "holiday", "equals": _BIRTHDAY},
            },
            "birthday_date": {
                "type": "string",
                "title": "Birthday (repeats every year)",
                "x-input-type": "date",
                "default": "",
                "x-show-if": {"field": "holiday", "equals": _BIRTHDAY},
            },
            **_holiday_field_properties(),
            "graphic_seconds": {
                "type": "number",
                "title": "Seconds per graphic",
                "description": "How long each holiday graphic shows when set to rotate through all",
                "default": _DEFAULT_ROTATE_SECONDS,
                "minimum": 1,
            },
            "units": {
                "type": "array",
                "title": "Granularity",
                "description": "Which time units appear in the countdown breakdown",
                "items": {"type": "string", "enum": _UNIT_ORDER},
                "x-input-type": "multi-select",
                "x-enum-labels": {
                    "years": "Years", "days": "Days", "hours": "Hours",
                    "minutes": "Minutes", "seconds": "Seconds",
                },
                "default": ["days", "hours", "minutes"],
            },
            "minimum_countdown": {
                "type": "object",
                "title": "Minimum countdown",
                "description": (
                    "Only show this module once the event is at most this far away. "
                    "Leave everything at 0 to always show it."
                ),
                "x-input-type": "duration",
                "x-duration-units": list(_DURATION_LIMITS),
                "default": {},
            },
            "post_duration": {
                "type": "object",
                "title": "Keep showing after the event for",
                "description": (
                    "Counted from the moment the event starts (midnight for holidays and birthdays). "
                    "After that a holiday or birthday counts down to its next occurrence, "
                    "and a custom event is no longer shown."
                ),
                "x-input-type": "duration",
                "x-duration-units": list(_DURATION_LIMITS),
                "default": _DEFAULT_POST_DURATION,
            },
            "text_color": {
                "type": "string",
                "title": "Text color",
                "x-input-type": "color",
                "default": "#C8C8C8",
            },
            "countdown_color": {
                "type": "string",
                "title": "Countdown color",
                "x-input-type": "color",
                "default": "#FF6B6B",
            },
            "refresh_interval": {
                "type": "number",
                "title": "Refresh interval (s)",
                "default": 3600,
                "minimum": 60,
            },
            "debug": {
                "type": "boolean",
                "title": "Debug mode (sample event)",
                "default": False,
            },
        },
    }

    def __init__(
        self,
        config: dict[str, Any],
        canvas: Canvas,
        global_config: dict[str, Any] | None = None,
        library_configs: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(config, canvas, global_config, library_configs)
        self._event_name: str = ""
        self._target_dt: datetime | None = None
        # For yearly events: the first occurrence on or after a given day.
        self._next_from: Callable[[datetime], datetime | None] | None = None
        self._icon_id: str | None = None
        self._rotation: list[str] = []  # icon ids to cycle through; empty = just _icon_id
        self._background: str | None = None  # BACKGROUNDS id drawn behind everything
        self._greeting: list[str] = []  # shown with the graphic on the day itself
        self._resolved: bool = False
        self._fetched_once: bool = False
        self._tz_key: tuple[float, float, str] | None = None
        self._tz: ZoneInfo | None = None

    # ── Timezone resolution ─────────────────────────────────────────────────────

    def _get_user_tz(self) -> ZoneInfo | None:
        """Return the user's timezone, re-resolving only when location changes.

        Mirrors `_get_user_tz` in `apps/sports/app.py` — needed so a custom
        event's naive "local wall-clock" datetime, and a holiday's "midnight
        on date X", are both interpreted in the *user's* zone rather than the
        server's or UTC.
        """
        loc_cfg = self.library_configs.get("location", {}).get("location", {})
        lat = float(loc_cfg.get("latitude", 0.0)) if isinstance(loc_cfg, dict) else 0.0
        lon = float(loc_cfg.get("longitude", 0.0)) if isinstance(loc_cfg, dict) else 0.0
        stored_tz = str(loc_cfg.get("timezone") or "") if isinstance(loc_cfg, dict) else ""

        # The stored timezone is part of the key so a config update that only
        # adds/changes the timezone (same pin) invalidates the cache too.
        key = (lat, lon, stored_tz)
        if key == self._tz_key:
            return self._tz

        self._tz_key = key
        if lat == 0.0 and lon == 0.0:
            self._tz = None
            return None

        location_lib = LocationLibrary(self.library_configs.get("location", {}))
        tz_name = location_lib.get_timezone()
        tz = resolve_zone(tz_name) if tz_name else None
        if tz is None:
            logger.warning(
                "No IANA timezone resolved for location (%.4f, %.4f) (got %r); "
                "falling back to UTC",
                lat, lon, tz_name,
            )
        self._tz = tz
        return self._tz

    # ── Data fetching ────────────────────────────────────────────────────────────

    async def fetch_data(self) -> None:
        """Resolve the (effectively static) event name/target/icon.

        Does *not* compute "now" for the live countdown — `render_frame`
        snapshots a fresh `datetime.now()` every frame for that, exactly like
        `world_clock` resolves its city list here while ticking the clock there.
        """
        self._fetched_once = True
        self._rotation = []
        self._greeting = []
        self._background = None
        self._next_from = None

        if self.config.get("debug", False):
            self._event_name = "Sample Event"
            self._target_dt = datetime.now(timezone.utc) + timedelta(days=3, hours=7, minutes=15)
            self._icon_id = None
            self._resolved = True
            return

        tz = self._get_user_tz() or timezone.utc
        holiday_id = str(self.config.get("holiday") or "none")

        if holiday_id != "none":
            self._background = self._chosen_background(holiday_id)
            if holiday_id == _BIRTHDAY:
                self._resolve_birthday(datetime.now(tz))
            else:
                self._event_name = holiday_name(holiday_id)
                self._next_from = lambda day: next_occurrence(holiday_id, day)
                self._target_dt = self._current_occurrence(datetime.now(tz))
            self._resolved = self._target_dt is not None

            icons = holiday_icons(holiday_id)
            chosen = str(self.config.get(f"{holiday_id}_icon") or "")
            if icons and chosen != "none":
                valid_ids = [ic["id"] for ic in icons]
                self._rotation = valid_ids if chosen == _ROTATE else []
                self._icon_id = chosen if chosen in valid_ids else valid_ids[0]
            else:
                self._icon_id = None
            return

        self._event_name = str(self.config.get("event_name") or "").strip() or "Countdown"
        self._icon_id = None

        raw = str(self.config.get("target_datetime") or "").strip()
        try:
            self._target_dt = datetime.fromisoformat(raw).replace(tzinfo=tz)
            self._resolved = True
        except ValueError:
            self._target_dt = None
            self._resolved = False

    def _chosen_background(self, holiday_id: str) -> str | None:
        options = _HOLIDAY_BACKGROUNDS.get(holiday_id)
        if not options:
            return None
        chosen = self.config.get(f"{holiday_id}_background")
        if chosen == "none":
            return None
        return chosen if chosen in options else options[0]

    def _resolve_birthday(self, now: datetime) -> None:
        name = str(self.config.get("birthday_name") or "").strip()
        self._event_name = f"{name}'s Birthday" if name else holiday_name(_BIRTHDAY)
        self._greeting = ["Happy", "Birthday", f"{name}!"] if name else ["Happy", "Birthday!"]
        try:
            born = date.fromisoformat(str(self.config.get("birthday_date") or "").strip())
        except ValueError:
            self._target_dt = None
            return
        self._next_from = lambda day: next_anniversary(born, day)
        self._target_dt = self._current_occurrence(now)

    # ── When to show ─────────────────────────────────────────────────────────────

    def _shown_until(self, target: datetime) -> datetime:
        return _shift(target, _parse_duration(self.config.get("post_duration"), _DEFAULT_POST_DURATION), 1)

    def _current_occurrence(self, now: datetime) -> datetime | None:
        """A yearly event's last occurrence while that is still to be shown, else its next."""
        assert self._next_from is not None
        post = _parse_duration(self.config.get("post_duration"), _DEFAULT_POST_DURATION)
        target = self._next_from(_shift(now, post, -1))
        while target is not None and self._shown_until(target) <= now:
            target = self._next_from(target + timedelta(days=1))
        # A date table with gaps may only reach the next occurrence from today.
        return target if target is not None else self._next_from(now)

    def _move_on(self) -> None:
        """Once a yearly event's post duration is over, count down to the next one."""
        if self._next_from is None or self._target_dt is None:
            return
        now = datetime.now(self._target_dt.tzinfo)
        if now >= self._shown_until(self._target_dt):
            self._target_dt = self._current_occurrence(now)
            self._resolved = self._target_dt is not None

    async def should_display(self) -> bool:
        """Only from the minimum countdown before the event to the post duration after it.

        Previews while editing ignore this, so the module can still be seen.
        """
        if not self._fetched_once:
            await self.fetch_data()  # local and quick
        self._move_on()
        if self._target_dt is None or self.config.get("debug", False):
            return True
        now = datetime.now(self._target_dt.tzinfo)
        if now >= self._target_dt:
            return now < self._shown_until(self._target_dt)
        minimum = _parse_duration(self.config.get("minimum_countdown"), {})
        return not any(minimum.values()) or now >= _shift(self._target_dt, minimum, -1)

    def _current_icon(self, t: float) -> tuple[str | None, float]:
        """The icon to draw at epoch time `t`, and the time into its animation."""
        if not self._rotation:
            return self._icon_id, t
        try:
            seconds = max(1.0, float(self.config.get("graphic_seconds") or _DEFAULT_ROTATE_SECONDS))
        except (TypeError, ValueError):
            seconds = _DEFAULT_ROTATE_SECONDS
        turn, elapsed = divmod(t, seconds)
        return self._rotation[int(turn) % len(self._rotation)], elapsed

    # ── Rendering ────────────────────────────────────────────────────────────────

    async def render_frame(self) -> None:
        if not self._fetched_once:
            self._draw_message("Loading...")
            return
        self._move_on()
        if not self._resolved or self._target_dt is None:
            self._draw_message("Set event in Settings")
            return

        text_color = parse_color(str(self.config.get("text_color", "#C8C8C8")))
        countdown_color = parse_color(str(self.config.get("countdown_color", "#FF6B6B")))

        tz = self._target_dt.tzinfo or timezone.utc
        now = datetime.now(tz)
        delta = self._target_dt - now

        if delta.total_seconds() <= 0:
            if self._greeting:
                self._draw_greeting(text_color, countdown_color, now.timestamp())
            else:
                self._draw_arrived(text_color, now.timestamp())
            return

        raw_units = self.config.get("units", ["days", "hours", "minutes"])
        units = [str(u) for u in raw_units] if isinstance(raw_units, list) and raw_units else ["days", "hours", "minutes"]
        parts = _decompose(now, self._target_dt, units)
        # Fallback ladder: full breakdown first, then progressively drop the
        # finest units ("3d 07h 15m" -> "3d 07h" -> "3d") for narrow panels.
        candidates = [_format_countdown(parts[:k]) for k in range(len(parts), 0, -1)]
        self._draw_countdown(text_color, countdown_color, candidates, now.timestamp())

    def _draw_countdown(
        self,
        text_color: tuple[int, int, int],
        countdown_color: tuple[int, int, int],
        countdown_strs: list[str],
        t: float,
    ) -> None:
        w, h = self.canvas.width, self.canvas.height
        pad = 2
        img = self._new_frame(t)

        text_x = self._paste_icon(img, pad, t)
        avail_w = max(8, w - text_x - pad)

        name_size = _fit_size(self._event_name, max(8, min(h // 4, 14)), avail_w)
        name_img = render_text(_clip_text(self._event_name, name_size, avail_w), text_color, name_size)

        # First (most detailed) breakdown that actually fits; the coarsest one
        # may still need clipping on truly tiny panels.
        countdown_str = countdown_strs[-1]
        countdown_size = _fit_size(countdown_str, max(10, min(h // 2, 26)), avail_w)
        for cand in countdown_strs:
            size = _fit_size(cand, max(10, min(h // 2, 26)), avail_w)
            if can_fit_text(avail_w, size, cand):
                countdown_str, countdown_size = cand, size
                break
        countdown_img = render_text(_clip_text(countdown_str, countdown_size, avail_w), countdown_color, countdown_size)

        lines = [name_img, countdown_img]

        assert self._target_dt is not None
        target_str = f"{self._target_dt.strftime('%a %b')} {self._target_dt.day}"
        sub_size = max(6, name_size - 2)
        sub_img = render_text(_clip_text(target_str, sub_size, avail_w), _dim(text_color), sub_size)
        used_h = sum(li.height for li in lines) + 2 * len(lines)
        if used_h + sub_img.height <= h:
            lines.append(sub_img)

        total_h = sum(li.height for li in lines) + (len(lines) - 1) * 2
        y = max(0, (h - total_h) // 2)
        placed = []
        for li in lines:
            placed.append((li, text_x + (avail_w - li.width) // 2, y))
            y += li.height + 2
        self._paste_text(img, placed)

        blit(self.canvas, img)

    def _new_frame(self, t: float) -> Image.Image:
        img = Image.new("RGB", (self.canvas.width, self.canvas.height))
        if self._background:
            BACKGROUNDS[self._background][1](img, t)
        return img

    def _paste_text(self, img: Image.Image, lines: list[tuple[Image.Image, int, int]]) -> None:
        """Paste lines of rendered text, each given with its x and y.

        Over a background they are outlined in black, and a busy background is
        also dimmed around them: it would show between the strokes otherwise.
        """
        if self._background in BUSY_BACKGROUNDS:
            shade = Image.new("L", img.size)
            for text, x, y in lines:
                shade.paste(_TEXT_SHADE, (x - 3, y - 3, x + text.width + 3, y + text.height + 3))
            img.paste((0, 0, 0), (0, 0), shade.filter(ImageFilter.BoxBlur(2)))
        for text, x, y in lines:
            if not self._background:
                img.paste(text, (x, y))
                continue
            glyphs = Image.new("L", (text.width + 2, text.height + 2))
            glyphs.paste(text.convert("L").point(lambda v: 255 if v else 0), (1, 1))
            img.paste((0, 0, 0), (x - 1, y - 1), glyphs.filter(ImageFilter.MaxFilter(3)))
            img.paste(text, (x, y), glyphs.crop((1, 1, text.width + 1, text.height + 1)))

    def _paste_icon(self, img: Image.Image, pad: int, t: float) -> int:
        """Draw the current graphic at the left edge; returns where text may start."""
        icon_id, icon_t = self._current_icon(t)
        if not icon_id:
            return pad
        size = max(14, min(img.height - 2 * pad, img.width // 3))
        icon = holiday_icon_img(icon_id, size, icon_t)
        img.paste(icon, (pad, (img.height - size) // 2), icon)
        return pad + size + 4

    def _draw_greeting(
        self,
        text_color: tuple[int, int, int],
        name_color: tuple[int, int, int],
        t: float,
    ) -> None:
        """The birthday itself: the graphic plus "Happy Birthday <name>!"."""
        w, h = self.canvas.width, self.canvas.height
        pad, gap = 2, 2
        img = self._new_frame(t)
        text_x = self._paste_icon(img, pad, t)
        avail_w = max(8, w - text_x - pad)

        # "Happy Birthday" shares a line unless splitting it allows bigger text.
        joined = [" ".join(self._greeting[:2]), *self._greeting[2:]]
        best: tuple[int, list[str]] = (0, joined)
        for lines in (joined, self._greeting):
            max_size = min(26, (h - gap * (len(lines) - 1)) // len(lines))
            size = min(_fit_size(line, max_size, avail_w) for line in lines)
            # A long name may be clipped, but "Happy Birthday" must fit.
            if size > best[0] and can_fit_text(avail_w, size, lines[0]):
                best = (size, lines)
        size, lines = best
        size = max(6, size)

        named = len(self._greeting) > 2
        imgs = [
            render_text(_clip_text(line, size, avail_w), name_color if named and i == len(lines) - 1 else text_color, size)
            for i, line in enumerate(lines)
        ]
        y = max(0, (h - sum(li.height for li in imgs) - gap * (len(imgs) - 1)) // 2)
        placed = []
        for li in imgs:
            placed.append((li, text_x + (avail_w - li.width) // 2, y))
            y += li.height + gap
        self._paste_text(img, placed)
        blit(self.canvas, img)

    def _draw_arrived(self, text_color: tuple[int, int, int], t: float) -> None:
        w, h = self.canvas.width, self.canvas.height
        max_w = max(6, w - 4)
        min_size = 8

        msg = f"{self._event_name} is here!"
        if not can_fit_text(max_w, min_size, msg):
            msg = "Today!"

        size = _fit_size(msg, min(16, h // 2), max_w, min_size=min_size)
        msg_img = render_text(_clip_text(msg, size, max_w), text_color, size)
        img = self._new_frame(t)
        x = (w - msg_img.width) // 2
        y = (h - msg_img.height) // 2
        self._paste_text(img, [(msg_img, max(0, x), max(0, y))])
        blit(self.canvas, img)

    def _draw_message(self, msg: str) -> None:
        draw_status_message(self.canvas, msg)

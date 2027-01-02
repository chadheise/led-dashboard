"""Countdown snapshot suite: custom event, holiday icon, birthday, granularities, arrived.

The app's ``datetime.now()`` is frozen to ``clock.FIXED_NOW`` and the seeded
targets are fixed instants, so the rendered deltas never change.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from tests.framework import harness
from tests.framework.clock import FIXED_NOW

_JULY4 = datetime(2026, 7, 4, 0, 0, tzinfo=timezone.utc)
_NEW_YEAR = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
_CHRISTMAS = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
_HALLOWEEN = datetime(2026, 10, 31, 0, 0, tzinfo=timezone.utc)
_VALENTINES = datetime(2027, 2, 14, 0, 0, tzinfo=timezone.utc)
_ST_PATRICKS = datetime(2027, 3, 17, 0, 0, tzinfo=timezone.utc)
_EASTER = datetime(2027, 3, 28, 0, 0, tzinfo=timezone.utc)
_MARDI_GRAS = datetime(2027, 2, 9, 0, 0, tzinfo=timezone.utc)
_BASTILLE = datetime(2026, 7, 14, 0, 0, tzinfo=timezone.utc)
_DAY_OF_THE_DEAD = datetime(2026, 11, 2, 0, 0, tzinfo=timezone.utc)
_PAST = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)

assert _PAST < FIXED_NOW < _JULY4  # fixture sanity


def _seed(name: str, target: datetime, icon_id: str | None = None, background: str | None = None):
    def seed(app: Any) -> None:
        app._event_name = name
        app._target_dt = target
        app._icon_id = icon_id
        app._background = background
        app._resolved = True
        app._fetched_once = True

    return seed


def _seed_birthday(target: datetime, icon_id: str):
    def seed(app: Any) -> None:
        _seed("Ava's Birthday", target, icon_id, background="confetti")(app)
        app._greeting = ["Happy", "Birthday", "Ava!"]

    return seed


def _fixtures() -> dict[str, dict[str, Any]]:
    return {
        "custom_event": {
            "config": {"units": ["days", "hours", "minutes"]},
            "seed": _seed("Lake Trip", _JULY4),
        },
        "holiday_icon": {
            "config": {"units": ["days", "hours", "minutes"]},
            "seed": _seed("Halloween", _HALLOWEEN, icon_id="pumpkin_animated"),
        },
        "birthday": {
            "config": {"units": ["days", "hours", "minutes"]},
            "seed": _seed_birthday(_JULY4, "birthday_cake_animated"),
        },
        "birthday_today": {
            "config": {},
            "seed": _seed_birthday(_PAST, "balloons_animated"),
        },
        "new_year": {
            "config": {"units": ["days", "hours", "minutes"]},
            "seed": _seed("New Year's Day", _NEW_YEAR, icon_id="clinking_glasses_animated", background="confetti"),
        },
        "new_year_today": {
            "config": {},
            "seed": _seed("New Year's Day", _PAST, icon_id="clinking_glasses_animated", background="confetti"),
        },
        **{
            f"background_{background}": {
                "config": {"units": ["days", "hours", "minutes"]},
                "seed": _seed(name, target, icon_id, background),
            }
            for background, name, target, icon_id in (
                ("fireworks", "Independence Day", _JULY4, "flag_animated"),
                ("waving_flag", "Independence Day", _JULY4, "fireworks_animated"),
                ("halloween_mix", "Halloween", _HALLOWEEN, "pumpkin_animated"),
                ("bats", "Halloween", _HALLOWEEN, "ghost_animated"),
                ("snow", "Christmas", _CHRISTMAS, "tree_animated"),
                ("stars", "Christmas", _CHRISTMAS, "santa_sleigh_animated"),
                ("hearts", "Valentine's Day", _VALENTINES, "heart_animated"),
                ("clovers", "St. Patrick's Day", _ST_PATRICKS, "shamrock_animated"),
                ("easter", "Easter", _EASTER, "egg_animated"),
                ("mardi_gras_confetti", "Mardi Gras", _MARDI_GRAS, "carnival_mask_animated"),
                ("waving_french_flag", "Bastille Day", _BASTILLE, "eiffel_tower_animated"),
                ("sugar_skulls", "Day of the Dead", _DAY_OF_THE_DEAD, "sugar_skull_animated"),
                ("skulls", "Halloween", _HALLOWEEN, "pumpkin_animated"),
            )
        },
        "hours_minutes_seconds": {
            "config": {"units": ["hours", "minutes", "seconds"]},
            "seed": _seed("Launch", _JULY4),
        },
        "arrived": {
            "config": {},
            "seed": _seed("Graduation", _PAST),
        },
        "unconfigured": {
            "config": {},
            "seed": lambda app: setattr(app, "_fetched_once", True),
        },
    }


def _register() -> None:
    from apps.countdown.app import CountdownApp

    harness.register(
        harness.SnapshotSuite(
            app_id="countdown",
            fixtures=_fixtures(),
            sizes=harness.CORE_SIZES,
            render=harness.app_case_render(
                CountdownApp, freeze_datetime="apps.countdown.app.datetime"
            ),
        )
    )


_register()

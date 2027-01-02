"""The "Birthday" option: a user-supplied date that recurs every year."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest

from apps.countdown.app import CountdownApp
from canvas.simulator import SimulatorCanvas
from libraries.holidays.library import next_anniversary
from tests.framework.clock import FIXED_NOW, frozen_time


async def _noop_broadcast(_frame: bytes) -> None:
    pass


def _app(w: int = 128, h: int = 64, **config: Any) -> CountdownApp:
    app = CountdownApp({"holiday": "birthday", **config}, SimulatorCanvas(w, h, _noop_broadcast))
    with frozen_time("apps.countdown.app.datetime"):
        asyncio.run(app.fetch_data())
    return app


def _frame(app: CountdownApp) -> bytes:
    with frozen_time("apps.countdown.app.datetime"):
        asyncio.run(app.render_frame())
    return bytes(app.canvas._pixels)


@pytest.mark.parametrize(
    "day,after,expected",
    [
        (date(1990, 9, 5), datetime(2026, 6, 1, 12), datetime(2026, 9, 5)),
        (date(1990, 3, 5), datetime(2026, 6, 1, 12), datetime(2027, 3, 5)),
        (date(1990, 6, 1), datetime(2026, 6, 1, 23), datetime(2026, 6, 1)),  # still today
        (date(2000, 2, 29), datetime(2026, 1, 1), datetime(2026, 2, 28)),
        (date(2000, 2, 29), datetime(2026, 3, 1), datetime(2027, 2, 28)),
        (date(2000, 2, 29), datetime(2028, 1, 1), datetime(2028, 2, 29)),
    ],
)
def test_next_anniversary(day: date, after: datetime, expected: datetime) -> None:
    assert next_anniversary(day, after) == expected


def test_birthday_counts_down_to_next_occurrence() -> None:
    app = _app(birthday_name=" Ava ", birthday_date="1990-12-25")
    assert app._event_name == "Ava's Birthday"
    assert app._target_dt == datetime(FIXED_NOW.year, 12, 25, tzinfo=timezone.utc)
    assert app._icon_id == "birthday_cake_animated"


def test_name_is_optional() -> None:
    assert _app(birthday_date="1990-12-25")._event_name == "Birthday"


@pytest.mark.parametrize("bad", [None, "", "soon", "2026-13-01"])
def test_missing_or_bad_date_is_unresolved(bad: Any) -> None:
    app = _app(birthday_date=bad)
    assert not app._resolved
    _frame(app)


@pytest.mark.parametrize("name", ["", "Ava", "Bartholomew Montgomery"])
@pytest.mark.parametrize("size", [(64, 32), (128, 32), (320, 64)])
def test_graphic_still_shows_on_the_day(name: str, size: tuple[int, int]) -> None:
    config = {"birthday_name": name, "birthday_date": FIXED_NOW.strftime("1990-%m-%d")}
    cake = _frame(_app(*size, **config))
    balloons = _frame(_app(*size, **config, birthday_icon="balloons_animated"))
    assert cake != balloons


def test_switching_to_a_holiday_drops_the_greeting() -> None:
    app = _app(birthday_date="1990-12-25")
    assert app._greeting
    app.config = {"holiday": "halloween"}
    asyncio.run(app.fetch_data())
    assert not app._greeting

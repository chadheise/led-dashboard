"""The "minimum countdown" and "post duration" settings: when the module shows."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import pytest

from apps.countdown.app import CountdownApp
from canvas.simulator import SimulatorCanvas
from tests.framework.clock import frozen_time

EVENT = "2026-07-04T18:00"


async def _noop_broadcast(_frame: bytes) -> None:
    pass


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def _app(now: str, **config: Any) -> CountdownApp:
    app = CountdownApp(config, SimulatorCanvas(128, 64, _noop_broadcast))
    with frozen_time("apps.countdown.app.datetime", _at(now)):
        asyncio.run(app.fetch_data())
    return app


def _shows(app: CountdownApp, now: str) -> bool:
    with frozen_time("apps.countdown.app.datetime", _at(now)):
        return asyncio.run(app.should_display())


@pytest.mark.parametrize("minimum,hidden,shown", [
    ({"years": 1}, "2025-07-04T17:59:59", "2025-07-04T18:00"),
    ({"months": 1}, "2026-06-04T17:59:59", "2026-06-04T18:00"),
    ({"days": 30}, "2026-06-04T17:59:59", "2026-06-04T18:00"),
    ({"hours": 5}, "2026-07-04T12:59:59", "2026-07-04T13:00"),
    ({"minutes": 10}, "2026-07-04T17:49:59", "2026-07-04T17:50"),
    ({"seconds": 30}, "2026-07-04T17:59:29", "2026-07-04T17:59:30"),
    ({"days": 1, "hours": 6}, "2026-07-03T11:59:59", "2026-07-03T12:00"),
])
def test_minimum_countdown(minimum: dict[str, int], hidden: str, shown: str) -> None:
    app = _app(hidden, target_datetime=EVENT, minimum_countdown=minimum)
    assert not _shows(app, hidden)
    assert _shows(app, shown)


@pytest.mark.parametrize("minimum", [None, {}, {"days": 0}, {"days": "soon"}, "bad"])
def test_no_minimum_always_shows(minimum: Any) -> None:
    assert _shows(_app("2020-01-01", target_datetime=EVENT, minimum_countdown=minimum), "2020-01-01")


@pytest.mark.parametrize("config,last,gone", [
    ({}, "2026-07-05T17:59:59", "2026-07-05T18:00"),  # a day by default
    ({"post_duration": {"hours": 2}}, "2026-07-04T19:59:59", "2026-07-04T20:00"),
    ({"post_duration": {"days": 0}}, "2026-07-04T17:59:59", "2026-07-04T18:00"),
])
def test_custom_event_goes_away_after_the_post_duration(config: dict[str, Any], last: str, gone: str) -> None:
    app = _app("2026-07-01", target_datetime=EVENT, **config)
    assert _shows(app, last)
    assert not _shows(app, gone)


@pytest.mark.parametrize("config", [
    {"holiday": "halloween"},
    {"holiday": "birthday", "birthday_date": "1990-10-31"},
])
def test_yearly_event_moves_on_after_the_post_duration(config: dict[str, Any]) -> None:
    config = {**config, "post_duration": {"days": 3}, "minimum_countdown": {"days": 30}}
    this_year, next_year = _at("2026-10-31"), _at("2027-10-31")
    # Both without a fetch in between and when freshly started.
    running = _app("2026-10-30", **config)
    for now, target, shown in (
        ("2026-10-30T23:59", this_year, True),
        ("2026-11-02T23:59", this_year, True),
        ("2026-11-03T00:00", next_year, False),
        ("2027-09-30T23:59", next_year, False),
        ("2027-10-01T00:00", next_year, True),
    ):
        for app in (running, _app(now, **config)):
            assert _shows(app, now) is shown, now
            assert app._target_dt == target, now


def test_post_duration_reaches_into_the_new_year() -> None:
    app = _app("2027-01-02", holiday="christmas", post_duration={"months": 1})
    assert app._target_dt == _at("2026-12-25")


def test_zero_post_duration_moves_on_at_once() -> None:
    app = _app("2026-10-31T09:00", holiday="halloween", post_duration={"days": 0})
    assert app._target_dt == _at("2027-10-31")


def test_gap_in_a_date_table_is_skipped() -> None:
    # Diwali 2033 is not in the table.
    assert _app("2033-01-01", holiday="diwali", post_duration={"months": 1})._target_dt == _at("2034-11-06")


def test_unconfigured_and_sample_events_always_show() -> None:
    now = "2026-06-10"
    assert _shows(_app(now, minimum_countdown={"days": 1}), now)
    assert _shows(_app(now, debug=True, minimum_countdown={"days": 1}), now)


def test_huge_durations_do_not_crash() -> None:
    huge = {u: 10**12 for u in ("years", "months", "days", "hours", "minutes", "seconds")}
    for event in ({"target_datetime": EVENT}, {"holiday": "easter"}):
        assert _shows(_app("2026-06-10", **event, minimum_countdown=huge, post_duration=huge), "2026-06-10")

"""The "rotate through all" graphic options."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from apps.countdown.app import CountdownApp
from canvas.simulator import SimulatorCanvas
from libraries.holidays.library import holiday_icons, list_holidays


async def _noop_broadcast(_frame: bytes) -> None:
    pass


def _app(**config: Any) -> CountdownApp:
    app = CountdownApp(config, SimulatorCanvas(128, 64, _noop_broadcast))
    asyncio.run(app.fetch_data())
    return app


def _shown(app: CountdownApp, seconds: float, turns: int) -> list[str | None]:
    return [app._current_icon((i + 0.5) * seconds)[0] for i in range(turns)]


@pytest.mark.parametrize("choice,animated", [("rotate", False), ("rotate_animated", True)])
def test_new_year_rotates_through_one_style(choice: str, animated: bool) -> None:
    ids = [ic["id"] for ic in holiday_icons("new_year") if ic["id"].endswith("_animated") == animated]
    app = _app(holiday="new_year", new_year_icon=choice, graphic_seconds=4)
    assert _shown(app, 4, len(ids) + 1) == ids + ids[:1]


def test_each_turn_starts_its_animation_from_the_beginning() -> None:
    app = _app(holiday="new_year", new_year_icon="rotate_animated", graphic_seconds=4)
    assert app._current_icon(8.25)[1] == pytest.approx(0.25)


def test_every_holiday_with_graphics_offers_rotation() -> None:
    props = CountdownApp.config_schema["properties"]
    for holiday in list_holidays():
        if not holiday.get("icons"):
            continue
        field = props[f"{holiday['id']}_icon"]
        assert "rotate" in field["enum"]
        assert ("rotate_animated" in field["enum"]) == (holiday["id"] == "new_year")
        assert set(field["enum"]) == set(field["x-enum-labels"])


def test_single_graphic_does_not_rotate() -> None:
    app = _app(holiday="halloween", halloween_icon="ghost")
    assert set(_shown(app, 6, 4)) == {"ghost"}


@pytest.mark.parametrize("bad", [None, "", "abc", 0, -5])
def test_bad_interval_still_rotates(bad: Any) -> None:
    app = _app(holiday="halloween", halloween_icon="rotate", graphic_seconds=bad)
    assert len({app._current_icon(t)[0] for t in range(0, 24)}) == 2


def test_rotation_changes_the_rendered_frame() -> None:
    app = _app(holiday="halloween", halloween_icon="rotate")
    frames = []
    for t in (0.0, 6.0):
        app._draw_countdown((200, 200, 200), (255, 0, 0), ["1d"], t)
        frames.append(bytes(app.canvas._pixels))
    assert frames[0] != frames[1]

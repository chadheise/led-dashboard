"""Full-screen background animations and the option that selects them."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from PIL import Image

from apps.countdown.app import _HOLIDAY_BACKGROUNDS, CountdownApp
from apps.countdown.backgrounds import BACKGROUNDS
from canvas.simulator import SimulatorCanvas


async def _noop_broadcast(_frame: bytes) -> None:
    pass


def _app(**config: Any) -> CountdownApp:
    app = CountdownApp(config, SimulatorCanvas(128, 64, _noop_broadcast))
    asyncio.run(app.fetch_data())
    return app


@pytest.mark.parametrize("background", list(BACKGROUNDS))
@pytest.mark.parametrize("size", [(64, 32), (320, 64)])
def test_background_animates_across_the_whole_screen(background: str, size: tuple[int, int]) -> None:
    w, h = size
    frames = set()
    seen = Image.new("RGB", size)
    for i in range(60):
        img = Image.new("RGB", size)
        BACKGROUNDS[background][1](img, 1_800_000_000 + i * 0.37)
        frames.add(img.tobytes())
        seen.paste(img, (0, 0), img.convert("L").point(lambda v: 255 if v else 0))
    assert len(frames) > 15
    for x in range(0, w, 32):
        for y in (0, h // 2):
            assert seen.crop((x, y, x + 32, y + h // 2)).getbbox(), (x, y)


def test_options_match_the_holidays() -> None:
    props = CountdownApp.config_schema["properties"]
    assert {k.removesuffix("_background") for k in props if k.endswith("_background")} == set(_HOLIDAY_BACKGROUNDS)
    for holiday, options in _HOLIDAY_BACKGROUNDS.items():
        field = props[f"{holiday}_background"]
        assert field["enum"] == [*options, "none"]
        assert set(field["x-enum-labels"]) == set(field["enum"])
        assert field["x-show-if"] == {"field": "holiday", "equals": holiday}


@pytest.mark.parametrize("holiday", list(_HOLIDAY_BACKGROUNDS))
def test_background_selection(holiday: str) -> None:
    options = _HOLIDAY_BACKGROUNDS[holiday]
    key = f"{holiday}_background"
    for option in options:
        assert _app(holiday=holiday, **{key: option})._background == option
    assert _app(holiday=holiday, **{key: "none"})._background is None
    assert _app(holiday=holiday)._background == options[0]
    assert _app(holiday=holiday, **{key: "bogus"})._background == options[0]


@pytest.mark.parametrize("holiday", ["none", "thanksgiving"])
def test_other_countdowns_have_no_background(holiday: str) -> None:
    app = _app(holiday="christmas")
    app.config = {"holiday": holiday}
    asyncio.run(app.fetch_data())
    assert app._background is None


@pytest.mark.parametrize("holiday,expected", [
    ("valentines", "hearts"),
    ("st_patricks", "clovers"),
    ("easter", "easter"),
    ("mardi_gras", "mardi_gras_confetti"),
    ("memorial_day", "waving_flag"),
    ("bastille_day", "waving_french_flag"),
    ("day_of_the_dead", "sugar_skulls"),
])
def test_default_background(holiday: str, expected: str) -> None:
    assert _app(holiday=holiday)._background == expected

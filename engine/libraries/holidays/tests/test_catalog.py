"""Sanity checks on the holiday catalog and its bundled icon assets."""

from __future__ import annotations

import pytest
from PIL import Image

from libraries.holidays.library import (
    _ANIMATION_FPS,
    _ICONS_DIR,
    _icon_frames,
    holiday_icon_img,
    holiday_icons,
    list_holidays,
)

_ICON_IDS = [(h["id"], ic["id"]) for h in list_holidays() for ic in h.get("icons", [])]


@pytest.mark.parametrize("holiday_id,icon_id", _ICON_IDS)
def test_catalog_icon_has_asset(holiday_id: str, icon_id: str) -> None:
    assert (_ICONS_DIR / f"{icon_id}.png").is_file()


@pytest.mark.parametrize("holiday_id,icon_id", _ICON_IDS)
def test_only_animated_icons_have_multiple_frames(holiday_id: str, icon_id: str) -> None:
    with Image.open(_ICONS_DIR / f"{icon_id}.png") as strip:
        assert strip.width % strip.height == 0
    assert (len(_icon_frames(icon_id, 28)) > 1) == icon_id.endswith("_animated")


def test_every_graphic_has_static_and_animated_versions() -> None:
    ids = {icon_id for _, icon_id in _ICON_IDS}
    static = {i for i in ids if not i.endswith("_animated")}
    assert ids == static | {f"{i}_animated" for i in static}


def test_time_advances_and_loops_animated_icon() -> None:
    n = len(_icon_frames("fireworks_animated", 28))
    first = holiday_icon_img("fireworks_animated", 28, t=0.0)
    later = holiday_icon_img("fireworks_animated", 28, t=(n // 2 + 0.5) / _ANIMATION_FPS)
    looped = holiday_icon_img("fireworks_animated", 28, t=(n + 0.5) / _ANIMATION_FPS)
    assert first.tobytes() != later.tobytes()
    assert first.tobytes() == looped.tobytes()


def test_new_year_defaults_to_clinking_glasses() -> None:
    # The first icon is the default, and the fallback for retired icon ids.
    assert holiday_icons("new_year")[0]["id"] == "clinking_glasses"

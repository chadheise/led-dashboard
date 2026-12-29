"""Sanity checks on the holiday catalog and its bundled icon assets."""

from __future__ import annotations

import pytest

from libraries.holidays.library import _ICONS_DIR, holiday_icons, list_holidays

_ICON_IDS = [(h["id"], ic["id"]) for h in list_holidays() for ic in h.get("icons", [])]


@pytest.mark.parametrize("holiday_id,icon_id", _ICON_IDS)
def test_catalog_icon_has_asset(holiday_id: str, icon_id: str) -> None:
    assert (_ICONS_DIR / f"{icon_id}.png").is_file()


def test_new_year_defaults_to_clinking_glasses() -> None:
    # The first icon is the default, and the fallback for retired icon ids.
    assert holiday_icons("new_year")[0]["id"] == "clinking_glasses"

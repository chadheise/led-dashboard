"""Saved countdown modules that used a static graphic move to the animated one."""

from __future__ import annotations

import json
from pathlib import Path

from state import StateStore


def test_static_graphics_migrate_to_animated(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    config = {
        "holiday": "halloween",
        "halloween_icon": "ghost",
        "christmas_icon": "tree_animated",
        "easter_icon": "rotate",
        "new_year_icon": "rotate_animated",
    }
    other = {"some_icon": "ghost"}
    path.write_text(json.dumps({"modules": {
        "a": {"id": "a", "name": "Countdown", "app_id": "countdown", "config": config},
        "b": {"id": "b", "name": "Other", "app_id": "text", "config": other},
    }}))

    for _ in range(2):  # the second load sees the migrated file
        modules = StateStore(path).state.modules
        assert modules["a"].config == {
            "holiday": "halloween",
            "halloween_icon": "ghost_animated",
            "christmas_icon": "tree_animated",
            "easter_icon": "rotate",
            "new_year_icon": "rotate",
        }
        assert modules["b"].config == other

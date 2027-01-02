"""Apps that hide themselves are skipped by the live display, or left blank."""

from __future__ import annotations

import asyncio
from typing import Any

from app_base import DisplayApp
from canvas.simulator import SimulatorCanvas
from scene_manager import PlaylistEntry, RegionSpec, SceneLayout, SceneManager


class _App(DisplayApp):
    id = "plain"
    config_schema: dict[str, Any] = {}

    async def fetch_data(self) -> None: ...

    async def render_frame(self) -> None:
        for x in range(self.canvas.width):
            self.canvas.set_pixel(x, 0, 255, 255, 255)

    async def should_display(self) -> bool:
        return not self.config.get("hidden")


class _SelfHiding(_App):
    id = "self_hiding"
    hides_itself = True


async def _noop_broadcast(_frame: bytes) -> None:
    pass


def _manager(*entries: PlaylistEntry) -> SceneManager:
    manager = SceneManager(SimulatorCanvas(64, 32, _noop_broadcast), {a.id: a for a in (_App, _SelfHiding)})
    asyncio.run(manager.set_playlist(list(entries)))
    return manager


def _entry(app_id: str, hidden: bool = False) -> PlaylistEntry:
    return PlaylistEntry(app_id=app_id, config={"hidden": hidden})


def _render(manager: SceneManager) -> bytes:
    asyncio.run(manager.render_frame())
    return bytes(manager._canvas._pixels)


def test_hidden_scene_gives_way_at_once() -> None:
    manager = _manager(_entry("self_hiding", hidden=True), _entry("self_hiding", hidden=True), _entry("plain"))
    assert any(_render(manager))
    assert manager.current_idx == 2


def test_visible_scene_stays() -> None:
    manager = _manager(_entry("self_hiding"), _entry("plain"))
    assert any(_render(manager))
    assert manager.current_idx == 0


def test_blank_when_there_is_nothing_else_to_show() -> None:
    assert not any(_render(_manager(_entry("self_hiding", hidden=True))))
    assert not any(_render(_manager(*[_entry("self_hiding", hidden=True)] * 2)))


def test_other_apps_still_need_auto_hide() -> None:
    manager = _manager(_entry("plain", hidden=True), _entry("plain"))
    assert any(_render(manager))
    assert manager.current_idx == 0


def test_previous_and_next_pass_over_hidden_scenes() -> None:
    manager = _manager(_entry("plain"), _entry("self_hiding", hidden=True), _entry("plain"))
    asyncio.run(manager.next_scene())
    assert manager.current_idx == 2
    asyncio.run(manager.prev_scene())
    assert manager.current_idx == 0


def test_split_scene_blanks_only_the_hidden_part() -> None:
    regions = [RegionSpec("self_hiding", {"hidden": True}), RegionSpec("plain")]
    manager = _manager(PlaylistEntry(app_id="", config={}, layout=SceneLayout("horizontal", regions)), _entry("plain"))
    pixels = _render(manager)
    assert manager.current_idx == 0
    assert not any(pixels[: 32 * 3])
    assert any(pixels[32 * 3 : 64 * 3])

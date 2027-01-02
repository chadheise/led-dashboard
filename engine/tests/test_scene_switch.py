"""Switching what is on the display must not wait on, or fail with, the new app.

Several apps fetch over the network in on_activate(). If a switch waits for
that, picking a single module in the UI appears to do nothing.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from api.routes import activate_playlist, play_single_module
from app_base import DisplayApp
from canvas.simulator import SimulatorCanvas
from scene_manager import SceneManager
from state import Module, Playlist, PlaylistItem, StateStore


class _App(DisplayApp):
    config_schema: dict[str, Any] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fetches = 0

    async def fetch_data(self) -> None:
        self.fetches += 1

    async def render_frame(self) -> None:
        pass


class PlainApp(_App):
    id = "plain"
    name = "Plain"


class HangingApp(_App):
    id = "hanging"
    name = "Hanging"

    async def on_activate(self) -> None:
        await asyncio.Event().wait()


class BrokenApp(_App):
    id = "broken"
    name = "Broken"

    async def on_activate(self) -> None:
        raise TypeError("bad config")


@pytest.fixture
def display(tmp_path):
    """(request, scene manager, {app_id: module_id}, playlist_id)"""

    async def _broadcast(_: bytes) -> None:
        pass

    registry = {a.id: a for a in (PlainApp, HangingApp, BrokenApp)}
    sm = SceneManager(SimulatorCanvas(64, 32, _broadcast), registry)
    store = StateStore(path=tmp_path / "state.json")
    ids = {a: store.save_module(Module(name=a, app_id=a, config={})).id for a in registry}
    pl = store.save_playlist(
        Playlist(name="P", items=[PlaylistItem(module_id=ids["plain"], duration=10.0)])
    )
    state = SimpleNamespace(store=store, scene_manager=sm)
    return SimpleNamespace(app=SimpleNamespace(state=state)), sm, ids, pl.id


@pytest.mark.asyncio
async def test_slow_module_does_not_block_switching(display):
    request, sm, ids, playlist_id = display
    await activate_playlist(request, playlist_id)
    await sm.start()
    try:
        await asyncio.wait_for(play_single_module(request, ids["hanging"]), 1)
        assert sm.current.id == "hanging"
        await asyncio.sleep(0)  # let its activation start, then switch away
        await asyncio.wait_for(play_single_module(request, ids["plain"]), 1)
        assert sm.current.id == "plain"
    finally:
        await asyncio.wait_for(sm.stop(), 1)


@pytest.mark.asyncio
async def test_module_that_fails_to_activate_still_switches_and_fetches(display):
    request, sm, ids, _ = display
    await sm.start()
    try:
        await play_single_module(request, ids["broken"])
        await asyncio.sleep(0)
        assert sm.current.id == "broken"
        assert sm.current.fetches == 1
    finally:
        await sm.stop()


@pytest.mark.asyncio
async def test_switching_resumes_a_paused_display(display):
    request, sm, ids, playlist_id = display
    sm.set_paused(True)
    await play_single_module(request, ids["plain"])
    assert not sm.paused
    sm.set_paused(True)
    await activate_playlist(request, playlist_id)
    assert not sm.paused

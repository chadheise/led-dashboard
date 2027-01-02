"""The edit-time previews load an app's data as soon as they start."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from api.preview import SIZES_PANEL_DIMS, PreviewManager, SizesPreviewManager
from app_base import DisplayApp


class _App(DisplayApp):
    id = "plain"
    config_schema: dict[str, Any] = {}
    made: list["_App"] = []

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.fetches = 0
        self.first_frame_had_data: bool | None = None
        self.made.append(self)

    @property
    def refresh_interval(self) -> float:
        return 3600.0

    async def fetch_data(self) -> None:
        self.fetches += 1

    async def render_frame(self) -> None:
        if self.first_frame_had_data is None:
            self.first_frame_had_data = self.fetches > 0


class _FetchesOnActivate(_App):
    id = "fetches_on_activate"

    async def on_activate(self) -> None:
        await self.fetch_data()


class _FailsToActivate(_App):
    id = "fails_to_activate"

    async def on_activate(self) -> None:
        raise RuntimeError("no network")


@pytest.mark.parametrize("app", [_App, _FetchesOnActivate, _FailsToActivate])
@pytest.mark.parametrize("make,count", [
    (lambda: PreviewManager(64, 32, 30), 1),
    (lambda: SizesPreviewManager(30), len(SIZES_PANEL_DIMS)),
])
def test_data_is_loaded_once_before_the_first_frame(app: type[_App], make: Any, count: int) -> None:
    _App.made.clear()

    async def run() -> None:
        manager = make()
        await manager.start(app.id, {}, {app.id: app})
        await asyncio.sleep(0.05)
        await manager.stop()

    asyncio.run(run())
    assert [(a.fetches, a.first_frame_had_data) for a in _App.made] == [(1, True)] * count

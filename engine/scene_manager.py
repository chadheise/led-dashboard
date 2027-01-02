from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

from canvas.base import Canvas
from app_base import DisplayApp
from connectivity import ConnectivityMonitor, draw_offline_message

logger = logging.getLogger(__name__)


@dataclass
class RegionSpec:
    """One app within a SceneLayout."""
    app_id: str
    config: dict[str, Any] = field(default_factory=dict)
    global_config: dict[str, Any] = field(default_factory=dict)
    library_configs: dict[str, dict[str, Any]] = field(default_factory=dict)
    weight: int = 1  # proportional share of the split dimension


@dataclass
class SceneLayout:
    """Splits the canvas across multiple apps for one playlist entry."""
    direction: Literal["horizontal", "vertical"] = "horizontal"
    regions: list[RegionSpec] = field(default_factory=list)


@dataclass
class PlaylistEntry:
    app_id: str
    config: dict[str, Any]
    duration: float = 30.0
    global_config: dict[str, Any] = field(default_factory=dict)
    library_configs: dict[str, dict[str, Any]] = field(default_factory=dict)
    entry_id: str = field(default_factory=lambda: str(uuid4()))
    layout: SceneLayout | None = None  # None = single app filling the full canvas
    skip_if_hidden: bool = False


class SceneManager:
    def __init__(
        self,
        canvas: Canvas,
        registry: dict[str, type[DisplayApp]],
        connectivity: ConnectivityMonitor | None = None,
    ) -> None:
        self._canvas = canvas
        self._registry = registry
        self._connectivity = connectivity
        self._entries: list[PlaylistEntry] = []
        # Each scene is a list of (app, canvas) pairs. Single-app scenes have one pair.
        self._scenes: list[list[tuple[DisplayApp, Canvas]]] = []
        self._current_idx = 0
        self._last_switch = time.monotonic()
        self._fetch_tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._paused = False
        self._display_on = True
        # Serialises playlist rebuilds so overlapping reloads (e.g. rapid saves
        # scheduled in the background) can't tear down/rebuild scenes at once.
        self._reload_lock = asyncio.Lock()

    @property
    def current_entry(self) -> PlaylistEntry | None:
        if not self._entries:
            return None
        return self._entries[self._current_idx % len(self._entries)]

    # ── Playlist management ────────────────────────────────────────────────

    async def set_playlist(self, entries: list[PlaylistEntry]) -> None:
        async with self._reload_lock:
            was_running = self._running
            if was_running:
                await self._stop_tasks()

            self._entries = entries
            self._scenes = []
            for entry in entries:
                if entry.layout is None:
                    cls = self._registry.get(entry.app_id)
                    if cls is None:
                        raise ValueError(f"Unknown app id: {entry.app_id!r}")
                    app = cls(entry.config, self._canvas, entry.global_config, entry.library_configs)
                    self._scenes.append([(app, self._canvas)])
                else:
                    self._scenes.append(self._build_layout_scene(entry))

            self._current_idx = 0
            self._last_switch = time.monotonic()

            if was_running and self._scenes:
                await self._start_tasks()

    def _build_layout_scene(self, entry: PlaylistEntry) -> list[tuple[DisplayApp, Canvas]]:
        from canvas.region import CanvasRegion
        layout = entry.layout
        assert layout is not None

        specs = layout.regions
        n = len(specs)
        if n == 0:
            return []

        total_weight = sum(max(1, s.weight) for s in specs)
        canvas_dim = self._canvas.width if layout.direction == "horizontal" else self._canvas.height
        pairs: list[tuple[DisplayApp, Canvas]] = []
        offset = 0

        for i, spec in enumerate(specs):
            if i < n - 1:
                size = round(canvas_dim * max(1, spec.weight) / total_weight)
            else:
                size = canvas_dim - offset

            if layout.direction == "horizontal":
                region: Canvas = CanvasRegion(self._canvas, offset, 0, size, self._canvas.height)
            else:
                region = CanvasRegion(self._canvas, 0, offset, self._canvas.width, size)

            cls = self._registry.get(spec.app_id)
            if cls is None:
                raise ValueError(f"Unknown app id: {spec.app_id!r}")
            if not cls.size_constraints.satisfied_by(region):
                logger.warning(
                    "App %r placed in %dx%d region which may be too small "
                    "(requires min %dx%d px)",
                    spec.app_id, region.width, region.height,
                    cls.size_constraints.min_width, cls.size_constraints.min_height,
                )
            app = cls(spec.config, region, spec.global_config, spec.library_configs)
            pairs.append((app, region))
            offset += size

        return pairs

    def get_playlist(self) -> list[dict[str, Any]]:
        return [
            {
                "id": entry.entry_id,
                "app_id": entry.app_id,
                "config": entry.config,
                "duration": entry.duration,
            }
            for entry in self._entries
        ]

    # ── Scene rotation ─────────────────────────────────────────────────────

    def _current_scene(self) -> list[tuple[DisplayApp, Canvas]]:
        if not self._scenes:
            return []
        return self._scenes[self._current_idx]

    @property
    def current(self) -> DisplayApp | None:
        """Return the primary app of the current scene (first app in a layout scene)."""
        scene = self._current_scene()
        return scene[0][0] if scene else None

    @property
    def current_idx(self) -> int:
        return self._current_idx

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        if not paused:
            self._last_switch = time.monotonic()  # reset timer on resume

    @property
    def display_on(self) -> bool:
        return self._display_on

    def set_display_on(self, on: bool) -> None:
        self._display_on = on

    async def _has_hidden_itself(self, app: DisplayApp) -> bool:
        if not app.hides_itself:
            return False
        try:
            return not await app.should_display()
        except Exception as exc:
            logger.warning("should_display error in %s: %s", app.id, exc)
            return False

    async def _scene_is_hidden(self, idx: int) -> bool:
        """Whether every app in the scene has hidden itself, leaving nothing to show."""
        scene = self._scenes[idx]
        for app, _ in scene:
            if not await self._has_hidden_itself(app):
                return False
        return bool(scene)

    async def _step(self, direction: int) -> int:
        """The nearest scene in `direction` with something to show (else just the next one)."""
        n = len(self._scenes)
        for skip in range(1, n + 1):
            idx = (self._current_idx + direction * skip) % n
            if not await self._scene_is_hidden(idx):
                return idx
        return (self._current_idx + direction) % n

    async def prev_scene(self) -> None:
        if not self._scenes:
            return
        target_idx = await self._step(-1)
        for app, _ in self._current_scene():
            await app.on_deactivate()
        self._current_idx = target_idx
        for app, _ in self._current_scene():
            await app.on_activate()
        self._last_switch = time.monotonic()
        self._paused = False  # navigation always resumes so the new scene is visible

    async def next_scene(self) -> None:
        if not self._scenes:
            return
        target_idx = await self._step(1)
        for app, _ in self._current_scene():
            await app.on_deactivate()
        self._current_idx = target_idx
        for app, _ in self._current_scene():
            await app.on_activate()
        self._last_switch = time.monotonic()
        self._paused = False  # navigation always resumes so the new scene is visible

    async def _maybe_rotate(self) -> None:
        if self._paused or len(self._scenes) <= 1 or not self._entries:
            return
        # Normal duration-based rotation. A scene with a live event (e.g. the
        # sports app showing a live game) still renders that event whenever it
        # is on screen, but it does not pin the playlist — other modules keep
        # rotating in on their normal schedule. A scene that hides itself while
        # on screen gives way at once.
        entry = self._entries[self._current_idx]
        expired = time.monotonic() - self._last_switch >= entry.duration
        if expired or await self._scene_is_hidden(self._current_idx):
            await self._advance_to_next_visible()

    async def _advance_to_next_visible(self) -> None:
        n = len(self._scenes)
        for skip in range(1, n + 1):
            candidate_idx = (self._current_idx + skip) % n
            entry = self._entries[candidate_idx]
            if await self._scene_is_hidden(candidate_idx):
                continue
            if entry.skip_if_hidden:
                scene = self._scenes[candidate_idx]
                if scene and not await scene[0][0].should_display():
                    continue
            for app, _ in self._current_scene():
                await app.on_deactivate()
            self._current_idx = candidate_idx
            for app, _ in self._current_scene():
                await app.on_activate()
            self._last_switch = time.monotonic()
            self._paused = False
            return
        # All scenes hidden — stay on current, reset timer to retry after duration
        self._last_switch = time.monotonic()

    # ── Render ─────────────────────────────────────────────────────────────

    async def render_frame(self) -> None:
        await self._maybe_rotate()
        if not self._display_on:
            self._canvas.clear()
            await self._canvas.render()
            return
        if self._connectivity is not None and not self._connectivity.is_online:
            self._canvas.clear()
            draw_offline_message(self._canvas)
            await self._canvas.render()
            return
        if self._paused:
            return  # keep last broadcast frame frozen in the browser
        self._canvas.clear()
        scene = self._current_scene()
        if scene:
            await asyncio.gather(*[self._render_one(app) for app, _ in scene])
        await self._canvas.render()

    async def _render_one(self, app: DisplayApp) -> None:
        if await self._has_hidden_itself(app):
            return  # its part of the canvas stays blank
        try:
            await app.render_frame()
        except Exception as exc:
            logger.warning("render_frame error in %s: %s", app.id, exc)

    # ── Lifecycle ──────────────────────────────────────────────────────────

    async def start(self) -> None:
        self._running = True
        await self._start_tasks()

    async def stop(self) -> None:
        self._running = False
        await self._stop_tasks()

    def _all_apps(self) -> list[DisplayApp]:
        return [app for scene in self._scenes for app, _ in scene]

    async def _start_tasks(self) -> None:
        current = [app for app, _ in self._current_scene()]
        for app in self._all_apps():
            task = asyncio.create_task(self._run_app(app, activate=app in current))
            self._fetch_tasks.append(task)

    async def _stop_tasks(self) -> None:
        for task in self._fetch_tasks:
            task.cancel()
        if self._fetch_tasks:
            await asyncio.gather(*self._fetch_tasks, return_exceptions=True)
        self._fetch_tasks.clear()
        for app, _ in self._current_scene():
            await app.on_deactivate()

    async def _run_app(self, app: DisplayApp, activate: bool) -> None:
        """Activate `app` if it is on screen, then keep its data fresh.

        Activation happens here rather than in set_playlist() because several
        apps fetch over the network in on_activate(). Awaiting that would hold
        the reload lock, and the API request that switched the display, for as
        long as the network takes.
        """
        if activate:
            try:
                await app.on_activate()
            except Exception as exc:
                logger.warning("on_activate error in %s: %s", app.id, exc)
        await self._fetch_loop(app)

    async def _fetch_loop(self, app: DisplayApp) -> None:
        while True:
            try:
                await app.fetch_data()
            except Exception as exc:
                logger.warning("fetch_data error in %s: %s", app.id, exc)
            await asyncio.sleep(app.refresh_interval)

    # ── Status ─────────────────────────────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        current = self.current
        return {
            "current_app": current.id if current else None,
            "current_idx": self._current_idx,
            "scene_count": len(self._scenes),
            "paused": self._paused,
            "display_on": self._display_on,
        }

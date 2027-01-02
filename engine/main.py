import asyncio
import gc
import logging
import os
import signal
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
import yaml
from fastapi import FastAPI

from api.preview import PreviewManager, SizesPreviewManager
from api.server import create_app
from api.websocket import manager
from canvas.hardware import HardwareCanvas
from canvas.simulator import SimulatorCanvas
from apps import APP_REGISTRY
from connectivity import ConnectivityMonitor
from scene_manager import PlaylistEntry, SceneManager
from state import Module, Playlist, PlaylistItem, StateStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _load_config(path: str = "config.yaml") -> dict[str, Any]:
    with open(path) as f:
        return yaml.safe_load(f)


def _seed_from_config(store: StateStore, playlist_cfg: list[dict[str, Any]]) -> None:
    """Bootstrap state.json from config.yaml playlist on first run."""
    items: list[PlaylistItem] = []
    for i, entry in enumerate(playlist_cfg):
        app_id = entry.get("app_id", "text")
        config: dict[str, Any] = entry.get("config", {})
        duration = float(entry.get("duration", 30.0))
        name = str(config.get("message") or f"{app_id.title()} {i + 1}")
        module = store.save_module(Module(name=name, app_id=app_id, config=config))
        items.append(PlaylistItem(module_id=module.id, duration=duration))
    if items:
        pl = store.save_playlist(Playlist(name="Default", items=items))
        store.set_active(pl.id)


def _seed_default(store: StateStore) -> None:
    """Create a minimal default state when nothing else is available."""
    module = store.save_module(
        Module(
            name="Welcome",
            app_id="text",
            config={"message": "LED Wall Display", "scroll": True, "font_size": 16, "color": "#00FFAA"},
        )
    )
    pl = store.save_playlist(
        Playlist(name="Default", items=[PlaylistItem(module_id=module.id, duration=30.0)])
    )
    store.set_active(pl.id)


def _sm_entries(store: StateStore) -> list[PlaylistEntry]:
    return [
        PlaylistEntry(
            app_id=e["app_id"],
            config=e["config"],
            duration=e["duration"],
            global_config=e.get("global_config", {}),
            library_configs=e.get("library_configs", {}),
        )
        for e in store.resolve()
    ]


def _startup_entries(store: StateStore) -> list[PlaylistEntry]:
    """Resume whatever was playing before the last shutdown.

    A single module played via /play/module takes precedence over the active
    playlist, mirroring the running behaviour so a reboot restores the display
    to exactly what it was showing.
    """
    single_id = store.state.active_single_module_id
    if single_id:
        module = store.state.modules.get(single_id)
        if module:
            return [
                PlaylistEntry(
                    app_id=module.app_id,
                    config=module.config,
                    duration=86400,
                    global_config=store.get_app_config(module.app_id),
                    library_configs=dict(store.state.library_configs),
                )
            ]
        # Stale reference (module deleted while powered off); clear it.
        store.set_active_single_module(None)
    return _sm_entries(store)


def _flight_tracker_idents(store: StateStore) -> list[tuple[str, str | None]]:
    """Unique (ident, date) pairs across every saved Flight Tracker module.

    Reads each Flight Tracker module's ``flights`` config (with the legacy
    ``flight_numbers`` fallback) and normalizes flight numbers the same way the
    app does, so the startup prefetch warms exactly the cache keys the running
    modules will later read.
    """
    from apps.flight_tracker.app import _normalize_ident

    seen: dict[tuple[str, str | None], None] = {}
    for module in store.state.modules.values():
        if module.app_id != "flight_tracker":
            continue
        raw = module.config.get("flights")
        if not isinstance(raw, list) or not raw:
            raw = [{"number": n} for n in (module.config.get("flight_numbers") or [])]
        for item in raw:
            if not isinstance(item, dict):
                continue
            ident = _normalize_ident(str(item.get("number", "") or ""))
            if not ident:
                continue
            date = str(item.get("date", "") or "").strip() or None
            if date and "T" in date:
                date = date.split("T")[0]
            seen[(ident, date)] = None
    return list(seen)


async def _prefetch_flight_tracker(store: StateStore) -> None:
    """Warm the FlightAware tracking cache for Flight Tracker flights at startup.

    Flight Tracker modules track only a handful of specific flights, whereas
    Flights Overhead can enrich many aircraft and quickly drain the shared
    monthly AeroAPI budget. Fetching the tracked flights first -- before the
    render/fetch loops start spending budget on overhead flights -- makes sure
    the flights the user explicitly asked to follow get their basic info even
    when the budget is tight. Only the schedule/status is fetched here (cached
    to disk); live position tracking still happens live when a module is active.
    """
    from libraries.flightaware.library import FlightAwareLibrary
    from libraries.location.library import LocationLibrary

    idents = _flight_tracker_idents(store)
    if not idents:
        return

    lib_configs = dict(store.state.library_configs)
    flightaware = FlightAwareLibrary(lib_configs.get("flightaware", {}))
    if not flightaware.has_api_key:
        return
    tz = LocationLibrary(lib_configs.get("location", {})).get_timezone()

    logger.info("FlightAware: prefetching %d tracked flight(s) at startup", len(idents))
    for ident, date in idents:
        if flightaware.budget_tier == "disabled":
            logger.warning("FlightAware: budget exhausted, stopping startup prefetch")
            break
        try:
            await flightaware.track_flight(ident, date, tz)
        except Exception as exc:
            logger.warning("FlightAware: startup prefetch failed for %s: %s", ident, exc)


# Least time per frame left to everything else on the event loop (API, WebSocket,
# fetches), even when frames overrun. The rgbmatrix binding holds the GIL while it
# waits for vsync, so that wait gives the API nothing; idling first mostly just
# shortens it rather than costing frame rate.
_MIN_IDLE = 0.010


async def _render_loop(scene_manager: SceneManager, fps: int) -> None:
    """Render at a steady `fps`, sleeping out whatever is left of each frame.

    The sleep is measured against a running deadline rather than added on top
    of the frame, so the time already spent drawing (and, on hardware, waiting
    for vsync inside SwapOnVSync) counts towards the interval instead of
    compounding with it -- an unconditional sleep(1/fps) after each frame is
    what used to drag the real rate down to ~19 fps.

    Pacing matters most on hardware: without it the loop redraws continuously
    and keeps a core pegged, which starves the rgbmatrix refresh thread and
    shows up on the panel as an intermittent flicker. Idling between frames
    leaves that thread the CPU it needs to hold a steady refresh.
    """
    interval = 1.0 / fps
    deadline = time.monotonic()
    while True:
        try:
            await scene_manager.render_frame()
        except Exception as exc:
            logger.warning("Render loop error: %s", exc)
        deadline += interval
        now = time.monotonic()
        # Fell behind (slow frame): resync so we don't chase a stale deadline.
        # A zero-length sleep here would let the event loop take only one step per
        # frame, and an API request needs several.
        deadline = max(deadline, now + _MIN_IDLE)
        await asyncio.sleep(deadline - now)


def _release_boot_display() -> None:
    """Stop start.sh's boot-status display so the engine can take over the panel.

    In hardware mode start.sh leaves a "Starting engine..." frame on the LED
    matrix and passes that helper's PID via ``BOOT_DISPLAY_PID``. We terminate it
    here, at the last moment before constructing the hardware canvas, so the panel
    stays lit through this process's (slow) import/startup instead of going blank
    -- then pause briefly so its refresh thread releases the GPIO before ours
    starts, avoiding a flicker from both driving the panel at once. Safe to call
    with no PID set (simulator, or a manual run): it no-ops.
    """
    pid_str = os.environ.get("BOOT_DISPLAY_PID")
    if not pid_str:
        return
    try:
        pid = int(pid_str)
    except ValueError:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return  # already exited
    except OSError as exc:
        logger.warning("Could not stop boot display (pid %d): %s", pid, exc)
        return
    time.sleep(0.2)


def main() -> None:
    cfg = _load_config()
    display_cfg = cfg["display"]
    server_cfg = cfg["server"]

    store = StateStore()
    brightness = store.get_brightness(display_cfg.get("brightness", 100))

    if os.environ.get("CANVAS", "").lower() == "hardware":
        preview_enabled = os.environ.get("PREVIEW_ENABLED", "true").lower() != "false"

        async def _noop(_: bytes) -> None:
            pass

        broadcast = manager.broadcast if preview_enabled else _noop
        # Release the boot-status display right before we claim the matrix, so the
        # "Starting engine..." frame stays up through startup with no blank gap.
        _release_boot_display()
        canvas = HardwareCanvas(
            display_cfg["width"], display_cfg["height"], cfg.get("hardware", {}), broadcast,
            brightness=brightness,
        )
    else:
        canvas = SimulatorCanvas(
            display_cfg["width"], display_cfg["height"], manager.broadcast,
            brightness=brightness,
        )
    connectivity_monitor = ConnectivityMonitor()
    scene_manager = SceneManager(canvas, APP_REGISTRY, connectivity=connectivity_monitor)
    preview_manager = PreviewManager(
        display_cfg["width"], display_cfg["height"], display_cfg["fps"]
    )
    sizes_preview_manager = SizesPreviewManager(display_cfg["fps"])

    # Seed persisted state on first run
    if not store.state.modules:
        playlist_cfg: list[dict[str, Any]] = cfg.get("playlist", [])
        if playlist_cfg:
            _seed_from_config(store, playlist_cfg)
        else:
            _seed_default(store)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await scene_manager.set_playlist(_startup_entries(store))
        # Kick off the tracked-flight prefetch before the scene fetch loops so it
        # gets first claim on the shared AeroAPI budget ahead of Flights Overhead.
        prefetch_task = asyncio.create_task(_prefetch_flight_tracker(store))
        await scene_manager.start()
        await connectivity_monitor.start()
        render_task = asyncio.create_task(
            _render_loop(scene_manager, display_cfg["fps"])
        )
        hot_reload_task: asyncio.Task | None = None
        if os.environ.get("HOT_RELOAD", "").lower() == "true":
            from hot_reload import start_hot_reload_watcher
            from libraries import LIBRARY_REGISTRY
            hot_reload_task = asyncio.create_task(
                start_hot_reload_watcher(
                    store, scene_manager, APP_REGISTRY, LIBRARY_REGISTRY, Path(__file__).parent
                )
            )
            logger.info("Hot-reload enabled")
        # Move everything allocated during startup (app classes, fonts, cached
        # icons) out of the generational collector's reach. The render loop
        # churns a few MB/s of short-lived buffers, so full collections come
        # around every few seconds; without this they walk the entire startup
        # heap each time, and the resulting pause is long enough to disturb the
        # LED refresh.
        gc.freeze()
        try:
            yield
        finally:
            prefetch_task.cancel()
            render_task.cancel()
            if hot_reload_task is not None:
                hot_reload_task.cancel()
                try:
                    await hot_reload_task
                except (asyncio.CancelledError, Exception):
                    pass
            await connectivity_monitor.stop()
            await scene_manager.stop()

    app = create_app(
        lifespan=lifespan,
        store=store,
        scene_manager=scene_manager,
        preview_manager=preview_manager,
        sizes_preview_manager=sizes_preview_manager,
        canvas=canvas,
    )
    uvicorn.run(app, host=server_cfg["host"], port=server_cfg["port"])


if __name__ == "__main__":
    main()

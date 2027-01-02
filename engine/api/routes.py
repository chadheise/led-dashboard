from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from scene_manager import PlaylistEntry as SMEntry
from state import Module, Playlist, PlaylistItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

# Keeps strong references to in-flight background reload tasks so they aren't
# garbage-collected before they finish.
_reload_tasks: set[asyncio.Task[None]] = set()


def _schedule_reload(request: Request) -> None:
    """Rebuild the scene manager in the background after a settings change.

    The save endpoints return immediately; the (potentially slow) scene rebuild
    happens out-of-band and is serialised by SceneManager's reload lock so rapid
    saves can't overlap. Exceptions are logged rather than surfaced to the now
    already-completed HTTP response.
    """

    async def _run() -> None:
        try:
            await _maybe_reload(request)
        except Exception:
            logger.exception("Background scene reload failed")

    task = asyncio.create_task(_run())
    _reload_tasks.add(task)
    task.add_done_callback(_reload_tasks.discard)


# ── Request bodies ─────────────────────────────────────────────────────────────


class PreviewBody(BaseModel):
    app_id: str
    config: dict[str, Any] = {}


class ModuleBody(BaseModel):
    name: str
    app_id: str
    config: dict[str, Any] = {}


class PlaylistItemBody(BaseModel):
    module_id: str
    duration: float = 30.0
    skip_if_hidden: bool = False


class PlaylistBody(BaseModel):
    name: str
    items: list[PlaylistItemBody] = []


# ── Edit preview ──────────────────────────────────────────────────────────────


@router.post("/preview")
async def start_preview(request: Request, body: PreviewBody) -> dict[str, Any]:
    from apps import APP_REGISTRY

    store = request.app.state.store
    _require_app(body.app_id)
    await request.app.state.preview_manager.start(
        body.app_id,
        body.config,
        APP_REGISTRY,
        global_config=store.get_app_config(body.app_id),
        library_configs=dict(store.state.library_configs),
    )
    return {"ok": True}


@router.delete("/preview", status_code=204)
async def stop_preview(request: Request) -> None:
    await request.app.state.preview_manager.stop()


@router.post("/preview/playpause")
async def toggle_preview_pause(request: Request) -> dict[str, Any]:
    pm = request.app.state.preview_manager
    paused = pm.toggle_pause()
    request.app.state.sizes_preview_manager.toggle_pause()
    return {"paused": paused}


@router.post("/preview/sizes")
async def start_sizes_preview(request: Request, body: PreviewBody) -> dict[str, Any]:
    from apps import APP_REGISTRY

    store = request.app.state.store
    _require_app(body.app_id)
    await request.app.state.sizes_preview_manager.start(
        body.app_id,
        body.config,
        APP_REGISTRY,
        global_config=store.get_app_config(body.app_id),
        library_configs=dict(store.state.library_configs),
    )
    return {"ok": True}


@router.post("/preview/sizes/live")
async def start_live_sizes_preview(request: Request) -> dict[str, Any]:
    from apps import APP_REGISTRY

    spm = request.app.state.sizes_preview_manager
    sm = request.app.state.scene_manager
    await spm.start_live(sm, APP_REGISTRY)
    return {"ok": True}


@router.delete("/preview/sizes", status_code=204)
async def stop_sizes_preview(request: Request) -> None:
    await request.app.state.sizes_preview_manager.stop()


# ── App type catalog ───────────────────────────────────────────────────────────


@router.get("/apps")
def list_apps(request: Request) -> list[dict[str, Any]]:
    from apps import APP_REGISTRY

    store = request.app.state.store
    return [
        {
            "id": cls.id,
            "name": cls.name,
            "description": cls.description,
            "icon": cls.icon,
            "schema": cls.config_schema,
            "global_config_schema": cls.global_config_schema,
            "global_config": store.get_app_config(cls.id),
            "libraries": cls.libraries,
        }
        for cls in APP_REGISTRY.values()
    ]


# ── Library catalog ────────────────────────────────────────────────────────────


@router.get("/libraries")
def list_libraries(request: Request) -> list[dict[str, Any]]:
    from libraries import LIBRARY_REGISTRY

    store = request.app.state.store
    return [
        {
            "id": cls.id,
            "name": cls.name,
            "description": cls.description,
            "icon": cls.icon,
            "global_config_schema": cls.global_config_schema,
            "global_config": store.get_library_config(cls.id),
            "has_status": cls.has_status,
        }
        for cls in LIBRARY_REGISTRY.values()
    ]


@router.get("/libraries/{lib_id}/config")
def get_library_config(request: Request, lib_id: str) -> dict[str, Any]:
    _require_library(lib_id)
    return request.app.state.store.get_library_config(lib_id)


@router.get("/libraries/{lib_id}/status")
def get_library_status(request: Request, lib_id: str) -> dict[str, Any]:
    """Live usage status (API budget/cost, caches) for a library, if any."""
    from libraries import LIBRARY_REGISTRY

    _require_library(lib_id)
    cls = LIBRARY_REGISTRY[lib_id]
    config = request.app.state.store.get_library_config(lib_id)
    try:
        status = cls(config).get_status()
    except Exception:
        logger.exception("Failed to gather status for library %r", lib_id)
        status = None
    return {"status": status}


@router.put("/libraries/{lib_id}/config")
async def save_library_config(
    request: Request, lib_id: str, body: AppConfigBody
) -> dict[str, Any]:
    _require_library(lib_id)
    request.app.state.store.save_library_config(lib_id, body.config)
    await _maybe_reload(request)
    return body.config


@router.post("/libraries/{lib_id}/config/reset")
async def reset_library_config(request: Request, lib_id: str) -> dict[str, Any]:
    """Restore all non-credential schema defaults, preserving x-no-reset fields."""
    from libraries import LIBRARY_REGISTRY
    _require_library(lib_id)
    cls = LIBRARY_REGISTRY[lib_id]
    schema_props = cls.global_config_schema.get("properties", {})
    current = request.app.state.store.get_library_config(lib_id)
    restored = dict(current)
    for key, prop in schema_props.items():
        if prop.get("x-no-reset"):
            continue
        if "default" in prop:
            restored[key] = prop["default"]
    request.app.state.store.save_library_config(lib_id, restored)
    await _maybe_reload(request)
    return restored


class AppConfigBody(BaseModel):
    config: dict[str, Any] = {}


@router.get("/apps/{app_id}/config")
def get_app_config(request: Request, app_id: str) -> dict[str, Any]:
    _require_app(app_id)
    return request.app.state.store.get_app_config(app_id)


@router.put("/apps/{app_id}/config")
async def save_app_config(
    request: Request, app_id: str, body: AppConfigBody
) -> dict[str, Any]:
    _require_app(app_id)
    request.app.state.store.save_app_config(app_id, body.config)
    await _maybe_reload(request)
    return body.config


# ── Sports data ───────────────────────────────────────────────────────────────


@router.get("/sports/leagues")
def get_sports_leagues() -> list[dict[str, Any]]:
    from libraries.espn_sports.library import _LEAGUES

    return _LEAGUES


@router.get("/sports/teams/{league}")
async def get_sports_teams(league: str) -> list[dict[str, Any]]:
    from libraries.espn_sports.library import ESPNSportsLibrary

    return await ESPNSportsLibrary({}).fetch_teams(league)


# ── Modules CRUD ───────────────────────────────────────────────────────────────


@router.get("/modules")
def list_modules(request: Request) -> list[dict[str, Any]]:
    store = request.app.state.store
    return [m.model_dump() for m in store.state.modules.values()]


@router.post("/modules", status_code=201)
def create_module(request: Request, body: ModuleBody) -> dict[str, Any]:
    store = request.app.state.store
    _require_app(body.app_id)
    module = store.save_module(
        Module(name=body.name, app_id=body.app_id, config=body.config)
    )
    return module.model_dump()


@router.put("/modules/{module_id}")
async def update_module(
    request: Request, module_id: str, body: ModuleBody
) -> dict[str, Any]:
    store = request.app.state.store
    if module_id not in store.state.modules:
        raise HTTPException(404, "Module not found")
    _require_app(body.app_id)
    updated = Module(id=module_id, name=body.name, app_id=body.app_id, config=body.config)
    store.save_module(updated)
    _schedule_reload(request)
    return updated.model_dump()


@router.delete("/modules/{module_id}", status_code=204)
async def delete_module(request: Request, module_id: str) -> None:
    store = request.app.state.store
    if module_id not in store.state.modules:
        raise HTTPException(404, "Module not found")
    store.delete_module(module_id)
    _schedule_reload(request)


# ── Playlists CRUD ─────────────────────────────────────────────────────────────


def _playlist_view(store: Any, pl: Playlist) -> dict[str, Any]:
    """Serialise a playlist with module names resolved for display."""
    items = []
    for it in pl.items:
        module = store.state.modules.get(it.module_id)
        items.append(
            {
                "module_id": it.module_id,
                "module_name": module.name if module else "(deleted)",
                "app_id": module.app_id if module else None,
                "duration": it.duration,
                "skip_if_hidden": it.skip_if_hidden,
            }
        )
    return {
        "id": pl.id,
        "name": pl.name,
        "items": items,
        "is_active": pl.id == store.state.active_playlist_id,
    }


@router.get("/playlists")
def list_playlists(request: Request) -> list[dict[str, Any]]:
    store = request.app.state.store
    return [_playlist_view(store, pl) for pl in store.state.playlists.values()]


@router.post("/playlists", status_code=201)
def create_playlist(request: Request, body: PlaylistBody) -> dict[str, Any]:
    store = request.app.state.store
    pl = store.save_playlist(
        Playlist(
            name=body.name,
            items=[
                PlaylistItem(module_id=it.module_id, duration=it.duration, skip_if_hidden=it.skip_if_hidden)
                for it in body.items
            ],
        )
    )
    return _playlist_view(store, pl)


@router.put("/playlists/{playlist_id}")
async def update_playlist(
    request: Request, playlist_id: str, body: PlaylistBody
) -> dict[str, Any]:
    store = request.app.state.store
    if playlist_id not in store.state.playlists:
        raise HTTPException(404, "Playlist not found")
    updated = Playlist(
        id=playlist_id,
        name=body.name,
        items=[
            PlaylistItem(module_id=it.module_id, duration=it.duration, skip_if_hidden=it.skip_if_hidden)
            for it in body.items
        ],
    )
    store.save_playlist(updated)
    _schedule_reload(request)
    return _playlist_view(store, updated)


@router.delete("/playlists/{playlist_id}", status_code=204)
async def delete_playlist(request: Request, playlist_id: str) -> None:
    store = request.app.state.store
    if playlist_id not in store.state.playlists:
        raise HTTPException(404, "Playlist not found")
    store.delete_playlist(playlist_id)
    _schedule_reload(request)


@router.post("/play/module/{module_id}")
async def play_single_module(request: Request, module_id: str) -> dict[str, Any]:
    store = request.app.state.store
    module = store.state.modules.get(module_id)
    if not module:
        raise HTTPException(404, "Module not found")
    store.set_active_single_module(module_id)
    await request.app.state.scene_manager.set_playlist(
        [_single_module_entry(store, module)]
    )
    # Like prev/next, choosing something to show resumes a paused display.
    request.app.state.scene_manager.set_paused(False)
    return {"ok": True, "active_single_module_id": module_id}


@router.post("/playlists/{playlist_id}/activate")
async def activate_playlist(request: Request, playlist_id: str) -> dict[str, Any]:
    store = request.app.state.store
    if playlist_id not in store.state.playlists:
        raise HTTPException(404, "Playlist not found")
    store.set_active_single_module(None)
    store.set_active(playlist_id)
    await _reload_scene_manager(request, playlist_id)
    request.app.state.scene_manager.set_paused(False)
    return {"ok": True, "active_playlist_id": playlist_id}


# ── Session controls ───────────────────────────────────────────────────────────


@router.post("/playlist/prev")
async def prev_scene(request: Request) -> dict[str, Any]:
    sm = request.app.state.scene_manager
    await sm.prev_scene()
    request.app.state.sizes_preview_manager.notify_scene_changed()
    return {"current_idx": sm.current_idx}


@router.post("/playlist/next")
async def next_scene(request: Request) -> dict[str, Any]:
    sm = request.app.state.scene_manager
    await sm.next_scene()
    request.app.state.sizes_preview_manager.notify_scene_changed()
    return {"current_idx": sm.current_idx}


@router.post("/playlist/playpause")
async def toggle_playpause(request: Request) -> dict[str, Any]:
    sm = request.app.state.scene_manager
    sm.set_paused(not sm.paused)
    spm = request.app.state.sizes_preview_manager
    if spm.paused != sm.paused:
        spm.toggle_pause()
    return {"paused": sm.paused}


@router.post("/display/power")
async def toggle_display_power(request: Request) -> dict[str, Any]:
    sm = request.app.state.scene_manager
    sm.set_display_on(not sm.display_on)
    return {"display_on": sm.display_on}


class DisplaySettingsBody(BaseModel):
    brightness: int


@router.get("/display/settings")
def get_display_settings(request: Request) -> dict[str, Any]:
    return {"brightness": request.app.state.canvas.brightness}


@router.put("/display/settings")
async def save_display_settings(request: Request, body: DisplaySettingsBody) -> dict[str, Any]:
    brightness = max(1, min(100, body.brightness))
    request.app.state.canvas.set_brightness(brightness)
    request.app.state.store.save_brightness(brightness)
    return {"brightness": brightness}


@router.get("/system/status")
def get_system_status(request: Request) -> dict[str, Any]:
    return request.app.state.updater.status()


@router.post("/system/update", status_code=202)
async def start_system_update(request: Request) -> dict[str, Any]:
    """Pull the latest code and reboot; progress is reported by /system/status."""
    updater = request.app.state.updater
    if not updater.available:
        raise HTTPException(409, "Update and reboot is only available in hardware mode")
    updater.start()
    return updater.status()


@router.get("/status")
def get_status(request: Request) -> dict[str, Any]:
    store = request.app.state.store
    sm = request.app.state.scene_manager
    active_pid = store.state.active_playlist_id
    active_pl = store.state.playlists.get(active_pid) if active_pid else None
    single_id = store.state.active_single_module_id
    single_module = store.state.modules.get(single_id) if single_id else None
    return {
        **sm.get_status(),
        "active_playlist": {"id": active_pl.id, "name": active_pl.name}
        if active_pl
        else None,
        "active_single_module_id": single_id,
        "active_single_module_name": single_module.name if single_module else None,
    }


# ── Helpers ────────────────────────────────────────────────────────────────────


def _require_app(app_id: str) -> None:
    from apps import APP_REGISTRY

    if app_id not in APP_REGISTRY:
        raise HTTPException(422, f"Unknown app id: {app_id!r}")


def _require_library(lib_id: str) -> None:
    from libraries import LIBRARY_REGISTRY

    if lib_id not in LIBRARY_REGISTRY:
        raise HTTPException(422, f"Unknown library id: {lib_id!r}")


async def _reload_scene_manager(
    request: Request, playlist_id: str | None = None
) -> None:
    store = request.app.state.store
    sm = request.app.state.scene_manager
    resolved = store.resolve(playlist_id)
    entries = [
        SMEntry(
            app_id=e["app_id"],
            config=e["config"],
            duration=e["duration"],
            global_config=e.get("global_config", {}),
            library_configs=e.get("library_configs", {}),
            skip_if_hidden=e.get("skip_if_hidden", False),
        )
        for e in resolved
    ]
    await sm.set_playlist(entries)


def _single_module_entry(store: Any, module: Module) -> SMEntry:
    return SMEntry(
        app_id=module.app_id,
        config=module.config,
        duration=86400,
        global_config=store.get_app_config(module.app_id),
        library_configs=dict(store.state.library_configs),
    )


async def _maybe_reload(request: Request) -> None:
    """Reload the scene manager in place after a settings change.

    Preserves whatever is currently on the display: if a single module is
    playing it stays the active module (with its updated config), otherwise the
    active playlist is reloaded. A settings change never switches the display to
    a different playlist or module.
    """
    store = request.app.state.store
    single_id = store.state.active_single_module_id
    if single_id:
        module = store.state.modules.get(single_id)
        if module:
            await request.app.state.scene_manager.set_playlist(
                [_single_module_entry(store, module)]
            )
            return
        # The active single module no longer exists; fall back to the playlist.
        store.set_active_single_module(None)
    if store.state.active_playlist_id:
        await _reload_scene_manager(request)

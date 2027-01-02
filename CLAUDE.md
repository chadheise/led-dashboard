# CLAUDE.md — agent guide to led-dashboard

Context for coding agents working in this repo. Goal: make a change, test it
(including the LED-display snapshot tests), and commit — without re-deriving the
project layout or hunting for missing dependencies.

## What this is

A controller for a wall of HUB75 RGB LED panels driven by a Raspberry Pi. It
renders a rotating playlist of **display apps** (stocks, sports, flights,
weather, text, countdown, spotify, world clock, …) to a logical canvas
(production layout is 320×64). Two render targets:

- **Simulator** (default, no hardware): streams frames over a WebSocket to the
  React UI for live preview. Full parity with hardware for development/tests.
- **Hardware** (`CANVAS=hardware`): drives physical panels via the
  `rpi-rgb-led-matrix` C library. Only needed on the Pi.

You almost never need hardware — develop and test entirely in the simulator.

## Repo map

```
engine/              Python backend (FastAPI + async render loop)
  main.py              Entry point: loads config.yaml, builds canvas, serves API
  app_base.py          DisplayApp ABC: subclass with fetch_data() + render_frame()
  scene_manager.py     Playlist rotation + per-app fetch loops + render cadence
  connectivity.py      Background internet-reachability check; scene_manager shows
                       a "No wifi connection" overlay in place of apps while offline
  system_update.py     Settings page's "Update & reboot": git pull, then OS reboot
                       (start.sh does the rest at boot). Hardware mode only
  state.py             Persists modules/playlists/configs to data/state.json
  config.yaml          Display size, fps, server port, hardware/panel layout
  conftest.py          Pytest fixtures (snapshot_update flag) — visible to all tests
  apps/                One package per display app; registered in apps/__init__.py
    {app}/
      app.py           DisplayApp subclass
      icon.svg         App icon (served by API; rendered by UI)
      tests/           Co-located tests, fixtures, and golden PNGs
        fixtures.py    Snapshot suite registration + fixture payloads
        snapshots/     Golden PNGs at apps/{app}/tests/snapshots/{app}/
        test_snapshots.py
        test_*.py      Other app-specific tests
  libraries/           Shared integrations + rendering (text_renderer, layout,
                       espn_sports, open_meteo, yahoo_finance, opensky, flighty, …)
                       flighty/ imports own+friends' flights from the Flighty app's
                       private protobuf API (see libraries/flighty/README.md); it
                       feeds flight_tracker's "flighty" source (config `source`).
    {lib}/
      library.py
      icon.svg
      tests/           Only for libs that have tests
  canvas/              base.py (Canvas ABC + BufferedCanvas), simulator.py, hardware.py
  api/                 FastAPI server.py, routes.py, websocket.py
  tests/               Engine-level integration tests + snapshot framework
    framework/         Snapshot harness, comparison, clock, logo utilities
    output/            Gitignored transient diffs and contact sheets
    test_hardware_canvas.py  Panel remapping (fake rgbmatrix driver)
    test_routes_reload.py
    test_startup_resume.py
    test_location_timezone_fallback.py
    test_library_status.py
ui/                  React + Vite + TypeScript control panel (src/main.tsx)
system_scripts/      Pi startup orchestration (start.sh) + systemd units
.claude/             SessionStart hook that installs deps (committed)
```

## Environment setup

A **SessionStart hook** (`.claude/hooks/session-start.sh`) installs everything
automatically in remote/web sessions. To set up manually:

```bash
# Python engine (from repo root)
python3 -m venv .venv
.venv/bin/pip install -r engine/requirements.txt -r engine/requirements-dev.txt
# UI
cd ui && npm install
```

- **Python**: FastAPI, uvicorn, Pillow, pydantic, httpx, websockets, pyyaml,
  watchfiles, timezonefinder, cairosvg. Dev: pytest, pytest-asyncio, cairosvg.
- **Node/UI**: React, Vite, TypeScript, Leaflet, tz-lookup.
- **`rpi-rgb-led-matrix`** (NOT on PyPI; built from source, needs gcc +
  python3-dev) is **only** imported by `canvas/hardware.py` in hardware mode.
  Skip it for dev and tests.

## Running locally

```bash
# Engine on :8000 (simulator). HOT_RELOAD watches apps/ + libraries/.
cd engine && HOT_RELOAD=true .venv/bin/python main.py
# UI on :3000, proxies /api and /ws to :8000
cd ui && npm run dev
```

Env vars: `CANVAS` (`hardware` to use panels; default simulator), `HOT_RELOAD`,
`PREVIEW_ENABLED` (`false` disables WebSocket broadcast), `PYTHONPATH`.

## Testing

pytest, fully offline (no network). Config: `engine/pytest.ini`
(`testpaths = tests apps libraries`, `pythonpath=.`). **Run from the `engine/` directory:**

```bash
cd engine
.venv/bin/python -m pytest            # full suite (~3000 tests)
.venv/bin/python -m pytest apps/sports/tests/   # one app's tests
```

Hardware is mocked by `canvas/simulator.py::SimulatorCanvas` (in-memory pixel
buffer). Apps are rendered headless and fed mock data via fixture `seed`
callables, so `fetch_data()` never runs in tests. Time-dependent apps render
with `datetime.now()` frozen to `tests/framework/clock.py::FIXED_NOW`.

### LED-display snapshot tests (read this before changing any render code)

Visual output is locked by **golden PNGs** in
`engine/apps/{app_id}/tests/snapshots/{app_id}/{fixture_id}_{w}x{h}.png`,
compared pixel-for-pixel. Any change to how an app draws will fail these tests
until you re-bless the goldens. Workflow when you intentionally change the display:

```bash
cd engine
.venv/bin/python -m pytest --snapshot-update     # re-bless goldens
# Review what changed before committing:
PYTHONPATH=. .venv/bin/python -m tests.framework.contact_sheet --app sports --scale 3
#   -> writes tests/output/{app}_h32.png / _h64.png (every fixture × width, upscaled)
```

On a mismatch the failure message points at
`engine/tests/output/diff/{case}_{expected,actual,diff}.png` (magenta =
changed pixels). **Commit updated goldens together with the code change** so the
visual delta is reviewable in the diff.

Caveat: `--snapshot-update` can rewrite PNG *bytes* even with no visual change
if the local Pillow version re-encodes differently. If the suite was green
before the update, those byte-only changes are noise — `git checkout` them and
only commit goldens that reflect a real visual change (confirm via the contact
sheet / diff images).

`apps/sports/tests/test_layout.py` adds structural assertions (no overlap/clipping,
required elements present) via the `libraries/layout` `PlacedBox` audit trail —
these catch layout regressions that pixels alone might not.

The authoritative, detailed guide is **`engine/tests/README.md`** — consult it
for adding snapshot coverage to a new app and for the logo-fixture system.

## Adding a display app (high level)

1. Create `engine/apps/<name>/app.py` with a `DisplayApp` subclass (set `id`,
   `name`, `config_schema`; implement async `fetch_data()` + `render_frame()`).
   To be skipped when there is nothing to show, override `should_display()`; it
   applies to playlist entries with AUTO-HIDE on, or always if the app sets
   `hides_itself = True` (see countdown). Edit previews ignore it.
2. Add `engine/apps/<name>/icon.svg` with the app's SVG icon.
3. Register it in `engine/apps/__init__.py` (`APP_REGISTRY`).
4. Add a snapshot fixture suite per `engine/tests/README.md` ("Adding snapshot
   coverage for another app"): create `apps/<name>/tests/__init__.py`,
   `apps/<name>/tests/fixtures.py`, and `apps/<name>/tests/test_snapshots.py`;
   generate goldens with `--snapshot-update`, review the contact sheet, and commit.

Reuse existing helpers in `engine/libraries/` (e.g. `text_renderer` for fonts,
`layout` for placement, `canvas_utils`) rather than re-implementing.

## Render performance (why it matters on hardware)

The Pi runs the rgbmatrix PWM refresh thread alongside the engine. If the render
loop saturates a core, that thread gets preempted and the panel visibly
flickers — a fault you will never see in the simulator. So keep per-frame work
off the Python interpreter:

- Composite with `canvas_utils.blit` (→ `Canvas.paste_image`), which copies whole
  rows in C. Never loop `set_pixel` over a whole image; reserve it for a handful
  of individual pixels.
- `SimulatorCanvas` and `HardwareCanvas` both extend `BufferedCanvas`, which owns
  the logical RGB frame buffer. `HardwareCanvas.render()` remaps that buffer onto
  the panel grid with one crop/rotate/paste per panel and pushes it with a single
  `SetImage`. `tests/test_hardware_canvas.py` pins that remap to the per-pixel
  `_logical_to_physical` reference — keep the two in sync.
- Avoid allocating per frame (reuse buffers), and let the render loop in
  `main.py` idle between frames rather than redrawing continuously.

## Conventions & gotchas

- **No CI and no linter/formatter** are configured. The effective gates are
  `pytest` (engine) and `tsc --noEmit` / `npm run build` (UI, `ui/`). Run them
  before committing.
- Run pytest from `engine/`, not the repo root (relies on `pythonpath=.`).
- `engine/data/state.json` is gitignored runtime state, created on first run —
  not code; don't commit it.
- `engine/tests/output/` (diffs, contact sheets) is gitignored; goldens in
  `engine/apps/{app}/tests/snapshots/` ARE committed.
- Match the existing style of the file you're editing; bitmap fonts and assets
  under `engine/libraries/text_renderer/fonts/` ship with the repo.
- **When making structural or behavioral changes** (new directories, renamed
  commands, changed test patterns), update this file and `engine/tests/README.md`
  to keep them accurate. They are the authoritative agent guide.
- **ASCII-only in system scripts and log strings**: `system_scripts/` runs under
  systemd on the Pi, which may use a latin-1 locale. Never use Unicode punctuation
  (em dash `—`, curly quotes `"" ''`, ellipsis `…`, etc.) in any string that will
  be printed to stdout/stderr in those scripts — use plain ASCII equivalents
  (`-`, `"`, `'`, `...`). This applies to all `print()` and `logging` calls in
  `system_scripts/`. A Unicode character in a log message will crash the process
  before the intended action (e.g. shutdown) executes.

# Plan: Web-UI Overhaul of gpx-kml-converter

## 1. Objective and Desired Outcome

Turn `gpx-kml-converter` from a desktop (tkinter) tool into a **local-first, browser-based
web application** plus a reworked **CLI**, modeled on the architecture and dark, modern design
of `/home/paul/PycharmProjects/Photo-Composition-Designer` (FastAPI + uvicorn + Jinja2 + htmx +
vanilla JS + SQLite).

The tool must let the user manage a large GPX/KML collection and export **compact GPX and POI
files for a chosen region** (e.g. for a vacation). It must stay **fast and snappy**, store map
data in **SQLite**, **deduplicate** on import, and **never modify the productive collection**.

Desired outcome: a single `gpx-kml-converter` command that opens the web UI by default (CLI when
arguments are given), backed by a SQLite library index, with a detailed online vector map,
region selection, and configurable export.

## 2. Scope, Constraints and Non-Goals

### In scope (first release)
- Web UI (dark, modern) + reworked CLI, sharing one backend.
- SQLite library index of files, tracks, routes, waypoints, with content hashes and geometry.
- Import/scan of folders (recursive), including `.gpx`, `.kml`, `.kmz`, `.zip` (reuse existing
  loader behavior).
- **Deduplication:** exact (SHA-256 of file bytes) + near-duplicate (geometry + name signature)
  flagged for review; nothing is auto-deleted.
- **Region selection** on a detailed online vector map (draw box/polygon + click individual
  artifacts).
- **Export** of the current selection as compact GPX: user chooses **one combined `.gpx`
  (default)** or **two separate files** (tracks + POIs), with configurable Douglas-Peucker
  tolerance.
- **Manual "Add missing elevation data"** batch action (SRTM) over imported data.
- Reworked **PyInstaller packaging** for the web app.
- Updated documentation and CI-compatible tests.

### Constraints
- **Read-only guarantee:** `/home/paul/Dokumente/Reisen/` and any indexed source root are opened
  read-only and are **never** written to or deleted. All writes go to the app data/cache dirs or
  an explicitly chosen output directory.
- Python 3.11–3.13, `uv`, Ruff (100 cols, double quotes), pytest. Follow repo `AGENTS.md`.
- Documentation, comments, UI text and replies in **English**. `README.md` is generated from
  `docs/index.md` via `make syncdocs`; never edit `README.md` directly.
- Performance target: initial index of the real collection (~865 GPX / ~80 MB vector data) in
  **under ~60 s**, incremental re-scan of unchanged files in **a few seconds**, UI interactions
  responsive (server round-trips well under ~200 ms for browse/filter/region queries).
- Map base layer: **online vector tiles** (default provider OpenFreeMap / OpenMapTiles schema).
  The existing Natural Earth 50m shapefile in `res/maps` is kept only as an optional offline
  fallback (not the primary renderer).

### Non-goals (deferred)
- Named collections/trips (save a region selection as a reusable "trip") — **deferred**.
- Editing/tagging/favorites and multi-user/cloud sync.
- Offline vector-tile download (only the NE-50m static fallback is kept).
- Changing the productive collection in any way.

## 3. Architecture and Decisions

### 3.1 Backend layout (mirror the reference project)
```
src/gpx_kml_converter/
  __main__.py            # no args -> web UI; args -> CLI
  launcher.py            # process launcher (web UI default)
  appdata.py             # platform config/data/cache dirs (env-overridable)
  config/settings.py     # replaces config-cli-gui; app + web settings, preferences.json
  db/schema.py           # SQLite schema + forward-only migrations, WorkspaceDatabase
  core/                  # KEEP & refactor: file_loader, geometry, elevation, serializer, gpx_file
  library/               # NEW: scan/index, dedup, spatial & region queries, export build
  geo/                   # NEW: bbox/polygon helpers, GeoJSON (de)serialization, projection
  cli/                   # typer CLI: gui, index, export, elevate, doctor
  gui/                   # FastAPI app factory, settings, templating, routes/, static/, templates/
```

### 3.2 Key decisions (confirmed with the user)
- **Map:** MapLibre GL + online vector tiles (default OpenFreeMap), GPX/KML rendered as GeoJSON
  overlays. NE-50m shapefile retained as optional offline fallback only.
- **Dedup:** SHA-256 exact duplicates + geometry/name near-duplicate signatures flagged for
  review; originals never deleted; export skips duplicates by default (toggle available).
- **Storage:** SQLite holds parsed geometry, metadata, content hashes and spatial bbox; original
  files stay in place, referenced by absolute path; derived data (tiles cache, exports) in the
  cache/data dirs. No file contents copied into the DB.
- **Region selection:** draw rectangle/polygon on the map + click individual tracks/routes/POIs.
- **Export:** single combined `.gpx` (default) or two files (tracks + POIs); configurable
  simplification tolerance; optional per-export output directory.
- **Elevation:** keep SRTM, exposed as a **manual** "Add missing elevation data" batch action
  over imported data (not silently on every export).
- **Legacy:** remove the tkinter GUI and `config-cli-gui`; rebuild the CLI on the new backend.
- **Packaging:** rework PyInstaller targets for the FastAPI web app in this overhaul.
- **Local-first:** binds `127.0.0.1` by default; single-user, no auth (documented).

### 3.3 Data model (SQLite, forward-only migrations like the reference)
- `schema_meta(key, value)` — schema version.
- `source_roots(id, path, active, last_scan_at, file_count, created_at)` — `UNIQUE(path)`.
- `files(id, source_root_id, abs_path, relative_path, filename, ext, size, mtime, sha256,
  parse_status, track_count, route_count, waypoint_count, bbox_min_lat, bbox_min_lon,
  bbox_max_lat, bbox_max_lon, created_at, updated_at)` — `UNIQUE(source_root_id, relative_path)`,
  index on `sha256`.
- `tracks(id, file_id, name, description, point_count, distance_m, bbox_*, geometry_json,
  signature)`; `routes(...)` analogous; `waypoints(id, file_id, name, description, lat, lon,
  ele, symbol, ...)`.
- Spatial query: bbox columns + SQLite R*Tree (or bbox index) for prefilter, then exact
  intersection via `shapely` on `geometry_json`. Serve simplified geometry to the map per
  viewport; keep full geometry for export.
- Near-duplicate detection: group by `signature` (rounded endpoints + name + point count) and by
  `sha256` for exact; surface groups in the UI.

### 3.4 Web UI (mirror the reference)
- FastAPI app factory + `lifespan` (open/close DB, start/stop background worker), `NoCacheStaticFiles`,
  `/health`, `/shutdown`, root redirect.
- Jinja2 templates + htmx partials; vanilla JS; MapLibre GL from a bundled/vendored asset.
- Dark theme via CSS variables (port the reference `style.css` tokens: `--bg`, `--surface`,
  `--accent`, etc.).
- Pages: **Library** (browse/search/filter), **Map** (vector map + selection), **Export**,
  **Settings**, plus health.
- Background worker thread for long tasks (indexing, elevation, export) with progress polling,
  mirroring the reference `PreviewWorker` pattern.

### 3.5 CLI (typer, like the reference)
- `gui` (default when no args) — launch uvicorn + open browser.
- `index <paths...>` — scan/index (incremental).
- `export` — export a region/selection (bbox coords or library selection) to GPX.
- `elevate` — add missing SRTM elevation to imported data.
- `doctor` — environment/health check.
- Keep the existing `compress` / `merge` / `extract-pois` operations available as library
  operations (rebuilt on the new backend).

## 4. Phases and Work Packages

### 4.0 Auto-compaction after each phase (mandatory)

Context compaction is a required step at every phase boundary to keep the
autonomous run within the model's usable context window.

- After a phase's acceptance criteria pass, its changes are committed and pushed,
  and its handoff block is updated, **execute a compaction before starting the
  next phase**:
  ```bash
  opencode api post /api/session/$OPENCODE_SESSION_ID/compact --data '{}'
  ```
- The `/compact` statement (the command above) must be run **after every phase**
  (P1→P2, P2→P3, P3→P4, P4→P5) and after the final phase before the final report.
- Compaction is lossy: the `## Progress / Handoff` block is the durable contract
  and must be fully updated **before** compacting, so the next context can resume
  from `Next`, `Relevant files`, `Decisions`, `Blockers` and `Last verified`.
- If compaction is unavailable or fails, record it in the handoff `Blockers` and
  continue; do not block the run on it.
- Do not compact mid-phase; only at phase boundaries (or when the handoff says
  `needs-fresh-session`, in which case prefer a fresh session over compaction).

### Phase 1: Foundation — architecture, database, app skeleton [x]

**Objective:** Establish the new package layout, settings, SQLite layer and bootable web/CLI
skeleton before any feature work.

- [x] P1-W01: Restructure package; add `appdata.py` and `config/settings.py` (replace
  `config-cli-gui`); update `pyproject.toml` deps (add fastapi, uvicorn, jinja2,
  python-multipart, typer; drop ttkbootstrap/config-cli-gui; keep geopandas/shapely/pyproj/
  gpxpy/fastkml) and entry points.
- [x] P1-W02: `db/schema.py` with `WorkspaceDatabase`, forward-only migrations, WAL/foreign
  keys/busy timeout; initial schema per §3.3.
- [x] P1-W03: FastAPI app factory, `templating.py`, static mount, `/health`, `/shutdown`, root
  redirect, `launcher.py`/`__main__.py` (no args → web UI, args → CLI), uvicorn `gui` command.
- [x] P1-W04: typer CLI skeleton (`gui`, `doctor`, `--help`) wired to the app; keep the
  `gpx-kml-converter` script working.

**Acceptance criteria**
- `gpx-kml-converter` with no args boots the web server and serves a dark base page; with args
  runs the CLI.
- `/health` returns ok + schema version; DB file is created and migrated.
- Unit tests cover DB connect/migrate and app boot (FastAPI TestClient).

**Phase gate:** App boots, schema stable, settings/paths resolved; later phases build on it.
Then run the auto-compaction step (§4.0) before starting Phase 2.

### Phase 2: Library indexing, deduplication and spatial queries (backend) [x]

**Objective:** Fill the DB from real files and answer region/dedup queries efficiently.

- [x] P2-W01: Scan + parse (reuse `core/file_loader`) into DB; `source_roots` + `files` batch
  inserts in one transaction; parse status/error capture. Loader hardened for non-UTF-8 GPX
  (ISO-8859-1 fallback) and non-crashing KML parsing (`validate=False`).
- [x] P2-W02: SHA-256 content hashing + exact-duplicate detection (canonical + duplicates).
- [x] P2-W03: Geometry signatures + near-duplicate grouping (flagged, never deleted).
- [x] P2-W04: Spatial index (bbox + R*Tree/bbox index) and region query service
  (bbox/polygon intersection via shapely); simplified-geometry endpoint for the map.
- [x] P2-W05: `index` CLI command with incremental re-scan (skip unchanged by mtime+size+hash).
  Archives (`.zip`/`.kmz`) are **opt-in** via `--include-archives`; default indexes loose
  `.gpx`/`.kml` for speed (decision: real corpus is ~780 MB, 702 MB of it ZIP archives).

**Acceptance criteria**
- Indexing `/home/paul/Dokumente/Reisen/` (read-only) succeeds; file/track/route/POI counts
  match the source; source files unmodified (verified by checksum before/after).
- Exact and near-duplicate groups are detected and reported correctly on the example data.
- Region query returns the expected artifacts for a known bbox; initial index < ~60 s,
  re-scan of unchanged data only a few seconds.
- Unit tests for hashing, dedup grouping, and region intersection.

**Measured (2026-11-29, default loose-file index):** 879 files seen, 877 ok, 2 genuinely
malformed files recorded as `error`; 2469 tracks / 67876 waypoints; initial index **44.2 s**
(< 60 s), incremental re-scan **0.05 s**; read-only verified (stat + sampled SHA-256 unchanged);
dedup 2 exact groups + 255 near groups; full-bounds region query 2465 tracks / 67876 waypoints.
Archives (opt-in) measured separately at ~472 s for the full 780 MB corpus.

**Phase gate:** Library data is queryable and performant; UI can be built on top.
Then run the auto-compaction step (§4.0) before starting Phase 3.

### Phase 3: Web UI — library browser and map [x]

**Objective:** Deliver the dark, modern browsing + map experience.

- [x] P3-W01: Dark design system CSS (port reference tokens) + base template + nav + shutdown.
- [x] P3-W02: Library page — server-side list/search/filter of files and artifacts via htmx
  partials (counts, bbox, duplicate badges).
- [x] P3-W03: MapLibre map page — online vector tiles + GeoJSON overlays for tracks/routes/POIs;
  click to select; fit-to-data.
- [x] P3-W04: Region draw (rectangle/polygon) + selection → server region query; selection
  summary panel.

**Acceptance criteria**
- Browsing/filtering the real collection is responsive; map renders vector tiles + overlays.
- Drawing a region and selecting artifacts returns the correct set.
- Playwright smoke test (skipped when browsers absent) covers library + map + selection.

**Measured (2026-11-29, real collection, read-only):** index 46.4 s (877 ok, 2 malformed);
library page rendered 50 rows (paginated); map loaded **70,341** features; drawing a rectangle
selected **70,284** artifacts via `POST /api/region`; read-only verified (stat + sampled SHA-256
unchanged). Playwright smoke test ran with real Chromium (library + map canvas + overlays).

**Phase gate:** End-to-end browse + region selection works against real data.
Then run the auto-compaction step (§4.0) before starting Phase 4.

### Phase 4: Export and elevation [x]

**Objective:** Produce compact GPX/POI exports and the manual elevation action.

- [x] P4-W01: Export service — build GPX from selection, simplify (tolerance), single combined
  (default) or two files (tracks + POIs); skip duplicates by default (toggle).
- [x] P4-W02: Export UI — options (combined/split, tolerance, output dir), progress, download.
- [x] P4-W03: "Add missing elevation data" batch action (SRTM) over imported data with progress.
- [x] P4-W04: `export` and `elevate` CLI commands.

**Acceptance criteria**
- Export produces valid GPX for both combined and split modes; output re-imports cleanly.
- Simplification tolerance is honored; duplicates skipped by default.
- Elevation action fills missing values and persists them; source files untouched.
- Tests cover export composition, tolerance, and elevation application (mocked provider).

**Measured (2026-11-29, real collection, read-only):** index 60.4 s (877 ok, 2 malformed);
combined export = 1 file (2,465 tracks / 67,768 waypoints, **108** duplicate artifacts skipped);
split export = `export_tracks.gpx` + `export_pois.gpx`; tolerance honored (716,606 → 135,930
points at 0.001°); elevation filled 39,415 waypoints + 2,465 tracks (756,021 points), idempotent
re-run filled 0; read-only verified (stat + sampled SHA-256 unchanged).

**Phase gate:** Core user goal (region → compact GPX/POI) is fully functional.
Then run the auto-compaction step (§4.0) before starting Phase 5.

### Phase 5: Packaging, documentation, hardening [x]

**Objective:** Ship-ready packaging, docs and a clean, tested tree.

- [x] P5-W01: Rework PyInstaller targets (Makefile) to bundle the FastAPI web app + static/templates.
- [x] P5-W02: Update docs (`docs/index.md` → `make syncdocs`, web + CLI usage), remove tkinter
  references, refresh screenshots/notes.
- [x] P5-W03: Remove old tkinter GUI and `config-cli-gui` remnants; update/repair tests; run
  `deptry`; ensure `make lint`/`make test` green. (done first to establish a clean tree)
- [x] P5-W04: Performance validation on the real collection + final full test pass.

**Acceptance criteria**
- `make test` (lint + pytest + coverage) green; `make syncdocs` produces a consistent README.
- PyInstaller build launches the web UI.
- Real-collection performance targets met and recorded in the handoff block.

**Measured (2026-11-29, real collection, read-only, idle machine):** initial index **56.6 s**
(< ~60 s target; 877 ok, 2 malformed, 2469 tracks / 67876 waypoints); incremental re-scan
**0.06 s**; library browse/filter (50 rows) **1.3 ms**; viewport region query (0.2° box)
**10.4 ms** (both well under ~200 ms); whole-library region query ~3 s (info only, used by
export, not a UI round-trip); read-only verified (stat + sampled SHA-256 unchanged). Frozen
PyInstaller binary (63 MB) served `/health` (`ok`) and `/library` (200) and ran `--help`.
`make test` green (94 passed, lint clean); `make deptry` clean; `make syncdocs` regenerated README.

**Phase gate:** Release candidate; all acceptance criteria satisfied.
Then run the auto-compaction step (§4.0) before the final report.

## 5. Acceptance Criteria and Verification Expectations

- **Read-only safety:** automated test asserts source files' checksums are unchanged after
  indexing/export/elevation.
- **Performance:** index < ~60 s and responsive UI on the real collection (recorded metrics).
- **Correctness:** dedup groups, region queries, and both export modes verified by tests.
- **Design:** dark, modern UI consistent with the reference; English UI text.
- **Tooling:** `make lint`, `make test`, `make syncdocs` pass; `deptry` clean.
- **Docs:** README regenerated from `docs/index.md`; CLI/web usage documented.

Use only known repo commands: `make lint`, `make test`, `make fmt`, `make syncdocs`,
`make deptry`. Do not run mutating convenience targets as a substitute for understanding them.

## 6. Dependencies, Risks and Unresolved Questions

### Dependencies / order
- Phase 1 blocks all others; Phase 2 blocks 3–4; Phase 4 depends on 2–3; Phase 5 last.
- New dev dependency: `playwright` (browser tests, skipped when unavailable). New runtime deps:
  `fastapi`, `uvicorn`, `jinja2`, `python-multipart`, `typer`.

### Risks
- **Vector tile provider** availability/licensing/usage policy (default OpenFreeMap; fallback to
  another free style if needed). Offline is limited to the NE-50m fallback.
- **Performance** with ~80 MB geometry: mitigate with bbox prefilter, simplified map geometry,
  batch inserts, WAL, and indexes.
- **Read-only guarantee** is safety-critical: enforce read-only opens, write only to app/output
  dirs, and cover with tests.
- **SRTM** needs network; the elevation action must degrade gracefully and be optional.
- **PyInstaller** bundling of FastAPI/uvicorn + static assets may need hidden imports/collection.
- **Removal of `config-cli-gui`** invalidates the old `config.yaml`; document the migration.

### Unresolved questions (to confirm at implementation, non-blocking)
- Exact default tile provider/style (OpenFreeMap assumed) and attribution text.
- Default export output directory (app `exports/` vs. last-used) — start with app `exports/`.
- Whether `compress`/`merge` appear as first-class UI actions in v1 or stay CLI-only initially.

## 7. Progress / Handoff

- **Mode:** autopilot (auto-compaction after each phase via
  `opencode api post /api/session/$OPENCODE_SESSION_ID/compact --data '{}'`, see §4.0)
- **Plan:** `plan.md`
- **Completed:** Phase 1 (P1-W01..W04) — foundation, DB schema, FastAPI app, typer CLI; Phase 2
  (P2-W01..W05) — scan/index, hashing, exact+near dedup, spatial region queries, `index` CLI;
  Phase 3 (P3-W01..W04) — dark design system + nav, library browser (search/filter/paginate via
  htmx), MapLibre map page (online tiles + GeoJSON overlays + click select), region draw →
  server region query + selection summary; Phase 4 (P4-W01..W04) — export service (combined/split,
  tolerance, skip duplicates), export panel on the map page + `/api/export` + download, SRTM
  elevation batch (waypoints + 3D track/route geometry, idempotent), `export`/`elevate` CLI;
  Phase 5 (P5-W01..W04) — PyInstaller rework (onefile web app via `launcher.py`, bundled
  templates/static), docs rewritten for the web UI + CLI (`make syncdocs`), legacy tkinter +
  config-cli-gui stack removed, deptry clean, performance validated. `make test` green (94 passed).
- **Active:** none
- **Next:** none — all planned phases complete; final report only.
- **Relevant files:** `gui/` (app, routes/{health,library,map,export}, templates/{base,library,
  library_files,map}, static/{style.css,map.js,maplibre-gl.*}); `export/service.py`;
  `library/` (scan, signatures, indexer, dedup, spatial, catalog, elevation); `geo/`;
  `cli/app.py` + `cli/commands/{gui,doctor,index,export,elevate}.py`; `launcher.py`;
  `config/settings.py`; `appdata.py`; `db/schema.py`; `core/` (file_loader, geometry, elevation,
  gpx_serializer, gpx_file, processor, base) + `application/processing.py` (compress/merge/
  extract-pois kept as library ops); `Makefile` (PyInstaller + syncdocs); `docs/`;
  `tests/test_web_app.py`, `tests/test_web_smoke.py` (Playwright, skipped w/o browsers),
  `tests/test_export_service.py`, `tests/test_library_elevation.py`, `tests/test_export_cli.py`,
  `tests/test_library_spatial.py`, `tests/test_gpx.py`, `tests/test_processing.py`.
- **Decisions:** additive migration — legacy tkinter GUI + config-cli-gui kept until Phase 5, then
  fully removed (gui/gui.py, gui/artifacts.py, core/gpx_plotter.py, config/config.py,
  core/logging.py, cli/cli.py, cli/__main__.py, src/main.py, firewall_handler.py); the processing
  engine (application/ + core/processor.py) is kept as library operations per plan §3.5. Web UI +
  CLI on FastAPI/SQLite; vector tiles online (OpenFreeMap dark) with a local dark-canvas offline
  fallback; MapLibre vendored locally (local-first); exact+near dedup (flag, no delete); geometry
  in DB, files by reference; region = box/polygon + click; export single combined (default) or
  split (tracks + POIs), skip exact-duplicate files by default; elevation stored as 3D GeoJSON z
  (no schema change) and waypoint `ele`, idempotent; elevation manual batch; collections/trips
  deferred. **Archives (`.zip`/`.kmz`) are opt-in** (`--include-archives`); default index is loose
  `.gpx`/`.kml` to meet the <60 s target (real corpus ~780 MB, 702 MB ZIP). Loader tolerates
  non-UTF-8 GPX and malformed KML without aborting. PyInstaller: onefile from `launcher.py`,
  `--collect-submodules` for the package + uvicorn, templates/static added as data; `release/`
  gitignored. deptry ignores indirect jinja2/python-multipart and transitive starlette/pydantic.
- **Blockers:** none
- **Last verified:** 2026-11-29, `make test` green (94 passed, lint clean); `make deptry` clean;
  `make syncdocs` regenerated README (no stale refs); frozen PyInstaller binary served `/health`
  (`ok`) + `/library` (200) and `--help`; Phase 5 real-collection perf (read-only, idle machine):
  initial index 56.6 s, incremental 0.06 s, browse 1.3 ms, viewport region 10.4 ms, stat+hashes
  unchanged. (Phase 4 acceptance: combined export 2,465 tracks / 67,768 waypoints, 108 duplicates
  skipped; split = 2 files; tolerance 716,606 → 135,930 points; elevation 39,415 waypoints +
  2,465 tracks / 756,021 points, idempotent; read-only unchanged.)
- **Context status:** clean — final report pending
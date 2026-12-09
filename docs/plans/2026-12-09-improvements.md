# Improvements Plan 2026-12-09 — Performance, Selection UX, Map UX, Safety, Background Indexing

## Objective and desired outcome

Raise the five highest-impact improvements identified in the 2026-12-09 analysis
(architecture/performance + GUI/usability exploration, verified against the code):

1. Make the hot database read paths index-friendly (region query, library page, folder expansion).
2. Make the current selection visible at a glance in the library/export tables and on the Export page.
3. Make map-click selection additive/toggle and add a "zoom to selection" recovery action.
4. Ship the referenced-but-untracked `confirm.js` so destructive-action confirmations actually work,
   guarded by a regression test that every referenced static asset exists.
5. Run Settings indexing in the background with status polling instead of a blocking request,
   backed by a write-transaction lock on the shared SQLite connection.

## Scope, constraints and explicit non-goals

- Mandatory: P1–P5 below. Each phase is independently testable and committable.
- Constraints: default branch `main`; source (productive) files are read-only; preserve all
  existing behavior unless a work package says otherwise; English docs/comments/UI text;
  `make lint` + pytest must pass before every push.
- Non-goals: viewport-bounded map GeoJSON loading, async whole-app rewrite, schema version bump
  or data migration (indexes are additive `IF NOT EXISTS`), Playwright suite, dark-mode toggle.

## Architecture and decisions

- Indexes are declared in `INITIAL_SCHEMA` (`db/schema.py`); `ensure_schema` already runs it with
  `IF NOT EXISTS` on every connect, so existing databases gain the indexes without migration.
- The region-query prefilter splits the `OR bbox IS NULL` path into a second indexed query so
  SQLite can use the new bbox indexes for the bounded path; NULL-bbox rows keep current semantics.
- Duplicate flag on a library page becomes a correlated `EXISTS` probe using `idx_files_sha256`
  instead of a full-table `GROUP BY` per page render.
- Folder expansion uses a half-open index range `relative_path >= prefix AND relative_path < successor`
  on the existing `UNIQUE(source_root_id, relative_path)` index (exact, case-sensitive, no LIKE surprises).
- Selection visibility is client-side only: `library.js` toggles row classes from the same state it
  already syncs into checkboxes; no new endpoints.
- Map click switches from `selection.only()` to the existing `selection.toggle()` (keeps focus
  semantics); rectangle selection stays additive. "Zoom to selection" reuses `boundsOf`/`fitBounds`.
- Background indexing: one job at a time stored on `app.state`; `WorkspaceDatabase.transaction()`
  gains a reentrant lock so write transactions from request threads and the job thread serialize.
  The Settings page polls a JSON status endpoint and reloads with the existing `?indexed=` notice.

## Phase 1: Database query performance `[x]`

**Objective:** Region queries, library paging and folder expansion use indexes instead of scans.

- [x] P1-W01: Add bbox indexes for `tracks`/`routes` and `(lat, lon)` for `waypoints` in `INITIAL_SCHEMA`; split the NULL-bbox path in `library/spatial.py:_line_rows` into a separate query so the bounded path is indexable.
- [x] P1-W02: Replace the per-page `duplicate_file_ids()` full-table aggregation in `library/catalog.py:query_files` with a correlated `EXISTS` duplicate flag.
- [x] P1-W03: Rewrite `matching_file_ids_in_folder` prefix filter as a half-open range scan on `(source_root_id, relative_path)`.
- [x] P1-W04: Tests: region query still returns NULL-bbox lines and bounded lines; duplicate flag correct on a page; folder expansion returns exactly the subtree (incl. sibling-prefix edge case).

**Acceptance criteria**

- New indexes exist after `ensure_schema` on a fresh and on a pre-existing database.
- `query_files` no longer calls `duplicate_file_ids`; page rows carry the same `is_exact_duplicate` values.
- Folder selection never matches a sibling directory sharing a name prefix (e.g. `a/b` vs `a/bc`).

**Phase gate:** `uv run pytest -q` green; push + CI green before Phase 2.

## Phase 2: Selection visibility in library/export `[x]`

**Objective:** Users see which rows/files are selected without reading checkboxes one by one.

- [x] P2-W01: `library.js:renderSelection` toggles `is-selected` / `is-partially-selected` classes on each file row (`<tr>`) mirroring checkbox/indeterminate state; add matching styles in `style.css`.
- [x] P2-W02: `export.js` shows the live selected count (and kind breakdown) in the export hint via the existing `gpx-selection-change` event, and clears it when the selection empties.
- [x] P2-W03: Tests: rendered pages contain the hooks/classes; static JS referenced by templates contains the row-class and count logic (string-level assertions like existing web tests).

**Acceptance criteria**

- Fully selected rows, partially selected rows and unselected rows are visually distinct and stay in sync after htmx swaps and selection changes on Library and Export pages.
- Export hint reads e.g. "3 artifact(s) selected" while a selection exists; export button enable/disable unchanged.

**Phase gate:** pytest + lint green.

## Phase 3: Map selection UX `[x]`

**Objective:** Map clicks refine the selection instead of wiping it; lost map context is one click away.

- [x] P3-W01: Map click on a track/route/waypoint layer calls `selection.toggle(...)` instead of `selection.only(...)`; update the inline comment. Rectangle selection behavior unchanged.
- [x] P3-W02: Add a "Zoom to selection" button in `map.html` toolbar wired in `map.js` to `fitBounds` over the currently selected features (falls back to all features when nothing is selected).
- [x] P3-W03: Tests: template contains the button hook; `map.js` contains toggle + zoom wiring (string assertions); existing selection-state behavior untouched.

**Acceptance criteria**

- Clicking a second artifact adds it; clicking a selected artifact removes it; focus/profile behavior still follows the clicked artifact when added.
- The zoom button recenters on the selection after pan/zoom without changing the selection.

**Phase gate:** pytest + lint green; push (batch with P1–P2 commits) + CI green.

## Phase 4: Ship confirm dialogs + static-asset guard `[x]`

**Objective:** `data-confirm` destructive actions work from a fresh clone; missing static assets fail CI.

- [x] P4-W01: Track `src/gpx_kml_converter/gui/static/confirm.js` (already referenced by `base.html`, used by `settings.html` root-remove/prune actions).
- [x] P4-W02: Regression test: every `/static/...` reference in templates and every `data-confirm` usage resolves to an existing file / shipped script; settings page HTML still exposes the confirm attributes.

**Acceptance criteria**

- Fresh-clone file tree contains `confirm.js`; `GET /static/confirm.js` serves 200 in web tests.
- The asset test fails if a template references a missing static file.

**Phase gate:** pytest + lint green.

## Phase 5: Background indexing with progress feedback `[x]`

**Objective:** Large-library indexing no longer freezes the Settings request; progress and result are visible.

- [x] P5-W01: Serialize write transactions: `WorkspaceDatabase.transaction()` acquires a reentrant lock (`threading.RLock`) held for the whole transaction.
- [x] P5-W02: Settings index/reindex POSTs start a single background thread job (stored on `app.state`, with mode + result/error) and redirect to `/settings?indexing=1`; a second POST while running does not start another job. New `GET /api/settings/index-status` returns `{running, mode, files_indexed, error}`.
- [x] P5-W03: Settings page shows an "Indexing…" status line and polls the status endpoint (`gui/static/indexing.js`, included from `settings.html`); on completion it reloads to the existing `?indexed=N` / `?reindexed=N` notice. Buttons are disabled while a job runs.
- [x] P5-W04: Tests: with a fake slower indexer, POST returns promptly, status reports running, a concurrent POST starts no second job, and after release the status reports the count; transaction lock admits nested same-thread use.

**Acceptance criteria**

- Index/reindex requests return immediately; the page indicates progress and ends with the existing finished-notice including the file count.
- Only one indexing job runs at a time; job errors surface in the status payload instead of hanging the page.
- CLI indexing and all existing tests unchanged in behavior.

**Phase gate:** pytest + lint green; push + CI green; close agent-created phase issues.

## Acceptance criteria and verification expectations

- Per phase: relevant pytest files pass; before each push `make lint` and full `uv run pytest -q` pass.
- After each push: monitor GitHub CI for the pushed commit; repair at most twice, then stop and report.
- No behavior regressions: 166-test baseline stays green (plus new tests).

## Dependencies, risks and unresolved questions

- P5 depends on P1's transaction usage staying intact (indexer already writes via `database.transaction()`).
- Risk: holding the write lock during a background index blocks other writes (by design); reads unaffected (WAL).
- Risk: polling JS timers in tests — status endpoint is tested directly, JS wiring by string assertions.
- Deferred (not in the five): viewport-bounded GeoJSON, DB write-lock beyond transactions, test-file split.

## Progress / Handoff

- **Mode:** autopilot
- **Plan:** `docs/plans/2026-12-09-improvements.md`
- **Completed:** analysis + plan (2026-12-09); baseline 166 tests green
- **Active:** none (P5 committing; P1-P4 pushed, CI green through a93d017 / run 48370838955, issues #40-#43 closed)
- **Next:** push P5 + CI green, then close #44 and finish
- **Completed log:** 2026-12-09 P1 (schema/spatial/catalog + tests, 170 passed, lint green) Refs #40; 2026-12-09 P2 (library row classes + export hint + CSS + web test, 171 passed, lint green) Refs #41; 2026-12-09 P3 (map toggle + zoom-to-selection + web test, 172 passed, lint green) Refs #42; 2026-12-09 P4 (confirm.js tracked + static-asset guard tests, 174 passed, lint green) Refs #43; 2026-12-09 P5 (transaction RLock + background index job/status/polling + tests, 177 passed, lint green) Refs #44
- **Relevant files:** `src/gpx_kml_converter/db/schema.py`, `library/spatial.py`, `library/catalog.py`, `library/dedup.py`, `gui/static/library.js`, `gui/static/export.js`, `gui/static/map.js`, `gui/routes/settings.py`, `db/schema.py:WorkspaceDatabase`
- **Decisions:** best-5 = P1 DB indexes/queries, P2 selection visibility, P3 map toggle+zoom, P4 confirm.js+asset guard, P5 background indexing+tx lock. Export-overwrite candidate dropped ( `_unique_path` already prevents it, `export/service.py:159`).
- **Blockers:** none. Untracked user files (`.idea/`, `.serena/`, `plan.md`, `plan-elevation-map.md`) left untouched; `confirm.js` intentionally tracked in P4.
- **Last verified:** 2026-12-09, P5: `make lint` green, `uv run pytest -q` 177 passed; pushed through P4 a93d017, CI run 48370838955 success
- **Context status:** clean

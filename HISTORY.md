Changelog
=========


(unreleased)
------------
- Feat(gui): prune uncurated data, per-root remove, pager select-all,
  length/size columns Refs #38. [Paul Magister]
- Feat(gui): header export dialog, full-width library, wider map,
  compact rows Refs #37. [Paul Magister]
- Feat(gui): scrollable left details rail and right export tool sidebar
  Refs #36. [Paul Magister]
- Feat(gui): smooth elevation gain/loss and compact left details sidebar
  Refs #35. [Paul Magister]
- Feat(gui): add force re-index and enrich-all to settings, grid
  elevation profile Refs #34. [Paul Magister]
- Feat(library): add expandable archive contents view Refs #33. [Paul
  Magister]
- Feat(gui): move elevation profile below map and single-select tracks
  Refs #32. [Paul Magister]
- Feat(elevation): preserve source elevation and add on-demand
  enrichment Refs #31. [Paul Magister]
- Test+docs: harden selection workflow coverage and docs Refs #25. [Paul
  Magister]
- Test(export): cover mixed-kind and source-integrity for selected
  export Refs #26. [Paul Magister]
- Feat(gui): add selection elevation metrics and profile view Refs #29.
  [Paul Magister]
- Unversion plan.md. [Paul Magister]
- Feat(library): select files folders and filtered results Refs #28.
  [Copilot, Paul Magister]
- Feat(map): add additive selection and selection export Refs #30 #26.
  [Copilot, Paul Magister]
- Feat(selection): add fresh selection schema and region APIs Refs #27.
  [Copilot, Paul Magister]
- Feat(gui): nature-inspired light theme and selectable map style Refs
  #24. [Paul Magister]

  Restyle the web UI with a nature-inspired light palette and make the map
  rendering style configurable. A new persisted map_style setting selects among
  the OpenFreeMap styles (liberty, bright, positron, fiord, dark), defaulting to
  the bright liberty style instead of dark. The Settings page exposes the
  selector and map overlays use colors suited to a light basemap.
- Rework AGENTS.md. [Paul Magister]
- Correct zip files. [Paul Magister]
- Feat(settings): curated source roots, per-path archives and default
  export quality Refs #23. [Paul Magister]

  - settings: add SourceRoot model plus source_roots and export_tolerance
    preferences (persisted in preferences.json)
  - library: index_source_roots groups curated roots by their archive flag so
    .zip/.kmz are included by default and can be opted out per path
  - cli: 'index' paths are now optional and default to the configured roots
  - gui: compact Settings page to add/remove directories, toggle archives,
    set the default export tolerance and index configured roots; map export
    form pre-fills the configured tolerance
  - tests: settings round-trip, curated per-path archives, index without paths,
    settings page GET/POST and index action
  - docs: document the Settings page and the optional index paths
- Chore(idea): fix run configs for the web UI and typer CLI entry point.
  [Paul Magister]

  - module_gui: run gpx_kml_converter (no args) to start the web UI\n- module_cli: run gpx_kml_converter with 'index examples'\n- remove config_generate (config-cli-gui module removed in Phase 5)
- Docs: record Phase 5 performance validation and close plan Refs #22.
  [Paul Magister]

  - Phase 5 marked complete with measured metrics (index 56.6 s, incremental
    0.06 s, browse 1.3 ms, viewport region 10.4 ms, read-only unchanged)
  - handoff updated: all phases complete, legacy stack removal and PyInstaller
    decisions recorded
- Build+docs: rework PyInstaller for the web app and refresh docs Refs
  #22. [Paul Magister]

  - Makefile: bundle the FastAPI web app via launcher.py, collect the package
    and uvicorn submodules, add templates/static as data; drop config.yaml and
    the legacy tkinter/matplotlib/geopandas options; per-OS add-data separator
  - .gitignore: ignore the PyInstaller release/ directory
  - docs: rewrite index, web UI and CLI guides for the local-first web app;
    remove tkinter screenshots and config.md; fix install instructions
  - syncdocs: drop the removed config-cli-gui doc generator
  - verified: frozen binary serves /health and /library (200) and CLI --help
- Refactor: remove tkinter GUI and config-cli-gui stack Refs #22. [Paul
  Magister]

  - delete legacy tkinter GUI (gui/gui.py, gui/artifacts.py, core/gpx_plotter.py)
  - delete config-cli-gui integration (config/config.py, core/logging.py) and
    the old argparse CLI (cli/cli.py, cli/__main__.py) plus legacy entry points
    (src/main.py, src/firewall_handler.py)
  - drop unused deps (config-cli-gui, ttkbootstrap, matplotlib, geopandas);
    keep jinja2/python-multipart and starlette/pydantic via deptry ignores
  - core/gpx_file.py: drop config-based logging import and unused stub
  - tests: remove tkinter/CLI suites, repair test_gpx to use core.base + stdlib logger
  - make lint/test green (94 passed); deptry clean
- Feat(export): region GPX/POI export and SRTM elevation Refs #21. [Paul
  Magister]

  - export service: build combined (default) or split (tracks + POIs) GPX from a
    region, simplify by tolerance, skip exact-duplicate files by default
  - web: export panel on the map page, POST /api/export and guarded download
  - elevation batch: fill missing waypoint ele and 3D track/route geometry (z),
    idempotent; SRTM provider with progress
  - CLI: export (region or whole library) and elevate commands
  - tests: export composition/tolerance/dedup/re-import, elevation persistence
    (mocked provider), CLI dispatch, web export + download
  - plan: Phase 4 complete with measured metrics and handoff update
- Feat(web): region draw and server region selection Refs #20. [Paul
  Magister]

  - map.js: rectangle + polygon draw tools, POST /api/region, highlight and
    summarise the selected artifacts, clear resets to full library; offline-safe
  - /api/region endpoint (bbox or polygon) returning counts + FeatureCollection
  - spatial.region_feature_collection extracted for reuse by map + region routes
  - tests: region bbox/disjoint/empty and Playwright smoke (skipped w/o browsers)
  - plan: Phase 3 complete with measured metrics and handoff update
- Feat(web): MapLibre map page with GeoJSON overlays Refs #20. [Paul
  Magister]

  - vendor maplibre-gl (local-first) and add map.js: online OpenFreeMap dark
    vector tiles, offline dark-canvas fallback, track/route lines + waypoint points,
    click-to-select highlight, fit-to-data, selection counts
  - /map page and /api/map/features FeatureCollection endpoint (simplified for display)
  - spatial.library_bounds helper for whole-library extent
  - tests: map page shell, empty + populated features, library_bounds
- Feat(web): library browser with search, filter and pagination Refs
  #20. [Paul Magister]

  - library/catalog: read-only file queries with text/status/extension filters,
    pagination and exact-duplicate flags
  - /library page with stat tiles and htmx-filtered file table partial (/library/files)
  - badges for parse status, type and duplicates; bbox column; pager
  - tests: catalog queries and web page/partial rendering
- Feat(web): dark design system, base nav and map link Refs #20. [Paul
  Magister]

  - port reference dark tokens; add table, badge, form, pager and map-layout styles
  - base template nav now links Library and Map
  - mark P3-W01 complete in plan
- Docs(plan): record Phase 2 completion and measured metrics Refs #19.
  [Paul Magister]

  - mark P2-W01..W05 and Phase 2 complete\n- record real-collection acceptance metrics (44.2s index, 0.05s re-scan, read-only verified)\n- document archives opt-in decision and loader hardening; update handoff block
- Feat(cli): index command with incremental scan and opt-in archives
  Refs #19. [Paul Magister]

  - typer 'index' command: scan/index source roots, --incremental/--no-incremental,\n  --include-archives/--no-include-archives (archives opt-in for speed)\n- wires LibraryIndexer to app settings; prints a concise run summary\n- tests: run() and CLI dispatch
- Feat(library): scan, index, dedup and spatial queries over SQLite Refs
  #19. [Paul Magister]

  - geo/: bbox helpers and GeoJSON (de)serialization (shapely, RFC 7946 order)\n- library/scan: recursive read-only discovery; archives (.zip/.kmz) opt-in\n- library/signatures: geometry/name near-duplicate signatures\n- library/indexer: batch scan+parse into SQLite in one transaction, SHA-256 hashing,\n  per-file parse status, incremental re-scan by size+mtime, degenerate-geometry guard\n- library/dedup: exact (SHA-256) and near (signature) duplicate groups, canonical + duplicates\n- library/spatial: bbox/polygon region query (bbox prefilter + shapely) and map FeatureCollection\n- core/file_loader: tolerate non-UTF-8 GPX (ISO-8859-1 fallback) and malformed KML (no abort)\n- tests: geo, indexer, dedup, spatial
- Feat(web): foundation, SQLite library, FastAPI app and typer CLI Refs
  #18. [Paul Magister]

  Introduce the new local-first architecture alongside the existing code (additive migration; old tkinter GUI and config-cli-gui are retired in Phase 5 to keep the tree green):

  - appdata.py: platform config/data/cache dirs with env overrides
  - config/settings.py: Settings dataclass + preferences.json (replaces config-cli-gui)
  - db/schema.py: SQLite library schema, forward-only migrations, WorkspaceDatabase
  - gui/: FastAPI app factory, templating, dark base/library templates, static assets, /health, /shutdown, / redirect
  - cli/: typer app with gui + doctor commands; launcher.py (no args -> web UI, args -> CLI)
  - pyproject: add fastapi/uvicorn/jinja2/python-multipart/typer (+ dev playwright/httpx2), new entry points, package-data
  - tests: db, settings and web-app boot coverage
- Remove old plan.md. [Paul Magister]
- Add some more example gpx files. [Paul Magister]
- Chore: remove mirrored opencode skills from local .agents/skills.
  [Paul Magister]

  Remove git-workflow, mission-planning, workflow-autopilot and
  workflow-standard from .agents/skills/ as they are now provided
  centrally in the global Opencode skills directory. Existing uncommitted
  changes (.github/workflows/main.yml, GPX-Dateien, .idea/) are not part
  of this commit.

  Refs #15
- Merge pull request #14 from pamagister/ci/linux-opt-in. [Paul
  Magister]

  Ci/linux opt in
- Ci(gpx-kml-converter): clarify required Linux check in main workflow.
  [Paul Magister]

  Refs #13
- Ci(gpx-kml-converter): Linux always-on, Win/macOS opt-in via --all.
  [Paul Magister]

  - flags job detects --all opt-in from commit subject / PR title / input
  - Linux test job (make test) always runs
  - Windows/macOS test jobs only run with build_all=true
  - Release DAG: quality gate blocks release/PyPI; build-linux always,
    build-windows/build-macos only opt-in
  - Separate build-*-yml workflows consolidated into release.yml
  - setup-environment uses cached setup-uv@v10.3.3

  Refs #13


1.2.1 (2026-11-10)
------------------
- Docs: Update HISTORY.md for release 1.2.1. [Paul Magister]
- Ci(gpx-kml-converter): clarify required Linux check in main workflow.
  [Paul Magister]

  Refs #13
- Ci(gpx-kml-converter): Linux always-on, Win/macOS opt-in via --all.
  [Paul Magister]

  - flags job detects --all opt-in from commit subject / PR title / input
  - Linux test job (make test) always runs
  - Windows/macOS test jobs only run with build_all=true
  - Release DAG: quality gate blocks release/PyPI; build-linux always,
    build-windows/build-macos only opt-in
  - Separate build-*-yml workflows consolidated into release.yml
  - setup-environment uses cached setup-uv@v10.3.3

  Refs #13
- Docs(plan): mark all phases complete. [Paul Magister]
- Docs(gui): GUI first-steps and troubleshooting documentation (Phase 5)
  [Paul Magister]

  Add a 'Getting started with the GUI' section to docs/usage/gui.md and
  docs/index.md (regenerating README.md), plus a Troubleshooting block
  covering SRTM, KML, empty log, output path, and empty workspace.

  Refs #12
- Feat(gui): per-run output directory override (Phase 4.2) [Paul
  Magister]

  Add a 'Choose Output Folder' option so the user can select a custom output
  directory for the current processing run, overriding the global settings path.
  When unset, the default settings path is used. Adds tests for the chooser and
  for passing the custom directory through to processing.

  Refs #12
- Feat(gui): preview with confirmation before processing (Phase 4.1)
  [Paul Magister]

  Show a processing preview with file and point counts and require explicit
  confirmation before starting. When nothing is individually selected, the
  existing 'process all files?' confirmation covers this. Adds tests for
  cancel/confirm behavior.

  Refs #12
- Feat(gui): recently opened files menu (Phase 4.3) [Paul Magister]

  Add a Recent Files submenu to the File menu tracking up to 5 recently opened
  files. Recent files can be re-opened directly; missing entries are removed.
  Adds tests for dedup/max-5 handling and missing-file removal.

  Refs #12
- Feat(gui): visual design and information architecture (Phase 3) [Paul
  Magister]

  - Layout: workspace takes more space than the map; map permanently visible.
  - Icons on the three processing buttons for quick visual recognition.
  - Empty-state onboarding hint when no input files are loaded.
  - About dialog shows real version from _version.py and author.

  Refs #12
- Docs(plan): mark Phase 6 (English translation) complete. [Paul
  Magister]
- Feat(gui): transfer GUI labels, dialogs, comments to English. [Paul
  Magister]

  Translate user-visible strings and code comments from German to English. Rename compress mode label to Compress Files per plan decision.
- Docs(plan): mark Phase 2 complete, drop 2.3, add Phase 6 English
  translation. [Paul Magister]

  Phase 1 complete; Phase 2 complete with workpackage 2.3 (Drag & Drop)
  dropped per user decision to stay on tkinter without new dependencies.
  Add Phase 6 to transfer GUI labels, comments, and documentation to English.

  Refs #11, Refs #12
- Allways english. [Paul Magister]
- Docs(plan): Fortschritts-/Handoff-Eintrag nach Phase 1 und Phase 2
  (teilweise) [Paul Magister]

  Phase 1 abgeschlossen (Logging, Fortschritt, Zusammenfassung). Phase 2
  teilweise umgesetzt (Clear-Workspace-Bestätigung, Selektions-Warnung,
  Undo). Drag & Drop (2.3) ist blockiert wegen fehlender
  tkinterdnd2-Abhängigkeit.

  Refs #11, Refs #12
- Feat(gui): one-level undo for workspace removal. [Paul Magister]

  Add an Undo button that restores the workspace state before the last file
  or artifact removal. The state is deep-copied before each removal so the
  original file on disk is never modified. The button is enabled only when
  an undoable state exists and is disabled after undoing.

  Refs #12
- Feat(gui): confirm processing all files when nothing is selected.
  [Paul Magister]

  When no input file is individually selected, processing would silently
  use all loaded inputs. Now a confirmation dialog ('Alle X Dateien
  verarbeiten?') is shown first and can be cancelled. Adds tests covering
  both the cancel and confirm paths.

  Refs #12
- Feat(gui): confirm Clear Workspace before clearing. [Paul Magister]

  Clear Workspace now requires explicit user confirmation via a yes/no
  dialog; cancellation leaves the workspace unchanged. Adds tests covering
  both the cancel and confirm paths.

  Refs #12
- Feat(gui): completion summary with clickable output path. [Paul
  Magister]

  Add a completion summary area below the log panel showing how many files
  were processed, in which mode, and where the results lie. The output path
  is a clickable link that opens the containing folder. Processing errors
  are shown non-blockingly in the main window and log panel. Adds tests for
  summary and error display.

  Refs #11
- Feat(gui): deterministic progress bar and current-file label. [Paul
  Magister]

  Replace the indeterminate progress bar with a determinate one (0 to 100
  over the processing run) and show a current-file label ('Verarbeite X von
  Y') next to it. Processing errors are shown non-blockingly in the UI and
  log panel instead of a blocking message box.

  Refs #11
- Feat(gui): integrate docked log panel into main window. [Paul
  Magister]

  Add a persistent Log Output panel to the bottom of the main window so
  status, progress and errors are visible without opening a separate
  window. The separate 'View -> Show Log' Toplevel remains available and
  mirrors the same live output. Log level selector and Clear Log button
  are available in both panels.

  Refs #11
- Plan für: UX/UI- und Workflow-Verbesserungen für gpx-kml-converter.
  [Paul Magister]
- Use my new AGENTS.md with agentic loop workflow. [Paul Magister]
- Fix(gui): delay context menu and support mixed-selection deletion.
  [Paul Magister]

  - Delay the browser context menu popup via after_idle so a short right-click
    no longer immediately invokes the top entry.
  - Remove selected artifacts in place from the in-memory GPX object instead of
    creating a generated working copy under Generated.
  - Support deleting mixed artifact types and selections spanning multiple GPX
    files (collapsed or expanded) without the one-type dialog.

  Refs #10
- Fix(gui): remove artifacts in place without creating working copies.
  [Paul Magister]

  Removing tracks, routes or POIs now mutates the in-memory GPX object held
  under Inputs directly instead of producing a generated working copy under
  Generated. The original file on disk is never modified.

  Refs #10
- Add workflow skills. [Paul Magister]


1.2.0 (2026-10-09)
------------------
- Docs: Update HISTORY.md for release 1.2.0. [Paul Magister]
- Move _version.py to gitignore. [Paul Magister]


1.1.5 (2026-10-09)
------------------
- Docs: Update HISTORY.md for release 1.1.5. [Paul Magister]
- Fix github action tests for macos. [Paul Magister]


1.1.4 (2026-10-09)
------------------
- Docs: Update HISTORY.md for release 1.1.4. [Paul Magister]
- Add AGENTS.md and harmonize docs generation. [Paul Magister]
- Add AGENTS.md. [Paul Magister]
- Generate user docs. [Paul Magister]
- #AI-Engineering: Implemented the workspace context actions and
  processing updates. Right-click menus now offer Remove from Workspace
  and Open Containing Folder; Delete removes the same eligible
  selection. File removal never deletes disk files. Removing tracks,
  routes, or POIs—including all items under a category—creates an in-
  memory Generated copy and preserves the original. Mixed selection
  types are blocked, and double-clicking an unsaved copy opens its
  source with a warning in the log. Renamed Compress Files to Process
  Files. Processing now uses source-based timestamped filenames, ZIP
  results go into a folder named after the archive stem, and Merge
  writes a timestamped GPX at the output directory’s top level. Explicit
  --output remains an override. Updated the GUI/CLI docs and condensed
  the UX handoff into UX_GUI_TODO.md, UX_GUI_Prompt.md, and
  UX_GUI_DONE.md. [Paul Magister]
- #AI-Engineering: Implemented the three high-priority UX follow-ups:
  the workspace now spans the left side, the inspector and elevation
  profile stack in the center, and the map stays on the right. The log
  starts hidden but remains available from View > Show Log. Files and
  non-empty Tracks/Routes/POIs folders start collapsed; selecting a
  folder inspects its file without changing batch selection. [Paul
  Magister]
- #AI-Engineering: Implemented the artifact-inspector workspace: a left-
  side Inputs/Generated tree, cached file summaries in a context-
  sensitive inspector, and stable file/type/index identities for
  selection and plots. Batch multiselection and result reuse remain
  available; the map highlights the active artifact, and the elevation
  profile follows the selected track. Updated TODO_UX_GUI.md with
  delivered work and design decisions. [Paul Magister]
- #AI-Engineering: Die erste Workflow-Stufe ist umgesetzt: Alle GUI-
  Buttons — einschließlich der Matplotlib-Werkzeuge — verwenden nun Text
  statt Icons. Neu geladene Dateien sind standardmäßig ausgewählt;
  Select All Inputs wählt alle Dateien, und bei leerer Auswahl werden
  alle geladenen Dateien verarbeitet. Ausgewählte Ergebnisse lassen sich
  wieder zu den Eingaben hinzufügen, ohne sie aus der Ergebnisliste zu
  entfernen. [Paul Magister]
- Lilienstein.gpx umbenennen und elevation entfernen (für Tests) [Paul
  Magister]
- #AI-Engineering: core/base.py ist jetzt in fokussierte Module
  aufgeteilt: file_loader.py für GPX/KML/ZIP, geometry.py für
  Punktoptimierung, elevation.py für Höhenzugriff, gpx_serializer.py für
  Ausgabe und processor.py für Verarbeitung. Die bisherige core.base-API
  bleibt als Kompatibilitätsfassade erhalten. CLI und GUI verwenden die
  neuen Module direkt. SRTM bleibt bei aktivierter Elevation der
  Standardversuch. Der Zugriff ist injizierbar; wenn keine Höhe
  verfügbar ist, bleiben Quellhöhe oder 0 erhalten. Automatische
  Netzwerk- und Firewalldiagnose wurde aus der Verarbeitung entfernt.
  Ein echter Offline-Modus ist noch eine offene Produktentscheidung, da
  die SRTM-Bibliothek bei einem Cache-Miss weiterhin Netzwerkzugriffe
  versuchen kann. [Paul Magister]
- #AI-Engineering: Die erste größere Verbesserung ist umgesetzt: CLI und
  GUI nutzen jetzt denselben Verarbeitungsservice für Komprimieren,
  Zusammenführen und POI-Extraktion. Der CLI-Dispatch-Test verwendet
  echte GPX-Dateien statt Mocks; zusätzliche Service-Tests prüfen
  erzeugte GPX-Dateien durch erneutes Einlesen. Die Architekturpunkte
  und Folgearbeiten stehen in TODO.md. [Paul Magister]


1.1.3 (2026-10-07)
------------------
- Docs: Update HISTORY.md for release 1.1.3. [Paul Magister]
- Seit Commit bb514f3 stehen die Doku-Abhängigkeiten in [dependency-
  groups], Read the Docs installierte aber weiterhin das pip-Extra
  .[docs]. Dadurch wurde mkdocs-awesome-nav nicht installiert. Ich habe
  .readthedocs.yaml auf Read the Docs’ uv-Integration mit der Gruppe
  docs umgestellt. Hinweis: uv sync wählt standardmäßig auch die dev-
  Gruppe aus. [Paul Magister]
- Die Windows-Fehlerursache ist behoben: Der CLI-Aufruf schließt jetzt
  seine Log-Handler auch bei Fehlern, und beim erneuten Initialisieren
  werden vorhandene Handler ordnungsgemäß geschlossen. Dadurch bleiben
  keine Logdateien in temporären Testverzeichnissen gesperrt. Eine
  Regressionstest-Abdeckung prüft, dass der Logdatei-Handler nach der
  CLI-Ausführung geschlossen ist. [Paul Magister]
- Remove copy-paste-ini files from makefile. [Paul Magister]


1.1.2 (2026-10-07)
------------------
- Docs: Update HISTORY.md for release 1.1.2. [Paul Magister]
- Beim Merge bleiben jetzt Beschreibungen aus GPX und KML erhalten – bei
  Wegpunkten, Tracks, Routen und Trackpunkten. Trackpunkte mit
  Beschreibung werden außerdem nicht durch die Geometrievereinfachung
  entfernt. Das Bereinigen im Komprimierungsmodus bleibt unverändert.
  [Paul Magister]


1.1.1 (2026-10-07)
------------------
- Docs: Update HISTORY.md for release 1.1.1. [Paul Magister]
- Add tests and example files for merging gpx and kml with only pois
  inside. [Paul Magister]
- Add lxml runtime dependency. [Paul Magister]


1.1.0 (2026-10-07)
------------------
- Docs: Update HISTORY.md for release 1.1.0. [Paul Magister]
- Das bestehende CLI unterstützt jetzt --mode add-poi. gpx-kml-converter
  --mode add-poi --lat 51.0632 --lon 13.7421 \   --name "Historic Cafe"
  --desc "Coffee shop" --sym Coffee --ele 115 input.gpx. [Paul Magister]
- Update cli-config-gui, improve makefile. [Paul Magister]
- Use the new and improved cli generator. [Paul Magister]


1.0.9 (2026-10-02)
------------------
- Docs: Update HISTORY.md for release 1.0.9. [Paul Magister]
- Use config-cli-gui in new version. [Paul Magister]
- Implement douglas-peucker algorithm for track optimization improve
  cli. [Paul Magister]


1.0.8 (2026-10-02)
------------------
- Docs: Update HISTORY.md for release 1.0.8. [Paul Magister]
- Improve install.m instructions. [Paul Magister]
- Bump python to <3.14. [Paul Magister]


1.0.7 (2026-07-07)
------------------
- Docs: Update HISTORY.md for release 1.0.7. [Paul Magister]
- Fix pylint: remove import. [Paul Magister]


1.0.6 (2026-07-07)
------------------
- Docs: Update HISTORY.md for release 1.0.6. [Paul Magister]
- Update config-cli-gui: dark mode and updated gui-config concept. [Paul
  Magister]
- Update config-cli-gui: dark mode and updated gui-config concept. [Paul
  Magister]
- Update config-cli-gui. [Paul Magister]
- Remove unused tool_tip.py. [Paul Magister]


1.0.5 (2025-11-14)
------------------
- Docs: Update HISTORY.md for release 1.0.5. [Paul Magister]
- Makefile: run precommit before release to get proper formatted code.
  [Paul Magister]
- Fix compatibility between cli and gui interface. [Paul Magister]
- Proper configurations. [Paul Magister]
- Switch to new config_cli_gui version: code fixes. [Paul Magister]
- Switch to new config_cli_gui version. [Paul Magister]


1.0.4 (2025-06-27)
------------------
- Feat #6: preserve altitute plot when losing focus. [Paul Magister]
- Feat #6: fix tests. [Paul Magister]
- Feat #6: add functionality for altitute profile. [Paul Magister]
- Feat #6: Optimize waypoints. [Paul Magister]
- Feat #6: Optimize waypoints. [Paul Magister]
- Feat #6: GUI restructuring. [Paul Magister]
- Feat #5: callback/refresh: _update_selected_file_display. [Paul
  Magister]
- Feat #5: performance improvements: Restructuring GPX object handling.
  [Paul Magister]
- Feat #4: refactor classes: move gpx_plotter out. [Paul Magister]
- Feat #4: refactor classes: move gpx_plotter out. [Paul Magister]


1.0.3 (2025-06-24)
------------------
- Feat #4: remove padx and pady. [Paul Magister]
- Feat #4: Add map visualization: make window sizes resizable. [Paul
  Magister]
- Feat #4: Add map visualization and metadata info box #4. [Paul
  Magister]


1.0.2 (2025-06-23)
------------------
- Feat #3: update libs: fix example config.yaml generation. [Paul
  Magister]
- Feat #3: Update makefile with pytree and update_funding.py. [Paul
  Magister]
- Feat #3: update libs. [Paul Magister]
- Switch to use config-cli-gui lib. [Paul Magister]
- Update README.md from docs/index.md. [github-actions]


1.0.1 (2025-06-21)
------------------
- Add gui description, images and a new icon. [Paul Magister]
- Use hard link in doc, remove unnecessary core. [Paul Magister]
- Release history. [Paul Magister]
- Update README.md from docs/index.md. [github-actions]


1.0.0 (2025-06-21)
------------------
- Update and clean docs. [Paul Magister]
- Update HISTORY.md. [Paul Magister]


0.0.1 (2025-06-21)
------------------
- Adjust build macos. [Paul Magister]
- Remove unnecessary files. [Paul Magister]
- ✅ Project renamed from template. [github-actions[bot]]
- Initial commit. [Paul Magister]



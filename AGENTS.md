# Repository Instructions

These rules apply to this Python project. Keep changes focused and follow the existing architecture.
General rule: Documentation, artifact-creation, comments, replies, GUI-Elements: allways in english. Everything in english. Even if the prompt was originally in another language.

## Project overview

`gpx-kml-converter` is a local-first tool for managing a large collection of GPX and KML files and
exporting compact GPX and POI files for a chosen region — for example to prepare the navigation data
for a vacation. It runs as a browser-based web application (FastAPI + SQLite) and ships a matching
command-line interface. The productive collection is only ever read; all derived data and exports are
written to the application's data/cache directories or to an output directory you choose.

## Tech stack

- Python with `uv` for dependency and environment management.
- FastAPI + Uvicorn, Jinja2 templates, htmx and MapLibre for the local web UI.
- Typer for the CLI; `gpxpy`, `fastkml`, `pygeoif`, `shapely` and `pyproj` for parsing and geometry;
  `srtm-py` for elevation data.
- SQLite as the single library database.
- Ruff (lint and format), pytest with coverage, deptry and mkdocs for tooling.

## Architecture (general)

The `src/gpx_kml_converter` package is layered by responsibility:

- `core/` — GPX/KML loading, geometry simplification, serialization and elevation.
- `application/` — shared orchestration reused by both the CLI and the GUI.
- `library/` — incremental indexing, deduplication, spatial queries and the file catalog.
- `geo/`, `export/`, `db/`, `config/` — geo helpers, the export service, the SQLite schema and settings.
- `cli/` — Typer commands; `gui/` — the FastAPI app, routes, templates and static assets.
- `launcher.py` starts the web UI by default and the CLI when arguments are given.

Keep new code in the layer that matches its responsibility and reuse the shared services instead of
duplicating logic across the CLI and GUI.

## Python conventions

- Target Python 3.11–3.13 as declared by `requires-python = ">=3.11,<3.14"` in `pyproject.toml`.
- Follow PEP 8 and the repository's Ruff configuration: 4-space indentation, double quotes, 100-character line length.
- Use `snake_case` for packages, modules, functions and variables; `PascalCase` for classes; and `UPPER_SNAKE_CASE` for constants.
- Use `snake_case` for importable Python names. Use `kebab-case` for distribution/repository names, CLI commands and documentation paths.
- Prefer descriptive names, type hints on public function signatures, explicit imports, context managers and focused functions.
- Add or update deterministic pytest tests for behavior changes, bug fixes and important edge cases.

## Project tooling

- Use `uv` for dependency and environment management. Declare dependencies in `pyproject.toml`.
- Use Ruff for linting and formatting, and pytest for tests. Follow the existing configuration rather than introducing alternative tools.
- Inspect the Makefile before using a target. Relevant targets:
  - `make install`: create the environment and install the project in dev mode.
  - `make lint`: Ruff lint and format checks.
  - `make test`: lint plus the test suite and coverage reports.
  - `make fmt`: mutating formatting/fix operations and documentation synchronization.
  - `make docs`: synchronize and build the documentation.
  - `make precommit`: runs formatting, tests and dependency checks; it is mutating and may install a tool.
- Do not run mutating convenience targets merely as a substitute for understanding what they do.

## Generated documentation

- `docs/index.md` is the source for `README.md`. Never edit `README.md` directly.
- After changing `docs/index.md`, run `make syncdocs` when appropriate.
- Check existing generation scripts before editing generated files.

## Agent workflow routing

Choose the workflow from the user's requested scope, not from whether they know or use the internal mode name.

- **Task mode:** A bounded change such as a review, typo fix or small documentation adjustment. Load `workflow-task`.
- **Feature mode:** One self-contained feature or bug fix not framed as execution of a plan phase. Load `workflow-feature`.
- **Autopilot:** Whenever the user asks to implement, execute or continue a plan, or names one or more phases/work packages from a plan. This includes a single selected phase. Phrases such as "implement the first phase", "execute phase 2", "continue plan.md" or "implement autonomously" are sufficient; the user does not need to say "Autopilot". Load `workflow-autopilot` and `git-workflow`.

A plan-phase request always takes precedence over the ordinary single-feature workflow, even when the selected phase is the only requested scope. Execute only the phase/work packages the user selected; do not continue into later phases without authorization.

Load the supporting skills as needed:
- `workflow-core`: shared execution loop, safety and verification rules; load before implementation work.
- `workflow-task`: bounded changes without issue, push or CI.
- `workflow-feature`: standalone features and bug fixes with issue, commit, push and CI.
- `workflow-autopilot`: plan and phase execution.
- `git-workflow`: Git, GitHub issues, commits, pushes and CI.
- `mission-planning`: turn a mission or external specification into one executable plan.

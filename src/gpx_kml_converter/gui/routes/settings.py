"""Settings page: manage curated source roots and default export quality.

The page is intentionally compact: a form lists the curated directories (each
with an "include archives" toggle), a field for the default export tolerance and
an action to index the configured roots. Preferences are persisted to
``preferences.json`` via :mod:`gpx_kml_converter.config.settings`.
"""

from __future__ import annotations

import logging
import threading

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from gpx_kml_converter.config.settings import MAP_STYLES, SourceRoot, save_settings
from gpx_kml_converter.gui.templating import TEMPLATES
from gpx_kml_converter.library.curated import (
    index_source_roots,
    remove_source_root,
    remove_uncurated_roots,
)
from gpx_kml_converter.library.elevation import apply_elevation

router = APIRouter()

logger = logging.getLogger(__name__)


def _index_job(request: Request) -> dict:
    """Return the background indexing job state stored on ``app.state``."""
    job = getattr(request.app.state, "index_job", None)
    if job is None:
        job = {
            "running": False,
            "mode": None,
            "files_indexed": 0,
            "error": None,
            "thread": None,
            "lock": threading.Lock(),
        }
        request.app.state.index_job = job
    return job


def _start_index_job(request: Request, mode: str) -> bool:
    """Start the single background indexing thread unless one is running.

    Returns ``True`` when a new job was started, ``False`` when a job was
    already running (in which case no second job is started).
    """
    job = _index_job(request)
    settings = request.app.state.settings
    database = request.app.state.database
    with job["lock"]:
        if job["running"]:
            return False
        job.update(running=True, mode=mode, files_indexed=0, error=None)

    def run() -> None:
        try:
            result = index_source_roots(
                database,
                settings.source_roots,
                incremental=mode != "reindex",
            )
        except Exception as exc:  # surface the failure via the status payload
            logger.exception("Background indexing failed")
            with job["lock"]:
                job.update(running=False, error=str(exc))
        else:
            with job["lock"]:
                job.update(running=False, files_indexed=result.files_indexed)

    thread = threading.Thread(target=run, name=f"index-{mode}", daemon=True)
    with job["lock"]:
        job["thread"] = thread
    thread.start()
    return True


def _roots_from_form(form) -> list[SourceRoot]:
    """Parse the source-root rows from a submitted form."""
    paths = form.getlist("root_path")
    archives = form.getlist("root_archives")
    roots: list[SourceRoot] = []
    for raw_path, archive_value in zip(paths, archives):
        path = raw_path.strip()
        if not path:
            continue
        roots.append(SourceRoot(path=path, include_archives=archive_value == "yes"))
    new_path = str(form.get("new_path", "")).strip()
    if new_path:
        roots.append(
            SourceRoot(path=new_path, include_archives=form.get("new_archives", "yes") == "yes")
        )
    return roots


@router.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    saved: int = 0,
    indexed: int = 0,
    reindexed: int = 0,
    indexing: int = 0,
    enriched: int = 0,
    enrich_error: int = 0,
    removed: int = 0,
    pruned: int = 0,
) -> HTMLResponse:
    """Render the compact settings form with the current preferences."""
    current = request.app.state.settings
    context = {
        "page_title": "Settings",
        "settings": current,
        "source_roots": current.source_roots,
        "map_styles": MAP_STYLES,
        "saved": saved,
        "indexed": indexed,
        "reindexed": reindexed,
        "indexing": indexing,
        "enriched": enriched,
        "enrich_error": enrich_error,
        "removed": removed,
        "pruned": pruned,
    }
    return TEMPLATES.TemplateResponse(request, "settings.html", context)


@router.post("/settings")
async def save(request: Request) -> RedirectResponse:
    """Persist the submitted preferences and redirect back to the form."""
    form = await request.form()
    roots = _roots_from_form(form)
    tolerance_raw = str(form.get("export_tolerance", "0")).strip()
    try:
        tolerance = max(0.0, float(tolerance_raw))
    except ValueError:
        tolerance = 0.0
    map_style = str(form.get("map_style", "")).strip()
    if map_style not in MAP_STYLES:
        map_style = request.app.state.settings.map_style
    settings = save_settings(source_roots=roots, export_tolerance=tolerance, map_style=map_style)
    request.app.state.settings = settings
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.post("/settings/index")
def index_configured(request: Request) -> RedirectResponse:
    """Start indexing the configured source roots in the background.

    The request returns immediately; the settings page polls
    ``GET /api/settings/index-status`` and reloads with the finished notice
    once the job completes. A second POST while a job runs starts nothing.
    """
    _start_index_job(request, "index")
    return RedirectResponse("/settings?indexing=1", status_code=303)


@router.post("/settings/reindex")
def reindex_configured(request: Request) -> RedirectResponse:
    """Re-parse every configured source root in the background.

    Incremental indexing skips files whose size, mtime and hash are unchanged.
    That is correct for speed but means source elevation added after a file was
    first indexed is not picked up. A forced re-index re-parses everything so
    stale 2D geometries gain their source elevation. Source files are only read.
    """
    _start_index_job(request, "reindex")
    return RedirectResponse("/settings?indexing=1", status_code=303)


@router.get("/api/settings/index-status")
def index_status(request: Request) -> dict:
    """Report the background indexing job: running flag, mode, count, error."""
    job = _index_job(request)
    with job["lock"]:
        return {
            "running": job["running"],
            "mode": job["mode"],
            "files_indexed": job["files_indexed"],
            "error": job["error"],
        }


@router.post("/settings/prune")
def prune_uncurated(request: Request) -> RedirectResponse:
    """Delete indexed data for roots that are no longer curated.

    Source files are never modified; re-indexing a root restores its data. The
    number of removed files is reported back to the settings page.
    """
    settings = request.app.state.settings
    database = request.app.state.database
    removed = remove_uncurated_roots(database, settings.source_roots)
    return RedirectResponse(f"/settings?pruned={removed}", status_code=303)


@router.post("/settings/root/remove")
async def remove_root(request: Request) -> RedirectResponse:
    """Remove one curated root and delete its indexed data.

    The root is identified by the submitted ``remove_root_path`` value. Both the
    preference entry and the cascaded database rows are removed; source files are
    only ever read.
    """
    form = await request.form()
    raw_path = str(form.get("remove_root_path", "")).strip()
    if raw_path:
        current = request.app.state.settings
        remaining = [root for root in current.source_roots if root.path != raw_path]
        request.app.state.settings = save_settings(source_roots=remaining)
        database = request.app.state.database
        removed = remove_source_root(database, raw_path)
        return RedirectResponse(f"/settings?removed={removed}", status_code=303)
    return RedirectResponse("/settings", status_code=303)


@router.post("/settings/enrich")
def enrich_library(request: Request) -> RedirectResponse:
    """Fill missing elevation for the whole curated library and persist it.

    Artifacts that already carry elevation are skipped, so re-running only fills
    what is still missing. When the elevation provider is unavailable the user is
    redirected back with an explicit notice instead of a silent no-op.
    """
    factory = getattr(request.app.state, "elevation_provider_factory", None)
    if factory is not None:
        provider = factory()
    else:
        from gpx_kml_converter.core.elevation import SRTMElevationProvider

        provider = SRTMElevationProvider(logging.getLogger("gpx_kml_converter.elevation"))
    if not getattr(provider, "is_available", True):
        return RedirectResponse("/settings?enrich_error=1", status_code=303)
    database = request.app.state.database
    result = apply_elevation(database.connect(), provider)
    return RedirectResponse(f"/settings?enriched={result.artifacts_filled}", status_code=303)

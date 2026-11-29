"""Settings page: manage curated source roots and default export quality.

The page is intentionally compact: a form lists the curated directories (each
with an "include archives" toggle), a field for the default export tolerance and
an action to index the configured roots. Preferences are persisted to
``preferences.json`` via :mod:`gpx_kml_converter.config.settings`.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from gpx_kml_converter.config.settings import MAP_STYLES, SourceRoot, save_settings
from gpx_kml_converter.gui.templating import TEMPLATES
from gpx_kml_converter.library.curated import index_source_roots

router = APIRouter()


def _roots_from_form(form) -> list[SourceRoot]:
    """Parse the source-root rows from a submitted form."""
    paths = form.getlist("root_path")
    archives = form.getlist("root_archives")
    removed = set(form.getlist("root_remove"))
    roots: list[SourceRoot] = []
    for index, (raw_path, archive_value) in enumerate(zip(paths, archives)):
        if str(index) in removed:
            continue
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
def settings_page(request: Request, saved: int = 0, indexed: int = 0) -> HTMLResponse:
    """Render the compact settings form with the current preferences."""
    current = request.app.state.settings
    context = {
        "page_title": "Settings",
        "settings": current,
        "source_roots": current.source_roots,
        "map_styles": MAP_STYLES,
        "saved": saved,
        "indexed": indexed,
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
    """Index the configured source roots and redirect back with a summary."""
    settings = request.app.state.settings
    database = request.app.state.database
    result = index_source_roots(database, settings.source_roots)
    return RedirectResponse(f"/settings?indexed={result.files_indexed}", status_code=303)

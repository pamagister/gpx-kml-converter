"""Library overview page (placeholder until the full browser lands in Phase 3)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from gpx_kml_converter.gui.templating import TEMPLATES

router = APIRouter()


def _library_stats(connection) -> dict[str, int]:
    """Return row counts for the main library tables."""
    tables = ("source_roots", "files", "tracks", "routes", "waypoints")
    stats: dict[str, int] = {}
    for table in tables:
        row = connection.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        stats[table] = int(row["c"]) if row else 0
    return stats


@router.get("/library", response_class=HTMLResponse)
def library(request: Request) -> HTMLResponse:
    """Render the library overview with current row counts."""
    connection = request.app.state.database.connect()
    stats = _library_stats(connection)
    return TEMPLATES.TemplateResponse(
        request,
        "library.html",
        {"stats": stats, "page_title": "Library"},
    )

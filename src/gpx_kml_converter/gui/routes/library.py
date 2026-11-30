"""Library browser page and htmx partials.

The page lists indexed files with server-side search and filters. The table body
is rendered as an htmx partial so filtering and paging do not reload the page.
All queries are read-only; source files are never touched.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from gpx_kml_converter.gui.templating import TEMPLATES
from gpx_kml_converter.library.archive import is_archive, list_archive_members
from gpx_kml_converter.library.catalog import (
    FileFilter,
    distinct_extensions,
    distinct_parse_statuses,
    query_files,
)

router = APIRouter()

#: Default number of file rows per page.
DEFAULT_PAGE_SIZE = 50


def _library_stats(connection) -> dict[str, int]:
    """Return row counts for the main library tables."""
    tables = ("source_roots", "files", "tracks", "routes", "waypoints")
    stats: dict[str, int] = {}
    for table in tables:
        row = connection.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        stats[table] = int(row["c"]) if row else 0
    return stats


def _build_filter(q: str, parse_status: str, ext: str, page: int, page_size: int) -> FileFilter:
    """Build a normalized filter from request parameters."""
    page = max(1, page)
    page_size = max(1, min(page_size, 200))
    return FileFilter(
        query=q,
        parse_status=parse_status,
        ext=ext,
        limit=page_size,
        offset=(page - 1) * page_size,
    ).normalized()


def _format_length(meters: float) -> str:
    """Format a track length in meters as a compact, human-readable label."""
    if meters <= 0:
        return "—"
    if meters >= 1000:
        return f"{meters / 1000:.1f} km"
    return f"{meters:.0f} m"


def _format_size(num_bytes: int) -> str:
    """Format a file size in bytes as a compact, human-readable label."""
    size = float(num_bytes or 0)
    if size <= 0:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{size:.0f} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _page_context(connection, filter_: FileFilter, page: int, page_size: int) -> dict:
    """Assemble the template context for the file table partial."""
    rows, total = query_files(connection, filter_)
    for row in rows:
        parent = PurePosixPath(row["relative_path"]).parent
        row["folder_path"] = "" if parent == PurePosixPath(".") else parent.as_posix()
        row["length_label"] = _format_length(row.get("total_distance_m", 0.0))
        row["size_label"] = _format_size(row.get("size", 0))
    page_count = max(1, (total + page_size - 1) // page_size)
    return {
        "files": rows,
        "total": total,
        "page": page,
        "page_count": page_count,
        "page_size": page_size,
        "has_prev": page > 1,
        "has_next": page < page_count,
        "prev_page": max(1, page - 1),
        "next_page": min(page_count, page + 1),
        "filter": filter_,
    }


@router.get("/library", response_class=HTMLResponse)
def library(
    request: Request,
    q: str = Query("", description="Free-text search over filename and path."),
    parse_status: str = Query("", description="Filter by parse status."),
    ext: str = Query("", description="Filter by file extension."),
    page: int = Query(1, ge=1, description="1-based page number."),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=200),
) -> HTMLResponse:
    """Render the library browser with the first page of files."""
    connection = request.app.state.database.connect()
    filter_ = _build_filter(q, parse_status, ext, page, page_size)
    context = _page_context(connection, filter_, page, page_size)
    context.update(
        {
            "stats": _library_stats(connection),
            "extensions": distinct_extensions(connection),
            "parse_statuses": distinct_parse_statuses(connection),
            "default_export_tolerance": request.app.state.settings.export_tolerance,
            "page_title": "Library",
        }
    )
    return TEMPLATES.TemplateResponse(request, "library.html", context)


@router.get("/library/files", response_class=HTMLResponse)
def library_files(
    request: Request,
    q: str = Query(""),
    parse_status: str = Query(""),
    ext: str = Query(""),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=200),
) -> HTMLResponse:
    """Render only the file table partial for htmx swaps."""
    connection = request.app.state.database.connect()
    filter_ = _build_filter(q, parse_status, ext, page, page_size)
    context = _page_context(connection, filter_, page, page_size)
    return TEMPLATES.TemplateResponse(request, "library_files.html", context)


@router.get("/api/files/{file_id}/archive")
def file_archive(request: Request, file_id: int) -> JSONResponse:
    """List the GPX/KML members of an indexed archive (read-only).

    Returns ``is_archive: false`` for non-archive files, and 404 when the file
    row or the archive on disk is missing.
    """
    connection = request.app.state.database.connect()
    row = connection.execute("SELECT abs_path FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        return JSONResponse({"error": "File not found."}, status_code=404)
    path = Path(row["abs_path"])
    if not is_archive(path):
        return JSONResponse({"is_archive": False, "members": []})
    if not path.is_file():
        return JSONResponse({"error": "Archive file is missing."}, status_code=404)
    return JSONResponse({"is_archive": True, "members": list_archive_members(path)})

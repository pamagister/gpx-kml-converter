"""Export endpoints: build GPX files for a region and download them.

The export runs synchronously against the local library and writes into the
configured export directory. Downloads are restricted to that directory so a
crafted filename cannot escape it.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from gpx_kml_converter.export.service import ExportOptions, build_export
from gpx_kml_converter.library.selection import ArtifactRef

router = APIRouter()


class ExportArtifactRequest(BaseModel):
    """One selected artifact to include in a GPX export."""

    kind: Literal["track", "route", "waypoint"]
    id: int = Field(gt=0)


class ExportRequest(BaseModel):
    """A selected artifact set or region plus export options."""

    bbox: tuple[float, float, float, float] | None = None
    polygon: list[tuple[float, float]] | None = None
    items: list[ExportArtifactRequest] | None = None
    mode: str = "combined"
    tolerance: float = 0.0
    skip_duplicates: bool = True
    name: str = "export"


def _safe_name(filename: str) -> bool:
    """Return True when the filename is a plain name inside the export dir."""
    return bool(filename) and "/" not in filename and "\\" not in filename


@router.post("/api/export")
def export(request: Request, body: ExportRequest) -> JSONResponse:
    """Build GPX file(s) for the region and return download links."""
    settings = request.app.state.settings
    connection = request.app.state.database.connect()
    try:
        options = ExportOptions(
            mode=body.mode,
            tolerance=body.tolerance,
            skip_duplicates=body.skip_duplicates,
            name=body.name,
        )
        selected = (
            [ArtifactRef(kind=item.kind, id=item.id) for item in body.items]
            if body.items is not None
            else None
        )
        result = build_export(
            connection,
            options,
            bbox=body.bbox,
            polygon=body.polygon,
            selected=selected,
            output_dir=settings.export_dir(),
        )
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)

    files = [
        {
            "name": path.name,
            "url": f"/export/download/{path.name}",
            "size": path.stat().st_size,
        }
        for path in result.files
    ]
    counts = {
        "track": result.tracks,
        "route": result.routes,
        "waypoint": result.waypoints,
        "total": result.total,
    }
    return JSONResponse(
        {
            "files": files,
            "counts": counts,
            "skipped_duplicates": result.skipped_duplicates,
        }
    )


@router.get("/export/download/{filename}", response_model=None)
def download(request: Request, filename: str) -> FileResponse | JSONResponse:
    """Serve a previously exported file from the export directory."""
    if not _safe_name(filename):
        return JSONResponse({"error": "Invalid filename."}, status_code=400)
    settings = request.app.state.settings
    path = settings.export_dir() / filename
    if not path.is_file():
        return JSONResponse({"error": "File not found."}, status_code=404)
    return FileResponse(path, media_type="application/gpx+xml", filename=filename)

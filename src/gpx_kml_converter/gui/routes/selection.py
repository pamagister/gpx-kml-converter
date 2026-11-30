"""Selection resolution and saved-region endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from gpx_kml_converter.library.catalog import FileFilter
from gpx_kml_converter.library.elevation import apply_elevation
from gpx_kml_converter.library.elevation_stats import (
    profile_from_geometry_json,
    stats_from_geometry_json,
)
from gpx_kml_converter.library.regions import (
    create_saved_region,
    delete_saved_region,
    list_saved_regions,
    query_saved_region,
    rename_saved_region,
)
from gpx_kml_converter.library.selection import (
    ArtifactRef,
    artifacts_for_files,
    artifacts_for_filter,
    artifacts_for_folder,
    resolve_artifacts,
    summarize_selection,
)

router = APIRouter()


class ArtifactRequest(BaseModel):
    """One stable artifact identity."""

    kind: Literal["track", "route", "waypoint"]
    id: int = Field(gt=0)


class SelectionRequest(BaseModel):
    """Artifact identities to resolve for inspection or export."""

    items: list[ArtifactRequest]
    include_geometry: bool = False


class FileSelectionRequest(BaseModel):
    """File IDs whose indexed artifacts should be selected."""

    file_ids: list[int]


class FolderSelectionRequest(BaseModel):
    """A source-root-relative folder whose indexed artifacts should be selected."""

    source_root_id: int = Field(gt=0)
    relative_path: str = ""


class FilterSelectionRequest(BaseModel):
    """Catalog filters whose complete matching result should be selected."""

    query: str = ""
    parse_status: str = ""
    ext: str = ""


class SavedRegionRequest(BaseModel):
    """A named rectangle to persist."""

    name: str
    bbox: tuple[float, float, float, float]


class SavedRegionNameRequest(BaseModel):
    """A replacement name for a saved rectangle."""

    name: str


class EnrichElevationRequest(BaseModel):
    """Request to fill missing elevation on demand."""

    scope: Literal["selection", "library"]
    items: list[ArtifactRequest] = Field(default_factory=list)


def _selection_response(items: list[dict]) -> dict:
    return {"items": items, "summary": summarize_selection(items)}


@router.post("/api/selection/profile")
def selection_profile(request: Request, body: SelectionRequest) -> JSONResponse:
    """Return an elevation profile for a single focused track or route.

    The request must resolve to exactly one line artifact. The response contains
    per-segment samples (``distance`` in meters, ``elevation`` in meters or
    ``null``) plus the artifact's aggregate elevation statistics. Missing
    elevation is reported explicitly so the view can render an empty state.
    """
    connection = request.app.state.database.connect()
    try:
        items = resolve_artifacts(
            connection,
            [ArtifactRef(kind=item.kind, id=item.id) for item in body.items],
            include_geometry=True,
        )
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    line_items = [item for item in items if item["kind"] in ("track", "route")]
    if len(items) != 1 or not line_items:
        return JSONResponse(
            {"error": "Focus a single track or route to view its elevation profile."},
            status_code=400,
        )
    item = items[0]
    return JSONResponse(
        {
            "kind": item["kind"],
            "id": item["id"],
            "name": item.get("name"),
            "distance_m": item.get("distance_m"),
            "point_count": item.get("point_count"),
            "segments": profile_from_geometry_json(item.get("geometry")),
            "elevation": stats_from_geometry_json(item.get("geometry")).as_dict(),
        }
    )


@router.post("/api/elevation/enrich")
def enrich_elevation(request: Request, body: EnrichElevationRequest) -> JSONResponse:
    """Fill missing elevation on demand for the selection or the whole library.

    Elevation is fetched from the configured provider (SRTM by default). The
    provider is created lazily so importing the app never requires SRTM data;
    when it is unavailable the endpoint reports that explicitly instead of
    silently doing nothing.
    """
    if body.scope == "selection" and not body.items:
        return JSONResponse(
            {"error": "Select at least one artifact before fetching elevation."},
            status_code=400,
        )
    factory = getattr(request.app.state, "elevation_provider_factory", None)
    if factory is not None:
        provider = factory()
    else:
        import logging

        from gpx_kml_converter.core.elevation import SRTMElevationProvider

        provider = SRTMElevationProvider(logging.getLogger("gpx_kml_converter.elevation"))
    if not getattr(provider, "is_available", True):
        return JSONResponse(
            {
                "available": False,
                "error": "Elevation data source is unavailable; cannot fetch missing elevation.",
            },
            status_code=503,
        )
    refs = [(item.kind, item.id) for item in body.items] if body.scope == "selection" else None
    connection = request.app.state.database.connect()
    try:
        result = apply_elevation(connection, provider, refs=refs)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse(
        {
            "available": True,
            "result": {
                "artifacts_filled": result.artifacts_filled,
                "tracks_filled": result.tracks_filled,
                "routes_filled": result.routes_filled,
                "waypoints_filled": result.waypoints_filled,
                "points_filled": result.points_filled,
                "points_total": result.points_total,
                "duration_s": round(result.duration_s, 3),
            },
        }
    )


@router.post("/api/selection/resolve")
def resolve_selection(request: Request, body: SelectionRequest) -> JSONResponse:
    """Resolve selected artifact identities against the live library."""
    connection = request.app.state.database.connect()
    try:
        items = resolve_artifacts(
            connection,
            [ArtifactRef(kind=item.kind, id=item.id) for item in body.items],
            include_geometry=body.include_geometry,
        )
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse(_selection_response(items))


@router.post("/api/selection/files")
def select_files(request: Request, body: FileSelectionRequest) -> JSONResponse:
    """Expand file IDs to all of their indexed artifacts."""
    connection = request.app.state.database.connect()
    try:
        refs = artifacts_for_files(connection, body.file_ids)
        items = resolve_artifacts(connection, refs, include_geometry=True)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    file_items = {str(file_id): [] for file_id in dict.fromkeys(body.file_ids)}
    for item in items:
        file_items[str(item["file_id"])].append({"kind": item["kind"], "id": item["id"]})
    return JSONResponse(
        {
            "items": [{"kind": item.kind, "id": item.id} for item in refs],
            "file_items": file_items,
            "summary": summarize_selection(items),
        }
    )


@router.post("/api/selection/folder")
def select_folder(request: Request, body: FolderSelectionRequest) -> JSONResponse:
    """Expand a folder within one source root to all indexed child artifacts."""
    connection = request.app.state.database.connect()
    try:
        refs = artifacts_for_folder(connection, body.source_root_id, body.relative_path)
        items = resolve_artifacts(connection, refs, include_geometry=True)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse(
        {
            "items": [{"kind": item.kind, "id": item.id} for item in refs],
            "summary": summarize_selection(items),
        }
    )


@router.post("/api/selection/filter")
def select_filter(request: Request, body: FilterSelectionRequest) -> JSONResponse:
    """Expand all files matching catalog filters, ignoring pagination."""
    connection = request.app.state.database.connect()
    try:
        refs = artifacts_for_filter(
            connection,
            FileFilter(query=body.query, parse_status=body.parse_status, ext=body.ext),
        )
        items = resolve_artifacts(connection, refs, include_geometry=True)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse(
        {
            "items": [{"kind": item.kind, "id": item.id} for item in refs],
            "summary": summarize_selection(items),
        }
    )


@router.get("/api/regions")
def saved_regions(request: Request) -> JSONResponse:
    """List saved named rectangles."""
    connection = request.app.state.database.connect()
    return JSONResponse({"regions": list_saved_regions(connection)})


@router.post("/api/regions")
def create_region(request: Request, body: SavedRegionRequest) -> JSONResponse:
    """Save a named rectangle."""
    connection = request.app.state.database.connect()
    try:
        region = create_saved_region(connection, body.name, body.bbox)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return JSONResponse({"region": region}, status_code=201)


@router.patch("/api/regions/{region_id}")
def rename_region(request: Request, region_id: int, body: SavedRegionNameRequest) -> JSONResponse:
    """Rename a saved rectangle."""
    connection = request.app.state.database.connect()
    try:
        region = rename_saved_region(connection, region_id, body.name)
    except ValueError as error:
        status = 404 if "was not found" in str(error) else 400
        return JSONResponse({"error": str(error)}, status_code=status)
    return JSONResponse({"region": region})


@router.delete("/api/regions/{region_id}")
def delete_region(request: Request, region_id: int) -> JSONResponse:
    """Delete a saved rectangle."""
    connection = request.app.state.database.connect()
    try:
        delete_saved_region(connection, region_id)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=404)
    return JSONResponse({"deleted": True})


@router.post("/api/regions/{region_id}/selection")
def apply_region(request: Request, region_id: int) -> JSONResponse:
    """Resolve a saved rectangle against currently indexed artifacts."""
    connection = request.app.state.database.connect()
    try:
        result = query_saved_region(connection, region_id)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=404)
    return JSONResponse(result)

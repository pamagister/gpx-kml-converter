"""Map page and GeoJSON feature endpoint.

The page hosts a MapLibre GL map with online vector tiles (OpenFreeMap) and
GeoJSON overlays for tracks, routes and waypoints. The feature endpoint returns a
FeatureCollection for the whole library, optionally simplified for display.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from gpx_kml_converter.gui.templating import TEMPLATES
from gpx_kml_converter.library.spatial import (
    library_bounds,
    map_feature_collection,
    region_feature_collection,
    region_query,
)

router = APIRouter()

#: Default simplification tolerance (degrees) for map display.
DEFAULT_TOLERANCE = 0.0001

EMPTY_COLLECTION: dict = {"type": "FeatureCollection", "features": []}


class RegionRequest(BaseModel):
    """A region drawn on the map: either a bbox or a polygon.

    ``bbox`` is ``(min_lat, min_lon, max_lat, max_lon)``. ``polygon`` is a list
    of ``(lat, lon)`` vertices. Exactly one of the two should be provided.
    """

    bbox: tuple[float, float, float, float] | None = None
    polygon: list[tuple[float, float]] | None = None


@router.get("/map", response_class=HTMLResponse)
def map_page(request: Request) -> HTMLResponse:
    """Render the map page shell."""
    return TEMPLATES.TemplateResponse(
        request,
        "map.html",
        {
            "page_title": "Map",
            "default_tolerance": DEFAULT_TOLERANCE,
            "default_export_tolerance": request.app.state.settings.export_tolerance,
            "map_style": request.app.state.settings.map_style,
        },
    )


@router.get("/api/map/features")
def map_features(
    request: Request,
    tolerance: float = Query(DEFAULT_TOLERANCE, ge=0.0),
) -> JSONResponse:
    """Return a GeoJSON FeatureCollection of all indexed artifacts."""
    connection = request.app.state.database.connect()
    bounds = library_bounds(connection)
    if bounds is None:
        return JSONResponse(EMPTY_COLLECTION)
    collection = map_feature_collection(connection, bbox=bounds, tolerance=tolerance)
    return JSONResponse(collection)


@router.post("/api/region")
def region(request: Request, body: RegionRequest) -> JSONResponse:
    """Return the artifacts intersecting a drawn region plus summary counts."""
    if body.bbox is None and body.polygon is None:
        return JSONResponse({"error": "A bbox or polygon region is required."}, status_code=400)
    connection = request.app.state.database.connect()
    try:
        result = region_query(connection, bbox=body.bbox, polygon=body.polygon)
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    counts = {
        "track": result.track_count,
        "route": result.route_count,
        "waypoint": result.waypoint_count,
        "total": result.total,
    }
    return JSONResponse({"counts": counts, "features": region_feature_collection(result)})

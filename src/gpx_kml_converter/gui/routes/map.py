"""Map page and GeoJSON feature endpoint.

The page hosts a MapLibre GL map with online vector tiles (OpenFreeMap) and
GeoJSON overlays for tracks, routes and waypoints. The feature endpoint returns a
FeatureCollection for the whole library, optionally simplified for display.
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from gpx_kml_converter.gui.templating import TEMPLATES
from gpx_kml_converter.library.spatial import library_bounds, map_feature_collection

router = APIRouter()

#: Default simplification tolerance (degrees) for map display.
DEFAULT_TOLERANCE = 0.0001

EMPTY_COLLECTION: dict = {"type": "FeatureCollection", "features": []}


@router.get("/map", response_class=HTMLResponse)
def map_page(request: Request) -> HTMLResponse:
    """Render the map page shell."""
    return TEMPLATES.TemplateResponse(
        request,
        "map.html",
        {"page_title": "Map", "default_tolerance": DEFAULT_TOLERANCE},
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

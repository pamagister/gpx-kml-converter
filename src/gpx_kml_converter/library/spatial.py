"""Spatial region queries and map rendering over the indexed library.

A region is a bounding box ``(min_lat, min_lon, max_lat, max_lon)`` or a polygon
given as ``(latitude, longitude)`` vertices. Candidates are pre-filtered with the
stored bbox columns and then tested exactly with shapely on the stored GeoJSON.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from shapely import from_geojson, to_geojson
from shapely.geometry import Point, Polygon, box, mapping

BBox = tuple[float, float, float, float]
Coordinate = tuple[float, float]


@dataclass
class RegionResult:
    """Artifacts intersecting a query region."""

    tracks: list[dict] = field(default_factory=list)
    routes: list[dict] = field(default_factory=list)
    waypoints: list[dict] = field(default_factory=list)

    @property
    def track_count(self) -> int:
        return len(self.tracks)

    @property
    def route_count(self) -> int:
        return len(self.routes)

    @property
    def waypoint_count(self) -> int:
        return len(self.waypoints)

    @property
    def total(self) -> int:
        return self.track_count + self.route_count + self.waypoint_count


def _resolve_region(bbox: BBox | None, polygon: list[Coordinate] | None):
    """Return ``(query_geometry, query_bbox)`` for the requested region."""
    if polygon is not None:
        if len(polygon) < 3:
            raise ValueError("A polygon region needs at least three vertices.")
        geometry = Polygon([(lon, lat) for lat, lon in polygon])
        min_lon, min_lat, max_lon, max_lat = geometry.bounds
        return geometry, (min_lat, min_lon, max_lat, max_lon)
    if bbox is not None:
        min_lat, min_lon, max_lat, max_lon = bbox
        geometry = box(min_lon, min_lat, max_lon, max_lat)
        return geometry, bbox
    raise ValueError("A bbox or polygon region is required.")


def _simplify(geometry, tolerance: float | None):
    if not tolerance:
        return geometry
    return geometry.simplify(tolerance, preserve_topology=True)


def _line_rows(
    connection: sqlite3.Connection,
    table: str,
    query_geometry,
    query_bbox: BBox,
    tolerance: float | None,
) -> list[dict]:
    """Return line artifacts (tracks/routes) intersecting the region."""
    min_lat, min_lon, max_lat, max_lon = query_bbox
    columns = "id, file_id, name, description, point_count, distance_m, geometry_json"
    # Two queries instead of one OR: the bounded path can use the bbox index,
    # while rows without a stored bbox still go through the exact shapely test.
    bounded = connection.execute(
        f"SELECT {columns} FROM {table} "
        f"WHERE bbox_min_lat <= ? AND bbox_max_lat >= ? "
        f"AND bbox_min_lon <= ? AND bbox_max_lon >= ?",
        (max_lat, min_lat, max_lon, min_lon),
    ).fetchall()
    unbounded = connection.execute(
        f"SELECT {columns} FROM {table} WHERE bbox_min_lat IS NULL"
    ).fetchall()
    rows = [*bounded, *unbounded]
    results = []
    for row in rows:
        if not row["geometry_json"]:
            continue
        geometry = from_geojson(row["geometry_json"])
        if not geometry.intersects(query_geometry):
            continue
        results.append(
            {
                "id": row["id"],
                "file_id": row["file_id"],
                "name": row["name"],
                "description": row["description"],
                "point_count": row["point_count"],
                "distance_m": row["distance_m"],
                "geometry": to_geojson(_simplify(geometry, tolerance)),
            }
        )
    return results


def _waypoint_rows(
    connection: sqlite3.Connection,
    query_geometry,
    query_bbox: BBox,
) -> list[dict]:
    """Return waypoints inside the region."""
    min_lat, min_lon, max_lat, max_lon = query_bbox
    rows = connection.execute(
        "SELECT id, file_id, name, description, lat, lon, ele, symbol FROM waypoints "
        "WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
        (min_lat, max_lat, min_lon, max_lon),
    ).fetchall()
    results = []
    for row in rows:
        if not query_geometry.covers(Point(row["lon"], row["lat"])):
            continue
        results.append(
            {
                "id": row["id"],
                "file_id": row["file_id"],
                "name": row["name"],
                "description": row["description"],
                "lat": row["lat"],
                "lon": row["lon"],
                "ele": row["ele"],
                "symbol": row["symbol"],
            }
        )
    return results


def region_query(
    connection: sqlite3.Connection,
    bbox: BBox | None = None,
    polygon: list[Coordinate] | None = None,
    simplify: float | None = None,
) -> RegionResult:
    """Return all tracks, routes and waypoints intersecting the region."""
    query_geometry, query_bbox = _resolve_region(bbox, polygon)
    return RegionResult(
        tracks=_line_rows(connection, "tracks", query_geometry, query_bbox, simplify),
        routes=_line_rows(connection, "routes", query_geometry, query_bbox, simplify),
        waypoints=_waypoint_rows(connection, query_geometry, query_bbox),
    )


def library_bounds(connection: sqlite3.Connection) -> BBox | None:
    """Return the overall bounding box of all indexed files, or ``None``."""
    row = connection.execute(
        "SELECT MIN(bbox_min_lat) AS min_lat, MIN(bbox_min_lon) AS min_lon, "
        "MAX(bbox_max_lat) AS max_lat, MAX(bbox_max_lon) AS max_lon "
        "FROM files WHERE bbox_min_lat IS NOT NULL"
    ).fetchone()
    if not row or row["min_lat"] is None:
        return None
    return (row["min_lat"], row["min_lon"], row["max_lat"], row["max_lon"])


def region_feature_collection(result: RegionResult) -> dict:
    """Build a GeoJSON FeatureCollection from a region query result."""
    features = []
    for kind, artifacts in (
        ("track", result.tracks),
        ("route", result.routes),
    ):
        for artifact in artifacts:
            features.append(
                {
                    "type": "Feature",
                    "geometry": json.loads(artifact["geometry"]),
                    "properties": {
                        "id": artifact["id"],
                        "file_id": artifact["file_id"],
                        "kind": kind,
                        "name": artifact["name"],
                        "description": artifact["description"],
                        "point_count": artifact["point_count"],
                        "distance_m": artifact["distance_m"],
                    },
                }
            )
    for artifact in result.waypoints:
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(Point(artifact["lon"], artifact["lat"])),
                "properties": {
                    "id": artifact["id"],
                    "file_id": artifact["file_id"],
                    "kind": "waypoint",
                    "name": artifact["name"],
                    "description": artifact["description"],
                    "symbol": artifact["symbol"],
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def map_feature_collection(
    connection: sqlite3.Connection,
    bbox: BBox | None = None,
    polygon: list[Coordinate] | None = None,
    tolerance: float = 0.0,
) -> dict:
    """Return a GeoJSON FeatureCollection of the region's artifacts for the map."""
    result = region_query(connection, bbox=bbox, polygon=polygon, simplify=tolerance)
    return region_feature_collection(result)

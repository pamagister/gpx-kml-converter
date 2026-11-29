"""GeoJSON (de)serialization helpers backed by shapely.

Stored geometry uses standard GeoJSON ``[longitude, latitude]`` coordinate order.
The helpers here convert between that representation and the ``(latitude,
longitude)`` tuples used throughout the rest of the code base.
"""

from __future__ import annotations

from collections.abc import Sequence

from shapely import from_geojson, to_geojson
from shapely.geometry import LineString, MultiLineString, Point

Coordinate = tuple[float, float]


def make_linestring(coordinates: Sequence[Coordinate]) -> LineString:
    """Build a shapely LineString from ``(latitude, longitude)`` coordinates."""
    return LineString([(lon, lat) for lat, lon in coordinates])


def make_multilinestring(segments: Sequence[Sequence[Coordinate]]) -> MultiLineString:
    """Build a shapely MultiLineString from ``(latitude, longitude)`` segments."""
    return MultiLineString([[(lon, lat) for lat, lon in segment] for segment in segments])


def make_point(lat: float, lon: float) -> Point:
    """Build a shapely Point from a latitude/longitude pair."""
    return Point(lon, lat)


def geometry_to_geojson(geometry) -> str:
    """Serialize a shapely geometry to a GeoJSON string."""
    return to_geojson(geometry)


def geojson_to_geometry(geojson: str):
    """Parse a GeoJSON string into a shapely geometry."""
    return from_geojson(geojson)


def line_coordinates_to_geojson(coordinates: Sequence[Coordinate]) -> str:
    """Serialize ``(latitude, longitude)`` coordinates as a GeoJSON LineString."""
    return to_geojson(make_linestring(coordinates))


def point_to_geojson(lat: float, lon: float) -> str:
    """Serialize a latitude/longitude pair as a GeoJSON Point."""
    return to_geojson(make_point(lat, lon))


def geojson_to_coordinates(geojson: str) -> list[Coordinate]:
    """Return ``(latitude, longitude)`` tuples from a GeoJSON LineString."""
    geometry = from_geojson(geojson)
    return [(lat, lon) for lon, lat in geometry.coords]

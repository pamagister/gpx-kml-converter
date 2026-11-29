"""Bounding-box helpers used for indexing and spatial pre-filtering.

A :data:`BBox` is a ``(min_lat, min_lon, max_lat, max_lon)`` tuple. Helpers accept
coordinates as ``(latitude, longitude)`` pairs to stay consistent with GPX/KML.
"""

from __future__ import annotations

from collections.abc import Iterable

BBox = tuple[float, float, float, float]


def normalize_bbox(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> BBox:
    """Return a normalized bbox from two opposite corners."""
    return (
        min(lat_a, lat_b),
        min(lon_a, lon_b),
        max(lat_a, lat_b),
        max(lon_a, lon_b),
    )


def bbox_from_points(points: Iterable[tuple[float, float]]) -> BBox | None:
    """Return the bbox enclosing ``(latitude, longitude)`` points, or ``None``."""
    min_lat = min_lon = float("inf")
    max_lat = max_lon = float("-inf")
    seen = False
    for lat, lon in points:
        if lat is None or lon is None:
            continue
        seen = True
        min_lat = min(min_lat, lat)
        min_lon = min(min_lon, lon)
        max_lat = max(max_lat, lat)
        max_lon = max(max_lon, lon)
    if not seen:
        return None
    return (min_lat, min_lon, max_lat, max_lon)


def bbox_intersects(a: BBox, b: BBox) -> bool:
    """Return True when two bounding boxes overlap (touching counts)."""
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def bbox_contains_point(bbox: BBox, lat: float, lon: float) -> bool:
    """Return True when a ``(latitude, longitude)`` point lies within ``bbox``."""
    min_lat, min_lon, max_lat, max_lon = bbox
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def bbox_from_geometry(geometry) -> BBox | None:
    """Return the bbox of a shapely geometry as ``(min_lat, min_lon, ...)``."""
    if geometry is None or geometry.is_empty:
        return None
    min_lon, min_lat, max_lon, max_lat = geometry.bounds
    return (min_lat, min_lon, max_lat, max_lon)


def merge_bboxes(bboxes: Iterable[BBox | None]) -> BBox | None:
    """Return the union bbox of the given boxes, ignoring ``None`` entries."""
    min_lat = min_lon = float("inf")
    max_lat = max_lon = float("-inf")
    seen = False
    for bbox in bboxes:
        if bbox is None:
            continue
        seen = True
        min_lat = min(min_lat, bbox[0])
        min_lon = min(min_lon, bbox[1])
        max_lat = max(max_lat, bbox[2])
        max_lon = max(max_lon, bbox[3])
    if not seen:
        return None
    return (min_lat, min_lon, max_lat, max_lon)

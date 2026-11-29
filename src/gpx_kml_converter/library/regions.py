"""Persistence and queries for named rectangular library regions."""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime

from gpx_kml_converter.library.spatial import BBox, region_query


def _validate_name(name: str) -> str:
    normalized = name.strip()
    if not normalized:
        raise ValueError("Region name must not be empty.")
    if len(normalized) > 100:
        raise ValueError("Region name must be 100 characters or fewer.")
    return normalized


def validate_bbox(bbox: BBox) -> BBox:
    """Validate and normalize (min_lat, min_lon, max_lat, max_lon) bounds."""
    if len(bbox) != 4 or not all(math.isfinite(value) for value in bbox):
        raise ValueError("A rectangle must contain four finite coordinates.")
    min_lat, min_lon, max_lat, max_lon = bbox
    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
        raise ValueError("Longitude must be between -180 and 180 degrees.")
    if min_lat >= max_lat or min_lon >= max_lon:
        raise ValueError("Rectangle minimum coordinates must be less than maximum coordinates.")
    return (min_lat, min_lon, max_lat, max_lon)


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def list_saved_regions(connection: sqlite3.Connection) -> list[dict]:
    """Return saved rectangles ordered by name."""
    rows = connection.execute(
        "SELECT id, name, min_lat, min_lon, max_lat, max_lon, created_at, updated_at "
        "FROM saved_regions ORDER BY name COLLATE NOCASE"
    ).fetchall()
    return [dict(row) for row in rows]


def create_saved_region(connection: sqlite3.Connection, name: str, bbox: BBox) -> dict:
    """Persist a named rectangle and return its row."""
    name = _validate_name(name)
    min_lat, min_lon, max_lat, max_lon = validate_bbox(bbox)
    timestamp = _timestamp()
    try:
        with connection:
            cursor = connection.execute(
                "INSERT INTO saved_regions(name, min_lat, min_lon, max_lat, max_lon, "
                "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (name, min_lat, min_lon, max_lat, max_lon, timestamp, timestamp),
            )
    except sqlite3.IntegrityError as error:
        raise ValueError(f"A saved region named {name!r} already exists.") from error
    return get_saved_region(connection, cursor.lastrowid)


def get_saved_region(connection: sqlite3.Connection, region_id: int) -> dict:
    """Return one saved rectangle or raise when it no longer exists."""
    row = connection.execute(
        "SELECT id, name, min_lat, min_lon, max_lat, max_lon, created_at, updated_at "
        "FROM saved_regions WHERE id = ?",
        (region_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Saved region {region_id} was not found.")
    return dict(row)


def rename_saved_region(connection: sqlite3.Connection, region_id: int, name: str) -> dict:
    """Rename a saved rectangle without changing its bounds."""
    name = _validate_name(name)
    try:
        with connection:
            cursor = connection.execute(
                "UPDATE saved_regions SET name = ?, updated_at = ? WHERE id = ?",
                (name, _timestamp(), region_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Saved region {region_id} was not found.")
    except sqlite3.IntegrityError as error:
        raise ValueError(f"A saved region named {name!r} already exists.") from error
    return get_saved_region(connection, region_id)


def delete_saved_region(connection: sqlite3.Connection, region_id: int) -> None:
    """Delete one saved rectangle or raise when it no longer exists."""
    with connection:
        cursor = connection.execute("DELETE FROM saved_regions WHERE id = ?", (region_id,))
        if cursor.rowcount == 0:
            raise ValueError(f"Saved region {region_id} was not found.")


def query_saved_region(connection: sqlite3.Connection, region_id: int) -> dict:
    """Resolve a saved rectangle against the current indexed library."""
    region = get_saved_region(connection, region_id)
    bbox = (
        region["min_lat"],
        region["min_lon"],
        region["max_lat"],
        region["max_lon"],
    )
    result = region_query(connection, bbox=bbox)
    items = [
        {"kind": kind, "id": artifact["id"]}
        for kind, artifacts in (
            ("track", result.tracks),
            ("route", result.routes),
            ("waypoint", result.waypoints),
        )
        for artifact in artifacts
    ]
    return {
        "region": region,
        "items": items,
        "counts": {
            "track": result.track_count,
            "route": result.route_count,
            "waypoint": result.waypoint_count,
            "total": result.total,
        },
    }

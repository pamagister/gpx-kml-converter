"""Geometry/name signatures for near-duplicate detection.

A signature is a compact, human-readable key derived from an artifact's name,
point count and rounded end points. Two artifacts with the same signature are
treated as near-duplicates and flagged for review; nothing is ever deleted.
"""

from __future__ import annotations

from collections.abc import Sequence

Coordinate = tuple[float, float]

#: Number of decimals kept for end-point coordinates in a signature.
COORDINATE_PRECISION = 3


def _normalize_name(name: str | None) -> str:
    return (name or "").strip().lower()


def _format_point(lat: float, lon: float) -> str:
    return f"{round(lat, COORDINATE_PRECISION)},{round(lon, COORDINATE_PRECISION)}"


def line_signature(name: str | None, coordinates: Sequence[Coordinate]) -> str | None:
    """Return a near-duplicate signature for a track/route, or ``None`` if empty."""
    if not coordinates:
        return None
    start = _format_point(*coordinates[0])
    end = _format_point(*coordinates[-1])
    return f"{_normalize_name(name)}|{len(coordinates)}|{start}->{end}"


def waypoint_signature(name: str | None, lat: float, lon: float) -> str:
    """Return a near-duplicate signature for a waypoint."""
    return f"{_normalize_name(name)}|{_format_point(lat, lon)}"

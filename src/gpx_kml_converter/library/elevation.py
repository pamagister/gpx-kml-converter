"""Manual elevation enrichment over the indexed library.

The batch action fills missing elevations and persists them in the database:

* waypoints with a ``NULL`` elevation get a value in ``waypoints.ele``;
* tracks/routes stored as 2D geometry get a third (elevation) coordinate written
  back into ``geometry_json`` as a 3D GeoJSON line.

Source files are never modified. The action is idempotent: artifacts that already
carry elevation are skipped, so re-running only fills what is still missing.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from shapely import from_geojson, to_geojson
from shapely.geometry import LineString, MultiLineString

from gpx_kml_converter.core.elevation import ElevationProvider

#: Artifact kinds that can receive elevation.
ELEVATION_KINDS = ("track", "route", "waypoint")

#: Progress callback: ``(current, total, message)``.
ProgressCallback = Callable[[int, int, str], None]


@dataclass
class ElevationResult:
    """Summary of one elevation run."""

    waypoints_filled: int = 0
    tracks_filled: int = 0
    routes_filled: int = 0
    points_filled: int = 0
    points_total: int = 0
    duration_s: float = 0.0
    errors: list[str] = field(default_factory=list)

    @property
    def artifacts_filled(self) -> int:
        return self.waypoints_filled + self.tracks_filled + self.routes_filled


def _with_elevation(geometry, elevations: list[float]):
    """Return a copy of ``geometry`` with a third (elevation) coordinate."""
    if isinstance(geometry, MultiLineString):
        parts = []
        index = 0
        for part in geometry.geoms:
            coordinates = []
            for lon, lat in part.coords:
                coordinates.append((lon, lat, elevations[index]))
                index += 1
            parts.append(coordinates)
        return MultiLineString(parts)
    coordinates = [
        (lon, lat, elevations[index]) for index, (lon, lat) in enumerate(geometry.coords)
    ]
    return LineString(coordinates)


def _fill_waypoints(
    connection: sqlite3.Connection,
    provider: ElevationProvider,
    progress: ProgressCallback | None,
    result: ElevationResult,
    ids: set[int] | None = None,
) -> None:
    """Fill missing waypoint elevations, optionally limited to ``ids``."""
    query = "SELECT id, lat, lon FROM waypoints WHERE ele IS NULL"
    params: list[int] = []
    if ids is not None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        query += f" AND id IN ({placeholders})"
        params = sorted(ids)
    query += " ORDER BY id"
    rows = connection.execute(query, params).fetchall()
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        elevation = provider.get_elevation(row["lat"], row["lon"])
        if elevation is not None:
            connection.execute("UPDATE waypoints SET ele = ? WHERE id = ?", (elevation, row["id"]))
            result.waypoints_filled += 1
            result.points_filled += 1
        result.points_total += 1
        if progress is not None:
            progress(index, total, f"Waypoints {index}/{total}")


def _iter_coords(geometry) -> list[tuple[float, float]]:
    """Return the ``(lon, lat)`` coordinates of a line geometry."""
    if isinstance(geometry, MultiLineString):
        return [coordinate for part in geometry.geoms for coordinate in part.coords]
    return list(geometry.coords)


def _fill_lines(
    connection: sqlite3.Connection,
    table: str,
    provider: ElevationProvider,
    progress: ProgressCallback | None,
    result: ElevationResult,
    ids: set[int] | None = None,
) -> None:
    """Fill missing elevation on 2D track/route geometry, optionally limited to ``ids``."""
    query = f"SELECT id, geometry_json FROM {table} WHERE geometry_json IS NOT NULL"
    params: list[int] = []
    if ids is not None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        query += f" AND id IN ({placeholders})"
        params = sorted(ids)
    query += " ORDER BY id"
    rows = connection.execute(query, params).fetchall()
    total = len(rows)
    for index, row in enumerate(rows, start=1):
        geometry = from_geojson(row["geometry_json"])
        if geometry.has_z:
            continue
        coordinates = _iter_coords(geometry)
        if not coordinates:
            continue
        elevations: list[float] = []
        complete = True
        for lon, lat in coordinates:
            elevation = provider.get_elevation(lat, lon)
            if elevation is None:
                complete = False
                break
            elevations.append(elevation)
        result.points_total += len(coordinates)
        if not complete:
            if progress is not None:
                progress(index, total, f"{table} {index}/{total}")
            continue
        updated = _with_elevation(geometry, elevations)
        connection.execute(
            f"UPDATE {table} SET geometry_json = ? WHERE id = ?",
            (to_geojson(updated), row["id"]),
        )
        result.points_filled += len(coordinates)
        if table == "tracks":
            result.tracks_filled += 1
        else:
            result.routes_filled += 1
        if progress is not None:
            progress(index, total, f"{table} {index}/{total}")


def apply_elevation(
    connection: sqlite3.Connection,
    provider: ElevationProvider,
    *,
    kinds: tuple[str, ...] = ELEVATION_KINDS,
    refs: list[tuple[str, int]] | None = None,
    progress: ProgressCallback | None = None,
) -> ElevationResult:
    """Fill missing elevations for the requested artifact kinds and persist them.

    When ``refs`` is ``None`` the whole library is processed. Otherwise only the
    given ``(kind, id)`` artifacts are considered, which lets callers enrich a
    single selection without touching the rest of the library.
    """
    unknown = set(kinds) - set(ELEVATION_KINDS)
    if unknown:
        raise ValueError(f"Unknown elevation kinds: {sorted(unknown)}")
    ids_by_kind: dict[str, set[int]] | None = None
    if refs is not None:
        ids_by_kind = {kind: set() for kind in ELEVATION_KINDS}
        for kind, artifact_id in refs:
            if kind not in ids_by_kind:
                raise ValueError(f"Unknown elevation kind: {kind}")
            ids_by_kind[kind].add(artifact_id)
    started = time.monotonic()
    result = ElevationResult()
    with connection:
        if "waypoint" in kinds:
            _fill_waypoints(
                connection,
                provider,
                progress,
                result,
                ids_by_kind["waypoint"] if ids_by_kind is not None else None,
            )
        if "track" in kinds:
            _fill_lines(
                connection,
                "tracks",
                provider,
                progress,
                result,
                ids_by_kind["track"] if ids_by_kind is not None else None,
            )
        if "route" in kinds:
            _fill_lines(
                connection,
                "routes",
                provider,
                progress,
                result,
                ids_by_kind["route"] if ids_by_kind is not None else None,
            )
    result.duration_s = time.monotonic() - started
    return result

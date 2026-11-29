"""Build compact GPX exports from a region of the indexed library.

The service reads artifacts (tracks, routes, waypoints) that intersect a region
from the SQLite library, optionally simplifies their geometry, skips exact
duplicate files by default, and writes either one combined GPX file or two files
(tracks + POIs). Original source files are only ever read, never modified.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from gpxpy.gpx import (
    GPX,
    GPXRoute,
    GPXRoutePoint,
    GPXTrack,
    GPXTrackPoint,
    GPXTrackSegment,
    GPXWaypoint,
)
from shapely import from_geojson, to_geojson
from shapely.geometry import LineString, MultiLineString

from gpx_kml_converter.library.dedup import duplicate_file_ids
from gpx_kml_converter.library.selection import ArtifactRef, resolve_artifacts
from gpx_kml_converter.library.spatial import BBox, Coordinate, region_query

#: Export layouts: one combined file, or separate tracks and POI files.
EXPORT_MODES = ("combined", "split")

#: Creator string written into exported GPX files.
CREATOR = "gpx-kml-converter"


@dataclass(frozen=True)
class ExportOptions:
    """Options controlling one export run."""

    mode: str = "combined"
    tolerance: float = 0.0
    skip_duplicates: bool = True
    name: str = "export"
    output_dir: Path | None = None

    def normalized(self) -> ExportOptions:
        """Return a copy with validated mode and a sane name/tolerance."""
        mode = self.mode.strip().lower()
        if mode not in EXPORT_MODES:
            raise ValueError(f"mode must be one of {EXPORT_MODES}, got {self.mode!r}")
        tolerance = max(0.0, float(self.tolerance))
        name = self.name.strip() or "export"
        return ExportOptions(
            mode=mode,
            tolerance=tolerance,
            skip_duplicates=bool(self.skip_duplicates),
            name=name,
            output_dir=self.output_dir,
        )


@dataclass
class ExportResult:
    """Summary of one export run."""

    files: list[Path] = field(default_factory=list)
    tracks: int = 0
    routes: int = 0
    waypoints: int = 0
    skipped_duplicates: int = 0
    duration_s: float = 0.0

    @property
    def total(self) -> int:
        return self.tracks + self.routes + self.waypoints


def _iter_segments(geometry) -> list[list[tuple]]:
    """Return the coordinate lists of a LineString/MultiLineString geometry."""
    if geometry is None or geometry.is_empty:
        return []
    if isinstance(geometry, MultiLineString):
        return [list(part.coords) for part in geometry.geoms]
    if isinstance(geometry, LineString):
        return [list(geometry.coords)]
    return []


def _point_elevation(coordinate: tuple) -> float | None:
    """Return the elevation stored as a third coordinate, if present."""
    return coordinate[2] if len(coordinate) > 2 else None


def _simplify_artifact(artifact: dict, tolerance: float) -> dict:
    """Return a line artifact with simplified geometry when requested."""
    if not tolerance:
        return artifact
    simplified = dict(artifact)
    geometry = from_geojson(simplified["geometry"])
    simplified["geometry"] = to_geojson(geometry.simplify(tolerance, preserve_topology=True))
    return simplified


def _track_from_artifact(artifact: dict) -> GPXTrack:
    """Build a GPX track from a stored track/route artifact row."""
    geometry = from_geojson(artifact["geometry"])
    track = GPXTrack(name=artifact["name"], description=artifact["description"])
    for coordinates in _iter_segments(geometry):
        segment = GPXTrackSegment()
        for coordinate in coordinates:
            segment.points.append(
                GPXTrackPoint(
                    latitude=coordinate[1],
                    longitude=coordinate[0],
                    elevation=_point_elevation(coordinate),
                )
            )
        if segment.points:
            track.segments.append(segment)
    return track


def _route_from_artifact(artifact: dict) -> GPXRoute:
    """Build a GPX route from a stored route artifact row."""
    geometry = from_geojson(artifact["geometry"])
    route = GPXRoute(name=artifact["name"], description=artifact["description"])
    for coordinates in _iter_segments(geometry):
        for coordinate in coordinates:
            route.points.append(
                GPXRoutePoint(
                    latitude=coordinate[1],
                    longitude=coordinate[0],
                    elevation=_point_elevation(coordinate),
                )
            )
    return route


def _waypoint_from_artifact(artifact: dict) -> GPXWaypoint:
    """Build a GPX waypoint from a stored waypoint row."""
    return GPXWaypoint(
        latitude=artifact["lat"],
        longitude=artifact["lon"],
        elevation=artifact["ele"],
        name=artifact["name"],
        description=artifact["description"],
        symbol=artifact["symbol"],
    )


def _is_duplicate(artifact: dict, duplicates: set[int]) -> bool:
    """Return True when the artifact belongs to an exact-duplicate file."""
    return artifact.get("file_id") in duplicates


def _unique_path(directory: Path, name: str, suffix: str = ".gpx") -> Path:
    """Return a non-existing path under ``directory`` for ``name``."""
    candidate = directory / f"{name}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{name}_{counter}{suffix}"
        counter += 1
    return candidate


def _write(gpx: GPX, path: Path) -> Path:
    """Serialize a GPX object to ``path`` (UTF-8) and return it."""
    path.write_text(gpx.to_xml(), encoding="utf-8")
    return path


def _new_gpx(name: str) -> GPX:
    gpx = GPX()
    gpx.creator = CREATOR
    gpx.name = name
    return gpx


def build_export(
    connection,
    options: ExportOptions,
    *,
    bbox: BBox | None = None,
    polygon: list[Coordinate] | None = None,
    selected: Iterable[ArtifactRef] | None = None,
    output_dir: Path,
) -> ExportResult:
    """Build GPX file(s) for a region or explicit artifact selection."""
    options = options.normalized()
    if options.output_dir is not None:
        output_dir = options.output_dir
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    if selected is None:
        region = region_query(connection, bbox=bbox, polygon=polygon, simplify=options.tolerance)
        artifacts = [
            (kind, artifact)
            for kind, collection in (
                ("track", region.tracks),
                ("route", region.routes),
                ("waypoint", region.waypoints),
            )
            for artifact in collection
        ]
    else:
        selected_refs = list(selected)
        if not selected_refs:
            raise ValueError("Select at least one artifact to export.")
        artifacts = [
            (item["kind"], item)
            for item in resolve_artifacts(connection, selected_refs, include_geometry=True)
        ]
    duplicates = duplicate_file_ids(connection) if options.skip_duplicates else set()

    tracks: list[GPXTrack] = []
    routes: list[GPXRoute] = []
    waypoints: list[GPXWaypoint] = []
    skipped = 0

    for kind, artifact in artifacts:
        if _is_duplicate(artifact, duplicates):
            skipped += 1
            continue
        line_artifact = (
            _simplify_artifact(artifact, options.tolerance)
            if selected is not None and kind in ("track", "route")
            else artifact
        )
        if kind == "track":
            tracks.append(_track_from_artifact(line_artifact))
        elif kind == "route":
            routes.append(_route_from_artifact(line_artifact))
        else:
            waypoints.append(_waypoint_from_artifact(artifact))

    files: list[Path] = []
    if options.mode == "combined":
        gpx = _new_gpx(options.name)
        gpx.tracks.extend(tracks)
        gpx.routes.extend(routes)
        gpx.waypoints.extend(waypoints)
        files.append(_write(gpx, _unique_path(output_dir, options.name)))
    else:
        if tracks or routes:
            gpx = _new_gpx(f"{options.name} tracks")
            gpx.tracks.extend(tracks)
            gpx.routes.extend(routes)
            files.append(_write(gpx, _unique_path(output_dir, f"{options.name}_tracks")))
        if waypoints:
            gpx = _new_gpx(f"{options.name} POIs")
            gpx.waypoints.extend(waypoints)
            files.append(_write(gpx, _unique_path(output_dir, f"{options.name}_pois")))

    return ExportResult(
        files=files,
        tracks=len(tracks),
        routes=len(routes),
        waypoints=len(waypoints),
        skipped_duplicates=skipped,
        duration_s=time.monotonic() - started,
    )

"""Scan, parse and store GPX/KML files into the SQLite library.

The indexer reuses :class:`gpx_kml_converter.core.file_loader.GeoFileManager` for
parsing (including ZIP/KMZ members), hashes file bytes for exact-duplicate
detection, and stores tracks, routes and waypoints with bounding boxes and
near-duplicate signatures. Original files are only ever opened for reading.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from gpxpy.gpx import GPX, GPXRoute, GPXTrack

from gpx_kml_converter.core.file_loader import GeoFileManager, LoadedGPXFile
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.geo.bbox import BBox, bbox_from_points, merge_bboxes
from gpx_kml_converter.geo.geojson import geometry_to_geojson, make_linestring, make_multilinestring
from gpx_kml_converter.library.scan import DiscoveredFile, discover_files
from gpx_kml_converter.library.signatures import line_signature

_HASH_CHUNK_SIZE = 1024 * 1024
_EARTH_RADIUS_M = 6_371_000.0


@dataclass
class IndexResult:
    """Summary of one indexing run."""

    source_roots: int = 0
    files_seen: int = 0
    files_indexed: int = 0
    files_skipped: int = 0
    files_failed: int = 0
    tracks: int = 0
    routes: int = 0
    waypoints: int = 0
    duration_s: float = 0.0
    errors: list[str] = field(default_factory=list)

    @property
    def total_artifacts(self) -> int:
        return self.tracks + self.routes + self.waypoints


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two lat/lon points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return _EARTH_RADIUS_M * 2 * math.asin(math.sqrt(a))


def _line_distance(segments: list[list[tuple[float, float]]]) -> float:
    """Sum the great-circle length of all segments."""
    total = 0.0
    for segment in segments:
        for (lat1, lon1), (lat2, lon2) in zip(segment, segment[1:]):
            total += _haversine(lat1, lon1, lat2, lon2)
    return total


def _hash_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file's bytes (read-only)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_track(track: GPXTrack) -> dict | None:
    """Convert a gpxpy track into a storable row (without ``file_id``)."""
    # Keep elevation as a third coordinate so the stored geometry is 3D when the
    # source provides it; distance/signature/bbox stay strictly 2D.
    segments_3d = [
        [(point.latitude, point.longitude, point.elevation) for point in segment.points]
        for segment in track.segments
        if segment.points
    ]
    if not segments_3d:
        return None
    segments_2d = [[(lat, lon) for lat, lon, _ in segment] for segment in segments_3d]
    coordinates = [point for segment in segments_2d for point in segment]
    # A LineString needs at least two points; single-point segments are kept in
    # the counts but skipped for the geometry to keep it valid.
    drawable = [segment for segment in segments_3d if len(segment) >= 2]
    if len(drawable) == 1:
        geometry = make_linestring(drawable[0])
    elif len(drawable) > 1:
        geometry = make_multilinestring(drawable)
    else:
        geometry = None
    bbox = bbox_from_points(coordinates)
    return {
        "name": track.name,
        "description": track.description,
        "point_count": len(coordinates),
        "distance_m": _line_distance(segments_2d),
        "bbox": bbox,
        "geometry_json": geometry_to_geojson(geometry) if geometry is not None else None,
        "signature": line_signature(track.name, coordinates),
    }


def _extract_route(route: GPXRoute) -> dict | None:
    """Convert a gpxpy route into a storable row (without ``file_id``)."""
    coordinates_3d = [(point.latitude, point.longitude, point.elevation) for point in route.points]
    if not coordinates_3d:
        return None
    coordinates_2d = [(lat, lon) for lat, lon, _ in coordinates_3d]
    geometry = make_linestring(coordinates_3d) if len(coordinates_3d) >= 2 else None
    return {
        "name": route.name,
        "description": route.description,
        "point_count": len(coordinates_2d),
        "distance_m": _line_distance([coordinates_2d]),
        "bbox": bbox_from_points(coordinates_2d),
        "geometry_json": geometry_to_geojson(geometry) if geometry is not None else None,
        "signature": line_signature(route.name, coordinates_2d),
    }


def _extract_waypoints(gpx: GPX) -> list[dict]:
    """Convert gpxpy waypoints into storable rows (without ``file_id``)."""
    rows = []
    for waypoint in gpx.waypoints:
        if waypoint.latitude is None or waypoint.longitude is None:
            continue
        rows.append(
            {
                "name": waypoint.name,
                "description": waypoint.description,
                "lat": waypoint.latitude,
                "lon": waypoint.longitude,
                "ele": waypoint.elevation,
                "symbol": waypoint.symbol,
            }
        )
    return rows


class LibraryIndexer:
    """Index supported files under source roots into a :class:`WorkspaceDatabase`."""

    def __init__(
        self,
        database: WorkspaceDatabase,
        logger: logging.Logger | None = None,
        loader: GeoFileManager | None = None,
    ) -> None:
        self.database = database
        self.logger = logger if logger is not None else logging.getLogger(__name__)
        self.loader = loader if loader is not None else GeoFileManager(logger=self.logger)

    def index(
        self,
        paths: list[str | Path],
        incremental: bool = True,
        include_archives: bool = False,
    ) -> IndexResult:
        """Scan and index the given roots, returning a summary of the run.

        Archives (``.zip``/``.kmz``) are only parsed when ``include_archives`` is
        set; the default indexes loose ``.gpx``/``.kml`` files for speed.
        """
        started = time.monotonic()
        roots = [Path(path).expanduser() for path in paths]
        if not roots:
            raise ValueError("At least one source path is required.")

        result = IndexResult(source_roots=len(roots))
        discovered = discover_files(roots, include_archives=include_archives)
        result.files_seen = len(discovered)

        connection = self.database.connect()
        root_ids = self._register_roots(connection, roots)
        existing = self._existing_rows(connection, set(root_ids.values()))

        pending: list[tuple[DiscoveredFile, int]] = []
        for item in discovered:
            root_id = root_ids[_root_key(item.root)]
            row = existing.get((root_id, item.relative_path))
            if incremental and row is not None and self._is_unchanged(item.path, row):
                result.files_skipped += 1
                continue
            pending.append((item, root_id))

        grouped = self._load_grouped([item.path for item, _ in pending])

        with self.database.transaction() as connection:
            for item, root_id in pending:
                outcome = self._store_file(connection, item, root_id, grouped.get(item.path, []))
                if outcome is None:
                    result.files_failed += 1
                    result.errors.append(f"Could not read {item.path}")
                    continue
                status, track_count, route_count, waypoint_count = outcome
                if status == "ok":
                    result.files_indexed += 1
                    result.tracks += track_count
                    result.routes += route_count
                    result.waypoints += waypoint_count
                else:
                    result.files_failed += 1
                    result.errors.append(f"Failed to parse {item.path}")

        self._finalize_roots(connection, root_ids)
        result.duration_s = time.monotonic() - started
        self.logger.info(
            "Indexed %d files (%d new, %d skipped, %d failed) in %.2fs: "
            "%d tracks, %d routes, %d waypoints",
            result.files_indexed,
            result.files_indexed,
            result.files_skipped,
            result.files_failed,
            result.duration_s,
            result.tracks,
            result.routes,
            result.waypoints,
        )
        return result

    def _register_roots(self, connection, roots: list[Path]) -> dict[str, int]:
        """Ensure a ``source_roots`` row exists per root and return key -> id."""
        mapping: dict[str, int] = {}
        for root in roots:
            key = _root_key(root)
            if key in mapping:
                continue
            absolute = str(root.absolute())
            connection.execute(
                "INSERT INTO source_roots(path, active, created_at) VALUES(?, 1, ?) "
                "ON CONFLICT(path) DO UPDATE SET active = 1",
                (absolute, _now()),
            )
            row = connection.execute(
                "SELECT id FROM source_roots WHERE path = ?", (absolute,)
            ).fetchone()
            mapping[key] = row["id"]
        return mapping

    def _existing_rows(self, connection, root_ids: set[int]) -> dict[tuple[int, str], dict]:
        """Load existing file rows for incremental comparison."""
        if not root_ids:
            return {}
        placeholders = ",".join("?" for _ in root_ids)
        rows = connection.execute(
            "SELECT id, source_root_id, relative_path, size, mtime, sha256, parse_status "
            f"FROM files WHERE source_root_id IN ({placeholders})",
            tuple(root_ids),
        ).fetchall()
        return {(row["source_root_id"], row["relative_path"]): row for row in rows}

    @staticmethod
    def _is_unchanged(path: Path, row) -> bool:
        """Return True when size, mtime and prior parse status indicate no change."""
        try:
            stat = path.stat()
        except OSError:
            return False
        if row["parse_status"] != "ok" or row["sha256"] is None:
            return False
        if row["size"] != stat.st_size:
            return False
        if row["mtime"] is None or abs(row["mtime"] - stat.st_mtime) > 1e-6:
            return False
        return True

    def _load_grouped(self, paths: list[Path]) -> dict[Path, list[LoadedGPXFile]]:
        """Parse files in one batch and group results by their real source path."""
        if not paths:
            return {}
        loaded = self.loader.load_files_with_origins(paths)
        grouped: dict[Path, list[LoadedGPXFile]] = {}
        for loaded_file in loaded.values():
            grouped.setdefault(loaded_file.origin.source_path, []).append(loaded_file)
        return grouped

    def _store_file(
        self, connection, item: DiscoveredFile, root_id: int, loaded: list[LoadedGPXFile]
    ) -> tuple[str, int, int, int] | None:
        """Insert or replace one file row and its artifacts; return counts or None."""
        path = item.path
        try:
            stat = path.stat()
            sha256 = _hash_file(path)
        except OSError as error:
            self.logger.error("Could not read %s: %s", path, error)
            return None

        connection.execute(
            "DELETE FROM files WHERE source_root_id = ? AND relative_path = ?",
            (root_id, item.relative_path),
        )

        tracks: list[dict] = []
        routes: list[dict] = []
        waypoints: list[dict] = []
        file_bbox: BBox | None = None
        for loaded_file in loaded:
            gpx = loaded_file.gpx
            for track in gpx.tracks:
                row = _extract_track(track)
                if row is not None:
                    tracks.append(row)
            for route in gpx.routes:
                row = _extract_route(route)
                if row is not None:
                    routes.append(row)
            waypoints.extend(_extract_waypoints(gpx))
            waypoint_points = [(row["lat"], row["lon"]) for row in waypoints]
            file_bbox = merge_bboxes([file_bbox, *(row["bbox"] for row in tracks + routes)])
            if waypoint_points:
                file_bbox = merge_bboxes([file_bbox, bbox_from_points(waypoint_points)])

        status = "ok" if loaded else "error"
        cursor = connection.execute(
            "INSERT INTO files(source_root_id, abs_path, relative_path, filename, ext, size, "
            "mtime, sha256, parse_status, track_count, route_count, waypoint_count, "
            "bbox_min_lat, bbox_min_lon, bbox_max_lat, bbox_max_lon, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                root_id,
                str(path.absolute()),
                item.relative_path,
                path.name,
                item.ext,
                stat.st_size,
                stat.st_mtime,
                sha256,
                status,
                len(tracks),
                len(routes),
                len(waypoints),
                file_bbox[0] if file_bbox else None,
                file_bbox[1] if file_bbox else None,
                file_bbox[2] if file_bbox else None,
                file_bbox[3] if file_bbox else None,
                _now(),
                _now(),
            ),
        )
        file_id = cursor.lastrowid
        self._insert_tracks(connection, file_id, tracks)
        self._insert_routes(connection, file_id, routes)
        self._insert_waypoints(connection, file_id, waypoints)
        return (status, len(tracks), len(routes), len(waypoints))

    @staticmethod
    def _insert_tracks(connection, file_id: int, rows: list[dict]) -> None:
        connection.executemany(
            "INSERT INTO tracks(file_id, name, description, point_count, distance_m, "
            "bbox_min_lat, bbox_min_lon, bbox_max_lat, bbox_max_lon, geometry_json, signature) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    file_id,
                    row["name"],
                    row["description"],
                    row["point_count"],
                    row["distance_m"],
                    row["bbox"][0] if row["bbox"] else None,
                    row["bbox"][1] if row["bbox"] else None,
                    row["bbox"][2] if row["bbox"] else None,
                    row["bbox"][3] if row["bbox"] else None,
                    row["geometry_json"],
                    row["signature"],
                )
                for row in rows
            ],
        )

    @staticmethod
    def _insert_routes(connection, file_id: int, rows: list[dict]) -> None:
        connection.executemany(
            "INSERT INTO routes(file_id, name, description, point_count, distance_m, "
            "bbox_min_lat, bbox_min_lon, bbox_max_lat, bbox_max_lon, geometry_json, signature) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    file_id,
                    row["name"],
                    row["description"],
                    row["point_count"],
                    row["distance_m"],
                    row["bbox"][0] if row["bbox"] else None,
                    row["bbox"][1] if row["bbox"] else None,
                    row["bbox"][2] if row["bbox"] else None,
                    row["bbox"][3] if row["bbox"] else None,
                    row["geometry_json"],
                    row["signature"],
                )
                for row in rows
            ],
        )

    @staticmethod
    def _insert_waypoints(connection, file_id: int, rows: list[dict]) -> None:
        connection.executemany(
            "INSERT INTO waypoints(file_id, name, description, lat, lon, ele, symbol) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    file_id,
                    row["name"],
                    row["description"],
                    row["lat"],
                    row["lon"],
                    row["ele"],
                    row["symbol"],
                )
                for row in rows
            ],
        )

    @staticmethod
    def _finalize_roots(connection, root_ids: dict[str, int]) -> None:
        """Update per-root scan timestamps and file counts."""
        for root_id in root_ids.values():
            count = connection.execute(
                "SELECT COUNT(*) AS c FROM files WHERE source_root_id = ?", (root_id,)
            ).fetchone()["c"]
            connection.execute(
                "UPDATE source_roots SET last_scan_at = ?, file_count = ? WHERE id = ?",
                (_now(), count, root_id),
            )


def _root_key(root: Path) -> str:
    """Return the canonical key used to identify a source root."""
    return os.path.normcase(str(root.absolute()))

"""Resolve stable artifact identities into library records for selection actions."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from gpx_kml_converter.library.catalog import (
    FileFilter,
    matching_file_ids,
    matching_file_ids_in_folder,
)
from gpx_kml_converter.library.elevation_stats import (
    ElevationStats,
    merge_stats,
    stats_from_geometry_json,
)

ArtifactKind = Literal["track", "route", "waypoint"]
ARTIFACT_TABLES = {
    "track": "tracks",
    "route": "routes",
    "waypoint": "waypoints",
}


@dataclass(frozen=True)
class ArtifactRef:
    """Stable identity for one indexed artifact."""

    kind: ArtifactKind
    id: int


def _validate_refs(items: Iterable[ArtifactRef]) -> list[ArtifactRef]:
    unique: dict[tuple[str, int], ArtifactRef] = {}
    for item in items:
        if item.kind not in ARTIFACT_TABLES:
            raise ValueError(f"Unknown artifact kind: {item.kind!r}.")
        if item.id <= 0:
            raise ValueError("Artifact IDs must be positive integers.")
        unique.setdefault((item.kind, item.id), item)
    return list(unique.values())


def resolve_artifacts(
    connection: sqlite3.Connection,
    items: Iterable[ArtifactRef],
    *,
    include_geometry: bool = False,
) -> list[dict]:
    """Resolve and return selected records, rejecting IDs absent from the library."""
    refs = _validate_refs(items)
    rows_by_ref: dict[tuple[str, int], dict] = {}
    refs_by_kind: dict[str, list[int]] = {}
    for ref in refs:
        refs_by_kind.setdefault(ref.kind, []).append(ref.id)

    for kind, ids in refs_by_kind.items():
        table = ARTIFACT_TABLES[kind]
        placeholders = ",".join("?" for _ in ids)
        if kind == "waypoint":
            columns = "id, file_id, name, description, lat, lon, ele, symbol"
        else:
            columns = "id, file_id, name, description, point_count, distance_m"
            if include_geometry:
                columns += ", geometry_json"
        rows = connection.execute(
            f"SELECT {columns} FROM {table} WHERE id IN ({placeholders})", ids
        ).fetchall()
        for row in rows:
            record = dict(row)
            if kind != "waypoint" and include_geometry:
                record["geometry"] = record.pop("geometry_json")
            record["kind"] = kind
            rows_by_ref[(kind, record["id"])] = record

    missing = [f"{ref.kind}:{ref.id}" for ref in refs if (ref.kind, ref.id) not in rows_by_ref]
    if missing:
        raise ValueError(f"Selected artifacts are no longer available: {', '.join(missing)}.")
    return [rows_by_ref[(ref.kind, ref.id)] for ref in refs]


def artifacts_for_files(
    connection: sqlite3.Connection, file_ids: Iterable[int]
) -> list[ArtifactRef]:
    """Expand selected file IDs to all indexed child artifact identities."""
    unique_ids = list(dict.fromkeys(file_ids))
    if any(file_id <= 0 for file_id in unique_ids):
        raise ValueError("File IDs must be positive integers.")
    if not unique_ids:
        return []

    placeholders = ",".join("?" for _ in unique_ids)
    refs = []
    for kind, table in ARTIFACT_TABLES.items():
        rows = connection.execute(
            f"SELECT id FROM {table} WHERE file_id IN ({placeholders}) ORDER BY id",
            unique_ids,
        ).fetchall()
        refs.extend(ArtifactRef(kind=kind, id=row["id"]) for row in rows)

    known_files = {
        row["id"]
        for row in connection.execute(
            f"SELECT id FROM files WHERE id IN ({placeholders})", unique_ids
        ).fetchall()
    }
    missing = [file_id for file_id in unique_ids if file_id not in known_files]
    if missing:
        raise ValueError(f"Selected files are no longer available: {', '.join(map(str, missing))}.")
    return refs


def artifacts_for_folder(
    connection: sqlite3.Connection,
    source_root_id: int,
    relative_path: str,
) -> list[ArtifactRef]:
    """Expand a source-root-relative folder to all indexed child artifacts."""
    file_ids = matching_file_ids_in_folder(connection, source_root_id, relative_path)
    return artifacts_for_files(connection, file_ids)


def artifacts_for_filter(connection: sqlite3.Connection, filter_: FileFilter) -> list[ArtifactRef]:
    """Expand every file matching a catalog filter, ignoring page boundaries."""
    return artifacts_for_files(connection, matching_file_ids(connection, filter_))


def summarize_selection(items: Iterable[dict]) -> dict[str, int | float | bool | None]:
    """Return counts, combined distance and available elevation for a selection.

    Elevation is only included when the resolved items carry a ``geometry`` key
    (i.e. they were resolved with ``include_geometry=True``). When geometry is
    absent the elevation block reports ``available`` as ``False`` so callers can
    distinguish missing data from a genuine zero.
    """
    summary: dict[str, int | float | bool | None] = {
        "track": 0,
        "route": 0,
        "waypoint": 0,
        "total": 0,
        "distance_m": 0.0,
    }
    elevation_parts: list[ElevationStats] = []
    has_geometry = False
    for item in items:
        kind = item["kind"]
        summary[kind] += 1
        summary["total"] += 1
        if kind in ("track", "route"):
            summary["distance_m"] += float(item["distance_m"] or 0.0)
            if "geometry" in item:
                has_geometry = True
                elevation_parts.append(stats_from_geometry_json(item.get("geometry")))
    summary["elevation"] = (
        merge_stats(elevation_parts).as_dict() if has_geometry else ElevationStats().as_dict()
    )
    return summary

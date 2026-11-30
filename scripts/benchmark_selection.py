"""Record a reproducible performance baseline for selection-heavy operations.

The repository targets sub-200 ms UI interactions on the real indexed collection.
The productive collection is not available in CI, so this script builds a
synthetic library of comparable scale and times the server-side operations that
drive the map and library selection surfaces:

* catalog filter expansion (all matching files, ignoring pagination);
* folder expansion to indexed child artifacts;
* selection resolution with geometry (used for elevation totals);
* the region spatial query used by rectangle selection.

Run with ``uv run python scripts/benchmark_selection.py``. Results are printed
and can be pasted into the plan's performance record.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.catalog import FileFilter, matching_file_ids
from gpx_kml_converter.library.indexer import LibraryIndexer
from gpx_kml_converter.library.selection import (
    ArtifactRef,
    artifacts_for_files,
    resolve_artifacts,
)
from gpx_kml_converter.library.spatial import library_bounds, region_query

#: Number of source files and artifacts in the synthetic collection.
FILE_COUNT = 2_000
POINTS_PER_TRACK = 50


def _build_library(temp_dir: str) -> WorkspaceDatabase:
    root = Path(temp_dir) / "src"
    root.mkdir()
    for index in range(FILE_COUNT):
        gpx = GPX()
        track = GPXTrack(name=f"Track {index}")
        segment = GPXTrackSegment()
        base_lat = 47.0 + (index % 100) * 0.01
        base_lon = 8.0 + (index % 100) * 0.01
        for step in range(POINTS_PER_TRACK):
            segment.points.append(
                GPXTrackPoint(
                    latitude=base_lat + step * 0.001,
                    longitude=base_lon + step * 0.001,
                    elevation=100.0 + step,
                )
            )
        track.segments.append(segment)
        gpx.tracks.append(track)
        (root / f"track_{index:05d}.gpx").write_text(gpx.to_xml(), encoding="utf-8")
    database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
    LibraryIndexer(database).index([root])
    return database


def _timed(label: str, operation) -> float:
    started = time.perf_counter()
    result = operation()
    elapsed_ms = (time.perf_counter() - started) * 1000
    print(f"{label:<48} {elapsed_ms:8.1f} ms  ({result})")
    return elapsed_ms


def main() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        database = _build_library(temp_dir)
        connection = database.connect()
        bounds = library_bounds(connection)
        filter_ = FileFilter(query="", parse_status="", ext=".gpx")

        file_ids: list[int] = []
        _timed(
            "filter expansion (all matching files)",
            lambda: file_ids.extend(matching_file_ids(connection, filter_)) or len(file_ids),
        )
        _timed(
            "folder expansion to child artifacts",
            lambda: len(artifacts_for_files(connection, file_ids[:500])),
        )
        refs = artifacts_for_files(connection, file_ids)
        _timed(
            "selection resolve with geometry (500 artifacts)",
            lambda: len(
                resolve_artifacts(
                    connection,
                    [ArtifactRef("track", ref.id) for ref in refs[:500]],
                    include_geometry=True,
                )
            ),
        )
        _timed(
            "region spatial query (whole library)",
            lambda: region_query(connection, bbox=bounds).total,
        )
        database.close()


if __name__ == "__main__":
    main()

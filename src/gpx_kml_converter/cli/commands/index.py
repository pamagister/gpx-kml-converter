"""Index command: scan and index source roots into the local library."""

from __future__ import annotations

from pathlib import Path

from gpx_kml_converter.config.settings import load_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import LibraryIndexer


def run(paths: list[Path], incremental: bool = True, include_archives: bool = False) -> int:
    """Index the given source paths and print a short summary."""
    settings = load_settings()
    database = WorkspaceDatabase(settings.workspace_path())
    try:
        result = LibraryIndexer(database).index(
            paths, incremental=incremental, include_archives=include_archives
        )
    finally:
        database.close()

    print("gpx-kml-converter index")
    print(f"  source roots:  {result.source_roots}")
    print(f"  files seen:    {result.files_seen}")
    print(f"  files indexed: {result.files_indexed}")
    print(f"  files skipped: {result.files_skipped}")
    print(f"  files failed:  {result.files_failed}")
    print(
        f"  artifacts:     {result.tracks} tracks, {result.routes} routes, "
        f"{result.waypoints} waypoints"
    )
    print(f"  duration:      {result.duration_s:.2f}s")
    for error in result.errors[:10]:
        print(f"  error: {error}")
    return 0

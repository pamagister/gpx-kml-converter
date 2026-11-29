"""Index command: scan and index source roots into the local library."""

from __future__ import annotations

from pathlib import Path

from gpx_kml_converter.config.settings import load_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.curated import index_source_roots
from gpx_kml_converter.library.indexer import LibraryIndexer


def _print_summary(title: str, result) -> None:
    """Print a short indexing summary."""
    print(title)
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


def run(
    paths: list[Path] | None = None,
    incremental: bool = True,
    include_archives: bool = False,
) -> int:
    """Index the given source paths, or the configured roots when none are given."""
    settings = load_settings()
    database = WorkspaceDatabase(settings.workspace_path())
    try:
        if paths:
            result = LibraryIndexer(database).index(
                paths, incremental=incremental, include_archives=include_archives
            )
            _print_summary("gpx-kml-converter index", result)
        else:
            roots = settings.source_roots
            if not roots:
                print("No source roots configured.")
                print("Add curated directories on the Settings page, or pass paths explicitly.")
                return 0
            result = index_source_roots(database, roots, incremental=incremental)
            _print_summary("gpx-kml-converter index (configured roots)", result)
    finally:
        database.close()
    return 0

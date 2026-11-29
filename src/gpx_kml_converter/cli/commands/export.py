"""Export command: build compact GPX files for a region of the library."""

from __future__ import annotations

from pathlib import Path

from gpx_kml_converter.config.settings import load_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.export.service import ExportOptions, build_export
from gpx_kml_converter.library.spatial import library_bounds


def run(
    *,
    min_lat: float | None = None,
    min_lon: float | None = None,
    max_lat: float | None = None,
    max_lon: float | None = None,
    mode: str = "combined",
    tolerance: float = 0.0,
    output_dir: Path | None = None,
    name: str = "export",
    include_duplicates: bool = False,
) -> int:
    """Export a region (or the whole library) to GPX and print a summary."""
    settings = load_settings()
    database = WorkspaceDatabase(settings.workspace_path())
    bbox = None
    if None not in (min_lat, min_lon, max_lat, max_lon):
        bbox = (min_lat, min_lon, max_lat, max_lon)  # type: ignore[arg-type]
    try:
        connection = database.connect()
        if bbox is None:
            bbox = library_bounds(connection)
        options = ExportOptions(
            mode=mode,
            tolerance=tolerance,
            skip_duplicates=not include_duplicates,
            name=name,
        )
        result = build_export(
            connection,
            options,
            bbox=bbox,
            output_dir=output_dir or settings.export_dir(),
        )
    finally:
        database.close()

    print("gpx-kml-converter export")
    print(f"  mode:          {options.mode}")
    print(f"  tolerance:     {options.tolerance}")
    print(f"  tracks:        {result.tracks}")
    print(f"  routes:        {result.routes}")
    print(f"  waypoints:     {result.waypoints}")
    print(f"  duplicates:    {result.skipped_duplicates} skipped")
    print(f"  duration:      {result.duration_s:.2f}s")
    for path in result.files:
        print(f"  wrote:         {path}")
    if not result.files:
        print("  nothing to export for the given region")
    return 0

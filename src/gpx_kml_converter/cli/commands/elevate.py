"""Elevate command: fill missing elevation data in the library (SRTM)."""

from __future__ import annotations

import logging

from gpx_kml_converter.config.settings import load_settings
from gpx_kml_converter.core.elevation import SRTMElevationProvider
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.elevation import ELEVATION_KINDS, apply_elevation

#: Print a progress line after this many artifacts.
_PROGRESS_STEP = 500


def run(kinds: tuple[str, ...] = ELEVATION_KINDS) -> int:
    """Fill missing elevations for the requested kinds and print a summary."""
    settings = load_settings()
    logger = logging.getLogger(__name__)
    database = WorkspaceDatabase(settings.workspace_path())
    provider = SRTMElevationProvider(logger)
    last = {"index": 0}

    def progress(current: int, total: int, message: str) -> None:
        last["index"] = current
        if current % _PROGRESS_STEP == 0 or current == total:
            print(f"  {message}", flush=True)

    try:
        result = apply_elevation(database.connect(), provider, kinds=kinds, progress=progress)
    finally:
        database.close()

    print("gpx-kml-converter elevate")
    print(f"  waypoints filled: {result.waypoints_filled}")
    print(f"  tracks filled:    {result.tracks_filled}")
    print(f"  routes filled:    {result.routes_filled}")
    print(f"  points filled:    {result.points_filled}/{result.points_total}")
    print(f"  duration:         {result.duration_s:.2f}s")
    for error in result.errors[:10]:
        print(f"  error: {error}")
    return 0

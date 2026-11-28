"""Doctor command: report environment and library health."""

from __future__ import annotations

import sys

from gpx_kml_converter.appdata import config_dir
from gpx_kml_converter.config.settings import load_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase, read_version


def run() -> int:
    """Print a short diagnostic report and return a process exit code."""
    settings = load_settings()
    print("gpx-kml-converter doctor")
    print(f"  python:     {sys.version.split()[0]}")
    print(f"  config dir: {config_dir()}")
    print(f"  data dir:   {settings.data_dir}")
    print(f"  cache dir:  {settings.cache_dir}")

    database = WorkspaceDatabase(settings.workspace_path())
    try:
        connection = database.connect()
        version = read_version(connection)
        print(f"  library:    {settings.workspace_path()} (schema v{version})")
    finally:
        database.close()
    print("OK")
    return 0

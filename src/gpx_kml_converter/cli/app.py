"""Typer-based command-line interface for gpx-kml-converter."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from gpx_kml_converter.cli.commands import doctor as doctor_command
from gpx_kml_converter.cli.commands import elevate as elevate_command
from gpx_kml_converter.cli.commands import export as export_command
from gpx_kml_converter.cli.commands import gui as gui_command
from gpx_kml_converter.cli.commands import index as index_command
from gpx_kml_converter.library.elevation import ELEVATION_KINDS

app = typer.Typer(
    add_completion=False,
    help="Manage a GPX/KML collection and export compact files for a region.",
)


@app.command()
def gui(
    host: str = typer.Option("127.0.0.1", help="Host to bind the local web server."),
    port: int = typer.Option(8765, help="Port to bind the local web server."),
    log_level: str = typer.Option("info", help="Uvicorn log level."),
    open_browser: bool = typer.Option(True, help="Open the web UI in a browser."),
) -> None:
    """Launch the local web UI."""
    raise SystemExit(
        gui_command.run(host=host, port=port, log_level=log_level, open_browser=open_browser)
    )


@app.command()
def doctor() -> None:
    """Check the local environment and library health."""
    raise SystemExit(doctor_command.run())


@app.command()
def index(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Source roots to scan. Defaults to the configured roots."),
    ] = None,
    incremental: bool = typer.Option(
        True, "--incremental/--no-incremental", help="Skip unchanged files."
    ),
    include_archives: bool = typer.Option(
        False,
        "--include-archives/--no-include-archives",
        help="Also index .zip/.kmz archives (explicit paths only).",
    ),
) -> None:
    """Scan and index GPX/KML files into the local library."""
    raise SystemExit(
        index_command.run(paths=paths, incremental=incremental, include_archives=include_archives)
    )


@app.command()
def export(
    min_lat: float = typer.Option(None, help="Region minimum latitude."),
    min_lon: float = typer.Option(None, help="Region minimum longitude."),
    max_lat: float = typer.Option(None, help="Region maximum latitude."),
    max_lon: float = typer.Option(None, help="Region maximum longitude."),
    mode: str = typer.Option("combined", help="Export layout: combined or split."),
    tolerance: float = typer.Option(0.0, help="Simplification tolerance in degrees."),
    output_dir: Annotated[
        Path | None, typer.Option(help="Output directory (defaults to the app cache).")
    ] = None,
    name: str = typer.Option("export", help="Base file name for the export."),
    include_duplicates: bool = typer.Option(
        False, "--include-duplicates", help="Include exact-duplicate files."
    ),
) -> None:
    """Export a region (or the whole library) to compact GPX files."""
    raise SystemExit(
        export_command.run(
            min_lat=min_lat,
            min_lon=min_lon,
            max_lat=max_lat,
            max_lon=max_lon,
            mode=mode,
            tolerance=tolerance,
            output_dir=output_dir,
            name=name,
            include_duplicates=include_duplicates,
        )
    )


@app.command()
def elevate(
    kinds: Annotated[
        list[str] | None,
        typer.Option(help="Artifact kinds to enrich (repeatable)."),
    ] = None,
) -> None:
    """Fill missing elevation data in the library using SRTM."""
    raise SystemExit(elevate_command.run(kinds=tuple(kinds or ELEVATION_KINDS)))


def main() -> int:
    """Run the CLI and return a process exit code."""
    app()
    return 0


if __name__ == "__main__":  # pragma: no cover
    main()

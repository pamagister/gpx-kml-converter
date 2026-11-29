"""Typer-based command-line interface for gpx-kml-converter."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from gpx_kml_converter.cli.commands import doctor as doctor_command
from gpx_kml_converter.cli.commands import gui as gui_command
from gpx_kml_converter.cli.commands import index as index_command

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
    paths: Annotated[list[Path], typer.Argument(help="Source roots to scan and index.")],
    incremental: bool = typer.Option(
        True, "--incremental/--no-incremental", help="Skip unchanged files."
    ),
    include_archives: bool = typer.Option(
        False, "--include-archives/--no-include-archives", help="Also index .zip/.kmz archives."
    ),
) -> None:
    """Scan and index GPX/KML files into the local library."""
    raise SystemExit(
        index_command.run(paths=paths, incremental=incremental, include_archives=include_archives)
    )


def main() -> int:
    """Run the CLI and return a process exit code."""
    app()
    return 0


if __name__ == "__main__":  # pragma: no cover
    main()

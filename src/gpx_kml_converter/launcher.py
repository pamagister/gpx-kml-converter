"""Process launcher for gpx-kml-converter.

Start the web UI by default, or the CLI when arguments are provided.
"""

from __future__ import annotations

import sys


def main() -> int:
    """Start the web UI by default, or the CLI when arguments are provided."""
    if len(sys.argv) > 1:
        from gpx_kml_converter.cli.app import main as cli_main

        return cli_main()
    from gpx_kml_converter.cli.commands.gui import run

    return run()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment
from typer.testing import CliRunner

from gpx_kml_converter.cli.app import app
from gpx_kml_converter.cli.commands import elevate as elevate_command
from gpx_kml_converter.cli.commands import export as export_command
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import LibraryIndexer


def _write_track(path: Path) -> None:
    gpx = GPX()
    track = GPXTrack(name="Walk")
    segment = GPXTrackSegment()
    segment.points.extend(
        [GPXTrackPoint(latitude=47.0, longitude=8.0), GPXTrackPoint(latitude=47.1, longitude=8.1)]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    path.write_text(gpx.to_xml(), encoding="utf-8")


def _env(temp_dir: str) -> dict[str, str]:
    return {
        "GKML_CONFIG_DIR": temp_dir,
        "GKML_DATA_DIR": temp_dir,
        "GKML_CACHE_DIR": temp_dir,
    }


class _FixedProvider:
    def get_elevation(self, latitude: float, longitude: float) -> float | None:
        return 250.0


class TestExportCommand(unittest.TestCase):
    def test_run_exports_whole_library(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            output = Path(temp_dir) / "out"
            env = _env(temp_dir)
            with mock.patch.dict(os.environ, env, clear=False):
                # Index first so the library has data.
                database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
                LibraryIndexer(database).index([root])
                database.close()
                exit_code = export_command.run(output_dir=output, name="trip")
            self.assertEqual(exit_code, 0)
            self.assertTrue((output / "trip.gpx").is_file())

    def test_cli_export_dispatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            output = Path(temp_dir) / "out"
            env = _env(temp_dir)
            runner = CliRunner()
            with mock.patch.dict(os.environ, env, clear=False):
                database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
                LibraryIndexer(database).index([root])
                database.close()
                result = runner.invoke(
                    app, ["export", "--output-dir", str(output), "--name", "trip"]
                )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("wrote:", result.output)
            self.assertTrue((output / "trip.gpx").is_file())


class TestElevateCommand(unittest.TestCase):
    def test_run_fills_elevation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            env = _env(temp_dir)
            with mock.patch.dict(os.environ, env, clear=False):
                database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
                LibraryIndexer(database).index([root])
                database.close()
                with mock.patch.object(
                    elevate_command, "SRTMElevationProvider", lambda logger: _FixedProvider()
                ):
                    exit_code = elevate_command.run(kinds=("track",))
            self.assertEqual(exit_code, 0)
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            geometry_json = (
                database.connect()
                .execute("SELECT geometry_json FROM tracks")
                .fetchone()["geometry_json"]
            )
            database.close()
            self.assertIn(",250.0]", geometry_json.replace(" ", ""))

    def test_cli_elevate_dispatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            env = _env(temp_dir)
            runner = CliRunner()
            with mock.patch.dict(os.environ, env, clear=False):
                database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
                LibraryIndexer(database).index([root])
                database.close()
                with mock.patch.object(
                    elevate_command, "SRTMElevationProvider", lambda logger: _FixedProvider()
                ):
                    result = runner.invoke(app, ["elevate"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("points filled:", result.output)


if __name__ == "__main__":
    unittest.main()

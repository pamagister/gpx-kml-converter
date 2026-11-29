import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment
from typer.testing import CliRunner

from gpx_kml_converter.cli.app import app
from gpx_kml_converter.cli.commands import index as index_command
from gpx_kml_converter.config.settings import SourceRoot, save_settings
from gpx_kml_converter.db.schema import WorkspaceDatabase


def _write_track(path):
    gpx = GPX()
    track = GPXTrack(name="Walk")
    segment = GPXTrackSegment()
    segment.points.extend(
        [GPXTrackPoint(latitude=47.0, longitude=8.0), GPXTrackPoint(latitude=47.1, longitude=8.1)]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    path.write_text(gpx.to_xml(), encoding="utf-8")


class TestIndexCommand(unittest.TestCase):
    def test_run_indexes_files_and_returns_zero(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                exit_code = index_command.run([root])
            self.assertEqual(exit_code, 0)
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            count = database.connect().execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]
            database.close()
            self.assertEqual(count, 1)

    def test_cli_index_command_dispatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            runner = CliRunner()
            with mock.patch.dict(os.environ, env, clear=False):
                result = runner.invoke(app, ["index", str(root)])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("files indexed", result.output)

    def test_index_without_paths_uses_configured_roots(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_track(root / "walk.gpx")
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                save_settings(source_roots=[SourceRoot(path=str(root))])
                exit_code = index_command.run()
            self.assertEqual(exit_code, 0)
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            count = database.connect().execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]
            database.close()
            self.assertEqual(count, 1)

    def test_index_without_paths_and_without_config_is_a_noop(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                exit_code = index_command.run()
            self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()

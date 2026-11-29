import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gpx_kml_converter.config.settings import (
    Settings,
    SourceRoot,
    load_settings,
    save_settings,
)


class TestSettings(unittest.TestCase):
    def test_environment_overrides_resolve_directories(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                settings = load_settings()
            self.assertEqual(settings.data_dir, Path(temp_dir))
            self.assertEqual(settings.cache_dir, Path(temp_dir))

    def test_save_and_reload_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                save_settings(host="0.0.0.0", port=9999, log_level="debug")
                reloaded = load_settings()
            self.assertEqual(reloaded.host, "0.0.0.0")
            self.assertEqual(reloaded.port, 9999)
            self.assertEqual(reloaded.log_level, "debug")

    def test_invalid_log_level_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {"GKML_CONFIG_DIR": temp_dir}
            with mock.patch.dict(os.environ, env, clear=False):
                with self.assertRaises(ValueError):
                    save_settings(log_level="verbose")

    def test_workspace_and_export_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(data_dir=Path(temp_dir), cache_dir=Path(temp_dir) / "cache")
            self.assertEqual(settings.workspace_path(), Path(temp_dir) / "library.sqlite3")
            self.assertEqual(settings.export_dir(), Path(temp_dir) / "cache" / "exports")

    def test_source_roots_and_export_tolerance_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            roots = [
                SourceRoot(path="/data/tracks", include_archives=True),
                SourceRoot(path="/data/photos", include_archives=False),
            ]
            with mock.patch.dict(os.environ, env, clear=False):
                save_settings(source_roots=roots, export_tolerance=0.0005)
                reloaded = load_settings()
            self.assertEqual(reloaded.source_roots, tuple(roots))
            self.assertEqual(reloaded.export_tolerance, 0.0005)

    def test_negative_export_tolerance_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {"GKML_CONFIG_DIR": temp_dir}
            with mock.patch.dict(os.environ, env, clear=False):
                with self.assertRaises(ValueError):
                    save_settings(export_tolerance=-1.0)


if __name__ == "__main__":
    unittest.main()

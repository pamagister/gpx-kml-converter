import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.config.settings import Settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.gui.app import create_app
from gpx_kml_converter.library.indexer import LibraryIndexer


class TestWebApp(unittest.TestCase):
    def _make_client(self, temp_dir: str) -> TestClient:
        settings = Settings(
            data_dir=Path(temp_dir),
            cache_dir=Path(temp_dir) / "cache",
            open_browser=False,
        )
        return TestClient(create_app(settings))

    def test_health_reports_ok(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/health")
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["service"], "gpx-kml-converter")
            self.assertIn("schema_version", payload)

    def test_root_redirects_to_library(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/", follow_redirects=False)
            self.assertEqual(response.status_code, 307)
            self.assertEqual(response.headers["location"], "/library")

    def test_library_page_renders_dark_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/library")
            self.assertEqual(response.status_code, 200)
            body = response.text
            self.assertIn("Library", body)
            self.assertIn("style.css", body)

    def test_static_assets_are_served(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/static/style.css")
            self.assertEqual(response.status_code, 200)
            self.assertIn("--bg", response.text)

    def test_library_files_partial_renders_empty_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/library/files")
            self.assertEqual(response.status_code, 200)
            self.assertIn("No files match", response.text)
            self.assertIn("page 1 of 1", response.text)

    def test_library_lists_indexed_files_and_filters(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
            )
            source = Path(temp_dir) / "src"
            source.mkdir()
            for name in ("alpha", "beta"):
                gpx = GPX()
                track = GPXTrack(name=name)
                segment = GPXTrackSegment()
                segment.points.extend(
                    [
                        GPXTrackPoint(latitude=47.0, longitude=8.0),
                        GPXTrackPoint(latitude=47.1, longitude=8.1),
                    ]
                )
                track.segments.append(segment)
                gpx.tracks.append(track)
                (source / f"{name}.gpx").write_text(gpx.to_xml(), encoding="utf-8")
            database = WorkspaceDatabase(settings.workspace_path())
            LibraryIndexer(database).index([source])
            database.close()

            with TestClient(create_app(settings)) as client:
                page = client.get("/library")
                self.assertEqual(page.status_code, 200)
                self.assertIn("alpha.gpx", page.text)
                self.assertIn("beta.gpx", page.text)

                filtered = client.get("/library/files", params={"q": "alpha"})
                self.assertEqual(filtered.status_code, 200)
                self.assertIn("alpha.gpx", filtered.text)
                self.assertNotIn("beta.gpx", filtered.text)

    def test_map_page_renders_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/map")
            self.assertEqual(response.status_code, 200)
            self.assertIn("maplibre-gl.js", response.text)
            self.assertIn('id="map"', response.text)

    def test_map_features_empty_library(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/api/map/features")
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["type"], "FeatureCollection")
            self.assertEqual(payload["features"], [])

    def test_map_features_returns_overlays(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
            )
            source = Path(temp_dir) / "src"
            source.mkdir()
            gpx = GPX()
            track = GPXTrack(name="Ridge")
            segment = GPXTrackSegment()
            segment.points.extend(
                [
                    GPXTrackPoint(latitude=47.0, longitude=8.0),
                    GPXTrackPoint(latitude=47.1, longitude=8.1),
                ]
            )
            track.segments.append(segment)
            gpx.tracks.append(track)
            (source / "ridge.gpx").write_text(gpx.to_xml(), encoding="utf-8")
            database = WorkspaceDatabase(settings.workspace_path())
            LibraryIndexer(database).index([source])
            database.close()

            with TestClient(create_app(settings)) as client:
                response = client.get("/api/map/features")
            payload = response.json()
            self.assertEqual(payload["type"], "FeatureCollection")
            self.assertEqual(len(payload["features"]), 1)
            self.assertEqual(payload["features"][0]["properties"]["kind"], "track")


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from gpx_kml_converter.config.settings import Settings
from gpx_kml_converter.gui.app import create_app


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


if __name__ == "__main__":
    unittest.main()

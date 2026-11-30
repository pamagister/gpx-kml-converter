"""Browser smoke test for the library and map pages.

The test is skipped when Playwright or its browsers are not installed, so it does
not block environments without a browser. When available it starts the real
FastAPI app with uvicorn and drives Chromium through the library and map pages.
"""

from __future__ import annotations

import socket
import threading
import unittest
from pathlib import Path

import pytest
import uvicorn
from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.config.settings import Settings
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.gui.app import create_app
from gpx_kml_converter.library.indexer import LibraryIndexer

playwright_sync = pytest.importorskip("playwright.sync_api", reason="Playwright is not installed")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TestWebSmoke(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self._playwright = playwright_sync.sync_playwright().start()
            self._browser = self._playwright.chromium.launch()
        except Exception as error:  # pragma: no cover - depends on environment
            self.skipTest(f"Chromium is not available: {error}")

    def tearDown(self) -> None:
        browser = getattr(self, "_browser", None)
        if browser is not None:
            browser.close()
        playwright = getattr(self, "_playwright", None)
        if playwright is not None:
            playwright.stop()

    def _serve(self, temp_dir: str):
        settings = Settings(
            data_dir=Path(temp_dir),
            cache_dir=Path(temp_dir) / "cache",
            open_browser=False,
        )
        source = Path(temp_dir) / "source"
        for relative_path, latitude in (
            ("hikes/one.gpx", 47.0),
            ("hikes/nested/two.gpx", 48.0),
            ("hikes-old/sibling.gpx", 49.0),
        ):
            path = source / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            gpx = GPX()
            track = GPXTrack(name=path.stem)
            segment = GPXTrackSegment()
            segment.points.extend(
                [
                    GPXTrackPoint(latitude=latitude, longitude=8.0, elevation=100.0),
                    GPXTrackPoint(latitude=latitude + 0.1, longitude=8.1, elevation=150.0),
                ]
            )
            track.segments.append(segment)
            gpx.tracks.append(track)
            path.write_text(gpx.to_xml(), encoding="utf-8")
        database = WorkspaceDatabase(settings.workspace_path())
        LibraryIndexer(database).index([source])
        # Freshly indexed geometry is 2D; inject 3D coordinates so the elevation
        # profile has data to render without depending on the SRTM provider.
        connection = database.connect()
        connection.execute(
            "UPDATE tracks SET geometry_json = ?",
            ('{"type":"LineString","coordinates":[[8,47,100],[8.1,47.1,150]]}',),
        )
        connection.commit()
        database.close()

        app = create_app(settings)
        port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{port}"
        # Wait for the server to accept connections.
        for _ in range(100):
            if getattr(server, "started", False):
                break
            threading.Event().wait(0.05)
        return server, base_url

    def test_library_and_map_render(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            server, base_url = self._serve(temp_dir)
            try:
                page = self._browser.new_page()
                page.goto(f"{base_url}/library", wait_until="domcontentloaded")
                self.assertIn("Library", page.title())
                self.assertTrue(page.query_selector("table.data"))

                # The library page offers the export form in a right-hand tool
                # sidebar, separate from the main content.
                lib_layout = page.evaluate(
                    """() => {
                      const main = document.querySelector('.library-main').getBoundingClientRect();
                      const tool = document.querySelector('.library-layout .tool-sidebar').getBoundingClientRect();
                      return {
                        mainRight: main.right,
                        toolLeft: tool.left,
                        hasForm: !!document.getElementById('export-form'),
                      };
                    }"""
                )
                self.assertTrue(lib_layout["hasForm"])
                self.assertLess(lib_layout["mainRight"], lib_layout["toolLeft"])

                one_file = (
                    page.locator("tr").filter(has_text="one.gpx").locator("[data-file-select]")
                )
                one_file.check()
                page.wait_for_function(
                    """document.querySelector(
                      '[data-library-selection-summary]'
                    ).textContent.includes('1 selected')"""
                )
                one_file.uncheck()
                page.wait_for_function(
                    """document.querySelector(
                      '[data-library-selection-summary]'
                    ).textContent.includes('No artifacts selected')"""
                )

                page.locator('[data-select-folder][data-folder-path="hikes"]').click()
                page.wait_for_function(
                    """document.querySelector(
                      '[data-library-selection-summary]'
                    ).textContent.includes('2 selected')"""
                )
                page.locator("#ext").select_option(".gpx")
                page.wait_for_function(
                    'document.querySelectorAll("[data-file-select]").length === 3'
                )
                page.locator("[data-select-matching]").click()
                page.wait_for_function(
                    """document.querySelector(
                      '[data-library-selection-summary]'
                    ).textContent.includes('3 selected')"""
                )

                page.goto(f"{base_url}/map", wait_until="domcontentloaded")
                self.assertTrue(page.query_selector("#map"))
                # MapLibre creates a canvas inside the container once it boots.
                page.wait_for_selector("#map canvas", timeout=15000)
                page.wait_for_function(
                    'document.querySelector(\'[data-count="total"]\').textContent === "3"'
                )
                self.assertEqual(page.locator('[data-count="total"]').inner_text(), "3")
                self.assertEqual(page.locator('[data-count="track"]').inner_text(), "3")
                self.assertFalse(page.locator("[data-export-submit]").is_disabled())

                # The details sidebar sits to the left of the map and renders the
                # selection stats as compact single-line rows (label and value on
                # one line), not large tiles.
                layout = page.evaluate(
                    """() => {
                      const side = document.querySelector('.map-sidebar').getBoundingClientRect();
                      const map = document.getElementById('map').getBoundingClientRect();
                      const stat = document.querySelector('.map-sidebar .stat');
                      const dt = stat.querySelector('dt').getBoundingClientRect();
                      const dd = stat.querySelector('dd').getBoundingClientRect();
                      return {
                        sideLeft: side.left,
                        mapLeft: map.left,
                        sameRow: Math.abs(dd.top - dt.top) < 12,
                      };
                    }"""
                )
                self.assertLess(layout["sideLeft"], layout["mapLeft"])
                self.assertTrue(layout["sameRow"])

                page.reload(wait_until="domcontentloaded")
                page.wait_for_selector("#map canvas", timeout=15000)
                page.wait_for_function(
                    'document.querySelector(\'[data-count="total"]\').textContent === "3"'
                )
                page.locator('[data-draw="clear"]').click()
                self.assertEqual(page.locator('[data-count="total"]').inner_text(), "0")
                self.assertTrue(page.locator("[data-export-submit]").is_disabled())

                # Focus a track and verify the elevation profile renders.
                page.goto(f"{base_url}/library", wait_until="domcontentloaded")
                page.locator('[data-select-folder][data-folder-path="hikes"]').click()
                page.wait_for_function(
                    """document.querySelector(
                      '[data-library-selection-summary]'
                    ).textContent.includes('2 selected')"""
                )
                page.goto(f"{base_url}/map", wait_until="domcontentloaded")
                page.wait_for_selector("#map canvas", timeout=15000)
                page.wait_for_function(
                    'document.querySelector(\'[data-count="total"]\').textContent === "2"'
                )
                # The first selected track is focused automatically; the profile
                # SVG appears once its elevation data loads.
                page.wait_for_selector("#elevation-profile svg", timeout=15000)
                # The profile draws a grid with elevation (Y) and distance (X) labels.
                self.assertGreater(
                    page.locator("#elevation-profile .profile-axis-label").count(), 0
                )
                # Clicking the profile locates the point on the map without errors.
                profile_box = page.locator("#elevation-profile svg").bounding_box()
                page.mouse.click(
                    profile_box["x"] + profile_box["width"] / 2,
                    profile_box["y"] + profile_box["height"] / 2,
                )

                # Save the current rectangle as a named region.
                page.locator('[data-draw="rectangle"]').click()
                canvas = page.locator("#map canvas")
                box = canvas.bounding_box()
                page.mouse.move(box["x"] + box["width"] / 3, box["y"] + box["height"] / 3)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                page.mouse.up()
                page.wait_for_function(
                    "!document.querySelector('[data-region-action=\"save\"]').disabled"
                )
                page.on("dialog", lambda dialog: dialog.accept("Smoke region"))
                page.locator('[data-region-action="save"]').click()
                page.wait_for_function(
                    """Array.from(document.querySelectorAll('#saved-region-select option'))
                      .some(option => option.textContent === 'Smoke region')"""
                )

                # Export the current selection and receive a download link.
                page.locator("[data-export-submit]").click()
                page.wait_for_selector("[data-export-results] a", timeout=15000)
            finally:
                server.should_exit = True


if __name__ == "__main__":
    unittest.main()

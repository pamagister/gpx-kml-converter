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

from gpx_kml_converter.config.settings import Settings
from gpx_kml_converter.gui.app import create_app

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

                page.goto(f"{base_url}/map", wait_until="domcontentloaded")
                self.assertTrue(page.query_selector("#map"))
                # MapLibre creates a canvas inside the container once it boots.
                page.wait_for_selector("#map canvas", timeout=15000)
                page.evaluate(
                    """() => {
                      window.GpxSelection.add([{kind: "track", id: 1}]);
                      window.GpxSelection.add([
                        {kind: "route", id: 2},
                        {kind: "track", id: 1}
                      ]);
                    }"""
                )
                page.wait_for_function(
                    'document.querySelector(\'[data-count="total"]\').textContent === "2"'
                )
                self.assertEqual(page.locator('[data-count="total"]').inner_text(), "2")
                self.assertEqual(page.locator('[data-count="track"]').inner_text(), "1")
                self.assertFalse(page.locator("[data-export-submit]").is_disabled())

                page.locator('[data-draw="clear"]').click()
                self.assertEqual(page.locator('[data-count="total"]').inner_text(), "0")
                self.assertTrue(page.locator("[data-export-submit]").is_disabled())
            finally:
                server.should_exit = True


if __name__ == "__main__":
    unittest.main()

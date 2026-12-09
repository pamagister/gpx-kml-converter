import os
import re
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient
from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.config.settings import Settings, SourceRoot, load_settings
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

    def test_template_static_references_resolve_to_shipped_files(self):
        gui_dir = Path(sys.modules[create_app.__module__].__file__).resolve().parent
        templates_dir = gui_dir / "templates"
        static_dir = gui_dir / "static"
        references = set()
        confirm_usages = 0
        for template in templates_dir.glob("*.html"):
            text = template.read_text()
            references.update(re.findall(r"/static/([A-Za-z0-9._-]+)", text))
            confirm_usages += text.count("data-confirm")
        self.assertTrue(references)
        for name in sorted(references):
            self.assertTrue((static_dir / name).is_file(), name)
        if confirm_usages:
            self.assertIn("confirm.js", references)
            self.assertTrue((static_dir / "confirm.js").is_file())

    def test_confirm_script_is_served_and_settings_uses_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                script = client.get("/static/confirm.js")
                settings_page = client.get("/settings")
            self.assertEqual(script.status_code, 200)
            self.assertIn("data-confirm", script.text)
            self.assertEqual(settings_page.status_code, 200)
            self.assertIn("data-confirm", settings_page.text)
            self.assertIn("/static/confirm.js", settings_page.text)

    def test_library_files_partial_renders_empty_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                response = client.get("/library/files")
            self.assertEqual(response.status_code, 200)
            self.assertIn("No files match", response.text)
            self.assertIn("page 1 of 1", response.text)
            self.assertIn("data-select-page", response.text)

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
                self.assertIn("data-file-select", page.text)
                self.assertIn("Select root", page.text)
                self.assertIn("Length", page.text)
                self.assertIn("Size", page.text)
                self.assertNotIn("Bounds", page.text)
                self.assertIn("/static/library.js", page.text)

                filtered = client.get("/library/files", params={"q": "alpha"})
                self.assertEqual(filtered.status_code, 200)
                self.assertIn("alpha.gpx", filtered.text)
                self.assertNotIn("beta.gpx", filtered.text)

    def test_selection_visibility_hooks_in_static_assets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                library_js = client.get("/static/library.js")
                export_js = client.get("/static/export.js")
                style = client.get("/static/style.css")
                export_page = client.get("/export")
            self.assertEqual(library_js.status_code, 200)
            self.assertIn("is-selected", library_js.text)
            self.assertIn("is-partially-selected", library_js.text)
            self.assertIn('closest("tr")', library_js.text)
            self.assertEqual(export_js.status_code, 200)
            self.assertIn("artifact(s) selected", export_js.text)
            self.assertIn("renderSelectionHint", export_js.text)
            self.assertIn("tracks, ", export_js.text)
            self.assertEqual(style.status_code, 200)
            self.assertIn("tr.is-selected", style.text)
            self.assertIn("tr.is-partially-selected", style.text)
            self.assertEqual(export_page.status_code, 200)
            self.assertIn("data-export-hint", export_page.text)
            self.assertIn("/static/export.js", export_page.text)

    def test_map_selection_toggle_and_zoom_hooks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                map_js = client.get("/static/map.js")
                map_page = client.get("/map")
            self.assertEqual(map_js.status_code, 200)
            self.assertIn("selection.toggle(", map_js.text)
            self.assertNotIn("selection.only(", map_js.text)
            self.assertIn("data-zoom-selection", map_js.text)
            self.assertIn("zoomToSelection", map_js.text)
            self.assertIn("fitBounds", map_js.text)
            self.assertEqual(map_page.status_code, 200)
            self.assertIn("data-zoom-selection", map_page.text)
            self.assertIn("Zoom to selection", map_page.text)
            self.assertIn("/static/map.js", map_page.text)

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

    def _seed_client(self, temp_dir):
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
        return TestClient(create_app(settings))

    def test_region_bbox_returns_matching_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post("/api/region", json={"bbox": [46.5, 7.5, 47.5, 8.5]})
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["counts"]["track"], 1)
            self.assertEqual(payload["counts"]["total"], 1)
            self.assertEqual(len(payload["features"]["features"]), 1)

    def test_region_disjoint_bbox_is_empty(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post("/api/region", json={"bbox": [10.0, 10.0, 11.0, 11.0]})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["counts"]["total"], 0)

    def test_saved_regions_are_persistent_and_apply_to_current_library(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                created = client.post(
                    "/api/regions",
                    json={"name": "Alpine", "bbox": [46.5, 7.5, 47.5, 8.5]},
                )
                self.assertEqual(created.status_code, 201)
                region = created.json()["region"]

                applied = client.post(f"/api/regions/{region['id']}/selection")
                self.assertEqual(applied.status_code, 200)
                self.assertEqual(applied.json()["counts"]["track"], 1)
                self.assertEqual(applied.json()["items"][0]["kind"], "track")

                renamed = client.patch(f"/api/regions/{region['id']}", json={"name": "Mountain"})
                self.assertEqual(renamed.json()["region"]["name"], "Mountain")
                self.assertEqual(
                    client.get("/api/regions").json()["regions"][0]["name"], "Mountain"
                )
                self.assertEqual(client.delete(f"/api/regions/{region['id']}").status_code, 200)

    def test_selection_endpoints_resolve_ids_and_expand_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                features = client.get("/api/map/features").json()["features"]
                track_id = features[0]["properties"]["id"]
                resolved = client.post(
                    "/api/selection/resolve",
                    json={"items": [{"kind": "track", "id": track_id}]},
                )
                self.assertEqual(resolved.status_code, 200)
                self.assertEqual(resolved.json()["summary"]["track"], 1)
                self.assertEqual(resolved.json()["items"][0]["name"], "Ridge")

                file_id = features[0]["properties"]["file_id"]
                expanded = client.post("/api/selection/files", json={"file_ids": [file_id]})
                self.assertEqual(expanded.status_code, 200)
                self.assertEqual(expanded.json()["items"], [{"kind": "track", "id": track_id}])
                self.assertEqual(
                    expanded.json()["file_items"][str(file_id)],
                    [{"kind": "track", "id": track_id}],
                )

                root_id = (
                    client.app.state.database.connect()
                    .execute("SELECT source_root_id FROM files WHERE id = ?", (file_id,))
                    .fetchone()["source_root_id"]
                )
                folder = client.post(
                    "/api/selection/folder",
                    json={"source_root_id": root_id, "relative_path": ""},
                )
                self.assertEqual(folder.status_code, 200)
                self.assertEqual(folder.json()["items"], [{"kind": "track", "id": track_id}])

                filtered = client.post("/api/selection/filter", json={"query": "ridge"})
                self.assertEqual(filtered.status_code, 200)
                self.assertEqual(filtered.json()["items"], [{"kind": "track", "id": track_id}])

                exported = client.post(
                    "/api/export",
                    json={
                        "items": [{"kind": "track", "id": track_id}],
                        "mode": "combined",
                        "skip_duplicates": False,
                    },
                )
                self.assertEqual(exported.status_code, 200)
                self.assertEqual(exported.json()["counts"]["track"], 1)
                stale_export = client.post(
                    "/api/export",
                    json={"items": [{"kind": "track", "id": 999999}]},
                )
                self.assertEqual(stale_export.status_code, 400)
                self.assertIn("no longer available", stale_export.json()["error"])

    def test_region_requires_bbox_or_polygon(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post("/api/region", json={})
            self.assertEqual(response.status_code, 400)

    def test_selection_profile_reports_missing_elevation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                features = client.get("/api/map/features").json()["features"]
                track_id = features[0]["properties"]["id"]
                profile = client.post(
                    "/api/selection/profile",
                    json={"items": [{"kind": "track", "id": track_id}]},
                )
                self.assertEqual(profile.status_code, 200)
                payload = profile.json()
                self.assertEqual(payload["kind"], "track")
                self.assertFalse(payload["elevation"]["available"])
                # The seeded track is 2D, so samples carry no elevation.
                self.assertEqual(len(payload["segments"]), 1)
                self.assertIsNone(payload["segments"][0]["samples"][0]["elevation"])

                # A waypoint cannot drive a profile.
                rejected = client.post(
                    "/api/selection/profile",
                    json={"items": [{"kind": "track", "id": 999999}]},
                )
                self.assertEqual(rejected.status_code, 400)
                self.assertIn("error", rejected.json())

    def test_elevation_enrich_fills_selected_artifacts(self):
        class _Provider:
            is_available = True

            def get_elevation(self, latitude, longitude):
                return 300.0

        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                client.app.state.elevation_provider_factory = _Provider
                features = client.get("/api/map/features").json()["features"]
                track_id = features[0]["properties"]["id"]

                enriched = client.post(
                    "/api/elevation/enrich",
                    json={
                        "scope": "selection",
                        "items": [{"kind": "track", "id": track_id}],
                    },
                )
                self.assertEqual(enriched.status_code, 200)
                self.assertTrue(enriched.json()["available"])
                self.assertEqual(enriched.json()["result"]["tracks_filled"], 1)

                profile = client.post(
                    "/api/selection/profile",
                    json={"items": [{"kind": "track", "id": track_id}]},
                )
                self.assertTrue(profile.json()["elevation"]["available"])

    def test_elevation_enrich_rejects_empty_selection(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post(
                    "/api/elevation/enrich", json={"scope": "selection", "items": []}
                )
            self.assertEqual(response.status_code, 400)

    def test_elevation_enrich_reports_unavailable_source(self):
        class _Unavailable:
            is_available = False

            def get_elevation(self, latitude, longitude):
                return None

        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                client.app.state.elevation_provider_factory = _Unavailable
                response = client.post(
                    "/api/elevation/enrich", json={"scope": "library", "items": []}
                )
            self.assertEqual(response.status_code, 503)
            self.assertFalse(response.json()["available"])

    def test_archive_contents_endpoint_lists_members(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
            )
            source = Path(temp_dir) / "src"
            source.mkdir()
            gpx = GPX()
            track = GPXTrack(name="Loose")
            segment = GPXTrackSegment()
            segment.points.extend(
                [
                    GPXTrackPoint(latitude=47.0, longitude=8.0),
                    GPXTrackPoint(latitude=47.1, longitude=8.1),
                ]
            )
            track.segments.append(segment)
            gpx.tracks.append(track)
            (source / "loose.gpx").write_text(gpx.to_xml(), encoding="utf-8")

            member = GPX()
            member_track = GPXTrack(name="Member")
            member_segment = GPXTrackSegment()
            member_segment.points.extend(
                [
                    GPXTrackPoint(latitude=48.0, longitude=9.0),
                    GPXTrackPoint(latitude=48.1, longitude=9.1),
                ]
            )
            member_track.segments.append(member_segment)
            member.tracks.append(member_track)
            member_path = Path(temp_dir) / "member.gpx"
            member_path.write_text(member.to_xml(), encoding="utf-8")
            archive = source / "bundle.zip"
            with zipfile.ZipFile(archive, "w") as zip_file:
                zip_file.write(member_path, "trails/member.gpx")

            database = WorkspaceDatabase(settings.workspace_path())
            LibraryIndexer(database).index([source], include_archives=True)
            database.close()

            with TestClient(create_app(settings)) as client:
                connection = client.app.state.database.connect()
                zip_id = connection.execute("SELECT id FROM files WHERE ext = '.zip'").fetchone()[
                    "id"
                ]
                loose_id = connection.execute("SELECT id FROM files WHERE ext = '.gpx'").fetchone()[
                    "id"
                ]

                listed = client.get(f"/api/files/{zip_id}/archive")
                self.assertEqual(listed.status_code, 200)
                payload = listed.json()
                self.assertTrue(payload["is_archive"])
                self.assertEqual(
                    [member["name"] for member in payload["members"]],
                    ["trails/member.gpx"],
                )

                non_archive = client.get(f"/api/files/{loose_id}/archive")
                self.assertEqual(non_archive.status_code, 200)
                self.assertFalse(non_archive.json()["is_archive"])

                missing = client.get("/api/files/999999/archive")
                self.assertEqual(missing.status_code, 404)

    def test_export_returns_download_links(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post(
                    "/api/export",
                    json={"bbox": [46.5, 7.5, 47.5, 8.5], "mode": "combined"},
                )
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(len(payload["files"]), 1)
                download = client.get(payload["files"][0]["url"])
            self.assertEqual(download.status_code, 200)
            self.assertIn("gpx", download.headers["content-type"])
            self.assertIn("<gpx", download.text)

    def test_export_requires_region(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.post("/api/export", json={"mode": "combined"})
            self.assertEqual(response.status_code, 400)
            self.assertIn("error", response.json())

    def test_export_download_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.get("/export/download/..%2Fsecret.gpx")
            self.assertIn(response.status_code, (400, 404))

    def test_settings_page_renders_current_preferences(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                export_tolerance=0.0007,
                source_roots=(SourceRoot(path="/data/tracks", include_archives=False),),
            )
            with TestClient(create_app(settings)) as client:
                response = client.get("/settings")
            self.assertEqual(response.status_code, 200)
            self.assertIn("/data/tracks", response.text)
            self.assertIn("0.0007", response.text)
            self.assertIn("Settings", response.text)

    def test_settings_post_persists_roots_and_tolerance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
            )
            with mock.patch.dict(os.environ, env, clear=False):
                with TestClient(create_app(settings)) as client:
                    response = client.post(
                        "/settings",
                        data={
                            "root_path": "/data/tracks",
                            "root_archives": "no",
                            "export_tolerance": "0.0009",
                        },
                        follow_redirects=False,
                    )
                    self.assertEqual(response.status_code, 303)
                    page = client.get("/settings?saved=1")
                reloaded = load_settings()
            self.assertIn("Settings saved", page.text)
            self.assertEqual(reloaded.export_tolerance, 0.0009)
            self.assertEqual(
                reloaded.source_roots,
                (SourceRoot(path="/data/tracks", include_archives=False),),
            )

    def _wait_for_index_idle(self, client, timeout: float = 10.0) -> dict:
        """Poll the index-status endpoint until no background job is running."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            payload = client.get("/api/settings/index-status").json()
            if not payload["running"]:
                return payload
            time.sleep(0.02)
        self.fail("background indexing did not finish")
        return {}

    def test_settings_index_action_indexes_configured_roots(self):
        with tempfile.TemporaryDirectory() as temp_dir:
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
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                source_roots=(SourceRoot(path=str(source)),),
            )
            with TestClient(create_app(settings)) as client:
                response = client.post("/settings/index", follow_redirects=False)
                self.assertEqual(response.status_code, 303)
                self.assertIn("indexing=1", response.headers["location"])
                status = self._wait_for_index_idle(client)
            self.assertEqual(status["files_indexed"], 1)
            self.assertIsNone(status["error"])
            database = WorkspaceDatabase(settings.workspace_path())
            count = database.connect().execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]
            database.close()
            self.assertEqual(count, 1)

    def _write_gpx(self, path: Path, name: str, elevation: float | None) -> None:
        gpx = GPX()
        track = GPXTrack(name=name)
        segment = GPXTrackSegment()
        segment.points.extend(
            [
                GPXTrackPoint(latitude=47.0, longitude=8.0, elevation=elevation),
                GPXTrackPoint(latitude=47.1, longitude=8.1, elevation=elevation),
            ]
        )
        track.segments.append(segment)
        gpx.tracks.append(track)
        path.write_text(gpx.to_xml(), encoding="utf-8")

    def test_settings_reindex_heals_stale_2d_geometry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "src"
            source.mkdir()
            gpx_path = source / "ridge.gpx"
            self._write_gpx(gpx_path, "Ridge", elevation=None)
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                source_roots=(SourceRoot(path=str(source)),),
            )
            with TestClient(create_app(settings)) as client:
                client.post("/settings/index", follow_redirects=False)
                self._wait_for_index_idle(client)
                # Rewrite the source with elevation, then make the file look
                # unchanged so incremental indexing would skip it.
                self._write_gpx(gpx_path, "Ridge", elevation=250.0)
                stat = gpx_path.stat()
                connection = client.app.state.database.connect()
                connection.execute(
                    "UPDATE files SET size = ?, mtime = ?", (stat.st_size, stat.st_mtime)
                )
                connection.commit()

                incremental = client.post("/settings/index", follow_redirects=False)
                self.assertIn("indexing=1", incremental.headers["location"])
                self.assertEqual(self._wait_for_index_idle(client)["files_indexed"], 0)
                forced = client.post("/settings/reindex", follow_redirects=False)
                self.assertIn("indexing=1", forced.headers["location"])
                forced_status = self._wait_for_index_idle(client)
            self.assertEqual(forced_status["mode"], "reindex")
            self.assertEqual(forced_status["files_indexed"], 1)

            database = WorkspaceDatabase(settings.workspace_path())
            geometry = (
                database.connect()
                .execute("SELECT geometry_json FROM tracks")
                .fetchone()["geometry_json"]
            )
            database.close()
            from shapely import from_geojson

            self.assertTrue(from_geojson(geometry).has_z)

    def test_background_index_reports_running_and_starts_no_second_job(self):
        release = threading.Event()
        calls: list[bool] = []

        def fake_index(database, roots, incremental=True):
            calls.append(incremental)
            release.wait(timeout=10)
            return SimpleNamespace(files_indexed=3)

        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                with mock.patch(
                    "gpx_kml_converter.gui.routes.settings.index_source_roots",
                    side_effect=fake_index,
                ):
                    response = client.post("/settings/index", follow_redirects=False)
                    self.assertEqual(response.status_code, 303)
                    self.assertIn("indexing=1", response.headers["location"])
                    running = client.get("/api/settings/index-status").json()
                    self.assertTrue(running["running"])
                    self.assertEqual(running["mode"], "index")
                    deadline = time.monotonic() + 5
                    while not calls and time.monotonic() < deadline:
                        time.sleep(0.01)
                    second = client.post("/settings/reindex", follow_redirects=False)
                    self.assertIn("indexing=1", second.headers["location"])
                    time.sleep(0.1)
                    self.assertEqual(len(calls), 1)
                    release.set()
                    status = self._wait_for_index_idle(client)
                self.assertEqual(status["files_indexed"], 3)
                self.assertIsNone(status["error"])
                self.assertEqual(status["mode"], "index")

    def test_settings_indexing_page_and_status_endpoint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._make_client(temp_dir) as client:
                status = client.get("/api/settings/index-status").json()
                page = client.get("/settings?indexing=1")
                script = client.get("/static/indexing.js")
            self.assertEqual(
                status,
                {"running": False, "mode": None, "files_indexed": 0, "error": None},
            )
            self.assertEqual(page.status_code, 200)
            self.assertIn("data-index-status", page.text)
            self.assertIn("data-index-action", page.text)
            self.assertIn("/static/indexing.js", page.text)
            self.assertEqual(script.status_code, 200)
            self.assertIn("/api/settings/index-status", script.text)

    def test_settings_root_remove_deletes_indexed_data(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                source = Path(temp_dir) / "src"
                response = client.post(
                    "/settings/root/remove",
                    data={"remove_root_path": str(source)},
                    follow_redirects=False,
                )
                self.assertEqual(response.status_code, 303)
                self.assertIn("removed=1", response.headers["location"])
                count = (
                    client.app.state.database.connect()
                    .execute("SELECT COUNT(*) AS c FROM files")
                    .fetchone()["c"]
                )
            self.assertEqual(count, 0)
            # The source file itself is never removed.
            self.assertTrue((source / "ridge.gpx").is_file())

    def test_settings_prune_removes_only_uncurated_roots(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                source = Path(temp_dir) / "src"
                # While the root is curated, pruning is a no-op.
                client.app.state.settings = client.app.state.settings.with_overrides(
                    source_roots=(SourceRoot(path=str(source)),)
                )
                noop = client.post("/settings/prune", follow_redirects=False)
                self.assertIn("pruned=0", noop.headers["location"])
                # Once the root is no longer curated, pruning removes its data.
                client.app.state.settings = client.app.state.settings.with_overrides(
                    source_roots=()
                )
                response = client.post("/settings/prune", follow_redirects=False)
                self.assertIn("pruned=1", response.headers["location"])
                count = (
                    client.app.state.database.connect()
                    .execute("SELECT COUNT(*) AS c FROM files")
                    .fetchone()["c"]
                )
            self.assertEqual(count, 0)
            self.assertTrue((source / "ridge.gpx").is_file())

    def test_settings_enrich_fills_missing_elevation(self):
        class _Provider:
            is_available = True

            def get_elevation(self, latitude, longitude):
                return 300.0

        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "src"
            source.mkdir()
            self._write_gpx(source / "ridge.gpx", "Ridge", elevation=None)
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                source_roots=(SourceRoot(path=str(source)),),
            )
            with TestClient(create_app(settings)) as client:
                client.app.state.elevation_provider_factory = _Provider
                client.post("/settings/index", follow_redirects=False)
                self._wait_for_index_idle(client)
                response = client.post("/settings/enrich", follow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.assertIn("enriched=1", response.headers["location"])
            database = WorkspaceDatabase(settings.workspace_path())
            geometry = (
                database.connect()
                .execute("SELECT geometry_json FROM tracks")
                .fetchone()["geometry_json"]
            )
            database.close()
            from shapely import from_geojson

            self.assertTrue(from_geojson(geometry).has_z)

    def test_settings_enrich_reports_unavailable_source(self):
        class _Unavailable:
            is_available = False

            def get_elevation(self, latitude, longitude):
                return None

        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                client.app.state.elevation_provider_factory = _Unavailable
                response = client.post("/settings/enrich", follow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.assertIn("enrich_error=1", response.headers["location"])

    def test_export_page_uses_configured_default_export_tolerance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                export_tolerance=0.0012,
            )
            with TestClient(create_app(settings)) as client:
                response = client.get("/export")
            self.assertEqual(response.status_code, 200)
            self.assertIn('value="0.0012"', response.text)

    def test_export_page_renders_settings_and_file_list(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self._seed_client(temp_dir) as client:
                response = client.get("/export")
            self.assertEqual(response.status_code, 200)
            body = response.text
            self.assertIn("Export settings", body)
            self.assertIn('id="export-form"', body)
            self.assertIn('id="file-results"', body)
            self.assertIn("ridge.gpx", body)
            # Export is a navigation entry, not a modal dialog.
            self.assertIn('href="/export"', body)
            self.assertNotIn("export-dialog", body)

    def test_map_page_applies_configured_map_style(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                map_style="dark",
            )
            with TestClient(create_app(settings)) as client:
                response = client.get("/map")
            self.assertEqual(response.status_code, 200)
            self.assertIn('data-map-style="dark"', response.text)

    def test_settings_page_renders_map_style_selector(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
                map_style="fiord",
            )
            with TestClient(create_app(settings)) as client:
                response = client.get("/settings")
            self.assertEqual(response.status_code, 200)
            self.assertIn('name="map_style"', response.text)
            self.assertIn('value="fiord" selected', response.text)

    def test_settings_post_persists_map_style(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            settings = Settings(
                data_dir=Path(temp_dir),
                cache_dir=Path(temp_dir) / "cache",
                open_browser=False,
            )
            with mock.patch.dict(os.environ, env, clear=False):
                with TestClient(create_app(settings)) as client:
                    response = client.post(
                        "/settings",
                        data={"map_style": "positron"},
                        follow_redirects=False,
                    )
                    self.assertEqual(response.status_code, 303)
                reloaded = load_settings()
            self.assertEqual(reloaded.map_style, "positron")


if __name__ == "__main__":
    unittest.main()

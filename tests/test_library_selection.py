import tempfile
import unittest
from pathlib import Path, PurePosixPath

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.catalog import FileFilter
from gpx_kml_converter.library.regions import (
    create_saved_region,
    delete_saved_region,
    list_saved_regions,
    query_saved_region,
    rename_saved_region,
)
from gpx_kml_converter.library.selection import (
    ArtifactRef,
    artifacts_for_files,
    artifacts_for_filter,
    artifacts_for_folder,
    resolve_artifacts,
    summarize_selection,
)


class TestSelectionServices(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = WorkspaceDatabase(Path(self.temp_dir.name) / "library.sqlite3")
        self.connection = self.database.connect()
        self.connection.execute(
            "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
            ("/tracks", "now"),
        )
        self.root_id = self.connection.execute(
            "SELECT id FROM source_roots WHERE path = '/tracks'"
        ).fetchone()["id"]
        self.connection.execute(
            "INSERT INTO files(source_root_id, abs_path, relative_path, filename, ext, "
            "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
            (self.root_id, "/tracks/hike.gpx", "hike.gpx", "hike.gpx", ".gpx", "now", "now"),
        )
        self.file_id = self.connection.execute(
            "SELECT id FROM files WHERE abs_path = '/tracks/hike.gpx'"
        ).fetchone()["id"]
        self.connection.execute(
            "INSERT INTO tracks(file_id, name, point_count, distance_m, geometry_json, "
            "bbox_min_lat, bbox_min_lon, bbox_max_lat, bbox_max_lon) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.file_id,
                "Hike",
                2,
                1200,
                '{"type":"LineString","coordinates":[[8,47,100],[8.1,47.1,150]]}',
                47,
                8,
                47.1,
                8.1,
            ),
        )
        self.track_id = self.connection.execute(
            "SELECT id FROM tracks WHERE file_id = ?", (self.file_id,)
        ).fetchone()["id"]
        self.connection.execute(
            "INSERT INTO routes(file_id, name, point_count, distance_m, geometry_json) "
            "VALUES(?, ?, ?, ?, ?)",
            (
                self.file_id,
                "Ridge route",
                2,
                500,
                '{"type":"LineString","coordinates":[[8,47],[8.1,47.1]]}',
            ),
        )
        self.route_id = self.connection.execute(
            "SELECT id FROM routes WHERE file_id = ?", (self.file_id,)
        ).fetchone()["id"]
        self.connection.execute(
            "INSERT INTO waypoints(file_id, name, lat, lon, ele) VALUES(?, ?, ?, ?, ?)",
            (self.file_id, "Summit", 47.05, 8.05, 900),
        )
        self.waypoint_id = self.connection.execute(
            "SELECT id FROM waypoints WHERE file_id = ?", (self.file_id,)
        ).fetchone()["id"]

    def tearDown(self):
        self.database.close()
        self.temp_dir.cleanup()

    def test_file_selection_expands_to_all_artifact_kinds(self):
        refs = artifacts_for_files(self.connection, [self.file_id, self.file_id])
        self.assertEqual(
            {(ref.kind, ref.id) for ref in refs},
            {
                ("track", self.track_id),
                ("route", self.route_id),
                ("waypoint", self.waypoint_id),
            },
        )

    def test_folder_selection_is_root_scoped_and_respects_directory_boundaries(self):
        other_root = self.connection.execute(
            "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
            ("/other", "now"),
        ).lastrowid
        rows = [
            (self.root_id, "hikes/inside.gpx", 10),
            (self.root_id, "hikes/alpine/nested.gpx", 11),
            (self.root_id, "hikes-old/sibling.gpx", 12),
            (other_root, "hikes/other-root.gpx", 13),
        ]
        expected = set()
        for root_id, relative_path, track_id in rows:
            cursor = self.connection.execute(
                "INSERT INTO files(source_root_id, abs_path, relative_path, filename, ext, "
                "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (
                    root_id,
                    f"/source-{root_id}/{relative_path}",
                    relative_path,
                    PurePosixPath(relative_path).name,
                    ".gpx",
                    "now",
                    "now",
                ),
            )
            file_id = cursor.lastrowid
            cursor = self.connection.execute(
                "INSERT INTO tracks(file_id, name) VALUES(?, ?)",
                (file_id, f"Track {track_id}"),
            )
            if root_id == self.root_id and relative_path.startswith("hikes/"):
                expected.add(("track", cursor.lastrowid))

        refs = artifacts_for_folder(self.connection, self.root_id, "hikes")
        self.assertEqual({(ref.kind, ref.id) for ref in refs}, expected)

    def test_folder_selection_rejects_paths_outside_source_root(self):
        with self.assertRaisesRegex(ValueError, "stay inside"):
            artifacts_for_folder(self.connection, self.root_id, "../other")

    def test_filter_selection_ignores_catalog_pagination(self):
        refs = artifacts_for_filter(
            self.connection,
            FileFilter(query="hike", limit=1, offset=25),
        )
        self.assertIn(ArtifactRef("track", self.track_id), refs)

    def test_selection_deduplicates_ids_and_sums_line_distances(self):
        items = resolve_artifacts(
            self.connection,
            [
                ArtifactRef("track", self.track_id),
                ArtifactRef("track", self.track_id),
                ArtifactRef("route", self.route_id),
                ArtifactRef("waypoint", self.waypoint_id),
            ],
        )
        summary = summarize_selection(items)
        self.assertEqual(summary["track"], 1)
        self.assertEqual(summary["route"], 1)
        self.assertEqual(summary["waypoint"], 1)
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["distance_m"], 1700.0)
        # Without geometry the elevation block reports unavailable data.
        self.assertEqual(
            summary["elevation"],
            {
                "available": False,
                "gain_m": None,
                "loss_m": None,
                "min_m": None,
                "max_m": None,
                "points_with_elevation": 0,
            },
        )

    def test_selection_summary_reports_available_elevation(self):
        items = resolve_artifacts(
            self.connection,
            [ArtifactRef("track", self.track_id), ArtifactRef("route", self.route_id)],
            include_geometry=True,
        )
        summary = summarize_selection(items)
        elevation = summary["elevation"]
        self.assertTrue(elevation["available"])
        # Track climbs 100 -> 150; the 2D route contributes no elevation.
        self.assertEqual(elevation["gain_m"], 50.0)
        self.assertEqual(elevation["loss_m"], 0.0)
        self.assertEqual(elevation["min_m"], 100.0)
        self.assertEqual(elevation["max_m"], 150.0)
        self.assertEqual(elevation["points_with_elevation"], 2)

    def test_selection_summary_marks_missing_elevation_unavailable(self):
        items = resolve_artifacts(
            self.connection, [ArtifactRef("route", self.route_id)], include_geometry=True
        )
        elevation = summarize_selection(items)["elevation"]
        self.assertFalse(elevation["available"])
        self.assertIsNone(elevation["gain_m"])

    def test_unknown_artifact_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "no longer available"):
            resolve_artifacts(self.connection, [ArtifactRef("track", 999)])

    def test_saved_region_is_named_and_requeries_current_library(self):
        region = create_saved_region(self.connection, "Alpine", (46.9, 7.9, 47.2, 8.2))
        applied = query_saved_region(self.connection, region["id"])
        self.assertEqual(applied["counts"]["track"], 1)
        self.assertIn({"kind": "track", "id": self.track_id}, applied["items"])

        renamed = rename_saved_region(self.connection, region["id"], "North ridge")
        self.assertEqual(renamed["name"], "North ridge")
        self.assertEqual(len(list_saved_regions(self.connection)), 1)
        delete_saved_region(self.connection, region["id"])
        self.assertEqual(list_saved_regions(self.connection), [])

    def test_saved_region_rejects_duplicate_names_and_invalid_bounds(self):
        create_saved_region(self.connection, "Alpine", (46.9, 7.9, 47.2, 8.2))
        with self.assertRaisesRegex(ValueError, "already exists"):
            create_saved_region(self.connection, "alpine", (46.9, 7.9, 47.2, 8.2))
        with self.assertRaisesRegex(ValueError, "minimum coordinates"):
            create_saved_region(self.connection, "Invalid", (48, 9, 47, 8))


if __name__ == "__main__":
    unittest.main()

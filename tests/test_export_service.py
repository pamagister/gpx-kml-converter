import tempfile
import unittest
from pathlib import Path

import gpxpy
from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment, GPXWaypoint

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.export.service import ExportOptions, build_export
from gpx_kml_converter.library.indexer import LibraryIndexer
from gpx_kml_converter.library.selection import ArtifactRef
from gpx_kml_converter.library.spatial import library_bounds


def _track_gpx(name: str, points: list[tuple[float, float]]) -> GPX:
    gpx = GPX()
    track = GPXTrack(name=name)
    segment = GPXTrackSegment()
    segment.points.extend([GPXTrackPoint(latitude=lat, longitude=lon) for lat, lon in points])
    track.segments.append(segment)
    gpx.tracks.append(track)
    return gpx


def _seed_library(temp_dir: str) -> WorkspaceDatabase:
    root = Path(temp_dir) / "src"
    root.mkdir()
    content = _track_gpx("Ridge", [(47.0, 8.0), (47.1, 8.1), (47.2, 8.2), (47.3, 8.3)]).to_xml()
    # Two identical files exercise exact-duplicate skipping.
    (root / "a.gpx").write_text(content, encoding="utf-8")
    (root / "b.gpx").write_text(content, encoding="utf-8")
    database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
    LibraryIndexer(database).index([root])
    return database


class TestExportService(unittest.TestCase):
    def _export(self, database, options, output_dir):
        connection = database.connect()
        bounds = library_bounds(connection)
        return build_export(connection, options, bbox=bounds, output_dir=output_dir)

    def test_combined_export_writes_single_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            output = Path(temp_dir) / "out"
            result = self._export(
                database, ExportOptions(mode="combined", skip_duplicates=False), output
            )
            self.assertEqual(len(result.files), 1)
            self.assertEqual(result.files[0].suffix, ".gpx")
            parsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            self.assertEqual(len(parsed.tracks), 2)
            database.close()

    def test_split_export_writes_tracks_and_pois(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            gpx = _track_gpx("Walk", [(47.0, 8.0), (47.1, 8.1)])
            gpx.waypoints.append(GPXWaypoint(latitude=47.05, longitude=8.05, name="Peak"))
            (root / "walk.gpx").write_text(gpx.to_xml(), encoding="utf-8")
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            LibraryIndexer(database).index([root])

            output = Path(temp_dir) / "out"
            connection = database.connect()
            result = build_export(
                connection,
                ExportOptions(mode="split"),
                bbox=library_bounds(connection),
                output_dir=output,
            )
            self.assertEqual(len(result.files), 2)
            names = {path.name for path in result.files}
            self.assertIn("export_tracks.gpx", names)
            self.assertIn("export_pois.gpx", names)
            database.close()

    def test_duplicates_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            output = Path(temp_dir) / "out"
            result = self._export(database, ExportOptions(mode="combined"), output)
            self.assertEqual(result.tracks, 1)
            self.assertEqual(result.skipped_duplicates, 1)
            database.close()

    def test_duplicates_included_when_disabled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            output = Path(temp_dir) / "out"
            result = self._export(
                database, ExportOptions(mode="combined", skip_duplicates=False), output
            )
            self.assertEqual(result.tracks, 2)
            self.assertEqual(result.skipped_duplicates, 0)
            database.close()

    def test_tolerance_reduces_points(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            full = self._export(
                database, ExportOptions(mode="combined", tolerance=0.0), Path(temp_dir) / "a"
            )
            coarse = self._export(
                database, ExportOptions(mode="combined", tolerance=1.0), Path(temp_dir) / "b"
            )
            full_points = len(gpxpy.parse(full.files[0].read_text()).tracks[0].segments[0].points)
            coarse_points = len(
                gpxpy.parse(coarse.files[0].read_text()).tracks[0].segments[0].points
            )
            self.assertLess(coarse_points, full_points)
            database.close()

    def test_exported_file_reimports(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            result = self._export(database, ExportOptions(mode="combined"), Path(temp_dir) / "o")
            reparsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            self.assertEqual(len(reparsed.tracks), 1)
            self.assertEqual(reparsed.tracks[0].name, "Ridge")
            database.close()

    def test_explicit_selection_exports_only_requested_artifact(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            connection = database.connect()
            track_ids = [
                row["id"] for row in connection.execute("SELECT id FROM tracks ORDER BY id")
            ]
            result = build_export(
                connection,
                ExportOptions(mode="combined", skip_duplicates=False),
                selected=[ArtifactRef("track", track_ids[1])],
                output_dir=Path(temp_dir) / "selected",
            )
            parsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            self.assertEqual(result.tracks, 1)
            self.assertEqual(len(parsed.tracks), 1)
            database.close()

    def test_explicit_selection_applies_simplification(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            connection = database.connect()
            track_id = connection.execute("SELECT id FROM tracks ORDER BY id LIMIT 1").fetchone()[
                "id"
            ]
            result = build_export(
                connection,
                ExportOptions(mode="combined", tolerance=1.0, skip_duplicates=False),
                selected=[ArtifactRef("track", track_id)],
                output_dir=Path(temp_dir) / "selected",
            )
            parsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            self.assertEqual(len(parsed.tracks[0].segments[0].points), 2)
            database.close()

    def test_explicit_empty_selection_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            with self.assertRaisesRegex(ValueError, "at least one artifact"):
                build_export(
                    database.connect(),
                    ExportOptions(),
                    selected=[],
                    output_dir=Path(temp_dir) / "selected",
                )
            database.close()

    def test_invalid_mode_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            with self.assertRaises(ValueError):
                self._export(database, ExportOptions(mode="bogus"), Path(temp_dir) / "o")
            database.close()

    def test_mixed_kind_selection_exports_all_kinds(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            gpx = GPX()
            track = GPXTrack(name="Mixed track")
            segment = GPXTrackSegment()
            segment.points.extend(
                [
                    GPXTrackPoint(latitude=47.0, longitude=8.0),
                    GPXTrackPoint(latitude=47.1, longitude=8.1),
                ]
            )
            track.segments.append(segment)
            gpx.tracks.append(track)
            gpx.waypoints.append(GPXWaypoint(latitude=47.05, longitude=8.05, name="Mixed POI"))
            (root / "mixed.gpx").write_text(gpx.to_xml(), encoding="utf-8")
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            LibraryIndexer(database).index([root])
            connection = database.connect()
            track_id = connection.execute("SELECT id FROM tracks").fetchone()["id"]
            waypoint_id = connection.execute("SELECT id FROM waypoints").fetchone()["id"]
            result = build_export(
                connection,
                ExportOptions(mode="combined", skip_duplicates=False),
                selected=[ArtifactRef("track", track_id), ArtifactRef("waypoint", waypoint_id)],
                output_dir=Path(temp_dir) / "selected",
            )
            self.assertEqual(result.tracks, 1)
            self.assertEqual(result.waypoints, 1)
            parsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            self.assertEqual(len(parsed.tracks), 1)
            self.assertEqual(len(parsed.waypoints), 1)
            database.close()

    def test_selected_export_leaves_source_checksums_unchanged(self):
        import hashlib

        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed_library(temp_dir)
            connection = database.connect()
            source_files = sorted((Path(temp_dir) / "src").glob("*.gpx"))
            before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in source_files}
            track_id = connection.execute("SELECT id FROM tracks ORDER BY id LIMIT 1").fetchone()[
                "id"
            ]
            build_export(
                connection,
                ExportOptions(mode="combined", skip_duplicates=False),
                selected=[ArtifactRef("track", track_id)],
                output_dir=Path(temp_dir) / "selected",
            )
            after = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in source_files}
            self.assertEqual(before, after)
            database.close()


if __name__ == "__main__":
    unittest.main()

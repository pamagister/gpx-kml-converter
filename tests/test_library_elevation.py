import tempfile
import unittest
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment, GPXWaypoint
from shapely import from_geojson

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.export.service import ExportOptions, build_export
from gpx_kml_converter.library.elevation import apply_elevation
from gpx_kml_converter.library.indexer import LibraryIndexer
from gpx_kml_converter.library.spatial import library_bounds


class _FixedProvider:
    """Deterministic elevation provider for tests."""

    def __init__(self, value: float = 123.0):
        self.value = value
        self.calls = 0

    def get_elevation(self, latitude: float, longitude: float) -> float | None:
        self.calls += 1
        return self.value


def _seed(temp_dir: str) -> WorkspaceDatabase:
    root = Path(temp_dir) / "src"
    root.mkdir()
    gpx = GPX()
    track = GPXTrack(name="Ridge")
    segment = GPXTrackSegment()
    segment.points.extend(
        [GPXTrackPoint(latitude=47.0, longitude=8.0), GPXTrackPoint(latitude=47.1, longitude=8.1)]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    gpx.waypoints.append(GPXWaypoint(latitude=47.05, longitude=8.05, name="Peak"))
    (root / "ridge.gpx").write_text(gpx.to_xml(), encoding="utf-8")
    database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
    LibraryIndexer(database).index([root])
    return database


class TestElevation(unittest.TestCase):
    def test_fills_waypoint_elevation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed(temp_dir)
            result = apply_elevation(database.connect(), _FixedProvider(500.0), kinds=("waypoint",))
            self.assertEqual(result.waypoints_filled, 1)
            row = database.connect().execute("SELECT ele FROM waypoints").fetchone()
            self.assertEqual(row["ele"], 500.0)
            database.close()

    def test_fills_track_geometry_with_z(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed(temp_dir)
            result = apply_elevation(database.connect(), _FixedProvider(300.0), kinds=("track",))
            self.assertEqual(result.tracks_filled, 1)
            geometry_json = (
                database.connect()
                .execute("SELECT geometry_json FROM tracks")
                .fetchone()["geometry_json"]
            )
            self.assertTrue(from_geojson(geometry_json).has_z)
            database.close()

    def test_elevation_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed(temp_dir)
            apply_elevation(database.connect(), _FixedProvider(300.0))
            second = apply_elevation(database.connect(), _FixedProvider(999.0))
            self.assertEqual(second.artifacts_filled, 0)
            database.close()

    def test_exported_track_carries_elevation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed(temp_dir)
            apply_elevation(database.connect(), _FixedProvider(300.0), kinds=("track",))
            connection = database.connect()
            result = build_export(
                connection,
                ExportOptions(mode="combined"),
                bbox=library_bounds(connection),
                output_dir=Path(temp_dir) / "out",
            )
            import gpxpy

            parsed = gpxpy.parse(result.files[0].read_text(encoding="utf-8"))
            elevations = [point.elevation for point in parsed.tracks[0].segments[0].points]
            self.assertEqual(elevations, [300.0, 300.0])
            database.close()

    def test_unknown_kind_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _seed(temp_dir)
            with self.assertRaises(ValueError):
                apply_elevation(database.connect(), _FixedProvider(), kinds=("bogus",))
            database.close()


if __name__ == "__main__":
    unittest.main()

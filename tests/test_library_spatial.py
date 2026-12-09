import tempfile
import unittest
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment, GPXWaypoint

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import LibraryIndexer
from gpx_kml_converter.library.spatial import (
    library_bounds,
    map_feature_collection,
    region_query,
)


def _build_library(temp_dir):
    root = Path(temp_dir) / "src"
    root.mkdir()
    gpx = GPX()
    track = GPXTrack(name="Alps")
    segment = GPXTrackSegment()
    segment.points.extend(
        [
            GPXTrackPoint(latitude=47.0, longitude=8.0),
            GPXTrackPoint(latitude=47.2, longitude=8.2),
        ]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    gpx.waypoints.append(GPXWaypoint(latitude=47.1, longitude=8.1, name="Peak"))
    (root / "alps.gpx").write_text(gpx.to_xml(), encoding="utf-8")

    database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
    LibraryIndexer(database).index([root])
    return database


class TestRegionQuery(unittest.TestCase):
    def test_bbox_region_returns_intersecting_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            result = region_query(database.connect(), bbox=(46.5, 7.5, 47.5, 8.5))
            self.assertEqual(result.track_count, 1)
            self.assertEqual(result.waypoint_count, 1)
            database.close()

    def test_disjoint_bbox_returns_nothing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            result = region_query(database.connect(), bbox=(10.0, 10.0, 11.0, 11.0))
            self.assertEqual(result.total, 0)
            database.close()

    def test_polygon_region_uses_exact_intersection(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            # Triangle that covers the waypoint but only clips the track start.
            polygon = [(46.9, 7.9), (47.3, 7.9), (47.1, 8.3)]
            result = region_query(database.connect(), polygon=polygon)
            self.assertGreaterEqual(result.total, 1)
            database.close()

    def test_simplify_reduces_point_count(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            full = region_query(database.connect(), bbox=(46.5, 7.5, 47.5, 8.5))
            simplified = region_query(
                database.connect(), bbox=(46.5, 7.5, 47.5, 8.5), simplify=1000.0
            )
            self.assertLessEqual(
                len(simplified.tracks[0]["geometry"]),
                len(full.tracks[0]["geometry"]),
            )
            database.close()

    def test_map_feature_collection_builds_geojson(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            collection = map_feature_collection(database.connect(), bbox=(46.5, 7.5, 47.5, 8.5))
            self.assertEqual(collection["type"], "FeatureCollection")
            kinds = {feature["properties"]["kind"] for feature in collection["features"]}
            self.assertEqual(kinds, {"track", "waypoint"})
            database.close()

    def test_region_requires_bbox_or_polygon(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            with self.assertRaises(ValueError):
                region_query(database.connect())
            database.close()

    def test_library_bounds_covers_all_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            bounds = library_bounds(database.connect())
            self.assertIsNotNone(bounds)
            min_lat, min_lon, max_lat, max_lon = bounds
            self.assertLessEqual(min_lat, 47.0)
            self.assertGreaterEqual(max_lat, 47.2)
            database.close()

    def test_null_bbox_track_still_found_by_exact_geometry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = _build_library(temp_dir)
            connection = database.connect()
            connection.execute(
                "UPDATE tracks SET bbox_min_lat = NULL, bbox_min_lon = NULL, "
                "bbox_max_lat = NULL, bbox_max_lon = NULL"
            )
            connection.commit()
            inside = region_query(connection, bbox=(46.5, 7.5, 47.5, 8.5))
            self.assertEqual(inside.track_count, 1)
            outside = region_query(connection, bbox=(10.0, 10.0, 11.0, 11.0))
            self.assertEqual(outside.track_count, 0)
            database.close()

    def test_library_bounds_empty_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "empty.sqlite3")
            self.assertIsNone(library_bounds(database.connect()))
            database.close()


if __name__ == "__main__":
    unittest.main()

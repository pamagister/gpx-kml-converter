import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from gpxpy.gpx import GPX, GPXRoute, GPXTrack, GPXTrackPoint, GPXTrackSegment, GPXWaypoint
from shapely import from_geojson

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import LibraryIndexer


def _make_track(name, coordinates):
    track = GPXTrack(name=name)
    segment = GPXTrackSegment()
    segment.points.extend(GPXTrackPoint(latitude=lat, longitude=lon) for lat, lon in coordinates)
    track.segments.append(segment)
    return track


def _write_gpx(path, tracks=(), routes=(), waypoints=()):
    gpx = GPX()
    gpx.tracks.extend(tracks)
    gpx.routes.extend(routes)
    gpx.waypoints.extend(waypoints)
    path.write_text(gpx.to_xml(), encoding="utf-8")
    return path


def _checksums(paths):
    return {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths if path.is_file()}


class TestLibraryIndexer(unittest.TestCase):
    def _index(self, temp_dir, paths, include_archives=False):
        database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
        result = LibraryIndexer(database).index(paths, include_archives=include_archives)
        return database, result

    def test_index_counts_tracks_routes_and_waypoints(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1), (47.2, 8.2)])],
                waypoints=[GPXWaypoint(latitude=47.0, longitude=8.0, name="Start")],
            )
            route = GPXRoute(name="Route")
            route.points.extend(
                [
                    GPXTrackPoint(latitude=46.0, longitude=7.0),
                    GPXTrackPoint(latitude=46.1, longitude=7.1),
                ]
            )
            _write_gpx(root / "route.gpx", routes=[route])

            database, result = self._index(temp_dir, [root])
            self.assertEqual(result.files_indexed, 2)
            self.assertEqual(result.tracks, 1)
            self.assertEqual(result.routes, 1)
            self.assertEqual(result.waypoints, 1)
            connection = database.connect()
            self.assertEqual(
                connection.execute("SELECT COUNT(*) AS c FROM tracks").fetchone()["c"], 1
            )
            database.close()

    def test_source_files_are_never_modified(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            gpx_path = _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1)])],
            )
            before = _checksums([gpx_path])

            database, _ = self._index(temp_dir, [root])
            database.close()

            self.assertEqual(_checksums([gpx_path]), before)

    def test_incremental_rescan_skips_unchanged_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1)])],
            )
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            first = LibraryIndexer(database).index([root])
            second = LibraryIndexer(database).index([root])
            self.assertEqual(first.files_indexed, 1)
            self.assertEqual(second.files_indexed, 0)
            self.assertEqual(second.files_skipped, 1)
            database.close()

    def test_changed_file_is_reindexed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1)])],
            )
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            LibraryIndexer(database).index([root])
            _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1), (47.2, 8.2)])],
            )
            result = LibraryIndexer(database).index([root])
            self.assertEqual(result.files_indexed, 1)
            connection = database.connect()
            count = connection.execute("SELECT point_count FROM tracks").fetchone()["point_count"]
            self.assertEqual(count, 3)
            database.close()

    def test_zip_members_are_indexed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            archive = root / "trails.zip"
            with tempfile.TemporaryDirectory() as staging:
                member = Path(staging) / "hike.gpx"
                _write_gpx(
                    member,
                    tracks=[_make_track("Hike", [(47.0, 8.0), (47.1, 8.1)])],
                )
                with zipfile.ZipFile(archive, "w") as zip_file:
                    zip_file.write(member, "trails/hike.gpx")

            database, result = self._index(temp_dir, [root], include_archives=True)
            self.assertEqual(result.files_indexed, 1)
            self.assertEqual(result.tracks, 1)
            database.close()

    def test_source_elevation_is_preserved_as_3d_geometry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            track = GPXTrack(name="Hike")
            segment = GPXTrackSegment()
            segment.points.extend(
                [
                    GPXTrackPoint(latitude=47.0, longitude=8.0, elevation=100.0),
                    GPXTrackPoint(latitude=47.1, longitude=8.1, elevation=150.0),
                ]
            )
            track.segments.append(segment)
            _write_gpx(root / "hike.gpx", tracks=[track])

            database, result = self._index(temp_dir, [root])
            self.assertEqual(result.tracks, 1)
            connection = database.connect()
            row = connection.execute("SELECT geometry_json, distance_m FROM tracks").fetchone()
            geometry = from_geojson(row["geometry_json"])
            self.assertTrue(geometry.has_z)
            self.assertEqual(list(geometry.coords), [(8.0, 47.0, 100.0), (8.1, 47.1, 150.0)])
            # Distance stays a strictly 2D computation.
            self.assertGreater(row["distance_m"], 0.0)
            database.close()

    def test_route_elevation_is_preserved_as_3d_geometry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            route = GPXRoute(name="Route")
            route.points.extend(
                [
                    GPXTrackPoint(latitude=46.0, longitude=7.0, elevation=200.0),
                    GPXTrackPoint(latitude=46.1, longitude=7.1, elevation=250.0),
                ]
            )
            _write_gpx(root / "route.gpx", routes=[route])

            database, result = self._index(temp_dir, [root])
            self.assertEqual(result.routes, 1)
            connection = database.connect()
            geometry = from_geojson(
                connection.execute("SELECT geometry_json FROM routes").fetchone()["geometry_json"]
            )
            self.assertTrue(geometry.has_z)
            database.close()

    def test_unparseable_file_is_marked_failed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            (root / "broken.gpx").write_text("<gpx><trk", encoding="utf-8")

            database, result = self._index(temp_dir, [root])
            self.assertEqual(result.files_failed, 1)
            connection = database.connect()
            status = connection.execute("SELECT parse_status FROM files").fetchone()["parse_status"]
            self.assertEqual(status, "error")
            database.close()

    def test_single_point_segment_is_indexed_without_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            single = GPXTrack(name="Tiny")
            segment = GPXTrackSegment()
            segment.points.append(GPXTrackPoint(latitude=47.0, longitude=8.0))
            single.segments.append(segment)
            _write_gpx(root / "tiny.gpx", tracks=[single])

            database, result = self._index(temp_dir, [root])
            self.assertEqual(result.files_indexed, 1)
            self.assertEqual(result.tracks, 1)
            connection = database.connect()
            row = connection.execute("SELECT point_count, geometry_json FROM tracks").fetchone()
            self.assertEqual(row["point_count"], 1)
            self.assertIsNone(row["geometry_json"])
            database.close()

    def test_archives_are_opt_in(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            root.mkdir()
            _write_gpx(
                root / "walk.gpx",
                tracks=[_make_track("Walk", [(47.0, 8.0), (47.1, 8.1)])],
            )
            archive = root / "trails.zip"
            with tempfile.TemporaryDirectory() as staging:
                member = Path(staging) / "hike.gpx"
                _write_gpx(member, tracks=[_make_track("Hike", [(47.0, 8.0), (47.1, 8.1)])])
                with zipfile.ZipFile(archive, "w") as zip_file:
                    zip_file.write(member, "hike.gpx")

            default_db = WorkspaceDatabase(Path(temp_dir) / "default.sqlite3")
            default = LibraryIndexer(default_db).index([root])
            self.assertEqual(default.files_seen, 1)
            self.assertEqual(default.files_indexed, 1)
            default_db.close()

            archive_db = WorkspaceDatabase(Path(temp_dir) / "archive.sqlite3")
            with_archives = LibraryIndexer(archive_db).index([root], include_archives=True)
            self.assertEqual(with_archives.files_seen, 2)
            self.assertEqual(with_archives.files_indexed, 2)
            archive_db.close()


if __name__ == "__main__":
    unittest.main()

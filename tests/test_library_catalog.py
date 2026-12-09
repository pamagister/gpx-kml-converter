import tempfile
import unittest
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.catalog import (
    FileFilter,
    count_files,
    distinct_extensions,
    distinct_parse_statuses,
    matching_file_ids_in_folder,
    query_files,
)
from gpx_kml_converter.library.indexer import LibraryIndexer


def _make_track(name, coordinates):
    track = GPXTrack(name=name)
    segment = GPXTrackSegment()
    segment.points.extend(GPXTrackPoint(latitude=lat, longitude=lon) for lat, lon in coordinates)
    track.segments.append(segment)
    return track


def _write_gpx(path, name="Walk"):
    gpx = GPX()
    gpx.tracks.append(_make_track(name, [(47.0, 8.0), (47.1, 8.1)]))
    path.write_text(gpx.to_xml(), encoding="utf-8")
    return path


class TestCatalog(unittest.TestCase):
    def _seed(self, temp_dir):
        root = Path(temp_dir) / "src"
        root.mkdir()
        _write_gpx(root / "alpha.gpx", name="Alpha")
        _write_gpx(root / "beta.gpx", name="Beta")
        (root / "notes.txt").write_text("ignore me", encoding="utf-8")
        database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
        LibraryIndexer(database).index([root])
        return database

    def test_query_files_lists_all_rows(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            rows, total = query_files(database.connect(), FileFilter())
            self.assertEqual(total, 2)
            self.assertEqual([row["filename"] for row in rows], ["alpha.gpx", "beta.gpx"])
            database.close()

    def test_query_filters_by_text(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            rows, total = query_files(database.connect(), FileFilter(query="alpha"))
            self.assertEqual(total, 1)
            self.assertEqual(rows[0]["filename"], "alpha.gpx")
            database.close()

    def test_query_filters_by_extension(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            connection = database.connect()
            self.assertEqual(count_files(connection, FileFilter(ext="gpx")), 2)
            self.assertEqual(count_files(connection, FileFilter(ext="txt")), 0)
            database.close()

    def test_pagination_slices_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            rows, total = query_files(database.connect(), FileFilter(limit=1, offset=1))
            self.assertEqual(total, 2)
            self.assertEqual([row["filename"] for row in rows], ["beta.gpx"])
            database.close()

    def test_query_reports_total_track_distance(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            rows, _ = query_files(database.connect(), FileFilter())
            # Each file has one two-point track; distance must be positive and summed.
            for row in rows:
                self.assertGreater(row["total_distance_m"], 0.0)
            database.close()

    def test_duplicate_flag_marks_only_noncanonical_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            connection = database.connect()
            connection.execute(
                "UPDATE files SET sha256 = (SELECT sha256 FROM files WHERE filename = 'alpha.gpx') "
                "WHERE filename = 'beta.gpx'"
            )
            connection.commit()
            rows, _ = query_files(connection, FileFilter())
            flags = {row["filename"]: row["is_exact_duplicate"] for row in rows}
            self.assertEqual(flags, {"alpha.gpx": False, "beta.gpx": True})
            database.close()

    def test_folder_match_uses_range_not_sibling_prefix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "src"
            (root / "a" / "b").mkdir(parents=True)
            (root / "a" / "bc").mkdir(parents=True)
            _write_gpx(root / "a" / "b" / "one.gpx")
            _write_gpx(root / "a" / "bc" / "two.gpx")
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            LibraryIndexer(database).index([root])
            connection = database.connect()
            root_id = connection.execute("SELECT id FROM source_roots").fetchone()["id"]
            in_b = matching_file_ids_in_folder(connection, root_id, "a/b")
            self.assertEqual(len(in_b), 1)
            in_a = matching_file_ids_in_folder(connection, root_id, "a")
            self.assertEqual(len(in_a), 2)
            database.close()

    def test_distinct_helpers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._seed(temp_dir)
            connection = database.connect()
            self.assertEqual(distinct_extensions(connection), [".gpx"])
            self.assertIn("ok", distinct_parse_statuses(connection))
            database.close()


if __name__ == "__main__":
    unittest.main()

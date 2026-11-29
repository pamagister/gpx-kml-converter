import tempfile
import unittest
from pathlib import Path

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.dedup import (
    duplicate_file_ids,
    duplicate_summary,
    exact_duplicate_groups,
    near_duplicate_groups,
)
from gpx_kml_converter.library.indexer import LibraryIndexer


def _track(name, coordinates):
    track = GPXTrack(name=name)
    segment = GPXTrackSegment()
    segment.points.extend(GPXTrackPoint(latitude=lat, longitude=lon) for lat, lon in coordinates)
    track.segments.append(segment)
    return track


def _write(path, tracks):
    gpx = GPX()
    gpx.tracks.extend(tracks)
    path.write_text(gpx.to_xml(), encoding="utf-8")


class TestDeduplication(unittest.TestCase):
    def _build(self, temp_dir):
        root = Path(temp_dir) / "src"
        root.mkdir()
        # Exact duplicates: byte-identical files.
        _write(root / "a.gpx", [_track("Walk", [(47.0, 8.0), (47.1, 8.1)])])
        (root / "b.gpx").write_bytes((root / "a.gpx").read_bytes())
        # Near duplicate: same geometry/name in a different file (not byte-identical).
        other = GPX()
        other.creator = "other"
        other.tracks.append(_track("Walk", [(47.0, 8.0), (47.1, 8.1)]))
        (root / "c.gpx").write_text(other.to_xml(), encoding="utf-8")
        database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
        LibraryIndexer(database).index([root])
        return database

    def test_exact_duplicates_group_identical_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._build(temp_dir)
            groups = exact_duplicate_groups(database.connect())
            self.assertEqual(len(groups), 1)
            self.assertEqual(groups[0].count, 2)
            self.assertEqual(len(groups[0].duplicate_ids), 1)
            database.close()

    def test_near_duplicates_group_by_signature(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._build(temp_dir)
            groups = near_duplicate_groups(database.connect(), "track")
            self.assertEqual(len(groups), 1)
            self.assertEqual(groups[0].count, 3)
            database.close()

    def test_duplicate_file_ids_excludes_canonical(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._build(temp_dir)
            duplicates = duplicate_file_ids(database.connect())
            self.assertEqual(len(duplicates), 1)
            database.close()

    def test_summary_reports_counts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = self._build(temp_dir)
            summary = duplicate_summary(database.connect())
            self.assertEqual(summary["exact_groups"], 1)
            self.assertEqual(summary["exact_duplicates"], 1)
            self.assertGreaterEqual(summary["near_groups"], 1)
            database.close()


if __name__ == "__main__":
    unittest.main()

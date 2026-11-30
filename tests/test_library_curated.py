import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from gpxpy.gpx import GPX, GPXTrack, GPXTrackPoint, GPXTrackSegment

from gpx_kml_converter.config.settings import SourceRoot
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.curated import (
    index_source_roots,
    remove_source_root,
    remove_uncurated_roots,
)


def _write_track(path: Path) -> None:
    gpx = GPX()
    track = GPXTrack(name="Walk")
    segment = GPXTrackSegment()
    segment.points.extend(
        [GPXTrackPoint(latitude=47.0, longitude=8.0), GPXTrackPoint(latitude=47.1, longitude=8.1)]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    path.write_text(gpx.to_xml(), encoding="utf-8")


def _write_zip_with_track(zip_path: Path, member_name: str = "inner.gpx") -> None:
    gpx = GPX()
    track = GPXTrack(name="Zipped")
    segment = GPXTrackSegment()
    segment.points.extend(
        [GPXTrackPoint(latitude=46.0, longitude=7.0), GPXTrackPoint(latitude=46.1, longitude=7.1)]
    )
    track.segments.append(segment)
    gpx.tracks.append(track)
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(member_name, gpx.to_xml())


class TestCuratedIndexer(unittest.TestCase):
    def test_per_root_archive_flag_is_honoured(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            with_archives = base / "with"
            without_archives = base / "without"
            with_archives.mkdir()
            without_archives.mkdir()
            _write_track(with_archives / "loose.gpx")
            _write_zip_with_track(with_archives / "bundle.zip")
            _write_track(without_archives / "loose.gpx")
            _write_zip_with_track(without_archives / "bundle.zip")

            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            roots = [
                SourceRoot(path=str(with_archives), include_archives=True),
                SourceRoot(path=str(without_archives), include_archives=False),
            ]
            with mock.patch.dict(os.environ, env, clear=False):
                database = WorkspaceDatabase(base / "library.sqlite3")
                try:
                    result = index_source_roots(database, roots)
                    connection = database.connect()
                    files = connection.execute(
                        "SELECT filename FROM files ORDER BY filename"
                    ).fetchall()
                finally:
                    database.close()

            names = sorted(row["filename"] for row in files)
            # The archive under the opt-out root is skipped; the other is indexed.
            self.assertIn("bundle.zip", names)
            self.assertEqual(names.count("bundle.zip"), 1)
            self.assertEqual(names.count("loose.gpx"), 2)
            self.assertEqual(result.files_failed, 0)

    def test_missing_roots_are_skipped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {
                "GKML_CONFIG_DIR": temp_dir,
                "GKML_DATA_DIR": temp_dir,
                "GKML_CACHE_DIR": temp_dir,
            }
            roots = [SourceRoot(path=str(Path(temp_dir) / "does-not-exist"))]
            with mock.patch.dict(os.environ, env, clear=False):
                database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
                try:
                    result = index_source_roots(database, roots)
                finally:
                    database.close()
            self.assertEqual(result.files_seen, 0)
            self.assertEqual(result.source_roots, 0)


class TestCuratedRemoval(unittest.TestCase):
    def _seed_two_roots(self, base: Path):
        keep = base / "keep"
        drop = base / "drop"
        keep.mkdir()
        drop.mkdir()
        _write_track(keep / "keep.gpx")
        _write_track(drop / "drop.gpx")
        database = WorkspaceDatabase(base / "library.sqlite3")
        index_source_roots(
            database,
            [
                SourceRoot(path=str(keep)),
                SourceRoot(path=str(drop)),
            ],
        )
        return database, keep, drop

    def _file_count(self, database) -> int:
        return database.connect().execute("SELECT COUNT(*) AS c FROM files").fetchone()["c"]

    def test_remove_source_root_deletes_only_that_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            database, keep, drop = self._seed_two_roots(base)
            try:
                removed = remove_source_root(database, str(drop))
                self.assertEqual(removed, 1)
                self.assertEqual(self._file_count(database), 1)
                remaining = database.connect().execute("SELECT path FROM source_roots").fetchall()
                self.assertEqual(len(remaining), 1)
                self.assertIn(str(keep.absolute()), remaining[0]["path"])
            finally:
                database.close()
            # Source files are never touched.
            self.assertTrue((drop / "drop.gpx").is_file())

    def test_remove_uncurated_roots_keeps_curated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            database, keep, drop = self._seed_two_roots(base)
            try:
                removed = remove_uncurated_roots(database, [SourceRoot(path=str(keep))])
                self.assertEqual(removed, 1)
                self.assertEqual(self._file_count(database), 1)
                roots = database.connect().execute("SELECT path FROM source_roots").fetchall()
                self.assertEqual(len(roots), 1)
                self.assertIn(str(keep.absolute()), roots[0]["path"])
            finally:
                database.close()
            self.assertTrue((drop / "drop.gpx").is_file())
            self.assertTrue((keep / "keep.gpx").is_file())

    def test_remove_uncurated_roots_is_noop_when_all_curated(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            database, keep, drop = self._seed_two_roots(base)
            try:
                removed = remove_uncurated_roots(
                    database,
                    [SourceRoot(path=str(keep)), SourceRoot(path=str(drop))],
                )
                self.assertEqual(removed, 0)
                self.assertEqual(self._file_count(database), 2)
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from gpx_kml_converter.db.schema import (
    SCHEMA_VERSION,
    WorkspaceDatabase,
    read_version,
)


class TestSchema(unittest.TestCase):
    def test_fresh_database_migrates_to_current_version(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            connection = database.connect()
            self.assertEqual(read_version(connection), SCHEMA_VERSION)
            database.close()

    def test_reopening_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "library.sqlite3"
            first = WorkspaceDatabase(path)
            first.connect()
            first.close()
            second = WorkspaceDatabase(path)
            connection = second.connect()
            self.assertEqual(read_version(connection), SCHEMA_VERSION)
            second.close()

    def test_insert_file_and_track_with_foreign_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            with database.transaction() as connection:
                connection.execute(
                    "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
                    ("/data", "2026-01-01T00:00:00Z"),
                )
                root_id = connection.execute(
                    "SELECT id FROM source_roots WHERE path = '/data'"
                ).fetchone()["id"]
                connection.execute(
                    "INSERT INTO files(source_root_id, abs_path, relative_path, filename, ext, "
                    "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (root_id, "/data/a.gpx", "a.gpx", "a.gpx", ".gpx", "now", "now"),
                )
                file_id = connection.execute(
                    "SELECT id FROM files WHERE abs_path = '/data/a.gpx'"
                ).fetchone()["id"]
                connection.execute(
                    "INSERT INTO tracks(file_id, name, point_count) VALUES(?, ?, ?)",
                    (file_id, "Walk", 3),
                )
            count = database.connect().execute("SELECT COUNT(*) AS c FROM tracks").fetchone()["c"]
            self.assertEqual(count, 1)
            database.close()

    def test_source_root_path_is_unique(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            with database.transaction() as connection:
                connection.execute(
                    "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
                    ("/data", "now"),
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
                        ("/data", "now"),
                    )
            database.close()


if __name__ == "__main__":
    unittest.main()

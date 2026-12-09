import sqlite3
import tempfile
import unittest
from pathlib import Path

from gpx_kml_converter.db.schema import (
    SCHEMA_VERSION,
    WorkspaceDatabase,
    read_version,
)


class TestSchema(unittest.TestCase):
    def test_fresh_database_uses_current_schema(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            connection = database.connect()
            self.assertEqual(read_version(connection), SCHEMA_VERSION)
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'saved_regions'"
            ).fetchone()
            self.assertIsNotNone(table)
            database.close()

    def test_spatial_indexes_exist(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            connection = database.connect()
            names = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                ).fetchall()
            }
            self.assertTrue({"idx_tracks_bbox", "idx_routes_bbox", "idx_waypoints_latlon"} <= names)
            database.close()

    def test_reopening_fresh_database_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "library.sqlite3"
            first = WorkspaceDatabase(path)
            first.connect()
            first.close()
            second = WorkspaceDatabase(path)
            connection = second.connect()
            self.assertEqual(read_version(connection), SCHEMA_VERSION)
            second.close()

    def test_existing_database_is_rejected_without_migration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "library.sqlite3"
            connection = sqlite3.connect(path)
            connection.execute(
                "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            connection.execute("INSERT INTO schema_meta(key, value) VALUES('schema_version', '1')")
            connection.commit()
            connection.close()

            database = WorkspaceDatabase(path)
            with self.assertRaisesRegex(RuntimeError, "remove the derived library database"):
                database.connect()
            self.assertIsNone(database._connection)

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

    def test_transaction_lock_admits_nested_same_thread_use(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = WorkspaceDatabase(Path(temp_dir) / "library.sqlite3")
            with database.transaction() as outer:
                outer.execute(
                    "INSERT INTO source_roots(path, created_at) VALUES(?, ?)",
                    ("/data", "now"),
                )
                # The reentrant write lock must not deadlock on nesting.
                with database.transaction() as inner:
                    count = inner.execute("SELECT COUNT(*) AS c FROM source_roots").fetchone()["c"]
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

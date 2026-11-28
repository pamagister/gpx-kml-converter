"""SQLite library schema and forward-only migrations.

The library stores parsed GPX/KML artifacts (tracks, routes, waypoints), file
metadata, content hashes and bounding boxes. Original files stay in place and are
referenced by absolute path; their contents are never copied into the database.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType

SCHEMA_VERSION = 1

INITIAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_roots (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    path         TEXT NOT NULL,
    active       INTEGER NOT NULL DEFAULT 0,
    last_scan_at TEXT,
    file_count   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    UNIQUE(path)
);

CREATE TABLE IF NOT EXISTS files (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    source_root_id   INTEGER NOT NULL REFERENCES source_roots(id) ON DELETE CASCADE,
    abs_path         TEXT NOT NULL,
    relative_path    TEXT NOT NULL,
    filename         TEXT NOT NULL,
    ext              TEXT NOT NULL,
    size             INTEGER NOT NULL DEFAULT 0,
    mtime            REAL,
    sha256           TEXT,
    parse_status     TEXT NOT NULL DEFAULT 'pending',
    track_count      INTEGER NOT NULL DEFAULT 0,
    route_count      INTEGER NOT NULL DEFAULT 0,
    waypoint_count   INTEGER NOT NULL DEFAULT 0,
    bbox_min_lat     REAL,
    bbox_min_lon     REAL,
    bbox_max_lat     REAL,
    bbox_max_lon     REAL,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    UNIQUE(source_root_id, relative_path)
);

CREATE TABLE IF NOT EXISTS tracks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id       INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name          TEXT,
    description   TEXT,
    point_count   INTEGER NOT NULL DEFAULT 0,
    distance_m    REAL NOT NULL DEFAULT 0,
    bbox_min_lat  REAL,
    bbox_min_lon  REAL,
    bbox_max_lat  REAL,
    bbox_max_lon  REAL,
    geometry_json TEXT,
    signature     TEXT
);

CREATE TABLE IF NOT EXISTS routes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id       INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name          TEXT,
    description   TEXT,
    point_count   INTEGER NOT NULL DEFAULT 0,
    distance_m    REAL NOT NULL DEFAULT 0,
    bbox_min_lat  REAL,
    bbox_min_lon  REAL,
    bbox_max_lat  REAL,
    bbox_max_lon  REAL,
    geometry_json TEXT,
    signature     TEXT
);

CREATE TABLE IF NOT EXISTS waypoints (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    name        TEXT,
    description TEXT,
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    ele         REAL,
    symbol      TEXT
);

CREATE INDEX IF NOT EXISTS idx_files_root ON files(source_root_id);
CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_files_bbox
    ON files(bbox_min_lat, bbox_min_lon, bbox_max_lat, bbox_max_lon);
CREATE INDEX IF NOT EXISTS idx_tracks_file ON tracks(file_id);
CREATE INDEX IF NOT EXISTS idx_tracks_signature ON tracks(signature);
CREATE INDEX IF NOT EXISTS idx_routes_file ON routes(file_id);
CREATE INDEX IF NOT EXISTS idx_routes_signature ON routes(signature);
CREATE INDEX IF NOT EXISTS idx_waypoints_file ON waypoints(file_id);
"""

#: Version -> SQL script. Add new versions here and bump ``SCHEMA_VERSION``.
MIGRATIONS: dict[int, str] = {
    1: INITIAL_SCHEMA,
}


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with WAL, foreign keys and a busy timeout."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30.0, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=30000")
    return connection


def read_version(connection: sqlite3.Connection) -> int:
    """Return the stored schema version, or 0 for a fresh database."""
    row = connection.execute(
        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    ).fetchone()
    return int(row["value"]) if row else 0


def write_version(connection: sqlite3.Connection, version: int) -> None:
    """Persist the schema version."""
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(version),),
    )


def ensure_schema(connection: sqlite3.Connection) -> int:
    """Create or migrate the library schema and return its version."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    current = read_version(connection)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"database schema {current} is newer than supported schema {SCHEMA_VERSION}"
        )

    for version in sorted(MIGRATIONS):
        if version <= current:
            continue
        connection.executescript(MIGRATIONS[version])
        write_version(connection, version)
        connection.commit()
        current = version

    return SCHEMA_VERSION


class WorkspaceDatabase:
    """Own the SQLite connection for a local library database."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """Open the library database once and ensure its schema exists."""
        if self._connection is None:
            self._connection = connect(self.db_path)
            ensure_schema(self._connection)
        return self._connection

    def close(self) -> None:
        """Close the owned connection if it is open."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block in one transaction, committing or rolling back."""
        connection = self.connect()
        with connection:
            yield connection

    def __enter__(self) -> WorkspaceDatabase:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

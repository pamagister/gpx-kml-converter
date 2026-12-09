"""Read-only catalog queries for the library browser.

These helpers back the web library page: they list indexed files with optional
search and filters, paginate the result, and report duplicate badges. They never
modify the database or the referenced source files.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import PurePosixPath

#: Columns returned for each file row in the browser.
FILE_COLUMNS = (
    "id",
    "source_root_id",
    "relative_path",
    "filename",
    "ext",
    "size",
    "parse_status",
    "track_count",
    "route_count",
    "waypoint_count",
    "bbox_min_lat",
    "bbox_min_lon",
    "bbox_max_lat",
    "bbox_max_lon",
)


@dataclass(frozen=True)
class FileFilter:
    """Filter and pagination options for the file browser."""

    query: str = ""
    parse_status: str = ""
    ext: str = ""
    limit: int = 50
    offset: int = 0

    def normalized(self) -> FileFilter:
        """Return a copy with trimmed inputs and a bounded page size."""
        limit = max(1, min(self.limit, 200))
        offset = max(0, self.offset)
        raw_ext = self.ext.strip().lower().lstrip(".")
        ext = f".{raw_ext}" if raw_ext else ""
        return FileFilter(
            query=self.query.strip(),
            parse_status=self.parse_status.strip(),
            ext=ext,
            limit=limit,
            offset=offset,
        )


def _where_clause(filter_: FileFilter) -> tuple[str, list[object]]:
    """Build the shared WHERE clause and parameters for a file filter."""
    clauses: list[str] = []
    params: list[object] = []
    if filter_.query:
        clauses.append("(filename LIKE ? OR relative_path LIKE ?)")
        pattern = f"%{filter_.query}%"
        params.extend([pattern, pattern])
    if filter_.parse_status:
        clauses.append("parse_status = ?")
        params.append(filter_.parse_status)
    if filter_.ext:
        clauses.append("ext = ?")
        params.append(filter_.ext)
    clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return clause, params


def count_files(connection: sqlite3.Connection, filter_: FileFilter) -> int:
    """Return the number of files matching the filter."""
    filter_ = filter_.normalized()
    clause, params = _where_clause(filter_)
    row = connection.execute(f"SELECT COUNT(*) AS c FROM files {clause}", params).fetchone()
    return int(row["c"]) if row else 0


def matching_file_ids(connection: sqlite3.Connection, filter_: FileFilter) -> list[int]:
    """Return every file ID matching a filter, independent of pagination."""
    filter_ = filter_.normalized()
    clause, params = _where_clause(filter_)
    rows = connection.execute(
        f"SELECT id FROM files {clause} ORDER BY source_root_id, relative_path",
        params,
    ).fetchall()
    return [int(row["id"]) for row in rows]


def matching_file_ids_in_folder(
    connection: sqlite3.Connection,
    source_root_id: int,
    relative_path: str,
) -> list[int]:
    """Return all indexed files in a source-root-relative folder subtree."""
    if source_root_id <= 0:
        raise ValueError("Source root IDs must be positive integers.")
    root = connection.execute(
        "SELECT id FROM source_roots WHERE id = ?", (source_root_id,)
    ).fetchone()
    if root is None:
        raise ValueError(f"Selected source root is no longer available: {source_root_id}.")

    raw_path = relative_path.strip()
    if "\\" in raw_path:
        raise ValueError("Folder paths must use forward slashes.")
    if raw_path in ("", "."):
        folder = ""
    else:
        path = PurePosixPath(raw_path)
        if path.is_absolute() or any(part in (".", "..") for part in path.parts):
            raise ValueError("Folder paths must stay inside their source root.")
        folder = path.as_posix()

    if folder:
        # Half-open range on the (source_root_id, relative_path) index: every path in
        # the subtree starts with "folder/", and "folder0" is the smallest string
        # greater than any of them ('/' is immediately followed by '0' in ASCII).
        prefix = f"{folder}/"
        successor = f"{folder}0"
        rows = connection.execute(
            "SELECT id FROM files WHERE source_root_id = ? "
            "AND relative_path >= ? AND relative_path < ? ORDER BY relative_path",
            (source_root_id, prefix, successor),
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT id FROM files WHERE source_root_id = ? ORDER BY relative_path",
            (source_root_id,),
        ).fetchall()
    if not rows:
        raise ValueError(f"Selected folder is no longer available: {relative_path!r}.")
    return [int(row["id"]) for row in rows]


def query_files(
    connection: sqlite3.Connection, filter_: FileFilter | None = None
) -> tuple[list[dict], int]:
    """Return a page of file rows and the total match count.

    Rows are ordered by relative path for stable pagination. Each row is a plain
    dict augmented with an ``is_exact_duplicate`` flag.
    """
    filter_ = (filter_ or FileFilter()).normalized()
    clause, params = _where_clause(filter_)
    total = count_files(connection, filter_)
    columns = ", ".join(f"files.{column}" for column in FILE_COLUMNS)
    distance = (
        "COALESCE((SELECT SUM(distance_m) FROM tracks "
        "WHERE tracks.file_id = files.id), 0) AS total_distance_m"
    )
    # Exact-duplicate flag mirrors duplicate_file_ids(): the canonical (smallest-id)
    # file of a SHA-256 group is not flagged, every later copy is. The EXISTS probe
    # uses idx_files_sha256 instead of a full-table GROUP BY on every page render.
    duplicate = (
        "EXISTS (SELECT 1 FROM files AS dup WHERE dup.sha256 IS NOT NULL "
        "AND dup.sha256 = files.sha256 AND dup.id < files.id) AS is_exact_duplicate"
    )
    rows = connection.execute(
        f"SELECT {columns}, {distance}, {duplicate}, source_roots.path AS source_root_path "
        "FROM files JOIN source_roots ON source_roots.id = files.source_root_id "
        f"{clause} ORDER BY files.source_root_id, files.relative_path LIMIT ? OFFSET ?",
        [*params, filter_.limit, filter_.offset],
    ).fetchall()
    result: list[dict] = []
    for row in rows:
        record = {key: row[key] for key in FILE_COLUMNS}
        record["source_root_path"] = row["source_root_path"]
        record["total_distance_m"] = float(row["total_distance_m"] or 0.0)
        record["is_exact_duplicate"] = bool(row["is_exact_duplicate"])
        result.append(record)
    return result, total


def distinct_extensions(connection: sqlite3.Connection) -> list[str]:
    """Return the sorted distinct file extensions present in the library."""
    rows = connection.execute(
        "SELECT DISTINCT ext FROM files WHERE ext IS NOT NULL AND ext != '' ORDER BY ext"
    ).fetchall()
    return [str(row["ext"]) for row in rows]


def distinct_parse_statuses(connection: sqlite3.Connection) -> list[str]:
    """Return the sorted distinct parse statuses present in the library."""
    rows = connection.execute(
        "SELECT DISTINCT parse_status FROM files ORDER BY parse_status"
    ).fetchall()
    return [str(row["parse_status"]) for row in rows]

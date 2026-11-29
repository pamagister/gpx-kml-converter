"""Read-only catalog queries for the library browser.

These helpers back the web library page: they list indexed files with optional
search and filters, paginate the result, and report duplicate badges. They never
modify the database or the referenced source files.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from gpx_kml_converter.library.dedup import duplicate_file_ids

#: Columns returned for each file row in the browser.
FILE_COLUMNS = (
    "id",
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
        f"SELECT id FROM files {clause} ORDER BY relative_path",
        params,
    ).fetchall()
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
    columns = ", ".join(FILE_COLUMNS)
    rows = connection.execute(
        f"SELECT {columns} FROM files {clause} ORDER BY relative_path LIMIT ? OFFSET ?",
        [*params, filter_.limit, filter_.offset],
    ).fetchall()
    duplicates = duplicate_file_ids(connection)
    result: list[dict] = []
    for row in rows:
        record = {key: row[key] for key in FILE_COLUMNS}
        record["is_exact_duplicate"] = record["id"] in duplicates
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

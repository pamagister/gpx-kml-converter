"""Index the configured source roots into the central library.

The curated roots come from the persisted settings. Each root carries its own
``include_archives`` flag, so roots are grouped by that flag and indexed with a
single :class:`~gpx_kml_converter.library.indexer.LibraryIndexer` pass per group.
This keeps the indexer's global ``include_archives`` argument while still
honouring a per-path opt-out.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from pathlib import Path

from gpx_kml_converter.config.settings import SourceRoot
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import IndexResult, LibraryIndexer


def _normalize(path: str | Path) -> str:
    """Return the canonical key used to match a source-root path.

    Mirrors the indexer's key so a settings path and the stored absolute path
    resolve to the same value regardless of ``~`` or relative segments.
    """
    return os.path.normcase(str(Path(path).expanduser().absolute()))


def _delete_root(connection, root_id: int) -> int:
    """Delete one source root and its cascaded artifacts; return the file count."""
    row = connection.execute(
        "SELECT COUNT(*) AS c FROM files WHERE source_root_id = ?", (root_id,)
    ).fetchone()
    connection.execute("DELETE FROM source_roots WHERE id = ?", (root_id,))
    return int(row["c"]) if row else 0


def remove_source_root(database: WorkspaceDatabase, path: str | Path) -> int:
    """Delete the indexed data for a single source root; return files removed.

    The source files themselves are never touched. A root that is not present in
    the library is a no-op returning ``0``.
    """
    key = _normalize(path)
    with database.transaction() as connection:
        for row in connection.execute("SELECT id, path FROM source_roots").fetchall():
            if _normalize(row["path"]) == key:
                return _delete_root(connection, row["id"])
    return 0


def remove_uncurated_roots(database: WorkspaceDatabase, roots: Sequence[SourceRoot]) -> int:
    """Delete indexed data for roots no longer curated; return files removed.

    A root is kept when its normalized path matches one of ``roots``. Every other
    root's files, tracks, routes and waypoints are removed via foreign-key
    cascade. Source files are only ever read, so re-indexing restores the data.
    """
    curated = {_normalize(root.path) for root in roots}
    removed = 0
    with database.transaction() as connection:
        rows = connection.execute("SELECT id, path FROM source_roots").fetchall()
        for row in rows:
            if _normalize(row["path"]) not in curated:
                removed += _delete_root(connection, row["id"])
    return removed


def _merge(into: IndexResult, other: IndexResult) -> None:
    """Accumulate ``other`` into ``into`` (mutates ``into``)."""
    into.source_roots += other.source_roots
    into.files_seen += other.files_seen
    into.files_indexed += other.files_indexed
    into.files_skipped += other.files_skipped
    into.files_failed += other.files_failed
    into.tracks += other.tracks
    into.routes += other.routes
    into.waypoints += other.waypoints
    into.errors.extend(other.errors)


def index_source_roots(
    database: WorkspaceDatabase,
    roots: Sequence[SourceRoot],
    incremental: bool = True,
    logger: logging.Logger | None = None,
) -> IndexResult:
    """Index the given curated roots, honouring each root's archive setting.

    Roots that do not exist are skipped. The returned :class:`IndexResult`
    aggregates every group; ``duration_s`` covers the whole run.
    """
    started = time.monotonic()
    groups: dict[bool, list[Path]] = {}
    for root in roots:
        path = Path(root.path).expanduser()
        if not path.exists():
            (logger or logging.getLogger(__name__)).warning(
                "Skipping missing source root: %s", path
            )
            continue
        groups.setdefault(root.include_archives, []).append(path)

    indexer = LibraryIndexer(database, logger=logger)
    merged = IndexResult()
    for include_archives, paths in groups.items():
        if not paths:
            continue
        _merge(
            merged,
            indexer.index(paths, incremental=incremental, include_archives=include_archives),
        )
    merged.duration_s = time.monotonic() - started
    return merged

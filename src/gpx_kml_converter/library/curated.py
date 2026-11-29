"""Index the configured source roots into the central library.

The curated roots come from the persisted settings. Each root carries its own
``include_archives`` flag, so roots are grouped by that flag and indexed with a
single :class:`~gpx_kml_converter.library.indexer.LibraryIndexer` pass per group.
This keeps the indexer's global ``include_archives`` argument while still
honouring a per-path opt-out.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from pathlib import Path

from gpx_kml_converter.config.settings import SourceRoot
from gpx_kml_converter.db.schema import WorkspaceDatabase
from gpx_kml_converter.library.indexer import IndexResult, LibraryIndexer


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

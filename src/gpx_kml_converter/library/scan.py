"""Recursive discovery of supported GPX/KML files under source roots.

Discovery is strictly read-only: it only lists directories and stats files. The
returned :class:`DiscoveredFile` records which source root a file belongs to and
its path relative to that root, which the indexer uses for stable identity.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

#: File extensions the library can index (lower-case, with leading dot).
SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".gpx", ".kml", ".kmz", ".zip"})

#: Archive extensions that are only indexed when explicitly requested.
ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({".zip", ".kmz"})


@dataclass(frozen=True)
class DiscoveredFile:
    """A supported file found under a source root."""

    root: Path
    path: Path
    relative_path: str

    @property
    def ext(self) -> str:
        return self.path.suffix.lower()


def is_supported(path: Path, include_archives: bool = False) -> bool:
    """Return True when the file extension is supported for indexing.

    Archives (``.zip``/``.kmz``) are only supported when ``include_archives`` is
    set, because they are typically large and slow to parse.
    """
    ext = path.suffix.lower()
    if ext in ARCHIVE_EXTENSIONS:
        return include_archives
    return ext in SUPPORTED_EXTENSIONS


def _iter_root(root: Path, include_archives: bool) -> Iterator[Path]:
    """Yield supported files under a single root without following symlinks."""
    if root.is_file():
        if is_supported(root, include_archives):
            yield root
        return
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Skip hidden directories (e.g. .git, .cache) to avoid noise.
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        for filename in filenames:
            candidate = Path(dirpath) / filename
            if is_supported(candidate, include_archives):
                yield candidate


def discover_files(
    roots: Iterable[str | Path], include_archives: bool = False
) -> list[DiscoveredFile]:
    """Discover supported files under the given roots, de-duplicated and sorted.

    A file reachable from multiple roots is reported once, under the first root
    that contains it. Results are sorted by ``(root, relative_path)`` for stable,
    deterministic indexing. Archives are skipped unless ``include_archives``.
    """
    seen: set[str] = set()
    discovered: list[DiscoveredFile] = []
    for raw_root in roots:
        root = Path(raw_root).expanduser()
        for path in _iter_root(root, include_archives):
            absolute = path.absolute()
            key = os.path.normcase(str(absolute))
            if key in seen:
                continue
            seen.add(key)
            try:
                relative = path.relative_to(root).as_posix()
            except ValueError:
                relative = path.name
            discovered.append(DiscoveredFile(root=root, path=path, relative_path=relative))
    discovered.sort(key=lambda item: (str(item.root), item.relative_path))
    return discovered

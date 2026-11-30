"""Read-only listing of GPX/KML members inside an indexed archive.

Archives (``.zip``/``.kmz``) are indexed by extracting their supported members to
a temporary directory; the member names themselves are not persisted. This module
re-reads the archive on demand so the Library browser can show what a source
archive contains without a schema change. Source archives are only ever read.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

#: Archive extensions that can contain indexed GPX/KML members.
ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({".zip", ".kmz"})

#: Member extensions that are parsed during indexing.
MEMBER_EXTENSIONS: tuple[str, ...] = (".gpx", ".kml")


def is_archive(path: Path) -> bool:
    """Return True when ``path`` is a supported archive extension."""
    return path.suffix.lower() in ARCHIVE_EXTENSIONS


def list_archive_members(path: Path) -> list[dict]:
    """Return the GPX/KML members of an archive, or ``[]`` when unreadable.

    Each member is ``{"name": str, "size": int}``. A corrupt or unreadable
    archive yields an empty list rather than raising, so the caller can show an
    empty state without special-casing the error.
    """
    if not is_archive(path):
        return []
    members: list[dict] = []
    try:
        with zipfile.ZipFile(path, "r") as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.filename.lower().endswith(MEMBER_EXTENSIONS):
                    members.append({"name": info.filename, "size": info.file_size})
    except (OSError, zipfile.BadZipFile):
        return []
    return members

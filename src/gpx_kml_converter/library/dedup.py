"""Exact and near-duplicate detection over the indexed library.

Exact duplicates are files that share a SHA-256 content hash. Near-duplicates are
tracks/routes that share a geometry/name signature. Groups are computed on demand
and reported for review; the originals are never modified or deleted.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

#: Artifact kinds that carry a near-duplicate signature.
NEAR_KINDS = ("track", "route")


@dataclass
class DuplicateGroup:
    """A set of artifacts that are duplicates of one another."""

    key: str
    kind: str
    canonical_id: int
    member_ids: list[int] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.member_ids)

    @property
    def duplicate_ids(self) -> list[int]:
        """Member ids excluding the canonical representative."""
        return [member for member in self.member_ids if member != self.canonical_id]


def exact_duplicate_groups(connection: sqlite3.Connection) -> list[DuplicateGroup]:
    """Return groups of files that share identical content (same SHA-256)."""
    rows = connection.execute(
        "SELECT sha256, MIN(id) AS canonical_id, GROUP_CONCAT(id) AS members "
        "FROM files WHERE sha256 IS NOT NULL "
        "GROUP BY sha256 HAVING COUNT(*) > 1 ORDER BY sha256"
    ).fetchall()
    groups = []
    for row in rows:
        member_ids = sorted(int(value) for value in row["members"].split(","))
        groups.append(
            DuplicateGroup(
                key=row["sha256"],
                kind="exact",
                canonical_id=row["canonical_id"],
                member_ids=member_ids,
            )
        )
    return groups


def near_duplicate_groups(
    connection: sqlite3.Connection, kind: str = "track"
) -> list[DuplicateGroup]:
    """Return groups of tracks/routes that share a geometry/name signature."""
    if kind not in NEAR_KINDS:
        raise ValueError(f"kind must be one of {NEAR_KINDS}, got {kind!r}")
    rows = connection.execute(
        f"SELECT signature, MIN(id) AS canonical_id, GROUP_CONCAT(id) AS members "
        f"FROM {kind}s WHERE signature IS NOT NULL "
        f"GROUP BY signature HAVING COUNT(*) > 1 ORDER BY signature"
    ).fetchall()
    groups = []
    for row in rows:
        member_ids = sorted(int(value) for value in row["members"].split(","))
        groups.append(
            DuplicateGroup(
                key=row["signature"],
                kind=kind,
                canonical_id=row["canonical_id"],
                member_ids=member_ids,
            )
        )
    return groups


def duplicate_file_ids(connection: sqlite3.Connection) -> set[int]:
    """Return the set of file ids that are exact duplicates of another file."""
    duplicates: set[int] = set()
    for group in exact_duplicate_groups(connection):
        duplicates.update(group.duplicate_ids)
    return duplicates


def duplicate_summary(connection: sqlite3.Connection) -> dict[str, int]:
    """Return counts of exact and near-duplicate groups for reporting."""
    summary = {"exact_groups": 0, "exact_duplicates": 0, "near_groups": 0, "near_duplicates": 0}
    for group in exact_duplicate_groups(connection):
        summary["exact_groups"] += 1
        summary["exact_duplicates"] += group.count - 1
    for kind in NEAR_KINDS:
        for group in near_duplicate_groups(connection, kind):
            summary["near_groups"] += 1
            summary["near_duplicates"] += group.count - 1
    return summary

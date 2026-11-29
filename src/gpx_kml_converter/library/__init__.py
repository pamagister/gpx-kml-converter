"""Library indexing, deduplication and spatial query services."""

from gpx_kml_converter.library.catalog import (
    FileFilter,
    count_files,
    distinct_extensions,
    distinct_parse_statuses,
    query_files,
)
from gpx_kml_converter.library.indexer import IndexResult, LibraryIndexer

__all__ = [
    "FileFilter",
    "IndexResult",
    "LibraryIndexer",
    "count_files",
    "distinct_extensions",
    "distinct_parse_statuses",
    "query_files",
]

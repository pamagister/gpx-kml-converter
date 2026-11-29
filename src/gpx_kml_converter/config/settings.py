"""Runtime settings for the local web application and CLI.

These settings replace the previous ``config-cli-gui`` configuration system. The
web layer owns process configuration such as host, port and log level, while a
small set of global preferences is persisted to ``preferences.json`` in the
platform-specific configuration directory so it survives restarts.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

from gpx_kml_converter.appdata import (
    DATABASE_FILE_NAME,
    config_dir,
)
from gpx_kml_converter.appdata import (
    cache_dir as default_cache_dir,
)
from gpx_kml_converter.appdata import (
    data_dir as default_data_dir,
)

#: Preferences file holding the app-wide settings.
PREFERENCES_FILE_NAME = "preferences.json"

#: Valid log levels shared by the CLI and the web server.
LOG_LEVELS = ("debug", "info", "warning", "error", "critical")

#: OpenFreeMap styles the map can render with. ``liberty`` is bright and
#: nature-friendly, ``dark`` is the former default kept for night use.
MAP_STYLES = ("liberty", "bright", "positron", "fiord", "dark")

#: Default map style: bright and nature-oriented rather than dark.
DEFAULT_MAP_STYLE = "liberty"


@dataclass(frozen=True)
class SourceRoot:
    """A curated directory (or file) that feeds the central library.

    ``include_archives`` controls whether ``.zip``/``.kmz`` files under this root
    are indexed. It defaults to ``True`` (archives are included) and can be turned
    off per path.
    """

    path: str
    include_archives: bool = True


@dataclass(frozen=True)
class Settings:
    """Local server configuration and resolved application paths."""

    host: str = "127.0.0.1"
    port: int = 8765
    log_level: str = "info"
    date_format: str = "%Y-%m-%d"
    open_browser: bool = True
    #: OpenFreeMap style used to render the map (see :data:`MAP_STYLES`).
    map_style: str = DEFAULT_MAP_STYLE
    data_dir: Path = field(default_factory=default_data_dir)
    cache_dir: Path = field(default_factory=default_cache_dir)
    database_path: Path | None = None
    #: Curated source roots indexed into the library (empty by default).
    source_roots: tuple[SourceRoot, ...] = ()
    #: Default track simplification tolerance in degrees for exports (0 = lossless).
    export_tolerance: float = 0.0

    def workspace_path(self) -> Path:
        """Return the central SQLite library path."""
        return self.database_path or (self.data_dir / DATABASE_FILE_NAME)

    def export_dir(self) -> Path:
        """Return the default web export output directory."""
        return self.cache_dir / "exports"

    def tile_cache_dir(self) -> Path:
        """Return the map tile cache directory."""
        return self.cache_dir / "tiles"

    def ensure_directories(self) -> None:
        """Create all writable application directories."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.export_dir().mkdir(parents=True, exist_ok=True)
        self.tile_cache_dir().mkdir(parents=True, exist_ok=True)
        self.workspace_path().parent.mkdir(parents=True, exist_ok=True)

    def with_overrides(self, **overrides: object) -> Settings:
        """Return a copy with the given fields replaced."""
        return replace(self, **overrides)


def _preferences_path() -> Path:
    """Return the path of the app-wide preferences file."""
    return config_dir() / PREFERENCES_FILE_NAME


def _load_preferences() -> dict[str, object]:
    """Read the persisted preferences, returning an empty mapping on error."""
    path = _preferences_path()
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_preferences(preferences: dict[str, object]) -> None:
    """Persist the preferences mapping atomically."""
    directory = _preferences_path().parent
    directory.mkdir(parents=True, exist_ok=True)
    destination = _preferences_path()
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(preferences, handle, indent=2)
            handle.write("\n")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def _parse_source_roots(raw: object) -> tuple[SourceRoot, ...]:
    """Parse the persisted source roots, skipping malformed entries."""
    if not isinstance(raw, list):
        return ()
    roots: list[SourceRoot] = []
    for entry in raw:
        if isinstance(entry, dict):
            path = entry.get("path")
        else:
            path = entry
        if not isinstance(path, str) or not path.strip():
            continue
        include = True
        if isinstance(entry, dict):
            include = bool(entry.get("include_archives", True))
        roots.append(SourceRoot(path=path.strip(), include_archives=include))
    return tuple(roots)


def _source_roots_to_json(roots: tuple[SourceRoot, ...]) -> list[dict[str, object]]:
    """Serialize source roots for the preferences file."""
    return [{"path": root.path, "include_archives": root.include_archives} for root in roots]


def load_settings() -> Settings:
    """Return the runtime settings, applying persisted global preferences.

    Environment overrides in :mod:`gpx_kml_converter.appdata` are resolved when
    the default data and cache directories are created.
    """
    defaults = Settings()
    preferences = _load_preferences()
    log_level = str(preferences.get("log_level", defaults.log_level)).lower()
    if log_level not in LOG_LEVELS:
        log_level = defaults.log_level
    try:
        export_tolerance = float(preferences.get("export_tolerance", defaults.export_tolerance))
    except (TypeError, ValueError):
        export_tolerance = defaults.export_tolerance
    if export_tolerance < 0:
        export_tolerance = defaults.export_tolerance
    map_style = str(preferences.get("map_style", defaults.map_style))
    if map_style not in MAP_STYLES:
        map_style = defaults.map_style
    return defaults.with_overrides(
        host=str(preferences.get("host", defaults.host)),
        port=int(preferences.get("port", defaults.port)),
        log_level=log_level,
        date_format=str(preferences.get("date_format", defaults.date_format)),
        open_browser=bool(preferences.get("open_browser", defaults.open_browser)),
        source_roots=_parse_source_roots(preferences.get("source_roots")),
        export_tolerance=export_tolerance,
        map_style=map_style,
    )


def save_settings(
    *,
    host: str | None = None,
    port: int | None = None,
    log_level: str | None = None,
    date_format: str | None = None,
    open_browser: bool | None = None,
    source_roots: list[SourceRoot] | None = None,
    export_tolerance: float | None = None,
    map_style: str | None = None,
) -> Settings:
    """Persist the given preferences and return the resulting settings."""
    preferences = _load_preferences()
    if host is not None:
        preferences["host"] = host
    if port is not None:
        preferences["port"] = port
    if date_format is not None:
        preferences["date_format"] = date_format
    if open_browser is not None:
        preferences["open_browser"] = open_browser
    if log_level is not None:
        normalized = log_level.lower()
        if normalized not in LOG_LEVELS:
            raise ValueError(f"Unsupported log level: {log_level}")
        preferences["log_level"] = normalized
    if source_roots is not None:
        preferences["source_roots"] = _source_roots_to_json(tuple(source_roots))
    if export_tolerance is not None:
        if export_tolerance < 0:
            raise ValueError("export_tolerance must be >= 0")
        preferences["export_tolerance"] = export_tolerance
    if map_style is not None:
        if map_style not in MAP_STYLES:
            raise ValueError(f"Unsupported map style: {map_style}")
        preferences["map_style"] = map_style
    _write_preferences(preferences)
    return load_settings()

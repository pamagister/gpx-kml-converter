# Command line interface

The CLI shares the same backend and SQLite library as the web UI. It is built with
[Typer](https://typer.tiangolo.com/).

```bash
gpx-kml-converter [OPTIONS] COMMAND [ARGS]...
```

For development from a source checkout, the equivalent module invocation is:

```bash
python -m gpx_kml_converter [OPTIONS] COMMAND [ARGS]...
```

When the application is started **without** a command it launches the web UI; when a command is
given it runs the CLI.

## Commands

### `gui` — launch the web UI

```bash
gpx-kml-converter gui [--host HOST] [--port PORT] [--log-level LEVEL] [--open-browser/--no-open-browser]
```

| Option | Default | Description |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Host to bind the local web server. |
| `--port` | `8765` | Port to bind the local web server. |
| `--log-level` | `info` | Uvicorn log level. |
| `--open-browser` / `--no-open-browser` | open | Open the web UI in a browser once ready. |

### `index` — scan and index a collection

```bash
gpx-kml-converter index [OPTIONS] [PATHS]...
```

| Option | Default | Description |
| --- | --- | --- |
| `PATHS...` | configured roots | Source roots to scan. Omit to index the curated directories from the web **Settings** page. |
| `--incremental` / `--no-incremental` | incremental | Skip unchanged files (size, mtime, hash). |
| `--include-archives` / `--no-include-archives` | on per configured path | Also index `.zip` and `.kmz` archives for explicit paths. Configured paths use their own per-path archive setting. |

The source roots are opened read-only and are never modified.

### `export` — export a region to GPX

```bash
gpx-kml-converter export [OPTIONS]
```

| Option | Default | Description |
| --- | --- | --- |
| `--min-lat`, `--min-lon`, `--max-lat`, `--max-lon` | whole library | Region bounding box. |
| `--mode` | `combined` | Export layout: `combined` or `split`. |
| `--tolerance` | `0.0` | Douglas–Peucker simplification tolerance in degrees. |
| `--output-dir` | app cache | Output directory for the generated files. |
| `--name` | `export` | Base file name for the export. |
| `--include-duplicates` | off | Include exact-duplicate files. |

`combined` writes a single `.gpx`; `split` writes `export_tracks.gpx` and `export_pois.gpx`.

### `elevate` — fill missing elevation data

```bash
gpx-kml-converter elevate [--kinds KIND]...
```

Fills missing waypoint elevations and 3D track/route geometry from SRTM. The action is
idempotent: artifacts that already carry elevation are skipped. `--kinds` is repeatable and
accepts `track`, `route` and `waypoint` (default: all).

### `doctor` — environment and library health

```bash
gpx-kml-converter doctor
```

Reports the resolved application directories, the library database status and a quick health
check.

## Examples

```bash
# Index a collection (loose GPX/KML files)
gpx-kml-converter index ~/Dokumente/Reisen

# Export the whole library as a single compact GPX file
gpx-kml-converter export --output-dir ~/out --name vacation

# Export a region as two files (tracks + POIs)
gpx-kml-converter export \
  --min-lat 46.5 --min-lon 7.5 --max-lat 47.5 --max-lon 8.5 \
  --mode split --output-dir ~/out

# Fill missing elevation data
gpx-kml-converter elevate
```

## Notes

* All commands operate on the central SQLite library; run `index` before `export` or `elevate`.
* The productive collection is read-only. Generated files are written to `--output-dir` (or the
  application cache) and never back into the source collection.
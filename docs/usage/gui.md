# Web user interface

gpx-kml-converter runs a local-first web application. It binds to `127.0.0.1` by default and
serves a dark, modern interface for browsing the library and exporting a region. All data is
stored in a local SQLite library; the source collection is only ever read.

## Starting the web UI

Launch the application with no arguments (or with the `gui` command):

```bash
gpx-kml-converter
```

Useful options:

```bash
gpx-kml-converter gui --host 127.0.0.1 --port 8765 --open-browser
```

The UI opens at `http://127.0.0.1:8765/`. The **×** button in the header stops the server and
closes the page.

## Indexing a collection

Indexing can be run from the CLI or triggered from the **Settings** page. To index a specific
folder once:

```bash
gpx-kml-converter index /path/to/collection
```

To index the curated directories configured in **Settings**, run `index` with no arguments:

```bash
gpx-kml-converter index
```

The scan is incremental: unchanged files are skipped on re-scan. Archives (`.zip`, `.kmz`) are
included by default and can be turned off per curated path in **Settings**; for an explicit path,
use `--include-archives` / `--no-include-archives`. Once indexed, the data is available immediately
in the web UI.

## Settings page

The **Settings** page is the place to curate the directories that feed the library and to set the
default export quality:

* **Curated directories:** add or remove source paths. Each path is scanned recursively. The
  **Archives** toggle controls whether `.zip`/`.kmz` files under that path are indexed (included by
  default, opt out per path).
* **Default tolerance (deg):** the default Douglas–Peucker tolerance used by the export panel; `0`
  keeps every point (lossless), higher values remove more track points.
* **Index configured directories now:** runs an incremental index of the curated paths without
  leaving the browser.

Preferences are stored in `preferences.json` in the application configuration directory and survive
restarts.

## Library page

The **Library** page lists every indexed file with its track, route and POI counts, bounding box
and duplicate badges.

* **Search** filters by file name and path.
* **Filters** narrow the list by file extension and parse status.
* **Pagination** keeps the table responsive even for large collections (50 rows per page by
  default).

The table is updated in place (via htmx) as you type or change filters, so the page does not
reload.

## Map page

The **Map** page shows an interactive MapLibre map with online vector tiles (OpenFreeMap by
default) and the indexed tracks, routes and POIs drawn as GeoJSON overlays.

* **Draw a rectangle:** drag a rectangle to add every artifact that intersects it. Click individual
  artifacts to toggle them. Selections are **additive**: drawing more rectangles or clicking more
  artifacts grows the working set, and **Clear** empties it. The selection summary shows the number
  of tracks, routes and POIs, the total distance, and the available elevation gain, loss and range.
* **Saved regions:** the rectangle toolbar can save the current rectangle under a name, and re-apply
  a saved region later. Applying a saved region re-queries the current library, so it adds the
  artifacts that are indexed in it now; it never restores a stale artifact list.
* **Inspector:** focusing a track or route highlights it on the map and shows its metadata and an
  elevation profile. The profile follows the focused item, respects segment gaps, and shows a clear
  message when an artifact has no elevation data.
* A dark canvas is used as the base layer when online tiles are unavailable, so the overlays
  remain usable offline.

## Export panel

The export panel on the Map page exports the current selection (from the map, Library, files,
folders, filters or saved regions):

* **Layout:** a single combined `.gpx` (default) or two files (tracks + POIs).
* **Simplification tolerance:** optional Douglas–Peucker tolerance in degrees, pre-filled with the
  default from **Settings**; `0` keeps every point.
* **Duplicates:** exact-duplicate files are skipped by default; enable the toggle to include them.
* **Generated GPX only:** the export is generated from the indexed artifacts and written to the
  application cache and offered as a download link. Original GPX/ZIP source files are never copied
  byte-for-byte.
* **Empty selection:** the export button stays disabled until at least one artifact is selected.

## Read-only guarantee

The productive collection is never modified. Indexing, region queries, exports and the elevation
action only read source files; all writes go to the application data/cache directories or to an
explicitly chosen output directory.

## Troubleshooting

| Problem | Possible cause | Solution |
|---------|----------------|----------|
| Map base layer is blank | No network access to the vector tile provider | The dark canvas fallback is shown; overlays still render. |
| Library is empty | No source folder indexed yet | Run `gpx-kml-converter index <path>` and reload the page. |
| Export download fails | The selection is empty | Select artifacts on the map or in the Library before exporting. |
| SRTM elevation unavailable | No network connection or SRTM tile missing | The action reports the skipped artifacts; re-run it later. |
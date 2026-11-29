// MapLibre map for the local library: online vector tiles + GeoJSON overlays.
// Tracks/routes render as lines, waypoints as points. Users can draw a rectangle
// or polygon region; the server returns the intersecting artifacts, which are
// highlighted and summarised. The map style (OpenFreeMap) is configurable in
// Settings; a minimal light style is the offline fallback.
(function () {
  "use strict";

  var container = document.getElementById("map");
  if (!container || typeof maplibregl === "undefined") {
    return;
  }

  var layout = document.querySelector(".map-layout");
  var tolerance = layout ? layout.getAttribute("data-tolerance") : "0.0001";
  var mapStyle = (layout && layout.getAttribute("data-map-style")) || "liberty";

  var STYLE_URL = "https://tiles.openfreemap.org/styles/" + mapStyle;
  var FALLBACK_STYLE = {
    version: 8,
    sources: {},
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#e9efe2" } },
    ],
  };

  var map = new maplibregl.Map({
    container: container,
    style: STYLE_URL,
    center: [8.0, 47.0],
    zoom: 3,
    attributionControl: true,
  });

  var usedFallback = false;
  map.on("error", function (event) {
    if (!usedFallback && !map.isStyleLoaded() && event && event.error) {
      usedFallback = true;
      map.setStyle(FALLBACK_STYLE);
    }
  });

  var details = document.getElementById("feature-details");
  var hint = document.querySelector("[data-draw-hint]");
  var finishButton = document.querySelector('[data-draw="finish"]');
  var counts = {
    track: document.querySelector('[data-count="track"]'),
    route: document.querySelector('[data-count="route"]'),
    waypoint: document.querySelector('[data-count="waypoint"]'),
    total: document.querySelector('[data-count="total"]'),
  };

  // Drawing state.
  var mode = null; // null | "rectangle" | "polygon"
  var rectangleStart = null;
  var rectangleRing = null;
  var polygonVertices = [];
  var currentRegion = null; // last applied region payload: { bbox } or { polygon }

  var exportForm = document.getElementById("export-form");
  var exportHint = document.querySelector("[data-export-hint]");
  var exportResults = document.querySelector("[data-export-results]");

  function setCounts(tally) {
    Object.keys(counts).forEach(function (key) {
      if (counts[key]) {
        counts[key].textContent = tally[key] || 0;
      }
    });
  }

  function tallyFeatures(features) {
    var tally = { track: 0, route: 0, waypoint: 0, total: features.length };
    features.forEach(function (feature) {
      var kind = feature.properties && feature.properties.kind;
      if (kind in tally) {
        tally[kind] += 1;
      }
    });
    return tally;
  }

  function boundsOf(features) {
    var minLon = Infinity;
    var minLat = Infinity;
    var maxLon = -Infinity;
    var maxLat = -Infinity;
    features.forEach(function (feature) {
      var geometry = feature.geometry;
      if (!geometry) {
        return;
      }
      var coordinates =
        geometry.type === "Point"
          ? [geometry.coordinates]
          : geometry.type === "LineString"
            ? geometry.coordinates
            : [];
      coordinates.forEach(function (coord) {
        minLon = Math.min(minLon, coord[0]);
        maxLon = Math.max(maxLon, coord[0]);
        minLat = Math.min(minLat, coord[1]);
        maxLat = Math.max(maxLat, coord[1]);
      });
    });
    if (minLon === Infinity) {
      return null;
    }
    return [
      [minLon, minLat],
      [maxLon, maxLat],
    ];
  }

  function showDetails(feature) {
    if (!details) {
      return;
    }
    var props = feature.properties || {};
    var name = props.name || "(unnamed)";
    var kind = props.kind || "feature";
    details.innerHTML =
      "<strong>" + name + "</strong><br>" + kind +
      (props.point_count ? "<br>" + props.point_count + " points" : "");
  }

  function setHint(text) {
    if (hint) {
      hint.textContent = text;
    }
  }

  function emptyDraw() {
    map.getSource("draw").setData({ type: "FeatureCollection", features: [] });
  }

  function setMode(next) {
    mode = next;
    polygonVertices = [];
    rectangleStart = null;
    if (finishButton) {
      finishButton.hidden = next !== "polygon";
    }
    document.querySelectorAll("[data-draw]").forEach(function (button) {
      button.classList.toggle("active", button.getAttribute("data-draw") === next);
    });
    if (next === "rectangle") {
      map.getCanvas().style.cursor = "crosshair";
      setHint("Click and drag to draw a rectangle.");
    } else if (next === "polygon") {
      map.getCanvas().style.cursor = "crosshair";
      setHint("Click to add vertices; double-click or Finish to complete.");
    } else {
      map.getCanvas().style.cursor = "";
    }
  }

  function applyRegion(payload) {
    currentRegion = payload;
    fetch("/api/region", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (response) {
        return response.json().then(function (data) {
          return { ok: response.ok, data: data };
        });
      })
      .then(function (result) {
        if (!result.ok) {
          setHint("Region query failed: " + (result.data.error || "unknown error"));
          return;
        }
        var data = result.data;
        map.getSource("selection").setData(data.features);
        setCounts(data.counts);
        var bounds = boundsOf(data.features.features || []);
        if (bounds) {
          map.fitBounds(bounds, { padding: 60, maxZoom: 14 });
        }
        setHint(
          data.counts.total +
            " artifact(s) selected. Click a feature for details."
        );
      })
      .catch(function (error) {
        setHint("Region query failed: " + error);
      });
  }

  function finishRectangle() {
    var ring = rectangleRing;
    rectangleStart = null;
    rectangleRing = null;
    setMode(null);
    if (!ring) {
      return;
    }
    var lats = ring.map(function (c) { return c[1]; });
    var lons = ring.map(function (c) { return c[0]; });
    var bbox = [Math.min.apply(null, lats), Math.min.apply(null, lons),
                Math.max.apply(null, lats), Math.max.apply(null, lons)];
    applyRegion({ bbox: bbox });
  }

  function finishPolygon() {
    if (polygonVertices.length < 3) {
      setHint("A polygon needs at least three vertices.");
      return;
    }
    var ring = polygonVertices.map(function (c) { return [c[0], c[1]]; });
    ring.push(ring[0]);
    map.getSource("draw").setData({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [ring] },
      properties: {},
    });
    var payload = { polygon: polygonVertices.map(function (c) { return [c[1], c[0]]; }) };
    setMode(null);
    applyRegion(payload);
  }

  function clearRegion() {
    setMode(null);
    currentRegion = null;
    emptyDraw();
    map.getSource("selection").setData({ type: "FeatureCollection", features: [] });
    setHint("Draw a rectangle or polygon to select artifacts.");
    // Reload the full library overlays and counts.
    loadLibrary();
  }

  var libraryFeatures = [];

  function loadLibrary() {
    return fetch("/api/map/features?tolerance=" + encodeURIComponent(tolerance))
      .then(function (response) {
        return response.json();
      })
      .then(function (collection) {
        libraryFeatures = collection.features || [];
        map.getSource("artifacts").setData(collection);
        setCounts(tallyFeatures(libraryFeatures));
        var bounds = boundsOf(libraryFeatures);
        if (bounds) {
          map.fitBounds(bounds, { padding: 40, maxZoom: 14 });
        }
      });
  }

  function installDrawControls() {
    document.querySelectorAll("[data-draw]").forEach(function (button) {
      button.addEventListener("click", function () {
        var action = button.getAttribute("data-draw");
        if (action === "clear") {
          clearRegion();
        } else if (action === "finish") {
          finishPolygon();
        } else {
          setMode(action);
        }
      });
    });
  }

  function setExportHint(text) {
    if (exportHint) {
      exportHint.textContent = text;
    }
  }

  function renderExport(result) {
    if (!exportResults) {
      return;
    }
    if (result.error) {
      exportResults.innerHTML = '<p class="error">' + result.error + "</p>";
      return;
    }
    var parts = [];
    parts.push(
      '<p class="muted">' +
        result.counts.total +
        " artifact(s), " +
        result.skipped_duplicates +
        " duplicate(s) skipped.</p>"
    );
    if (result.files.length) {
      parts.push('<ul class="download-list">');
      result.files.forEach(function (file) {
        parts.push(
          '<li><a href="' +
            file.url +
            '" download>' +
            file.name +
            "</a> " +
            '<span class="muted">(' +
            file.size +
            " bytes)</span></li>"
        );
      });
      parts.push("</ul>");
    } else {
      parts.push('<p class="muted">Nothing to export for this region.</p>');
    }
    exportResults.innerHTML = parts.join("");
  }

  function submitExport(event) {
    event.preventDefault();
    if (!currentRegion) {
      setExportHint("Draw a region first.");
      return;
    }
    var elements = exportForm.elements;
    var body = Object.assign({}, currentRegion, {
      mode: elements["mode"].value,
      tolerance: parseFloat(elements["tolerance"].value) || 0,
      skip_duplicates: elements["skip_duplicates"].checked,
      name: elements["name"].value || "export",
    });
    setExportHint("Exporting...");
    fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (response) {
        return response.json().then(function (data) {
          return { ok: response.ok, data: data };
        });
      })
      .then(function (result) {
        if (!result.ok) {
          setExportHint("Export failed: " + (result.data.error || "unknown error"));
          renderExport(result.data);
          return;
        }
        setExportHint("Export complete.");
        renderExport(result.data);
      })
      .catch(function (error) {
        setExportHint("Export failed: " + error);
      });
  }

  function installExportControls() {
    if (exportForm) {
      exportForm.addEventListener("submit", submitExport);
    }
  }

  map.on("load", function () {
    map.addSource("artifacts", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });
    map.addSource("selection", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });
    map.addSource("draw", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });

    map.addLayer({
      id: "tracks-lines",
      type: "line",
      source: "artifacts",
      filter: ["==", ["geometry-type"], "LineString"],
      paint: { "line-color": "#2f7d4f", "line-width": 1.6, "line-opacity": 0.9 },
    });
    map.addLayer({
      id: "waypoints-points",
      type: "circle",
      source: "artifacts",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 3.5,
        "circle-color": "#d98c2b",
        "circle-stroke-width": 1,
        "circle-stroke-color": "#f4f7f0",
      },
    });
    map.addLayer({
      id: "selection-line",
      type: "line",
      source: "selection",
      filter: ["==", ["geometry-type"], "LineString"],
      paint: { "line-color": "#c0503f", "line-width": 3 },
    });
    map.addLayer({
      id: "selection-point",
      type: "circle",
      source: "selection",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 7,
        "circle-color": "#c0503f",
        "circle-stroke-width": 2,
        "circle-stroke-color": "#f4f7f0",
      },
    });
    map.addLayer({
      id: "draw-fill",
      type: "fill",
      source: "draw",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "fill-color": "#2f7d4f", "fill-opacity": 0.15 },
    });
    map.addLayer({
      id: "draw-outline",
      type: "line",
      source: "draw",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "line-color": "#2f7d4f", "line-width": 2, "line-dasharray": [2, 1] },
    });

    loadLibrary().catch(function (error) {
      if (details) {
        details.textContent = "Could not load map features: " + error;
      }
    });
    installDrawControls();
    installExportControls();

    ["tracks-lines", "waypoints-points"].forEach(function (layerId) {
      map.on("click", layerId, function (event) {
        if (mode !== null) {
          return;
        }
        if (event.features && event.features.length) {
          showDetails(event.features[0]);
        }
      });
      map.on("mouseenter", layerId, function () {
        if (mode === null) {
          map.getCanvas().style.cursor = "pointer";
        }
      });
      map.on("mouseleave", layerId, function () {
        if (mode === null) {
          map.getCanvas().style.cursor = "";
        }
      });
    });

    // Rectangle drawing.
    map.on("mousedown", function (event) {
      if (mode !== "rectangle") {
        return;
      }
      rectangleStart = [event.lngLat.lng, event.lngLat.lat];
      map.dragPan.disable();
    });
    map.on("mousemove", function (event) {
      if (mode !== "rectangle" || !rectangleStart) {
        return;
      }
      var start = rectangleStart;
      var end = [event.lngLat.lng, event.lngLat.lat];
      var ring = [
        [start[0], start[1]],
        [end[0], start[1]],
        [end[0], end[1]],
        [start[0], end[1]],
        [start[0], start[1]],
      ];
      rectangleRing = ring;
      map.getSource("draw").setData({
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [ring] },
        properties: {},
      });
    });
    map.on("mouseup", function () {
      if (mode !== "rectangle") {
        return;
      }
      map.dragPan.enable();
      finishRectangle();
    });

    // Polygon drawing.
    map.on("click", function (event) {
      if (mode !== "polygon") {
        return;
      }
      polygonVertices.push([event.lngLat.lng, event.lngLat.lat]);
      var ring = polygonVertices.slice();
      ring.push(ring[0]);
      map.getSource("draw").setData({
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [ring] },
        properties: {},
      });
    });
    map.on("dblclick", function (event) {
      if (mode !== "polygon") {
        return;
      }
      event.preventDefault();
      finishPolygon();
    });
  });
})();
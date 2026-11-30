// MapLibre workspace with additive rectangle selection and named saved regions.
(function () {
  "use strict";

  var container = document.getElementById("map");
  if (!container || typeof maplibregl === "undefined" || !window.GpxSelection) {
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

  var selection = window.GpxSelection;
  var details = document.getElementById("feature-details");
  var hint = document.querySelector("[data-draw-hint]");
  var exportForm = document.getElementById("export-form");
  var exportHint = document.querySelector("[data-export-hint]");
  var exportResults = document.querySelector("[data-export-results]");
  var exportButton = document.querySelector("[data-export-submit]");
  var regionSelect = document.getElementById("saved-region-select");
  var regionButtons = {
    apply: document.querySelector('[data-region-action="apply"]'),
    save: document.querySelector('[data-region-action="save"]'),
    rename: document.querySelector('[data-region-action="rename"]'),
    delete: document.querySelector('[data-region-action="delete"]'),
  };
  var counts = {
    track: document.querySelector('[data-count="track"]'),
    route: document.querySelector('[data-count="route"]'),
    waypoint: document.querySelector('[data-count="waypoint"]'),
    total: document.querySelector('[data-count="total"]'),
    distance: document.querySelector('[data-count="distance"]'),
    elevationGain: document.querySelector('[data-count="elevation-gain"]'),
    elevationLoss: document.querySelector('[data-count="elevation-loss"]'),
    elevationRange: document.querySelector('[data-count="elevation-range"]'),
  };
  var profileContainer = document.getElementById("elevation-profile");
  var profileHint = document.querySelector("[data-profile-hint]");
  var profileRequestToken = 0;
  var lastElevationKey = null;
  var lastProfilePayload = null;
  var profileMarker = null;
  var enrichScope = document.getElementById("enrich-scope");
  var enrichButton = document.querySelector("[data-enrich-elevation]");
  var enrichHint = document.querySelector("[data-enrich-hint]");

  var mode = null;
  var rectangleStart = null;
  var rectangleRing = null;
  var currentBBox = null;
  var regionShapes = [];
  var libraryFeatures = [];
  var featureByKey = {};
  var mapLoaded = false;

  function itemKey(item) {
    return item.kind + ":" + item.id;
  }

  function setHint(text) {
    if (hint) {
      hint.textContent = text;
    }
  }

  function setExportHint(text) {
    if (exportHint) {
      exportHint.textContent = text;
    }
  }

  function setEnrichHint(text) {
    if (enrichHint) {
      enrichHint.textContent = text;
    }
  }

  function updateEnrichButton(state) {
    if (!enrichButton || !enrichScope) {
      return;
    }
    var scope = enrichScope.value || "selection";
    var hasItems = Boolean(state && state.items && state.items.length);
    enrichButton.disabled = scope === "selection" && !hasItems;
  }

  function formatDistance(distanceM) {
    return (distanceM / 1000).toFixed(2) + " km";
  }

  function formatElevation(value) {
    if (value === null || value === undefined) {
      return "—";
    }
    return Math.round(value) + " m";
  }

  function renderElevationStats(elevation) {
    if (!counts.elevationGain) {
      return;
    }
    if (!elevation || !elevation.available) {
      counts.elevationGain.textContent = "—";
      counts.elevationLoss.textContent = "—";
      counts.elevationRange.textContent = "No elevation data";
      return;
    }
    counts.elevationGain.textContent = formatElevation(elevation.gain_m);
    counts.elevationLoss.textContent = formatElevation(elevation.loss_m);
    var range =
      elevation.min_m === null || elevation.max_m === null
        ? "—"
        : formatElevation(elevation.min_m) + " – " + formatElevation(elevation.max_m);
    counts.elevationRange.textContent = range;
  }

  function refreshElevation(items) {
    if (!counts.elevationGain) {
      return;
    }
    var key = (items || [])
      .map(itemKey)
      .sort()
      .join(",");
    if (key === lastElevationKey) {
      return;
    }
    lastElevationKey = key;
    if (!items.length) {
      renderElevationStats(null);
      return;
    }
    requestJson("/api/selection/resolve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: items, include_geometry: true }),
    })
      .then(function (data) {
        renderElevationStats(data.summary && data.summary.elevation);
      })
      .catch(function () {
        // Elevation is a best-effort enhancement; keep the counts usable.
        renderElevationStats(null);
      });
  }

  function clearProfile() {
    profileRequestToken += 1;
    if (profileContainer) {
      profileContainer.replaceChildren();
    }
    if (profileHint) {
      profileHint.textContent = "Focus a track or route to view its elevation profile.";
    }
  }

  function renderProfile(payload) {
    lastProfilePayload = payload;
    if (!profileContainer) {
      return;
    }
    profileContainer.replaceChildren();
    var segments = payload.segments || [];
    var hasElevation = payload.elevation && payload.elevation.available;
    if (!hasElevation || !segments.length) {
      var empty = document.createElement("p");
      empty.className = "profile-empty muted";
      empty.textContent = "No elevation data for this artifact.";
      profileContainer.appendChild(empty);
      return;
    }
    var svg = buildProfileSvg(segments);
    if (svg) {
      profileContainer.appendChild(svg);
    } else {
      var empty = document.createElement("p");
      empty.className = "profile-empty muted";
      empty.textContent = "Elevation data is insufficient to draw a profile.";
      profileContainer.appendChild(empty);
    }
  }

  function locateProfilePoint(svg, event) {
    if (!mapLoaded || !svg._profilePoints || !svg._profilePoints.length) {
      return;
    }
    var meta = svg._profileMeta;
    var rect = svg.getBoundingClientRect();
    if (!rect.width) {
      return;
    }
    var x = ((event.clientX - rect.left) / rect.width) * svg._profileWidth;
    var distance = ((x - meta.left) / meta.plotWidth) * meta.maxDistance;
    var best = null;
    var bestDelta = Infinity;
    svg._profilePoints.forEach(function (sample) {
      var delta = Math.abs(sample.distance - distance);
      if (delta < bestDelta) {
        bestDelta = delta;
        best = sample;
      }
    });
    if (!best || best.lat === null || best.lon === null) {
      return;
    }
    if (profileMarker) {
      profileMarker.remove();
    }
    profileMarker = new maplibregl.Marker({ color: "#254c9b" })
      .setLngLat([best.lon, best.lat])
      .addTo(map);
    map.flyTo({ center: [best.lon, best.lat], zoom: Math.max(map.getZoom(), 12) });
  }

  function svgElement(namespace, name, attributes) {
    var element = document.createElementNS(namespace, name);
    Object.keys(attributes || {}).forEach(function (key) {
      element.setAttribute(key, attributes[key]);
    });
    return element;
  }

  function buildProfileSvg(segments) {
    var namespace = "http://www.w3.org/2000/svg";
    var width = Math.max(320, profileContainer ? profileContainer.clientWidth : 320);
    var height = 150;
    // Margins leave room for the elevation (Y) and distance (X) axis labels.
    var margin = { top: 12, right: 14, bottom: 24, left: 48 };
    var plotWidth = width - margin.left - margin.right;
    var plotHeight = height - margin.top - margin.bottom;
    var points = [];
    segments.forEach(function (segment) {
      (segment.samples || []).forEach(function (sample) {
        if (sample.elevation !== null && sample.elevation !== undefined) {
          points.push(sample);
        }
      });
    });
    if (points.length < 2) {
      return null;
    }
    var maxDistance = 0;
    var minElevation = Infinity;
    var maxElevation = -Infinity;
    points.forEach(function (sample) {
      maxDistance = Math.max(maxDistance, sample.distance);
      minElevation = Math.min(minElevation, sample.elevation);
      maxElevation = Math.max(maxElevation, sample.elevation);
    });
    if (maxDistance <= 0 || maxElevation === minElevation) {
      return null;
    }
    var svg = svgElement(namespace, "svg", {
      viewBox: "0 0 " + width + " " + height,
      preserveAspectRatio: "none",
      role: "img",
      "aria-label": "Elevation profile; elevation on the Y axis, distance on the X axis. Click to locate on the map.",
      class: "profile-svg",
    });

    function xFor(distance) {
      return margin.left + (distance / maxDistance) * plotWidth;
    }
    function yFor(elevation) {
      return (
        margin.top +
        plotHeight -
        ((elevation - minElevation) / (maxElevation - minElevation)) * plotHeight
      );
    }

    // Horizontal grid lines with elevation labels (Y axis).
    var yDivisions = 4;
    for (var yi = 0; yi <= yDivisions; yi += 1) {
      var elevation = minElevation + ((maxElevation - minElevation) * yi) / yDivisions;
      var y = yFor(elevation);
      svg.appendChild(
        svgElement(namespace, "line", {
          x1: margin.left,
          y1: y,
          x2: margin.left + plotWidth,
          y2: y,
          stroke: "#e2e2e2",
          "stroke-width": "1",
          "vector-effect": "non-scaling-stroke",
        })
      );
      var yLabel = svgElement(namespace, "text", {
        x: margin.left - 6,
        y: y + 3,
        "text-anchor": "end",
        class: "profile-axis-label",
      });
      yLabel.textContent = Math.round(elevation) + "";
      svg.appendChild(yLabel);
    }

    // Vertical grid lines with distance labels (X axis, kilometres).
    var xDivisions = 5;
    for (var xi = 0; xi <= xDivisions; xi += 1) {
      var distance = (maxDistance * xi) / xDivisions;
      var x = xFor(distance);
      svg.appendChild(
        svgElement(namespace, "line", {
          x1: x,
          y1: margin.top,
          x2: x,
          y2: margin.top + plotHeight,
          stroke: "#eeeeee",
          "stroke-width": "1",
          "vector-effect": "non-scaling-stroke",
        })
      );
      var xLabel = svgElement(namespace, "text", {
        x: x,
        y: margin.top + plotHeight + 14,
        "text-anchor": "middle",
        class: "profile-axis-label",
      });
      xLabel.textContent = (distance / 1000).toFixed(1) + "";
      svg.appendChild(xLabel);
    }

    // Axis captions.
    var yCaption = svgElement(namespace, "text", {
      x: margin.left - 6,
      y: margin.top - 2,
      "text-anchor": "end",
      class: "profile-axis-caption",
    });
    yCaption.textContent = "m";
    svg.appendChild(yCaption);
    var xCaption = svgElement(namespace, "text", {
      x: margin.left + plotWidth,
      y: height - 2,
      "text-anchor": "end",
      class: "profile-axis-caption",
    });
    xCaption.textContent = "km";
    svg.appendChild(xCaption);

    // The elevation line itself.
    var pathParts = [];
    var started = false;
    segments.forEach(function (segment) {
      (segment.samples || []).forEach(function (sample) {
        if (sample.elevation === null || sample.elevation === undefined) {
          started = false;
          return;
        }
        var x = xFor(sample.distance);
        var y = yFor(sample.elevation);
        pathParts.push((started ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1));
        started = true;
      });
      // Break the line between segments so gaps are not connected.
      started = false;
    });
    if (pathParts.length < 2) {
      return null;
    }
    var path = svgElement(namespace, "path", {
      d: pathParts.join(" "),
      fill: "none",
      stroke: "#254c9b",
      "stroke-width": "2",
      "vector-effect": "non-scaling-stroke",
    });
    svg.appendChild(path);
    svg._profileWidth = width;
    svg._profilePoints = points;
    svg._profileMeta = { left: margin.left, plotWidth: plotWidth, maxDistance: maxDistance };
    svg.addEventListener("click", function (event) {
      locateProfilePoint(svg, event);
    });
    return svg;
  }

  function loadProfile(focus) {
    if (!profileContainer) {
      return;
    }
    if (!focus || (focus.kind !== "track" && focus.kind !== "route")) {
      clearProfile();
      return;
    }
    var token = (profileRequestToken += 1);
    requestJson("/api/selection/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: [focus] }),
    })
      .then(function (data) {
        if (token === profileRequestToken) {
          renderProfile(data);
        }
      })
      .catch(function () {
        if (token === profileRequestToken) {
          clearProfile();
        }
      });
  }

  function collectPositions(value, positions) {
    if (!Array.isArray(value)) {
      return;
    }
    if (
      value.length >= 2 &&
      typeof value[0] === "number" &&
      typeof value[1] === "number"
    ) {
      positions.push(value);
      return;
    }
    value.forEach(function (part) {
      collectPositions(part, positions);
    });
  }

  function boundsOf(features) {
    var positions = [];
    (features || []).forEach(function (feature) {
      if (feature.geometry) {
        collectPositions(feature.geometry.coordinates, positions);
      }
    });
    if (!positions.length) {
      return null;
    }
    var minLon = Infinity;
    var minLat = Infinity;
    var maxLon = -Infinity;
    var maxLat = -Infinity;
    positions.forEach(function (position) {
      minLon = Math.min(minLon, position[0]);
      maxLon = Math.max(maxLon, position[0]);
      minLat = Math.min(minLat, position[1]);
      maxLat = Math.max(maxLat, position[1]);
    });
    return [
      [minLon, minLat],
      [maxLon, maxLat],
    ];
  }

  function selectedFeatures(items) {
    var features = [];
    (items || []).forEach(function (item) {
      var feature = featureByKey[itemKey(item)];
      if (feature) {
        features.push(feature);
      }
    });
    return features;
  }

  function updateCounts(items) {
    var summary = { track: 0, route: 0, waypoint: 0, total: 0, distance_m: 0 };
    (items || []).forEach(function (item) {
      if (item.kind in summary) {
        summary[item.kind] += 1;
        summary.total += 1;
      }
      var feature = featureByKey[itemKey(item)];
      if (feature && (item.kind === "track" || item.kind === "route")) {
        summary.distance_m += Number(feature.properties.distance_m) || 0;
      }
    });
    ["track", "route", "waypoint", "total"].forEach(function (key) {
      if (counts[key]) {
        counts[key].textContent = summary[key];
      }
    });
    if (counts.distance) {
      counts.distance.textContent = formatDistance(summary.distance_m);
    }
  }

  function renderRegions(previewRing) {
    var source = mapLoaded && map.getSource("draw");
    if (!source) {
      return;
    }
    var features = regionShapes.slice();
    if (previewRing) {
      features.push({
        type: "Feature",
        geometry: { type: "Polygon", coordinates: [previewRing] },
        properties: { preview: true },
      });
    }
    source.setData({ type: "FeatureCollection", features: features });
  }

  function rectangleFeature(bbox, name, regionId) {
    var minLat = bbox[0];
    var minLon = bbox[1];
    var maxLat = bbox[2];
    var maxLon = bbox[3];
    return {
      type: "Feature",
      geometry: {
        type: "Polygon",
        coordinates: [[
          [minLon, minLat],
          [maxLon, minLat],
          [maxLon, maxLat],
          [minLon, maxLat],
          [minLon, minLat],
        ]],
      },
      properties: {
        name: name || "",
        saved_region_id: regionId || null,
        is_current: false,
      },
    };
  }

  function renderSelection(state) {
    state = state || selection.get();
    updateCounts(state.items);
    refreshElevation(state.items);
    if (exportButton) {
      exportButton.disabled = state.items.length === 0;
    }
    updateEnrichButton(state);
    if (!mapLoaded) {
      if (state.focus) {
        showDetails(featureByKey[itemKey(state.focus)]);
      }
      loadProfile(state.focus);
      return;
    }

    map.getSource("selection").setData({
      type: "FeatureCollection",
      features: selectedFeatures(state.items),
    });
    var focused = state.focus ? featureByKey[itemKey(state.focus)] : null;
    map.getSource("focus").setData({
      type: "FeatureCollection",
      features: focused ? [focused] : [],
    });
    showDetails(focused);
    loadProfile(state.focus);
  }

  function showDetails(feature) {
    if (!details) {
      return;
    }
    if (!feature) {
      details.textContent = "No artifact focused.";
      return;
    }
    var props = feature.properties || {};
    var lines = [(props.name || "(unnamed)"), (props.kind || "artifact")];
    if (props.distance_m !== undefined && props.distance_m !== null) {
      lines.push("Distance: " + formatDistance(Number(props.distance_m) || 0));
    }
    if (props.point_count) {
      lines.push("Points: " + props.point_count);
    }
    details.textContent = lines.join("\n");
  }

  function setMode(nextMode) {
    mode = nextMode === mode ? null : nextMode;
    rectangleStart = null;
    rectangleRing = null;
    if (mode === "rectangle") {
      map.getCanvas().style.cursor = "crosshair";
      setHint("Click and drag to add all artifacts intersecting the rectangle.");
    } else {
      map.getCanvas().style.cursor = "";
      setHint("Draw a rectangle to add artifacts; click a feature to select only it.");
      renderRegions();
    }
    document.querySelectorAll("[data-draw]").forEach(function (button) {
      button.classList.toggle(
        "active",
        button.getAttribute("data-draw") === mode
      );
    });
  }

  function requestJson(url, options) {
    return fetch(url, options).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok) {
          throw new Error(data.error || "Request failed (" + response.status + ").");
        }
        return data;
      });
    });
  }

  function applyRegion(payload) {
    requestJson("/api/region", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (data) {
        var features = (data.features && data.features.features) || [];
        var items = features.map(function (feature) {
          return {
            kind: feature.properties.kind,
            id: Number(feature.properties.id),
          };
        });
        selection.add(items);
        setHint(
          "Added " + items.length + " artifact(s). " +
            selection.get().items.length + " selected in total."
        );
      })
      .catch(function (error) {
        setHint("Region selection failed: " + error.message);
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
    var lats = ring.map(function (coordinate) { return coordinate[1]; });
    var lons = ring.map(function (coordinate) { return coordinate[0]; });
    var bbox = [
      Math.min.apply(null, lats),
      Math.min.apply(null, lons),
      Math.max.apply(null, lats),
      Math.max.apply(null, lons),
    ];
    if (bbox[0] >= bbox[2] || bbox[1] >= bbox[3]) {
      setHint("The rectangle is too small. Drag across a larger area.");
      return;
    }
    currentBBox = bbox;
    regionShapes.forEach(function (shape) {
      shape.properties.is_current = false;
    });
    var shape = rectangleFeature(bbox);
    shape.properties.is_current = true;
    regionShapes.push(shape);
    renderRegions();
    updateRegionControls();
    applyRegion({ bbox: bbox });
  }

  function clearSelection() {
    setMode(null);
    currentBBox = null;
    regionShapes = [];
    renderRegions();
    selection.clear();
    if (regionSelect) {
      regionSelect.value = "";
    }
    updateRegionControls();
    setHint("Selection cleared. Saved regions are unchanged.");
    setExportHint("Select artifacts from the map or Library.");
    if (exportResults) {
      exportResults.replaceChildren();
    }
  }

  function updateRegionControls() {
    var hasCurrent = currentBBox !== null;
    var hasSaved = Boolean(regionSelect && regionSelect.value);
    if (regionButtons.save) {
      regionButtons.save.disabled = !hasCurrent;
    }
    ["apply", "rename", "delete"].forEach(function (action) {
      if (regionButtons[action]) {
        regionButtons[action].disabled = !hasSaved;
      }
    });
  }

  function loadSavedRegions(selectedId) {
    return requestJson("/api/regions")
      .then(function (data) {
        if (!regionSelect) {
          return;
        }
        var previousId =
          selectedId === undefined ? regionSelect.value : String(selectedId || "");
        regionSelect.replaceChildren(new Option("Saved regions", ""));
        data.regions.forEach(function (region) {
          regionSelect.add(new Option(region.name, String(region.id)));
        });
        regionSelect.value = previousId;
        updateRegionControls();
      })
      .catch(function (error) {
        setHint("Could not load saved regions: " + error.message);
      });
  }

  function selectedRegionId() {
    return regionSelect && regionSelect.value ? regionSelect.value : null;
  }

  function applySavedRegion() {
    var regionId = selectedRegionId();
    if (!regionId) {
      return;
    }
    requestJson("/api/regions/" + encodeURIComponent(regionId) + "/selection", {
      method: "POST",
    })
      .then(function (data) {
        var region = data.region;
        var bbox = [
          region.min_lat,
          region.min_lon,
          region.max_lat,
          region.max_lon,
        ];
        currentBBox = bbox;
        regionShapes.forEach(function (shape) {
          shape.properties.is_current = false;
        });
        regionShapes = regionShapes.filter(function (shape) {
          return shape.properties.saved_region_id !== region.id;
        });
        var shape = rectangleFeature(bbox, region.name, region.id);
        shape.properties.is_current = true;
        regionShapes.push(shape);
        renderRegions();
        selection.add(data.items);
        setHint(
          "Added " + data.counts.total + " artifact(s) from “" + region.name +
            "”. " + selection.get().items.length + " selected in total."
        );
        updateRegionControls();
      })
      .catch(function (error) {
        setHint("Could not apply saved region: " + error.message);
      });
  }

  function saveCurrentRegion() {
    if (!currentBBox) {
      return;
    }
    var bbox = currentBBox.slice();
    var name = window.prompt("Name this rectangle:");
    if (name === null) {
      return;
    }
    requestJson("/api/regions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name, bbox: bbox }),
    })
      .then(function (data) {
        var region = data.region;
        regionShapes = regionShapes.filter(function (shape) {
        return !shape.properties.is_current;
        });
      var shape = rectangleFeature(bbox, region.name, region.id);
      shape.properties.is_current = true;
      regionShapes.push(shape);
        renderRegions();
        return loadSavedRegions(region.id).then(function () {
          setHint("Saved rectangle “" + region.name + "”.");
        });
      })
      .catch(function (error) {
        setHint("Could not save rectangle: " + error.message);
      });
  }

  function renameSavedRegion() {
    var regionId = selectedRegionId();
    if (!regionId) {
      return;
    }
    var currentName = regionSelect.selectedOptions[0].text;
    var name = window.prompt("Rename saved region:", currentName);
    if (name === null) {
      return;
    }
    requestJson("/api/regions/" + encodeURIComponent(regionId), {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name }),
    })
      .then(function (data) {
        regionShapes = regionShapes.map(function (shape) {
          if (shape.properties.saved_region_id === data.region.id) {
            shape.properties.name = data.region.name;
          }
          return shape;
        });
        renderRegions();
        return loadSavedRegions(data.region.id);
      })
      .then(function () {
        setHint("Saved region renamed.");
      })
      .catch(function (error) {
        setHint("Could not rename saved region: " + error.message);
      });
  }

  function deleteSavedRegion() {
    var regionId = selectedRegionId();
    if (!regionId) {
      return;
    }
    var name = regionSelect.selectedOptions[0].text;
    if (!window.confirm("Delete saved region “" + name + "”?")) {
      return;
    }
    requestJson("/api/regions/" + encodeURIComponent(regionId), {
      method: "DELETE",
    })
      .then(function () {
        var removedCurrentRegion = regionShapes.some(function (shape) {
          return (
            shape.properties.saved_region_id === Number(regionId) &&
            shape.properties.is_current
          );
        });
        regionShapes = regionShapes.filter(function (shape) {
          return shape.properties.saved_region_id !== Number(regionId);
        });
        if (removedCurrentRegion) {
          currentBBox = null;
        }
        renderRegions();
        return loadSavedRegions("");
      })
      .then(function () {
        updateRegionControls();
        setHint("Saved region deleted. Current selection is unchanged.");
      })
      .catch(function (error) {
        setHint("Could not delete saved region: " + error.message);
      });
  }

  function installRegionControls() {
    document.querySelectorAll("[data-draw]").forEach(function (button) {
      button.addEventListener("click", function () {
        var action = button.getAttribute("data-draw");
        if (action === "clear") {
          clearSelection();
        } else {
          setMode("rectangle");
        }
      });
    });
    if (regionSelect) {
      regionSelect.addEventListener("change", updateRegionControls);
    }
    if (regionButtons.apply) {
      regionButtons.apply.addEventListener("click", applySavedRegion);
    }
    if (regionButtons.save) {
      regionButtons.save.addEventListener("click", saveCurrentRegion);
    }
    if (regionButtons.rename) {
      regionButtons.rename.addEventListener("click", renameSavedRegion);
    }
    if (regionButtons.delete) {
      regionButtons.delete.addEventListener("click", deleteSavedRegion);
    }
  }

  function renderExport(result) {
    if (!exportResults) {
      return;
    }
    if (result.error) {
      var error = document.createElement("p");
      error.className = "error";
      error.textContent = result.error;
      exportResults.replaceChildren(error);
      return;
    }
    var parts = [];
    var summary = document.createElement("p");
    summary.className = "muted";
    summary.textContent =
      result.counts.total + " artifact(s), " +
      result.skipped_duplicates + " duplicate(s) skipped.";
    parts.push(summary);
    if (result.files.length) {
      var list = document.createElement("ul");
      list.className = "download-list";
      result.files.forEach(function (file) {
        var item = document.createElement("li");
        var link = document.createElement("a");
        link.href = file.url;
        link.download = "";
        link.textContent = file.name;
        item.appendChild(link);
        item.appendChild(document.createTextNode(" (" + file.size + " bytes)"));
        list.appendChild(item);
      });
      parts.push(list);
    } else {
      var empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "Nothing to export for this selection.";
      parts.push(empty);
    }
    exportResults.replaceChildren.apply(exportResults, parts);
  }

  function submitExport(event) {
    event.preventDefault();
    var state = selection.get();
    if (!state.items.length) {
      setExportHint("Select at least one artifact first.");
      return;
    }
    var elements = exportForm.elements;
    var body = {
      items: state.items,
      mode: elements.mode.value,
      tolerance: parseFloat(elements.tolerance.value) || 0,
      skip_duplicates: elements.skip_duplicates.checked,
      name: elements.name.value || "export",
    };
    setExportHint("Exporting selection...");
    requestJson("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (data) {
        setExportHint("Export complete.");
        renderExport(data);
      })
      .catch(function (error) {
        setExportHint("Export failed: " + error.message);
      });
  }

  function installExportControls() {
    if (exportForm) {
      exportForm.addEventListener("submit", submitExport);
    }
  }

  function refreshElevationNow() {
    lastElevationKey = null;
    var state = selection.get();
    refreshElevation(state.items);
    loadProfile(state.focus);
  }

  function submitEnrichElevation() {
    if (!enrichScope) {
      return;
    }
    var scope = enrichScope.value || "selection";
    var state = selection.get();
    if (scope === "selection" && !state.items.length) {
      setEnrichHint("Select at least one artifact first.");
      return;
    }
    var body = { scope: scope, items: scope === "selection" ? state.items : [] };
    if (enrichButton) {
      enrichButton.disabled = true;
    }
    setEnrichHint("Fetching missing elevation…");
    requestJson("/api/elevation/enrich", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (data) {
        if (data.available === false) {
          setEnrichHint(data.error || "Elevation data source is unavailable.");
          return;
        }
        var result = data.result || {};
        setEnrichHint(
          "Filled elevation for " + (result.artifacts_filled || 0) +
            " artifact(s) (" + (result.points_filled || 0) + " point(s))."
        );
        refreshElevationNow();
      })
      .catch(function (error) {
        setEnrichHint("Elevation fetch failed: " + error.message);
      })
      .then(function () {
        updateEnrichButton(selection.get());
      });
  }

  function installElevationControls() {
    if (enrichScope) {
      enrichScope.addEventListener("change", function () {
        updateEnrichButton(selection.get());
      });
    }
    if (enrichButton) {
      enrichButton.addEventListener("click", submitEnrichElevation);
    }
  }

  function loadLibrary() {
    return requestJson(
      "/api/map/features?tolerance=" + encodeURIComponent(tolerance)
    ).then(function (collection) {
      libraryFeatures = collection.features || [];
      featureByKey = {};
      libraryFeatures.forEach(function (feature) {
        var props = feature.properties || {};
        featureByKey[props.kind + ":" + props.id] = feature;
      });
      map.getSource("artifacts").setData(collection);
      renderSelection(selection.get());
      var state = selection.get();
      var features = selectedFeatures(state.items);
      if (state.focus && featureByKey[itemKey(state.focus)]) {
        features = [featureByKey[itemKey(state.focus)]];
      }
      var bounds = boundsOf(features.length ? features : libraryFeatures);
      if (bounds) {
        map.fitBounds(bounds, { padding: 48, maxZoom: 14 });
      }
    });
  }

  function installMapSelection() {
    ["tracks-lines", "waypoints-points"].forEach(function (layerId) {
      map.on("click", layerId, function (event) {
        if (mode !== null || !event.features || !event.features.length) {
          return;
        }
        var props = event.features[0].properties || {};
        if (props.kind && props.id) {
          // A map click focuses a single artifact: the previously selected
          // track is deselected. Rectangle selection stays additive.
          selection.only({ kind: props.kind, id: Number(props.id) });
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
      rectangleRing = [
        [start[0], start[1]],
        [end[0], start[1]],
        [end[0], end[1]],
        [start[0], end[1]],
        [start[0], start[1]],
      ];
      renderRegions(rectangleRing);
    });
    map.on("mouseup", function () {
      if (mode !== "rectangle") {
        return;
      }
      map.dragPan.enable();
      finishRectangle();
    });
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
    map.addSource("focus", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });
    map.addSource("draw", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });

    var lineGeometry = [
      "any",
      ["==", ["geometry-type"], "LineString"],
      ["==", ["geometry-type"], "MultiLineString"],
    ];
    map.addLayer({
      id: "tracks-lines",
      type: "line",
      source: "artifacts",
      filter: lineGeometry,
      paint: { "line-color": "#2f7d4f", "line-width": 2.4, "line-opacity": 0.9 },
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
      filter: lineGeometry,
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
      id: "focus-line",
      type: "line",
      source: "focus",
      filter: lineGeometry,
      paint: { "line-color": "#254c9b", "line-width": 4 },
    });
    map.addLayer({
      id: "focus-point",
      type: "circle",
      source: "focus",
      filter: ["==", ["geometry-type"], "Point"],
      paint: {
        "circle-radius": 8,
        "circle-color": "#254c9b",
        "circle-stroke-width": 2,
        "circle-stroke-color": "#f4f7f0",
      },
    });
    map.addLayer({
      id: "draw-fill",
      type: "fill",
      source: "draw",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "fill-color": "#3f7d3f", "fill-opacity": 0.12 },
    });
    map.addLayer({
      id: "draw-outline",
      type: "line",
      source: "draw",
      filter: ["==", ["geometry-type"], "Polygon"],
      paint: { "line-color": "#2f6b34", "line-width": 2, "line-dasharray": [2, 1] },
    });

    mapLoaded = true;
    installRegionControls();
    installMapSelection();
    installExportControls();
    installElevationControls();
    updateEnrichButton(selection.get());
    window.addEventListener("resize", function () {
      if (lastProfilePayload) {
        renderProfile(lastProfilePayload);
      }
    });
    window.addEventListener(selection.changeEvent, function (event) {
      renderSelection(event.detail);
    });
    loadSavedRegions();
    loadLibrary().catch(function (error) {
      if (details) {
        details.textContent = "Could not load map features: " + error.message;
      }
    });
  });
})();

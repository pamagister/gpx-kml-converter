// MapLibre map for the local library: online vector tiles + GeoJSON overlays.
// Tracks/routes render as lines, waypoints as points. Clicking a feature selects
// and highlights it and shows its details. A minimal dark style is used as an
// offline fallback when the online vector style cannot be loaded.
(function () {
  "use strict";

  var container = document.getElementById("map");
  if (!container || typeof maplibregl === "undefined") {
    return;
  }

  var layout = document.querySelector(".map-layout");
  var tolerance = layout ? layout.getAttribute("data-tolerance") : "0.0001";

  var DARK_STYLE = "https://tiles.openfreemap.org/styles/dark";
  var FALLBACK_STYLE = {
    version: 8,
    sources: {},
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#14161a" } },
    ],
  };

  var map = new maplibregl.Map({
    container: container,
    style: DARK_STYLE,
    center: [8.0, 47.0],
    zoom: 3,
    attributionControl: true,
  });

  var usedFallback = false;
  map.on("error", function (event) {
    // If the online style fails before it loads, fall back to a local dark canvas
    // so the overlays remain usable offline.
    if (!usedFallback && !map.isStyleLoaded() && event && event.error) {
      usedFallback = true;
      map.setStyle(FALLBACK_STYLE);
    }
  });

  var details = document.getElementById("feature-details");
  var counts = {
    track: document.querySelector('[data-count="track"]'),
    route: document.querySelector('[data-count="route"]'),
    waypoint: document.querySelector('[data-count="waypoint"]'),
    total: document.querySelector('[data-count="total"]'),
  };

  function setCounts(features) {
    var tally = { track: 0, route: 0, waypoint: 0, total: features.length };
    features.forEach(function (feature) {
      var kind = feature.properties && feature.properties.kind;
      if (kind in tally) {
        tally[kind] += 1;
      }
    });
    Object.keys(counts).forEach(function (key) {
      if (counts[key]) {
        counts[key].textContent = tally[key];
      }
    });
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

  function selectFeature(feature) {
    map.getSource("selection").setData({
      type: "FeatureCollection",
      features: [feature],
    });
    showDetails(feature);
  }

  map.on("load", function () {
    fetch("/api/map/features?tolerance=" + encodeURIComponent(tolerance))
      .then(function (response) {
        return response.json();
      })
      .then(function (collection) {
        var features = collection.features || [];
        setCounts(features);

        map.addSource("artifacts", {
          type: "geojson",
          data: collection,
        });
        map.addSource("selection", {
          type: "geojson",
          data: { type: "FeatureCollection", features: [] },
        });

        map.addLayer({
          id: "tracks-lines",
          type: "line",
          source: "artifacts",
          filter: ["==", ["geometry-type"], "LineString"],
          paint: { "line-color": "#6aa9ff", "line-width": 1.4, "line-opacity": 0.85 },
        });
        map.addLayer({
          id: "waypoints-points",
          type: "circle",
          source: "artifacts",
          filter: ["==", ["geometry-type"], "Point"],
          paint: {
            "circle-radius": 3.5,
            "circle-color": "#f2c66d",
            "circle-stroke-width": 1,
            "circle-stroke-color": "#14161a",
          },
        });
        map.addLayer({
          id: "selection-line",
          type: "line",
          source: "selection",
          filter: ["==", ["geometry-type"], "LineString"],
          paint: { "line-color": "#ff8a8a", "line-width": 3 },
        });
        map.addLayer({
          id: "selection-point",
          type: "circle",
          source: "selection",
          filter: ["==", ["geometry-type"], "Point"],
          paint: {
            "circle-radius": 7,
            "circle-color": "#ff8a8a",
            "circle-stroke-width": 2,
            "circle-stroke-color": "#14161a",
          },
        });

        var bounds = boundsOf(features);
        if (bounds) {
          map.fitBounds(bounds, { padding: 40, maxZoom: 14 });
        }

        ["tracks-lines", "waypoints-points"].forEach(function (layerId) {
          map.on("click", layerId, function (event) {
            if (event.features && event.features.length) {
              selectFeature(event.features[0]);
            }
          });
          map.on("mouseenter", layerId, function () {
            map.getCanvas().style.cursor = "pointer";
          });
          map.on("mouseleave", layerId, function () {
            map.getCanvas().style.cursor = "";
          });
        });
      })
      .catch(function (error) {
        if (details) {
          details.textContent = "Could not load map features: " + error;
        }
      });
  });
})();
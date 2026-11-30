// Shared, tab-scoped selection state for the Library and Map pages.
(function () {
  "use strict";

  var STORAGE_KEY = "gpx-kml-converter.selection.v1";
  var CHANGE_EVENT = "gpx-selection-change";
  var KINDS = { track: true, route: true, waypoint: true };

  function key(item) {
    return item.kind + ":" + item.id;
  }

  function isKind(kind) {
    return Object.prototype.hasOwnProperty.call(KINDS, kind);
  }

  function normalize(value) {
    var seen = {};
    var items = [];
    if (value && Array.isArray(value.items)) {
      value.items.forEach(function (item) {
        if (
          item &&
          isKind(item.kind) &&
          Number.isInteger(Number(item.id)) &&
          Number(item.id) > 0 &&
          !seen[key({ kind: item.kind, id: Number(item.id) })]
        ) {
          var normalized = { kind: item.kind, id: Number(item.id) };
          seen[key(normalized)] = true;
          items.push(normalized);
        }
      });
    }
    var focus = value && value.focus;
    if (
      !focus ||
      !isKind(focus.kind) ||
      !Number.isInteger(Number(focus.id)) ||
      Number(focus.id) <= 0
    ) {
      focus = null;
    } else {
      focus = { kind: focus.kind, id: Number(focus.id) };
    }
    return { items: items, focus: focus };
  }

  function read() {
    try {
      return normalize(JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "{}"));
    } catch (error) {
      console.error("Could not read the current selection; starting with an empty selection.", error);
      return { items: [], focus: null };
    }
  }

  function write(state) {
    var normalized = normalize(state);
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(normalized));
    } catch (error) {
      console.error("Could not persist the current selection for this browser tab.", error);
      throw error;
    }
    window.dispatchEvent(new CustomEvent(CHANGE_EVENT, { detail: normalized }));
    return normalized;
  }

  function add(items) {
    var state = read();
    var seen = {};
    state.items.forEach(function (item) {
      seen[key(item)] = true;
    });
    (items || []).forEach(function (item) {
      var normalized = normalize({ items: [item] }).items[0];
      if (normalized && !seen[key(normalized)]) {
        state.items.push(normalized);
        seen[key(normalized)] = true;
      }
    });
    if (!state.focus && state.items.length) {
      state.focus = state.items[0];
    }
    return write(state);
  }

  function remove(item) {
    return removeMany([item]);
  }

  function removeMany(items) {
    var state = read();
    var targets = {};
    (items || []).forEach(function (item) {
      var normalized = normalize({ items: [item] }).items[0];
      if (normalized) {
        targets[key(normalized)] = true;
      }
    });
    state.items = state.items.filter(function (candidate) {
      return !targets[key(candidate)];
    });
    if (state.focus && targets[key(state.focus)]) {
      state.focus = state.items[0] || null;
    }
    return write(state);
  }

  function toggle(item) {
    var state = read();
    var target = key(item);
    var exists = state.items.some(function (candidate) {
      return key(candidate) === target;
    });
    if (exists) {
      return remove(item);
    }
    state.items.push({ kind: item.kind, id: Number(item.id) });
    state.focus = { kind: item.kind, id: Number(item.id) };
    return write(state);
  }

  function focus(item) {
    var state = read();
    state.focus = item ? { kind: item.kind, id: Number(item.id) } : null;
    return write(state);
  }

  function only(item) {
    var normalized = normalize({ items: [item] }).items[0];
    if (!normalized) {
      return write({ items: [], focus: null });
    }
    return write({ items: [normalized], focus: normalized });
  }

  function clear() {
    return write({ items: [], focus: null });
  }

  window.GpxSelection = {
    changeEvent: CHANGE_EVENT,
    get: read,
    add: add,
    remove: remove,
    removeMany: removeMany,
    toggle: toggle,
    focus: focus,
    only: only,
    clear: clear,
  };
})();

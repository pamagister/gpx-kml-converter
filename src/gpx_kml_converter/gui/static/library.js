// File, folder, and filter selection for the library browser.
(function () {
  "use strict";

  var selection = window.GpxSelection;
  var status = document.querySelector("[data-library-selection-status]");
  var summary = document.querySelector("[data-library-selection-summary]");
  var pageSelectAll = document.querySelector("[data-select-page]");
  var fileItems = {};

  if (!selection || !document.getElementById("file-results")) {
    return;
  }

  function setStatus(message) {
    if (status) {
      status.textContent = message;
    }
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

  function key(item) {
    return item.kind + ":" + item.id;
  }

  function renderSelection(state) {
    var counts = { track: 0, route: 0, waypoint: 0 };
    var selected = {};
    state.items.forEach(function (item) {
      counts[item.kind] += 1;
      selected[key(item)] = true;
    });
    if (summary) {
      var total = state.items.length;
      summary.textContent = total
        ? total + " selected: " + counts.track + " tracks, " +
            counts.route + " routes, " + counts.waypoint + " waypoints."
        : "No artifacts selected.";
    }

    document.querySelectorAll("[data-file-select]").forEach(function (checkbox) {
      var items = fileItems[checkbox.value] || [];
      var selectedCount = items.filter(function (item) {
        return selected[key(item)];
      }).length;
      checkbox.checked = items.length > 0 && selectedCount === items.length;
      checkbox.indeterminate = selectedCount > 0 && selectedCount < items.length;
      var row = checkbox.closest("tr");
      if (row) {
        row.classList.toggle("is-selected", checkbox.checked);
        row.classList.toggle("is-partially-selected", checkbox.indeterminate);
      }
    });

    if (pageSelectAll) {
      var enabled = Array.from(
        document.querySelectorAll("[data-file-select]")
      ).filter(function (checkbox) {
        return !checkbox.disabled;
      });
      var checked = enabled.filter(function (checkbox) {
        return checkbox.checked;
      }).length;
      pageSelectAll.checked = enabled.length > 0 && checked === enabled.length;
      pageSelectAll.indeterminate = checked > 0 && checked < enabled.length;
    }
  }

  function refreshVisibleFiles() {
    var checkboxes = Array.from(document.querySelectorAll("[data-file-select]"));
    var fileIds = checkboxes.map(function (checkbox) {
      return Number(checkbox.value);
    });
    if (!fileIds.length) {
      fileItems = {};
      renderSelection(selection.get());
      return Promise.resolve();
    }
    return requestJson("/api/selection/files", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_ids: fileIds }),
    })
      .then(function (data) {
        fileItems = data.file_items || {};
        renderSelection(selection.get());
      })
      .catch(function (error) {
        setStatus("Could not check the visible files: " + error.message);
      });
  }

  function addItems(items, message) {
    selection.add(items);
    setStatus(message);
  }

  function selectFile(checkbox) {
    var fileId = Number(checkbox.value);
    requestJson("/api/selection/files", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_ids: [fileId] }),
    })
      .then(function (data) {
        var items = data.file_items[String(fileId)] || [];
        fileItems[String(fileId)] = items;
        if (!items.length) {
          checkbox.checked = false;
          setStatus("This file has no indexed artifacts to select.");
          return;
        }
        if (checkbox.checked) {
          addItems(items, "Added all artifacts from this file.");
        } else {
          selection.removeMany(items);
          setStatus("Removed all artifacts from this file.");
        }
      })
      .catch(function (error) {
        renderSelection(selection.get());
        setStatus("Could not update file selection: " + error.message);
      });
  }

  function selectFolder(button) {
    requestJson("/api/selection/folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_root_id: Number(button.getAttribute("data-source-root-id")),
        relative_path: button.getAttribute("data-folder-path") || "",
      }),
    })
      .then(function (data) {
        addItems(
          data.items,
          "Added " + data.summary.total + " artifact(s) from this folder."
        );
      })
      .catch(function (error) {
        setStatus("Could not select this folder: " + error.message);
      });
  }

  function toggleArchive(button) {
    var fileId = button.getAttribute("data-file-id");
    var container = document.querySelector(
      '[data-archive-members="' + fileId + '"]'
    );
    if (!container) {
      return;
    }
    var willShow = container.hidden;
    container.hidden = !willShow;
    button.setAttribute("aria-expanded", willShow ? "true" : "false");
    if (!willShow || container.dataset.loaded === "true") {
      return;
    }
    container.dataset.loaded = "true";
    container.textContent = "Loading…";
    requestJson("/api/files/" + encodeURIComponent(fileId) + "/archive")
      .then(function (data) {
        container.replaceChildren();
        if (!data.is_archive || !data.members.length) {
          var empty = document.createElement("span");
          empty.className = "muted";
          empty.textContent = "No GPX/KML members found.";
          container.appendChild(empty);
          return;
        }
        var list = document.createElement("ul");
        list.className = "archive-member-list";
        data.members.forEach(function (member) {
          var item = document.createElement("li");
          item.textContent = member.name;
          list.appendChild(item);
        });
        container.appendChild(list);
      })
      .catch(function (error) {
        container.textContent = "Could not load contents: " + error.message;
      });
  }

  function selectMatchingFiles() {
    var form = document.querySelector("#file-results")
      ? document.querySelector(".panel form.toolbar")
      : null;
    if (!form) {
      return;
    }
    var values = new FormData(form);
    requestJson("/api/selection/filter", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: values.get("q") || "",
        parse_status: values.get("parse_status") || "",
        ext: values.get("ext") || "",
      }),
    })
      .then(function (data) {
        addItems(
          data.items,
          "Added " + data.summary.total + " artifact(s) from all matching files."
        );
      })
      .catch(function (error) {
        setStatus("Could not select matching files: " + error.message);
      });
  }

  function selectPage(want) {
    var checkboxes = Array.from(document.querySelectorAll("[data-file-select]"));
    var fileIds = checkboxes.map(function (checkbox) {
      return Number(checkbox.value);
    });
    if (!fileIds.length) {
      return;
    }
    requestJson("/api/selection/files", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_ids: fileIds }),
    })
      .then(function (data) {
        var byId = data.file_items || {};
        var items = [];
        var removable = [];
        checkboxes.forEach(function (checkbox) {
          if (checkbox.disabled) {
            return;
          }
          var boxItems = byId[String(checkbox.value)] || [];
          checkbox.checked = want && boxItems.length > 0;
          if (want) {
            items = items.concat(boxItems);
          } else {
            removable = removable.concat(boxItems);
          }
        });
        if (want) {
          addItems(items, "Added all artifacts on this page.");
        } else {
          selection.removeMany(removable);
          setStatus("Removed all artifacts on this page.");
        }
        renderSelection(selection.get());
      })
      .catch(function (error) {
        renderSelection(selection.get());
        setStatus("Could not update the page selection: " + error.message);
      });
  }

  document.addEventListener("change", function (event) {
    if (event.target.matches("[data-select-page]")) {
      selectPage(event.target.checked);
      return;
    }
    if (event.target.matches("[data-file-select]")) {
      selectFile(event.target);
    }
  });

  document.addEventListener("click", function (event) {
    var folderButton = event.target.closest("[data-select-folder]");
    if (folderButton) {
      selectFolder(folderButton);
    }
    if (event.target.closest("[data-select-matching]")) {
      selectMatchingFiles();
    }
    var archiveToggle = event.target.closest("[data-archive-toggle]");
    if (archiveToggle) {
      toggleArchive(archiveToggle);
    }
    if (event.target.closest("[data-clear-selection]")) {
      selection.clear();
      setStatus("Selection cleared.");
    }
  });

  document.body.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "file-results") {
      refreshVisibleFiles();
    }
  });

  window.addEventListener(selection.changeEvent, function (event) {
    renderSelection(event.detail);
  });

  renderSelection(selection.get());
  refreshVisibleFiles();
})();

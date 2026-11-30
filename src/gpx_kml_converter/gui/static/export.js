// Export form wiring, shared by the Library and Map pages.
// The form lives in a right-hand tool sidebar on both pages; selection state is
// shared through window.GpxSelection so exporting works from either page.
(function () {
  "use strict";

  var selection = window.GpxSelection;
  var form = document.getElementById("export-form");
  if (!form || !selection) {
    return;
  }

  var hint = document.querySelector("[data-export-hint]");
  var results = document.querySelector("[data-export-results]");
  var button = document.querySelector("[data-export-submit]");
  var dialog = document.getElementById("export-dialog");
  var openButton = document.querySelector("[data-open-export]");
  var closeButton = document.querySelector("[data-close-export]");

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

  function setHint(text) {
    if (hint) {
      hint.textContent = text;
    }
  }

  function renderExport(result) {
    if (!results) {
      return;
    }
    if (result.error) {
      var error = document.createElement("p");
      error.className = "error";
      error.textContent = result.error;
      results.replaceChildren(error);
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
    results.replaceChildren.apply(results, parts);
  }

  function submitExport(event) {
    event.preventDefault();
    var state = selection.get();
    if (!state.items.length) {
      setHint("Select at least one artifact first.");
      return;
    }
    var elements = form.elements;
    var body = {
      items: state.items,
      mode: elements.mode.value,
      tolerance: parseFloat(elements.tolerance.value) || 0,
      skip_duplicates: elements.skip_duplicates.checked,
      name: elements.name.value || "export",
    };
    setHint("Exporting selection...");
    requestJson("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (data) {
        setHint("Export complete.");
        renderExport(data);
      })
      .catch(function (error) {
        setHint("Export failed: " + error.message);
      });
  }

  function updateButton(state) {
    if (button) {
      button.disabled = !state.items.length;
    }
  }

  form.addEventListener("submit", submitExport);

  if (openButton && dialog) {
    openButton.addEventListener("click", function () {
      if (typeof dialog.showModal === "function") {
        dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
    });
  }
  if (closeButton && dialog) {
    closeButton.addEventListener("click", function () {
      dialog.close();
    });
  }

  window.addEventListener(selection.changeEvent, function (event) {
    updateButton(event.detail);
    if (!event.detail.items.length) {
      setHint("Select artifacts from the map or Library.");
      if (results) {
        results.replaceChildren();
      }
    }
  });

  updateButton(selection.get());
})();
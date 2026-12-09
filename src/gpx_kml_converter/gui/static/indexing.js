// Poll the background indexing job while the settings page waits for it.
//
// Index/reindex POSTs return immediately and redirect here with
// ?indexing=1. This script polls /api/settings/index-status, shows the
// "Indexing…" line, disables the index buttons while a job runs, and on
// completion reloads to the existing ?indexed=N / ?reindexed=N notice.
// Job errors are shown in the status line instead of reloading in a loop.
(function () {
  "use strict";

  function init() {
    var statusEl = document.querySelector("[data-index-status]");
    if (!statusEl) {
      return;
    }
    var buttons = document.querySelectorAll("[data-index-action]");
    var requested = new URLSearchParams(window.location.search).has("indexing");

    function setRunning(running) {
      statusEl.hidden = !running;
      buttons.forEach(function (button) {
        button.disabled = running;
      });
    }

    function finish(payload) {
      setRunning(false);
      if (payload.error) {
        statusEl.hidden = false;
        statusEl.textContent = "Indexing failed: " + payload.error;
        return;
      }
      var target =
        payload.mode === "reindex"
          ? "/settings?reindexed=" + payload.files_indexed
          : "/settings?indexed=" + payload.files_indexed;
      window.location.assign(target);
    }

    function poll() {
      fetch("/api/settings/index-status", { headers: { Accept: "application/json" } })
        .then(function (response) {
          return response.json();
        })
        .then(function (payload) {
          if (payload.running) {
            setRunning(true);
            statusEl.textContent = "Indexing…";
            window.setTimeout(poll, 1000);
          } else if (requested) {
            finish(payload);
          } else {
            setRunning(false);
          }
        })
        .catch(function () {
          window.setTimeout(poll, 2000);
        });
    }

    poll();
  }

  document.addEventListener("DOMContentLoaded", init);
})();

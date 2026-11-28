// Stop the local server and close the page.
// The /shutdown endpoint only works when the CLI started uvicorn.
(function () {
  "use strict";

  var button = document.querySelector("[data-shutdown]");
  if (!button) {
    return;
  }

  button.addEventListener("click", function () {
    if (!window.confirm("Stop the server and close this page?")) {
      return;
    }
    fetch("/shutdown", { method: "POST" })
      .then(function (response) {
        return response.json();
      })
      .then(function (data) {
        if (data.stopping) {
          var state = document.querySelector("[data-save-state]");
          if (state) {
            state.textContent = "Stopping server...";
          }
          setTimeout(function () {
            window.close();
          }, 800);
        } else {
          window.alert(data.message || "The server cannot be stopped from here.");
        }
      })
      .catch(function () {
        window.alert("Could not reach the server to stop it.");
      });
  });
})();
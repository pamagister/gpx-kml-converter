// Ask for confirmation before activating any element marked with data-confirm.
// Works for submit buttons (e.g. destructive Settings actions) and links.
(function () {
  "use strict";

  document.addEventListener(
    "click",
    function (event) {
      var trigger = event.target.closest("[data-confirm]");
      if (!trigger) {
        return;
      }
      var message = trigger.getAttribute("data-confirm");
      if (!message || window.confirm(message)) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
    },
    true
  );
})();
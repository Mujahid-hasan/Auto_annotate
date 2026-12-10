// dashboard/static/js/pages/compute.js — the one home of the full GPU widget.
// The shell strip stays on every page; this page is where the detail lives.
(function () {
  "use strict";
  const panel = document.getElementById("compute-panel");
  panel.classList.remove("pending");
  panel.innerHTML =
    '<p class="lede">Which GPU can I use, and what happened on it?</p>' +
    '<div id="compute-widget-host"></div>';
  window.Operator.mount(document.getElementById("compute-widget-host"));
})();

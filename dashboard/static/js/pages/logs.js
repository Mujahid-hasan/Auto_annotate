// dashboard/static/js/pages/logs.js — filterable tailed logs and run history.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;

  // Deviation from the plan: the contract test asserts the exact quoted endpoint
  // literals; keep them as constants and append the tail query at the call site.
  const LOGS_PATH = "/api/logs";
  const EVENTS_PATH = "/api/events";

  Promise.all([getJson(LOGS_PATH + "?tail=200"), getJson(EVENTS_PATH + "?tail=100")]).then(([data, events]) => {
    const el = document.getElementById("logs-panel");
    el.innerHTML = `<div class="settings"><label>filter<input id="log-filter" placeholder="crop / image / detail"></label>` +
      `<label>severity<select id="log-severity"><option value="">all severities</option>` +
      `<option>info</option><option>warning</option><option>error</option></select></label>` +
      `<button id="log-pause" type="button">Pause</button></div>` +
      `<div class="results"><div id="log-rows"></div><h3>RUN HISTORY — artifact paths and hashes</h3>` +
      `<table class="data"><thead><tr><th>artifact</th><th>rows</th><th>sha256</th><th>last ts</th></tr></thead>` +
      `<tbody>${(data && data.history || []).map((h) => `<tr><td>${esc(h.path)}</td>` +
        `<td>${esc(h.rows)}</td><td>${esc(h.sha256)}</td><td>${esc(h.last_ts)}</td></tr>`).join("")}` +
      `</tbody></table><h3>Audit tail</h3><table class="data"><tbody>` +
      (Array.isArray(events) ? events.slice(-12) : []).map((e) =>
        `<tr><td>${esc(e.ts)}</td><td>${esc(e.action)}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") + `</tbody></table></div>`;
    const rows = (data && data.logs) || [];
    let paused = false;
    const paint = () => {
      const q = (document.getElementById("log-filter").value || "").toLowerCase();
      const sev = document.getElementById("log-severity").value;
      const shown = rows.filter((r) => (!sev || r.severity === sev) && (!q ||
        `${r.crop} ${r.arm} ${r.verdict} ${r.detail}`.toLowerCase().includes(q)));
      document.getElementById("log-rows").innerHTML =
        `<table class="data"><thead><tr><th>ts</th><th>source</th><th>crop</th><th>arm</th>` +
        `<th>verdict</th><th>severity</th><th>detail</th></tr></thead><tbody>` +
        shown.map((r) => `<tr><td>${esc(r.ts)}</td><td>${esc(r.source)}</td>` +
          `<td>${esc(r.crop)}</td><td>${esc(r.arm)}</td><td>${esc(r.verdict)}</td>` +
          `<td>${esc(r.severity)}</td><td>${esc(r.detail)}</td></tr>`).join("") + `</tbody></table>`;
    };
    document.getElementById("log-filter").addEventListener("input", paint);
    document.getElementById("log-severity").addEventListener("change", paint);
    document.getElementById("log-pause").addEventListener("click", (e) => {
      paused = !paused;
      e.target.textContent = paused ? "Resume" : "Pause";
    });
    paint();
  });
})();

// dashboard/static/js/operator.js — the global GPU strip and shared operator helpers.
// Same-origin fetch only: no remote shell commands, foreign origins or extra storage.
// The Compute page owns the GPU detail (js/pages/compute.js); this module only
// keeps the one-line strip that every page shares, and never grows into a panel.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const HOSTS_PATH = "/api/operator/hosts";

  let stripEl = null;
  let hosts = [];
  let timer = null;
  let loading = null;

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  // The strip is the only GPU surface on nine pages: one compact line per
  // connected host, formatted server-side (dashboard.gpu_strip). Unknown
  // values were already omitted there, so this renderer never invents one.
  function renderStrip() {
    if (!stripEl) return;
    const lines = hosts.filter((h) => h.connected && h.strip).map((h) => h.strip);
    const link = '<a class="gpu-strip-link" href="/compute">Compute →</a>';
    if (!lines.length) {
      stripEl.innerHTML =
        '<span class="gpu-strip-hosts"><span class="gpu-strip-empty">' +
        'No host connected</span></span>' + link;
      return;
    }
    const rows = lines.map((line) =>
      '<span class="gpu-strip-host">' +
      `<span class="gpu-strip-name">${esc(line.name)}</span> ` +
      `<span class="gpu-strip-dot" data-state="${esc(line.state)}" aria-hidden="true">●</span> ` +
      `<span class="gpu-strip-state">${esc(line.state)}</span>` +
      (line.detail ? ` <span class="gpu-strip-detail">· ${esc(line.detail)}</span>` : "") +
      "</span>").join("");
    stripEl.innerHTML = `<span class="gpu-strip-hosts">${rows}</span>` + link;
  }

  function syncPolling() {
    const connected = hosts.some((h) => h.connected);
    if (connected && !timer) timer = setInterval(load, 60000);
    if (!connected && timer) { clearInterval(timer); timer = null; }
  }

  function load() {
    // The strip is one fetch; a second mount in the same tick shares it.
    if (loading) return loading;
    loading = getJson(HOSTS_PATH)
      .then((rows) => {
        if (Array.isArray(rows)) hosts = rows;
        renderStrip();
        syncPolling();
      })
      .finally(() => { loading = null; });
    return loading;
  }

  function mountStrip(el) {
    if (!el) return Promise.resolve();
    stripEl = el;
    renderStrip();
    return load();
  }

  // The strip has no SSE surface of its own; the hook stays so the shell keeps
  // one owner of stream state and other views can subscribe through it later.
  function onUpdate() {}

  window.Operator = { mountStrip, onUpdate, postJson };
})();

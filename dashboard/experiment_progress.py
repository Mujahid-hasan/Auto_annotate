"""Read-only progress status for the owner-facing experiment preview page.

The seed file is controller-owned: this module only reads and validates it. An
unknown or malformed state degrades to a clear placeholder instead of a 500.
"""

import html
import json
import re
from datetime import datetime
from pathlib import Path

from dashboard import config

STATUSES = ("done", "current", "todo")
PHASE_IDS = tuple(str(i) for i in range(8))
GATE_IDS = tuple(f"G{i}" for i in range(5))
TASK_ID = re.compile(r"^\d+\.\d+$")
PLACEHOLDER_HEADLINE = "Progress status unavailable — seed file missing or malformed"


def seed_path():
    """Resolve at call time so tests and the controller can relocate the seed."""
    return config.DASHBOARD_DIR / "experiment_progress.json"


def placeholder():
    """Same JSON shape as the seed, with an honest message and empty lists."""
    return {"updated_at": None, "headline": PLACEHOLDER_HEADLINE,
            "phases": [], "gates": [], "tasks": []}


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def validate(document):
    """Return a known, well-formed state unchanged; raise ValueError otherwise."""
    if not isinstance(document, dict) or set(document) != {
            "updated_at", "headline", "phases", "gates", "tasks"}:
        raise ValueError("progress keys must be updated_at, headline, phases, gates, tasks")

    updated = _text(document["updated_at"], "updated_at")
    try:
        datetime.fromisoformat(updated.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("updated_at must be an ISO-8601 timestamp")

    _text(document["headline"], "headline")

    phases = document["phases"]
    if not isinstance(phases, list) or len(phases) != len(PHASE_IDS):
        raise ValueError("phases must list all eight phases")
    for index, phase in enumerate(phases):
        if not isinstance(phase, dict) or set(phase) != {"id", "title", "status", "note"}:
            raise ValueError("phase keys must be id, title, status, note")
        if phase["id"] != PHASE_IDS[index]:
            raise ValueError("phase ids must be 0 through 7 in order")
        _text(phase["title"], "phase title")
        _text(phase["note"], "phase note")
        if phase["status"] not in STATUSES:
            raise ValueError("phase status must be done, current or todo")

    gates = document["gates"]
    if not isinstance(gates, list) or len(gates) != len(GATE_IDS):
        raise ValueError("gates must list all five gates")
    for index, gate in enumerate(gates):
        if not isinstance(gate, dict) or set(gate) != {"id", "status", "note"}:
            raise ValueError("gate keys must be id, status, note")
        if gate["id"] != GATE_IDS[index]:
            raise ValueError("gate ids must be G0 through G4 in order")
        _text(gate["note"], "gate note")
        if gate["status"] not in STATUSES:
            raise ValueError("gate status must be done, current or todo")

    tasks = document["tasks"]
    if not isinstance(tasks, list):
        raise ValueError("tasks must be a list")
    seen = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {"id", "title", "status", "note"}:
            raise ValueError("task keys must be id, title, status, note")
        task_id = _text(task["id"], "task id")
        if not TASK_ID.match(task_id) or task_id.split(".")[0] not in PHASE_IDS:
            raise ValueError(f"task id must be <phase>.<n>, got {task_id!r}")
        if task_id in seen:
            raise ValueError(f"duplicate task id {task_id}")
        seen.add(task_id)
        _text(task["title"], "task title")
        _text(task["note"], "task note")
        if task["status"] not in STATUSES:
            raise ValueError("task status must be done, current or todo")

    return document


def load(*, path=None):
    target = Path(path) if path is not None else seed_path()
    try:
        return validate(json.loads(target.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, RecursionError, UnicodeError):
        return placeholder()


def _escape(value):
    return html.escape(str(value), quote=True)


def _row(item, title, gate=False):
    status = _escape(item["status"])
    label = _escape(title if gate else f'{item["id"]} · {item["title"]}')
    name = _escape(f'{item["id"]} · ' if gate else "")
    note = _escape(item["note"])
    return (f'<li class="row" data-status="{status}">'
            f'<span class="pill">{name}{status}</span>'
            f'<span class="label">{label}</span>'
            f'<span class="note">{note}</span></li>')


def render_html(state):
    """A self-contained, status-only page. No charts, metrics or run tables."""
    headline = _escape(state["headline"])
    updated = state["updated_at"]
    stamp = _escape(updated or "unknown")
    notice = ""
    if not state["phases"] and not state["gates"] and not state["tasks"]:
        notice = f'<p class="notice" id="notice">{_escape(state["headline"])}</p>'

    phases = "".join(
        _row(p, p["title"]) for p in state["phases"]
    ) or '<li class="empty">No status recorded yet.</li>'
    gates = "".join(
        _row(g, g["id"], gate=True) for g in state["gates"]
    ) or '<li class="empty">No status recorded yet.</li>'
    tasks = "".join(
        _row(t, t["title"]) for t in state["tasks"]
    ) or '<li class="empty">No tasks recorded yet.</li>'

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EXPERIMENT PROGRESS — Auto-Annotate</title>
<style>
  :root {{ color-scheme: light dark; --ink: #1c2430; --soft: #5d6b7a;
           --line: #d8dee6; --paper: #f6f8fa; --accent: #1d6fb8; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --ink: #e6edf3; --soft: #98a6b4;
           --line: #303a45; --paper: #12171d; --accent: #6fb4f0; }} }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 2rem 1.25rem 3rem; background: var(--paper);
          color: var(--ink); font: 15px/1.5 system-ui, sans-serif; }}
  main {{ max-width: 62rem; margin: 0 auto; }}
  h1 {{ font-size: 1.5rem; margin: 0 0 .25rem; letter-spacing: .04em; }}
  h2 {{ font-size: 1rem; margin: 1.75rem 0 .5rem; letter-spacing: .06em; }}
  .headline {{ margin: .35rem 0; font-size: 1.05rem; font-weight: 600; }}
  .updated {{ color: var(--soft); margin: 0 0 1rem; }}
  .notice {{ color: var(--accent); margin: 0 0 1rem; }}
  .panel {{ background: transparent; }}
  ul, ol {{ list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--line); }}
  .row {{ display: grid; grid-template-columns: 5.5rem 14rem 1fr; gap: .75rem;
          align-items: baseline; padding: .55rem .25rem;
          border-bottom: 1px solid var(--line); }}
  .pill {{ font-size: .75rem; text-transform: uppercase; letter-spacing: .08em;
           color: var(--soft); }}
  .label {{ font-weight: 600; }}
  .note {{ color: var(--soft); }}
  .row[data-status="current"] .pill {{ color: var(--accent); font-weight: 700; }}
  .row[data-status="done"] .pill {{ color: #2f8a55; }}
  .empty {{ color: var(--soft); padding: .75rem .25rem;
            border-bottom: 1px solid var(--line); }}
  @media (max-width: 640px) {{ .row {{ grid-template-columns: 1fr; gap: .1rem; }} }}
</style></head><body>
<main>
  <header>
    <h1>Experiment progress</h1>
    <p class="headline" id="headline">{headline}</p>
    <p class="updated">Last updated: <time id="updated" datetime="{stamp}">{stamp}</time></p>
    {notice}
  </header>
  <section class="panel"><h2>Phases 0–7</h2><ol id="phases">{phases}</ol></section>
  <section class="panel"><h2>Gates G0–G4</h2><ul id="gates">{gates}</ul></section>
  <section class="panel"><h2>Tasks</h2><ol id="tasks">{tasks}</ol></section>
</main>
<script>
(function () {{
  "use strict";
  var url = "/api/experiment/progress";
  var pollMs = 5000;

  function node(tag, cls, text) {{
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== null && text !== undefined) n.textContent = text;
    return n;
  }}

  function fill(id, items, isGate) {{
    var host = document.getElementById(id);
    if (!host) return;
    host.textContent = "";
    if (!items || !items.length) {{
      host.appendChild(node("li", "empty", "No status recorded yet."));
      return;
    }}
    items.forEach(function (item) {{
      var li = node("li", "row");
      li.setAttribute("data-status", item.status || "todo");
      var pill = node("span", "pill",
        (isGate ? item.id + " · " : "") + (item.status || "todo"));
      var label = node("span", "label", isGate ? item.id : item.id + " · " + item.title);
      li.appendChild(pill);
      li.appendChild(label);
      li.appendChild(node("span", "note", item.note || ""));
      host.appendChild(li);
    }});
  }}

  function paint(data) {{
    if (!data) return;
    var head = document.getElementById("headline");
    var updated = document.getElementById("updated");
    if (head) head.textContent = data.headline || "";
    if (updated) {{
      var stamp = data.updated_at || "unknown";
      updated.textContent = stamp;
      updated.setAttribute("datetime", stamp);
    }}
    fill("phases", data.phases, false);
    fill("gates", data.gates, true);
    fill("tasks", data.tasks, false);
    var notice = document.getElementById("notice");
    if (notice && data.headline) notice.textContent = data.headline;
  }}

  function refresh() {{
    fetch(url, {{ cache: "no-store" }})
      .then(function (r) {{ if (!r.ok) throw new Error("status request failed"); return r.json(); }})
      .then(paint)
      .catch(function () {{
        var notice = document.getElementById("notice");
        if (notice) notice.textContent = "Status feed unavailable — showing last known state.";
      }});
  }}
  refresh();
  setInterval(refresh, pollMs);
}})();
</script></body></html>
"""

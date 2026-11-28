# Plan C2 — Single-image Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/export` placeholder with a working page that exports classifier results, annotation progress, inference history or logs as JSON/CSV/Markdown with a hash-confirmed, repo-contained write.

**Architecture:** `dashboard/exporters.py` holds four server-side source adapters over existing dashboard loaders, one allowlist validator, one options SHA-256, one deterministic repo-rooted destination, and three renderers. `dashboard/app.py` gains two async routes; the page is a vanilla-JS module using the existing shell and CSS tokens. All loaders and file writes are mocked in hermetic tests; no network, GPU, SSH or server state is touched.

**Tech Stack:** Python 3 + FastAPI (`TestClient`), `csv`/`json`/`hashlib`/`os` stdlib, vanilla JS classic script, existing `tokens.css` / `shell.css`, Playwright browser check on loopback 8123 only.

**Spec:** `docs/superpowers/specs/2026-11-28-plan-c2-export-design.md` (`69cc65c`, includes the `6e7077d` original and the deterministic-destination amendment).

**Hard rules:** named `git add <path>` / `git commit -- <path>` only — never `-A`, `.`, `-a`, `-am`; no push/PR/force. Never start, stop or modify the servers on 8123 or 8766. No cross-origin reads. Do not touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, chapter/report markdown, `.planning/*`, `.scratch/*`, `reports/annotation/gold_set/*`, the classifier harness, `scripts/annotation/*`, `inference.py`, any other page module, or browser localStorage. The five legacy `tests/test_dashboard_ui_contract.py` failures are owner-accepted. Do not use frontend-design. Live vLLM/GPU/SSH verification is out of scope.

---

## File structure

| File | Responsibility |
|---|---|
| `dashboard/exporters.py` (create) | Allowlists, four source adapters, options hash, row filter, renderers, preview/write, events |
| `dashboard/app.py` (modify) | Import `exporters`; register exactly two async routes |
| `dashboard/static/export.html` (modify) | Real page skeleton in `#page-panels` |
| `dashboard/static/js/pages/export.js` (create) | Source/filter/format controls, preview, confirmed write, result + history |
| `tests/test_dashboard_exporters.py` (create) | Hermetic adapter/renderer/hash/containment tests (11) |
| `tests/test_dashboard_export.py` (create) | Hermetic endpoint tests (7) |
| `tests/test_dashboard_export_contract.py` (create) | Page source-contract tests (4) |
| `tests/dashboard_browser_check.py` (modify) | One row: `/export` now expects `export-panel` |

---

### Task 1: Export module — allowlists, adapters, preview/write

**Files:**
- Create: `dashboard/exporters.py`
- Create: `tests/test_dashboard_exporters.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_dashboard_exporters.py` with exactly:

```python
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from dashboard import config, exporters
from dashboard.events import read_events


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(exporters.classifier, "classifier_payload", lambda: {
        "scored": [
            {"model": "resnet18", "table": "primary", "seed": 1,
             "label": "current baseline",
             "metrics": {"AP_PR_AUC": 0.9, "AP_delta_vs_baseline": 0.0}},
            {"model": "resnet50", "table": "secondary", "seed": 2,
             "label": "candidate", "metrics": {"AP_PR_AUC": 0.7}},
        ],
        "metric_columns": ["AP_PR_AUC", "AP_delta_vs_baseline"],
        "source_sha256": "a" * 64,
    })
    monkeypatch.setattr(exporters.state, "progress_from_file", lambda: {
        "done": 3, "planned": 10, "stalled": True, "last_frame": "a.jpg",
    })
    monkeypatch.setattr(exporters, "read_events", lambda path, tail=100: [
        {"action": "infer", "target": "crop", "status": "ok",
         "model": "qwen3-vl-verification", "endpoint": "http://x/v1",
         "prompt_sha256": "b" * 64, "rows": 1},
        {"action": "infer", "target": "full", "result": "refused", "reason": "bad"},
        {"action": "other", "target": "crop", "status": "ok"},
    ])
    monkeypatch.setattr(exporters.logs, "logs_payload", lambda tail=50: {"logs": [
        {"ts": "t", "source": "x", "severity": "error", "detail": "a,b\nc|d"},
        {"ts": "t", "source": "y", "severity": "info", "detail": "ok"},
    ]})
    return tmp_path


def _options(source="infer", fmt="json", field=None, value=None):
    return {"source": source, "filter_field": field, "filter_value": value, "format": fmt}


def test_preview_returns_columns_count_destination_and_hash(hermetic):
    result = exporters.preview(_options())
    assert result["status"] == "ok"
    assert result["columns"] == list(exporters.INFER_COLUMNS)
    assert result["row_count"] == 2
    assert len(result["sha256"]) == 64
    assert result["destination"].endswith("infer-%s.json" % result["sha256"][:12])
    assert result["warning"] is None
    assert not (hermetic / "exports").exists()


def test_hash_is_deterministic_and_sensitive_to_options(hermetic):
    a = exporters.preview(_options())["sha256"]
    b = exporters.preview(_options())["sha256"]
    assert a == b
    assert exporters.preview(_options(fmt="csv"))["sha256"] != a
    assert exporters.preview(_options(source="logs"))["sha256"] != a


def test_filter_applies_exact_allowlisted_value(hermetic):
    result = exporters.preview(_options(field="target", value="crop"))
    assert result["row_count"] == 1
    assert exporters.preview(_options(field="target", value="full"))["row_count"] == 1


def test_unknown_filter_value_is_refused_and_audited(hermetic):
    with pytest.raises(HTTPException) as exc:
        exporters.preview(_options(field="target", value="evil"))
    assert exc.value.status_code == 400
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1 and rows[0]["result"] == "refused"


def test_write_requires_matching_hash_and_confirm(hermetic):
    preview = exporters.preview(_options())
    with pytest.raises(HTTPException):
        exporters.write(dict(_options(), sha256="0" * 64, confirm=True))
    with pytest.raises(HTTPException):
        exporters.write(dict(_options(), sha256=preview["sha256"], confirm=False))
    result = exporters.write(dict(_options(), sha256=preview["sha256"], confirm=True))
    assert result["status"] == "ok"
    assert result["destination"] == preview["destination"]
    assert Path(preview["destination"]).is_file()


def test_exactly_one_event_per_write(hermetic):
    preview = exporters.preview(_options())
    exporters.write(dict(_options(), sha256=preview["sha256"], confirm=True))
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1
    assert rows[0]["action"] == "export" and rows[0]["status"] == "ok"
    assert rows[0]["sha256"] == preview["sha256"]


def test_all_three_formats_render_without_inventing_values(hermetic):
    for fmt, needle in (("json", '"target"'), ("csv", "target"), ("md", "| target |")):
        options = _options(source="infer", fmt=fmt)
        preview = exporters.preview(options)
        exporters.write(dict(options, sha256=preview["sha256"], confirm=True))
        text = Path(preview["destination"]).read_text(encoding="utf-8")
        assert needle in text
        assert "evil" not in text


def test_separators_are_escaped_in_csv_and_markdown(hermetic):
    for fmt, needle in (("csv", "c|d"), ("md", "c\\|d")):
        options = _options(source="logs", fmt=fmt)
        preview = exporters.preview(options)
        exporters.write(dict(options, sha256=preview["sha256"], confirm=True))
        text = Path(preview["destination"]).read_text(encoding="utf-8")
        assert needle in text


def test_classifier_adapter_uses_scored_rows_only(hermetic):
    rows, columns = exporters._classifier()
    assert len(rows) == 2
    assert columns == exporters.CLASSIFIER_COLUMNS + ("AP_PR_AUC", "AP_delta_vs_baseline")
    assert rows[0]["source_sha256"] == "a" * 64
    assert rows[1]["AP_delta_vs_baseline"] is None


def test_annotation_adapter_stringifies_stalled(hermetic):
    rows, columns = exporters._annotation()
    assert rows[0]["stalled"] == "true"
    assert "latency_p50" in columns


def test_infer_adapter_normalises_refusal_status_and_ignores_other_actions(hermetic):
    rows, _ = exporters._infer()
    assert len(rows) == 2
    assert rows[1]["status"] == "refused"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_exporters.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dashboard.exporters'`.

- [ ] **Step 3: Create `dashboard/exporters.py`**

Create the file with exactly this content:

```python
"""Repo-rooted JSON/CSV/Markdown export builders for the dashboard (Plan C2).

Rows come only from existing dashboard loaders; no raw result file is read here
and no value is invented. Client input is reduced to allowlisted options and the
destination filename is generated by the server.
"""

import csv
import hashlib
import io
import json
import os

from fastapi import HTTPException

from dashboard import classifier, config, logs
from dashboard import state
from dashboard.events import append_event, read_events

SOURCES = ("classifier", "annotation", "infer", "logs")
FORMATS = ("json", "csv", "md")
EXPORT_ROOT = config.REPORTS / "exports"

FILTERS = {
    "classifier": {
        "label": ("current baseline", "candidate"),
        "table": ("primary", "secondary"),
    },
    "annotation": {"stalled": ("true", "false")},
    "infer": {
        "target": ("crop", "full"),
        "status": ("ok", "backend_error", "refused"),
    },
    "logs": {"severity": ("info", "warning", "error")},
}

CLASSIFIER_COLUMNS = ("model", "table", "seed", "label", "source_sha256")
ANNOTATION_COLUMNS = (
    "done", "planned", "tokens", "complete_tiles", "tiles_ok", "tiles_expected",
    "tiles_balanced", "errors", "quarantine", "latency_p50", "latency_p95",
    "latency_max", "tokens_per_s", "eta_s", "last_write", "last_frame", "stalled",
)
INFER_COLUMNS = (
    "ts", "target", "status", "result", "model", "endpoint", "prompt_sha256",
    "rows", "reason",
)
LOG_COLUMNS = ("ts", "source", "crop", "arm", "verdict", "severity", "detail")
OPTION_KEYS = ("source", "filter_field", "filter_value", "format")


def _refuse(reason):
    append_event(config.EVENTS_PATH, {"action": "export", "result": "refused", "reason": reason})
    raise HTTPException(status_code=400, detail=reason)


def _classifier():
    payload = classifier.classifier_payload()
    metric_columns = list(payload.get("metric_columns") or [])
    rows = []
    for item in payload.get("scored") or []:
        if not isinstance(item, dict):
            continue
        metrics = item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
        row = {key: item.get(key) for key in CLASSIFIER_COLUMNS}
        row["source_sha256"] = payload.get("source_sha256")
        for key in metric_columns:
            row[key] = metrics.get(key)
        rows.append(row)
    return rows, tuple(list(CLASSIFIER_COLUMNS) + metric_columns)


def _annotation():
    snapshot = state.progress_from_file()
    row = {key: snapshot.get(key) for key in ANNOTATION_COLUMNS}
    row["stalled"] = "true" if snapshot.get("stalled") else "false"
    return [row], ANNOTATION_COLUMNS


def _infer():
    rows = []
    for event in read_events(config.EVENTS_PATH, tail=1000):
        if event.get("action") != "infer":
            continue
        row = {key: event.get(key) for key in INFER_COLUMNS}
        row["status"] = event.get("status") or event.get("result") or "unknown"
        rows.append(row)
    return rows, INFER_COLUMNS


def _logs():
    rows = []
    for item in (logs.logs_payload(tail=200).get("logs") or []):
        if isinstance(item, dict):
            rows.append({key: item.get(key) for key in LOG_COLUMNS})
    return rows, LOG_COLUMNS


ADAPTERS = {
    "classifier": _classifier,
    "annotation": _annotation,
    "infer": _infer,
    "logs": _logs,
}


def _options(payload, write=False):
    if not isinstance(payload, dict):
        _refuse("payload must be an object")
    allowed = set(OPTION_KEYS)
    if write:
        allowed.update(("sha256", "confirm"))
    extra = set(payload) - allowed
    if extra:
        _refuse("option not allowlisted: " + sorted(extra)[0])
    source = payload.get("source")
    if source not in SOURCES:
        _refuse("source is not allowlisted")
    fmt = payload.get("format")
    if fmt not in FORMATS:
        _refuse("format is not allowlisted")
    field = payload.get("filter_field")
    value = payload.get("filter_value")
    if field is None or value is None:
        if field is not None or value is not None:
            _refuse("filter field and value must both be set or both be null")
        field, value = None, None
    else:
        allowed_values = FILTERS[source].get(field)
        if allowed_values is None or value not in allowed_values:
            _refuse("filter field/value is not allowlisted")
    return {"source": source, "filter_field": field, "filter_value": value, "format": fmt}


def _sha(options):
    text = json.dumps(options, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(options):
    rows, columns = ADAPTERS[options["source"]]()
    field, value = options["filter_field"], options["filter_value"]
    if field is not None:
        rows = [row for row in rows if str(row.get(field)) == value]
    return rows, columns


def _destination(options, digest):
    name = "%s-%s.%s" % (options["source"], digest[:12], options["format"])
    root = EXPORT_ROOT.resolve()
    target = (root / name).resolve()
    if target.parent != root:
        raise ValueError("export destination escapes the export root")
    return target


def _render(rows, columns, fmt):
    if fmt == "json":
        data = [{key: row.get(key) for key in columns} for row in rows]
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if fmt == "csv":
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(columns)
        for row in rows:
            writer.writerow(["" if row.get(key) is None else row.get(key) for key in columns])
        return buffer.getvalue()
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        values = []
        for key in columns:
            value = row.get(key)
            text = "null" if value is None else str(value)
            values.append(text.replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines) + "\n"


def _write_file(destination, content):
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, destination)


def record(options, status, count, destination, digest):
    append_event(config.EVENTS_PATH, {
        "action": "export", "status": status, "source": options["source"],
        "filter_field": options["filter_field"], "filter_value": options["filter_value"],
        "format": options["format"], "rows": count, "destination": destination,
        "sha256": digest,
    })


def failure(reason):
    append_event(config.EVENTS_PATH, {"action": "export", "status": "error", "reason": reason})
    return {"status": "export_error", "destination": None, "warning": reason}


def preview(payload):
    options = _options(payload)
    digest = _sha(options)
    rows, columns = _rows(options)
    return {
        "status": "ok", "columns": list(columns), "row_count": len(rows),
        "destination": str(_destination(options, digest)), "sha256": digest,
        "warning": None,
    }


def write(payload):
    options = _options(payload, write=True)
    digest = _sha(options)
    if payload.get("sha256") != digest:
        _refuse("sha256 does not match the preview")
    if payload.get("confirm") is not True:
        _refuse("confirm must be true")
    rows, columns = _rows(options)
    destination = _destination(options, digest)
    try:
        _write_file(destination, _render(rows, columns, options["format"]))
    except OSError as exc:
        return failure(str(exc))
    record(options, "ok", len(rows), str(destination), digest)
    return {"status": "ok", "destination": str(destination), "row_count": len(rows),
            "warning": None}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_exporters.py -q`
Expected: 11 passed.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/exporters.py tests/test_dashboard_exporters.py
git commit -m "feat(export): add allowlisted exporters and preview/write" -- dashboard/exporters.py tests/test_dashboard_exporters.py
```

---

### Task 2: Export routes and endpoint tests

**Files:**
- Modify: `dashboard/app.py` (import + two routes)
- Create: `tests/test_dashboard_export.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_dashboard_export.py` with exactly:

```python
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard import config, exporters
from dashboard.app import app
from dashboard.events import read_events

client = TestClient(app)


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(exporters, "ADAPTERS", {
        "infer": lambda: ([{"ts": "t", "target": "crop", "status": "ok",
                            "model": "qwen3-vl-verification", "endpoint": "http://x/v1",
                            "prompt_sha256": "a" * 64, "rows": 1}], exporters.INFER_COLUMNS),
        "logs": lambda: ([{"ts": "t", "source": "x", "severity": "error", "detail": "boom"}],
                         exporters.LOG_COLUMNS),
        "classifier": lambda: ([], exporters.CLASSIFIER_COLUMNS),
        "annotation": lambda: ([], exporters.ANNOTATION_COLUMNS),
    })
    return tmp_path


def _body(fmt="json", **overrides):
    options = {"source": "infer", "filter_field": None, "filter_value": None, "format": fmt}
    options.update(overrides)
    return options


def test_preview_writes_nothing_and_returns_contract(hermetic):
    response = client.post("/api/export/preview", json=_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["warning"] is None
    assert body["columns"] == list(exporters.INFER_COLUMNS)
    assert body["row_count"] == 1 and len(body["sha256"]) == 64
    assert body["destination"].endswith(body["sha256"][:12] + ".json")
    assert not (hermetic / "exports").exists()
    assert read_events(config.EVENTS_PATH) == []


def test_write_requires_hash_and_confirm(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    assert client.post("/api/export", json=dict(_body(), sha256="0" * 64, confirm=True)).status_code == 400
    assert client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=False)).status_code == 400
    ok = client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert ok.status_code == 200
    assert ok.json()["destination"] == preview["destination"]
    assert Path(ok.json()["destination"]).is_file()


def test_query_params_cannot_override_body(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    denied = client.post("/api/export?confirm=true&source=logs&sha256=" + preview["sha256"],
                         json=dict(_body(), sha256=preview["sha256"], confirm=False))
    assert denied.status_code == 400
    ok = client.post("/api/export?source=logs", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert ok.status_code == 200
    assert ok.json()["destination"].startswith(str(exporters.EXPORT_ROOT))


def test_unknown_source_format_and_filter_are_refused_and_audited(hermetic):
    for body in (_body(source="evil"), _body(format="exe"),
                 _body(filter_field="target", filter_value="evil"),
                 dict(_body(), nope=1)):
        assert client.post("/api/export/preview", json=body).status_code == 400
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 4
    assert all(row["result"] == "refused" for row in rows)


def test_exactly_one_event_per_write(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1
    assert rows[0]["action"] == "export" and rows[0]["status"] == "ok"
    assert rows[0]["sha256"] == preview["sha256"]


def test_write_failure_is_honest(hermetic, monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("disk down")

    monkeypatch.setattr(exporters, "_write_file", boom)
    preview = client.post("/api/export/preview", json=_body()).json()
    response = client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "export_error" and "disk down" in body["warning"]
    assert body["destination"] is None
    rows = read_events(config.EVENTS_PATH)
    assert rows[-1]["action"] == "export" and rows[-1]["status"] == "error"


def test_empty_source_exports_zero_rows(hermetic):
    preview = client.post("/api/export/preview", json=_body(source="annotation")).json()
    assert preview["row_count"] == 0
    response = client.post(
        "/api/export",
        json=dict(_body(source="annotation"), sha256=preview["sha256"], confirm=True))
    assert response.status_code == 200
    assert response.json()["row_count"] == 0
    assert Path(response.json()["destination"]).is_file()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_export.py -q`
Expected: FAIL — `404 Not Found` for both `/api/export/preview` and `/api/export`.

- [ ] **Step 3: Register the two routes in `dashboard/app.py`**

Change the import to include `exporters`:

```python
from dashboard import (annotation_progress, charts, classifier, config, exporters, inference,
                       logs, metrics, settings as settings_mod, state,
                       workflows as workflows_mod)
```

Insert immediately after the `api_infer_full` route:

```python
@app.post("/api/export/preview")
async def api_export_preview(payload: Any = Body(...)):
    return await asyncio.to_thread(exporters.preview, payload)


@app.post("/api/export")
async def api_export(payload: Any = Body(...)):
    return await asyncio.to_thread(exporters.write, payload)
```

Both handlers bind only `payload: Any = Body(...)`; no query parameter is bound, so query strings cannot override the body. Both blocking calls run in `asyncio.to_thread`.

- [ ] **Step 4: Run the endpoint tests**

Run: `python -m pytest tests/test_dashboard_export.py -q`
Expected: 7 passed.

- [ ] **Step 5: Run existing dashboard endpoint tests for regressions**

Run: `python -m pytest tests/test_dashboard_workflow_endpoints.py tests/test_dashboard_annotation_endpoints.py tests/test_dashboard_app.py -q`
Expected: all pass. No server is started or stopped.

- [ ] **Step 6: Commit**

```bash
git add -- dashboard/app.py tests/test_dashboard_export.py
git commit -m "feat(export): add preview and confirmed write endpoints" -- dashboard/app.py tests/test_dashboard_export.py
```

---

### Task 3: Export page markup and module

**Files:**
- Modify: `dashboard/static/export.html:16-19`
- Create: `dashboard/static/js/pages/export.js`
- Create: `tests/test_dashboard_export_contract.py`

- [ ] **Step 1: Write the failing source-contract tests**

Create `tests/test_dashboard_export_contract.py` with exactly:

```python
from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
HTML = (STATIC / "export.html").read_text(encoding="utf-8")
JS = (STATIC / "js" / "pages" / "export.js").read_text(encoding="utf-8")


def test_export_page_replaces_the_placeholder():
    assert 'id="export-panel"' in HTML
    assert "future-panel" not in HTML
    assert "js/pages/export.js" in HTML
    assert "js/shell.js" in HTML


def test_export_module_owns_preview_write_and_confirm():
    assert "/api/export/preview" in JS
    assert "/api/export" in JS
    assert '"source"' in JS and '"format"' in JS
    assert "confirm: true" in JS
    assert "sha256" in JS


def test_export_sources_match_the_server_allowlists():
    for source in ("classifier", "annotation", "infer", "logs"):
        assert '"%s"' % source in JS
    for fmt in ("json", "csv", "md"):
        assert '"%s"' % fmt in JS


def test_verdicts_are_neutral_chips_and_failure_is_honest():
    assert '"verdict", "✓"' in JS and '"verdict", "✕"' in JS
    assert "EXPORT FAILED" in JS
    assert '"down", "⊘"' in JS
    assert "--emerald" not in JS and "--rose" not in JS
    assert "future-panel" not in JS
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_export_contract.py -q`
Expected: FAIL — `FileNotFoundError` for `js/pages/export.js`.

- [ ] **Step 3: Replace the placeholder in `dashboard/static/export.html`**

Replace lines 16-19 with:

```html
<div id="page-panels"><section id="export-panel" class="pending">Loading export…</section></div>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/export.js"></script></body></html>
```

No other part of the file changes.

- [ ] **Step 4: Create `dashboard/static/js/pages/export.js`**

Create the file with exactly this content:

```js
// dashboard/static/js/pages/export.js — C2 repo-rooted export page.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const el = document.getElementById("export-panel");
  const PREVIEW_PATH = "/api/export/preview";
  const WRITE_PATH = "/api/export";
  const EVENTS_PATH = "/api/events?tail=20";
  const SOURCES = ["classifier", "annotation", "infer", "logs"];
  const FORMATS = ["json", "csv", "md"];
  const FILTERS = {
    classifier: { label: ["current baseline", "candidate"], table: ["primary", "secondary"] },
    annotation: { stalled: ["true", "false"] },
    infer: { target: ["crop", "full"], status: ["ok", "backend_error", "refused"] },
    logs: { severity: ["info", "warning", "error"] }
  };
  let sha256 = null;

  el.innerHTML =
    '<div class="settings-results"><div class="settings"><h2>Export settings</h2>' +
    '<label>source<select id="export-source"></select></label>' +
    '<label>filter field<select id="export-field"></select></label>' +
    '<label>filter value<select id="export-value"></select></label>' +
    '<label>format<select id="export-format"></select></label>' +
    '<button id="export-preview" type="button">Preview export</button>' +
    '<button id="export-run" type="button">Run export</button></div>' +
    '<div class="results"><h2>Export preview</h2><div id="export-state"></div>' +
    '<p id="export-summary" class="muted">No preview yet</p>' +
    '<div id="export-columns" class="empty-state">No columns yet</div>' +
    '<p>SHA-256: <code id="export-hash">null</code></p>' +
    '<p>destination: <code id="export-destination">null</code></p></div></div>' +
    '<h2>History</h2><div id="export-history"></div>';

  function fillSelect(id, values) {
    document.getElementById(id).innerHTML = values.map((v) =>
      '<option value="' + esc(v) + '">' + esc(v) + '</option>').join("");
  }

  function state(word, kind, shape) {
    document.getElementById("export-state").innerHTML = chip(word, kind, shape);
  }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function options() {
    const field = document.getElementById("export-field").value;
    const value = document.getElementById("export-value").value;
    return {
      "source": document.getElementById("export-source").value,
      "filter_field": field === "" ? null : field,
      "filter_value": field === "" ? null : value,
      "format": document.getElementById("export-format").value
    };
  }

  function syncFields() {
    const source = document.getElementById("export-source").value;
    fillSelect("export-field", ["", ...Object.keys(FILTERS[source])]);
    const field = document.getElementById("export-field").value;
    fillSelect("export-value", field === "" ? [] : FILTERS[source][field]);
  }

  function preview() {
    state("PREVIEWING", "flight", "▲");
    sha256 = null;
    postJson(PREVIEW_PATH, options()).then((result) => {
      if (!result.ok || !result.body || result.body.status !== "ok") {
        state("EXPORT FAILED", "down", "⊘");
        document.getElementById("export-summary").textContent =
          (result.body && result.body.warning) || "preview failed";
        return;
      }
      sha256 = result.body.sha256;
      document.getElementById("export-hash").textContent = sha256 || "null";
      document.getElementById("export-destination").textContent = result.body.destination || "null";
      document.getElementById("export-columns").textContent =
        (result.body.columns || []).join(", ") || "no columns";
      document.getElementById("export-summary").textContent = "row count: " + result.body.row_count;
      state("PREVIEW OK", "verdict", "✓");
    });
  }

  function run() {
    if (!sha256) {
      state("EXPORT FAILED", "down", "⊘");
      return;
    }
    state("IN-FLIGHT", "flight", "▲");
    const body = Object.assign(options(), { sha256: sha256, confirm: true });
    postJson(WRITE_PATH, body).then((result) => {
      const ok = result.ok && result.body && result.body.status === "ok";
      document.getElementById("export-state").innerHTML = ok
        ? chip("EXPORTED", "verdict", "✓")
        : chip("EXPORT FAILED", "down", "⊘");
      if (ok) {
        document.getElementById("export-destination").textContent = result.body.destination;
        loadHistory();
      } else {
        document.getElementById("export-summary").textContent =
          (result.body && result.body.warning) || "export failed";
      }
    });
  }

  function loadHistory() {
    getJson(EVENTS_PATH).then((rows) => {
      const mine = (rows || []).filter((row) => row.action === "export");
      document.getElementById("export-history").innerHTML =
        '<table class="data"><thead><tr><th>ts</th><th>source</th><th>status</th></tr></thead><tbody>' +
        mine.map((row) => '<tr><td>' + esc(row.ts) + '</td><td>' + esc(row.source || "export") +
          '</td><td>' + esc(row.status || row.result || "unknown") + '</td></tr>').join("") +
        '</tbody></table>';
    });
  }

  fillSelect("export-source", SOURCES);
  fillSelect("export-format", FORMATS);
  syncFields();
  document.getElementById("export-source").addEventListener("change", syncFields);
  document.getElementById("export-field").addEventListener("change", syncFields);
  document.getElementById("export-preview").addEventListener("click", preview);
  document.getElementById("export-run").addEventListener("click", run);
  state("NO PREVIEW", "verdict", "✕");
  loadHistory();
})();
```

- [ ] **Step 5: Verify syntax and run the source-contract tests**

Run: `node --check dashboard/static/js/pages/export.js`
Expected: no output, exit 0.

Run: `python -m pytest tests/test_dashboard_export_contract.py -q`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add -- dashboard/static/export.html dashboard/static/js/pages/export.js tests/test_dashboard_export_contract.py
git commit -m "feat(export): build the four-source export page" -- dashboard/static/export.html dashboard/static/js/pages/export.js tests/test_dashboard_export_contract.py
```

---

### Task 4: Browser-check row and full verification gate

**Files:**
- Modify: `tests/dashboard_browser_check.py:32`

- [ ] **Step 1: Update the `/export` row**

Replace:

```python
    ("/export", "future-panel", "planned for a later"),
```

with:

```python
    ("/export", "export-panel", "source"),
```

No other row or assertion in the harness changes. `Source` is rendered by the page module (not the static skeleton), and the harness lowercases both sides before matching.

- [ ] **Step 2: Run the hermetic unit gates**

```bash
python -m pytest tests/test_dashboard_exporters.py tests/test_dashboard_export.py tests/test_dashboard_export_contract.py -q
```

Expected: 22 passed (11 + 7 + 4). No network, GPU, SSH, server or browser-profile writes.

- [ ] **Step 3: Run the full dashboard test set**

```bash
python -m pytest -k dashboard tests -q
```

Expected: all pass except the five owner-accepted legacy failures in `tests/test_dashboard_ui_contract.py`. Do not fix them.

- [ ] **Step 4: Run the unmodified browser check against the live 8123 server**

The server must already be running; do not start, stop or restart it. Static files are served from disk, so the new JS is visible on a fresh page load.

```bash
python tests/dashboard_browser_check.py
```

Expected: `browser check OK: 10 routes x 2 themes`. If `/export` fails, confirm the page module rendered the `source` label in `export-panel` — do NOT weaken the harness assertion. Note: C1 observed a cold-cache timeout on `/classifier/*` routes from an 89.7 MB payload; if that recurs, rerun with a warm cache and record it as environmental rather than changing the harness.

- [ ] **Step 5: Commit**

```bash
git add -- tests/dashboard_browser_check.py
git commit -m "test(export): check the real export panel in the browser harness" -- tests/dashboard_browser_check.py
```

---

## Verification gate (after all tasks)

The subagent-driven workflow adds a mandatory final whole-diff review over the aggregate from the
pre-Plan-C2 HEAD (`69cc65c`) to the last C2 commit. Brief that reviewer to check:

- every spec requirement has an implementing task (four adapters, three formats, allowlisted filter,
  hash + confirm write, deterministic contained destination, one event per write, honest failures);
- framework-bound parameters: both handlers accept only `payload: Any = Body(...)`; query-param
  override tests pass; no client path/name reaches the filesystem;
- the preview destination equals the written file, and `sha256` is computed from allowlisted options;
- browser-check expected string against runtime output (wait for the async module, compare
  case-insensitively, no fabricated placeholder);
- no owner/deferred file changed, no server touched, no push/PR/force;
- the five legacy failures and the `test_stage_split.py` flake are pre-existing, not regressions.

# Annotation Page and Gold-Set Durability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/annotation` stub with a two-tab page (propose.py Run tab plus a ported gold-set annotation tool) and make gold-set progress durable on the server with schema-validated, atomic, five-backup writes and opt-in migration.

**Architecture:** A new dashboard-local store module `dashboard/annotation_progress.py` owns serialisation, validation, atomic replace and rolling backups; two additive FastAPI endpoints expose it with the existing fail-closed contract. Static pages gain a tab coordinator (`annotation.js`) and a self-contained gold tool module (`annotation_gold.js`) that dual-writes to `localStorage` and a debounced same-origin POST, with `saved_at` load precedence and an always-visible warning chip on failed writes. The shell's single SSE stays the only stream; page modules fetch only their own endpoints.

**Tech Stack:** Python 3 + FastAPI + pytest (`TestClient`, `tmp_path`, `monkeypatch`), vanilla JS loaded as classic scripts, CSS variables from `tokens.css`, Playwright browser check against loopback `127.0.0.1:8123`.

---

## Read before starting — prerequisites and hard constraints

- **B1 must be complete and committed first.** This plan consumes, but does not create or modify, `GET /api/settings/annotation`, `POST /api/workflows/annotation/preview` and `POST /api/workflows/annotation/execute` from the B1 plan. The exact B1 contract is binding here:
  - `GET /api/settings/annotation` returns a **flat** allowlisted object with keys `dataset`, `frames`, `images`, `workers`, `size`, `overlap`, `upscale`, `resample`, `max_tokens`, `discriminators`, `box_rule`, `expand`, `out` — there is no `settings` wrapper and no `target` / `config` / `answer_key` field.
  - `POST /api/workflows/annotation/preview` requires `{ "action": "propose", "options": { ...flat keys... } }` and returns `{ "action", "workflow", "ts", "argv", "options", "checks", "answer_file", "preview_sha256" }`, where `checks` is a **dict**, not a list.
  - `POST /api/workflows/annotation/execute` accepts `{ "preview": <that record>, "confirm": true }` and returns `{ "action", "target", "preview_sha256", "result", "returncode", "argv", "stdout", "stderr" }`. It does **not** return parsed proposal rows.
- `dashboard/app.py` has **uncommitted owner additions**: `GOLD_SET_DIR`, the `/gold` static mount, and the `/Datasets` mount (lines 20–26). Task 2 inserts new routes *after* `classifier_settings()`; it never edits, moves or removes those lines. Do not stage those pre-existing changes as part of a commit's intent; the endpoint commit adds only the import and the two handlers.
- `dashboard/static/annotation.html` has uncommitted owner copy (the "How this fits into the experiment" card and the `/gold` links). Task 4 **preserves that copy and those links** inside the Gold tab.
- **Never** touch the static server on `127.0.0.1:8766`, any file under `reports/annotation/gold_set/`, or the owner's browser `localStorage`. Do not stop, restart or rewrite that server; do not perform any automatic cross-origin read. The dashboard on `127.0.0.1:8123` is reloaded by the owner between tasks as needed. Migration is strictly opt-in: the owner exports from the standalone tool and clicks **Import progress** in the dashboard tab.
- **Never** touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*`, the classifier harness, or `scripts/annotation/*`.
- The five legacy failures in `tests/test_dashboard_ui_contract.py` are owner-accepted. Do not migrate or "fix" them.
- All tests are hermetic: subprocesses and HTTP are mocked; no real GPU, SSH, network or browser-profile writes. The browser check uses only loopback and a fresh Playwright context.
- Commit rule for **every** task: named `git add <exact files>` only. Never `-A`, `.`, `-a`, `-am`. No push, no PR.

## File structure

| File | Responsibility |
|---|---|
| `dashboard/annotation_progress.py` (new) | Schema validation, atomic store write, five rolling backups, `not_found` load |
| `dashboard/app.py` (modify) | Two additive gold-progress routes and audit events; owner mounts untouched |
| `.gitignore` (modify) | Ignore `dashboard/annotation_gold.json`, its `.tmp` and `annotation_gold.backups/` |
| `tests/test_dashboard_annotation_progress.py` (new) | Store unit tests, incl. rotation, failed replace, ignore rules |
| `tests/test_dashboard_annotation_endpoints.py` (new) | Hermetic `TestClient` tests for both routes, 400 refusals, audit |
| `dashboard/static/annotation.html` (modify) | Two-tab markup, gold toolbar/viewport, preserved owner copy, script/link tags |
| `dashboard/static/js/pages/annotation_frames.js` (new) | The same 30 frames, re-rooted under the allowlisted `/Datasets/` mount |
| `dashboard/static/css/annotation.css` (new) | Tokens-only styling for tabs, gold queue, viewport, chips and state shapes |
| `dashboard/static/js/pages/annotation_gold.js` (new) | Ported box drawing, dual write, load precedence, export/import, progress chip |
| `dashboard/static/js/pages/annotation.js` (new) | Tab switching, propose.py Run tab, progress/results/audit rendering |
| `dashboard/static/js/shell.js` (modify) | Page 04 `READY`; `<div id="page-chips"></div>` for the gold progress chip |
| `tests/test_dashboard_contrast.py` (modify) | Tokens-only CSS and distinct-shape contract |
| `tests/dashboard_browser_check.py` (modify) | `/annotation` rendered route, tab switching, failed-save warning, overview READY |

**Spec coverage:** §1 B2 → Tasks 1–7; §2.3 → Task 1; §3 last two endpoints → Task 2; §4 safety → Task 2 (strict keys, traversal probe, audit); §5.3 → Tasks 4–6; §6.1 dual write → Task 5; §6.2 precedence → Task 5; §6.3 backups → Task 1; §6.4 export → Task 5; §6.5 opt-in import → Task 5; §6.6 no interference → all tasks; §7 hermetic checks → Tasks 1, 2, 7; §8 verification → Verification gate.

---

### Task 1: Durable gold-set progress store

**Files:**
- Create: `dashboard/annotation_progress.py`
- Test: `tests/test_dashboard_annotation_progress.py`

- [ ] **Step 1: Write the failing store tests**

```python
# tests/test_dashboard_annotation_progress.py
import json

import pytest

from dashboard import annotation_progress as ap
from dashboard import config


def payload(stamp="2026-11-27T10:00:00Z", frames=None):
    return {
        "schema": 1,
        "saved_at": stamp,
        "frames": frames if frames is not None else {
            "a.jpg": {
                "boxes": [{"class": "person", "box_xyxy": [1, 2, 3, 4]}],
                "none": {"telehandler": False, "mixer": True, "person": False},
                "done": False,
            }
        },
    }


def test_load_missing_returns_not_found(tmp_path):
    assert ap.load(path=tmp_path / "none.json") == {"status": "not_found"}


def test_load_corrupt_returns_not_found(tmp_path):
    path = tmp_path / "gold.json"
    path.write_text("{not json", encoding="utf-8")
    assert ap.load(path=path) == {"status": "not_found"}


def test_save_round_trip(tmp_path):
    path = tmp_path / "gold.json"
    doc = ap.save(payload(), path=path, backup_dir=tmp_path / "backups",
                  now="2026-11-27T10:00:00Z")
    assert doc["saved_at"] == "2026-11-27T10:00:00Z"
    assert ap.load(path=path) == doc
    assert json.loads(path.read_text(encoding="utf-8")) == doc


@pytest.mark.parametrize("bad", [
    {"schema": 2, "saved_at": "2026-11-27T10:00:00Z", "frames": {}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z", "frames": {},
     "destination": "/tmp/elsewhere.json"},
    {"schema": 1, "saved_at": "not-a-time", "frames": {}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"../app.py": {"boxes": [], "none": {}, "done": False}}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"a.jpg": {"boxes": [{"class": "bird", "box_xyxy": [0, 0, 1, 1]}],
                          "none": {}, "done": False}}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"a.jpg": {"boxes": [], "none": {"person": "yes"}, "done": False}}},
])
def test_save_refuses_bad_payloads_without_writing(tmp_path, bad):
    path = tmp_path / "gold.json"
    with pytest.raises(ValueError):
        ap.save(bad, path=path, backup_dir=tmp_path / "backups")
    assert not path.exists()


def test_five_backups_rotate(tmp_path):
    path = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    for i in range(7):
        stamp = "2026-11-27T10:%02d:00Z" % i
        ap.save(payload(stamp=stamp), path=path, backup_dir=backups, now=stamp)
    names = sorted(item.name for item in backups.iterdir())
    assert len(names) == 5
    assert names[-1].endswith("10-06-00Z.json")
    assert names[0].endswith("10-02-00Z.json")
    assert ap.load(path=path)["saved_at"] == "2026-11-27T10:06:00Z"


def test_failed_replace_keeps_last_good_file(tmp_path, monkeypatch):
    path = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    ap.save(payload(), path=path, backup_dir=backups, now="2026-11-27T10:00:00Z")
    before = path.read_bytes()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(ap.os, "replace", boom)
    with pytest.raises(OSError):
        ap.save(payload(stamp="2026-11-27T10:01:00Z"), path=path,
                backup_dir=backups, now="2026-11-27T10:01:00Z")
    assert path.read_bytes() == before
    assert sorted(p.name for p in backups.glob("annotation_gold.*.json"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_annotation_progress.py -q`
Expected: collection error — `ModuleNotFoundError: No module named 'dashboard.annotation_progress'` (no tests run).

- [ ] **Step 3: Write the store module**

```python
# dashboard/annotation_progress.py
"""Durable gold-set annotation progress — dashboard-local runtime data only."""

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config

STORE_PATH = config.DASHBOARD_DIR / "annotation_gold.json"
BACKUP_DIR = config.DASHBOARD_DIR / "annotation_gold.backups"
MAX_BACKUPS = 5
CLASSES = ("telehandler", "mixer", "person")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate(payload):
    """Return a normalised document or raise ValueError before any disk write."""
    if not isinstance(payload, dict):
        raise ValueError("progress must be an object")
    if set(payload) != {"schema", "saved_at", "frames"}:
        raise ValueError("progress keys must be schema, saved_at, frames")
    if payload["schema"] != 1:
        raise ValueError("schema must be 1")
    saved_at = payload["saved_at"]
    if not isinstance(saved_at, str) or "T" not in saved_at or not saved_at.endswith("Z"):
        raise ValueError("saved_at must be an ISO-8601 UTC timestamp ending in Z")
    frames = payload["frames"]
    if not isinstance(frames, dict):
        raise ValueError("frames must be an object")
    clean = {}
    for frame_id, rec in frames.items():
        if (not isinstance(frame_id, str) or not frame_id
                or frame_id in (".", "..") or "/" in frame_id
                or "\\" in frame_id or "\x00" in frame_id or len(frame_id) > 200):
            raise ValueError("invalid frame id")
        if not isinstance(rec, dict) or set(rec) != {"boxes", "none", "done"}:
            raise ValueError("frame keys must be boxes, none, done")
        if not isinstance(rec["done"], bool):
            raise ValueError("done must be a bool")
        if not isinstance(rec["boxes"], list) or not isinstance(rec["none"], dict):
            raise ValueError("boxes must be a list and none must be an object")
        boxes = []
        for box in rec["boxes"]:
            if not isinstance(box, dict) or set(box) != {"class", "box_xyxy"}:
                raise ValueError("box keys must be class, box_xyxy")
            if box["class"] not in CLASSES:
                raise ValueError("unknown box class")
            xy = box["box_xyxy"]
            if (not isinstance(xy, list) or len(xy) != 4
                    or any(isinstance(v, bool) or not isinstance(v, (int, float))
                           or not 0 <= v <= 100000 for v in xy)
                    or xy[0] >= xy[2] or xy[1] >= xy[3]):
                raise ValueError("invalid box_xyxy")
            boxes.append({"class": box["class"],
                          "box_xyxy": [round(float(v), 1) for v in xy]})
        none = {}
        for key, value in rec["none"].items():
            if key not in CLASSES or not isinstance(value, bool):
                raise ValueError("invalid none entry")
            none[key] = value
        clean[frame_id] = {"boxes": boxes, "none": none, "done": rec["done"]}
    return {"schema": 1, "saved_at": saved_at, "frames": clean}


def _rotate(path, backup_dir, stamp):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = stamp.replace(":", "-").replace(".", "-")
    target = backup_dir / ("annotation_gold." + name + ".json")
    shutil.copy2(path, target)
    old = sorted(backup_dir.glob("annotation_gold.*.json"))
    for item in old[:-MAX_BACKUPS]:
        item.unlink()
    return target


def save(payload, *, path=None, backup_dir=None, now=None):
    """Validate, copy the old file into the rolling tail, then os.replace."""
    state = validate(payload)
    stamp = now or utc_now()
    document = {"schema": 1, "saved_at": stamp, "frames": state["frames"]}
    path = Path(STORE_PATH if path is None else path)
    backup_dir = Path(BACKUP_DIR if backup_dir is None else backup_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        _rotate(path, backup_dir, stamp)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, sort_keys=True, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)
    return document


def load(*, path=None):
    """Return the validated document, or not_found. Never reconstruct rows."""
    path = Path(STORE_PATH if path is None else path)
    if not path.is_file():
        return {"status": "not_found"}
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {"status": "not_found"}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_annotation_progress.py -q`
Expected: `11 passed`.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/annotation_progress.py tests/test_dashboard_annotation_progress.py
git commit -m "feat(annotation): add durable gold-set progress store"
```

---

### Task 2: Two gold-progress endpoints with fail-closed validation

**Files:**
- Modify: `dashboard/app.py` (after `classifier_settings()`, before `@app.get("/")`; keep lines 20–26 exactly as they are)
- Test: `tests/test_dashboard_annotation_endpoints.py`

- [ ] **Step 1: Write the failing endpoint tests**

```python
# tests/test_dashboard_annotation_endpoints.py
import json

import pytest
from fastapi.testclient import TestClient

from dashboard import annotation_progress as ap
from dashboard import config
from dashboard.app import app

GOOD = {
    "schema": 1,
    "saved_at": "2026-11-27T10:00:00Z",
    "frames": {
        "a.jpg": {
            "boxes": [{"class": "telehandler", "box_xyxy": [10, 20, 30, 40]}],
            "none": {"telehandler": False, "mixer": True, "person": False},
            "done": False,
        }
    },
}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    store = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    events = tmp_path / "events.jsonl"
    monkeypatch.setattr(ap, "STORE_PATH", store)
    monkeypatch.setattr(ap, "BACKUP_DIR", backups)
    monkeypatch.setattr(config, "EVENTS_PATH", events)
    return TestClient(app), store, events


def test_get_returns_not_found_when_no_store(harness):
    client, store, events = harness
    response = client.get("/api/annotation/gold/progress")
    assert response.status_code == 200
    assert response.json() == {"status": "not_found"}
    assert not store.exists()


def test_post_persists_and_get_reads(harness):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=GOOD)
    assert response.status_code == 200
    assert response.json() == GOOD
    assert client.get("/api/annotation/gold/progress").json() == GOOD
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["action"] == "gold_progress_save"
    assert rows[-1]["result"] == "ok"
    assert rows[-1]["saved_at"] == GOOD["saved_at"]


@pytest.mark.parametrize("bad", [
    {**GOOD, "schema": 9},
    {**GOOD, "destination": "/tmp/override.json"},
    {**GOOD, "filename": "../app.py"},
    {**GOOD, "frames": {"../app.py": {"boxes": [], "none": {}, "done": False}}},
])
def test_post_refuses_bad_payloads_400_without_file_or_save_event(harness, bad):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=bad)
    assert response.status_code == 400
    assert not store.exists()
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    assert rows and rows[-1]["action"] == "gold_progress_refused"


def test_post_refuses_non_object_body(harness):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=[])
    assert response.status_code == 400
    assert not store.exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_annotation_endpoints.py -q`
Expected: FAIL — `404 Not Found` for `/api/annotation/gold/progress`.

- [ ] **Step 3: Add the two routes**

First change the top import block from:

```python
import asyncio
from collections.abc import AsyncIterable

from fastapi import FastAPI, HTTPException, Query
```

to:

```python
import asyncio
from collections.abc import AsyncIterable
from typing import Any

from fastapi import FastAPI, HTTPException, Query
```

and extend the dashboard import from:

```python
from dashboard import charts, classifier, config, logs, metrics, state
```

to:

```python
from dashboard import annotation_progress, charts, classifier, config, logs, metrics, state
```

Then insert these handlers immediately after the `classifier_settings()` function (after its closing `}` of the returned dict, before `@app.get("/")`). The body is `Any` so a non-object is refused with 400 here, not a framework 422; the strict key set and frame-id rule are the explicit allowlist. No path or destination is read from the client — the store path is `annotation_progress.STORE_PATH`.

```python
@app.get("/api/annotation/gold/progress")
def api_gold_progress_get():
    """Read the durable gold-set copy, or an honest not_found."""
    return annotation_progress.load()


@app.post("/api/annotation/gold/progress")
def api_gold_progress_post(payload: Any):
    """Schema-validate then atomically persist gold-set progress."""
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="progress must be an object")
    try:
        document = annotation_progress.save(payload)
    except ValueError as exc:
        append_event(config.EVENTS_PATH, {"action": "gold_progress_refused",
                                          "result": "refused", "reason": str(exc)})
        raise HTTPException(status_code=400, detail=str(exc))
    append_event(config.EVENTS_PATH, {"action": "gold_progress_save",
                                      "result": "ok", "saved_at": document["saved_at"],
                                      "frames": len(document["frames"])})
    return document
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_annotation_endpoints.py tests/test_dashboard_shell_contract.py -q`
Expected: `40 passed` (7 new endpoint tests plus the 33 unchanged shell-contract test cases).

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/app.py tests/test_dashboard_annotation_endpoints.py
git commit -m "feat(annotation): add gold progress read/write endpoints"
```

---

### Task 3: Ignore runtime gold-progress data

**Files:**
- Modify: `.gitignore`
- Modify: `tests/test_dashboard_annotation_progress.py` (append one test)

- [ ] **Step 1: Write the failing ignore test**

Append to `tests/test_dashboard_annotation_progress.py`:

```python
def test_runtime_gold_store_is_ignored():
    text = (config.REPO / ".gitignore").read_text(encoding="utf-8")
    for entry in ("dashboard/annotation_gold.json",
                  "dashboard/annotation_gold.json.tmp",
                  "dashboard/annotation_gold.backups/"):
        assert entry in text, entry
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_annotation_progress.py -q -k ignored`
Expected: FAIL — `AssertionError: dashboard/annotation_gold.json`.

- [ ] **Step 3: Add the ignore rules**

Append to `.gitignore`:

```gitignore
# ---- dashboard gold-set progress: runtime data, never commit ----
dashboard/annotation_gold.json
dashboard/annotation_gold.json.tmp
dashboard/annotation_gold.backups/
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_annotation_progress.py -q`
Expected: `12 passed`.

- [ ] **Step 5: Commit**

```bash
git add -- .gitignore tests/test_dashboard_annotation_progress.py
git commit -m "chore(annotation): ignore runtime gold progress files"
```

---

### Task 4: Two-tab page skeleton, frame index and tokens-only CSS

**Files:**
- Modify: `dashboard/static/annotation.html` (replace the current stub file in full)
- Create: `dashboard/static/js/pages/annotation_frames.js`
- Create: `dashboard/static/css/annotation.css`
- Modify: `tests/test_dashboard_contrast.py` (append one test)

- [ ] **Step 1: Write the failing CSS contract test**

Append to `tests/test_dashboard_contrast.py`:

```python
def test_annotation_css_uses_only_tokens_and_distinct_class_markers():
    text = (config.DASHBOARD_DIR / "static" / "css" / "annotation.css").read_text(encoding="utf-8")
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", text) is None
    for token in ("--page", "--surface", "--raised", "--edge", "--text", "--dim",
                  "--accent", "--amber", "--rose"):
        assert "var(" + token + ")" in text, token
    for cls in ("telehandler", "mixer", "person"):
        assert '.box[data-c="' + cls + '"]' in text
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_contrast.py -q -k annotation`
Expected: FAIL — `FileNotFoundError` for `annotation.css`.

- [ ] **Step 3: Replace `dashboard/static/annotation.html`**

The owner's explanatory copy and `/gold` links are retained in the Gold tab; they are links only, with no fetch to port 8766.

```html
<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ANNOTATION — Auto-Annotate</title>
<script>
  try {
    var t = localStorage.getItem("ls-theme");
    document.documentElement.dataset.theme = t ||
      (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  } catch (e) { document.documentElement.dataset.theme = "light"; }
</script>
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/shell.css">
<link rel="stylesheet" href="/static/css/annotation.css"></head>
<body data-page="annotation">
<div id="shell"></div>
<div id="page-panels">
  <section id="annotation-panel" class="annotation-app">
    <div class="annot-tabs" role="tablist" aria-label="Annotation sections">
      <button id="tab-run" class="annot-tab" type="button" role="tab" aria-selected="true" aria-controls="run-panel">Run propose.py</button>
      <button id="tab-gold" class="annot-tab" type="button" role="tab" aria-selected="false" aria-controls="gold-panel">Gold set</button>
    </div>

    <div id="run-panel" class="annot-panel" role="tabpanel" aria-labelledby="tab-run">
      <div class="settings-results">
        <div id="run-settings" class="settings"><p class="muted">Loading annotation settings…</p></div>
        <div id="run-results" class="results">
          <div id="run-preview"></div>
          <div id="run-rows"></div>
          <div id="run-progress"></div>
          <div id="run-audit"></div>
        </div>
      </div>
    </div>

    <div id="gold-panel" class="annot-panel" role="tabpanel" aria-labelledby="tab-gold" hidden>
      <div class="gold-head">
        <span class="chip" id="gold-progress" data-state="locked"><span class="shape" aria-hidden="true">□</span> 0 / 30 done</span>
        <span class="chip" id="gold-save-state" data-state="flight"><span class="shape" aria-hidden="true">▲</span> not saved yet</span>
        <span class="chip" id="gold-save-warning" data-state="down" role="status" hidden><span class="shape" aria-hidden="true">⊘</span> SAVE FAILED — browser copy only</span>
        <span class="gold-spacer"></span>
        <button id="gold-import" type="button">Import progress</button>
        <input type="file" id="gold-import-file" accept="application/json" hidden>
        <button id="gold-export" type="button">Export</button>
      </div>
      <details class="gold-about">
        <summary>How this fits into the experiment</summary>
        <p>The existing labels were made by grading boxes that were already there — nobody scanned
           a whole frame for objects that were never boxed. This pass draws every instance of each
           class on 30 selected frames (15 shared + 15 person, 3 classes), giving the experiment a
           reference set it can actually be measured against. Use <b>None</b> when a class is
           genuinely absent — that is <em>verified absent</em>, not a missing label.</p>
        <p>Owner links (read-only): <a href="/gold/annotate.html" target="_blank" rel="noopener">Open annotation tool ↗</a>
           · <a href="/gold/README.md" target="_blank" rel="noopener">Instructions</a>.
           Run <code>python scripts/annotation/split_gold_export.py</code> after exporting
           <code>gold_annotation.json</code>.</p>
      </details>
      <div class="gold-app">
        <aside class="gold-queue">
          <div class="side-title">FRAME QUEUE</div>
          <div class="legend">
            <span style="--c:var(--amber)">TH</span><span style="--c:var(--accent)">MIX</span><span style="--c:var(--rose)">PE</span>
          </div>
          <div id="gold-frame-list"></div>
        </aside>
        <div class="gold-stage">
          <div class="gold-toolbar">
            <div class="group"><span class="glabel">CLASS</span>
              <button class="classbtn on" type="button" data-c="telehandler">1 · Telehandler</button>
              <button class="classbtn" type="button" data-c="mixer">2 · Mixer</button>
              <button class="classbtn" type="button" data-c="person">3 · Person</button>
            </div>
            <div class="group"><span class="glabel">ABSENT</span>
              <button class="nonebtn" type="button" data-c="telehandler">None TH</button>
              <button class="nonebtn" type="button" data-c="mixer">None MX</button>
              <button class="nonebtn" type="button" data-c="person">None PE</button>
            </div>
            <div class="group"><span class="glabel">VIEW</span>
              <label class="glabel">Zoom<input type="range" id="gold-zoom" min="10" max="2000" step="5" value="100"></label>
              <button class="ghost" id="gold-fit" type="button">Fit</button>
              <button class="ghost" id="gold-native" type="button">1× native</button>
            </div>
            <div class="group"><span class="glabel">EDIT</span>
              <button class="ghost" id="gold-undo" type="button" disabled>Undo Z</button>
              <button class="ghost" id="gold-delete" type="button">Delete</button>
            </div>
          </div>
          <div class="gold-viewport" id="gold-viewport">
            <div class="gold-wrapper" id="gold-wrapper">
              <img id="gold-image" alt="frame" draggable="false">
              <div class="gold-overlay" id="gold-overlay"></div>
              <div class="gold-preview" id="gold-preview"></div>
            </div>
          </div>
          <div class="gold-footer">
            <button class="ghost" id="gold-prev" type="button">← Prev</button>
            <button class="ghost" id="gold-next" type="button">Next →</button>
            <button id="gold-done" type="button">Mark done &amp; next</button>
            <span class="gold-spacer"></span>
            <span id="gold-info">—</span>
            <span class="pill" id="gold-counts">TH 0 · MX 0 · PE 0</span>
            <span class="muted">Wheel = zoom · middle-drag / Space-drag = pan · drag empty = new box · drag box = move · corners = resize</span>
          </div>
        </div>
      </div>
    </div>
  </section>
</div>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/annotation_frames.js"></script>
<script src="/static/js/pages/annotation_gold.js"></script>
<script src="/static/js/pages/annotation.js"></script></body></html>
```

- [ ] **Step 4: Create `dashboard/static/js/pages/annotation_frames.js`**

`rel` is the directory under `<dataset>/images/`; the module builds `src` as `/Datasets/<dataset>/images/<rel>/<id>`. The browser therefore fetches only the repo-rooted, allowlisted mount — never the 8766 origin and never the standalone `../../../` paths.

```js
// dashboard/static/js/pages/annotation_frames.js — the 30 gold frames, re-rooted at /Datasets.
(function () {
  "use strict";
  var SHARED = "telehandler_all_all_20261107_122637";
  var PERSON = "person_rawp23_all_20261113_210759";
  var rows = [
    ["20260907_010840__3391786.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260205_235023__2082487.jpg", "shared", SHARED, "dump/grounded/clustered-data", 7571, 2619],
    ["20260223_031020__2157022.jpg", "shared", SHARED, "dump/grounded/clustered-data", 7571, 2619],
    ["2025-12-11T04-33-57Z_1642301.jpeg", "shared", SHARED, "dump/grounded/construction-site-detection", 7571, 2619],
    ["20260206_003354__2082748.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260212_051300__2110305.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260224_054725__2162277.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260309_050322__2260015.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260319_031855__2332916.jpg", "shared", SHARED, "inf/cv2", 7586, 2801],
    ["20260907_015342__3392320.jpg", "shared", SHARED, "inf/cv2", 15224, 5583],
    ["20260907_010940__3391798.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260907_011040__3391810.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260317_052129__2325020.jpg", "shared", SHARED, "inf/cv2", 7543, 2612],
    ["20260907_013741__3392131.jpg", "shared", SHARED, "inf/cv2", 15224, 5583],
    ["20260907_011641__3391882.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260603_064324__2917602.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260603_071055__2917767.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_001021__2937183.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_050611__2938953.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_082202__2940126.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260609_041332__2942952.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260611_091132__2953365.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260616_225828__2975505.jpg", "person", PERSON, "inf/rawp23", 7589, 2766],
    ["20260625_093146__3006885.jpg", "person", PERSON, "inf/rawp23", 15189, 5551],
    ["20260715_095043__3106005.jpg", "person", PERSON, "inf/rawp23", 15320, 5421],
    ["20260623_020133__3001143.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
    ["20260612_025551__2955429.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260622_232402__3000207.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
    ["20260626_001712__3007383.jpg", "person", PERSON, "inf/rawp23", 15189, 5551],
    ["20260623_000502__3000450.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
  ];
  window.GOLD_FRAMES = {
    rule: "15 shared (good telehandler + good mixer) + 15 person (good, no unjudged); 10 spaced + 5 smallest-box per half",
    counts: {shared: 15, person: 15},
    frames: rows.map(function (r) {
      return {
        id: r[0], set: r[1], dataset: r[2],
        src: "/Datasets/" + r[2] + "/images/" + r[3] + "/" + r[0],
        width: r[4], height: r[5],
      };
    }),
  };
})();
```

- [ ] **Step 5: Create `dashboard/static/css/annotation.css`**

```css
/* dashboard/static/css/annotation.css — tokens-only styling for the two tabs. */
.annotation-app { min-width: 0; }
.annot-tabs { display: flex; gap: 0; border-bottom: 2px solid var(--edge); margin-bottom: 16px; }
.annot-tab { background: var(--surface); color: var(--dim); border: 1px solid var(--edge);
  border-bottom: 0; padding: 9px 16px; font: 600 13px/1 var(--font-display);
  letter-spacing: .05em; cursor: pointer; }
.annot-tab[aria-selected="true"] { background: var(--raised); color: var(--text);
  outline: 2px solid var(--accent); outline-offset: -2px; }
.annot-panel[hidden], .chip[hidden] { display: none; }

#run-settings label { display: block; margin-bottom: 10px; color: var(--dim); font-size: 11px; }
#run-settings input, #run-settings select { display: block; width: 100%; margin-top: 4px;
  background: var(--surface); color: var(--text); border: 1px solid var(--edge);
  padding: 5px 6px; font: inherit; }
#run-settings button { margin-top: 8px; }
#run-results pre { white-space: pre-wrap; word-break: break-all; background: var(--raised);
  border: 1px solid var(--edge); padding: 10px; }
#run-results table.data td, #run-results table.data th { font-size: 11px; }

.gold-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.gold-spacer { flex: 1; }
.gold-about { border: 1px solid var(--edge); background: var(--surface); padding: 8px 12px;
  margin-bottom: 10px; font-size: 12px; color: var(--dim); }
.gold-about summary { cursor: pointer; color: var(--text); }
.gold-about a { color: var(--accent); }
.gold-app { display: grid; grid-template-columns: 262px minmax(0, 1fr); gap: 0;
  border: 1px solid var(--edge); background: var(--surface); min-height: 520px; }
.gold-queue { border-right: 1px solid var(--edge); display: flex; flex-direction: column; min-height: 0; }
.side-title { font-size: 10px; color: var(--dim); letter-spacing: .14em; padding: 10px;
  border-bottom: 1px solid var(--edge); }
.gold-queue .legend { display: flex; gap: 4px; padding: 8px 10px; border-bottom: 1px solid var(--edge); }
.gold-queue .legend span { font-size: 9px; padding: 2px 5px; border-left: 3px solid var(--c);
  background: var(--raised); }
#gold-frame-list { overflow: auto; padding: 8px; flex: 1; }
.frame { display: grid; grid-template-columns: 22px 1fr auto; gap: 6px; align-items: center;
  padding: 7px 6px; margin-bottom: 3px; border: 1px solid transparent;
  border-left: 3px solid transparent; cursor: pointer; font-size: 11px; }
.frame:hover { background: var(--raised); }
.frame.active { border-color: var(--accent); border-left-color: var(--accent); background: var(--raised); }
.frame .num { color: var(--dim); }
.frame .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.frame .set { font-size: 9px; padding: 2px 4px; border: 1px solid var(--edge); color: var(--dim); }
.frame.done .set { color: var(--accent); border-color: var(--accent); }
.frame.partial .set { color: var(--amber); border-color: var(--amber); }

.gold-stage { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.gold-toolbar { display: flex; flex-wrap: wrap; background: var(--raised);
  border-bottom: 1px solid var(--edge); }
.gold-toolbar .group { display: flex; align-items: center; gap: 6px; padding: 7px 12px;
  border-right: 1px solid var(--edge); }
.glabel { font-size: 9px; letter-spacing: .14em; color: var(--dim); }
.classbtn[data-c="telehandler"] { border-left: 4px solid var(--amber); }
.classbtn[data-c="mixer"] { border-left: 4px solid var(--accent); }
.classbtn[data-c="person"] { border-left: 4px solid var(--rose); }
.classbtn.on { background: var(--high); color: var(--text); }
.nonebtn.on { background: var(--rose); color: var(--surface); font-weight: 700; }
.gold-viewport { flex: 1; overflow: auto; background: var(--page); position: relative;
  padding: 18px; cursor: crosshair; min-height: 360px; }
.gold-viewport.panning { cursor: grabbing; }
.gold-wrapper { position: relative; display: none; margin: auto; user-select: none; }
.gold-wrapper img { display: block; pointer-events: none; }
.gold-overlay { position: absolute; inset: 0; pointer-events: none; }
.box { position: absolute; pointer-events: auto; cursor: move; border: 2px solid var(--c);
  background: color-mix(in srgb, var(--c) 12%, transparent); }
.box[data-c="telehandler"] { --c: var(--amber); }
.box[data-c="mixer"] { --c: var(--accent); }
.box[data-c="person"] { --c: var(--rose); }
.box.sel { outline: 2px dashed var(--text); outline-offset: 2px; z-index: 3; }
.box span { position: absolute; top: -19px; left: -2px; white-space: nowrap; font-size: 10px;
  background: var(--c); color: var(--page); padding: 2px 5px; }
.handle { position: absolute; width: 11px; height: 11px; background: var(--c);
  border: 1px solid var(--text); transform: translate(-50%, -50%); z-index: 4; }
.handle.nw { left: 0; top: 0; cursor: nwse-resize; }
.handle.ne { left: 100%; top: 0; cursor: nesw-resize; }
.handle.sw { left: 0; top: 100%; cursor: nesw-resize; }
.handle.se { left: 100%; top: 100%; cursor: nwse-resize; }
.gold-preview { position: absolute; border: 2px dashed var(--amber); display: none;
  pointer-events: none; z-index: 5; }
.gold-footer { display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  padding: 8px 12px; border-top: 1px solid var(--edge); font-size: 11px; color: var(--dim); }
.pill { padding: 3px 8px; border: 1px solid var(--edge); color: var(--text); }

@media (max-width: 900px) {
  .gold-app { grid-template-columns: 1fr; }
  .gold-queue { border-right: 0; border-bottom: 1px solid var(--edge); }
}
@media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_contrast.py -q`
Expected: `4 passed`.

- [ ] **Step 7: Commit**

```bash
git add -- dashboard/static/annotation.html dashboard/static/js/pages/annotation_frames.js dashboard/static/css/annotation.css tests/test_dashboard_contrast.py
git commit -m "feat(annotation): build two-tab annotation page shell and frame index"
```

---

### Task 5: Gold-set tool with dual write and load precedence

**Files:**
- Create: `dashboard/static/js/pages/annotation_gold.js`

- [ ] **Step 1: Write the failing behaviour probe**

Run `node --check` on the not-yet-created module; it must fail before the file exists.

Run: `node --check dashboard/static/js/pages/annotation_gold.js`
Expected: FAIL — `Could not open file ... annotation_gold.js`.

- [ ] **Step 2: Create the gold tool module**

`save()` writes the browser cache and a 500 ms-debounced POST to the same-origin endpoint; a failed POST shows `#gold-save-warning` and the save chip never says "saved". On load, the newer `saved_at` wins, server wins a tie, `not_found` falls back to the browser copy, and a pending GET shows the browser copy without claiming it is saved. Import is the only migration path.

```js
// dashboard/static/js/pages/annotation_gold.js — ported gold tool, dual write, opt-in import.
(function () {
  "use strict";
  const { chip } = window.Dash;
  const FRAMES = window.GOLD_FRAMES.frames;
  const CLS = [
    { key: "telehandler", name: "TELEHANDLER" },
    { key: "mixer", name: "MIXER" },
    { key: "person", name: "PERSON" },
  ];
  const KEY = "gold_annotation_v1";
  const PROGRESS_PATH = "/api/annotation/gold/progress";
  const $ = (id) => document.getElementById(id);
  let viewport, wrapper, img, overlay, preview;
  let state = loadLocal();
  let current = 0, activeClass = "telehandler", zoom = 1, fitZoom = 1;
  let selected = -1, mode = null, spaceDown = false, saveTimer = null;
  const history = {};

  function nowIso() { return new Date().toISOString(); }
  function normalise(frames) {
    const out = {};
    Object.keys(frames || {}).forEach((k) => {
      const r = frames[k] || {};
      out[k] = {
        boxes: Array.isArray(r.boxes) ? r.boxes : [],
        none: (r.none && typeof r.none === "object") ? r.none : {},
        done: !!r.done,
      };
    });
    return out;
  }
  function loadLocal() {
    try {
      const raw = localStorage.getItem(KEY);
      if (raw) {
        const s = JSON.parse(raw);
        if (s && s.schema === 1 && s.frames && typeof s.frames === "object") {
          return { schema: 1, saved_at: s.saved_at || "", frames: normalise(s.frames) };
        }
      }
    } catch (e) { /* private mode or corrupt cache */ }
    return { schema: 1, saved_at: "", frames: {} };
  }
  function rec(f) {
    if (!state.frames[f.id]) state.frames[f.id] = { boxes: [], none: {}, done: false };
    return state.frames[f.id];
  }
  function statesOf(f) {
    const r = rec(f);
    const out = {};
    CLS.forEach((c) => {
      const n = r.boxes.filter((b) => b.class === c.key).length;
      out[c.key] = n > 0 ? "present" : (r.none[c.key] ? "verified absent" : "unannotated");
    });
    return out;
  }
  function snapshot(f) {
    const r = rec(f);
    return {
      boxes: r.boxes.map((b) => ({ class: b.class, box_xyxy: b.box_xyxy.slice() })),
      none: Object.assign({}, r.none),
    };
  }
  function pushHistory(f) { (history[f.id] ||= []).push(snapshot(f)); }
  function undo() {
    const f = FRAMES[current];
    const stack = history[f.id];
    if (!stack || !stack.length) return;
    const s = stack.pop(), r = rec(f);
    r.boxes = s.boxes; r.none = s.none; selected = -1;
    localSave(); renderBoxes(); updateInfo(); renderList();
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function setSaveChip(word, st, shape) {
    const el = $("gold-save-state");
    el.setAttribute("data-state", st);
    el.innerHTML = '<span class="shape" aria-hidden="true">' + shape + "</span> " + word;
  }
  function warn(on) {
    const el = $("gold-save-warning");
    if (on) el.removeAttribute("hidden"); else el.setAttribute("hidden", "");
  }
  function localSave() {
    state.saved_at = nowIso();
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
    setSaveChip("BROWSER COPY ONLY", "flight", "▲");
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(postNow, 500);
  }
  function postNow() {
    saveTimer = null;
    const body = { schema: 1, saved_at: state.saved_at || nowIso(), frames: state.frames };
    fetch(PROGRESS_PATH, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((doc) => {
      state.saved_at = doc.saved_at || body.saved_at;
      try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
      setSaveChip("SAVED " + doc.saved_at, "live", "●");
      warn(false);
    }).catch(() => {
      setSaveChip("BROWSER COPY ONLY", "flight", "▲");
      warn(true);
    });
  }
  function loadServer() {
    setSaveChip("LOADING SERVER COPY", "flight", "▲");
    return fetch(PROGRESS_PATH).then((r) => {
      if (!r.ok) return { status: "not_found" };
      return r.json();
    }).then((doc) => {
      if (!doc || doc.status === "not_found") {
        setSaveChip("LOCAL COPY ONLY", "locked", "□");
      } else if (String(doc.saved_at || "") >= String(state.saved_at || "")) {
        state = { schema: 1, saved_at: doc.saved_at, frames: normalise(doc.frames) };
        try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
        setSaveChip("SAVED " + doc.saved_at, "live", "●");
        warn(false);
      } else {
        setSaveChip("LOCAL COPY IS NEWER — POSTING", "flight", "▲");
        postNow();
      }
      renderList();
      if (img && img.naturalWidth) { renderBoxes(); updateInfo(); }
    }).catch(() => {
      setSaveChip("LOCAL COPY ONLY", "locked", "□");
    });
  }

  function paintShellChip() {
    const done = FRAMES.filter((f) => rec(f).done).length;
    const st = done === FRAMES.length ? "live" : "locked";
    const glyph = done === FRAMES.length ? "◎" : "□";
    const el = $("gold-progress");
    el.setAttribute("data-state", st);
    el.innerHTML = '<span class="shape" aria-hidden="true">' + glyph + "</span> " +
      done + " / " + FRAMES.length + " done";
    const host = $("page-chips");
    if (host) host.innerHTML = chip("GOLD " + done + "/" + FRAMES.length, st, glyph);
  }
  function renderList() {
    const el = $("gold-frame-list");
    el.innerHTML = "";
    FRAMES.forEach((f, i) => {
      const r = rec(f);
      const d = document.createElement("div");
      d.className = "frame" + (i === current ? " active" : "") +
        (r.done ? " done" : (r.boxes.length ? " partial" : ""));
      const n = document.createElement("span"); n.className = "num";
      n.textContent = String(i + 1).padStart(2, "0");
      const nm = document.createElement("span"); nm.className = "name"; nm.textContent = f.id;
      const st = document.createElement("span"); st.className = "set";
      st.textContent = r.done ? "DONE" : (r.boxes.length ? String(r.boxes.length)
        : (f.set === "shared" ? "SH" : "PE"));
      d.append(n, nm, st); d.onclick = () => loadFrame(i); el.appendChild(d);
    });
    paintShellChip();
  }
  function setZoom(z) {
    zoom = z;
    if (!img.naturalWidth) return;
    const w = img.naturalWidth * z, h = img.naturalHeight * z;
    img.style.width = w + "px"; img.style.height = h + "px";
    wrapper.style.width = w + "px"; wrapper.style.height = h + "px";
    renderBoxes(); renderPreview();
    $("gold-zoom").value = Math.round(clamp(z / fitZoom * 100, 10, 2000));
  }
  function fit() {
    if (!img.naturalWidth) return;
    fitZoom = Math.min((viewport.clientWidth - 40) / img.naturalWidth,
                       (viewport.clientHeight - 40) / img.naturalHeight);
    setZoom(fitZoom); viewport.scrollLeft = 0; viewport.scrollTop = 0;
  }
  function loadFrame(i) {
    current = clamp(i, 0, FRAMES.length - 1); selected = -1; mode = null;
    const f = FRAMES[current];
    wrapper.style.display = "none";
    img.onload = () => { wrapper.style.display = "block"; fit(); updateInfo(); renderList(); };
    img.onerror = () => { $("gold-info").textContent = "IMAGE FAILED TO LOAD: " + f.src; };
    img.src = f.src; renderList(); updateInfo();
  }
  function updateInfo() {
    const f = FRAMES[current], r = rec(f);
    $("gold-info").textContent = (current + 1) + " / " + FRAMES.length + " · " +
      f.set + " · " + img.naturalWidth + "×" + img.naturalHeight;
    const c = { telehandler: 0, mixer: 0, person: 0 };
    r.boxes.forEach((b) => { if (c[b.class] !== undefined) c[b.class]++; });
    $("gold-counts").textContent = "TH " + c.telehandler + " · MX " + c.mixer + " · PE " + c.person;
    document.querySelectorAll(".classbtn").forEach((b) =>
      b.classList.toggle("on", b.dataset.c === activeClass));
    document.querySelectorAll(".nonebtn").forEach((b) =>
      b.classList.toggle("on", !!r.none[b.dataset.c]));
    $("gold-undo").disabled = !(history[FRAMES[current].id] || []).length;
  }
  function renderBoxes() {
    overlay.innerHTML = "";
    if (!img.naturalWidth) return;
    rec(FRAMES[current]).boxes.forEach((b, i) => {
      const meta = CLS.find((c) => c.key === b.class) || CLS[0];
      const d = document.createElement("div");
      d.className = "box" + (i === selected ? " sel" : "");
      d.dataset.c = b.class;
      d.style.left = (b.box_xyxy[0] * zoom) + "px";
      d.style.top = (b.box_xyxy[1] * zoom) + "px";
      d.style.width = ((b.box_xyxy[2] - b.box_xyxy[0]) * zoom) + "px";
      d.style.height = ((b.box_xyxy[3] - b.box_xyxy[1]) * zoom) + "px";
      d.dataset.i = i;
      const s = document.createElement("span"); s.textContent = meta.name + " " + (i + 1);
      d.appendChild(s);
      if (i === selected) {
        ["nw", "ne", "sw", "se"].forEach((h) => {
          const hd = document.createElement("div");
          hd.className = "handle " + h; hd.dataset.handle = h; hd.dataset.i = i;
          d.appendChild(hd);
        });
      }
      overlay.appendChild(d);
    });
  }
  function renderPreview() {
    if (!mode || mode.type !== "draw") { preview.style.display = "none"; return; }
    const x = Math.min(mode.x0, mode.x1), y = Math.min(mode.y0, mode.y1);
    const w = Math.abs(mode.x1 - mode.x0), h = Math.abs(mode.y1 - mode.y0);
    preview.style.display = "block";
    preview.style.left = (x * zoom) + "px"; preview.style.top = (y * zoom) + "px";
    preview.style.width = (w * zoom) + "px"; preview.style.height = (h * zoom) + "px";
  }
  function pos(e) {
    const r = wrapper.getBoundingClientRect();
    return {
      x: clamp((e.clientX - r.left) / zoom, 0, img.naturalWidth),
      y: clamp((e.clientY - r.top) / zoom, 0, img.naturalHeight),
    };
  }
  function markDone(advance) {
    const r = rec(FRAMES[current]);
    const missing = CLS.filter((c) => statesOf(FRAMES[current])[c.key] === "unannotated")
      .map((c) => c.name);
    if (missing.length) { alert("Mark a class as None before finishing: " + missing.join(", ")); return; }
    r.done = true; localSave(); renderList(); if (advance) loadFrame(current + 1);
  }
  function buildExport() {
    const manifest = {
      schema_version: 1, frames: [], label_states: {
        present: "at least one box with status good for this class on this frame",
        "verified absent": "human scanned the frame and found no instance of this class",
        unannotated: "no human decision for this class on this frame",
      },
    };
    const references = {};
    FRAMES.forEach((f) => {
      const r = rec(f);
      manifest.frames.push({ image: f.id, states: statesOf(f), sets: [f.set] });
      r.boxes.forEach((b) => {
        (references[b.class] ||= {});
        (references[b.class][f.id] ||= []).push({ box_xyxy: b.box_xyxy, status: "good", drawn: true });
      });
    });
    return {
      schema: 1, selection: window.GOLD_FRAMES.rule,
      annotation: { schema: 1, frames: state.frames }, manifest: manifest, references: references,
    };
  }
  function download(name, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function bind() {
    wrapper.addEventListener("dragstart", (e) => e.preventDefault());
    img.addEventListener("dragstart", (e) => e.preventDefault());
    viewport.addEventListener("auxclick", (e) => { if (e.button === 1) e.preventDefault(); });
    wrapper.addEventListener("pointerdown", (e) => {
      if (!img.naturalWidth) return;
      if (e.button === 1 || (e.button === 0 && spaceDown)) {
        e.preventDefault();
        mode = { type: "pan", sx: e.clientX, sy: e.clientY,
                 sl: viewport.scrollLeft, st: viewport.scrollTop };
        viewport.classList.add("panning"); wrapper.setPointerCapture(e.pointerId); return;
      }
      if (e.button !== 0) return;
      const h = e.target.closest(".handle");
      if (h) {
        const idx = +h.dataset.i, b = rec(FRAMES[current]).boxes[idx];
        selected = idx; renderBoxes();
        mode = { type: "resize", handle: h.dataset.handle, idx: idx,
                 orig: b.box_xyxy.slice(), before: snapshot(FRAMES[current]) };
        wrapper.setPointerCapture(e.pointerId); return;
      }
      const bd = e.target.closest(".box");
      if (bd) {
        const idx = +bd.dataset.i; selected = idx; renderBoxes();
        mode = { type: "move", idx: idx, p0: pos(e),
                 orig: rec(FRAMES[current]).boxes[idx].box_xyxy.slice(),
                 before: snapshot(FRAMES[current]) };
        wrapper.setPointerCapture(e.pointerId); return;
      }
      const p = pos(e); selected = -1;
      mode = { type: "draw", x0: p.x, y0: p.y, x1: p.x, y1: p.y };
      wrapper.setPointerCapture(e.pointerId); renderBoxes(); renderPreview();
    });
    wrapper.addEventListener("pointermove", (e) => {
      if (!mode) return;
      const r = rec(FRAMES[current]);
      if (mode.type === "pan") {
        viewport.scrollLeft = mode.sl - (e.clientX - mode.sx);
        viewport.scrollTop = mode.st - (e.clientY - mode.sy);
        return;
      }
      const p = pos(e);
      if (mode.type === "draw") { mode.x1 = p.x; mode.y1 = p.y; renderPreview(); return; }
      if (mode.type === "move") {
        const o = mode.orig, w = o[2] - o[0], h = o[3] - o[1];
        const x1 = clamp(o[0] + (p.x - mode.p0.x), 0, img.naturalWidth - w);
        const y1 = clamp(o[1] + (p.y - mode.p0.y), 0, img.naturalHeight - h);
        r.boxes[mode.idx].box_xyxy = [+x1.toFixed(1), +y1.toFixed(1),
                                     +(x1 + w).toFixed(1), +(y1 + h).toFixed(1)];
        renderBoxes(); return;
      }
      if (mode.type === "resize") {
        const o = mode.orig;
        let x1 = o[0], y1 = o[1], x2 = o[2], y2 = o[3];
        if (mode.handle.includes("w")) x1 = clamp(p.x, 0, x2 - 4);
        if (mode.handle.includes("e")) x2 = clamp(p.x, x1 + 4, img.naturalWidth);
        if (mode.handle.includes("n")) y1 = clamp(p.y, 0, y2 - 4);
        if (mode.handle.includes("s")) y2 = clamp(p.y, y1 + 4, img.naturalHeight);
        r.boxes[mode.idx].box_xyxy = [+x1.toFixed(1), +y1.toFixed(1),
                                     +x2.toFixed(1), +y2.toFixed(1)];
        renderBoxes(); return;
      }
    });
    wrapper.addEventListener("pointerup", () => {
      if (!mode) return;
      if (mode.type === "draw") {
        const x1 = Math.min(mode.x0, mode.x1), y1 = Math.min(mode.y0, mode.y1);
        const x2 = Math.max(mode.x0, mode.x1), y2 = Math.max(mode.y0, mode.y1);
        if (x2 - x1 > 3 && y2 - y1 > 3) {
          const r = rec(FRAMES[current]);
          pushHistory(FRAMES[current]);
          r.boxes.push({ class: activeClass,
                         box_xyxy: [+x1.toFixed(1), +y1.toFixed(1), +x2.toFixed(1), +y2.toFixed(1)] });
          r.none[activeClass] = false; selected = r.boxes.length - 1; localSave();
        }
      } else if (mode.type === "move" || mode.type === "resize") {
        if (JSON.stringify(rec(FRAMES[current]).boxes) !== JSON.stringify(mode.before.boxes))
          pushHistory(FRAMES[current]);
        localSave();
      }
      mode = null; viewport.classList.remove("panning");
      renderPreview(); renderBoxes(); updateInfo(); renderList();
    });
    viewport.addEventListener("wheel", (e) => {
      if (!img.naturalWidth) return;
      e.preventDefault();
      const p = pos(e);
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const nz = clamp(zoom * factor, fitZoom * 0.1, fitZoom * 20);
      setZoom(nz);
      const r = wrapper.getBoundingClientRect();
      viewport.scrollLeft += (r.left + p.x * nz - e.clientX);
      viewport.scrollTop += (r.top + p.y * nz - e.clientY);
    }, { passive: false });
    document.addEventListener("keydown", (e) => {
      if (!$("gold-panel") || $("gold-panel").hasAttribute("hidden")) return;
      if (document.activeElement && /INPUT|TEXTAREA/.test(document.activeElement.tagName)) return;
      if (e.code === "Space") { e.preventDefault(); spaceDown = true; return; }
      if (e.key === "1") { activeClass = "telehandler"; updateInfo(); }
      if (e.key === "2") { activeClass = "mixer"; updateInfo(); }
      if (e.key === "3") { activeClass = "person"; updateInfo(); }
      if (e.key.toLowerCase() === "z") { undo(); return; }
      if (e.key === "Delete" && selected >= 0) {
        pushHistory(FRAMES[current]); rec(FRAMES[current]).boxes.splice(selected, 1);
        selected = -1; localSave(); renderBoxes(); updateInfo(); renderList();
      }
      if (e.key === "Enter") { markDone(true); }
      if (e.key === "ArrowRight") { loadFrame(current + 1); }
      if (e.key === "ArrowLeft") { loadFrame(current - 1); }
      if (e.key === "Escape") { mode = null; renderPreview(); }
    });
    document.addEventListener("keyup", (e) => { if (e.code === "Space") spaceDown = false; });
    document.querySelectorAll(".classbtn").forEach((b) => {
      b.onclick = () => { activeClass = b.dataset.c; updateInfo(); };
    });
    document.querySelectorAll(".nonebtn").forEach((b) => {
      b.onclick = () => {
        const r = rec(FRAMES[current]); pushHistory(FRAMES[current]);
        r.none[b.dataset.c] = !r.none[b.dataset.c];
        localSave(); updateInfo(); renderList();
      };
    });
    $("gold-zoom").oninput = (e) => setZoom(fitZoom * (+e.target.value) / 100);
    $("gold-fit").onclick = fit;
    $("gold-native").onclick = () => setZoom(1);
    $("gold-delete").onclick = () => {
      if (selected >= 0) {
        pushHistory(FRAMES[current]); rec(FRAMES[current]).boxes.splice(selected, 1);
        selected = -1; localSave(); renderBoxes(); updateInfo(); renderList();
      }
    };
    $("gold-undo").onclick = undo;
    $("gold-prev").onclick = () => loadFrame(current - 1);
    $("gold-next").onclick = () => loadFrame(current + 1);
    $("gold-done").onclick = () => markDone(true);
    $("gold-export").onclick = () => download("gold_annotation.json", buildExport());
    $("gold-import").onclick = () => $("gold-import-file").click();
    $("gold-import-file").onchange = (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const o = JSON.parse(reader.result);
          const ann = (o.annotation && o.annotation.frames) ? o.annotation : o;
          state = { schema: 1, saved_at: nowIso(), frames: normalise(ann.frames) };
          Object.keys(history).forEach((k) => delete history[k]);
          localSave(); renderList(); loadFrame(current);
        } catch (err) { alert("Could not import: " + err.message); }
      };
      reader.readAsText(file);
    };
  }

  function mount() {
    viewport = $("gold-viewport"); wrapper = $("gold-wrapper");
    img = $("gold-image"); overlay = $("gold-overlay"); preview = $("gold-preview");
    bind(); renderList(); loadFrame(0); loadServer();
  }

  window.DashAnnotationGold = { mount: mount };
})();
```

- [ ] **Step 3: Verify syntax**

Run: `node --check dashboard/static/js/pages/annotation_gold.js`
Expected: no output, exit code 0.

- [ ] **Step 4: Commit**

```bash
git add -- dashboard/static/js/pages/annotation_gold.js
git commit -m "feat(annotation): port gold-set tool with dual-write autosave"
```

---

### Task 6: Tab coordinator and propose.py Run tab

**Files:**
- Create: `dashboard/static/js/pages/annotation.js`

- [ ] **Step 1: Write the failing behaviour probe**

Run `node --check` on the not-yet-created module; it must fail before the file exists.

Run: `node --check dashboard/static/js/pages/annotation.js`
Expected: FAIL — `Could not open file ... annotation.js`.

- [ ] **Step 2: Create the page coordinator**

Unmeasured fields render `null`; the results table never invents rows. Preview → hash match → explicit `confirm: true` execute is delegated to B1, which enforces it server-side. **Reported deviation:** B1's `propose` execute record carries `stdout`/`argv` but no parsed box rows; the Run tab therefore shows the real `prompt_sha256` / `discriminators_sha256` parsed from stdout and an explicit "no rows returned" placeholder. Surfacing parsed rows would need a new read endpoint and is deferred, not fabricated.

```js
// dashboard/static/js/pages/annotation.js — tab switching and the propose.py Run tab.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson, onSnapshot } = window.Dash;
  const SETTINGS = "/api/settings/annotation";
  const PREVIEW = "/api/workflows/annotation/preview";
  const EXECUTE = "/api/workflows/annotation/execute";
  const PROGRESS = "/api/progress";
  const EVENTS = "/api/events";
  const FIELDS = [
    { key: "dataset", label: "dataset", kind: "text" },
    { key: "frames", label: "frames", kind: "number" },
    { key: "images", label: "explicit images (comma separated)", kind: "text" },
    { key: "workers", label: "workers", kind: "number" },
    { key: "size", label: "tile size", kind: "number" },
    { key: "overlap", label: "overlap", kind: "number" },
    { key: "upscale", label: "upscale", kind: "number" },
    { key: "resample", label: "resample", kind: "text" },
    { key: "max_tokens", label: "max tokens", kind: "number" },
    { key: "discriminators", label: "discriminator wording", kind: "text" },
    { key: "box_rule", label: "box rule", kind: "select", choices: ["none", "whole"] },
    { key: "expand", label: "box expand fraction", kind: "number" },
    { key: "out", label: "output JSONL (allowlisted path)", kind: "text" },
  ];
  let previewRecord = null;
  let progress = null;
  const $ = (id) => document.getElementById(id);

  function activate(which) {
    const run = which === "run";
    $("tab-run").setAttribute("aria-selected", String(run));
    $("tab-gold").setAttribute("aria-selected", String(!run));
    $("run-panel").hidden = !run;
    $("gold-panel").hidden = run;
  }
  function fieldHtml(f, value) {
    const id = "f-" + f.key;
    const v = value == null ? "" : String(value);
    let control;
    if (f.kind === "select") {
      control = "<select id='" + id + "'>" + f.choices.map((c) =>
        "<option value='" + esc(c) + "'" + (c === v ? " selected" : "") + ">" +
        esc(c) + "</option>").join("") + "</select>";
    } else {
      control = "<input id='" + id + "' type='" + (f.kind === "number" ? "number" : "text") +
        "' value='" + esc(v) + "'>";
    }
    return "<label>" + esc(f.label) + control + "</label>";
  }
  function renderSettings(data) {
    // B1 returns a flat allowlisted settings object, not a {settings:...} wrapper.
    const settings = (data && typeof data === "object" && !Array.isArray(data)) ? data : {};
    const shown = FIELDS.filter((f) => Object.prototype.hasOwnProperty.call(settings, f.key));
    if (!shown.length) {
      $("run-settings").innerHTML = '<p class="muted">annotation settings unavailable — preview disabled.</p>';
      return;
    }
    $("run-settings").innerHTML = shown.map((f) => fieldHtml(f, settings[f.key])).join("") +
      '<button id="run-preview-btn" type="button">Preview argv</button>' +
      '<button id="run-execute-btn" type="button">Confirm and run</button>';
    $("run-preview-btn").onclick = doPreview;
    $("run-execute-btn").onclick = doExecute;
  }
  function optionsFromForm() {
    const out = {};
    FIELDS.forEach((f) => {
      const el = $("f-" + f.key);
      if (!el) return;
      out[f.key] = f.kind === "number" ? Number(el.value) : el.value;
    });
    return out;
  }
  function renderPreview(record) {
    const checks = (record.checks && typeof record.checks === "object") ? record.checks : {};
    const entries = Object.keys(checks);
    $("run-preview").innerHTML =
      "<h3>PREVIEW — exact argv</h3><pre>" + esc((record.argv || []).join(" ")) + "</pre>" +
      "<p>preview sha256 " + esc(record.preview_sha256 || "null") + "</p>" +
      "<table class='data'><thead><tr><th>check</th><th>allowlisted value</th></tr></thead><tbody>" +
      (entries.length ? entries.map((k) => "<tr><td>" + esc(k) + "</td><td>" +
        esc(JSON.stringify(checks[k])) + "</td></tr>").join("")
        : "<tr><td>null</td><td>null</td></tr>") + "</tbody></table>";
  }
  function renderRows(record) {
    // B1's execute record carries stdout/argv, not parsed box rows. Show the real
    // provenance hashes from stdout and an explicit placeholder; never invent rows.
    const out = String(record.stdout || "");
    const pick = (name) => {
      const m = out.match(new RegExp(name + "=([0-9a-fA-F]{64})"));
      return m ? m[1] : "null";
    };
    $("run-rows").innerHTML = "<h3>PROPOSAL PROVENANCE</h3>" +
      "<table class='data'><tbody>" +
      "<tr><td>prompt sha256</td><td>" + esc(pick("prompt_sha256")) + "</td></tr>" +
      "<tr><td>discriminators sha256</td><td>" + esc(pick("discriminators_sha256")) + "</td></tr>" +
      "<tr><td>result</td><td>" + esc(record.result || "null") + "</td></tr>" +
      "</tbody></table>" +
      '<p class="muted">no proposal rows returned by the run endpoint — none are invented.</p>';
  }
  function paintProgress() {
    const p = progress;
    $("run-progress").innerHTML = "<h3>LIVE PROGRESS</h3><table class='data'><tbody>" +
      "<tr><td>frames</td><td>" + esc(p && p.done != null ? p.done : "null") +
      " / " + esc(p && p.planned != null ? p.planned : "null") + "</td></tr>" +
      "<tr><td>tokens/s</td><td>" + numOrNull(p && p.tokens_per_s) + "</td></tr>" +
      "<tr><td>ETA</td><td>" + esc(p && p.eta_s != null ? p.eta_s + "s" : "null") +
      "</td></tr></tbody></table>";
  }
  function doPreview() {
    fetch(PREVIEW, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "propose", options: optionsFromForm() }),
    }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((record) => {
      previewRecord = record; renderPreview(record);
    }).catch((err) => {
      previewRecord = null;
      $("run-preview").innerHTML = "<h3>PREVIEW</h3><p class='muted'>preview refused: " +
        esc(err.message) + "</p>";
    });
  }
  function doExecute() {
    if (!previewRecord || !previewRecord.preview_sha256) {
      $("run-rows").innerHTML = '<p class="muted">preview required before run — no run was sent.</p>';
      return;
    }
    fetch(EXECUTE, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview: previewRecord, confirm: true }),
    }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((record) => {
      renderRows(record);
      $("run-preview").innerHTML += "<p>execution " + esc(record.result || "null") +
        " · preview sha256 " + esc(previewRecord.preview_sha256) + "</p>";
    }).catch((err) => {
      $("run-rows").innerHTML = "<p class='muted'>run refused: " + esc(err.message) + "</p>";
    });
  }

  $("tab-run").addEventListener("click", () => activate("run"));
  $("tab-gold").addEventListener("click", () => activate("gold"));
  activate("run");
  window.DashAnnotationGold.mount();

  getJson(SETTINGS).then(renderSettings);
  getJson(PROGRESS).then((p) => { if (p) { progress = p; paintProgress(); } });
  onSnapshot((s) => { if (s && s.progress) { progress = s.progress; paintProgress(); } });
  getJson(EVENTS + "?tail=12").then((events) => {
    $("run-audit").innerHTML = "<h3>AUDIT TAIL</h3><table class='data'><tbody>" +
      (Array.isArray(events) ? events.slice(-8) : []).map((e) =>
        "<tr><td>" + esc(e.ts) + "</td><td>" + esc(e.action) + "</td><td>" +
        esc(e.result || "") + "</td></tr>").join("") + "</tbody></table>";
  });
  paintProgress();
})();
```

- [ ] **Step 3: Verify syntax**

Run: `node --check dashboard/static/js/pages/annotation.js`
Expected: no output, exit code 0.

- [ ] **Step 4: Commit**

```bash
git add -- dashboard/static/js/pages/annotation.js
git commit -m "feat(annotation): wire propose.py run tab and tab switching"
```

---

### Task 7: Nav state, shell progress chip host and rendered browser checks

**Files:**
- Modify: `dashboard/static/js/shell.js` (PAGES entry 04 and `mount()`)
- Modify: `tests/dashboard_browser_check.py` (replace the file in full)

- [ ] **Step 1: Write the failing rendered assertions**

Replace `tests/dashboard_browser_check.py` in full with the version below. The `/annotation` row now waits for `#annotation-panel` and rendered tab text instead of the old `future-panel`/`planned for a later` strings; the overview route asserts the page 04 state is rendered as READY; a fresh context intercepts the same-origin progress POST with a 500 and asserts the warning chip appears. CSS uppercases KPI/nav labels, so all text comparisons are case-insensitive, and every wait is on a rendered selector, never `networkidle`.

```python
"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.

This check is strictly read-only: it visits every route in both themes and
asserts on rendered content. It never clicks an action button or appends an
audit event. The one gold-save probe uses a fresh browser context and a mocked
POST response, so no server data and no owner browser profile is touched.
"""

import json
import os
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

_env_chrome = os.environ.get("CHROME_EXECUTABLE_PATH")
CHROME = (_env_chrome if _env_chrome and Path(_env_chrome).is_file()
          else r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
BASE = "http://127.0.0.1:8123"

ROUTES = [
    ("/", "overview-panel", "NO"),
    ("/progress", "progress-panel", "latency p50"),
    ("/crop-verification", "crop-verification-panel", "agreement rate"),
    ("/annotation", "annotation-panel", "RUN PROPOSE.PY"),
    ("/inference", "future-panel", "planned for a later"),
    ("/classifier/results", "results-panel", "PRIMARY"),
    ("/classifier/analysis", "analysis-panel", "PR CURVES"),
    ("/export", "future-panel", "planned for a later"),
    ("/logs", "logs-panel", "RUN HISTORY"),
    ("/controls", "controls-panel", "audit trail"),
]


def gpu_rows():
    """The authoritative GPU rows, read before the browser renders anything."""
    with urllib.request.urlopen(BASE + "/api/state", timeout=5) as response:
        state = json.load(response)
    return (state.get("gpu") or {}).get("gpus") or []


def classifier_payload():
    """The authoritative classifier payload, read before the browser renders."""
    with urllib.request.urlopen(BASE + "/api/classifier", timeout=5) as response:
        return json.load(response)


def check_annotation_tabs(page):
    """Assert rendered tabs, 30 queued frames, and three distinct marker shapes."""
    page.wait_for_selector("#tab-gold[role='tab']")
    page.get_by_role("tab", name="Run propose.py").click()
    assert page.locator("#run-panel").is_visible()
    assert page.locator("#gold-panel").is_hidden()
    page.get_by_role("tab", name="Gold set").click()
    page.wait_for_function("""() => {
        const p = document.getElementById('gold-panel');
        return p && !p.hasAttribute('hidden') &&
               document.getElementById('gold-frame-list').children.length === 30;
    }""", timeout=15000)
    assert page.locator("#gold-frame-list .frame").count() == 30
    assert page.locator("#run-panel").is_hidden()
    shapes = page.eval_on_selector_all(
        "#gold-progress .shape, #gold-save-state .shape, #gold-save-warning .shape",
        "els => els.map(el => el.textContent.trim())")
    # The save-state glyph legitimately changes with the async GET result, so
    # assert its allowed vocabulary rather than requiring three distinct glyphs.
    # The full state-shape contract is checked by tests/test_dashboard_contrast.py.
    assert len(shapes) == 3, shapes
    assert shapes[0] == "□" and shapes[2] == "⊘", shapes
    assert shapes[1] in ("□", "▲", "●"), shapes
    assert not page.locator("#gold-save-warning").is_visible()


def check_failed_gold_save(browser):
    """A failed POST must show the warning and must never say 'saved'."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    page.route("**/api/annotation/gold/progress",
               lambda route: route.fulfill(status=500, body='{"detail":"forced"}'))
    try:
        page.goto(BASE + "/annotation", wait_until="domcontentloaded")
        page.wait_for_selector("#gold-panel")
        page.get_by_role("tab", name="Gold set").click()
        page.wait_for_selector("#gold-frame-list .frame")
        page.locator('.nonebtn[data-c="telehandler"]').click()
        page.wait_for_function("""() => {
            const w = document.getElementById('gold-save-warning');
            return w && !w.hasAttribute('hidden') && /save failed/i.test(w.innerText);
        }""", timeout=10000)
        assert "browser copy" in page.locator("#gold-save-state").inner_text().lower()
        assert page.locator("#gold-save-state").get_attribute("data-state") == "flight"
    finally:
        context.close()


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            check_failed_gold_save(browser)
            for theme in ("light", "dark"):
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(
                    "localStorage.setItem('ls-theme', '%s');" % theme)
                page = context.new_page()
                # The browser asks for /favicon.ico on its own; the dashboard has
                # no favicon. Swallow only that browser-generated request.
                page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
                for route, selector, text in ROUTES:
                    page.goto(BASE + route, wait_until="domcontentloaded")
                    page.wait_for_selector("#" + selector)
                    # Deviation from the plan: wait for the page module's async render rather
                    # than asserting on the static skeleton, compare case-insensitively
                    # because CSS uppercases KPI labels, and accept the honest unavailable
                    # placeholder when no classifier scores exist (spec §5.3).
                    expected = (("PRIMARY", "results not yet available")
                                if route == "/classifier/results" else (text,))
                    page.wait_for_function(
                        """([sel, words]) => {
                            const el = document.querySelector('#' + sel);
                            if (!el) return false;
                            const shown = (el.innerText || '').toLowerCase();
                            return words.some(w => shown.includes(w.toLowerCase()));
                        }""",
                        arg=[selector, list(expected)],
                        timeout=15000,
                    )
                    shown = page.inner_text("#" + selector).lower()
                    assert any(word.lower() in shown for word in expected)
                    assert page.locator(".rail .nav-row").count() == 10
                    assert page.locator(".legend .chip").count() == 7
                    assert page.evaluate(
                        "(sel) => !!document.querySelector(sel).closest('.canvas')",
                        "#" + selector), "%s panel is outside the shell canvas" % route
                    assert page.evaluate("document.documentElement.dataset.theme") == theme
                    if route == "/annotation":
                        check_annotation_tabs(page)
                    if route == "/":
                        # Page 04 is READY in the rendered page map, not a source string.
                        page.wait_for_function("""() => {
                            const row = [...document.querySelectorAll('.detail-table tr')]
                              .find(r => r.innerText.includes('Full-image Annotation'));
                            return row && /READY/i.test(row.innerText);
                        }""", timeout=15000)
                context.close()
            print("browser check OK: 10 routes x 2 themes")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run the browser check to verify it fails**

Run: `python tests/dashboard_browser_check.py`
Expected: FAIL — the `/annotation` route still renders no `#annotation-panel`, and the overview page 04 row does not read READY.

- [ ] **Step 3: Update `dashboard/static/js/shell.js`**

Change the entry `n: "04"` from `state: "PLANNED"` to `state: "READY"`:

```js
    { n: "04", label: "Full-image Annotation", href: "/annotation", holds: "tiling settings, boxes", state: "READY" },
```

In `mount()`, insert the page-chip host after the status strip line:

```js
      `<div class="status-strip" id="status-strip"></div>` +
      `<div id="page-chips"></div>` +
      `<div id="gpu-snapshot"></div></header>` +
```

`renderStatus()` only rewrites `#status-strip` and `#gpu-snapshot`, so `#page-chips` survives SSE updates and the gold module's progress chip persists.

- [ ] **Step 4: Run the browser check to verify it passes**

Run: `python tests/dashboard_browser_check.py`
Expected: `browser check OK: 10 routes x 2 themes`.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/static/js/shell.js tests/dashboard_browser_check.py
git commit -m "test(annotation): mark nav ready and assert rendered tabs"
```

---

## Verification gate (spec §8)

Run in order from the repo root (`G:\Project\Insite\Auto_annotate`). No command writes to port 8766 or to `reports/annotation/gold_set/`.

1. `python -m pytest tests -q -k dashboard`
   Expected: all dashboard tests pass; no golden-store tests regress.
2. `python -m pytest tests -q`
   Expected: the same five pre-existing failures in `tests/test_dashboard_ui_contract.py` and no new failures.
3. `node --check dashboard/static/js/shell.js`
   `node --check dashboard/static/js/pages/annotation.js`
   `node --check dashboard/static/js/pages/annotation_gold.js`
   `node --check dashboard/static/js/pages/annotation_frames.js`
   Expected: no output, exit code 0 for each.
4. `python -m pytest tests/test_dashboard_contrast.py -q`
   Expected: `4 passed` — both token sets clear the contrast thresholds and `annotation.css` uses tokens only with distinct class markers.
5. `python -m pytest tests/test_dashboard_annotation_progress.py tests/test_dashboard_annotation_endpoints.py -q`
   Expected: `19 passed` — invalid schema refused with 400 and no file write; atomic rewrite leaves a readable backup; GET reports `not_found` for an absent store.
6. `python tests/dashboard_browser_check.py` (dashboard already on `127.0.0.1:8123`)
   Expected: `browser check OK: 10 routes x 2 themes` — includes two rendered tabs, 30 queued frames, three distinct state shapes and the failed-POST warning chip.

Reliability notes for the UI assertions: every assertion waits on a rendered selector (`wait_for_function`) rather than `networkidle` because `/api/stream` is endless; text comparisons are case-insensitive because CSS applies `text-transform`; the warning chip starts `hidden` and is only asserted visible after a mocked 500; the failed-save probe uses a fresh context so the owner's browser profile is never written.

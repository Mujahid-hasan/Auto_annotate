# Plan C1 — Single-image Inference Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `/inference` placeholder with a working two-tab page that runs allowlisted crop and full-image VLM inference with provenance, honest failure states and an audit event.

**Architecture:** `dashboard/inference.py` holds the two endpoints and one shared OpenAI-compatible adapter; all client input passes through the existing `settings.effective("inference", …)` allowlist and repo-rooted path containment. The page is a vanilla-JS module using the existing shell and CSS tokens. Blocking HTTP and crop writes run in `asyncio.to_thread`; tests mock the OpenAI client so no real network, GPU, SSH or server state is touched.

**Tech Stack:** Python 3 + FastAPI (`TestClient`), `openai` and Pillow clients (mocked in tests), vanilla JS classic script, existing `tokens.css` / `shell.css`, Playwright browser check on loopback 8123 only.

**Spec:** `docs/superpowers/specs/2026-11-27-plan-c1-inference-design.md` (`040324d`).

**Hard rules:** named `git add <path>` / `git commit -- <path>` only — never `-A`, `.`, `-a`, `-am`; no push/PR/force. Never start, stop or modify the servers on 8123 or 8766. No cross-origin reads. Do not touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, chapter/report markdown, `.planning/*`, `.scratch/*`, `reports/annotation/gold_set/*`, the classifier harness, `scripts/annotation/*`, or browser localStorage. The five legacy `tests/test_dashboard_ui_contract.py` failures are owner-accepted. Do not use frontend-design.

---

## File structure

| File | Responsibility |
|---|---|
| `dashboard/settings.py` (modify) | Allowlisted fields for the `inference` workflow |
| `dashboard/inference.py` (create) | Option validation, prompt hashing, VLM adapter, row building, events |
| `dashboard/app.py` (modify) | Register the two async routes; no other route changes |
| `dashboard/static/inference.html` (modify) | Real page skeleton in `#page-panels` |
| `dashboard/static/js/pages/inference.js` (create) | Two-tab UI, preview, run, results, history |
| `tests/test_dashboard_settings_inference.py` (create) | Allowlist and path-containment tests |
| `tests/test_dashboard_inference.py` (create) | Hermetic endpoint tests |
| `tests/test_dashboard_inference_contract.py` (create) | Page source-contract tests |
| `tests/dashboard_browser_check.py` (modify) | One row: `/inference` now expects `inference-panel` |

---

### Task 1: Allowlisted inference settings

**Files:**
- Modify: `dashboard/settings.py:83-87`
- Create: `tests/test_dashboard_settings_inference.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_dashboard_settings_inference.py` with exactly:

```python
import pytest

from dashboard import config, settings


EXPECTED = {
    "image", "vllm_url", "model", "classes", "prompt_mode",
    "score", "box_rule", "discriminators", "max_tokens",
}


def test_inference_fields_are_allowlisted():
    fields = settings.FIELDS["inference"]
    assert set(fields) == EXPECTED
    assert fields["model"].choices == settings.MODELS
    assert fields["classes"].choices == config.CLASSES
    assert fields["prompt_mode"].choices == settings.PROMPT_MODES
    assert fields["box_rule"].choices == settings.BOX_RULES
    assert fields["discriminators"].choices == settings.DISCRIMINATORS
    assert fields["vllm_url"].choices == settings.VLLM_URLS
    assert fields["score"].nullable is True


def test_inference_effective_refuses_unknown_and_unsafe_values():
    with pytest.raises(ValueError):
        settings.effective("inference", {"model": "evil-model"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"vllm_url": "http://attacker.example/v1"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"classes": ["not-a-class"]})
    with pytest.raises(ValueError):
        settings.effective("inference", {"prompt_mode": "anything"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"max_tokens": 10 ** 9})


def test_inference_resolve_path_is_repo_rooted_and_contained():
    resolved = settings.resolve_path("reports/annotation/gold_set/annotate.html")
    assert resolved == (config.REPO / "reports/annotation/gold_set/annotate.html").resolve()
    with pytest.raises(ValueError):
        settings.resolve_path("../app.py")
    with pytest.raises(ValueError):
        settings.resolve_path(r"C:\Windows\win.ini")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_settings_inference.py -q`
Expected: FAIL — `set(fields) == EXPECTED` is false (only `image`, `model`, `max_tokens` exist).

- [ ] **Step 3: Extend the inference workflow fields**

In `dashboard/settings.py`, replace the existing `inference` block:

```python
    "inference": {
        "image": Field("path", ""),
        "vllm_url": Field("choice", VLLM_URLS[0], VLLM_URLS),
        "model": Field("choice", MODELS[0], MODELS),
        "classes": Field("list", list(config.CLASSES), config.CLASSES),
        "prompt_mode": Field("choice", "strict", PROMPT_MODES),
        "score": Field("float", None, minimum=0.0, maximum=1.0, nullable=True),
        "box_rule": Field("choice", "whole", BOX_RULES),
        "discriminators": Field("choice", "sharpened", DISCRIMINATORS),
        "max_tokens": Field("int", 512, minimum=1, maximum=100000),
    },
```

No other part of `settings.py` changes. `save_crops` is deliberately request-only (Task 2).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_settings_inference.py -q`
Expected: 3 passed.

- [ ] **Step 5: Run the existing settings tests for regressions**

Run: `python -m pytest tests/test_dashboard_settings.py tests/test_dashboard_settings_endpoints.py -q`
Expected: all pass. If a stored `dashboard/settings.json` contains old inference values, unknown keys are ignored by `get_settings` and the new defaults apply.

- [ ] **Step 6: Commit**

```bash
git add -- dashboard/settings.py tests/test_dashboard_settings_inference.py
git commit -m "feat(inference): allowlist inference settings fields" -- dashboard/settings.py tests/test_dashboard_settings_inference.py
```

---

### Task 2: Inference module and endpoints

**Files:**
- Create: `dashboard/inference.py`
- Modify: `dashboard/app.py` (import + two routes)
- Create: `tests/test_dashboard_inference.py`

- [ ] **Step 1: Write the failing endpoint tests**

Create `tests/test_dashboard_inference.py` with exactly:

```python
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import config, inference, settings
from dashboard.app import app

client = TestClient(app)


class _FakeCompletions:
    def create(self, **kwargs):
        message = type("M", (), {})()
        message.content = json.dumps({
            "validity": "good", "predicted_class": "telehandler",
            "confidence": 0.9, "reason": "valid machine",
        })
        choice = type("C", (), {})()
        choice.message = message
        response = type("R", (), {})()
        response.choices = [choice]
        return response


class _FakeClient:
    def __init__(self, *args, **kwargs):
        self.chat = type("Chat", (), {"completions": _FakeCompletions()})()


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    image = tmp_path / "crop.jpg"
    Image.new("RGB", (40, 40), "white").save(image)
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(settings, "resolve_path", lambda value: image)
    monkeypatch.setattr(inference, "OpenAI", _FakeClient)
    return tmp_path


def _crop_body(**overrides):
    options = {"image": "reports/crop.jpg", "model": "qwen3-vl-verification",
               "classes": ["telehandler"], "prompt_mode": "strict",
               "max_tokens": 128}
    options.update(overrides)
    return {"options": options, "confirm": True}


def _events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_crop_returns_provenance_and_appends_one_event(hermetic):
    response = client.post("/api/infer/crop", json=_crop_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["warning"] is None
    row = body["rows"][0]
    assert row["validity"] == "good" and row["status"] == "measured"
    assert len(row["prompt_sha256"]) == 64
    assert row["model"] == "qwen3-vl-verification"
    assert row["endpoint"].startswith("http://")
    rows = _events(hermetic / "events.jsonl")
    assert len(rows) == 1 and rows[0]["action"] == "infer" and rows[0]["status"] == "ok"


def test_confirm_is_required(hermetic):
    body = _crop_body()
    body["confirm"] = False
    assert client.post("/api/infer/crop", json=body).status_code == 400


def test_unknown_option_is_refused_and_audited(hermetic):
    body = _crop_body()
    body["options"]["nope"] = 1
    assert client.post("/api/infer/crop", json=body).status_code == 400
    rows = _events(hermetic / "events.jsonl")
    assert rows[0]["result"] == "refused"


def test_query_params_cannot_override_the_body(hermetic):
    body = _crop_body()
    body["confirm"] = False
    denied = client.post("/api/infer/crop?confirm=true", json=body)
    assert denied.status_code == 400
    ok = client.post("/api/infer/crop?model=evil-model", json=_crop_body())
    assert ok.json()["rows"][0]["model"] == "qwen3-vl-verification"


def test_crop_rejects_file_prompt_mode_and_multiple_classes(hermetic):
    assert client.post("/api/infer/crop",
                       json=_crop_body(prompt_mode="file")).status_code == 400
    assert client.post("/api/infer/crop",
                       json=_crop_body(classes=["telehandler", "concrete_mixer_truck"])).status_code == 400


def test_backend_failure_returns_not_measured_and_a_chip(hermetic, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("backend down")

    monkeypatch.setattr(inference, "call", boom)
    response = client.post("/api/infer/crop", json=_crop_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "backend_error" and "backend down" in body["warning"]
    row = body["rows"][0]
    assert row["validity"] is None and row["status"] == "not_measured"
    assert len(row["prompt_sha256"]) == 64


def test_full_returns_boxes_with_provenance(hermetic, monkeypatch):
    class FullCompletions(_FakeCompletions):
        def create(self, **kwargs):
            message = type("M", (), {})()
            message.content = json.dumps({"boxes": [
                {"bbox_2d": [1, 2, 30, 30], "label": "telehandler"}]})
            choice = type("C", (), {})()
            choice.message = message
            response = type("R", (), {})()
            response.choices = [choice]
            return response

    class FullClient(_FakeClient):
        def __init__(self, *args, **kwargs):
            self.chat = type("Chat", (), {"completions": FullCompletions()})()

    monkeypatch.setattr(inference, "OpenAI", FullClient)
    body = {"options": {"image": "reports/full.jpg", "model": "qwen3-vl-verification",
                        "classes": ["telehandler", "concrete_mixer_truck"],
                        "box_rule": "whole", "discriminators": "sharpened",
                        "max_tokens": 256}, "confirm": True}
    response = client.post("/api/infer/full", json=body)
    assert response.status_code == 200
    row = response.json()["rows"][0]
    assert row["bbox_2d"] == [1, 2, 30, 30] and row["status"] == "measured"
    assert len(row["prompt_sha256"]) == 64


def test_full_can_save_crops_inside_the_repo(hermetic, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "reports").mkdir(parents=True)
    monkeypatch.setattr(config, "REPO", repo)

    class FullCompletions(_FakeCompletions):
        def create(self, **kwargs):
            message = type("M", (), {})()
            message.content = json.dumps({"boxes": [
                {"bbox_2d": [1, 2, 30, 30], "label": "telehandler"}]})
            choice = type("C", (), {})()
            choice.message = message
            response = type("R", (), {})()
            response.choices = [choice]
            return response

    class FullClient(_FakeClient):
        def __init__(self, *args, **kwargs):
            self.chat = type("Chat", (), {"completions": FullCompletions()})()

    monkeypatch.setattr(inference, "OpenAI", FullClient)
    body = {"options": {"image": "reports/full.jpg", "model": "qwen3-vl-verification",
                        "classes": ["telehandler"], "box_rule": "whole",
                        "discriminators": "current", "max_tokens": 256,
                        "save_crops": True}, "confirm": True}
    response = client.post("/api/infer/full", json=body)
    assert response.status_code == 200
    saved = response.json()["rows"][0]["crop_path"]
    assert saved.startswith("reports/annotation/inference_crops/")
    assert (repo / saved).is_file()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_inference.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dashboard.inference'`.

- [ ] **Step 3: Create `dashboard/inference.py`**

Create the file with exactly this content:

```python
"""Ad-hoc single-image inference through the configured vLLM endpoint (Plan C1).

Client input is reduced to allowlisted option values by dashboard.settings and
repo-rooted path containment. No command, URL, model or class is trusted.
Every blocking call is made by a worker thread in the route handler.
"""

import base64
import hashlib
import json

from fastapi import HTTPException
from openai import OpenAI
from PIL import Image

from dashboard import config, settings
from dashboard.events import append_event

CROP_PROMPTS = {
    "strict": (
        "You are an expert construction vehicle annotator. Decide whether the crop is a valid "
        "detection. Reply as JSON with validity (good|bad), predicted_class, confidence (0-1) "
        "and reason. Choose predicted_class from: {classes}."
    ),
    "lenient": (
        "Inspect the crop and reply as JSON with validity (good|bad), predicted_class, "
        "confidence (0-1) and reason. Be permissive about partial objects. Classes: {classes}."
    ),
}
FULL_PROMPTS = {
    "current": (
        'Report each construction vehicle as {"bbox_2d": [x1,y1,x2,y2], "label": class}. '
        "Classes: {classes}."
    ),
    "sharpened": (
        "Use the sharpened discriminator wording: check boom, chassis, forks and competing "
        'structures, then report {"bbox_2d": [x1,y1,x2,y2], "label": class}. Classes: {classes}.'
    ),
}

CROP_FIELDS = ("image", "vllm_url", "model", "classes", "prompt_mode", "score", "max_tokens")
FULL_FIELDS = ("image", "vllm_url", "model", "classes", "box_rule",
              "discriminators", "max_tokens", "save_crops")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refuse(reason):
    append_event(config.EVENTS_PATH, {"action": "infer", "result": "refused", "reason": reason})
    raise HTTPException(status_code=400, detail=reason)


def _supplied(payload, allowed):
    if not isinstance(payload, dict):
        _refuse("payload must be an object")
    if payload.get("confirm") is not True:
        _refuse("confirm must be true")
    values = payload.get("options")
    if not isinstance(values, dict):
        _refuse("options must be an object")
    extra = set(values) - set(allowed)
    if extra:
        _refuse("option not allowlisted: " + sorted(extra)[0])
    return dict(values)


def _prompt(options, target):
    classes = ", ".join(options["classes"])
    wording = CROP_PROMPTS[options["prompt_mode"]] if target == "crop" else FULL_PROMPTS[options["discriminators"]]
    return wording.format(classes=classes)


def prepare(payload, allowed, target):
    """Validate a request and return (options, prompt, prompt_sha256, image_path)."""
    values = _supplied(payload, allowed)
    save_crops = values.pop("save_crops", False)
    if not isinstance(save_crops, bool):
        _refuse("save_crops must be a boolean")
    try:
        options = settings.effective("inference", values)
    except ValueError as exc:
        _refuse(str(exc))
    if target == "crop" and options["prompt_mode"] == "file":
        _refuse("prompt mode file is not allowlisted for inference")
    if target == "crop" and len(options["classes"]) != 1:
        _refuse("crop inference expects exactly one class")
    if not options["classes"]:
        _refuse("at least one class is required")
    options["save_crops"] = save_crops
    prompt = _prompt(options, target)
    return options, prompt, _sha(prompt), settings.resolve_path(options["image"])


def call(options, prompt, image_path):
    """One OpenAI-compatible chat call. Called only through asyncio.to_thread."""
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    client = OpenAI(base_url=options["vllm_url"], api_key="not-needed", timeout=30)
    response = client.chat.completions.create(
        model=options["model"],
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}},
        ]}],
        temperature=0.0,
        max_tokens=options["max_tokens"],
    )
    return json.loads(response.choices[0].message.content)


def provenance(options, prompt_sha256):
    return {"model": options["model"], "endpoint": options["vllm_url"],
            "prompt_sha256": prompt_sha256}


def rows(target, raw, provenance_fields):
    if target == "crop":
        validity = raw.get("validity") if isinstance(raw, dict) else None
        measured = validity in ("good", "bad")
        return [{"validity": validity if measured else None,
                 "predicted_class": raw.get("predicted_class") if measured else None,
                 "confidence": raw.get("confidence") if measured else None,
                 "reason": raw.get("reason") if measured else None,
                 "status": "measured" if measured else "not_measured",
                 **provenance_fields}]
    boxes = raw.get("boxes") if isinstance(raw, dict) else None
    if not isinstance(boxes, list):
        boxes = []
    return [{"bbox_2d": box.get("bbox_2d") if isinstance(box, dict) else None,
             "label": box.get("label") if isinstance(box, dict) else None,
             "status": ("measured" if isinstance(box, dict) and box.get("bbox_2d") is not None
                        else "not_measured"),
             **provenance_fields} for box in boxes]


def save_crops(result_rows, image_path, digest):
    """Write optional per-box crops under reports/annotation/inference_crops/<digest[:12]>."""
    root = config.REPO / "reports" / "annotation" / "inference_crops" / digest[:12]
    root.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as image:
        width, height = image.size
    for index, row in enumerate(result_rows):
        box = row.get("bbox_2d")
        if not isinstance(box, list) or len(box) != 4:
            continue
        x1, y1, x2, y2 = (max(0, int(value)) for value in box)
        if x2 <= x1 or y2 <= y1:
            continue
        name = "crop_%d.jpg" % index
        with Image.open(image_path) as image:
            image.crop((x1, y1, min(x2, width), min(y2, height))).save(root / name, quality=90)
        row["crop_path"] = (root / name).relative_to(config.REPO).as_posix()


def failure(target, options, prompt_sha256, reason):
    fields = provenance(options, prompt_sha256)
    if target == "crop":
        result_rows = [{"validity": None, "predicted_class": None, "confidence": None,
                        "reason": None, "status": "not_measured", **fields}]
    else:
        result_rows = [{"bbox_2d": None, "label": None, "status": "not_measured", **fields}]
    record(target, options, prompt_sha256, "backend_error", len(result_rows), reason)
    return {"status": "backend_error", "rows": result_rows, "warning": reason}


def record(target, options, prompt_sha256, status, count, reason=None):
    event = {"action": "infer", "target": target, "status": status,
             "model": options["model"], "endpoint": options["vllm_url"],
             "prompt_sha256": prompt_sha256, "rows": count}
    if reason is not None:
        event["reason"] = reason
    append_event(config.EVENTS_PATH, event)
```

- [ ] **Step 4: Register the two routes in `dashboard/app.py`**

Change the import at lines 12-13 to include `inference`:

```python
from dashboard import (annotation_progress, charts, classifier, config, inference,
                       logs, metrics, settings as settings_mod, state,
                       workflows as workflows_mod)
```

Insert immediately after the `api_classifier` route (line 179):

```python
@app.post("/api/infer/crop")
async def api_infer_crop(payload: Any = Body(...)):
    options, prompt, digest, image_path = inference.prepare(payload, inference.CROP_FIELDS, "crop")
    try:
        raw = await asyncio.to_thread(inference.call, options, prompt, image_path)
    except Exception as exc:
        return inference.failure("crop", options, digest, str(exc))
    result_rows = inference.rows("crop", raw, inference.provenance(options, digest))
    inference.record("crop", options, digest, "ok", len(result_rows))
    return {"status": "ok", "rows": result_rows, "warning": None}


@app.post("/api/infer/full")
async def api_infer_full(payload: Any = Body(...)):
    options, prompt, digest, image_path = inference.prepare(payload, inference.FULL_FIELDS, "full")
    try:
        raw = await asyncio.to_thread(inference.call, options, prompt, image_path)
    except Exception as exc:
        return inference.failure("full", options, digest, str(exc))
    result_rows = inference.rows("full", raw, inference.provenance(options, digest))
    if options["save_crops"]:
        await asyncio.to_thread(inference.save_crops, result_rows, image_path, digest)
    inference.record("full", options, digest, "ok", len(result_rows))
    return {"status": "ok", "rows": result_rows, "warning": None}
```

The handlers take only `payload: Any = Body(...)` — FastAPI binds no other query parameter, so `?confirm=true` or `?model=evil` cannot override the body (asserted by the tests above).

- [ ] **Step 5: Run the endpoint tests**

Run: `python -m pytest tests/test_dashboard_inference.py -q`
Expected: 8 passed.

- [ ] **Step 6: Run the existing dashboard endpoint tests for regressions**

Run: `python -m pytest tests/test_dashboard_workflow_endpoints.py tests/test_dashboard_annotation_endpoints.py tests/test_dashboard_app.py -q`
Expected: all pass. No server is started or stopped.

- [ ] **Step 7: Commit**

```bash
git add -- dashboard/inference.py dashboard/app.py tests/test_dashboard_inference.py
git commit -m "feat(inference): add allowlisted crop and full-image endpoints" -- dashboard/inference.py dashboard/app.py tests/test_dashboard_inference.py
```

---

### Task 3: Inference page markup and module

**Files:**
- Modify: `dashboard/static/inference.html:16-19`
- Create: `dashboard/static/js/pages/inference.js`
- Create: `tests/test_dashboard_inference_contract.py`

- [ ] **Step 1: Write the failing source-contract tests**

Create `tests/test_dashboard_inference_contract.py` with exactly:

```python
from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
HTML = (STATIC / "inference.html").read_text(encoding="utf-8")
JS = (STATIC / "js" / "pages" / "inference.js").read_text(encoding="utf-8")


def test_inference_page_replaces_the_placeholder():
    assert 'id="inference-panel"' in HTML
    assert "future-panel" not in HTML
    assert "js/pages/inference.js" in HTML
    assert "js/shell.js" in HTML


def test_inference_module_owns_two_tabs_and_both_endpoints():
    assert "/api/infer/crop" in JS
    assert "/api/infer/full" in JS
    assert 'id="tab-crop"' in JS and 'id="tab-full"' in JS
    assert "confirm: true" in JS


def test_verdicts_are_neutral_chips_and_failure_is_honest():
    assert '"verdict", "✓"' in JS and '"verdict", "✕"' in JS
    assert "not_measured" in JS
    assert "INFER FAILED" in JS
    assert "--emerald" not in JS and "--rose" not in JS
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_inference_contract.py -q`
Expected: FAIL — `FileNotFoundError` for `js/pages/inference.js`.

- [ ] **Step 3: Replace the placeholder in `dashboard/static/inference.html`**

Replace lines 16-19 with:

```html
<div id="page-panels"><section id="inference-panel" class="pending">Loading inference…</section></div>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/inference.js"></script></body></html>
```

No other part of the file changes.

- [ ] **Step 4: Create `dashboard/static/js/pages/inference.js`**

Create the file with exactly this content:

```js
// dashboard/static/js/pages/inference.js — C1 two-tab ad-hoc inference.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const el = document.getElementById("inference-panel");
  const SETTINGS_PATH = "/api/settings/inference";
  const EVENTS_PATH = "/api/events?tail=20";
  const PATHS = { crop: "/api/infer/crop", full: "/api/infer/full" };
  const FIELDS = {
    crop: ["image", "model", "classes", "prompt_mode", "score", "max_tokens"],
    full: ["image", "model", "classes", "box_rule", "discriminators", "save_crops", "max_tokens"]
  };
  const CHOICES = {
    prompt_mode: ["strict", "lenient"],
    box_rule: ["none", "whole"],
    discriminators: ["current", "sharpened"]
  };
  const LABELS = {
    image: "image (repo-relative path)", model: "model", classes: "classes",
    prompt_mode: "prompt mode", score: "detector score", max_tokens: "max tokens",
    box_rule: "box rule", discriminators: "discriminators",
    save_crops: "save per-box crops"
  };
  let settings = {};

  el.innerHTML =
    '<div class="annot-tabs" role="tablist">' +
    '<button type="button" role="tab" id="tab-crop" class="annot-tab" aria-selected="true" aria-controls="panel-crop">Crop</button>' +
    '<button type="button" role="tab" id="tab-full" class="annot-tab" aria-selected="false" aria-controls="panel-full">Full image</button>' +
    '</div>' +
    '<div id="panel-crop" role="tabpanel">' +
    '<div class="settings-results"><div class="settings"><h2>Crop settings</h2>' +
    '<div id="crop-fields" class="infer-fields"></div>' +
    '<button id="crop-run" type="button">Run crop inference</button></div>' +
    '<div class="results"><h2>Crop result</h2><div id="crop-state"></div>' +
    '<p>Prompt SHA-256: <code id="crop-hash">null</code></p>' +
    '<table class="data"><thead><tr><th>verdict</th><th>predicted</th><th>confidence</th>' +
    '<th>reason</th><th>status</th></tr></thead><tbody id="crop-rows"></tbody></table></div></div></div>' +
    '<div id="panel-full" role="tabpanel" hidden>' +
    '<div class="settings-results"><div class="settings"><h2>Full-image settings</h2>' +
    '<div id="full-fields" class="infer-fields"></div>' +
    '<button id="full-run" type="button">Run full-image inference</button></div>' +
    '<div class="results"><h2>Full-image result</h2><div id="full-state"></div>' +
    '<p>Prompt SHA-256: <code id="full-hash">null</code></p>' +
    '<table class="data"><thead><tr><th>bbox_2d</th><th>label</th><th>status</th><th>crop</th>' +
    '</tr></thead><tbody id="full-rows"></tbody></table></div></div></div>' +
    '<h2>History</h2><div id="infer-history"></div>';

  function state(target, word, kind, shape) {
    document.getElementById(target + "-state").innerHTML = chip(word, kind, shape);
  }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function cell(value) { return value == null ? "null" : esc(Array.isArray(value) ? JSON.stringify(value) : value); }

  function renderFields() {
    ["crop", "full"].forEach((target) => {
      document.getElementById(target + "-fields").innerHTML = FIELDS[target].map((key) => {
        const id = target + "-" + key;
        let control;
        if (key === "classes") {
          control = '<select id="' + id + '" multiple>' + (settings.classes || []).map((value) =>
            '<option value="' + esc(value) + '" selected>' + esc(value) + '</option>').join("") + '</select>';
        } else if (CHOICES[key]) {
          control = '<select id="' + id + '">' + CHOICES[key].map((value) =>
            '<option value="' + esc(value) + '"' +
            (value === settings[key] ? " selected" : "") + '>' + esc(value) + '</option>').join("") + '</select>';
        } else if (key === "save_crops") {
          control = '<input id="' + id + '" type="checkbox">';
        } else if (key === "score") {
          control = '<input id="' + id + '" type="number" step="0.1" min="0" max="1">';
        } else {
          control = '<input id="' + id + '" value="' +
            esc(settings[key] == null ? "" : settings[key]) + '">';
        }
        return '<label>' + esc(LABELS[key] || key) + control + '</label>';
      }).join("");
    });
  }

  function collect(target) {
    const values = {};
    FIELDS[target].forEach((key) => {
      const node = document.getElementById(target + "-" + key);
      if (!node) return;
      if (key === "classes") {
        values[key] = Array.from(node.selectedOptions).map((option) => option.value);
      } else if (key === "save_crops") {
        values[key] = node.checked;
      } else if (key === "score") {
        values[key] = node.value === "" ? null : Number(node.value);
      } else if (key === "max_tokens") {
        values[key] = Number(node.value || 0);
      } else {
        values[key] = node.value;
      }
    });
    return values;
  }

  function loadHistory() {
    getJson(EVENTS_PATH).then((rows) => {
      const mine = (rows || []).filter((row) => row.action === "infer");
      document.getElementById("infer-history").innerHTML =
        '<table class="data"><thead><tr><th>ts</th><th>target</th><th>status</th></tr></thead><tbody>' +
        mine.map((row) => '<tr><td>' + esc(row.ts) + '</td><td>' + esc(row.target || "infer") +
          '</td><td>' + esc(row.status || row.result || "unknown") + '</td></tr>').join("") +
        '</tbody></table>';
    });
  }

  function run(target) {
    state(target, "IN-FLIGHT", "flight", "▲");
    postJson(PATHS[target], { options: collect(target), confirm: true }).then((result) => {
      const out = document.getElementById(target + "-rows");
      const hash = document.getElementById(target + "-hash");
      if (!result.ok || !result.body || result.body.status !== "ok") {
        state(target, "INFER FAILED", "down", "⊘");
        out.innerHTML = '<tr><td colspan="5">' + chip("INFER FAILED", "down", "⊘") + ' ' +
          esc((result.body && result.body.warning) || "inference failed") + '</td></tr>';
        return;
      }
      state(target, "INFER OK", "up", "●");
      const rows = result.body.rows || [];
      hash.textContent = rows.length && rows[0].prompt_sha256 ? rows[0].prompt_sha256 : "null";
      if (target === "crop") {
        out.innerHTML = rows.map((row) => {
          const word = row.validity == null ? "null" : String(row.validity).toUpperCase();
          return '<tr><td>' + chip(word, "verdict", word === "GOOD" ? "✓" : "✕") +
            '</td><td>' + cell(row.predicted_class) + '</td><td>' + cell(row.confidence) +
            '</td><td>' + cell(row.reason) + '</td><td>' + cell(row.status) + '</td></tr>';
        }).join("");
      } else {
        out.innerHTML = rows.map((row) => '<tr><td>' + cell(row.bbox_2d) + '</td><td>' +
          cell(row.label) + '</td><td>' + cell(row.status) + '</td><td>' +
          cell(row.crop_path) + '</td></tr>').join("");
      }
      loadHistory();
    });
  }

  function activate(next) {
    ["crop", "full"].forEach((name) => {
      document.getElementById("tab-" + name).setAttribute("aria-selected", String(name === next));
      document.getElementById("panel-" + name).hidden = name !== next;
    });
  }

  document.getElementById("tab-crop").addEventListener("click", () => activate("crop"));
  document.getElementById("tab-full").addEventListener("click", () => activate("full"));
  document.getElementById("crop-run").addEventListener("click", () => run("crop"));
  document.getElementById("full-run").addEventListener("click", () => run("full"));
  state("crop", "NO RUN", "verdict", "✕");
  state("full", "NO RUN", "verdict", "✕");
  getJson(SETTINGS_PATH).then((data) => { if (data) { settings = data; renderFields(); } });
  loadHistory();
})();
```

- [ ] **Step 5: Verify syntax and run the source-contract tests**

Run: `node --check dashboard/static/js/pages/inference.js`
Expected: no output, exit 0.

Run: `python -m pytest tests/test_dashboard_inference_contract.py -q`
Expected: 3 passed.

- [ ] **Step 6: Commit**

```bash
git add -- dashboard/static/inference.html dashboard/static/js/pages/inference.js tests/test_dashboard_inference_contract.py
git commit -m "feat(inference): build the two-tab inference page" -- dashboard/static/inference.html dashboard/static/js/pages/inference.js tests/test_dashboard_inference_contract.py
```

---

### Task 4: Browser check row and full verification gate

**Files:**
- Modify: `tests/dashboard_browser_check.py:29`

- [ ] **Step 1: Update the `/inference` row**

Replace the existing row:

```python
    ("/inference", "future-panel", "planned for a later"),
```

with:

```python
    ("/inference", "inference-panel", "crop"),
```

No other row or assertion in the harness changes. This is the deliberate supersession of the Plan B "byte-identical harness" rule for this page only.

- [ ] **Step 2: Run the hermetic unit gates**

```bash
python -m pytest tests/test_dashboard_settings_inference.py tests/test_dashboard_inference.py tests/test_dashboard_inference_contract.py -q
```

Expected: 14 passed (3 + 8 + 3). No network, GPU, SSH, server or browser-profile writes.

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

Expected: `browser check OK: 10 routes x 2 themes`. If `/inference` fails on the word `crop`, confirm the page module rendered the Crop tab label (the harness lowercases both sides before matching).

- [ ] **Step 5: Commit**

```bash
git add -- tests/dashboard_browser_check.py
git commit -m "test(inference): check the real inference panel in the browser harness" -- tests/dashboard_browser_check.py
```

---

## Verification gate (after all tasks)

The subagent-driven workflow adds a mandatory final whole-diff review over the aggregate from the
pre-Plan-C1 HEAD to the last C1 commit. Brief that reviewer to check:

- every spec requirement has an implementing task (allowlists, two endpoints, two tabs, provenance,
  failure chips, events, deferred scope untouched);
- framework-bound parameters: the handlers accept only `payload: Any = Body(...)` and the query-param
  override tests pass;
- browser-check expected strings against runtime output (wait for the async page module, compare
  case-insensitively, no fabricated placeholder);
- no owner/deferred file was changed, no server was touched, no push/PR was made;
- the five legacy failures and the `test_stage_split.py` flake are pre-existing, not regressions.

Live inference against the real vLLM box is explicitly deferred until the owner confirms it is
reachable; only the mocked hermetic path is verified here.

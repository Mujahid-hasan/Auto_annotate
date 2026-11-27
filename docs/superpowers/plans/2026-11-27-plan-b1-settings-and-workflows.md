# Plan B1 — Settings and Workflows Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the allowlisted dashboard-local settings store, the server-side workflow preview/execute registry with the full §7.2 safety contract, the four settings/workflow endpoints, and the real Crop Verification and Controls pages, with hermetic tests.

**Architecture:** `dashboard/settings.py` owns a repo-rooted allowlist of fields and values per workflow and writes only `dashboard/settings.json`. `dashboard/workflows.py` owns a server-side action registry: preview resolves exact argv and returns a SHA-256; execute re-derives argv from allowlisted options after hash + `confirm: true`, delegates control actions to the untouched `dashboard/actions.py`, and runs subprocesses off the request loop with `asyncio.to_thread`. `dashboard/app.py` binds path parameters to those modules and reuses its existing `_gpu_owner_guard`. Two placeholder HTML pages become real page modules that fetch only their own endpoints; the shell keeps the single SSE.

**Tech Stack:** Python 3 + FastAPI, `pytest` + `TestClient` (subprocess and HTTP mocked), vanilla JS with `window.Dash` helpers, Playwright browser check over loopback `127.0.0.1:8123` only.

---

## File structure

| File | Responsibility |
|---|---|
| `dashboard/settings.py` | New. Allowlisted workflows/fields/values; config-derived defaults; atomic writes to the one dashboard-local store. |
| `dashboard/workflows.py` | New. Action registry, argv builders, preview hash, execute with confirm/hash/allowlist, audit, result summary. |
| `dashboard/app.py` | Replace the drift-fix `GET /api/settings/classifier` with the generic settings routes; add the four workflow routes; reuse `_gpu_owner_guard`. Do not touch the `/static`, `/gold`, or `/Datasets` mounts. |
| `dashboard/static/crop-verification.html` | Replace `future-panel` with `crop-verification-panel`; load the new page module. |
| `dashboard/static/js/pages/crop-verification.js` | New. Settings form, preview/confirm modal echo, verdict table, zero-invention results. |
| `dashboard/static/controls.html` | Replace `future-panel` with `controls-panel`; load the new page module. |
| `dashboard/static/js/pages/controls.js` | New. Allowlisted action list, stage/gate fields, preview/confirm, one-shot GPU refresh, audit trail. |
| `dashboard/static/js/shell.js` | Flip pages 03 and 10 from `PLANNED` to `READY` in separate tasks. |
| `.gitignore` | Ignore the two dashboard-local runtime settings files. |
| `tests/test_dashboard_settings.py` | New. Module-level allowlist/validation tests. |
| `tests/test_dashboard_settings_endpoints.py` | New. Hermetic endpoint tests for the settings routes. |
| `tests/test_dashboard_workflows.py` | New. Hermetic preview/execute/audit tests with mocked subprocess. |
| `tests/test_dashboard_workflow_endpoints.py` | New. Hermetic endpoint tests, GPU-guard reuse, thread offload. |
| `tests/dashboard_browser_check.py` | Update the two route rows that now render real pages. |

## Commit rules and hard constraints (binding)

- Named `git add <exact files>` only. Never `-A`, `.`, `-a`, `-am`. No push, no PR, no `--force`.
- Do not touch: `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*`, the classifier harness, `scripts/annotation/*`, `reports/annotation/gold_set/*`, or the running servers on ports 8123 and 8766.
- Do not modify or remove the existing `app.mount("/static", ...)`, `app.mount("/gold", ...)`, or `app.mount("/Datasets", ...)` lines, or the `GOLD_SET_DIR` block they depend on.
- Every test is hermetic: subprocess and HTTP calls are mocked; no real GPU, SSH, network, or browser-profile writes. The browser check only visits loopback `127.0.0.1:8123` and never clicks an action button.
- The five legacy failures in `tests/test_dashboard_ui_contract.py` are owner-accepted. Do not migrate or repair them.
- DRY, YAGNI, frequent commits. Each commit contains one task's named files only.

---

### Task 1: Allowlisted settings store

**Files:**
- Create: `dashboard/settings.py`
- Modify: `.gitignore`
- Test: `tests/test_dashboard_settings.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_settings.py
import json

import pytest

from dashboard import config, settings


def test_all_four_workflows_are_allowlisted_with_config_defaults():
    assert set(settings.WORKFLOWS) == {
        "crop-verification", "annotation", "classifier", "inference"}
    cv = settings.get_settings("crop-verification")
    assert cv["classes"] == list(config.CLASSES)
    assert cv["vllm_url"] == config.SERVER_URL + "/v1"
    assert cv["model"] == "qwen3-vl-verification"
    assert cv["prompt_mode"] == "strict"
    ann = settings.get_settings("annotation")
    assert ann["dataset"] == settings.DATASETS[0]
    assert ann["box_rule"] == "whole"
    assert ann["discriminators"] == "sharpened"


def test_classifier_defaults_match_the_legacy_shape():
    body = settings.get_settings("classifier")
    assert body["score_files"] == sorted(config.SCORES_FILES)
    assert body["curve_files"] == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


@pytest.mark.parametrize("workflow", ["../app.py", "nope", "", None])
def test_unknown_workflow_refused(workflow):
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.get_settings(workflow)


def test_unknown_field_refused():
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.effective("crop-verification", {"rm_rf": True})


@pytest.mark.parametrize("bad", [
    {"model": "not-a-model"},
    {"classes": ["../escape"]},
    {"prompt_mode": "ignore-all-rules"},
    {"limit": -1},
    {"limit": "1; rm -rf /"},
    {"output": "../../app.py"},
])
def test_bad_values_refused(bad):
    with pytest.raises(ValueError):
        settings.effective("crop-verification", bad)


@pytest.mark.parametrize("path", [
    "../app.py", "/etc/passwd", r"C:\Windows\win.ini",
    "Datasets/../app.py", "reports/../../CLAUDE.md",
])
def test_path_traversal_and_absolute_paths_refused(path):
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.effective("crop-verification", {"annotations": path})


def test_allowed_path_is_normalised_to_repo_relative_posix():
    out = settings.effective("crop-verification",
                             {"annotations": "reports/annotation/telehandler/annotations.json"})
    assert out["annotations"] == "reports/annotation/telehandler/annotations.json"


def test_save_is_atomic_and_only_persists_allowlisted_fields(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_PATH", path)
    saved = settings.save_settings("crop-verification", {"limit": 5})
    assert saved["limit"] == 5
    assert json.loads(path.read_text(encoding="utf-8"))["crop-verification"]["limit"] == 5
    assert not (tmp_path / "settings.json.tmp").exists()
    assert settings.get_settings("crop-verification")["limit"] == 5


def test_defaults_never_come_from_the_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    out = settings.effective("crop-verification", {"limit": 1})
    assert out["model"] == "qwen3-vl-verification"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_settings.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dashboard.settings'`.

- [ ] **Step 3: Write minimal implementation**

```python
# dashboard/settings.py
"""Allowlisted, dashboard-local settings store (Plan B1).

The only file this module ever writes is dashboard/settings.json. Defaults come
from config.py and the real CLI flags in scripts/verify_crops.py and
scripts/annotation/propose.py; a client may only override allowlisted fields
with allowlisted values.
"""

import copy
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dashboard import config

SETTINGS_PATH = config.DASHBOARD_DIR / "settings.json"

ALLOWED_ROOTS = (
    config.REPO / "Datasets",
    config.REPORTS,
    config.REPO / "configs",
    config.DASHBOARD_DIR,
)

# Each tuple below is either a config key or a real CLI flag's documented set.
VLLM_URLS = (config.SERVER_URL + "/v1",)          # verify_crops.py DEFAULT_VLLM_URL
MODELS = ("qwen3-vl-verification",)                # verify_crops.py DEFAULT_MODEL
PROMPT_MODES = ("strict", "lenient", "file")      # --lenient / --prompt-file / default
RESAMPLE = ("NEAREST", "BILINEAR", "BICUBIC", "LANCZOS")  # --resample + Pillow names
BOX_RULES = ("none", "whole")                      # propose.py BOX_RULES
DISCRIMINATORS = ("current", "sharpened")          # configs/discriminators_*.yaml wording
DATASETS = ("telehandler_all_all_20261107_122637",)  # propose.py --dataset default
METRIC_COLUMNS = ("AP_PR_AUC", "AP_delta_vs_baseline")
BASELINE_LABELS = ("current baseline",)


@dataclass(frozen=True)
class Field:
    kind: str
    default: object
    choices: tuple = ()
    minimum: object = None
    maximum: object = None
    nullable: bool = False


FIELDS = {
    "crop-verification": {
        "annotations": Field("path", "reports/annotation/telehandler/annotations.json"),
        "crops_dir": Field("path", "reports/annotation/telehandler/staged"),
        "vllm_url": Field("choice", VLLM_URLS[0], VLLM_URLS),
        "model": Field("choice", MODELS[0], MODELS),
        "classes": Field("list", list(config.CLASSES), config.CLASSES),
        "prompt_mode": Field("choice", "strict", PROMPT_MODES),
        "prompt_file": Field("path", None, nullable=True),
        "manifest": Field("path", None, nullable=True),
        "limit": Field("int", 0, minimum=0, maximum=100000),
        "output": Field("path", "reports/annotation/verification/verifications.json"),
    },
    "annotation": {
        "dataset": Field("choice", DATASETS[0], DATASETS),
        "frames": Field("int", 20, minimum=0, maximum=100000),
        "images": Field("text", ""),
        "workers": Field("int", 10, minimum=1, maximum=64),
        "size": Field("int", 1024, minimum=64, maximum=8192),
        "overlap": Field("float", 0.2, minimum=0.0, maximum=0.9),
        "upscale": Field("int", 2, minimum=1, maximum=4),
        "resample": Field("choice", "NEAREST", RESAMPLE),
        "max_tokens": Field("int", 8192, minimum=1, maximum=100000),
        "discriminators": Field("choice", "sharpened", DISCRIMINATORS),
        "box_rule": Field("choice", "whole", BOX_RULES),
        "expand": Field("float", 0.0, minimum=0.0, maximum=1.0),
        "out": Field("path", "reports/annotation/telehandler/raw_propose_dashboard.jsonl"),
    },
    "classifier": {
        "score_files": Field("list", sorted(config.SCORES_FILES), tuple(sorted(config.SCORES_FILES))),
        "curve_files": Field("list", sorted(config.CURVE_FILES), tuple(sorted(config.CURVE_FILES))),
        "metric_columns": Field("list", list(METRIC_COLUMNS), METRIC_COLUMNS),
        "baseline_label": Field("choice", BASELINE_LABELS[0], BASELINE_LABELS),
    },
    "inference": {
        "image": Field("text", ""),
        "model": Field("choice", MODELS[0], MODELS),
        "max_tokens": Field("int", 512, minimum=1, maximum=100000),
    },
}

WORKFLOWS = tuple(FIELDS)


def _workflow_or_raise(workflow):
    if workflow not in FIELDS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")


def _allowed_path(value):
    if not isinstance(value, str) or not value:
        raise ValueError("path must be a non-empty repo-relative string")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", value):
        raise ValueError(f"path {value!r} is not allowlisted")
    absolute = (config.REPO / path).resolve()
    for root in ALLOWED_ROOTS:
        root = root.resolve()
        if absolute == root or root in absolute.parents:
            return absolute, absolute.relative_to(config.REPO).as_posix()
    raise ValueError(f"path {value!r} escapes the allowlisted roots")


def resolve_path(value):
    """Absolute repo path for an allowlisted relative value (server use only)."""
    absolute, _ = _allowed_path(value)
    return absolute


def _coerce(key, value, field):
    if value is None and field.nullable:
        return None
    if field.kind == "choice":
        if not isinstance(value, str) or value not in field.choices:
            raise ValueError(f"{key} {value!r} is not allowlisted")
        return value
    if field.kind == "list":
        if (not isinstance(value, list)
                or any(not isinstance(v, str) or v not in field.choices for v in value)):
            raise ValueError(f"{key} {value!r} is not allowlisted")
        return list(value)
    if field.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{key} {value!r} must be an integer")
        if field.minimum is not None and value < field.minimum:
            raise ValueError(f"{key} {value!r} is below its allowlisted minimum")
        if field.maximum is not None and value > field.maximum:
            raise ValueError(f"{key} {value!r} is above its allowlisted maximum")
        return value
    if field.kind == "float":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} {value!r} must be a number")
        number = float(value)
        if field.minimum is not None and number < field.minimum:
            raise ValueError(f"{key} {value!r} is below its allowlisted minimum")
        if field.maximum is not None and number > field.maximum:
            raise ValueError(f"{key} {value!r} is above its allowlisted maximum")
        return number
    if field.kind == "name":
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", value):
            raise ValueError(f"{key} {value!r} is not an allowlisted name")
        return value
    if field.kind == "text":
        if (not isinstance(value, str) or len(value) > 2000
                or not re.fullmatch(r"[A-Za-z0-9._, \t-]*", value)):
            raise ValueError(f"{key} must be a short single-line string")
        return value
    if field.kind == "path":
        _, normalised = _allowed_path(value)
        return normalised
    raise ValueError(f"unknown field kind {field.kind!r}")


def defaults(workflow):
    _workflow_or_raise(workflow)
    return {key: copy.deepcopy(field.default)
            for key, field in FIELDS[workflow].items()}


def _read_store():
    if not SETTINGS_PATH.is_file():
        return {}
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get_settings(workflow):
    """Read only allowlisted fields; a corrupted stored value never overrides config."""
    _workflow_or_raise(workflow)
    result = defaults(workflow)
    stored = _read_store().get(workflow)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key not in result:
                continue
            try:
                result[key] = _coerce(key, value, FIELDS[workflow][key])
            except ValueError:
                continue
    return result


def effective(workflow, overrides=None):
    """Validate client overrides over config-derived defaults/saved values."""
    base = get_settings(workflow)
    if overrides is None:
        return base
    if not isinstance(overrides, dict):
        raise ValueError("options must be a dict")
    for key, value in overrides.items():
        if key not in base:
            raise ValueError(f"field {key!r} is not allowlisted for {workflow}")
        base[key] = _coerce(key, value, FIELDS[workflow][key])
    return base


def save_settings(workflow, values):
    merged = effective(workflow, values)
    store = _read_store()
    store[workflow] = merged
    tmp = SETTINGS_PATH.with_name(SETTINGS_PATH.name + ".tmp")
    tmp.write_text(json.dumps(store, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, SETTINGS_PATH)
    return merged
```

Append these exact lines to `.gitignore`:

```
# ---- dashboard-local runtime settings (Plan B1) ----
dashboard/settings.json
dashboard/settings.json.tmp
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_settings.py -q`
Expected: PASS — `21 passed` (the parametrized cases count individually).

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/settings.py .gitignore tests/test_dashboard_settings.py
git commit -m "feat(settings): add allowlisted dashboard settings store"
```

---

### Task 2: Settings endpoints and classifier migration

**Files:**
- Modify: `dashboard/app.py` (replace lines 45–57, the `classifier_settings` route)
- Test: `tests/test_dashboard_settings_endpoints.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_settings_endpoints.py
import pytest
from fastapi.testclient import TestClient

from dashboard import config, settings
from dashboard.app import app

client = TestClient(app)


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_PATH", path)
    return path


def test_get_classifier_keeps_its_legacy_shape(store):
    response = client.get("/api/settings/classifier")
    assert response.status_code == 200
    body = response.json()
    assert sorted(body["score_files"]) == sorted(config.SCORES_FILES)
    assert sorted(body["curve_files"]) == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation", "classifier", "inference"])
def test_get_every_workflow_is_allowlisted(store, workflow):
    assert client.get("/api/settings/" + workflow).status_code == 200


def test_unknown_workflow_is_400(store):
    assert client.get("/api/settings/nope").status_code == 400


def test_post_persists_only_allowlisted_fields(store):
    response = client.post("/api/settings/crop-verification", json={"limit": 7})
    assert response.status_code == 200
    assert response.json()["limit"] == 7
    assert client.get("/api/settings/crop-verification").json()["limit"] == 7


def test_post_unknown_field_and_traversal_are_400(store):
    assert client.post("/api/settings/crop-verification",
                       json={"settings_path": "../app.py"}).status_code == 400
    assert client.post("/api/settings/crop-verification",
                       json={"annotations": "../../app.py"}).status_code == 400


def test_query_cannot_override_the_server_side_store(store):
    response = client.get("/api/settings/classifier",
                          params={"path": "../app.py", "workflow": "nope"})
    assert response.status_code == 200
    assert response.json()["baseline_label"] == "current baseline"


def test_post_query_cannot_override_the_workflow(store):
    response = client.post("/api/settings/crop-verification?workflow=classifier",
                           json={"limit": 2})
    assert response.status_code == 200
    assert response.json()["limit"] == 2
    assert client.get("/api/settings/classifier").json()["baseline_label"] == "current baseline"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_settings_endpoints.py -q`
Expected: FAIL — `test_post_persists_only_allowlisted_fields` returns 405, and `test_query_cannot_override_the_server_side_store` fails because the old hard-coded route ignores the store.

- [ ] **Step 3: Write minimal implementation**

Replace the whole `classifier_settings` block in `dashboard/app.py` (the `@app.get("/api/settings/classifier")` decorator through its `return` dict) with these two routes, placed where that block was:

```python
@app.get("/api/settings/{workflow}")
def api_settings_get(workflow: str):
    try:
        return settings_mod.get_settings(workflow)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/settings/{workflow}")
def api_settings_post(workflow: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    try:
        return settings_mod.save_settings(workflow, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

Change the module import line at the top of `dashboard/app.py` from:

```python
from dashboard import charts, classifier, config, logs, metrics, state
```

to:

```python
from dashboard import (charts, classifier, config, logs, metrics, settings as settings_mod,
                       state, workflows as workflows_mod)
```

`workflows_mod` is imported here so Task 4 only has to add the route bodies; the name is unused until then, which is harmless.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_settings_endpoints.py -q`
Expected: PASS — `10 passed`.

Also run `python -m pytest tests/test_dashboard_shell_contract.py -q` and expect `PASS` (the classifier-shape test still holds because `settings.get_settings("classifier")` returns the legacy fields).

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/app.py tests/test_dashboard_settings_endpoints.py
git commit -m "feat(dashboard): add allowlisted settings endpoints and migrate classifier"
```

---

### Task 3: Workflow registry with preview/execute safety

**Files:**
- Create: `dashboard/workflows.py`
- Test: `tests/test_dashboard_workflows.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_workflows.py
import hashlib
import json
import sys

import pytest

from dashboard import config, settings, workflows


def _preview(action="verify_crops", workflow="crop-verification", options=None, events=None):
    return workflows.preview(workflow, action, options=options or {}, events_path=events)


def _result(returncode=0, stdout="", stderr=""):
    return type("R", (), {"returncode": returncode, "stdout": stdout, "stderr": stderr})()


def test_preview_returns_exact_argv_checks_and_hash(tmp_path):
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    assert preview["argv"][:2] == [sys.executable, "scripts/verify_crops.py"]
    assert "--annotations" in preview["argv"]
    assert preview["options"]["classes"] == list(config.CLASSES)
    assert preview["checks"]["prompt_modes"] == ["strict", "lenient", "file"]
    assert len(preview["preview_sha256"]) == 64
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert rows[-1]["action"] == "preview" and rows[-1]["target"] == "verify_crops"


def test_lenient_and_manifest_change_argv(tmp_path):
    events = tmp_path / "events.jsonl"
    base = _preview(events=events)
    lenient = _preview(options={"prompt_mode": "lenient"}, events=events)
    assert "--lenient" not in base["argv"] and "--lenient" in lenient["argv"]
    manifest = "reports/annotation/telehandler/pilot_manifest.json"
    with_manifest = _preview(options={"manifest": manifest}, events=events)
    assert with_manifest["argv"][-2:] == ["--manifest", manifest]


def test_propose_argv_uses_the_real_flags(tmp_path):
    preview = workflows.preview("annotation", "propose",
                                options={"frames": 3, "box_rule": "none"},
                                events_path=tmp_path / "events.jsonl")
    assert preview["argv"][:2] == [sys.executable, "scripts/annotation/propose.py"]
    assert preview["argv"][preview["argv"].index("--frames") + 1] == "3"
    assert preview["argv"][preview["argv"].index("--box-rule") + 1] == "none"


def test_unknown_workflow_and_action_refused(tmp_path):
    events = tmp_path / "events.jsonl"
    with pytest.raises(ValueError, match="not allowlisted"):
        workflows.preview("nope", "verify_crops", events_path=events)
    with pytest.raises(ValueError, match="not allowlisted"):
        workflows.preview("crop-verification", "launch_gpu", events_path=events)


def test_control_actions_delegate_to_the_existing_allowlist(tmp_path):
    preview = workflows.preview("controls", "gpu_status", events_path=tmp_path / "e.jsonl")
    assert preview["argv"] == ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"]


def test_execute_requires_confirm_and_matching_hash(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or _result())
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    with pytest.raises(ValueError, match="confirm"):
        workflows.execute("crop-verification", preview, False, events_path=events)
    tampered = dict(preview)
    tampered["argv"] = [sys.executable, "-c", "print('tampered')"]
    with pytest.raises(ValueError, match="hash mismatch"):
        workflows.execute("crop-verification", tampered, True, events_path=events)
    assert calls == []
    record = workflows.execute("crop-verification", preview, True, events_path=events)
    assert record["result"] == "ok"
    assert calls[0] == preview["argv"]
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert {row["action"] for row in rows} >= {"preview", "workflow_execute"}


def test_forged_hash_cannot_select_argv(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or _result())
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    original = list(preview["argv"])
    preview["argv"] = ["powershell", "-NoProfile", "-Command", "Remove-Item -Recurse -Force C:\\"]
    preview["preview_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in preview.items() if key != "preview_sha256"},
        sort_keys=True).encode("utf-8")).hexdigest()
    workflows.execute("crop-verification", preview, True, events_path=events)
    assert calls[0] == original
    assert calls[0] != preview["argv"]


def test_summary_is_not_measured_when_output_is_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(workflows.settings, "resolve_path",
                        lambda value: tmp_path / "missing.json")
    monkeypatch.setattr(workflows.subprocess, "run", lambda argv, **kw: _result())
    events = tmp_path / "events.jsonl"
    record = workflows.execute("crop-verification", _preview(events=events), True,
                               events_path=events)
    assert record["summary"]["status"] == "not_measured"
    assert record["summary"]["agreement_rate"] is None
    assert record["summary"]["prompt_sha256"] is None
    assert record["summary"]["rows"] == []


def test_summary_is_measured_from_an_allowlisted_output(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    output = tmp_path / "verifications.json"
    output.write_text(json.dumps([
        {"crop_key": "k1",
         "prediction": {"validity": "good", "predicted_class": "telehandler", "confidence": 0.9},
         "baseline": {"status": "good"}},
        {"crop_key": "k2",
         "prediction": {"validity": "bad", "predicted_class": None, "confidence": 0.1},
         "baseline": {"status": "bad"}},
    ]), encoding="utf-8")
    monkeypatch.setattr(workflows.settings, "resolve_path", lambda value: output)
    digest = "a" * 64
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: _result(stdout="prompt_sha256: " + digest))
    events = tmp_path / "events.jsonl"
    record = workflows.execute("crop-verification", _preview(events=events), True,
                               events_path=events)
    summary = record["summary"]
    assert summary["status"] == "measured"
    assert summary["agreement_rate"] == 1.0
    assert summary["prompt_sha256"] == digest
    assert [row["crop_key"] for row in summary["rows"]] == ["k1", "k2"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_workflows.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dashboard.workflows'`.

- [ ] **Step 3: Write minimal implementation**

```python
# dashboard/workflows.py
"""Server-side workflow registry: allowlisted actions, preview/hash/execute, no SSH.

Control actions are delegated to the untouched dashboard.actions module. Run
actions build argv from allowlisted settings fields and never trust client argv.
"""

import hashlib
import json
import re
import subprocess
import sys

from dashboard import actions, config, settings
from dashboard.events import append_event, now

DISPLAY_ONLY = actions.DISPLAY_ONLY_ACTIONS
CONTROL_ACTIONS = tuple(actions.COMMANDS) + DISPLAY_ONLY
WORKFLOWS = {
    "crop-verification": ("verify_crops",),
    "annotation": ("propose",),
    "controls": CONTROL_ACTIONS,
    "classifier": (),
    "inference": (),
}
RUN_ACTIONS = ("verify_crops", "propose")


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def _refuse(events_path, workflow, action, digest, message):
    append_event(events_path, {"action": "workflow_execute", "target": action,
                               "workflow": workflow, "preview_sha256": digest,
                               "result": "refused", "reason": message,
                               "returncode": None, "argv": None,
                               "stdout": "", "stderr": ""})
    raise ValueError(message)


def _check_workflow_action(workflow, action):
    if workflow not in WORKFLOWS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")
    if action not in WORKFLOWS[workflow]:
        raise ValueError(f"action {action!r} is not allowlisted for {workflow}")


def _verify_crops_argv(options):
    argv = [sys.executable, "scripts/verify_crops.py",
            "--annotations", options["annotations"],
            "--crops-dir", options["crops_dir"],
            "--vllm-url", options["vllm_url"],
            "--model", options["model"],
            "--classes", *options["classes"],
            "--output", options["output"]]
    if options["prompt_mode"] == "lenient":
        argv.append("--lenient")
    elif options["prompt_mode"] == "file":
        argv += ["--prompt-file", options["prompt_file"]]
    if options["manifest"] is not None:
        argv += ["--manifest", options["manifest"]]
    if options["limit"]:
        argv += ["--limit", str(options["limit"])]
    return argv


def _propose_argv(options):
    argv = [sys.executable, "scripts/annotation/propose.py",
            "--dataset", options["dataset"],
            "--frames", str(options["frames"]),
            "--workers", str(options["workers"]),
            "--size", str(options["size"]),
            "--overlap", str(options["overlap"]),
            "--upscale", str(options["upscale"]),
            "--resample", options["resample"],
            "--max-tokens", str(options["max_tokens"]),
            "--discriminators", options["discriminators"],
            "--box-rule", options["box_rule"],
            "--expand", str(options["expand"]),
            "--out", options["out"]]
    if options["images"]:
        argv += ["--images", options["images"]]
    return argv


def resolve(action, options):
    """Rebuild argv from server-side allowlists; never select argv from client data."""
    if action == "verify_crops":
        return _verify_crops_argv(options)
    if action == "propose":
        return _propose_argv(options)
    return list(actions.COMMANDS[action])


def _checks(workflow, options):
    checks = {
        "allowed_roots": [root.relative_to(config.REPO).as_posix()
                          for root in settings.ALLOWED_ROOTS],
        "classes": list(config.CLASSES),
        "stages": list(config.STAGES),
        "gates": list(config.GATES),
        "allowed_gpus": list(config.ALLOWED_GPUS),
        "forbidden_gpus": list(config.FORBIDDEN_GPUS),
        "maxlen_frame": config.MAXLEN_FRAME,
        "maxlen_crop": config.MAXLEN_CROP,
    }
    if workflow == "crop-verification":
        checks.update({"vllm_urls": list(settings.VLLM_URLS),
                       "models": list(settings.MODELS),
                       "prompt_modes": list(settings.PROMPT_MODES)})
    if workflow == "annotation":
        checks.update({"box_rules": list(settings.BOX_RULES),
                       "discriminators": list(settings.DISCRIMINATORS),
                       "resample": list(settings.RESAMPLE)})
    return checks


def preview(workflow, action, options=None, events_path=config.EVENTS_PATH):
    _check_workflow_action(workflow, action)
    if action in actions.COMMANDS or action in DISPLAY_ONLY:
        return actions.preview(action, options=options, events_path=events_path)
    options = settings.effective(workflow, options)
    payload = {
        "action": action, "workflow": workflow, "ts": now(),
        "argv": resolve(action, options), "options": options,
        "checks": _checks(workflow, options), "answer_file": None,
    }
    payload["preview_sha256"] = _digest(payload)
    append_event(events_path, {"action": "preview", "target": action,
                               "workflow": workflow,
                               "preview_sha256": payload["preview_sha256"]})
    return payload


def _summary(options, stdout):
    """Read the allowlisted output path; unmeasured values stay null (§4 honesty)."""
    summary = {"status": "not_measured", "agreement_rate": None,
               "prompt_sha256": None, "rows": [], "source": options["output"]}
    path = settings.resolve_path(options["output"])
    if not path.is_file():
        return summary
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return summary
    if not isinstance(rows, list):
        return summary
    verdicts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        prediction = row.get("prediction")
        baseline = row.get("baseline")
        verdicts.append({
            "crop_key": row.get("crop_key"),
            "verdict": prediction.get("validity") if isinstance(prediction, dict) else None,
            "predicted_class": prediction.get("predicted_class") if isinstance(prediction, dict) else None,
            "confidence": prediction.get("confidence") if isinstance(prediction, dict) else None,
            "baseline_status": baseline.get("status") if isinstance(baseline, dict) else None,
        })
    scored = [row for row in verdicts
              if row["verdict"] not in (None, "parse_error")]
    correct = sum(1 for row in scored if row["verdict"] == row["baseline_status"])
    match = re.search(r"prompt_sha256:\s*([0-9a-fA-F]{64})", stdout or "")
    summary.update({
        "status": "measured" if scored else "not_measured",
        "agreement_rate": (correct / len(scored)) if scored else None,
        "prompt_sha256": match.group(1) if match else None,
        "rows": verdicts,
    })
    return summary


def execute(workflow, preview_payload, confirm,
            events_path=config.EVENTS_PATH, timeout=300):
    if not isinstance(preview_payload, dict):
        _refuse(events_path, workflow, None, None, "preview_payload must be a dict")
    if confirm is not True:
        _refuse(events_path, workflow, preview_payload.get("action"),
                preview_payload.get("preview_sha256"),
                "execute requires explicit confirm=true")
    action = preview_payload.get("action")
    try:
        _check_workflow_action(workflow, action)
    except ValueError as exc:
        _refuse(events_path, workflow, action,
                preview_payload.get("preview_sha256"), str(exc))
    if action in actions.COMMANDS or action in DISPLAY_ONLY:
        return actions.execute(preview_payload, confirm,
                               events_path=events_path, timeout=timeout)
    digest = preview_payload.get("preview_sha256")
    if not (isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
        _refuse(events_path, workflow, action, digest,
                "preview_sha256 must be a 64-character hex string")
    body = {key: value for key, value in preview_payload.items()
            if key != "preview_sha256"}
    if _digest(body) != digest:
        _refuse(events_path, workflow, action, digest,
                "preview hash mismatch - refuse to execute")
    options = settings.effective(workflow, preview_payload.get("options") or {})
    argv = resolve(action, options)
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                timeout=timeout, cwd=str(config.REPO))
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        record = {"action": "workflow_execute", "target": action, "workflow": workflow,
                  "preview_sha256": digest, "result": "error",
                  "error": type(exc).__name__, "returncode": None,
                  "argv": list(argv), "stdout": "", "stderr": ""}
        append_event(events_path, record)
        return record
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    record = {"action": "workflow_execute", "target": action, "workflow": workflow,
              "preview_sha256": digest,
              "result": "ok" if result.returncode == 0 else "failed",
              "returncode": result.returncode, "argv": list(argv),
              "stdout": stdout[-2000:], "stderr": stderr[-2000:]}
    if action == "verify_crops":
        record["summary"] = _summary(options, stdout)
    append_event(events_path, record)
    return record
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_workflows.py -q`
Expected: PASS — `9 passed`.

Also run `python -m pytest tests/test_dashboard_actions.py -q` and expect PASS — `actions.py` is untouched.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/workflows.py tests/test_dashboard_workflows.py
git commit -m "feat(workflows): add allowlisted preview/execute registry"
```

---

### Task 4: Workflow endpoints with GPU guard and thread offload

**Files:**
- Modify: `dashboard/app.py` (add routes after `api_execute`)
- Test: `tests/test_dashboard_workflow_endpoints.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_workflow_endpoints.py
import inspect
import json
import sys

import pytest
from fastapi.testclient import TestClient

from dashboard import actions, classifier, config, settings, workflows
from dashboard import app as app_module
from dashboard.app import app

client = TestClient(app)


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: type("R", (), {
                            "returncode": 0, "stdout": "", "stderr": ""})())
    return tmp_path


def test_preview_endpoint_echoes_argv_and_hash(hermetic):
    response = client.post("/api/workflows/crop-verification/preview",
                           json={"action": "verify_crops", "options": {"limit": 3}})
    assert response.status_code == 200
    body = response.json()
    assert body["argv"][:2] == [sys.executable, "scripts/verify_crops.py"]
    assert body["argv"][body["argv"].index("--limit") + 1] == "3"
    assert len(body["preview_sha256"]) == 64


def test_unknown_workflow_and_action_are_400(hermetic):
    assert client.post("/api/workflows/nope/preview",
                       json={"action": "verify_crops"}).status_code == 400
    assert client.post("/api/workflows/crop-verification/preview",
                       json={"action": "launch_gpu"}).status_code == 400


def test_execute_requires_confirm_and_hash(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    denied = client.post("/api/workflows/crop-verification/execute",
                         json={"preview": preview, "confirm": False})
    assert denied.status_code == 400
    tampered = dict(preview)
    tampered["argv"] = ["powershell", "-Command", "Write-Host tampered"]
    denied = client.post("/api/workflows/crop-verification/execute",
                         json={"preview": tampered, "confirm": True})
    assert denied.status_code == 400


def test_gpu_guard_is_reused(hermetic, monkeypatch):
    monkeypatch.setattr(classifier, "any_progress_running", lambda: True)
    preview = client.post("/api/workflows/controls/preview",
                          json={"action": "launch_gpu"}).json()
    response = client.post("/api/workflows/controls/execute",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 409
    assert "GPU launch/release disabled" in response.json()["detail"]


def test_query_params_cannot_override_the_action(hermetic):
    body = client.post("/api/workflows/controls/preview?action=launch_gpu",
                       json={"action": "gpu_status"}).json()
    assert body["action"] == "gpu_status"


def test_execute_query_cannot_override_the_action(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute?action=launch_gpu",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 200
    assert response.json()["target"] == "verify_crops"


def test_execute_endpoint_is_async_and_uses_to_thread(hermetic, monkeypatch):
    assert inspect.iscoroutinefunction(app_module.api_workflow_execute)
    seen = []
    real_to_thread = app_module.asyncio.to_thread

    def spy(func, *args, **kwargs):
        seen.append(func)
        return real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(app_module.asyncio, "to_thread", spy)
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 200
    assert seen and seen[0] is workflows.execute


def test_refusals_are_audited_without_touching_the_real_log(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute",
                           json={"preview": preview, "confirm": False})
    assert response.status_code == 400
    rows = [json.loads(line)
            for line in (hermetic / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(row.get("result") == "refused" for row in rows)
    assert not (hermetic / "events.jsonl.tmp").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_workflow_endpoints.py -q`
Expected: FAIL — `404 Not Found` for `/api/workflows/crop-verification/preview`.

- [ ] **Step 3: Write minimal implementation**

Append these routes to `dashboard/app.py` after the existing `api_execute` function (after line 229):

```python
@app.post("/api/workflows/{name}/preview")
def api_workflow_preview(name: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    action = payload.get("action")
    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(status_code=400, detail="options must be a dict")
    try:
        return workflows_mod.preview(name, action, options=options,
                                     events_path=config.EVENTS_PATH)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/workflows/{name}/execute")
async def api_workflow_execute(name: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    preview = payload.get("preview")
    action = preview.get("action") if isinstance(preview, dict) else None
    guard = _gpu_owner_guard(action)
    if guard:
        raise HTTPException(status_code=409, detail=guard)
    try:
        return await asyncio.to_thread(
            workflows_mod.execute, name, preview,
            payload.get("confirm") is True, config.EVENTS_PATH)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

The `name` and `workflow` path parameters are always validated inside `workflows.py` against `WORKFLOWS`/`FIELDS`; no internal path, event path, or action is taken from a query parameter. `_gpu_owner_guard` is the existing function in `app.py` and is reused verbatim for control actions.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_workflow_endpoints.py -q`
Expected: PASS — `8 passed`.

Then run the whole hermetic dashboard set:
`python -m pytest tests -q -k dashboard`
Expected: PASS — no new failures; `test_dashboard_ui_contract.py` still contributes its five owner-accepted failures only in the unfiltered run.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/app.py tests/test_dashboard_workflow_endpoints.py
git commit -m "feat(dashboard): add workflow preview and execute endpoints"
```

---

### Task 5: Crop Verification page

**Files:**
- Modify: `dashboard/static/crop-verification.html`
- Create: `dashboard/static/js/pages/crop-verification.js`
- Modify: `dashboard/static/js/shell.js` (page 03 state only)
- Modify: `tests/dashboard_browser_check.py` (crop-verification row only)

- [ ] **Step 1: Write the failing test**

```python
# tests/dashboard_browser_check.py — change only the crop-verification row to:
    ("/crop-verification", "crop-verification-panel", "agreement rate"),
```

The existing harness already waits for the selector and compares case-insensitively through `wait_for_function`, so no harness change is needed. The new expected text is the literal `<p>Agreement rate:` that the page module renders on every load, including when the API has no run data.

- [ ] **Step 2: Run test to verify it fails**

Run: `python tests/dashboard_browser_check.py`
Expected: FAIL — the wait for `#crop-verification-panel` times out because the placeholder page renders `#future-panel`. (This check requires the existing server on loopback port 8123; do not start, stop, or restart it.)

- [ ] **Step 3: Write minimal implementation**

Replace the body of `dashboard/static/crop-verification.html` from `<body data-page="crop-verification">` onward with:

```html
<body data-page="crop-verification">
<div id="shell"></div>
<div id="page-panels"><section id="crop-verification-panel" class="pending">Loading crop verification…</section></div>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/crop-verification.js"></script></body></html>
```

Create `dashboard/static/js/pages/crop-verification.js` with this complete module:

```js
// dashboard/static/js/pages/crop-verification.js — settings, preview/confirm, verdicts.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const SETTINGS_PATH = "/api/settings/crop-verification";
  const PREVIEW_PATH = "/api/workflows/crop-verification/preview";
  const EXECUTE_PATH = "/api/workflows/crop-verification/execute";
  const LABELS = {
    annotations: "annotations path", crops_dir: "crops directory",
    vllm_url: "vLLM URL", model: "model", classes: "classes",
    prompt_mode: "prompt mode", prompt_file: "prompt file (used only in file mode)",
    manifest: "manifest", limit: "limit", output: "output (allowlisted path)"
  };
  const el = document.getElementById("crop-verification-panel");

  function cell(value) { return value == null ? "null" : esc(value); }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function renderState(word, state, shape) {
    document.getElementById("cv-state").innerHTML = chip(word, state, shape);
  }

  el.innerHTML =
    '<div class="settings-results">' +
    '<div class="settings"><h2>Settings</h2><div id="cv-fields"></div>' +
    '<button id="cv-preview" type="button">Preview command</button>' +
    '<div id="cv-preview-out"></div>' +
    '<button id="cv-confirm" type="button" disabled>Confirm and run</button></div>' +
    '<div class="results"><h2>Results</h2><div id="cv-state"></div>' +
    '<p>Agreement rate: <strong id="cv-agreement">null</strong> ' +
    '<span id="cv-agreement-status">status: not_measured</span></p>' +
    '<p>Prompt SHA-256: <code id="cv-prompt-hash">null</code></p>' +
    '<p>Provenance: <code id="cv-source">not_measured</code></p>' +
    '<table class="data"><thead><tr><th>crop</th><th>verdict</th><th>predicted</th>' +
    '<th>confidence</th><th>baseline</th></tr></thead><tbody id="cv-rows"></tbody></table>' +
    '</div></div>';

  let preview = null;
  let settings = {};

  function renderFields(data) {
    settings = data || {};
    document.getElementById("cv-fields").innerHTML = Object.keys(LABELS).map((key) => {
      const id = "cv-" + key;
      let control;
      if (key === "classes") {
        control = '<select id="' + id + '" multiple>' + (settings.classes || []).map((choice) =>
          '<option value="' + esc(choice) + '" selected>' + esc(choice) + '</option>').join("") +
          '</select>';
      } else if (key === "prompt_mode") {
        control = '<select id="' + id + '">' +
          ["strict", "lenient", "file"].map((choice) =>
            '<option value="' + esc(choice) + '"' +
            (choice === settings.prompt_mode ? " selected" : "") + '>' +
            esc(choice) + '</option>').join("") + '</select>';
      } else if (key === "limit") {
        control = '<input id="' + id + '" type="number" min="0" value="' +
          esc(settings[key] == null ? "" : settings[key]) + '">';
      } else {
        control = '<input id="' + id + '" value="' +
          esc(settings[key] == null ? "" : settings[key]) + '">';
      }
      return '<label>' + esc(LABELS[key]) + control + '</label>';
    }).join("");
  }

  function collect() {
    const values = {};
    Object.keys(LABELS).forEach((key) => {
      const node = document.getElementById("cv-" + key);
      if (!node) return;
      if (key === "classes") {
        values[key] = Array.from(node.selectedOptions).map((option) => option.value);
      } else if (key === "limit") {
        values[key] = Number(node.value || 0);
      } else {
        values[key] = node.value;
      }
    });
    return values;
  }

  document.getElementById("cv-preview").addEventListener("click", () => {
    postJson(PREVIEW_PATH, { action: "verify_crops", options: collect() }).then((result) => {
      const out = document.getElementById("cv-preview-out");
      if (!result.ok || !result.body || !result.body.preview_sha256) {
        preview = null;
        document.getElementById("cv-confirm").disabled = true;
        out.innerHTML = chip("PREVIEW REFUSED", "down", "⊘") + " " +
          esc((result.body && result.body.detail) || "preview failed");
        return;
      }
      preview = result.body;
      out.innerHTML = '<pre>' + esc(JSON.stringify(preview.argv, null, 2)) + '</pre>' +
        '<p>SHA-256: <code>' + esc(preview.preview_sha256) + '</code></p>';
      document.getElementById("cv-confirm").disabled = false;
      renderState("PREVIEW READY", "flight", "▲");
    });
  });

  document.getElementById("cv-confirm").addEventListener("click", () => {
    if (!preview) return;
    renderState("IN-FLIGHT", "flight", "▲");
    postJson(EXECUTE_PATH, { preview: preview, confirm: true }).then((result) => {
      if (!result.ok || !result.body) {
        renderState("RUN FAILED", "down", "⊘");
        return;
      }
      const record = result.body;
      renderState(String(record.result).toUpperCase(),
                  record.result === "ok" ? "up" : "down",
                  record.result === "ok" ? "●" : "⊘");
      const summary = record.summary || {};
      const measured = summary.status === "measured";
      document.getElementById("cv-agreement").textContent =
        measured && Number.isFinite(Number(summary.agreement_rate))
          ? String(summary.agreement_rate) : "null";
      document.getElementById("cv-agreement-status").textContent =
        "status: " + (measured ? "measured" : "not_measured");
      document.getElementById("cv-prompt-hash").textContent =
        summary.prompt_sha256 == null ? "null" : summary.prompt_sha256;
      document.getElementById("cv-source").textContent =
        summary.source == null ? "not_measured" : summary.source;
      document.getElementById("cv-rows").innerHTML = (summary.rows || []).map((row) =>
        '<tr><td>' + cell(row.crop_key) + '</td><td>' + cell(row.verdict) +
        '</td><td>' + cell(row.predicted_class) + '</td><td>' + cell(row.confidence) +
        '</td><td>' + cell(row.baseline_status) + '</td></tr>').join("");
    });
  });

  renderState("NO RUN", "verdict", "✕");
  getJson(SETTINGS_PATH).then((data) => { if (data) renderFields(data); });
})();
```

In `dashboard/static/js/shell.js`, change only the page 03 row from `state: "PLANNED"` to `state: "READY"`:

```js
    { n: "03", label: "Crop Verification", href: "/crop-verification", holds: "settings, runs, verdicts", state: "READY" },
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python tests/dashboard_browser_check.py`
Expected: PASS — `browser check OK: 10 routes x 2 themes`. The `#crop-verification-panel` selector is present after shell relocation, `agreement rate` is in the rendered `innerText` in both themes, and the panel remains inside `.canvas`.

Also run `node --check dashboard/static/js/pages/crop-verification.js` and `node --check dashboard/static/js/shell.js`; expect exit code 0 with no output.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/static/crop-verification.html dashboard/static/js/pages/crop-verification.js dashboard/static/js/shell.js tests/dashboard_browser_check.py
git commit -m "feat(ui): implement crop verification settings and verdicts page"
```

---

### Task 6: Controls page

**Files:**
- Modify: `dashboard/static/controls.html`
- Create: `dashboard/static/js/pages/controls.js`
- Modify: `dashboard/static/js/shell.js` (page 10 state only)
- Modify: `tests/dashboard_browser_check.py` (controls row only)

- [ ] **Step 1: Write the failing test**

```python
# tests/dashboard_browser_check.py — change only the controls row to:
    ("/controls", "controls-panel", "audit trail"),
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python tests/dashboard_browser_check.py`
Expected: FAIL — the wait for `#controls-panel` times out because the placeholder page renders `#future-panel`.

- [ ] **Step 3: Write minimal implementation**

Replace the body of `dashboard/static/controls.html` from `<body data-page="controls">` onward with:

```html
<body data-page="controls">
<div id="shell"></div>
<div id="page-panels"><section id="controls-panel" class="pending">Loading controls…</section></div>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/controls.js"></script></body></html>
```

Create `dashboard/static/js/pages/controls.js` with this complete module:

```js
// dashboard/static/js/pages/controls.js — allowlisted actions, preview/confirm, GPU refresh, audit.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const EVENTS_PATH = "/api/events";
  const PREVIEW_PATH = "/api/workflows/controls/preview";
  const EXECUTE_PATH = "/api/workflows/controls/execute";
  // Exactly actions.COMMANDS plus the display-only open_gate. No new capability.
  const ACTIONS = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate",
                   "stop_annotate", "cancel", "resume_last_frame", "open_gate"];
  const STAGES = ["propose", "verify", "score"];
  const el = document.getElementById("controls-panel");

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function renderState(word, state, shape) {
    document.getElementById("ctl-state").innerHTML = chip(word, state, shape);
  }

  el.innerHTML =
    '<div class="settings-results">' +
    '<div class="settings"><h2>Allowlisted actions</h2>' +
    '<label>stage<select id="ctl-stage">' + STAGES.map((stage) =>
      '<option value="' + esc(stage) + '">' + esc(stage) + '</option>').join("") +
    '</select></label>' +
    '<label>class<input id="ctl-class" value="telehandler"></label>' +
    '<label>gate<input id="ctl-gate" value="07-verdict"></label>' +
    '<label>action<select id="ctl-action">' + ACTIONS.map((action) =>
      '<option value="' + esc(action) + '">' + esc(action) + '</option>').join("") +
    '</select></label>' +
    '<button id="ctl-preview" type="button">Preview command</button>' +
    '<button id="ctl-refresh" type="button">Refresh GPU once</button>' +
    '<div id="ctl-preview-out"></div>' +
    '<button id="ctl-confirm" type="button" disabled>Confirm and run</button></div>' +
    '<div class="results"><h2>Audit trail</h2><div id="ctl-state"></div>' +
    '<table class="data"><thead><tr><th>ts</th><th>action</th><th>result</th></tr></thead>' +
    '<tbody id="ctl-events"></tbody></table></div></div>';

  let preview = null;

  function optionsFor(action) {
    const options = { stage: document.getElementById("ctl-stage").value };
    if (action === "open_gate") {
      options["class"] = document.getElementById("ctl-class").value;
      options.gate = document.getElementById("ctl-gate").value;
    }
    return options;
  }

  function showPreview(result) {
    const out = document.getElementById("ctl-preview-out");
    if (!result.ok || !result.body || !result.body.preview_sha256) {
      preview = null;
      document.getElementById("ctl-confirm").disabled = true;
      out.innerHTML = chip("PREVIEW REFUSED", "down", "⊘") + " " +
        esc((result.body && result.body.detail) || "preview failed");
      return false;
    }
    preview = result.body;
    let html = '<pre>' + esc(JSON.stringify(preview.argv, null, 2)) + '</pre>' +
      '<p>SHA-256: <code>' + esc(preview.preview_sha256) + '</code></p>';
    if (preview.answer_file) {
      html += '<p>' + chip("DISPLAY ONLY", "locked", "□") + ' ' +
        esc(preview.answer_file) + '</p>';
    }
    out.innerHTML = html;
    document.getElementById("ctl-confirm").disabled = false;
    renderState("PREVIEW READY", "flight", "▲");
    return true;
  }

  function run(action, options) {
    renderState("IN-FLIGHT", "flight", "▲");
    return postJson(PREVIEW_PATH, { action: action, options: options })
      .then((result) => {
        if (!showPreview(result)) return null;
        return postJson(EXECUTE_PATH, { preview: preview, confirm: true });
      })
      .then((result) => {
        if (!result) return;
        if (!result.ok || !result.body) {
          renderState("RUN FAILED", "down", "⊘");
          return;
        }
        renderState(String(result.body.result).toUpperCase(),
                    result.body.result === "ok" ? "up" : "down",
                    result.body.result === "ok" ? "●" : "⊘");
        loadEvents();
      });
  }

  function loadEvents() {
    getJson(EVENTS_PATH + "?tail=12").then((rows) => {
      document.getElementById("ctl-events").innerHTML =
        (Array.isArray(rows) ? rows : []).map((event) =>
          '<tr><td>' + esc(event.ts) + '</td><td>' + esc(event.action) +
          '</td><td>' + esc(event.result || "") + '</td></tr>').join("");
    });
  }

  document.getElementById("ctl-preview").addEventListener("click", () => {
    const action = document.getElementById("ctl-action").value;
    postJson(PREVIEW_PATH, { action: action, options: optionsFor(action) })
      .then(showPreview);
  });

  document.getElementById("ctl-confirm").addEventListener("click", () => {
    if (!preview) return;
    renderState("IN-FLIGHT", "flight", "▲");
    postJson(EXECUTE_PATH, { preview: preview, confirm: true }).then((result) => {
      if (!result.ok || !result.body) {
        renderState("RUN FAILED", "down", "⊘");
        return;
      }
      renderState(String(result.body.result).toUpperCase(),
                  result.body.result === "ok" ? "up" : "down",
                  result.body.result === "ok" ? "●" : "⊘");
      loadEvents();
    });
  });

  // One-shot, never polled: gpu_status is read-only and refreshes the shell chip.
  document.getElementById("ctl-refresh").addEventListener("click",
    () => run("gpu_status", {}));

  renderState("NO ACTION", "verdict", "✕");
  loadEvents();
})();
```

In `dashboard/static/js/shell.js`, change only the page 10 row from `state: "PLANNED"` to `state: "READY"`:

```js
    { n: "10", label: "Controls", href: "/controls", holds: "allowlisted actions, audit", state: "READY" },
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python tests/dashboard_browser_check.py`
Expected: PASS — `browser check OK: 10 routes x 2 themes`. The `#controls-panel` selector is present after shell relocation and `audit trail` is in the rendered `innerText` in both themes.

Also run `node --check dashboard/static/js/pages/controls.js` and `node --check dashboard/static/js/shell.js`; expect exit code 0 with no output.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/static/controls.html dashboard/static/js/pages/controls.js dashboard/static/js/shell.js tests/dashboard_browser_check.py
git commit -m "feat(ui): implement controls page with allowlisted actions"
```

---

## Verification gate (spec §7 and §8)

Run these in order. No step may start, stop, or restart the servers on 8123 or 8766.

1. `python -m pytest tests -q -k dashboard`
   Expected: all dashboard tests PASS, including the new 48 hermetic cases across the four new test files (21 + 10 + 9 + 8).
2. `python -m pytest tests -q`
   Expected: exactly the five known failures in `tests/test_dashboard_ui_contract.py`, no new failures. Do not fix or migrate them.
3. `node --check dashboard/static/js/shell.js`
   `node --check dashboard/static/js/pages/crop-verification.js`
   `node --check dashboard/static/js/pages/controls.js`
   Expected: exit code 0, no output for each.
4. `python -m pytest tests/test_dashboard_contrast.py -q`
   Expected: PASS for both token sets. Every state marker remains shape-distinct: `up ●`, `flight ▲`, `down ⊘`, `live ◎`, `locked □`, `baseline ▮`, `verdict ✓ / ✕`. The new pages reuse `verdict ✕` for no-data and `flight ▲` for in-flight; no verdict chip uses a health hue.
5. `python tests/dashboard_browser_check.py`
   Expected: `browser check OK: 10 routes x 2 themes`. It waits on rendered selectors (never `networkidle`), compares case-insensitively, and asserts 10 nav rows, 7 legend chips, canvas containment, and the requested theme for both rows changed in Tasks 5 and 6. Loopback only; no action buttons are clicked.
6. Durability (spec §8.5) and the Annotation page (spec §5.3) are B2 scope and are deliberately absent from B1.

**Reliability notes for the two changed browser assertions:** both expected strings are static, theme-independent text rendered synchronously by the page modules before any fetch resolves; the `wait_for_function` in the harness additionally tolerates the async render. No no-data placeholder is asserted, so neither check depends on a backend being reachable. The case-insensitive comparison in the harness covers any CSS `text-transform`.

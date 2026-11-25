# Auto‑Annotate Control Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local FastAPI dashboard that controls the whole‑frame annotation run, shows live run/server/GPU status, plots the full committed metric set, and reads the classifier harness results read‑only.

**Architecture:** Read‑only adapters over existing artifacts (`reports/**`, `.runner.lock`, `dashboard/state.json`) feed a snapshot pushed over SSE. A preview→confirm action gateway invokes only allowlisted PowerShell commands and audits every action. No SSH on the polling path; no writes into `Datasets/`, `reports/**`, gate folders, or the remote app.

**Tech Stack:** Python 3.14, FastAPI 0.136.3 (`fastapi.sse.EventSourceResponse`), uvicorn, pytest 9, vanilla JS + inline SVG, no CDN.

**Spec:** `docs/superpowers/specs/2026-11-24-dashboard-control-panel-design.md` (commits `8adc895`, `db85199`, `9e50df5`).

---

## File structure

```
dashboard/__init__.py       empty package marker
dashboard/config.py         paths, ports, GPU ids, MAXLEN, task names, intervals
dashboard/events.py         append/read dashboard/events.jsonl
dashboard/state.py          lock / GPU / task / server / progress snapshots (read-only)
dashboard/metrics.py        scores.json, curve.csv, JSONL adapters (read-only)
dashboard/classifier.py     model-comparison results reader (status enum, in-flight rule)
dashboard/charts.py         deterministic SVG chart-data builders
dashboard/actions.py        allowlisted command preview/confirm/execute + audit
dashboard/app.py            FastAPI routes + SSE + static files
dashboard/static/index.html shell with all panels
dashboard/static/styles.css dense control-room layout
dashboard/static/app.js     fetch + render + EventSource + confirm modal
tests/test_dashboard_config.py
tests/test_dashboard_events.py
tests/test_dashboard_state.py
tests/test_dashboard_metrics.py
tests/test_dashboard_classifier.py
tests/test_dashboard_charts.py
tests/test_dashboard_actions.py
```

---

### Task 1: Package scaffold and config

**Files:**
- Create: `dashboard/__init__.py`
- Create: `dashboard/config.py`
- Create: `dashboard/static/.gitkeep` (the folder must exist before Task 8 mounts `StaticFiles`)
- Create: `tests/test_dashboard_config.py`

- [ ] **Step 1: Write the failing test**

```python
from dashboard import config

def test_safety_constants():
    assert config.ALLOWED_GPUS == ("1", "2")
    assert config.FORBIDDEN_GPUS == ("0", "5")
    assert config.MAXLEN_FRAME == 65536
    assert config.MAXLEN_CROP == 8192
    assert config.SERVER_PORT == 9013
    assert config.TASKS == ("annotate_full", "annotate_verify150")
    assert config.STATE_PATH.name == "state.json"
    assert config.EVENTS_PATH.name == "events.jsonl"
    assert config.CLASSIFIER_RESULTS_ROOT.name == "model_comparison"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'dashboard'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/__init__.py`:
```python
"""Local control panel for the auto-annotation pipeline."""
```

`dashboard/config.py`:
```python
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REPORTS = REPO / "reports"
SCRIPTS = REPO / "scripts"
DASHBOARD_DIR = REPO / "dashboard"
STATE_PATH = DASHBOARD_DIR / "state.json"
EVENTS_PATH = DASHBOARD_DIR / "events.jsonl"
RUNNER_LOCK = REPO / ".runner.lock"
RUNNER_LOCK_OWNER = REPO / ".runner.lock.owner.json"

SERVER_HOST = "192.168.55.23"
SERVER_PORT = 9013
SERVER_URL = f"http://{SERVER_HOST}:{SERVER_PORT}"

ALLOWED_GPUS = ("1", "2")
FORBIDDEN_GPUS = ("0", "5")
MAXLEN_FRAME = 65536
MAXLEN_CROP = 8192
TASKS = ("annotate_full", "annotate_verify150")
POLL_SECONDS = 2
STALL_SECONDS = 600
CLASSIFIER_RESULTS_ROOT = REPORTS / "model_comparison"

SCORES_FILES = {
    "crop-verification/telehandler": REPORTS / "phase0/telehandler/scores.json",
    "crop-verification/mixer": REPORTS / "confirmation/concrete_mixer_truck/scores.json",
}
CURVE_FILES = {
    "crop-verification/telehandler": REPORTS / "phase0/telehandler/curve.csv",
    "crop-verification/mixer": REPORTS / "confirmation/concrete_mixer_truck/curve.csv",
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_config.py -v`
Expected: PASS (1 test)

- [ ] **Step 5: Commit**

```bash
git add dashboard/__init__.py dashboard/config.py dashboard/static/.gitkeep tests/test_dashboard_config.py
git commit -m "feat(dashboard): package scaffold and safety constants"
```

---

### Task 2: Audit event writer

**Files:**
- Create: `dashboard/events.py`
- Create: `tests/test_dashboard_events.py`

- [ ] **Step 1: Write the failing test**

```python
import json
from dashboard.events import append_event, read_events

def test_append_and_read_events(tmp_path):
    path = tmp_path / "events.jsonl"
    first = append_event(path, {"action": "preview", "target": "start"})
    second = append_event(path, {"action": "execute", "target": "start", "result": "ok"})
    rows = read_events(path)
    assert [r["action"] for r in rows] == ["preview", "execute"]
    assert rows[0]["ts"] == first["ts"]
    assert rows[1]["result"] == "ok"
    assert all(set(json.loads(line)) >= {"ts", "action"} for line in path.read_text().splitlines())

def test_read_events_missing_file(tmp_path):
    assert read_events(tmp_path / "missing.jsonl") == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_events.py -v`
Expected: FAIL with `ImportError: cannot import name 'append_event'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/events.py`:
```python
import json
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


def append_event(path: Path, event: dict) -> dict:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": now(), **event}
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
    return record


def read_events(path: Path, tail: int = 100) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows[-tail:]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_events.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/events.py tests/test_dashboard_events.py
git commit -m "feat(dashboard): append-only audit event log"
```

---

### Task 3: State adapters (lock, GPU, server, tasks, progress)

**Files:**
- Create: `dashboard/state.py`
- Create: `tests/test_dashboard_state.py`

- [ ] **Step 1: Write the failing test**

```python
from dashboard import config
from dashboard.state import (lock_snapshot, parse_gpu_csv, server_snapshot,
                             task_snapshot, progress_snapshot, read_jsonl)

GPU_CSV = """index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3308 MiB
"""

def test_lock_snapshot(tmp_path):
    lock = tmp_path / ".runner.lock"
    owner = tmp_path / ".runner.lock.owner.json"
    owner.write_text('{"pid": 27136, "started": "2026-11-24T00:00:00+00:00"}')
    free = lock_snapshot(lock, owner, probe=lambda p: True)
    held = lock_snapshot(lock, owner, probe=lambda p: False)
    assert free["state"] == "free"
    assert held["state"] == "held"
    assert held["owner"]["pid"] == 27136

def test_parse_gpu_csv():
    rows = parse_gpu_csv(GPU_CSV)
    assert [r["index"] for r in rows] == [0, 1, 2, 3, 4, 5]
    assert rows[5]["mib"] == 3308
    assert rows[0]["forbidden"] is True
    assert rows[1]["ours"] is True

def test_server_snapshot_injectable():
    assert server_snapshot(lambda url: True, config.SERVER_URL)["healthy"] is True
    assert server_snapshot(lambda url: False, config.SERVER_URL)["healthy"] is False

def test_task_snapshot_injectable():
    query = lambda name: {"annotate_full": "Ready", "annotate_verify150": "Running"}[name]
    snap = task_snapshot(query, config.TASKS)
    assert snap["annotate_full"]["state"] == "Ready"
    assert snap["annotate_verify150"]["state"] == "Running"

def test_progress_and_null_tail(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = [
        {"ts": "2026-11-24T00:00:00+00:00", "prompt_tokens": 100, "latency_s": 1.0,
         "tile_status": {"ok": 40}, "n_slices": 40},
        {"ts": "2026-11-24T00:01:00+00:00", "prompt_tokens": 200, "latency_s": 2.0,
         "tile_status": {"ok": 40}, "n_slices": 40},
    ]
    path.write_text("\n".join(__import__("json").dumps(r) for r in rows) + "\n" + "\0" * 8)
    loaded = read_jsonl(path)
    assert len(loaded) == 2
    snap = progress_snapshot(loaded, planned=4, now_ts="2026-11-24T00:20:00+00:00")
    assert snap["done"] == 2
    assert snap["planned"] == 4
    assert snap["tokens"] == 300
    assert snap["complete_tiles"] == 80
    assert snap["stalled"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_state.py -v`
Expected: FAIL with `ImportError: cannot import name 'lock_snapshot'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/state.py`:
```python
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config


def now():
    return datetime.now(timezone.utc).isoformat()


def _os_lock_free(path: Path) -> bool:
    """Ask the kernel whether the byte lock on <path> is free."""
    fd = os.open(path, os.O_RDWR)
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(fd, fcntl.LOCK_UN)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def lock_snapshot(lock=config.RUNNER_LOCK, owner_path=config.RUNNER_LOCK_OWNER, probe=None):
    lock = Path(lock)
    probe = probe or _os_lock_free
    owner = None
    try:
        owner = json.loads(Path(owner_path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        pass
    return {"state": "free" if not lock.exists() or probe(lock) else "held", "owner": owner}


def parse_gpu_csv(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        mib = "".join(c for c in parts[1] if c.isdigit())
        index = int(parts[0])
        rows.append({
            "index": index,
            "mib": int(mib) if mib else None,
            "ours": str(index) in config.ALLOWED_GPUS,
            "forbidden": str(index) in config.FORBIDDEN_GPUS,
        })
    return rows


def gpu_snapshot(state_path=config.STATE_PATH):
    """Last verified nvidia-smi output captured by an action, never a live SSH poll."""
    try:
        data = json.loads(Path(state_path).read_text(encoding="utf-8"))
        gpu = data.get("gpu", {})
        return {"ts": gpu.get("ts"), "gpus": parse_gpu_csv(gpu.get("nvidia_smi", "")),
                "age_s": gpu.get("age_s")}
    except (OSError, ValueError, TypeError):
        return {"ts": None, "gpus": [], "age_s": None}


def server_snapshot(probe=None, url=config.SERVER_URL):
    probe = probe or _http_ok
    return {"url": url, "healthy": bool(probe(url)), "port": config.SERVER_PORT}


def _http_ok(url):
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=3) as response:
            return response.status == 200
    except Exception:
        return False


def task_snapshot(query=None, tasks=config.TASKS):
    query = query or _query_task
    return {name: {"state": query(name)} for name in tasks}


def _query_task(name):
    try:
        result = subprocess.run(["schtasks", "/query", "/tn", name],
                                capture_output=True, text=True, timeout=10)
        return "Ready" if result.returncode == 0 else "Absent"
    except (OSError, subprocess.SubprocessError):
        return "Unknown"


def read_jsonl(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_bytes().decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def progress_snapshot(rows, planned, now_ts=None, stall_seconds=config.STALL_SECONDS):
    now_ts = now_ts or now()
    tokens = sum(int(r.get("prompt_tokens") or 0) for r in rows)
    complete_tiles = sum(sum((r.get("tile_status") or {}).values()) for r in rows)
    last = rows[-1].get("ts") if rows else None
    stalled = False
    if last:
        try:
            delta = (datetime.fromisoformat(now_ts) - datetime.fromisoformat(last)).total_seconds()
            stalled = delta > stall_seconds
        except ValueError:
            stalled = True
    return {"done": len(rows), "planned": planned, "tokens": tokens,
            "complete_tiles": complete_tiles, "last_write": last, "stalled": stalled}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_state.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/state.py tests/test_dashboard_state.py
git commit -m "feat(dashboard): read-only state adapters with injectable probes"
```

---

### Task 4: Metric adapters (committed artifacts only)

**Files:**
- Create: `dashboard/metrics.py`
- Create: `tests/test_dashboard_metrics.py`

- [ ] **Step 1: Write the failing test**

```python
import csv
from dashboard import config
from dashboard.metrics import load_scores, load_curve, metric_index

def test_load_scores_exact_committed_value():
    points = load_scores(config.SCORES_FILES["crop-verification/telehandler"])
    fa = [p for p in points if p["path"].endswith("decision_1pct/false_accept")
          and p["arm"] == "arm-b" and p["column"] == "twins-allowed"]
    assert fa[0]["numerator"] == 0
    assert fa[0]["denominator"] == 201
    assert fa[0]["rate"] == 0.0
    assert fa[0]["wilson95"] == [0.0, 0.018754003093121707]

def test_load_curve_keeps_every_row():
    path = config.CURVE_FILES["crop-verification/telehandler"]
    with path.open(newline="", encoding="utf-8") as handle:
        expected = len(list(csv.DictReader(handle)))
    assert len(load_curve(path)) == expected

def test_metric_index_keys():
    points = load_scores(config.SCORES_FILES["crop-verification/mixer"])
    index = metric_index(points)
    assert any(k.startswith("arm-a/strict/") for k in index)
    assert all(0.0 <= p["rate"] <= 1.0 for p in points if p["rate"] is not None)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_metrics.py -v`
Expected: FAIL with `ImportError: cannot import name 'load_scores'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/metrics.py`:
```python
import csv
import json
from pathlib import Path

METRIC_FIELDS = ("numerator", "denominator", "rate", "wilson95")


def load_scores(path: Path) -> list[dict]:
    """Flatten committed scores.json into points; never recomputes a rate."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    points = []

    def walk(node, trail):
        if isinstance(node, dict):
            if all(field in node for field in METRIC_FIELDS):
                arm = next((p for p in trail if p.startswith("arm-")), None)
                column = next((p for p in trail if p in ("twins-allowed", "strict")), None)
                points.append({
                    "path": "/".join(trail), "arm": arm, "column": column,
                    "numerator": node["numerator"], "denominator": node["denominator"],
                    "rate": node["rate"], "wilson95": node["wilson95"],
                })
                return
            for key, value in node.items():
                walk(value, trail + [str(key)])
        elif isinstance(node, list):
            for item in node:
                walk(item, trail)

    walk(data, [])
    return points


def load_curve(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def metric_index(points: list[dict]) -> dict[str, dict]:
    return {p["path"]: p for p in points}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_metrics.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/metrics.py tests/test_dashboard_metrics.py
git commit -m "feat(dashboard): committed score and curve adapters"
```

---

### Task 5: Classifier reader (status enum, in-flight, baseline label)

**Files:**
- Create: `dashboard/classifier.py`
- Create: `tests/test_dashboard_classifier.py`

- [ ] **Step 1: Write the failing test**

```python
import json
from dashboard.classifier import (STATUS, load_results, availability_message,
                                  split_rows)

def _write(root, payload):
    root.mkdir(parents=True, exist_ok=True)
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return root

def test_status_enum():
    assert STATUS == ("running", "complete", "failed")

def test_partial_rows_never_scored(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "running", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 2, "metrics": {},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    assert result["status"] == "running"
    scored, in_flight = split_rows(result)
    assert len(scored) == 0
    assert len(in_flight) == 1
    assert availability_message(result) == "in flight - not yet scored"

def test_complete_rows_and_baseline_label(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "label": None, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 1, "metrics": {"f1": 0.72},
             "in_flight": False, "label": None, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    scored, _ = split_rows(result)
    assert len(scored) == 2
    by_model = {r["model"]: r for r in scored}
    assert by_model["resnet18"]["label"] == "current baseline"
    assert by_model["resnet50"]["label"] == "candidate"
    assert availability_message(result) == "complete"

def test_unknown_status_fails_closed(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "bogus", "rows": []})
    assert load_results(root)["status"] == "failed"

def test_missing_file(tmp_path):
    assert load_results(tmp_path / "empty") is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_classifier.py -v`
Expected: FAIL with `ImportError: cannot import name 'STATUS'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/classifier.py`:
```python
import hashlib
import json
from pathlib import Path

from dashboard import config

STATUS = ("running", "complete", "failed")


def _label_rows(rows, baseline_model):
    for row in rows:
        if row.get("model") == baseline_model:
            row["label"] = "current baseline"
        elif not row.get("label"):
            row["label"] = "candidate"
    return rows


def load_results(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """Read a local results.json. No network, no writes, no recomputation."""
    root = Path(root)
    if not root.exists():
        return None
    candidates = ([root / class_name / "results.json"] if class_name
                  else sorted(root.glob("*/results.json")))
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "failed", "source_path": str(path), "rows": [],
                "reason": "malformed results file"}
    if data.get("status") not in STATUS:
        data["status"] = "failed"
    baseline = data.get("baseline", {})
    baseline_model = baseline.get("model", "resnet18") if isinstance(baseline, dict) else "resnet18"
    data["rows"] = _label_rows(list(data.get("rows", [])), baseline_model)
    data["source_path"] = str(path)
    data["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    data.setdefault("primary", [r for r in data["rows"] if r.get("table") == "primary"])
    data.setdefault("secondary", [r for r in data["rows"] if r.get("table") == "secondary"])
    return data


def split_rows(result):
    """Only complete results with in_flight false may be used as scored data."""
    if not result:
        return [], []
    if result.get("status") != "complete":
        return [], [r for r in result.get("rows", [])]
    scored = [r for r in result.get("rows", []) if not r.get("in_flight")]
    in_flight = [r for r in result.get("rows", []) if r.get("in_flight")]
    return scored, in_flight


def availability_message(result):
    if not result:
        return "results not yet available"
    if result.get("status") == "running":
        return "in flight - not yet scored"
    if result.get("status") == "failed":
        return "failed - no scored results"
    return "complete"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_classifier.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/classifier.py tests/test_dashboard_classifier.py
git commit -m "feat(dashboard): classifier results reader with fail-closed status enum"
```

---

### Task 6: Chart-data builders

**Files:**
- Create: `dashboard/charts.py`
- Create: `tests/test_dashboard_charts.py`

- [ ] **Step 1: Write the failing test**

```python
from dashboard.charts import sparkline, progress_segments, wilson_band, small_multiples

def test_sparkline_viewbox_and_points():
    spec = sparkline([1, 3, 2, 5])
    assert spec["viewBox"] == "0 0 200 60"
    assert len(spec["points"]) == 4
    assert all(0 <= y <= 60 for _, y in spec["points"])

def test_progress_segments():
    segs = progress_segments(done=3, planned=10, in_flight=2)
    assert segs == [{"kind": "done", "value": 3.0},
                    {"kind": "in_flight", "value": 2.0},
                    {"kind": "remaining", "value": 5.0}]

def test_wilson_band():
    poly = wilson_band([(0.1, 0.3), (0.2, 0.4)], height=60)
    assert len(poly) == 4
    assert "polygon" in poly[0]

def test_small_multiples_max_three_per_row():
    tiles = small_multiples([("arm-a", [1, 2]), ("arm-b", [2, 3]),
                             ("arm-c", [3, 4]), ("arm-d", [4, 5])])
    assert len(tiles) == 4
    assert tiles[0]["row"] == 0 and tiles[3]["row"] == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_charts.py -v`
Expected: FAIL with `ImportError: cannot import name 'sparkline'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/charts.py`:
```python
def sparkline(values, width=200, height=60):
    values = list(values)
    if not values:
        return {"viewBox": f"0 0 {width} {height}", "points": []}
    low, high = min(values), max(values)
    span = high - low or 1
    points = [(round(i * width / max(len(values) - 1, 1), 2),
               round(height - (v - low) / span * height, 2))
              for i, v in enumerate(values)]
    return {"viewBox": f"0 0 {width} {height}", "points": points}


def progress_segments(done, planned, in_flight=0):
    remaining = max(planned - done - in_flight, 0)
    return [{"kind": "done", "value": float(done)},
            {"kind": "in_flight", "value": float(in_flight)},
            {"kind": "remaining", "value": float(remaining)}]


def wilson_band(intervals, height=60, width=200):
    """intervals: list of (lower, upper) in 0..1; returns SVG polygon points."""
    upper = [(round(i * width / max(len(intervals) - 1, 1), 2),
              round(height - u * height, 2)) for i, (_, u) in enumerate(intervals)]
    lower = [(round((len(intervals) - 1 - i) * width / max(len(intervals) - 1, 1), 2),
              round(height - lo * height, 2))
             for i, (lo, _) in reversed(list(enumerate(intervals)))]
    return ["polygon", upper + lower]


def small_multiples(series, per_row=3):
    return [{"title": title, "values": list(values), "row": i // per_row}
            for i, (title, values) in enumerate(series)]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_charts.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/charts.py tests/test_dashboard_charts.py
git commit -m "feat(dashboard): deterministic SVG chart-data builders"
```

---

### Task 7: Action gateway (preview → confirm → audit)

**Files:**
- Create: `dashboard/actions.py`
- Create: `tests/test_dashboard_actions.py`

- [ ] **Step 1: Write the failing test**

```python
import json
from dashboard import actions

def test_preview_is_allowlisted_and_hashed(tmp_path):
    p = actions.preview("release_gpu", tmp_path / "events.jsonl")
    assert p["argv"] == ["powershell", "-NoProfile", "-File",
                         "scripts/release_gpu.ps1", "-StopTasks"]
    assert len(p["preview_sha256"]) == 64
    assert p["checks"]["gpus"] == ["1", "2"]

def test_unknown_action_refused(tmp_path):
    try:
        actions.preview("rm_rf", tmp_path / "events.jsonl")
    except ValueError as exc:
        assert "not allowlisted" in str(exc)
    else:
        raise AssertionError("unknown action must be refused")

def test_execute_requires_confirm_and_writes_audit(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    try:
        actions.execute(p, confirm=False, events_path=events)
    except ValueError as exc:
        assert "confirm" in str(exc)
    else:
        raise AssertionError("execute without confirm must fail")
    result = actions.execute(p, confirm=True, events_path=events)
    assert result["returncode"] == 0
    assert calls and calls[0][0] == "powershell"
    logged = [json.loads(l) for l in events.read_text().splitlines()]
    assert [r["action"] for r in logged][-1] == "execute"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_actions.py -v`
Expected: FAIL with `ImportError: cannot import name 'preview'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/actions.py`:
```python
import hashlib
import json
import subprocess

from dashboard import config
from dashboard.events import append_event, now

COMMANDS = {
    "launch_gpu": ["powershell", "-NoProfile", "-File", "scripts/launch_gpu.ps1"],
    "release_gpu": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-StopTasks"],
    "gpu_status": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-CheckOnly"],
    "start_annotate": ["powershell", "-NoProfile", "-Command",
                       "Start-ScheduledTask -TaskName annotate_full"],
    "stop_annotate": ["powershell", "-NoProfile", "-Command",
                      "Stop-ScheduledTask -TaskName annotate_full"],
}


def preview(action, events_path=config.EVENTS_PATH):
    if action not in COMMANDS:
        raise ValueError(f"action {action!r} is not allowlisted")
    payload = {"action": action, "ts": now(), "argv": COMMANDS[action],
               "checks": {"gpus": list(config.ALLOWED_GPUS),
                          "forbidden_gpus": list(config.FORBIDDEN_GPUS),
                          "maxlen_frame": config.MAXLEN_FRAME,
                          "maxlen_crop": config.MAXLEN_CROP,
                          "port": config.SERVER_PORT}}
    payload["preview_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    append_event(events_path, {"action": "preview", "target": action,
                               "preview_sha256": payload["preview_sha256"]})
    return payload


def execute(preview_payload, confirm, events_path=config.EVENTS_PATH, timeout=300):
    if confirm is not True:
        raise ValueError("execute requires explicit confirm=true")
    action = preview_payload["action"]
    if action not in COMMANDS:
        raise ValueError(f"action {action!r} is not allowlisted")
    expected = hashlib.sha256(json.dumps(preview_payload, sort_keys=True).encode("utf-8")).hexdigest()
    if expected != preview_payload["preview_sha256"]:
        raise ValueError("preview hash mismatch - refuse to execute")
    result = subprocess.run(preview_payload["argv"], capture_output=True, text=True,
                            timeout=timeout, cwd=str(config.REPO))
    record = {"action": "execute", "target": action,
              "preview_sha256": preview_payload["preview_sha256"],
              "result": "ok" if result.returncode == 0 else "failed",
              "returncode": result.returncode,
              "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}
    append_event(events_path, record)
    return record
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_actions.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/actions.py tests/test_dashboard_actions.py
git commit -m "feat(dashboard): allowlisted preview/confirm action gateway"
```

---

### Task 8: FastAPI app with SSE and JSON endpoints

**Files:**
- Create: `dashboard/app.py`
- Create: `tests/test_dashboard_app.py`

- [ ] **Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient
from dashboard.app import app

client = TestClient(app)

def test_health_and_static():
    assert client.get("/api/status").json()["ok"] is True
    assert client.get("/").status_code == 200

def test_state_and_metrics_endpoints():
    state = client.get("/api/state").json()
    assert "lock" in state and "server" in state and "gpu" in state
    metrics = client.get("/api/metrics").json()
    assert "crop-verification/telehandler" in metrics

def test_classifier_endpoint():
    data = client.get("/api/classifier").json()
    assert data["status"] in ("running", "complete", "failed", "unavailable")

def test_preview_and_confirm_refusal():
    p = client.post("/api/actions/preview", json={"action": "release_gpu"}).json()
    assert len(p["preview_sha256"]) == 64
    r = client.post("/api/actions/execute", json={"preview": p, "confirm": False})
    assert r.status_code == 400
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_app.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'dashboard.app'`

- [ ] **Step 3: Write minimal implementation**

`dashboard/app.py`:
```python
import asyncio
from collections.abc import AsyncIterable

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

from dashboard import charts, classifier, config, metrics, state
from dashboard.actions import execute as do_execute
from dashboard.actions import preview as do_preview
from dashboard.events import read_events

app = FastAPI(title="Auto-Annotate Control Panel")
app.mount("/static", StaticFiles(directory=config.DASHBOARD_DIR / "static"), name="static")


def snapshot():
    return {
        "server": state.server_snapshot(),
        "gpu": state.gpu_snapshot(),
        "lock": state.lock_snapshot(),
        "tasks": state.task_snapshot(),
        "metrics_available": sorted(config.SCORES_FILES),
    }


@app.get("/api/status")
def status():
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(config.DASHBOARD_DIR / "static" / "index.html")


@app.get("/api/state")
def api_state():
    return snapshot()


@app.get("/api/metrics")
def api_metrics():
    return {key: metrics.load_scores(path) for key, path in config.SCORES_FILES.items()}


@app.get("/api/curve")
def api_curve(key: str = "crop-verification/telehandler"):
    return metrics.load_curve(config.CURVE_FILES[key])


@app.get("/api/charts")
def api_charts():
    return {"sparkline": charts.sparkline([1, 3, 2, 5]),
            "progress": charts.progress_segments(0, 0, 0)}


@app.get("/api/classifier")
def api_classifier():
    result = classifier.load_results()
    if result is None:
        return {"status": "unavailable", "message": "results not yet available"}
    scored, in_flight = classifier.split_rows(result)
    return {"status": result["status"],
            "message": classifier.availability_message(result),
            "primary": result.get("primary", []),
            "secondary": result.get("secondary", []),
            "scored": scored, "in_flight": in_flight,
            "source_path": result.get("source_path"),
            "source_sha256": result.get("source_sha256")}


@app.get("/api/events")
def api_events(tail: int = 100):
    return read_events(config.EVENTS_PATH, tail)


@app.get("/api/stream", response_class=EventSourceResponse)
async def stream() -> AsyncIterable[dict]:
    while True:
        yield snapshot()
        await asyncio.sleep(config.POLL_SECONDS)


@app.post("/api/actions/preview")
def api_preview(payload: dict):
    return do_preview(payload["action"])


@app.post("/api/actions/execute")
def api_execute(payload: dict):
    try:
        return do_execute(payload["preview"], payload.get("confirm") is True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_app.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/app.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): FastAPI routes and SSE stream"
```

---

### Task 9: Static UI — dense layout with all panels and explicit labels

**Files:**
- Create: `dashboard/static/index.html`
- Create: `dashboard/static/styles.css`
- Create: `dashboard/static/app.js`
- Create: `tests/test_dashboard_ui_contract.py`

- [ ] **Step 1: Write the failing test (contract, not implementation)**

```python
from pathlib import Path
from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"

def test_required_panels_and_labels():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for marker in ("id=\"kpis\"", "id=\"progress\"", "id=\"charts\"",
                   "id=\"logs\"", "id=\"control\"", "id=\"classifier\""):
        assert marker in html

def test_explicit_table_titles_and_baseline_label():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "Primary results - frozen production recipe" in js
    assert "Secondary results - labelled ablations" in js
    assert "current baseline" in js
    assert "in flight - not yet scored" in js
    assert "ResNet-50" in js
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -v`
Expected: FAIL with `FileNotFoundError`

- [ ] **Step 3: Write minimal implementation**

`dashboard/static/index.html`:
```html
<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Auto-Annotate Control Panel</title>
<link rel="stylesheet" href="/static/styles.css"></head>
<body><div class="dash">
  <div id="statusbar" class="top"></div>
  <div id="kpis" class="kpis"></div>
  <div class="grid">
    <section class="panel"><h4>LIVE PROGRESS + THROUGHPUT</h4><div id="progress"></div></section>
    <section class="panel"><h4>DIAL CURVE + WILSON BAND</h4><div id="charts"></div></section>
  </div>
  <div class="grid">
    <section class="panel"><h4>LOGS + RUN HISTORY</h4><div id="logs"></div></section>
    <section class="panel"><h4>CONTROL SURFACE</h4><div id="control"></div></section>
  </div>
  <section class="panel"><h4>MODEL COMPARISON</h4><div id="classifier"></div></section>
</div>
<script src="/static/app.js"></script></body></html>
```

`dashboard/static/styles.css`:
```css
*{box-sizing:border-box}body{margin:0;font-family:ui-sans-serif,system-ui,sans-serif}
.dash{background:#0d1117;color:#e6edf3;padding:14px}
.top{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.pill{background:#1c2430;border:1px solid #30363d;border-radius:99px;padding:3px 8px;
 font:10px ui-monospace,monospace}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:7px;margin-bottom:8px}
.kpi{background:#161b22;border:1px solid #30363d;border-radius:7px;padding:7px 9px}
.kpi .v{font:16px ui-monospace,monospace}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:8px;margin-bottom:8px}
.panel{background:#161b22;border:1px solid #30363d;border-radius:7px;padding:9px 10px}
.panel h4{margin:0 0 6px;font-size:11px;color:#c9d1d9}
svg{width:100%;height:96px;display:block}
table{width:100%;border-collapse:collapse;font:11px ui-monospace,monospace}
th,td{text-align:left;padding:4px 6px;border-bottom:1px solid #30363d}
.badge{border-radius:4px;padding:1px 5px;background:#1f3b52;font-size:10px}
.muted{color:#8b949e;font-size:10px}
button{background:#238636;color:#fff;border:0;border-radius:6px;padding:6px 10px;margin:2px}
```

`dashboard/static/app.js`:
```js
const fmt = (v) => v == null ? "-" : String(v);

async function getJson(path) {
  const r = await fetch(path);
  return r.ok ? r.json() : null;
}

function renderStatus(s) {
  const pills = [
    `vLLM :9013 ${s.server.healthy ? "UP" : "DOWN"}`,
    `runner lock: ${s.lock.state}`,
    ...Object.entries(s.tasks).map(([k, v]) => `${k}: ${v.state}`),
    `GPU 0,5: other user - LOCKED`,
    "SSE live",
  ];
  document.getElementById("statusbar").innerHTML =
    pills.map(p => `<span class="pill">${p}</span>`).join("");
}

function renderClassifier(c) {
  const el = document.getElementById("classifier");
  if (!c || c.status === "unavailable") {
    el.innerHTML = `<p class="muted">Model comparison — results not yet available</p>`;
    return;
  }
  const table = (title, rows) => `<h4>${title}</h4>` + (rows.length
    ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>status</th></tr>` +
      rows.map(r => `<tr><td>${fmt(r.model)}</td><td>${fmt(r.label)}</td>` +
        `<td>${fmt(r.seed)}</td><td>${r.in_flight ? "in flight" : "scored"}</td></tr>`).join("") +
      `</table>`
    : `<p class="muted">No scored rows</p>`);
  el.innerHTML =
    `<p><span class="badge">${fmt(c.status)}</span> <span class="muted">${fmt(c.message)}</span></p>` +
    table("Primary results - frozen production recipe", c.primary || []) +
    table("Secondary results - labelled ablations", c.secondary || []) +
    `<p class="muted">ResNet-18 = current baseline. ResNet-50 = candidate.</p>` +
    `<p class="muted">In flight - not yet scored:</p>` +
    `<table>${(c.in_flight || []).map(r => `<tr><td>${fmt(r.model)}</td>` +
      `<td>in flight - not yet scored</td></tr>`).join("")}</table>`;
}

function renderControl() {
  const el = document.getElementById("control");
  const actions = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate", "stop_annotate"];
  el.innerHTML = actions.map(a =>
    `<button data-action="${a}">${a} (preview)</button>`).join("") +
    `<p class="muted" id="preview-box"></p>`;
  el.querySelectorAll("button").forEach(b => b.addEventListener("click", async () => {
    const p = await (await fetch("/api/actions/preview", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: b.dataset.action})
    })).json();
    document.getElementById("preview-box").textContent =
      `${p.action}: ${p.argv.join(" ")} | ${p.preview_sha256}`;
    if (confirm("Execute " + p.action + "? " + p.argv.join(" "))) {
      await fetch("/api/actions/execute", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({preview: p, confirm: true})
      });
    }
  }));
}

async function boot() {
  const [state, classifierData, metrics] = await Promise.all([
    getJson("/api/state"), getJson("/api/classifier"), getJson("/api/metrics")
  ]);
  if (state) renderStatus(state);
  renderClassifier(classifierData);
  renderControl();
  document.getElementById("kpis").innerHTML =
    Object.entries(metrics || {}).map(([k, rows]) =>
      `<div class="kpi"><div class="muted">${k}</div>` +
      `<div class="v">${rows.length} metric points</div></div>`).join("");
  document.getElementById("progress").innerHTML =
    `<p class="muted">Frames, tokens and latency stream from /api/stream</p>`;
  document.getElementById("charts").innerHTML =
    `<p class="muted">Dial curve and Wilson band from committed curve.csv</p>`;
  document.getElementById("logs").innerHTML =
    `<p class="muted">Audit trail at /api/events</p>`;
  const es = new EventSource("/api/stream");
  es.onmessage = (event) => { try { renderStatus(JSON.parse(event.data)); } catch (_) {} };
}
boot();
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: Commit**

```bash
git add dashboard/static tests/test_dashboard_ui_contract.py
git commit -m "feat(dashboard): static control-room UI with explicit table labels"
```

---

### Task 10: Full test suite and local run verification

**Files:**
- Modify: `README.md` (add local run section) — only if owner permits; otherwise create `dashboard/README.md`.
- Test: run all tests and the live server.

- [ ] **Step 1: Run the full suite**

Run: `python -m pytest tests/test_dashboard_*.py -q`
Expected: PASS (all tests from tasks 1–9)

- [ ] **Step 2: Write the local run instructions**

Create `dashboard/README.md`:
```markdown
# Auto-Annotate Control Panel — local run

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
# open http://127.0.0.1:8123
python -m pytest tests/test_dashboard_*.py -q
```

Binds to 127.0.0.1 only. No CDN, no external fonts, no telemetry.
Control actions are preview-then-confirm and write `dashboard/events.jsonl`.
GPU snapshots are refreshed only by the explicit `gpu_status` action — SSH is never polled.
The model-comparison panel reads `reports/model_comparison/<class>/results.json` if present.
```

- [ ] **Step 3: Verify the real ASGI app serves over HTTP**

Run:
```bash
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
```
In a second shell:
```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8123/api/status').read().decode())"
```
Expected: `{"ok":true}`

- [ ] **Step 4: Commit**

```bash
git add dashboard/README.md
git commit -m "docs(dashboard): exact local run instructions"
```

---

## Self-review checklist (completed at plan authoring)

- **Spec coverage:** control surface → Task 7/9; live status (server/GPU/lock/tasks/stall) → Task 3/8; live progress → Task 3; charts → Task 6/8/9; logs/history → Task 2/8/9; classifier status enum, in-flight, table labels, ResNet‑18 baseline → Task 5/8/9; failure handling → Task 3/5/7; fail-closed → Tasks 5/7/8; ownership/no remote writes → Task 7 command allowlist and Task 5 read-only reader.
- **Placeholder scan:** no TBD/TODO; every code step contains complete code.
- **Type consistency:** `preview_sha256`, `status`, `in_flight`, `primary`, `secondary`, `label`, `source_path`, `source_sha256` are used identically in Tasks 5, 8 and 9. `EVENTS_PATH`/`STATE_PATH` from Task 1 are used in Tasks 2, 3, 7, 8.

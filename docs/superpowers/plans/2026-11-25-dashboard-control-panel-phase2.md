# Auto-Annotate Control Panel — Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the six placeholders left by the first dashboard plan: live progress, dial charts, logs/history, GPU snapshot tiles, cancel/resume/gate actions, and classifier provenance.

**Architecture:** Phase 1 delivered the FastAPI shell, read-only adapters and a preview→confirm action gateway. Phase 2 wires the adapter functions into real endpoints, adds three small read-only adapters (`progress`, `logs`, GPU writer), and replaces the in-page placeholder text with rendered SVG/tables. No SSH polling, no writes to `reports/**` or gate folders, no real GPU/server action in tests. The dashboard binds to `127.0.0.1` only.

**Tech Stack:** Python 3.14, FastAPI 0.136.3, uvicorn, pytest 9, vanilla JS + inline SVG, no CDN, no external fonts, Playwright (ungoogled-chromium) for the browser check.

**Spec:** `docs/superpowers/specs/2026-11-24-dashboard-control-panel-design.md`.
**Phase 1 plan:** `docs/superpowers/plans/2026-11-25-dashboard-control-panel.md` (commits `c28e4b3`–`6b61564`).

---

## Global rules for every task (do not repeat in each step)

1. **File-scoped commits only.** `git add <explicit named files>` then `git commit`. NEVER `git add -A`, `git add .`, `git commit -a`, or `git commit -am`. The working tree contains unrelated user work.
2. **Do not touch:** `CONTEXT.md`, `CLAUDE.md`, `docs/agents/**`, `docs/superpowers/specs/**`, `DEEP_RESEARCH_*.md`, `HANDOFF*.md`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/**`, or anything under `scripts/` except the single new file named in Task 4.
3. **No real GPU/server/SSH actions in tests.** Always monkeypatch `subprocess.run` (or the writer) at the seam named in the task. Never run `release_gpu.ps1`, `launch_gpu.ps1`, `ssh`, `schtasks`, or `nvidia-smi` during pytest.
4. **Locate edit targets by symbol and distinctive code**, not by the line numbers in this plan or the Phase 1 plan (those numbers drift).
5. **A plan snippet is a draft.** If a supplied test and a supplied snippet disagree, the test is the acceptance contract; make the smallest code change that satisfies the test and report the deviation.
6. **Do not add a git worktree.** `.runner.lock` is repo-relative and machine-wide.

---

## File structure

```
dashboard/config.py          MODIFY  add progress/log/gate/class/stage constants
dashboard/state.py           MODIFY  progress percentiles + progress_from_file + GPU writer/age
dashboard/charts.py          MODIFY  dial_curves + chart_payload
dashboard/logs.py            CREATE  read-only log/run-history adapter
dashboard/classifier.py      MODIFY  per-row provenance view
dashboard/actions.py         MODIFY  cancel/resume_last_frame/open_gate + options in preview hash
dashboard/app.py             MODIFY  /api/progress /api/logs, real /api/charts, GPU cache, options
dashboard/static/index.html  MODIFY  #gpus + modal + stable panel ids
dashboard/static/styles.css  MODIFY  tiles, metrics, chart tiles, modal, filters
dashboard/static/app.js      MODIFY  renderProgress/renderGpu/renderCharts/renderLogs/renderControl/renderClassifier
scripts/gpu_status.ps1       CREATE  ONE read-only SSH nvidia-smi snapshot (no pkill/tmux/tasks)
tests/test_dashboard_state.py        MODIFY
tests/test_dashboard_app.py          MODIFY
tests/test_dashboard_charts.py       MODIFY
tests/test_dashboard_actions.py      MODIFY
tests/test_dashboard_classifier.py   MODIFY
tests/test_dashboard_ui_contract.py  MODIFY
tests/test_dashboard_logs.py         CREATE
tests/dashboard_browser_check.py     CREATE  (manual Playwright script, not pytest)
dashboard/README.md          MODIFY  final local run + browser check instructions
```

---

### Task 1: Live progress adapter and endpoint

**Files:**
- Modify: `dashboard/config.py` (append constants after `CURVE_FILES`)
- Modify: `dashboard/state.py` (add `_percentile`, extend `progress_snapshot`, add `progress_from_file`)
- Modify: `dashboard/app.py` (add `progress` to `snapshot()`, add `GET /api/progress`)
- Modify: `tests/test_dashboard_state.py`, `tests/test_dashboard_app.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_dashboard_state.py`)

```python
import json
from dashboard import config
from dashboard.state import progress_from_file, progress_snapshot


def test_progress_snapshot_latency_eta_and_tiles():
    rows = [
        {"ts": "2026-11-25T00:00:00+00:00", "prompt_tokens": 100, "completion_tokens": 10,
         "latency_s": 1.0, "n_bad_status": 0, "n_slices": 40,
         "tile_status": {"ok": 38, "empty": 2}, "bad_replies": []},
        {"ts": "2026-11-25T00:01:00+00:00", "prompt_tokens": 200, "completion_tokens": 20,
         "latency_s": 3.0, "n_bad_status": 1, "n_slices": 40,
         "tile_status": {"ok": 40}, "bad_replies": [{"tile": [1, 2]}]},
    ]
    snap = progress_snapshot(rows, planned=4, now_ts="2026-11-25T00:01:00+00:00")
    assert snap["tokens"] == 330
    assert snap["latency_p50"] == 2.0
    assert snap["latency_p95"] == 2.9
    assert snap["latency_max"] == 3.0
    assert snap["errors"] == 1
    assert snap["quarantine"] == 1
    assert snap["tiles_ok"] == 78
    assert snap["tiles_expected"] == 80
    # Spec §4.3: tile accounting is sum(tile_status) == n_slices, i.e. all
    # slices accounted for. (38 ok + 2 empty) + 40 == 80 expected -> balanced.
    # Do NOT revert this to `is False`: the original plan test was wrong and
    # made every healthy real run display "CHECK" (observation #56).
    assert snap["tiles_balanced"] is True
    assert snap["complete_tiles"] == 80
    assert snap["tokens_per_s"] == 5.5
    assert snap["eta_s"] == 60.0
    assert snap["last_frame"] == 2


def test_progress_from_file_uses_mtime_when_rows_have_no_ts(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text(json.dumps({"image": "f1.jpg", "n_slices": 2, "prompt_tokens": 50,
                                "tile_status": {"ok": 2}}) + "\n", encoding="utf-8")
    snap = progress_from_file(path, planned=10)
    assert snap["source"] == str(path)
    assert snap["done"] == 1
    assert snap["tokens"] == 50
    assert snap["tokens_per_s"] is None
    assert snap["eta_s"] is None
    assert snap["rate_basis"].startswith("file mtime")
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests -q -k "progress_snapshot_latency or progress_from_file"`
Expected: FAIL with `ImportError: cannot import name 'progress_from_file'`.

- [ ] **Step 3: Implement**

`dashboard/config.py` — append:

```python
# Live whole-frame annotation log (the scheduled task appends propose rows here).
LIVE_PROGRESS_PATH = REPORTS / "annotation/telehandler/raw_propose_full.jsonl"
PLANNED_FRAMES = 680  # HANDOFF-ANNOTATION.md score_pipeline --frames 680
```

`dashboard/state.py` — add this helper next to `progress_snapshot`:

```python
def _percentile(values, q):
    nums = sorted(float(v) for v in values
                  if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not nums:
        return None
    if len(nums) == 1:
        return round(nums[0], 4)
    pos = (len(nums) - 1) * q
    low = int(pos)
    high = min(low + 1, len(nums) - 1)
    return round(nums[low] + (nums[high] - nums[low]) * (pos - low), 4)
```

Replace the body of `progress_snapshot` (keep its signature and add `last_write_ts=None`) with:

```python
def progress_snapshot(rows, planned, now_ts=None,
                      stall_seconds=config.STALL_SECONDS, last_write_ts=None):
    now_ts = now_ts or now()
    tokens = sum(int(r.get("prompt_tokens") or 0) + int(r.get("completion_tokens") or 0)
                 for r in rows)
    complete_tiles = sum(sum((r.get("tile_status") or {}).values()) for r in rows)
    expected_tiles = sum(int(r.get("n_slices") or 0) for r in rows)
    latencies = [float(r["latency_s"]) for r in rows if r.get("latency_s") is not None]
    latencies += [float(r["seconds"]) for r in rows if r.get("seconds") is not None]
    errors = sum(int(r.get("n_bad_status") or 0) for r in rows)
    errors += sum(1 for r in rows if r.get("error") or r.get("status") == "error")
    quarantine = sum(len(r.get("bad_replies") or []) for r in rows)

    last = (rows[-1].get("ts") if rows and rows[-1].get("ts") else None) or last_write_ts
    stalled = False
    if last:
        try:
            delta = (datetime.fromisoformat(now_ts) - datetime.fromisoformat(last)).total_seconds()
        except (ValueError, TypeError):
            delta = float("inf")
        stalled = delta > stall_seconds

    tokens_per_s = None
    eta_s = None
    stamps = [r.get("ts") for r in rows if r.get("ts")]
    if len(stamps) >= 2:
        try:
            span = (datetime.fromisoformat(stamps[-1]) - datetime.fromisoformat(stamps[0])).total_seconds()
            if span > 0:
                tokens_per_s = round(tokens / span, 2)
                eta_s = round(max(planned - len(rows), 0) * span / len(rows), 1)
        except ValueError:
            pass

    return {
        "done": len(rows), "planned": planned, "tokens": tokens,
        "complete_tiles": complete_tiles,
        "tiles_ok": complete_tiles, "tiles_expected": expected_tiles,
        "tiles_balanced": expected_tiles > 0 and complete_tiles == expected_tiles,  # all slices accounted for; keep ok-only count in tiles_ok
        "errors": errors, "quarantine": quarantine,
        "latency_p50": _percentile(latencies, 0.50),
        "latency_p95": _percentile(latencies, 0.95),
        "latency_max": _percentile(latencies, 1.0),
        "tokens_per_s": tokens_per_s, "eta_s": eta_s,
        "last_write": last, "last_frame": rows[-1].get("image") if rows else None,
        "stalled": stalled,
    }


def progress_from_file(path=config.LIVE_PROGRESS_PATH, planned=config.PLANNED_FRAMES,
                       now_ts=None, stall_seconds=config.STALL_SECONDS):
    """Normalise the configured live JSONL; never recompute a scored metric."""
    path = Path(path)
    rows = read_jsonl(path)
    try:
        mtime = (datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                 if path.exists() else None)
    except OSError:
        mtime = None
    snap = progress_snapshot(rows, planned, now_ts=now_ts,
                             stall_seconds=stall_seconds, last_write_ts=mtime)
    snap["source"] = str(path)
    snap["rate_basis"] = ("row timestamps" if any(r.get("ts") for r in rows)
                          else "file mtime only - rate unavailable")
    return snap
```

`dashboard/app.py` — in `snapshot()` add `"progress": state.progress_from_file(),` and add endpoint:

```python
@app.get("/api/progress")
def api_progress(planned: int = Query(config.PLANNED_FRAMES, ge=1, le=100000)):
    return state.progress_from_file(planned=planned)
```

`tests/test_dashboard_app.py` — in fixture `hermetic_dashboard`, after the `gpu_snapshot` patch add:

```python
    monkeypatch.setattr(state, "progress_from_file", lambda *a, **k: {
        "done": 2, "planned": 4, "tokens": 330, "tokens_per_s": 5.5,
        "eta_s": 60.0, "latency_p50": 2.0, "latency_p95": 2.9, "latency_max": 3.0,
        "stalled": False, "source": "fake://progress.jsonl",
        "rate_basis": "row timestamps", "last_write": "2026-11-25T00:01:00+00:00",
    })
```

Add test:

```python
def test_progress_endpoint():
    data = client.get("/api/progress").json()
    assert data["done"] == 2 and data["eta_s"] == 60.0
    assert "lock" in client.get("/api/state").json()
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (48 dashboard tests — 46 existing + 2 new).

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/config.py dashboard/state.py dashboard/app.py tests/test_dashboard_state.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): live progress adapter and endpoint"
```

---

### Task 2: Dial curves with Wilson bands and small multiples

**Files:** Modify `dashboard/charts.py`, `dashboard/app.py`, `tests/test_dashboard_charts.py`, `tests/test_dashboard_app.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_dashboard_charts.py`)

```python
from dashboard.charts import dial_curves, chart_payload

ROWS = [
    {"arm": "arm-b", "column": "twins-allowed", "threshold": "0.9",
     "false_accept_rate": "0.0", "false_accept_wilson_lo": "0.0",
     "false_accept_wilson_hi": "0.018754",
     "false_reject_rate": "0.1", "false_reject_wilson_lo": "0.08",
     "false_reject_wilson_hi": "0.12",
     "touches_rate": "0.4", "touches_wilson_lo": "0.35",
     "touches_wilson_hi": "0.45"},
    {"arm": "arm-b", "column": "twins-allowed", "threshold": "0.6",
     "false_accept_rate": "0.01", "false_accept_wilson_lo": "0.005",
     "false_accept_wilson_hi": "0.02",
     "false_reject_rate": "0.2", "false_reject_wilson_lo": "0.18",
     "false_reject_wilson_hi": "0.22",
     "touches_rate": "0.5", "touches_wilson_lo": "0.45",
     "touches_wilson_hi": "0.55"},
]


def test_dial_curves_sorted_and_banded():
    curves = dial_curves(ROWS)
    assert [c["metric"] for c in curves] == ["false_accept", "false_reject", "touches"]
    fa = curves[0]
    assert fa["viewBox"] == "0 0 200 60"
    assert [p["threshold"] for p in fa["points"]] == [0.6, 0.9]
    assert fa["band"][0] == "polygon"
    assert len(fa["band"][3].split()) == 4
    assert all(0 <= y <= 60 for _, y in fa["band"][1] + fa["band"][2])


def test_chart_payload_uses_small_multiples():
    payload = chart_payload({"crop-verification/telehandler": ROWS})
    assert len(payload["dials"]) == 3
    assert {t["row"] for t in payload["multiples"]} == {0}
    assert all(t["title"] for t in payload["multiples"])
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests -q -k "dial_curves or chart_payload"`
Expected: FAIL with `ImportError: cannot import name 'dial_curves'`.

- [ ] **Step 3: Implement** (append to `dashboard/charts.py`)

```python
DIAL_METRICS = ("false_accept", "false_reject", "touches")


def dial_curves(rows, metrics=DIAL_METRICS, height=60, width=200):
    """Build one labelled curve + Wilson band per metric x (arm, column)."""
    curves = []
    groups = {}
    for row in rows:
        groups.setdefault((row.get("arm", "?"), row.get("column", "?")), []).append(row)
    for metric in metrics:
        rate_key = f"{metric}_rate"
        lo_key = f"{metric}_wilson_lo"
        hi_key = f"{metric}_wilson_hi"
        for (arm, column), group in groups.items():
            ordered = sorted(group, key=lambda r: float(r.get("threshold") or 0))
            points = []
            intervals = []
            for row in ordered:
                try:
                    threshold = float(row["threshold"])
                    rate = float(row[rate_key])
                    lo = float(row[lo_key])
                    hi = float(row[hi_key])
                except (KeyError, TypeError, ValueError):
                    continue
                points.append({"threshold": threshold, "rate": round(rate, 6)})
                intervals.append((lo, hi))
            if not points:
                continue
            curves.append({
                "metric": metric, "arm": arm, "column": column,
                "title": f"{metric} - {arm} / {column}",
                "viewBox": f"0 0 {width} {height}",
                "points": points,
                "band": wilson_band(intervals, height=height, width=width),
            })
    return curves


def chart_payload(curves_by_key):
    """Assemble dial curves for the charts panel; no fake placeholder series."""
    dials = []
    for key, rows in curves_by_key.items():
        for curve in dial_curves(rows):
            curve["source"] = key
            dials.append(curve)
    tiles = small_multiples([(f"{c['title']} | {c['source']}", c["points"]) for c in dials])
    return {"dials": dials, "multiples": tiles}
```

Replace the body of `api_charts` in `dashboard/app.py` (keep the route decorator and signature):

```python
@app.get("/api/charts")
def api_charts():
    curves = {key: metrics.load_curve(path) for key, path in config.CURVE_FILES.items()}
    payload = charts.chart_payload(curves)
    payload["progress"] = state.progress_from_file()
    return payload
```

`tests/test_dashboard_app.py` — add:

```python
def test_charts_endpoint_returns_real_dials():
    data = client.get("/api/charts").json()
    assert "dials" in data and "multiples" in data
    assert all("band" in d for d in data["dials"])
    assert data["progress"]["done"] == 2
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (51 dashboard tests).

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/charts.py dashboard/app.py tests/test_dashboard_charts.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): dial curves with Wilson bands and small multiples"
```

---

### Task 3: Read-only logs and run history

**Files:** Create `dashboard/logs.py`, `tests/test_dashboard_logs.py`; Modify `dashboard/app.py`

- [ ] **Step 1: Write the failing tests** (`tests/test_dashboard_logs.py`)

```python
import hashlib
import json
from dashboard import config, logs


def _seed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    run = tmp_path / "phase0/telehandler"
    run.mkdir(parents=True)
    row = {"crop_id": "c0003", "arm": "arm-a", "ts": "2026-11-25T00:00:00+00:00",
           "prompt_tokens": 10, "raw": json.dumps({"verdict": "uncertain"})}
    (run / "discovery.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (run / "discovery_console.log").write_text(
        "  50/823 c0066 arm-a: prompt=938 completion=105 latency=1.2107s json_ok=True\n",
        encoding="utf-8")
    return run


def test_logs_payload_is_read_only_and_bounded(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    payload = logs.logs_payload(tail=10)
    assert payload["logs"]
    assert any(r["verdict"] == "uncertain" for r in payload["logs"])
    assert any(r["severity"] == "info" for r in payload["logs"])
    assert all(set(r) >= {"ts", "source", "crop", "arm", "verdict", "severity", "detail"}
               for r in payload["logs"])


def test_run_history_reports_artifact_hash(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    history = logs.run_history()
    row = next(r for r in history if r["path"].endswith("discovery.jsonl"))
    artifact = config.REPORTS / "phase0/telehandler/discovery.jsonl"
    expected = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert row["sha256"] == expected
    assert row["rows"] == 1
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests -q -k dashboard_logs`
Expected: FAIL with `ModuleNotFoundError: No module named 'dashboard.logs'`.

- [ ] **Step 3: Implement** (`dashboard/logs.py`)

```python
"""Read-only view over finished JSONL/console artifacts. Never writes a file."""

import hashlib
import json
import re
from pathlib import Path

from dashboard import config
from dashboard.state import read_jsonl

RUN_FILES = (
    "phase0/telehandler/discovery.jsonl",
    "phase0/telehandler/dry_run.jsonl",
    "phase0/telehandler/raw.jsonl",
    "phase0/telehandler/raw_sealed.jsonl",
    "confirmation/concrete_mixer_truck/discovery.jsonl",
    "confirmation/concrete_mixer_truck/measurement.jsonl",
    "confirmation/concrete_mixer_truck/sealed.jsonl",
)
CONSOLE_GLOB = "phase0/telehandler/*_console.log"
ORCHESTRATOR_GLOB = "confirmation/*/orchestrator/events.jsonl"
PROGRESS_RE = re.compile(
    r"(?P<n>\d+)/(?P<total>\d+)\s+(?P<crop>\S+)\s+(?P<arm>\S+):\s+"
    r"prompt=(?P<prompt>\d+)\s+completion=(?P<completion>\d+)\s+"
    r"latency=(?P<latency>[\d.]+)s\s+json_ok=(?P<ok>\S+)")


def source_paths():
    paths = [config.REPORTS / rel for rel in RUN_FILES]
    paths += sorted(config.REPORTS.glob(CONSOLE_GLOB))
    paths += sorted(config.REPORTS.glob(ORCHESTRATOR_GLOB))
    return [p for p in paths if p.is_file()]


def _row(ts, source, crop=None, arm=None, verdict=None, severity="info", detail=""):
    return {"ts": ts, "source": str(source), "crop": crop, "arm": arm,
            "verdict": verdict, "severity": severity, "detail": detail}


def read_source(path, tail=50):
    path = Path(path)
    if not path.is_file():
        return []
    rows = []
    if path.suffix == ".jsonl":
        for raw in read_jsonl(path):
            verdict = None
            severity = "info"
            if isinstance(raw.get("raw"), str):
                try:
                    parsed = json.loads(raw["raw"])
                    if isinstance(parsed, dict):
                        verdict = parsed.get("verdict") or parsed.get("label")
                except (ValueError, TypeError):
                    pass
            if raw.get("error") or raw.get("status") == "error" or raw.get("reply_json_ok") is False:
                severity = "error"
            elif verdict == "uncertain" or raw.get("event") == "gate-waiting":
                severity = "warning"
            rows.append(_row(raw.get("ts"), path.name,
                             crop=raw.get("crop_id") or raw.get("image"),
                             arm=raw.get("arm"), verdict=verdict, severity=severity,
                             detail=raw.get("event") or raw.get("gate") or
                                    f"prompt={raw.get('prompt_tokens')} latency={raw.get('latency_s')}"))
    else:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-tail:]:
            match = PROGRESS_RE.search(line)
            if match:
                rows.append(_row(None, path.name, crop=match.group("crop"),
                                 arm=match.group("arm"), severity="info",
                                 detail=f"{match.group('n')}/{match.group('total')} "
                                        f"latency={match.group('latency')}s "
                                        f"json_ok={match.group('ok')}"))
            else:
                rows.append(_row(None, path.name, severity="info", detail=line.strip()))
    return rows[-tail:]


def run_history():
    out = []
    for path in source_paths():
        try:
            raw = path.read_bytes()
            rows = read_jsonl(path) if path.suffix == ".jsonl" else []
            out.append({
                "path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw), "rows": len(rows),
                "last_ts": rows[-1].get("ts") if rows else None,
            })
        except OSError:
            continue
    return out


def logs_payload(tail=50):
    collected = []
    for path in source_paths():
        collected.extend(read_source(path, tail))
    return {"logs": collected[-tail:], "history": run_history()[:tail]}
```

`dashboard/app.py` — add import `logs` to the `from dashboard import ...` line and add endpoint:

```python
@app.get("/api/logs")
def api_logs(tail: int = Query(50, ge=1, le=200)):
    return logs.logs_payload(tail)
```

`tests/test_dashboard_app.py` — add:

```python
def test_logs_endpoint_separate_from_events():
    data = client.get("/api/logs").json()
    assert set(data) == {"logs", "history"}
    assert client.get("/api/events").status_code == 200
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (55 dashboard tests).

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/logs.py dashboard/app.py tests/test_dashboard_logs.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): read-only logs and run-history endpoint"
```

---

### Task 4: GPU one-shot writer and a safe gpu_status action

**Files:** Create `scripts/gpu_status.ps1`; Modify `dashboard/state.py`, `dashboard/actions.py`, `dashboard/app.py`, `tests/test_dashboard_state.py`, `tests/test_dashboard_actions.py`, `tests/test_dashboard_app.py`

**Safety note (do not deviate):** the old `gpu_status` command ran `scripts/release_gpu.ps1 -CheckOnly`. That script's own source and `.scratch/release_when_done.ps1` confirm `-CheckOnly` does **not** gate its SSH payload: it still runs `pkill`/`tmux kill-window` and can kill the vLLM server. Replace it with the new read-only script below. Never poll SSH on a timer; only the user-triggered action writes the snapshot.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_dashboard_state.py`)

```python
from dashboard.state import extract_gpu_csv, gpu_snapshot, write_gpu_snapshot

STDOUT = """=== GPU snapshot: one read-only SSH connection ===
0, 446 MiB
1, 8 MiB
2, 6 MiB
3, 4 MiB
4, 4420 MiB
5, 4046 MiB
== end ==
"""


def test_extract_gpu_csv_and_write_snapshot(tmp_path):
    csv_text = extract_gpu_csv(STDOUT)
    assert csv_text.startswith("0, 446 MiB")
    assert "=== GPU" not in csv_text
    path = tmp_path / "state.json"
    gpu = write_gpu_snapshot(STDOUT, path, now_ts="2026-11-25T00:00:00+00:00")
    assert gpu["ts"] == "2026-11-25T00:00:00+00:00"
    assert gpu["source"] == "gpu_status action"
    assert not (tmp_path / "state.json.tmp").exists()
    snap = gpu_snapshot(path)
    assert [r["index"] for r in snap["gpus"]] == [0, 1, 2, 3, 4, 5]
    assert snap["gpus"][5]["forbidden"] is True
    assert snap["age_s"] is not None


def test_write_gpu_snapshot_refuses_empty_stdout(tmp_path):
    try:
        write_gpu_snapshot("no gpu rows here", tmp_path / "state.json")
    except ValueError as exc:
        assert "nvidia-smi" in str(exc)
    else:
        raise AssertionError("empty nvidia-smi stdout must be refused")
```

Append to `tests/test_dashboard_actions.py`:

```python
def test_gpu_status_action_is_read_only_script(tmp_path):
    p = actions.preview("gpu_status", tmp_path / "events.jsonl")
    assert p["argv"] == ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"]
    assert all("release_gpu" not in part for part in p["argv"])
    assert all("pkill" not in part.lower() for part in p["argv"])
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests -q -k "extract_gpu_csv or gpu_status_action"`
Expected: FAIL with `ImportError: cannot import name 'extract_gpu_csv'`.

- [ ] **Step 3: Implement**

`scripts/gpu_status.ps1` (new file — the ONLY file added under `scripts/`):

```powershell
[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja'
)

# ONE read-only connection. No pkill, no tmux, no scheduled tasks, no writes on the GPU box.
$ErrorActionPreference = 'Stop'
$payload = @'
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
'@
$payload = ($payload -replace "`r", '')

Write-Host '=== GPU snapshot: one read-only SSH connection ==='
$payload | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - snapshot not updated."
}
Write-Host '== end =='
```

`dashboard/state.py` — add these functions after `gpu_snapshot`; then replace `gpu_snapshot` body as shown:

```python
def extract_gpu_csv(stdout):
    """Keep only nvidia-smi CSV rows (with or without the MiB header)."""
    lines = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit() and "MiB" in parts[1]:
            lines.append(f"{parts[0]}, {parts[1]}")
    return "\n".join(lines)


def write_gpu_snapshot(stdout, state_path=config.STATE_PATH, now_ts=None):
    csv_text = extract_gpu_csv(stdout)
    if not csv_text:
        raise ValueError("no nvidia-smi rows found in gpu_status stdout")
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError, TypeError):
        pass
    data["gpu"] = {"ts": now_ts or now(), "nvidia_smi": csv_text,
                   "source": "gpu_status action"}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return data["gpu"]


def gpu_snapshot(state_path=config.STATE_PATH):
    """Last verified nvidia-smi output captured by an action, never a live SSH poll."""
    try:
        data = json.loads(Path(state_path).read_text(encoding="utf-8"))
        gpu = data.get("gpu", {})
        ts = gpu.get("ts")
        age = None
        if ts:
            try:
                age = round((datetime.now(timezone.utc) -
                             datetime.fromisoformat(ts)).total_seconds(), 1)
            except (ValueError, TypeError):
                pass
        return {"ts": ts, "gpus": parse_gpu_csv(gpu.get("nvidia_smi", "")),
                "age_s": age}
    except (OSError, ValueError, TypeError):
        return {"ts": None, "gpus": [], "age_s": None}
```

`dashboard/actions.py` — replace the `gpu_status` entry in `COMMANDS`:

```python
    "gpu_status": ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"],
```

`dashboard/app.py` — change the import of `read_events` to `append_event, read_events`; add this helper just above `api_status`, and replace the body of `api_execute`:

```python
def _execute(payload):
    record = do_execute(payload.get("preview"), payload.get("confirm") is True,
                        events_path=config.EVENTS_PATH)
    if record.get("target") == "gpu_status" and record.get("result") == "ok":
        try:
            snap = state.write_gpu_snapshot(record.get("stdout"))
            record["gpu_snapshot"] = {"ts": snap["ts"],
                                      "rows": len(state.parse_gpu_csv(snap["nvidia_smi"]))}
        except ValueError as exc:
            record["gpu_snapshot_error"] = str(exc)
            append_event(config.EVENTS_PATH, {"action": "gpu_snapshot",
                                              "result": "failed", "reason": str(exc)})
    return record


@app.post("/api/actions/execute")
def api_execute(payload: dict):
    try:
        return _execute(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

`tests/test_dashboard_app.py` — in fixture add:

```python
    monkeypatch.setattr(state, "write_gpu_snapshot", lambda *a, **k: {
        "ts": "2026-11-25T00:00:00+00:00", "nvidia_smi": "1, 4 MiB\n2, 4 MiB"})
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (58 dashboard tests). No real SSH or GPU action runs.

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add scripts/gpu_status.ps1 dashboard/state.py dashboard/actions.py dashboard/app.py tests/test_dashboard_state.py tests/test_dashboard_actions.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): one-shot GPU snapshot writer and read-only status action"
```

---

### Task 5: cancel / resume_last_frame / open_gate and the stage selector

**Files:** Modify `dashboard/config.py`, `dashboard/actions.py`, `dashboard/app.py`, `tests/test_dashboard_actions.py`, `tests/test_dashboard_app.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_dashboard_actions.py`)

```python
import json as _json


def test_cancel_and_resume_are_allowlisted(tmp_path):
    cancel = actions.preview("cancel", tmp_path / "events.jsonl")
    resume = actions.preview("resume_last_frame", tmp_path / "events.jsonl")
    assert "Stop-ScheduledTask" in " ".join(cancel["argv"])
    assert "annotate_verify150" in " ".join(cancel["argv"])
    assert "Start-ScheduledTask" in " ".join(resume["argv"])
    assert "annotate_full" in " ".join(resume["argv"])


def test_open_gate_displays_path_only_and_writes_nothing(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("open_gate",
                        {"class": "telehandler", "gate": "07-verdict"}, events)
    assert p["argv"] is None
    assert p["answer_file"].endswith("telehandler/gates/07-verdict/answers.txt")
    assert p["checks"]["never_writes_answer"] is True
    r = actions.execute(p, confirm=True, events_path=events)
    assert r["result"] == "displayed"
    assert r["answer_file"] == p["answer_file"]
    assert calls == []
    assert not (tmp_path / "answers.txt").exists()


def test_preview_validates_stage_class_and_gate(tmp_path):
    for options in ({"stage": "rm_rf"}, {"class": "../escape"}, {"gate": "99-nope"}):
        try:
            actions.preview("start_annotate", options, tmp_path / "events.jsonl")
        except ValueError as exc:
            assert "not allowlisted" in str(exc)
        else:
            raise AssertionError(f"options {options} must be refused")
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests -q -k "cancel_and_resume or open_gate_displays or validates_stage"`
Expected: FAIL with `ValueError: action 'cancel' is not allowlisted`.

- [ ] **Step 3: Implement**

`dashboard/config.py` — append:

```python
EXPERIMENT = "confirmation"
CLASSES = ("concrete_mixer_truck", "telehandler")
STAGES = ("propose", "verify", "score")
GATES = (
    "01-design-screening", "02-definition", "03-server-go", "03b-discovery-go",
    "03c-discovery-decision", "04-round-1", "05-round-2", "06-sealed-go", "07-verdict",
)
```

`dashboard/actions.py` — replace `COMMANDS` with (keep `launch_gpu`, `release_gpu`, `start_annotate`, `stop_annotate` unchanged; `gpu_status` stays as Task 4 left it):

```python
COMMANDS = {
    "launch_gpu": ["powershell", "-NoProfile", "-File", "scripts/launch_gpu.ps1"],
    "release_gpu": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-StopTasks"],
    "gpu_status": ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"],
    "start_annotate": ["powershell", "-NoProfile", "-Command",
                       "Start-ScheduledTask -TaskName annotate_full"],
    "stop_annotate": ["powershell", "-NoProfile", "-Command",
                      "Stop-ScheduledTask -TaskName annotate_full"],
    "cancel": ["powershell", "-NoProfile", "-Command",
               "Stop-ScheduledTask -TaskName annotate_full -ErrorAction SilentlyContinue; "
               "Stop-ScheduledTask -TaskName annotate_verify150 -ErrorAction SilentlyContinue"],
    "resume_last_frame": ["powershell", "-NoProfile", "-Command",
                          "Start-ScheduledTask -TaskName annotate_full"],
}
# open_gate is deliberately NOT in COMMANDS: it has no command, only a path to display.
DISPLAY_ONLY_ACTIONS = ("open_gate",)
```

Replace `preview` with:

```python
def preview(action, options=None, events_path=config.EVENTS_PATH, extra_checks=None):
    if action not in COMMANDS and action not in DISPLAY_ONLY_ACTIONS:
        raise ValueError(f"action {action!r} is not allowlisted")
    options = dict(options or {})
    for field, allowed in (("stage", config.STAGES), ("class", config.CLASSES),
                           ("gate", config.GATES)):
        value = options.get(field)
        if value is not None and value not in allowed:
            raise ValueError(f"{field} {value!r} is not allowlisted")
    payload = {
        "action": action, "ts": now(),
        "argv": list(COMMANDS[action]) if action in COMMANDS else None,
        "options": {k: options.get(k) for k in ("stage", "class", "gate")},
        "checks": {"gpus": list(config.ALLOWED_GPUS),
                   "forbidden_gpus": list(config.FORBIDDEN_GPUS),
                   "maxlen_frame": config.MAXLEN_FRAME,
                   "maxlen_crop": config.MAXLEN_CROP,
                   "port": config.SERVER_PORT},
        "answer_file": None,
    }
    payload["checks"].update(extra_checks or {})
    if action == "open_gate":
        cls, gate = options.get("class"), options.get("gate")
        if not cls or not gate:
            raise ValueError("open_gate requires class and gate")
        answer = (config.REPORTS / config.EXPERIMENT / cls / "gates" / gate / "answers.txt")
        root = (config.REPORTS / config.EXPERIMENT).resolve()
        if root not in answer.resolve().parents:
            raise ValueError("gate answer path escapes reports root")
        payload["answer_file"] = str(answer.relative_to(config.REPO))
        payload["answer_file_exists"] = answer.is_file()
        payload["checks"].update({"display_only": True,
                                  "never_writes_answer": True,
                                  "never_advances_gate": True})
    payload["preview_sha256"] = _digest(payload)
    append_event(events_path, {"action": "preview", "target": action,
                               "preview_sha256": payload["preview_sha256"]})
    return payload
```

In `execute`, change the allowlist guard from `if not isinstance(action, str) or action not in COMMANDS:` to:

```python
    if not isinstance(action, str) or (action not in COMMANDS
                                       and action not in DISPLAY_ONLY_ACTIONS):
```

and insert this block immediately before `argv = COMMANDS[action]`:

```python
    if action in DISPLAY_ONLY_ACTIONS:
        record = {"action": "execute", "target": action,
                  "preview_sha256": digest, "result": "displayed",
                  "returncode": None, "argv": None,
                  "answer_file": preview_payload.get("answer_file"),
                  "stdout": "", "stderr": ""}
        append_event(events_path, record)
        return record
```

`dashboard/app.py` — replace `api_preview` body:

```python
@app.post("/api/actions/preview")
def api_preview(payload: dict):
    action = payload.get("action")
    if not isinstance(action, str) or (action not in COMMANDS
                                       and action not in DISPLAY_ONLY_ACTIONS):
        raise HTTPException(status_code=400, detail=f"action {action!r} is not allowlisted")
    extra = {}
    if action == "resume_last_frame":
        extra = state.progress_from_file()
    try:
        return do_preview(action, options=payload.get("options") or {},
                          events_path=config.EVENTS_PATH, extra_checks=extra)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
```

Update the app import line to `from dashboard.actions import COMMANDS, DISPLAY_ONLY_ACTIONS`.

`tests/test_dashboard_app.py` — add:

```python
def test_preview_open_gate_and_rejects_bad_stage():
    p = client.post("/api/actions/preview", json={
        "action": "open_gate", "options": {"class": "telehandler", "gate": "07-verdict"},
    }).json()
    assert p["answer_file"].endswith("answers.txt")
    assert p["argv"] is None
    assert client.post("/api/actions/preview", json={
        "action": "start_annotate", "options": {"stage": "drop-tables"},
    }).status_code == 400
    r = client.post("/api/actions/preview", json={"action": "resume_last_frame"})
    assert r.json()["checks"]["done"] == 2
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (62 dashboard tests). `open_gate` never calls subprocess and never writes a gate file.

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/config.py dashboard/actions.py dashboard/app.py tests/test_dashboard_actions.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): cancel, resume, gate display and stage selector"
```

---

### Task 6: Classifier per-row provenance

**Files:** Modify `dashboard/classifier.py`, `dashboard/app.py`, `tests/test_dashboard_classifier.py`, `tests/test_dashboard_app.py`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_dashboard_classifier.py`)

```python
from dashboard.classifier import provenance_for_row


def test_provenance_aliases_and_fail_closed_display(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete", "split_id": "split-42",
        "rows": [
            {"model": "resnet18", "table": "primary", "in_flight": False,
             "provenance": {"checkpoint_hash": "abc123",
                            "library_versions": {"torch": "2.6"},
                            "split_id": "split-42", "source_json": "local/one.json",
                            "source_json_sha256": "d" * 64}},
            {"model": "resnet50", "table": "primary", "in_flight": False,
             "provenance": {}},
        ], "baseline": {"model": "resnet18"},
    })
    result = load_results(root)
    first = provenance_for_row(result["rows"][0], result)
    assert first["checkpoint_sha256"] == "abc123"
    assert first["library_versions"] == {"torch": "2.6"}
    assert first["split_id"] == "split-42"
    assert first["source_path"] == "local/one.json"
    assert first["source_sha256"] == "d" * 64
    second = provenance_for_row(result["rows"][1], result)
    assert all(v == "not recorded" for v in second.values())
    assert result["rows"][0]["provenance_view"] == first
```

- [ ] **Step 2: Run to verify it fails**

Run: `python -m pytest tests -q -k provenance`
Expected: FAIL with `ImportError: cannot import name 'provenance_for_row'`.

- [ ] **Step 3: Implement** (append to `dashboard/classifier.py`)

```python
PROVENANCE_ALIASES = {
    "checkpoint_sha256": ("checkpoint_sha256", "checkpoint_hash", "ckpt_sha256"),
    "library_versions": ("library_versions", "libs", "versions"),
    "split_id": ("split_id", "split"),
    "source_path": ("source_path", "source_json"),
    "source_sha256": ("source_sha256", "source_json_sha256"),
}


def provenance_for_row(row, result=None):
    """Normalise per-row provenance; missing values are labelled, never invented."""
    source = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
    result = result or {}
    view = {}
    for field, aliases in PROVENANCE_ALIASES.items():
        value = next((source[a] for a in aliases if source.get(a) not in (None, "")), None)
        if value is None and field in ("split_id", "source_path", "source_sha256"):
            value = result.get(field)
        view[field] = value if value not in (None, "") else "not recorded"
    return view
```

In `load_results`, after `data["rows"] = _label_rows(...)`, add:

```python
    for row in data["rows"]:
        row["provenance_view"] = provenance_for_row(row, data)
    data.setdefault("split_id", data.get("split_id") or "not recorded")
```

In `_failed`, add `"split_id": "not recorded"` to the returned dict.

`dashboard/app.py` — in `api_classifier`, add `"split_id": result.get("split_id", "not recorded")` to the response dict (both the `result is None` branch and the normal branch).

`tests/test_dashboard_app.py` — add:

```python
def test_classifier_endpoint_exposes_provenance():
    data = client.get("/api/classifier").json()
    assert "split_id" in data
    assert "provenance_view" in data["primary"][0]
```

Note: the hermetic classifier fixture row has no `provenance_view`; update the fixture row to include `"provenance_view": {k: "not recorded" for k in (
    "checkpoint_sha256", "library_versions", "split_id", "source_path", "source_sha256")}`.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (64 dashboard tests).

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/classifier.py dashboard/app.py tests/test_dashboard_classifier.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): per-row classifier provenance with fail-closed labels"
```

---

### Task 7: Render every panel (frontend-design)

**Files:** Modify `dashboard/static/index.html`, `dashboard/static/styles.css`, `dashboard/static/app.js`, `tests/test_dashboard_ui_contract.py`

Apply the established control-room aesthetic from `styles.css`: dense instrument surface, local fonts only, functional accents (cyan instrument / green up / amber in-flight / red fault), tabular numerals, no CDN. **Design intent:** an operator should read state at a glance — every number carries its unit and source, colour is never the sole encoding, and in-flight/partial data is visually separated from scored/committed data.

- [ ] **Step 1: Write the failing contract test** (append to `tests/test_dashboard_ui_contract.py`)

```python
def test_phase2_renderers_and_labels():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for fn in ("renderProgress", "renderGpu", "renderCharts", "renderLogs",
               "renderControl", "renderClassifier", "escapeHtml"):
        assert f"function {fn}" in js
    for label in ("ETA", "p50", "p95", "tok/s", "Wilson", "not recorded",
                  "answer file", "stage", "one SSH"):
        assert label in js
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="gpus"' in html and 'id="confirm-modal"' in html
```

- [ ] **Step 2: Run to verify it fails**

Run: `python -m pytest tests -q -k dashboard_ui_contract`
Expected: FAIL with `AssertionError`.

- [ ] **Step 3: Implement**

`dashboard/static/index.html` — keep all existing IDs; add a GPU row after `#statusbar` and a modal before the script tag:

```html
  <div id="gpus" class="gpus"></div>
```

```html
<div id="confirm-modal" class="modal" hidden>
  <div class="modal-box" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
    <h4 id="confirm-title">CONFIRM ACTION</h4>
    <pre id="confirm-detail"></pre>
    <p class="muted">Preview then confirm. Every execution is written to the audit log.
      Gate actions only display the owner's answers.txt path; they never write an answer.</p>
    <button data-act="confirm">Confirm</button>
    <button data-act="cancel" class="secondary">Cancel</button>
  </div>
</div>
```

`dashboard/static/styles.css` — append (preserve all existing rules):

```css
/* Phase 2 instrument surfaces */
.gpus { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));
        gap:6px; margin-bottom:10px; }
.gpu-tile { background:var(--surface-2); border:1px solid var(--line); border-left:3px solid var(--accent);
            border-radius:var(--radius); padding:6px 8px; min-width:0; }
.gpu-tile.forbidden { border-left-color:var(--down); }
.gpu-tile.ours { border-left-color:var(--up); }
.gpu-tile .g-n { font:600 11px var(--font-data); }
.gpu-tile .g-mib { font:600 15px var(--font-data); font-variant-numeric:tabular-nums; }
.snapshot-age { color:var(--flight); }
.metric-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,118px),1fr));
               gap:6px; margin:6px 0; }
.metric { background:var(--surface-2); border:1px solid var(--line-soft); border-radius:4px;
          padding:5px 7px; min-width:0; }
.metric .k { color:var(--text-dim); font-size:9px; letter-spacing:.06em; }
.metric .val { font:600 14px var(--font-data); font-variant-numeric:tabular-nums; }
.metric.stall .val { color:var(--down); }
.bar-track { height:8px; background:var(--surface-2); border:1px solid var(--line);
             border-radius:99px; overflow:hidden; }
.bar-fill { height:100%; background:var(--accent); }
.chart-tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));
               gap:7px; }
.chart-tile { background:var(--surface-2); border:1px solid var(--line-soft);
              border-radius:4px; padding:6px; min-width:0; }
.chart-tile h5 { margin:0 0 4px; font:600 10px var(--font-display); color:var(--text-dim); }
.chart-tile svg { height:80px; }
.chart-tile .ref { stroke:var(--flight); stroke-dasharray:3 3; stroke-width:1; }
.filterbar { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:6px; }
.filterbar input, .filterbar select { background:var(--surface-2); color:var(--text);
  border:1px solid var(--line); border-radius:4px; padding:4px 6px; font:10px var(--font-data); }
.badge[data-tone="success"] { color:var(--up); border-color:var(--up); }
.badge[data-tone="warning"] { color:var(--flight); border-color:var(--flight); }
.badge[data-tone="error"] { color:var(--down); border-color:var(--down); }
.prov { margin:3px 0; font-size:10px; color:var(--text-dim); }
.prov code { color:var(--text); }
.modal { position:fixed; inset:0; background:rgba(0,0,0,.7); display:grid; place-items:center; z-index:10; }
.modal[hidden] { display:none; }
.modal-box { background:var(--surface); border:1px solid var(--accent); border-radius:var(--radius);
             padding:14px; max-width:min(92vw,560px); }
.modal-box h4 { margin:0 0 8px; font:600 12px var(--font-display); letter-spacing:.12em; }
.modal-box pre { white-space:pre-wrap; overflow-wrap:anywhere; background:var(--surface-2);
                 border:1px solid var(--line-soft); padding:8px; border-radius:4px; }
button.secondary { background:var(--surface-2); border-color:var(--line); }
@media (max-width:480px) { .chart-tiles { grid-template-columns:1fr; } }
```

`dashboard/static/app.js` — keep `getJson`, `fmt`, `renderStatus`, `boot` structure; add `escapeHtml` and the renderers. Replace the placeholder assignments in `boot()` with calls to these renderers. Key implementation contract (write real code, not these comments):

```js
function escapeHtml(v) {
  return String(v == null ? "-" : v).replace(/[&<>"']/g, (c) => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function metric(k, val, cls) {
  return `<div class="metric ${cls || ""}"><div class="k">${escapeHtml(k)}</div>` +
         `<div class="val">${escapeHtml(val)}</div></div>`;
}

function renderProgress(p) {
  if (!p) return;
  const el = document.getElementById("progress");
  const pct = p.planned ? Math.min(100, (p.done / p.planned) * 100) : 0;
  el.innerHTML =
    `<div class="bar-track" role="progressbar" aria-valuenow="${p.done}" ` +
    `aria-valuemin="0" aria-valuemax="${p.planned}"><div class="bar-fill" ` +
    `style="width:${pct}%"></div></div>` +
    `<div class="metric-grid">` +
    metric("frames", `${p.done}/${p.planned}`) +
    metric("tokens", p.tokens) +
    metric("tok/s", p.tokens_per_s == null ? "-" : p.tokens_per_s) +
    metric("ETA", p.eta_s == null ? "-" : `${p.eta_s}s`) +
    metric("latency p50", p.latency_p50 == null ? "-" : `${p.latency_p50}s`) +
    metric("latency p95", p.latency_p95 == null ? "-" : `${p.latency_p95}s`) +
    metric("latency max", p.latency_max == null ? "-" : `${p.latency_max}s`) +
    metric("errors", p.errors) + metric("quarantine", p.quarantine) +
    metric("tiles", `${p.tiles_ok}/${p.tiles_expected}` +
      (p.tiles_balanced ? " OK" : " CHECK")) +
    metric("stall", p.stalled ? "STALLED" : "clear", p.stalled ? "stall" : "") +
    `</div><p class="muted">source: ${escapeHtml(p.source)} · ${escapeHtml(p.rate_basis)}` +
    ` · last write ${escapeHtml(p.last_write)} · last frame ${escapeHtml(p.last_frame)}</p>`;
}

function renderGpu(g) {
  if (!g) return;
  const tiles = (g.gpus || []).map((card) => {
    const cls = card.forbidden ? "forbidden" : (card.ours ? "ours" : "");
    const label = card.forbidden ? "other user - NEVER touched"
                : (card.ours ? "ours - allowed" : "not ours");
    return `<div class="gpu-tile ${cls}"><div class="g-n">GPU ${card.index} · ${label}</div>` +
           `<div class="g-mib">${card.mib == null ? "?" : card.mib} MiB</div></div>`;
  }).join("");
  document.getElementById("gpus").innerHTML = tiles +
    `<p class="muted snapshot-age">GPU snapshot ${escapeHtml(g.age_s)}s old — ` +
    `Refresh GPU makes one SSH connection; nothing polls automatically.</p>`;
}

function renderCharts(c) {
  if (!c) return;
  const svgFor = (d) => {
    const xs = d.points.map((p) => p.threshold);
    const lo = Math.min(...xs), hi = Math.max(...xs), span = hi - lo || 1;
    const pts = d.points.map((p) =>
      `${((p.threshold - lo) / span * 200).toFixed(1)},${(60 - p.rate * 60).toFixed(1)}`).join(" ");
    const band = (d.band && d.band[3]) || "";
    const ref = d.metric === "false_accept" ? 60 - 0.01 * 60
              : (d.metric === "touches" ? 60 - 0.30 * 60 : null);
    return `<svg viewBox="${d.viewBox}" role="img" aria-label="${escapeHtml(d.title)}">` +
      (band ? `<polygon points="${band}" fill="rgba(76,201,240,.18)"></polygon>` : "") +
      (ref == null ? "" : `<line class="ref" x1="0" y1="${ref}" x2="200" y2="${ref}"></line>`) +
      `<polyline points="${pts}" fill="none" stroke="var(--accent)" stroke-width="1.5"></polyline>` +
      `</svg>`;
  };
  const tiles = (c.multiples || []).map((t) =>
    `<div class="chart-tile"><h5>${escapeHtml(t.title)}</h5>` + (() => {
      const d = (c.dials || []).find((x) => `${x.title} | ${x.source}` === t.title);
      return d ? svgFor(d) : `<p class="muted">no points</p>`;
    })() + `</div>`).join("");
  document.getElementById("charts").innerHTML =
    `<p class="muted">Committed curve.csv · Wilson 95% bands · dashed line = project decision bar</p>` +
    `<div class="chart-tiles">${tiles || `<p class="muted">No curve data</p>`}</div>`;
}

function renderLogs(data) {
  if (!data) return;
  const el = document.getElementById("logs");
  el.innerHTML = `<div class="filterbar"><input id="log-filter" placeholder="crop / image / detail">` +
    `<select id="log-severity"><option value="">all severities</option>` +
    `<option>info</option><option>warning</option><option>error</option></select></div>` +
    `<div id="log-rows"></div><h4>RUN HISTORY — artifact paths and hashes</h4>` +
    `<table><tr><th>artifact</th><th>rows</th><th>sha256</th><th>last ts</th></tr>` +
    (data.history || []).map((h) => `<tr><td>${escapeHtml(h.path)}</td><td>${h.rows}</td>` +
      `<td>${escapeHtml(h.sha256)}</td><td>${escapeHtml(h.last_ts)}</td></tr>`).join("") +
    `</table>`;
  const paint = () => {
    const q = (document.getElementById("log-filter").value || "").toLowerCase();
    const sev = document.getElementById("log-severity").value;
    const rows = (data.logs || []).filter((r) =>
      (!sev || r.severity === sev) && (!q ||
        `${r.crop} ${r.arm} ${r.verdict} ${r.detail}`.toLowerCase().includes(q)));
    document.getElementById("log-rows").innerHTML =
      `<table><tr><th>ts</th><th>source</th><th>crop</th><th>arm</th><th>verdict</th>` +
      `<th>severity</th><th>detail</th></tr>` + rows.map((r) =>
        `<tr><td>${escapeHtml(r.ts)}</td><td>${escapeHtml(r.source)}</td>` +
        `<td>${escapeHtml(r.crop)}</td><td>${escapeHtml(r.arm)}</td>` +
        `<td>${escapeHtml(r.verdict)}</td><td>${escapeHtml(r.severity)}</td>` +
        `<td>${escapeHtml(r.detail)}</td></tr>`).join("") + `</table>`;
  };
  document.getElementById("log-filter").addEventListener("input", paint);
  document.getElementById("log-severity").addEventListener("change", paint);
  paint();
}

function renderControl() {
  const el = document.getElementById("control");
  const actions = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate",
                   "stop_annotate", "cancel", "resume_last_frame", "open_gate"];
  const stages = ["propose", "verify", "score"];
  const classes = ["concrete_mixer_truck", "telehandler"];
  const gates = ["01-design-screening", "02-definition", "03-server-go",
                 "03b-discovery-go", "03c-discovery-decision", "04-round-1",
                 "05-round-2", "06-sealed-go", "07-verdict"];
  const select = (id, label, values) =>
    `<label class="muted">${label} <select id="${id}">` +
    values.map((v) => `<option>${v}</option>`).join("") + `</select></label>`;
  el.innerHTML = `<div class="filterbar">${select("stage-select", "stage", stages)}` +
    `${select("class-select", "class", classes)}${select("gate-select", "gate", gates)}</div>` +
    actions.map((a) => `<button data-action="${a}">${a} (preview)</button>`).join("") +
    `<p class="muted" id="preview-box">Stage is display-only context; tasks continue by frame.</p>` +
    `<p class="muted">Audit trail: /api/events. Gates display the owner's answers.txt path only.</p>`;
  const modal = document.getElementById("confirm-modal");
  let pending = null;
  el.querySelectorAll("button[data-action]").forEach((b) => b.addEventListener("click", async () => {
    const options = {stage: document.getElementById("stage-select").value,
                     class: document.getElementById("class-select").value,
                     gate: document.getElementById("gate-select").value};
    const r = await fetch("/api/actions/preview", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: b.dataset.action, options})});
    const p = await r.json();
    pending = p;
    document.getElementById("preview-box").textContent =
      `${p.action}: ${(p.argv || ["(no command - display only)"]).join(" ")} | ` +
      `${p.preview_sha256}` + (p.answer_file ? ` | answer file: ${p.answer_file}` : "");
    document.getElementById("confirm-detail").textContent =
      `${p.action}\ncommand: ${(p.argv || []).join(" ")}\n` +
      `checks: ${JSON.stringify(p.checks)}\n` +
      (p.answer_file ? `answer file (display only): ${p.answer_file}` : "");
    modal.hidden = false;
  }));
  modal.querySelectorAll("button[data-act]").forEach((b) => b.addEventListener("click", async () => {
    if (b.dataset.act === "confirm" && pending) {
      const r = await fetch("/api/actions/execute", {method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({preview: pending, confirm: true})});
      document.getElementById("preview-box").textContent += ` | result: ${r.status}`;
    }
    pending = null;
    modal.hidden = true;
  }));
}

function renderClassifier(c) {
  const el = document.getElementById("classifier");
  if (!c || c.status === "unavailable") {
    el.innerHTML = `<p class="muted">Model comparison — results not yet available</p>`;
    return;
  }
  const tone = c.status === "complete" ? "success" : (c.status === "running" ? "warning" : "error");
  const prov = (r) => {
    const p = r.provenance_view || {};
    const libs = p.library_versions && typeof p.library_versions === "object"
      ? Object.entries(p.library_versions).map(([k, v]) => `${k}=${v}`).join(" ") : p.library_versions;
    return `<details class="prov"><summary>provenance</summary>` +
      `<div>checkpoint hash: <code>${escapeHtml(p.checkpoint_sha256)}</code></div>` +
      `<div>library versions: <code>${escapeHtml(libs)}</code></div>` +
      `<div>split id: <code>${escapeHtml(p.split_id)}</code></div>` +
      `<div>source path: <code>${escapeHtml(p.source_path)}</code></div>` +
      `<div>source sha256: <code>${escapeHtml(p.source_sha256)}</code></div></details>`;
  };
  const table = (title, rows) => `<h4>${title}</h4>` + (rows.length
    ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>status</th><th>provenance</th></tr>` +
      rows.map((r) => `<tr><td>${escapeHtml(r.model)}</td><td>${escapeHtml(r.label)}</td>` +
        `<td>${escapeHtml(r.seed)}</td><td>${r.in_flight ? "in flight" : "scored"}</td>` +
        `<td>${prov(r)}</td></tr>`).join("") + `</table>`
    : `<p class="muted">No scored rows</p>`);
  el.innerHTML =
    `<p><span class="badge" data-tone="${tone}">${escapeHtml(c.status)}</span> ` +
    `<span class="muted">${escapeHtml(c.message)} · split ${escapeHtml(c.split_id)}</span></p>` +
    table("Primary results - frozen production recipe", c.primary || []) +
    table("Secondary results - labelled ablations", c.secondary || []) +
    `<p class="muted">ResNet-18 = current baseline. ResNet-50 = candidate. ` +
    `ECE and Brier are diagnostics, not ranking criteria.</p>` +
    `<h4>In flight - not yet scored</h4>` +
    `<table>${(c.in_flight || []).map((r) => `<tr><td>${escapeHtml(r.model)}</td>` +
      `<td>in flight - not yet scored</td><td>${prov(r)}</td></tr>`).join("")}</table>` +
    `<p class="muted">source: ${escapeHtml(c.source_path)} · sha256 ${escapeHtml(c.source_sha256)}</p>`;
}
```

In `boot()`, fetch `/api/progress`, `/api/charts`, `/api/logs` alongside the existing endpoints. After `if (state) renderStatus(state);` call `renderGpu(state && state.gpu);`, then `renderProgress(progressData); renderCharts(chartData); renderLogs(logData);` using the three new fetched payloads. Delete the three placeholder `<p class="muted">` assignments for `#progress`, `#charts` and `#logs`. The SSE handler becomes:

```js
  es.onmessage = (event) => {
    try {
      const s = JSON.parse(event.data);
      renderStatus(s); renderGpu(s.gpu); renderProgress(s.progress);
    } catch (_) {}
  };
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests -q -k dashboard`
Expected: PASS (65 dashboard tests).

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add dashboard/static/index.html dashboard/static/styles.css dashboard/static/app.js tests/test_dashboard_ui_contract.py
git commit -m "feat(dashboard): render progress, charts, logs, GPU tiles, controls and provenance"
```

---

### Task 8: Full verification, browser check and run instructions

**Files:** Create `tests/dashboard_browser_check.py`; Modify `dashboard/README.md`

- [ ] **Step 1: Restart the local app on the SAME port (8123)**

The process from Phase 1 has stale code loaded. Reuse port 8123 — do not move to another port. From PowerShell in the repo root:

```powershell
$conn = Get-NetTCPConnection -LocalPort 8123 -State Listen -ErrorAction SilentlyContinue
if ($conn) { Stop-Process -Id $conn.OwningProcess -Force }
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
```

Verify in a second shell:

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8123/api/status').read().decode())"
```

Expected: `{"ok":true}`. If port 8123 is held by a process that is not this app, stop and ask the owner before killing it.

- [ ] **Step 2: Write the browser check** (`tests/dashboard_browser_check.py`)

```python
"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = (os.environ.get("CHROME_EXECUTABLE_PATH") or
          r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
URL = "http://127.0.0.1:8123"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_selector("#statusbar .pill", timeout=15000)
        page.wait_for_selector("#progress .metric", timeout=15000)
        page.wait_for_selector("#charts svg", timeout=15000)
        page.wait_for_selector("#logs table", timeout=15000)
        page.wait_for_selector("#control button", timeout=15000)
        assert page.locator("#gpus .gpu-tile, #gpus .muted").count() > 0
        assert "ETA" in page.locator("#progress").inner_text()
        assert "Wilson" in page.locator("#charts").inner_text()

        page.locator('#control button[data-action="release_gpu"]').click()
        page.wait_for_selector("#confirm-modal:not([hidden])")
        assert "preview_sha256" in page.locator("#preview-box").inner_text()
        page.locator('#confirm-modal button[data-act="cancel"]').click()
        assert page.locator("#confirm-modal").get_attribute("hidden") is not None

        page.select_option("#class-select", "telehandler")
        page.select_option("#gate-select", "07-verdict")
        page.locator('#control button[data-action="open_gate"]').click()
        page.wait_for_selector("#confirm-modal:not([hidden])")
        assert "answers.txt" in page.locator("#confirm-detail").inner_text()
        page.locator('#confirm-modal button[data-act="cancel"]').click()

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, f"horizontal overflow: {overflow}px"
        shot = Path(os.environ.get("TEMP", ".")) / "dashboard_phase2_check.png"
        page.screenshot(path=str(shot), full_page=True)
        print(f"browser check OK; screenshot: {shot}")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
```

Run: `python tests/dashboard_browser_check.py`
Expected: prints `browser check OK`; no console errors; no overflow at 390px.

- [ ] **Step 3: Full suite and endpoint smoke**

```bash
python -m pytest tests -q -k dashboard
python -c "import json,urllib.request; b='http://127.0.0.1:8123'; print({p: bool(urllib.request.urlopen(b+p, timeout=5).read()) for p in ['/api/status','/api/state','/api/progress','/api/charts','/api/logs','/api/classifier','/api/events']})"
```

Expected: 65 dashboard tests pass; every endpoint returns a non-empty body.

- [ ] **Step 4: Finalise `dashboard/README.md`** (replace its content)

```markdown
# Auto-Annotate Control Panel — local run

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
# open http://127.0.0.1:8123
python -m pytest tests -q -k dashboard
python tests/dashboard_browser_check.py   # app must be running on 8123
```

Binds to `127.0.0.1` only. No CDN, no external fonts, no telemetry.

Read-only endpoints: `/api/state`, `/api/progress`, `/api/metrics`, `/api/curve`,
`/api/charts`, `/api/logs`, `/api/classifier`, `/api/events` (control-action audit),
`/api/stream` (SSE; includes status, GPU and progress).

Control actions are preview-then-confirm and write `dashboard/events.jsonl`.
`cancel` stops both scheduled tasks; `resume_last_frame` restarts `annotate_full`,
which continues by frame. `open_gate` only displays the owner's
`reports/confirmation/<class>/gates/<gate>/answers.txt` path — it never writes an
answer or advances a gate. Stage selection is display-only context.

GPU tiles come from `dashboard/state.json`, written only by the one-shot
`gpu_status` action (`scripts/gpu_status.ps1`, one read-only SSH nvidia-smi call).
Nothing polls SSH. The snapshot's age is shown next to the tiles. The old
`release_gpu.ps1 -CheckOnly` command was removed from `gpu_status` because that
switch does not gate its SSH payload and can kill the vLLM server.

The model-comparison panel reads `reports/model_comparison/<class>/results.json`
if present; missing, malformed or in-flight results are never shown as scored.
```

- [ ] **Step 5: Commit (file-scoped)**

```bash
git add tests/dashboard_browser_check.py dashboard/README.md
git commit -m "test(dashboard): browser verification and final run instructions"
```

- [ ] **Step 6: Final review**

Dispatch one final code-reviewer subagent over the whole Phase 2 diff (all commits in this plan), then run `superpowers:finishing-a-development-branch`.

---

## Amendment A — Classifier feed contract (spec §4.6, commit `dec8814`)

**This section is binding and supersedes the looser §4.5 wording used in Tasks 5, 6 and 7 above.** Tasks 1–4 are unaffected. The owner supplied this update mid-execution; do not start another session. The classifier chat owns the harness — the dashboard only reads its two local files and never writes either.

### A.0 Global additions to the rule set

- No p-values and no "significant" claims anywhere (n = 3). Use the exact wording **"for this grouped split"**.
- Never display the column `AP_delta_vs_ResNet50`; the only paired delta is `AP_delta_vs_baseline`.
- Every value read from `progress.json` is labelled **"in-flight - not a scored result"** and never enters a scored table, mean ± std, ranking or chart.
- `results.json` is the only source of scored numbers. Missing/malformed/unknown status stays fail-closed.

### A.1 Supersedes Task 5 — GPU ownership guard

Add to `config.py`:

```python
GPU_OWNED_ACTIONS = ("launch_gpu", "release_gpu")
```

In `dashboard/app.py`, add this guard helper near `_execute` and call it from **both** `api_preview` (before `do_preview`) and `_execute` (before `do_execute`), raising `HTTPException(status_code=409, detail=message)`:

```python
def _gpu_owner_guard(action):
    """One operator on the GPU box: refuse launch/release while the harness runs or the runner holds the lock."""
    if action not in config.GPU_OWNED_ACTIONS:
        return None
    progress = classifier.load_progress()
    if progress and progress.get("status") == "running":
        return "classifier run in progress - GPU launch/release disabled (owner must be told before launch)"
    if state.lock_snapshot()["state"] == "held":
        return "VLM runner lock held - GPU launch/release disabled"
    return None
```

`gpu_status` is read-only and stays enabled. Tests: patch `classifier.load_progress` in the hermetic fixture to return `None`; add tests that `running` progress makes `/api/actions/preview` and `/api/actions/execute` for `launch_gpu`/`release_gpu` return 409 with no subprocess call, and that `complete`/`None` still works. Only `dashboard/config.py`, `dashboard/app.py`, `tests/test_dashboard_app.py` change for this amendment. Commit file-scoped as `fix(dashboard): refuse GPU launch/release while harness owns the box`.

### A.2 Supersedes Task 6 — two-file classifier adapter

Add to `dashboard/classifier.py` (imports: `import statistics`):

```python
DISPLAY_METRICS = (
    "model_id", "pretrain_source", "adaptation", "seed", "split_id",
    "pos_prevalence", "AP_PR_AUC", "AP", "ROC_AUC", "threshold",
    "precision", "recall", "specificity", "F1", "balanced_accuracy", "MCC",
    "confusion_matrix", "Brier", "ECE", "latency_p50_ms", "latency_p90_ms",
    "latency_p99_ms", "throughput_img_s", "peak_VRAM_alloc_MiB",
    "peak_VRAM_reserved_MiB", "config_snapshot", "AP_delta_vs_baseline",
)
FORBIDDEN_METRICS = ("AP_delta_vs_ResNet50",)
PROGRESS_LABEL = "in-flight - not a scored result"


def load_progress(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """Read progress.json only. Never scored; malformed file is an error, never a zero."""
    root = Path(root)
    if not root.exists():
        return None
    candidates = ([root / class_name / "progress.json"] if class_name
                  else sorted(root.glob("*/progress.json")))
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None
    raw = b""
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError):
        return {"status": "failed", "source_path": str(path),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "errors": ["malformed progress file"], "provisional": True,
                "label": PROGRESS_LABEL}
    if not isinstance(data, dict):
        data = {"status": "failed"}
    if data.get("status") not in STATUS:
        data["status"] = "failed"
    data["source_path"] = str(path)
    data["source_sha256"] = hashlib.sha256(raw).hexdigest()
    data["provisional"] = True
    data["label"] = PROGRESS_LABEL
    return data


def chart_key(row):
    """Charts are keyed by model + table + seed, never by rank."""
    return f"{row.get('model', '?')}|{row.get('table', '?')}|{row.get('seed', '?')}"


def aggregate_seeds(rows, baseline_model="resnet18"):
    """Mean +/- std over the seeds present; thresholds/epochs are never averaged."""
    groups = {}
    for row in rows:
        groups.setdefault((row.get("model", "?"), row.get("table", "?")), []).append(row)
    out = []
    for (model, table), group in groups.items():
        metrics = {}
        for name in DISPLAY_METRICS:
            values = []
            for row in group:
                value = (row.get("metrics") or {}).get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    values.append(float(value))
            if not values:
                continue
            metrics[name] = {
                "values": values,
                "mean": round(statistics.mean(values), 6),
                "std": round(statistics.stdev(values), 6) if len(values) > 1 else 0.0,
            }
        out.append({
            "model": model, "table": table,
            "label": ("current baseline" if model == baseline_model
                      else group[0].get("label") or "candidate"),
            "seeds": [row.get("seed") for row in group],
            "metrics": metrics,
            "chart_keys": [chart_key(row) for row in group],
        })
    return out


def classifier_payload(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """One response for the classifier panel: scored results plus provisional progress."""
    result = load_results(root, class_name)
    progress = load_progress(root, class_name)
    empty = {
        "status": "unavailable", "message": "results not yet available",
        "primary": [], "secondary": [], "scored": [], "in_flight": [],
        "primary_aggregate": [], "secondary_aggregate": [], "metric_columns": DISPLAY_METRICS,
        "split_id": "not recorded", "baseline": {}, "ap_estimator": "not recorded",
        "n_seeds": 3, "wording": "for this grouped split",
        "progress": progress, "progress_label": PROGRESS_LABEL,
        "source_path": None, "source_sha256": None,
    }
    if result is None:
        return empty
    scored, in_flight = split_rows(result)
    primary = [r for r in scored if r.get("table") == "primary"]
    secondary = [r for r in scored if r.get("table") == "secondary"]
    for row in scored + in_flight:
        metrics = row.get("metrics") or {}
        for forbidden in FORBIDDEN_METRICS:
            metrics.pop(forbidden, None)
        metrics.setdefault("AP_delta_vs_baseline", "not recorded")
    baseline_model = (result.get("baseline") or {}).get("model", "resnet18")
    estimators = result.get("metric_estimators") or {}
    return {
        "status": result["status"], "message": availability_message(result),
        "wording": "for this grouped split",
        "primary": primary, "secondary": secondary,
        "primary_aggregate": aggregate_seeds(primary, baseline_model),
        "secondary_aggregate": aggregate_seeds(secondary, baseline_model),
        "scored": scored, "in_flight": in_flight,
        "progress": progress, "progress_label": PROGRESS_LABEL,
        "split_id": result.get("split_id") or "not recorded",
        "baseline": result.get("baseline") or {},
        "ap_estimator": estimators.get("AP", "not recorded"),
        "n_seeds": result.get("n_seeds", 3),
        "metric_columns": DISPLAY_METRICS,
        "source_path": result.get("source_path"),
        "source_sha256": result.get("source_sha256"),
    }
```

In `dashboard/app.py`, replace the body of `api_classifier` with `return classifier.classifier_payload()`. Keep the existing provenance fields from Task 6 (`provenance_view`) — they are part of each row.

Tests (append to `tests/test_dashboard_classifier.py` and `tests/test_dashboard_app.py`): build synthetic `results.json` + `progress.json` under `tmp_path`; assert (a) `load_progress` reads only progress.json and labels it, (b) malformed progress is `failed` with a sha256 and no scored fallback, (c) progress values never appear in `primary`/`secondary`/`scored`, (d) `AP_delta_vs_ResNet50` is absent and `AP_delta_vs_baseline` present, (e) three seeds produce mean ± std, (f) `chart_key` is `model|table|seed`, (g) the endpoint returns all amendment keys. Commit file-scoped as `feat(dashboard): two-file classifier feed with provisional progress reader`.

### A.3 Supersedes Task 7 — classifier UI

Replace `renderClassifier` with two titled, never-merged sections plus a provisional area:

```js
function renderClassifier(c) {
  const el = document.getElementById("classifier");
  if (!c || c.status === "unavailable") {
    el.innerHTML = `<p class="muted">Model comparison — results not yet available</p>`; return;
  }
  const tone = c.status === "complete" ? "success" : (c.status === "running" ? "warning" : "error");
  const badge = `<span class="badge" data-tone="${tone}">${escapeHtml(c.status)}</span>`;
  const p = c.progress || null;
  const progressPanel = p ? `<h4>IN-FLIGHT ENGINE — ${escapeHtml(c.progress_label)}</h4>` +
    `<p class="muted">${escapeHtml(p.label)} · status ${escapeHtml(p.status)} · ` +
    `run ${escapeHtml(p.run_id)} · ${escapeHtml(p.table)} / ${escapeHtml(p.current_model)} ` +
    `(${escapeHtml(p.adaptation)}) · seed ${escapeHtml(p.current_seed)} ` +
    `${escapeHtml(p.seeds_completed)}/${escapeHtml(p.seeds_total)} · ` +
    `${escapeHtml(p.stage)} epoch ${escapeHtml(p.current_epoch)}/${escapeHtml(p.epochs_total)} · ` +
    `ETA ${escapeHtml(p.eta)} · checkpoint ${escapeHtml(p.checkpoint_sha256)}</p>` +
    `<p class="muted">${escapeHtml(p.label)}: ${escapeHtml(JSON.stringify(p.current_metrics || {}))} ` +
    `· errors ${escapeHtml(JSON.stringify(p.errors || []))}</p>` : "";
  const fullMetrics = (agg) => (agg || []).map((a) =>
    `<h5>${escapeHtml(a.model)} · ${escapeHtml(a.table)} · ${escapeHtml(a.label)}</h5>` +
    `<p class="muted">seeds ${escapeHtml(a.seeds.join(", "))} · ` +
    `charts keyed ${escapeHtml(a.chart_keys.join(", "))}</p>` +
    `<table><tr><th>metric</th><th>for this grouped split (mean ± std, n=${c.n_seeds})</th>` +
    `<th>per-seed values</th></tr>` +
    (c.metric_columns || []).filter((name) => a.metrics[name]).map((name) => {
      const m = a.metrics[name];
      return `<tr><td>${escapeHtml(name)}</td><td>${m.mean} ± ${m.std}</td>` +
        `<td>${escapeHtml(m.values.join(", "))}</td></tr>`;
    }).join("") + `</table>`).join("");
  const table = (title, rows, agg) => `<h4>${title}</h4>` + (rows.length
    ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>AP_delta_vs_baseline</th>` +
      `<th>AP estimator: ${escapeHtml(c.ap_estimator)}</th><th>provenance</th></tr>` +
      rows.map((r) => `<tr><td>${escapeHtml(r.model)}</td><td>${escapeHtml(r.label)}</td>` +
        `<td>${escapeHtml(r.seed)}</td>` +
        `<td>${escapeHtml((r.metrics || {}).AP_delta_vs_baseline)}</td>` +
        `<td>${escapeHtml((r.metrics || {}).AP_PR_AUC)}</td><td>${prov(r)}</td></tr>`).join("") +
      `</table>` + fullMetrics(agg)
    : `<p class="muted">No scored rows</p>`);
  // prov(r) is the provenance renderer from Task 7 above; keep it unchanged.
  el.innerHTML = badge + `<p class="muted">${escapeHtml(c.message)} · ` +
    `split ${escapeHtml(c.split_id)} · ${escapeHtml(c.wording)}. ` +
    `ECE is diagnostic, not a ranking criterion. F1 ignores true negatives. ` +
    `ROC-AUC can look optimistic under skew. No p-values: n=${c.n_seeds}.</p>` +
    progressPanel +
    table("PRIMARY — frozen production recipe", c.primary || [], c.primary_aggregate || []) +
    table("SECONDARY — labelled ablations", c.secondary || [], c.secondary_aggregate || []) +
    `<h4>In flight - not yet scored</h4>` +
    `<table>${(c.in_flight || []).map((r) => `<tr><td>${escapeHtml(r.model)}</td>` +
      `<td>in flight - not yet scored</td><td>${prov(r)}</td></tr>`).join("")}</table>` +
    `<p class="muted">source: ${escapeHtml(c.source_path)} · sha256 ${escapeHtml(c.source_sha256)}</p>`;
}
```

Also: when `c.progress && c.progress.status === "running"`, add the `disabled` attribute to the `launch_gpu` and `release_gpu` buttons in `renderControl` and show the text "GPU actions disabled — harness running". The server-side guard in A.1 remains authoritative. Update `tests/test_dashboard_ui_contract.py` to assert the strings `in-flight - not a scored result`, `AP_delta_vs_baseline`, `PRIMARY — frozen production recipe`, `SECONDARY — labelled ablations`, `for this grouped split`, and that `AP_delta_vs_ResNet50` is absent from `app.js`. Commit file-scoped as `feat(dashboard): render classifier feed contract with provisional and scored separation`.

### A.4 Browser check addition (Task 8)

In `tests/dashboard_browser_check.py`, assert `#classifier` contains `PRIMARY`, `SECONDARY`, `for this grouped split` and `in-flight` labels (availability message is acceptable while no harness files exist), and that no console errors occur. No other Task 8 changes.

### A.5 Amendment self-review

- **Spec coverage:** §4.6 items 1–6 → A.0–A.4; GPU owner guard → A.1; 21-column view + mean/std + per-site confusion passthrough + AP estimator + latency/VRAM + provenance → A.2/A.3; no p-values → A.0/A.3.
- **Type consistency:** `progress_label`, `progress`, `primary_aggregate`, `secondary_aggregate`, `metric_columns`, `wording`, `ap_estimator`, `chart_key` are produced in A.2 and consumed in A.3/A.4.
- **No placeholders:** all amendment code blocks are complete.

---

## Self-review checklist (completed at plan authoring)

- **Spec coverage:** live progress §4.3 → Task 1/7; charts §6 items 1–4 → Task 2/7; logs/history §4.4 → Task 3/7; GPU one-shot §3 → Task 4/7; control actions §4.1 → Task 5/7; classifier provenance §4.5 → Task 6/7; fail-closed and no remote writes → Tasks 3/4/5/6; browser verification §9 → Task 8.
- **Placeholder scan:** no TBD/TODO; every code step contains complete code; the only "write real code, not these comments" note in Task 7 is accompanied by complete renderer code.
- **Type consistency:** `progress_snapshot` keys (`tokens_per_s`, `eta_s`, `latency_p50`, `tiles_balanced`) are produced by Task 1 and consumed by Task 7; `dials`/`multiples`/`band` from Task 2 are consumed by Task 7; `logs`/`history` from Task 3 are consumed by Task 7; `answer_file`/`argv`/`preview_sha256` from Task 5 are consumed by Task 7/8; `provenance_view` from Task 6 is consumed by Task 7.
- **Observation log applied:** #53 (locate by symbol), #54/#55 (assertions match the layer), #56/#57 (verbatim snippets and selectors verified against real code/DOM; SSE means no `networkidle`), #73 (real app on one port), #82 (SSE generator already bounded at source; test uses `__anext__`), #83 (inject/DOM fallback available if a browser asset check is blocked), #84 (import real functions at module scope before monkeypatching).

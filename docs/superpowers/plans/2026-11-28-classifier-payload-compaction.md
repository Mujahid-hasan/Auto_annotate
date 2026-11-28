# Classifier Payload Compaction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `/api/classifier` ~9 MB instead of ~89.7 MB so both classifier pages render in seconds and the Analysis page actually draws its PR curves, without changing any endpoint or page module.

**Architecture:** A single private helper in `dashboard/classifier.py` normalizes real (bare-list) PR-curve payloads to the `{"points": [[precision, recall], ...]}` shape that `analysis.js` and the existing tests already expect, and caps point lists at 200 with deterministic endpoint-preserving sampling. It is applied only to the `pr_curves` field inside `classifier_payload`; all other fields, endpoints and page code are untouched. The 8123 uvicorn process is then restarted once with its recorded command so the new code and the already-committed Plan C2 export routes load together.

**Tech Stack:** Python 3 stdlib (`math`), pytest, FastAPI `TestClient`, Playwright on the live loopback server.

**Spec:** `docs/superpowers/specs/2026-11-28-classifier-payload-compaction-design.md` (`09974b3`).

**Hard rules:** named `git add -- <paths>` / `git commit -m "..." -- <paths>` only; no `-A`, `.`, `-a`, `-am`, push, PR, force, stash. The single 8123 restart is owner-approved; do not touch port 8766, any page module, `dashboard/app.py`, `dashboard/exporters.py`, the browser harness, any results data, or the owner's extensive uncommitted work. Five legacy `tests/test_dashboard_ui_contract.py` failures remain accepted. The new shell/workflow/results requirements in `docs/handoffs/2026-11-28-dashboard-shell-and-results-requirements.md` are out of scope.

---

## File structure

| File | Responsibility |
|---|---|
| `dashboard/classifier.py` (modify) | Add `PR_CURVE_POINT_CAP`, `_compact_curve_payload`, apply it to `pr_curves` in `classifier_payload` |
| `tests/test_dashboard_classifier.py` (modify) | Six additive hermetic tests for normalization, capping and non-regression |

No other file is created or modified by this plan.

---

### Task 1: Compact PR curve payloads

**Files:**
- Modify: `dashboard/classifier.py`
- Modify: `tests/test_dashboard_classifier.py`

- [ ] **Step 1: Write the failing tests**

Append exactly this to `tests/test_dashboard_classifier.py` (after line 519; no existing test changes):

```python
def test_compact_curve_payload_normalises_real_list_shape():
    payload = [
        {"precision": 0.0, "recall": 0.0, "threshold": 0.9},
        {"precision": 0.8, "recall": 0.5, "threshold": 0.4},
    ]
    assert classifier._compact_curve_payload(payload) == {
        "points": [[0.0, 0.0], [0.8, 0.5]]
    }


def test_compact_curve_payload_preserves_canonical_dict_shape():
    payload = {"points": [[0.0, 1.0], [0.5, 0.8]], "note": "keep"}
    assert classifier._compact_curve_payload(payload) == payload
    assert classifier._compact_curve_payload(payload) is payload


def test_compact_curve_payload_caps_at_200_and_keeps_endpoints():
    points = [[i / 999, 1 - i / 999] for i in range(1000)]
    result = classifier._compact_curve_payload(points)["points"]
    assert len(result) == 200
    assert result[0] == [0.0, 1.0]
    assert result[-1] == [1.0, 0.0]
    assert result == [points[round(i * 999 / 199)] for i in range(200)]


def test_compact_curve_payload_skips_malformed_points():
    payload = [
        {"precision": 0.2, "recall": 0.3},
        {"precision": "bad", "recall": 0.1},
        None,
        [0.6],
        [0.7, 0.8],
    ]
    assert classifier._compact_curve_payload(payload) == {
        "points": [[0.2, 0.3], [0.7, 0.8]]
    }


def test_compact_curve_payload_preserves_unusable_payloads():
    assert classifier._compact_curve_payload("not-a-list") == "not-a-list"


def test_classifier_payload_compacts_real_pr_curve_shape_only(tmp_path):
    data = _chart_results()
    data["pr_curves"] = {
        CHART_KEY: [
            {"precision": 0.0, "recall": 0.0},
            {"precision": 0.5, "recall": 0.6},
        ],
    }
    payload = classifier_payload(_write(tmp_path, data))
    curve = payload["pr_curves"][0]
    assert curve["key"] == CHART_KEY
    assert curve["payload"] == {"points": [[0.0, 0.0], [0.5, 0.6]]}
    assert payload["confusion_matrices"][0]["payload"]["pooled"] == {
        "TP": 12, "FP": 3, "FN": 4, "TN": 30,
    }
    assert payload["scored"][0]["model"] == "resnet18"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_dashboard_classifier.py -q`
Expected: the five `_compact_curve_payload` tests fail with `AttributeError: module 'dashboard.classifier' has no attribute '_compact_curve_payload'`; `test_classifier_payload_compacts_real_pr_curve_shape_only` fails because `curve["payload"]` is the bare list. All pre-existing tests still pass.

- [ ] **Step 3: Add `math` to the imports in `dashboard/classifier.py`**

Change line 1-4 from:

```python
import hashlib
import json
import statistics
from pathlib import Path
```

to:

```python
import hashlib
import json
import math
import statistics
from pathlib import Path
```

- [ ] **Step 4: Add the helper after `normalise_chart_data` (which ends at line 247) and before `def aggregate_seeds`**

```python
PR_CURVE_POINT_CAP = 200


def _compact_curve_payload(payload):
    """Bound pr_curves points without changing already-canonical payloads.

    Real results.json files carry a bare list of {precision, recall} points;
    the dashboard view expects {"points": [[precision, recall], ...]}. Small
    fixture-shaped dicts are preserved verbatim. Oversized point lists are
    sampled deterministically, always keeping the first and last point.
    """
    if isinstance(payload, dict):
        points = payload.get("points")
        if not isinstance(points, list):
            return payload
        if len(points) <= PR_CURVE_POINT_CAP:
            return payload
        n = len(points)
        indices = [round(i * (n - 1) / (PR_CURVE_POINT_CAP - 1))
                   for i in range(PR_CURVE_POINT_CAP)]
        return dict(payload, points=[points[i] for i in indices])
    if not isinstance(payload, list):
        return payload
    points = []
    for item in payload:
        if isinstance(item, dict):
            pair = (item.get("precision"), item.get("recall"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            pair = (item[0], item[1])
        else:
            continue
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) for v in pair):
            continue
        points.append([pair[0], pair[1]])
    if len(points) > PR_CURVE_POINT_CAP:
        n = len(points)
        points = [points[round(i * (n - 1) / (PR_CURVE_POINT_CAP - 1))]
                  for i in range(PR_CURVE_POINT_CAP)]
    return {"points": points}
```

- [ ] **Step 5: Apply the helper only to `pr_curves` inside `classifier_payload`**

In `classifier_payload`, locate the `return {` immediately after `estimators = result.get("metric_estimators") or {}` (currently line 316). Replace the whole return block with:

```python
    charts = {field: normalise_chart_data(result.get(field)) for field in CHART_FIELDS}
    charts["pr_curves"] = [
        dict(entry, payload=_compact_curve_payload(entry.get("payload")))
        for entry in charts["pr_curves"]
    ]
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
        # Chart data comes from results.json only; progress.json values and
        # scored rows are never pulled into these fields.
        **charts,
    }
```

Do not change the `empty` dict above it (it keeps `**{field: [] for field in CHART_FIELDS}`).

- [ ] **Step 6: Run the whole classifier test file**

Run: `python -m pytest tests/test_dashboard_classifier.py -q`
Expected: all tests pass — the six new ones plus every pre-existing one, including the verbatim assertions at lines 445-449, 474-475 and 498.

- [ ] **Step 7: Run the dashboard regression suite**

Run: `python -m pytest -k dashboard tests -q`
Expected: only the five owner-accepted legacy `tests/test_dashboard_ui_contract.py` failures; no new failures. Do not fix them.

- [ ] **Step 8: Commit**

```bash
git add -- dashboard/classifier.py tests/test_dashboard_classifier.py
git commit -m "perf(classifier): bound PR curve payloads to 200 points" -- dashboard/classifier.py tests/test_dashboard_classifier.py
```

---

### Task 2: Restart 8123 and verify

**Files:** none. This task restarts the already-running server once and verifies the result.

- [ ] **Step 1: Record the running process and confirm the port**

```powershell
Get-CimInstance Win32_Process -Filter "ProcessId = 8808" | Select-Object ProcessId,CommandLine | Format-List
Get-NetTCPConnection -LocalPort 8123 -State Listen | Select-Object LocalPort,OwningProcess | Format-Table
```
Expected: command line `"C:\Python314\python.exe" -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123`. If no listener, stop and report — do not start a different server.

- [ ] **Step 2: Restart with the identical command**

```powershell
Stop-Process -Id 8808
Start-Process -FilePath "C:\Python314\python.exe" -ArgumentList "-m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123" -WorkingDirectory "G:\Project\Insite\Auto_annotate" -WindowStyle Hidden -PassThru | Select-Object Id
```
Expected: a new PID is printed; `Get-NetTCPConnection -LocalPort 8123 -State Listen` shows that PID; `GET /api/status` returns HTTP 200. Do not touch port 8766.

- [ ] **Step 3: Verify the payload and the export route**

```python
import json, time, urllib.request
for path in ("/api/classifier", "/api/status"):
    t0 = time.time()
    with urllib.request.urlopen("http://127.0.0.1:8123" + path, timeout=60) as r:
        raw = r.read()
    print(path, r.status, len(raw), round(time.time() - t0, 2))
body = json.load(urllib.request.urlopen("http://127.0.0.1:8123/api/classifier", timeout=60))
print("curves:", len(body["pr_curves"]),
      "max points:", max(len(e["payload"]["points"]) for e in body["pr_curves"]))
req = urllib.request.Request(
    "http://127.0.0.1:8123/api/export/preview",
    data=json.dumps({"source": "classifier", "filter_field": None,
                     "filter_value": None, "format": "json"}).encode(),
    headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=60) as r:
    preview = json.load(r)
print("preview:", r.status, preview["status"], len(preview["sha256"]))
```
Expected: `/api/classifier` ~9,000,000 bytes in ~1 s (not 89,767,036 in ~13.5 s); 141 curves with max points <= 200; preview HTTP 200, status `ok`, 64-hex hash. Preview writes no file.

- [ ] **Step 4: Verify every route in the browser**

Use the existing harness plus a timing probe. The harness must remain unmodified:

```bash
python tests/dashboard_browser_check.py
```
Expected: `browser check OK: 10 routes x 2 themes`. If a classifier route times out, first confirm with a direct browser probe that it now renders in ~1 s; do not weaken the harness.

Additional probe (case-insensitive, wait for rendered content — never assert immediately after navigation):

```python
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
    page = b.new_page()
    for route, selector, word in (("/classifier/results", "results-panel", "PRIMARY"),
                                  ("/classifier/analysis", "analysis-panel", "PR CURVES")):
        page.goto("http://127.0.0.1:8123" + route, wait_until="domcontentloaded")
        page.wait_for_function(
            """([sel, w]) => (document.querySelector('#' + sel)?.innerText || '')
                 .toLowerCase().includes(w.toLowerCase())""",
            arg=[selector, word], timeout=30000)
        print(route, "rendered", "no chart data recorded" not in page.inner_text("#" + selector))
    b.close()
```
Expected: both routes render quickly; the analysis page does **not** print `no chart data recorded`.

- [ ] **Step 5: Confirm scope**

Run `git status --short` and `git log --oneline -3`. Expected: only the two Task 1 files committed by this plan; the owner's pre-existing uncommitted work untouched; no push/PR/force.

---

## Verification gate (after both tasks)

- Every requirement in spec §2-§6 has an implementing step; no forbidden file changed.
- `/api/classifier` is ~9 MB, max 200 points per curve, every scored row and other chart field unchanged.
- Existing classifier tests pass verbatim; new additive tests pass; full dashboard suite shows only the five accepted legacy failures.
- One server restart with the original command; both classifier pages fast; Analysis draws PR-curve tiles; `/api/export/preview` returns 200 + hash.
- No harness assertion weakened, no result data touched, no push/PR/force.

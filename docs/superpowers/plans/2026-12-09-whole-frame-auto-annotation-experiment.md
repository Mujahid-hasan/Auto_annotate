# Whole-Frame Auto-Annotation Experiment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Find the cheapest arm that annotates *whole construction-site frames* with tight, correctly-classed boxes for `person`, `telehandler` and `mixer`, measured once on a sealed 30-frame gold set, and produce a dashboard that shows every stat of the experiment live and after the fact.

**Architecture:** A config-driven arm runner (`scripts/annotation/experiment/`) executes a stage DAG per frame (`tile → detect → nms → tighten → verify → find_all → track → fuse`) against external services (YOLO detector, SAM3 on the 8090 dashboard, VLM). Runs write immutable artifacts (`run.json`, `predictions.jsonl`, `stats.jsonl`, `events.jsonl`). A single scorer turns predictions into per-class precision/recall/F1, localization and cost metrics; a pre-registered decision rule picks the winner. The existing FastAPI dashboard on 8123 is extended with experiment pages that tail run artifacts over SSE.

**Tech Stack:** Python 3 (stdlib-first, `pytest`), FastAPI dashboard (existing `dashboard/`), vanilla JS + inline SVG charts (existing pattern, no CDN), `psutil`/`pynvml` for hardware stats, JSONL artifacts, SHA-256 hash locking.

---

## 0. Context for the implementing agent (read first)

You are in `G:\Project\Insite\Auto_annotate`. This is an existing project; do not restructure it. Relevant existing pieces:

- `reports/annotation/gold_set/` — the frozen benchmark: `gold_annotation.json` (30 frames, 568 human boxes), `gold_manifest.json` (30 frames with per-class states), `gold_references.json` (human + detector boxes by class and frame), `annotate.html`, `frames.js`.
- `scripts/annotation/` — existing annotation pipeline: `propose.py` (VLM proposal with tiling), `verify.py`, `vlm.py` (shared helpers: `iou`, `nms`, `tiles`, `call_vlm`, JSONL IO), `score_three_class.py` (existing scorer), `split_gold_export.py` (gold export → manifest/references).
- `dashboard/` — FastAPI control panel on port 8123 (`python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123`), with SSE (`/api/stream`), GPU history, metrics and static pages in `dashboard/static/`.
- `Datasets/` — the three source datasets named in `scripts/annotation/split_gold_export.py`:
  - telehandler: `telehandler_all_all_20261107_122637`
  - mixer: `concrete_mixer_truck_all_all_20261103_172908`
  - person: `person_rawp23_all_20261113_210759`
- `docs/superpowers/plans/` and `docs/superpowers/specs/` — where plans and specs live.
- `DEEP_RESEARCH_auto-annotation-methods.md` — the research report behind the arm design.

Services on this machine (endpoints must be discovered and documented in Phase 2, never guessed):

| Service | Where | Used for |
|---|---|---|
| SAM3 dashboard | port 8090 | box tightening, find-all (already implemented by the owner) |
| ML backend | port 9090 | YOLO ONNX detector (DirectML) |
| Auto-annotate dashboard | port 8123 | experiment dashboard (extended by this plan) |
| VLM | existing `scripts/annotation/vlm.py` call path | verification / A0 control |

**Whole-frame rule:** every arm consumes a complete frame image and outputs boxes in *frame* coordinates for the three classes. Tiling is an internal implementation detail; the output is never tile coordinates.

---

## 1. Why this protocol is different from the previous experiment

The previous experiment failed not on models but on methodology. This plan closes each failure mode explicitly:

| Previous failure mode | Fix in this plan |
|---|---|
| Reference boxes not frame-complete → recall unmeasurable | Gold set is frame-complete (30/30 frames, 568 boxes, every class judged per frame) |
| Bars decided after seeing results | Bars, stop rule and decision rule pre-registered here, hash-locked before any arm runs (Task 0.1) |
| Multiple scorers / ad-hoc counting | One scorer (`score_arm.py`), one matching rule (greedy 1-1 at IoU 0.5), hand-computed fixture test |
| Micro-F1 hid per-class failure | Per-class P/R/F1 + micro, plus size-bucket recall and bootstrap CIs |
| Retrying runs until numbers looked good | Sealed run is single-shot; every deviation goes to `deviations.md` with evidence |
| Cost ignored | Wall s/frame and GPU-s/frame recorded per run and used in the Pareto decision |
| No reproducibility | Config hash, git SHA, model versions, input hashes in every `run.json`; determinism tests |
| No review | Five review gates (G0–G4) with written pass criteria |

---

## 2. Decisions locked (change only by ADR in `docs/adr/`)

1. **Benchmark = the 30-frame gold set.** Pilot/sealed split 10/20, stratified: 5 shared + 5 person frames in pilot, 10 shared + 10 person in sealed. Deterministic seed `20261209`.
2. **Arms A0–A5** (Section 4). One primary + one challenger per stage; an arm is a config, not code.
3. **Matching rule:** greedy one-to-one at IoU ≥ 0.5, per class. Report every number with the threshold.
4. **Cost** = wall seconds/frame and GPU-seconds/frame; USD/1000 frames is reported only when a GPU rate is configured.
5. **Dashboard extends the existing 8123 app** (new router + three pages), it is not a second app.
6. **SAM3 is called programmatically** on port 8090 (the owner has implemented automation there). No human clicks in any arm.
7. **No model training** in this plan. LoRA/classifier adaptation is out of scope.

---

## 3. Benchmark lockdown

Inputs (already in the repo):

```
reports/annotation/gold_set/gold_annotation.json    # 30 frames, 568 human boxes
reports/annotation/gold_set/gold_manifest.json      # 30 frames, per-class states
reports/annotation/gold_set/gold_references.json    # per class -> frame -> boxes
```

Class states in the manifest (power analysis, quoted in the final report): `person` present on 30/30 frames; `telehandler` present 22, verified absent 8; `mixer` present 15, verified absent 13, unannotated 2.

**Lock file** `reports/annotation/gold_set/benchmark.lock.json` (Task 0.1):

```json
{
  "schema": 1,
  "locked_at": "<ISO-8601>",
  "files": {
    "gold_annotation.json": {"sha256": "...", "bytes": 0},
    "gold_manifest.json": {"sha256": "...", "bytes": 0},
    "gold_references.json": {"sha256": "...", "bytes": 0}
  },
  "split": {
    "seed": 20261209,
    "pilot": ["<10 frame basenames>"],
    "sealed": ["<20 frame basenames>"]
  },
  "iou_threshold": 0.5
}
```

`verify_benchmark.py` re-hashes the three files, compares the split, and exits non-zero on any mismatch. Every run and every score calls it first.

---

## 4. Arms (pre-registered)

| Arm | Pipeline | Question it answers |
|---|---|---|
| **A0** | VLM-only (tiled, existing `propose.py` prompt) | Control: what the VLM alone gives |
| **A1** | Detector-only (YOLO11l) | Is a closed-set detector enough? |
| **A2** | A1 + SAM3 box tightening | What does SAM add to boxes? |
| **A3** | A1 + VLM verification (feature questions + computed rule) | Does verification add precision without killing recall? |
| **A4** | A3 + SAM3 find-all auditor (concept search) | Does the auditor recover missed objects? |
| **A5** | A4 + tracking/propagation between detector-anchored keyframes | Does propagation cut cost without drift? |

Stage names used by configs: `tile`, `detect`, `nms`, `tighten`, `verify`, `find_all`, `track`, `fuse`.

---

## 5. Metrics, bars, stop rule, decision rule (pre-registered)

### 5.1 Metric definitions (computed by `score_arm.py`)

Per class `c` on the sealed split, greedy 1-1 matching at IoU 0.5:

- `tp_c`, `fp_c`, `fn_c`; `precision_c = tp/(tp+fp)`; `recall_c = tp/(tp+fn)`; `f1_c`.
- `micro_f1` over all classes pooled.
- `mean_iou_c` = mean IoU of matched pairs (localization).
- `tightness_c` = distribution of `pred_area / gold_area` for matched pairs; report median and P90, and the share inside `[0.7, 1.4]`.
- Size-bucket recall: small (area < 32²), medium (32²–96²), large (≥ 96²).
- `gpu_s_per_frame`, `wall_s_per_frame`, `peak_vram_mb`, `usd_per_1k_frames` (only when a rate is set).
- Bootstrap 95% CI per class, resampling *frames* with replacement, 1000 draws, seed `20261209`.

### 5.2 Bars

| Bar | Rule | Why |
|---|---|---|
| **B1 recall** | per class ≥ 0.85 (person, mixer) and ≥ 0.90 (telehandler) | A missed object is unrecoverable in review; telehandler bar is higher because the domain matters most |
| **B2 precision** | per class ≥ 0.80 | False boxes are cheap to delete but hide real ones in review |
| **B3 micro-F1** | ≥ 0.82 | The megabeast YOLO11l baseline (micro-F1 0.82) must not regress |
| **B5 localization** | mean IoU of matches ≥ 0.65 and ≥ 90% of matches with tightness in [0.7, 1.4] | Tight boxes are the training-label quality bar |
| **B6 cost** | recorded, not gated | Cost enters the Pareto decision, not a pass/fail |

### 5.3 Stop rule (pilot, 10 frames)

- Each arm may test at most **two pre-declared threshold configs** on the pilot; both are listed in its config file before running.
- An arm is **dropped** if its best pilot config misses B1 or B3 by more than 0.05, or crashes twice on the same stage.
- An arm passing the pilot proceeds to the sealed split **unchanged** (same config hash).

### 5.4 Decision rule

- Among arms passing B1, B2, B3 and B5 on the sealed split, the winner is the one with the lowest `gpu_s_per_frame` (ties: lower wall time).
- If none pass, no deployment; `DECISION.md` names each arm's gap to the nearest bar and the protocol is revised by ADR only.
- Every winning component gets a **"portable to TAI"** note in `DECISION.md` (TAI stack: Flask server, queue→handler→infer→upload, v6 tiling + per-class YOLO proposers + clustering + gemma verify/relabel).

### 5.5 Sealed-run discipline

- Predictions are generated once per arm, then hashed (`predictions.sha256`) before scoring.
- Any re-run requires an entry in `reports/experiments/deviations.md` naming the verified infrastructure bug, the evidence, and both hashes. Quality-motivated re-runs are forbidden.
- Scoring is done after all arms finish, from the hashed artifacts only.

---

## 6. Architecture and file structure

```
scripts/annotation/
  lock_benchmark.py              # write benchmark.lock.json
  verify_benchmark.py            # re-hash + split check, exits 1 on mismatch
  make_frame_index.py            # basename -> absolute image path (from Datasets/*/annotations.json)
  run_arm.py                     # CLI entry point
  score_arm.py                   # CLI: one run -> results.json
  decide.py                      # CLI: all results.json + bars -> DECISION.md
  experiment/
    __init__.py
    config.py                    # ArmConfig dataclass + validate()
    frames.py                    # manifest/split/frame-index loading
    record.py                    # RunStore: run.json, predictions.jsonl, stats.jsonl, events.jsonl, summary.json
    stats.py                     # hardware sampler + ETA estimator (injectable probes)
    matching.py                  # greedy_match, metrics, bootstrap
    services/
      __init__.py
      detector.py                # YOLO client
      sam3.py                    # SAM3 on 8090
      vlm_client.py              # wraps scripts/annotation/vlm.py call path
    stages/
      __init__.py
      tile.py
      detect.py
      nms.py
      tighten.py
      verify.py
      find_all.py
      track.py
      fuse.py
    arms/
      __init__.py
      registry.py                # stage name -> callable, arm config -> DAG
  configs/experiments/
    a0_vlm_only.json ... a5_track.json
    bars.json
dashboard/
  experiment_store.py            # tail run artifacts
  system_probe.py                # live GPU/RAM/CPU probes
  format.py                      # number formatting (single source of truth)
  experiment_api.py              # APIRouter mounted by app.py
  static/
    experiment.html              # overview
    experiment_run.html          # live run view
    experiment_compare.html      # comparison + Pareto
tests/
  annotation/
    experiment/
      test_config.py test_frames.py test_record.py test_stats.py
      test_matching.py test_score_arm.py test_decide.py
      test_stages_*.py test_services_*.py test_run_arm.py
  dashboard/
    test_experiment_api.py test_experiment_store.py test_system_probe.py test_format.py
reports/experiments/
  <run_id>/                      # one directory per run, never edited
  DECISION.md
  deviations.md
```

### 6.1 Core data formats (schemas are part of the plan; do not change them silently)

`run.json`:

```json
{
  "schema": 1,
  "run_id": "20261209T140322Z__A3__pilot__ab12cd",
  "arm": "A3",
  "config_sha256": "…",
  "git_sha": "…",
  "split": "pilot",
  "frames": ["…jpg"],
  "benchmark_lock_sha256": "…",
  "services": {"detector": "yolo11l@9090", "sam3": "sam3@8090", "vlm": "qwen3-vl"},
  "started_at": "2026-12-09T14:03:22Z",
  "host": "…"
}
```

`predictions.jsonl` (one line per frame, written in manifest order). Serialization mapping, fixed: `Box.cls → "class"`, `Box.xyxy → "box_xyxy"`, `Box.sources → "sources"`; the reader rejects any record with an unmapped field:

```json
{"frame": "20260907_010840__3391786.jpg", "arm": "A3", "seed": 0,
 "boxes": [{"class": "person", "box_xyxy": [3927.0, 3154.4, 4019.3, 3349.1],
            "score": 0.91, "sources": ["detect", "tighten", "verify"]}],
 "timing_ms": {"tile": 12, "detect": 410, "tighten": 220, "verify": 1800, "fuse": 3, "total": 2445},
 "stages": {"detect": {"candidates": 14}, "verify": {"in": 12, "accepted": 8}}}
```

`stats.jsonl` (appended every 2 s by the sampler thread, `seq` strictly increasing):

```json
{"seq": 42, "ts": "2026-12-09T14:03:22Z", "mono_s": 1234.5, "frame_idx": 7, "frames_total": 20,
 "stage": "verify",
 "gpu": {"util_pct": 87, "mem_used_mb": 15234, "mem_total_mb": 24564, "temp_c": 71, "power_w": 220.4},
 "cpu_pct": 35.2, "ram_used_mb": 18234, "ram_total_mb": 32768,
 "elapsed_s": 1234.5, "eta_s": 2100}
```

`summary.json` (atomic write at the end): totals, `gpu_s_total`, `wall_s_total`, `peak_vram_mb`, per-stage ms, per-class candidate/accepted counts, exit status.

### 6.2 Stage interface

Every stage is a pure function of `(context, boxes) -> boxes` plus side outputs, so it can be unit-tested without services:

```python
@dataclass
class FrameContext:
    frame_path: Path
    image_size: tuple[int, int]   # (w, h)
    arm: str
    seed: int
    services: ServiceBundle

@dataclass
class Box:
    cls: str                 # "person" | "telehandler" | "mixer"
    xyxy: tuple[float, float, float, float]
    score: float
    sources: tuple[str, ...] = ()

Stage = Callable[[FrameContext, list[Box]], list[Box]]
```

`registry.py` maps stage names to callables; `validate_arm_config` rejects unknown stages, duplicate stages, and a DAG without a `fuse` terminal stage.

---

## 7. Dashboard design (required deliverable)

### 7.1 Purpose

Two audiences: *live* (watch a run: progress, hardware, per-stage behavior, where to tweak) and *record* (after the experiment: every arm's quality/cost table and the decision). One data path: the dashboard only reads run artifacts; it never writes to a run.

### 7.2 Pages

**P1 `/experiment` (overview)** — table of runs: run id, arm, split, status chip (`queued / running / done / failed / dropped`), frames done/total, progress bar, elapsed, ETA, current stage, exit code. Filter by arm/split. Link per row to P2. Top cards: active runs, total GPU-hours this week, best sealed micro-F1 so far.

**P2 `/experiment/run?run=<id>` (live run view)**:

1. **Header**: arm + config hash (short), git SHA, split, started, elapsed `HH:MM:SS`, ETA `HH:MM:SS` or `—`, frames `7/20`, current stage.
2. **Hardware cards** (grid, each: big value, unit, 60 s sparkline, and run min/avg/max):
   - GPU utilization `%`, VRAM `12.3 / 24.0 GB` with a fill bar, GPU temp `71 °C` (color: <70 neutral, 70–82 warning, >82 error), GPU power `220 W`, RAM `18.2 / 32.0 GB`, CPU `%`, disk free `GB`.
3. **Stage pipeline**: horizontal steps `tile → detect → nms → tighten → verify → find_all → track → fuse` with status chip (`done / running / skipped`), ms/frame, in/out counts of the last frame. This is the "where to tweak" view.
4. **Charts** (inline SVG, existing pattern, labelled axes with units, legend):
   - GPU util % and VRAM GB over time (two series, separate y-axes labelled),
   - GPU temp °C over time,
   - throughput frames/min over time,
   - per-class rolling recall on pilot frames (when a reference exists).
5. **Stage output panel**: for a selected frame, `/api/experiment/runs/{id}/preview/{frame}` renders the frame with final boxes (class colors, legend) vs gold boxes (dashed) and a per-stage count table.
6. **Log table**: time, level, stage, message; level filter; auto-scroll toggle.

**P3 `/experiment/compare`**: arm × metric table (P/R/F1 per class, micro-F1 with CI, mIoU, tightness pass %, GPU-s/frame, wall s/frame, peak VRAM, bar pass/fail badges), plus a Pareto scatter (x = GPU-s/frame, y = sealed micro-F1; points labelled by arm; dominated arms grey) and per-class recall bar chart.

### 7.3 API (new router `dashboard/experiment_api.py`, mounted in `dashboard/app.py`)

| Endpoint | Returns |
|---|---|
| `GET /api/experiment/runs` | `[{run_id, arm, split, status, frames_done, frames_total, elapsed_s, eta_s, stage}]` |
| `GET /api/experiment/runs/{run_id}` | `run.json` + last stats row + summary if finished |
| `GET /api/experiment/runs/{run_id}/stats?since=<seq>` | stats rows with `seq > since` |
| `GET /api/experiment/runs/{run_id}/events?since=<seq>` | event rows |
| `GET /api/experiment/runs/{run_id}/stream` | SSE: merged stats + events (existing `EventSourceResponse` pattern) |
| `GET /api/experiment/runs/{run_id}/preview/{frame}` | PNG overlay final vs gold |
| `GET /api/experiment/compare` | scored results joined per arm |
| `GET /api/system/live` | `{gpu: {util_pct, mem_used_mb, mem_total_mb, temp_c, power_w}, ram: {...}, cpu_pct}` |

Errors: 404 for an unknown run/frame, 409 when a run is still writing, JSON `{"detail": "..."}`. The UI falls back to 1 s polling when SSE is unavailable.

### 7.4 Live and accurate

- GPU values from `pynvml` (`nvmlDeviceGetUtilizationRates`, `nvmlDeviceGetMemoryInfo`, `nvmlDeviceGetTemperature`, `nvmlDeviceGetPowerUsage`), RAM/CPU from `psutil`; if NVML is unavailable the GPU card shows `unavailable` (never a fake 0).
- The sampler runs in the runner process on a 2 s interval; it is a daemon thread with a bounded queue so disk writes never block the frame loop.
- ETA uses the median of the last 20 frame durations × remaining frames; `null` until two frames finished; the UI shows `—` for null.
- All times use `time.monotonic()`; wall timestamps are only for display.
- Number formatting lives in `dashboard/format.py` and is used by both the API and the UI (one source of truth): `fmt_bytes` (GiB, 1 decimal), `fmt_pct` (1 decimal), `fmt_temp` (integer °C), `fmt_duration` (`HH:MM:SS`), `fmt_rate` ($/1k frames, 2 decimals).
- Accuracy check: `tests/dashboard/test_system_probe.py` compares one live sample against `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw --format=csv,noheader` within tolerances (util ±10 pp, memory ±256 MB, temp ±3 °C), skipped when no GPU is present.

---

## 8. Testing and review strategy

### 8.1 Test matrix (every task lands with its tests)

| Kind | What | Where |
|---|---|---|
| Unit | Each stage, matching, ETA, formatters, config validation | `tests/annotation/experiment/*`, `tests/dashboard/test_format.py` |
| Contract | Every JSONL/JSON artifact validated against its schema; unknown fields rejected | `test_record.py`, `test_experiment_store.py` |
| Golden | One hand-computed fixture: 5 predictions vs 3 gold boxes → exact P/R/F1, mIoU, tightness | `test_score_arm.py` |
| Determinism | A1 on 2 frames twice with seed 0 → byte-identical `predictions.jsonl` after canonical JSON sort | `test_run_arm.py` |
| Integration | Full A1 run on 2 pilot frames with a fake detector service | `test_run_arm.py` |
| Property | Boxes always inside image bounds after every stage; NMS never returns overlapping same-class boxes above threshold | `test_stages.py` |
| Dashboard API | TestClient: status codes, schemas, 404/409, SSE first event | `test_experiment_api.py` |
| Browser | Playwright check on P1/P2/P3: page loads, cards render with units, chart SVG exists, table has a row | `tests/dashboard_browser_check.py` (extend) |
| Live (skipped unless service up) | Detector on 9090, SAM3 on 8090 smoke calls | `@pytest.mark.live` |

Rule: **no task is done while any test in its scope is red.** The sealed run is blocked unless `python -m pytest tests -q` is fully green.

### 8.2 Review gates (written pass criteria, evidence recorded in the plan tasks)

| Gate | When | Reviewer checks |
|---|---|---|
| **G0 plan review** | before Task 0.1 | this plan against the user's requirements: whole-frame, dashboard, tests, review |
| **G1 per-task code review** | after each task's tests pass | diff reviewed by a second agent with the checklist: tests fail before / pass after, no hardcoded paths, no silent `except`, schemas unchanged |
| **G2 pilot dry-run review** | after Task 7.1 | dashboard shows a real pilot run; stats accurate vs nvidia-smi; predictions deterministic |
| **G3 sealed-run checklist** | before and after the sealed run | all tests green; benchmark verified; configs frozen and hashed; one run per arm; artifacts hashed; deviations.md empty or documented |
| **G4 results review** | after `DECISION.md` | every number traceable to a hashed artifact; bars applied as written; portability notes present |

---

## 9. Tasks

Phases are ordered; tasks within a phase may run in parallel only when they touch disjoint files. Each task follows TDD: write the failing test, run it red, implement, run it green, commit.

### Phase 0 — Benchmark lockdown

#### Task 0.1: Lock the benchmark

**Files:** Create `scripts/annotation/lock_benchmark.py`, `scripts/annotation/verify_benchmark.py`; Test `tests/annotation/experiment/test_benchmark_lock.py`; output `reports/annotation/gold_set/benchmark.lock.json` (committed).

- [ ] Write the failing test: `verify_benchmark(tmp_lock, tmp_files)` returns 0 for matching hashes and raises `SystemExit(1)` after one byte of a manifest file changes; the split lists are disjoint and their union is 30.
- [ ] Run it red: `python -m pytest tests/annotation/experiment/test_benchmark_lock.py -q`
- [ ] Implement `lock_benchmark.py` (sha256 of the three files + split from Task 0.2) and `verify_benchmark.py` (pure function `check(lock_path, base_dir) -> list[str]` of problems; CLI prints problems and exits 1 if non-empty).
- [ ] Run it green; generate the real lock file; commit it.

**Acceptance:** tampering with any locked file fails verification; lock file contains all three hashes and the split.

#### Task 0.2: Stratified pilot/sealed split

**Files:** Create `scripts/annotation/split_pilot_sealed.py`; Test `tests/annotation/experiment/test_split.py`; Modify `lock_benchmark.py` to read the split.

- [ ] Failing test: with seed `20261209`, 10 pilot + 20 sealed; every pilot/sealed half contains at least one frame where each class is `present`; frames with `sets == ["shared"]` are 5 in pilot and 10 in sealed.
- [ ] Implement: group frames by `sets[0]`, sort by basename, `random.Random(seed).sample` per group (5 of 15 shared, 5 of 15 person), sealed = rest.
- [ ] Green run; write the split into the lock file.

**Acceptance:** disjoint, complete, stratified, reproducible from the seed.

#### Task 0.3: Frame index

**Files:** Create `scripts/annotation/make_frame_index.py`; out `reports/annotation/gold_set/frame_index.json`; Test `test_frames.py`.

- [ ] Failing test: every manifest basename resolves to an existing file; the three datasets are represented; a missing basename yields a clear error naming the frame.
- [ ] Implement: read `Datasets/<dataset>/annotations.json` (same mapping as `split_gold_export.py`), map basename → absolute image path, assert `Path.exists`.
- [ ] Green run.

**Acceptance:** 30/30 frames resolve to existing images.

### Phase 1 — Experiment core

#### Task 1.1: Config schema and validation

**Files:** Create `scripts/annotation/experiment/config.py`, `configs/experiments/a1_detector.json`; Test `test_config.py`.

- [ ] Failing tests: a valid A1 config loads into `ArmConfig`; unknown stage name rejected; duplicate stage rejected; missing `fuse` rejected; negative `conf` rejected; the error message names the offending key and value.
- [ ] Implement `ArmConfig` (dataclass: `arm`, `name`, `seed`, `stages: list[StageConfig]`, `thresholds`), `validate_arm_config(raw: dict) -> ArmConfig`.
- [ ] Write `a1_detector.json`:

```json
{"arm": "A1", "name": "detector_only", "seed": 0,
 "stages": [
   {"stage": "tile", "params": {"tile": 1024, "overlap": 0.2}},
   {"stage": "detect", "service": "yolo11l", "params": {"conf": 0.25}},
   {"stage": "nms", "params": {"iou": 0.5}},
   {"stage": "fuse", "params": {"rule": "all"}}
 ]}
```

- [ ] Green; commit.

#### Task 1.2: Run store (immutable artifacts)

**Files:** Create `scripts/annotation/experiment/record.py`; Test `test_record.py`.

- [ ] Failing tests: `RunStore.create(run_id)` writes `run.json` and refuses an existing run dir; `append_stats` enforces increasing `seq`; `write_summary` is atomic (tmp file + `os.replace`) and cannot be called twice; every written JSON validates against the schema in Section 6.1.
- [ ] Implement with `json.dumps(sort_keys=True)` canonical output; a `RunExistsError` for duplicates.
- [ ] Green; commit.

#### Task 1.3: Stats sampler and ETA

**Files:** Create `scripts/annotation/experiment/stats.py`; Test `test_stats.py`.

- [ ] Failing tests with injected probes (fake clock, fake nvml, fake psutil):

```python
def test_eta_uses_median_of_recent_durations():
    assert eta(remaining=10, recent=[1.0, 3.0, 1.0]) == 10 * 1.0

def test_eta_is_none_before_two_frames():
    assert eta(remaining=10, recent=[]) is None
    assert eta(remaining=10, recent=[2.0]) == 20.0

def test_sample_row_has_required_keys():
    row = sample(seq=1, probe=FakeProbe(), frame_idx=0, frames_total=10, stage="detect")
    assert set(row) >= {"seq", "ts", "mono_s", "gpu", "cpu_pct", "ram_used_mb", "elapsed_s", "eta_s"}
```

- [ ] Implement `Probe` protocol (`gpu() -> dict | None`, `cpu_pct()`, `ram() -> (used, total)`), `sample(...)`, `eta(...)`; the sampler thread takes a `queue.Queue(maxsize=64)` and drops oldest rows on overflow.
- [ ] Green; commit.

#### Task 1.4: `run_arm.py` CLI

**Files:** Create `scripts/annotation/run_arm.py`; Test `test_run_arm.py`.

- [ ] Failing tests: `--dry-run` prints the resolved stage DAG and frame list without touching services; with a fake registry, a 2-frame run writes 2 prediction lines, a summary with `exit_status: "ok"`, and a stats file; an injected stage exception writes `exit_status: "failed"`, the traceback to `events.jsonl`, and exits non-zero.
- [ ] Implement: `--arm`, `--split pilot|sealed|all`, `--frames-file`, `--out-root reports/experiments`, `--dry-run`. It verifies the benchmark lock first, resolves frames, runs the DAG per frame, and records timing per stage.
- [ ] Green; commit.

### Phase 2 — Service adapters

#### Task 2.1: Service discovery (no guessing)

**Files:** Create `docs/experiments/services.md`; Test none (documentation), but every client below cites a line of it.

- [ ] Read the 9090 backend and 8090 dashboard route tables (`GET /openapi.json` for FastAPI, or read their startup code), and the existing `vlm.py` call path.
- [ ] Write `services.md`: service, base URL, endpoint, method, request body example, response example, timeout, where the code lives.
- [ ] Confirm with a live smoke call each (curl) and paste one real request/response pair per service.

**Acceptance:** every endpoint used later in the plan is quoted with a real example, not invented.

#### Task 2.2: Detector client

**Files:** Create `scripts/annotation/experiment/services/detector.py`; Test `test_services_detector.py`.

- [ ] Failing tests against a `httpx.MockTransport` (or `unittest.mock.patch`): parses the documented response into `list[Box]` with classes mapped to the three canonical names; HTTP 500 → `ServiceError` with the URL; timeout → `ServiceError` (no bare retry loop); empty detections → `[]`.
- [ ] Implement `DetectorClient(base_url, timeout_s).detect(image_path) -> list[Box]` with one retry on connection error only.
- [ ] Live test `@pytest.mark.live` skipped unless `AUTOANNOT_LIVE=1`.
- [ ] Green; commit.

#### Task 2.3: SAM3 client (8090)

**Files:** Create `scripts/annotation/experiment/services/sam3.py`; Test `test_services_sam3.py`.

- [ ] Failing tests with a mock: `tighten(image_path, box, cls)` sends the documented box-prompt payload and returns the tighter box (assert `area <= input area`); a response without a box raises `ServiceError`; `find_all(image_path, concept)` returns a list of boxes.
- [ ] Implement both calls from `services.md`. Do not assume the endpoint: the test fixture payload comes from a real recorded response.
- [ ] Live smoke test (skipped by default): tighten a known box on one gold frame.
- [ ] Green; commit.

#### Task 2.4: VLM verifier client

**Files:** Create `scripts/annotation/experiment/services/vlm_client.py`; Test `test_services_vlm_client.py`.

- [ ] Failing tests with recorded text fixtures: parses the feature-question answers (`{"chassis": "yes", "arm": "no", ...}`) from messy model output; the computed rule `is_machine = all(required)` is a pure function tested with 6 cases; unparseable output raises `VlmParseError`.
- [ ] Implement on top of `scripts/annotation/vlm.py` (reuse `call_vlm`, do not duplicate).
- [ ] Green; commit.

### Phase 3 — Stages (each pure, each tested)

#### Task 3.1: `tile` and `nms` stages

**Files:** Create `scripts/annotation/experiment/stages/tile.py`, `nms.py`; Test `test_stages_tile_nms.py`.

- [ ] Failing tests: a 2048×1536 frame with tile 1024/overlap 0.2 yields the expected tile count and every tile maps back inside the frame; tile boxes are converted back to frame coordinates exactly (round-trip test); class-wise NMS keeps the highest score and never returns two same-class boxes with IoU > threshold (property test with 100 random sets).
- [ ] Implement, reusing `scripts/annotation/vlm.py` helpers (`tiles`, `nms`) where they fit; never rewrite them.
- [ ] Green; commit.

#### Task 3.2: `detect` and `tighten` stages

**Files:** Create `scripts/annotation/experiment/stages/detect.py`, `tighten.py`; Test `test_stages_detect_tighten.py`.

- [ ] Failing tests with fake clients: detect runs per tile and merges; tighten is applied per box and a failed tightening keeps the original box but records `tighten_failed` in the stage counts (never drops a box silently).
- [ ] Implement.
- [ ] Green; commit.

#### Task 3.3: `verify` stage

**Files:** Create `scripts/annotation/experiment/stages/verify.py`; Test `test_stages_verify.py`.

- [ ] Failing tests: a box whose rule says yes is kept with `sources += ("verify",)`; a no is dropped; a VLM error keeps the box with `verify_error` counted (fail-open on service errors, fail-closed on a parsed no).
- [ ] Implement the feature questions from `configs/discriminators_telehandler.yaml` (read them, do not hardcode class knowledge in two places).
- [ ] Green; commit.

#### Task 3.4: `find_all` and `track` stages

**Files:** Create `scripts/annotation/experiment/stages/find_all.py`, `track.py`; Test `test_stages_find_all_track.py`.

- [ ] Failing tests with fakes: find_all returns concept boxes not already covered by IoU ≥ 0.5, tagged `source="find_all"`, capped by config `max_new`; track associates boxes between two frames by class + IoU ≥ 0.3 + optional ECC warp (skip if `cv2` is unavailable) and never changes a box's class.
- [ ] Implement.
- [ ] Green; commit.

#### Task 3.5: `fuse` stage and registry

**Files:** Create `scripts/annotation/experiment/stages/fuse.py`, `scripts/annotation/experiment/arms/registry.py`; Test `test_registry.py`.

- [ ] Failing tests: `rule: all` keeps every box; `rule: verified_only` keeps boxes with `verify` in sources; duplicate boxes from two sources are merged (IoU ≥ 0.5, keep the tighter box, union sources); the registry rejects a config referencing an unimplemented stage.
- [ ] Implement.
- [ ] Green; commit.

### Phase 4 — Arms

#### Task 4.1: Arm configs A0–A5

**Files:** Create `configs/experiments/a0_vlm_only.json` … `a5_track.json`, `configs/experiments/bars.json`; Test `test_arm_configs.py`.

- [ ] Failing test: every config validates, every stage in every config exists in the registry, every arm has ≤ 2 pre-declared threshold configs, and `bars.json` contains B1/B2/B3/B5 exactly as in Section 5.2.
- [ ] Write the six configs. A0 reuses the `propose.py` prompt parameters; A2–A5 compose the stages from Phase 3; A5's `track` is enabled only between frames with a detector anchor (config `require_anchor: true`).
- [ ] Green; commit.

#### Task 4.2: Two-frame integration per arm

**Files:** Test `test_arms_integration.py`.

- [ ] Failing tests: for each of A0–A5, run 2 pilot frames with fake services and assert: 2 prediction lines, stage counts present for every stage in the config, boxes within frame bounds, total timing > 0, and the same seed twice gives identical output.
- [ ] Fix wiring until green; commit.

### Phase 5 — Scoring and decision

#### Task 5.1: `score_arm.py`

**Files:** Create `scripts/annotation/score_arm.py`, `scripts/annotation/experiment/matching.py`; Test `test_matching.py`, `test_score_arm.py`.

- [ ] Failing tests: greedy matching is one-to-one (a gold box never matches two predictions); IoU 0.4 does not match at 0.5; a hand-computed fixture (5 predictions, 3 gold boxes → tp=2, fp=3, fn=1, exact P/R/F1, mIoU, tightness median); per-class metrics only on frames where the manifest state is `present` or `verified absent`; `unannotated` frames are never negatives.
- [ ] Implement: reads `run.json` + `predictions.jsonl` + the locked manifest/references; writes `results.json` with every metric in Section 5.1, plus `bars` pass/fail and the input hashes.
- [ ] Green; commit.

#### Task 5.2: Bootstrap CIs

**Files:** Extend `matching.py`; Test `test_bootstrap.py`.

- [ ] Failing tests: seeded, deterministic output; a perfect classifier has CI `[1.0, 1.0]`; a constant 0.5 metric has CI ≈ `[0.5, 0.5]`; CI width shrinks when frames are duplicated (sanity).
- [ ] Implement `bootstrap_ci(frame_metrics, n=1000, seed=20261209)` (resample frames, recompute the aggregate).
- [ ] Green; commit.

#### Task 5.3: `decide.py`

**Files:** Create `scripts/annotation/decide.py`; Test `test_decide.py`.

- [ ] Failing tests on fabricated `results.json`s: one arm passing all bars wins; two passing → lower cost wins; none passing → exit status `"no-deployment"` and every gap is listed; a dominated arm is never on the Pareto front.
- [ ] Implement: reads all sealed `results.json` + `bars.json`, verifies every artifact hash, writes `reports/experiments/DECISION.md` with the table, the Pareto front, and per-arm portability notes.
- [ ] Green; commit.

### Phase 6 — Dashboard

#### Task 6.1: Experiment store

**Files:** Create `dashboard/experiment_store.py`; Test `tests/dashboard/test_experiment_store.py`.

- [ ] Failing tests on tmp run dirs: lists runs newest first; reads `stats.jsonl` since a seq; tolerates a half-written last line (ignores it, does not crash); a run without `summary.json` reports status `running`, with exit status `failed` reports `failed`.
- [ ] Implement file tailers with byte offsets; no writes to run dirs.
- [ ] Green; commit.

#### Task 6.2: System probe and formatters

**Files:** Create `dashboard/system_probe.py`, `dashboard/format.py`; Test `test_system_probe.py`, `test_format.py`.

- [ ] Failing tests: formatters (`fmt_bytes(1536*1024**2) == "1.5 GB"`, `fmt_duration(3725) == "01:02:05"`, `fmt_temp(71.4) == "71 °C"`, `fmt_pct(0.456) == "45.6%"`); probe with injected fake nvml returns the documented keys; missing NVML returns `gpu: None` (not zeros).
- [ ] Implement.
- [ ] Green; commit.

#### Task 6.3: Experiment API router

**Files:** Create `dashboard/experiment_api.py`; Modify `dashboard/app.py` (mount router); Test `test_experiment_api.py`.

- [ ] Failing tests with TestClient + a tmp run fixture: the seven endpoints of Section 7.3 return 200 with schema-valid JSON; unknown run → 404; `since` beyond the last seq → `[]`; SSE endpoint yields at least one `data:` event and closes; `/api/system/live` has `gpu`, `ram`, `cpu_pct` keys.
- [ ] Failing containment probes (they must be written and run before the handler): `run_id = "../../etc"` → 400; `frame = "..%2F..%2Fsecret.jpg"` → 404; a frame not in the run's manifest → 404. The handler allowlists `run_id` with `^[0-9A-Za-z_\-]+$` and resolves frames only through the run's `frame_index.json` entry, never by joining user input onto a path.
- [ ] Implement, reusing the existing SSE response class.
- [ ] Green; commit.

#### Task 6.4: Dashboard pages

**Files:** Create `dashboard/static/experiment.html`, `experiment_run.html`, `experiment_compare.html`; Modify `dashboard/app.py` (three HTML routes) and `dashboard/static/styles.css`; Test browser check.

- [ ] Failing browser assertions first (extend `tests/dashboard_browser_check.py`): P1 shows the runs table header; P2 with a fixture run shows the GPU card with a unit (`%`, `GB`, `°C`), an SVG chart, and a stage chip; P3 shows the Pareto SVG and a row per arm. Every assertion is a wait (`expect(locator).to_be_visible(timeout=10_000)`), never an immediate read, and text matches case-insensitively; the fixture run is copied to a tmp dir so the check never depends on a real experiment.
- [ ] Implement the pages with the existing vanilla-JS pattern: `fetch` + `EventSource`, inline SVG charts, `fmt_*` mirrored from the API payload (the API sends preformatted strings for every number so the UI never formats differently).
- [ ] Run the browser check green; commit.

### Phase 7 — Verification and the real run

#### Task 7.1: Pilot dry run (A1)

**Files:** No new code; evidence into `reports/experiments/<run_id>/`.

- [ ] `python scripts/annotation/run_arm.py --arm configs/experiments/a1_detector.json --split pilot`
- [ ] Start the dashboard and check P2 live: hardware values vs `nvidia-smi`, stage chips, ETA sanity, chart labels and units.
- [ ] `python scripts/annotation/score_arm.py --run reports/experiments/<run_id>` and inspect per-class numbers.
- [ ] **Gate G2**: record the screenshot path and the nvidia-smi comparison in the run's `review.md`.

#### Task 7.2: Sealed run (all arms)

- [ ] Confirm `python -m pytest tests -q` is green and `verify_benchmark.py` exits 0.
- [ ] For each arm passing the pilot: `run_arm.py --split sealed` once, then `sha256sum predictions.jsonl > predictions.sha256`.
- [ ] Record every deviation in `reports/experiments/deviations.md` (none expected).
- [ ] **Gate G3** checklist filled and signed in `docs/verification/`.

#### Task 7.3: Score and decide

- [ ] `score_arm.py` for every sealed run; `decide.py`; review `DECISION.md` against the bars.
- [ ] **Gate G4**: a second agent re-derives the winner from the hashed artifacts and writes its check to `DECISION.md` (appendix).

#### Task 7.4: Closeout

- [ ] Update `CONTEXT.md` vocabulary if new terms were introduced; write `docs/adr/ADR-XXX-annotation-arm-selection.md` with the decision and the numbers.
- [ ] Write `docs/handoffs/<date>-auto-annotation-experiment.md` with the results, where artifacts live, and the "portable to TAI" notes.

---

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Small sealed set (20 frames) → wide CIs | Bootstrap CIs reported with every headline number; per-class counts quoted |
| Class imbalance (mixer 18 boxes) | Per-class reporting; no micro-only claims; the decision rule uses per-class bars |
| External services unstable (8090/9090) | Adapters with explicit timeouts, one retry, `ServiceError` recorded as a stage count, never silent |
| VLM cost dominates | Cost recorded per stage; A3–A5 justify each VLM call; stop rule drops expensive arms that do not clear bars |
| Tracking drifts on 30 s timelapse gaps | `require_anchor: true`; drift frames are re-detected; A5 must beat A4 on cost or it is not a winner |
| SAM3 automation differs from the point-and-click path | Task 2.1 records a real request/response before any client is written |
| Dashboard numbers diverge from the runner | Single formatting source in `dashboard/format.py`; API sends preformatted values; live check against nvidia-smi |

---

## 11. Definition of done

- [ ] `benchmark.lock.json` committed; `verify_benchmark.py` passes.
- [ ] `python -m pytest tests -q` fully green.
- [ ] All six arm configs validate; pilot results exist for every arm that was not dropped, with the drop reason recorded.
- [ ] Sealed predictions hashed before scoring; `deviations.md` complete.
- [ ] `DECISION.md` names the winner (or the no-deployment outcome) with per-class numbers, CIs and cost, and a portability note per winning component.
- [ ] Dashboard P1/P2/P3 verified in a browser with a real run; every stat in Section 7.2 visible with a unit and a label.
- [ ] `docs/handoffs/<date>-auto-annotation-experiment.md` written.

---

## Appendix A: What to say in the new chat

Paste this into the new chat:

> Implement this plan: `docs/superpowers/plans/2026-12-09-whole-frame-auto-annotation-experiment.md` (repo `G:\Project\Insite\Auto_annotate`). It is a whole-frame auto-annotation experiment across three classes (person, telehandler, mixer) on a sealed 30-frame gold set, with a required live dashboard.
>
> Rules for you: use superpowers:subagent-driven-development (one subagent per task, review between tasks) or executing-plans; TDD strictly (failing test first, then implementation); never change the benchmark files in `reports/annotation/gold_set/`; never guess a service endpoint (Phase 2 discovers and documents them); stop at each review gate (G0–G4) and show me the evidence before continuing; the sealed run is single-shot and needs my explicit go-ahead.
>
> Start with G0: re-read the plan against my requirements and report any gap before Task 0.1.

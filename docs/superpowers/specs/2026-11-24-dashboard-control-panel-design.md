# Design — Auto‑Annotate Control Panel (web dashboard)

**Date:** 2026-11-24 (model‑comparison section added 2026-11-25) · **Status:** Approved in chat; written spec pending owner review
**Repo:** `G:/Project/Insite/Auto_annotate`, branch `main`
**Companion evidence:** `CONTEXT.md`, `HANDOFF.md`, `HANDOFF-ANNOTATION.md`,
`DEEP_RESEARCH_crop-verification-setup-critique.md`, `reports/**`, `scripts/run_safety.py`,
`scripts/orchestrator.py`, `scripts/launch_gpu.ps1`, `scripts/release_gpu.ps1`.

---

## 1. Decisions (owner, 2026-11-24)

| Decision | Choice |
|---|---|
| Stack | FastAPI backend + vanilla JS and inline SVG frontend; no CDN, no external fonts |
| Control authority | Start / stop / release / resume through existing scripts, **preview by default**, explicit confirm, audit log |
| Work paths | Control on whole‑frame annotation. Read‑only metrics for crop verification, annotation (including the person‑stress sub‑experiment) and model comparison / classifier benchmarking. Paths kept separate in the UI (`CONTEXT.md` rule). `CONTEXT.md` now defines model comparison as the class‑agnostic binary crop‑classifier comparison (currently excavator), not the person test. |
| Information density | Information‑rich: many metrics and many live diagrams, not 2–3 numbers |
| Transport | Server‑Sent Events over HTTP for live updates; backend polls local files and HTTP only, **never SSH** |
| Binding | `127.0.0.1` only — no labels, images or verdicts leave the machine |
| Model comparison | Read‑only panel fed by the classifier harness's local results JSON; **no writes or integration of any kind** to `http://192.168.55.23:8090`. One local dashboard, not a second UI. |

---

## 2. Goals / non‑goals

**Goals**

1. Start, monitor, stop, cancel and resume class runs through the existing runner.
2. Show live status and progress of scheduled tasks, the vLLM server and GPUs.
3. Plot the full accuracy metric set with Wilson intervals and baselines.
4. Show logs and run history with artifact provenance.
5. Handle the named edge cases fail‑closed.
6. Show the model‑comparison experiment results read‑only, so one dashboard covers all paths.

**Non‑goals**

- Reimplementing run logic, scoring, gates, dispatch or GPU control. The dashboard *calls* existing scripts.
- Recomputing headline rates from partial JSONL. Committed `scores.json` is authoritative.
- Re‑running sealed sets, editing frozen cards, or auto‑approving owner gates.
- Training a detector, exposing the service off‑box, or adding third‑party JS/chart libraries.
- Editing `http://192.168.55.23:8090`, `~/ai-research` or `~/auto-annotate` on the GPU box; the
  classifier chat owns the harness and its results. The dashboard only reads a local results file.

---

## 3. Architecture

```
browser (127.0.0.1)  --SSE + JSON-->  FastAPI app (dashboard/app.py)
                                          |
                    +---------------------+---------------------+
                    |                     |                     |
            read-only adapters     action gateway        audit writer
            (state, metrics,       (preview -> confirm   dashboard/events.jsonl
             logs, history)         -> existing scripts)
                    |                     |                     |
        reports/**, .runner.lock    run_safety.py          dashboard/state.json
        classifier results JSON     orchestrator.py        (snapshot cache only)
        tasks, HTTP :9013           launch/release_gpu.ps1
        nvidia-smi (via scripts)
```

Backend polls local files and HTTP at a fixed interval (default 2 s), computes a snapshot,
and pushes it on `/api/stream`. It never opens an SSH connection on the polling path.

**GPU memory source:** automatic polling of SSH is forbidden (port‑22 limiter). The live GPU
tiles are populated from the most recent verified `nvidia-smi` output captured by an explicit
launch/release action (`gpu_release.json` / action stdout) into `dashboard/state.json`, with a
timestamp. A **Refresh GPU (one SSH)** button performs a single, user‑triggered connection and
updates that snapshot; nothing refreshes it on a timer. Stale snapshots are labelled with age.
Server health remains HTTP‑only (`:9013`) and is genuinely live.

### Proposed layout

```
dashboard/
  __init__.py
  app.py            # FastAPI routes + SSE
  config.py         # paths, ports, GPU ids, MAXLEN, task names, poll interval
  state.py          # SystemState, RunRecord, GateState builders (read-only)
  metrics.py        # scores.json / curve.csv / JSONL -> MetricPoint, CurvePoint, LogRow
  charts.py         # deterministic chart-data builders (SVG drawn by client)
  classifier.py     # read-only adapter for the model-comparison results JSON
  actions.py        # allowlisted command templates, preview/confirm/audit, execute
  events.py         # append/read dashboard/events.jsonl
  static/
    index.html
    styles.css
    app.js
tests/
  test_dashboard_state.py
  test_dashboard_metrics.py
  test_dashboard_actions.py
  test_dashboard_charts.py
  test_dashboard_classifier.py
docs/agents/... (unchanged)
```

---

## 4. Features

### 4.1 Control surface

- Stage selection for whole‑frame annotation (`propose`, `verify`, `score`) and for crop
  verification stages driven by `orchestrator.py`.
- Actions: `start`, `stop`, `cancel`, `release_gpu`, `resume_last_frame`, `open_gate`.
- Each action is an allowlisted template; user input never reaches a shell string.
- `POST /api/actions/preview` returns the exact command, target out‑dir, guardrail results
  (lock state, GPU ids, MAXLEN, port state, artifact hashes, sealed‑set status) and a
  preview SHA‑256.
- `POST /api/actions/execute` requires that preview hash plus an explicit `confirm: true`;
  it runs the script, records result in `dashboard/events.jsonl`, and re‑polls state.
- Gates are only *opened for the owner* (path to `answers.txt` displayed); the dashboard
  never writes an answer or advances a gate.

### 4.2 Live status

vLLM health (`/health`, `/v1/models`, port 9013); GPU 0–5 memory with 0 and 5 flagged
*other user — never touched*; `.runner.lock` owner/PID; scheduled tasks
`annotate_full`, `annotate_verify150`; current stage; waiting gate; stall timer.

### 4.3 Live progress

Frames done/planned, tokens total and tok/s, ETA, latency p50/p95/max, error and quarantine
counts, tile accounting (`sum(tile_status) == n_slices`), last frame, last write.

### 4.4 Logs and history

Tailed JSONL and console logs filterable by crop/image, arm, verdict, severity; run history
with commit, verdict, artifact paths and hashes.

### 4.5 Model comparison (read‑only)

Proposed adapter input: `reports/model_comparison/excavator/results.json` (class‑flexible — the
harness is data‑driven via `--class` and dataset root, so the dashboard discovers any
`reports/model_comparison/<class>/results.json` and never hardcodes a class name).

The reader accepts exactly one `status` enum: **`running` | `complete` | `failed`**. The panel
shows it as a visible badge. `running` means the harness is active and rows may be partial;
**partial rows are `in_flight` and are never shown as scored results** — they render as
"in flight — not yet scored" in a separate area, excluded from every table, mean±std, ranking and
chart. `complete` means the file is final and its rows are scored. `failed` means an error state:
no rates, no ranking, only the error and provenance. An unknown/missing status is treated as
`failed` (fail‑closed), not as `complete`.

The two tables are **separate, explicitly titled sections in the UI** — not a single table with a
column value:

- **"Primary results — frozen production recipe"** — one row per backbone, with per‑seed values
  and mean ± std. The ResNet‑18 row carries a pinned **`current baseline`** badge (512→2 head).
  ResNet‑50 is explicitly labelled **`candidate`**, never `baseline`.
- **"Secondary results — labelled ablations"** — 1‑ vs 2‑layer head, LP vs FT on the shortlist
  only; each row shows its ablation label.
- **Decision view** — pick the best backbone under the frozen recipe, subject to the measured
  latency/VRAM budget; secondary rows show each shortlisted model's ceiling.
- **Full metric set** — 21 columns from the benchmark spec, including Brier, ECE (labelled
  *diagnostic, not a ranking criterion*), per‑site confusion counts, latency p50/p90/p99, and
  allocated and reserved VRAM.
- **Charts** — PR curves and confusion matrix for top models; latency and VRAM side by side;
  run status/progress.
- **Provenance per row** — checkpoint hash, library versions, split id, source JSON path + SHA‑256.

A missing or malformed results file renders "Model comparison — results not yet available" and
no error; a stale file is labelled with its age. No control actions exist for this path.

### 4.6 Classifier feed contract (harness chat, 2026-11-25)

The harness writes **two** local files per class; the dashboard never writes either.

1. `reports/model_comparison/<class>/results.json` — **FINAL, authoritative**. First instance
   `reports/model_comparison/excavator/results.json`. This is the *only* source of scored numbers.
2. `reports/model_comparison/<class>/progress.json` — **IN-FLIGHT, never scored**. Atomically
   rewritten (tmp + rename) after each seed/epoch, so no partial JSON is read.

Both carry `schema_version`, `class`, `generated_at`/`updated_at`, `split_id`, `recipe`,
`baseline: {model, label}` (ResNet‑18, labelled `current baseline`), `harness_commit`,
`command`, `cuda_cudnn_versions`, `library_versions`, `n_seeds`, `group_ids`,
`test_prevalence`, `metric_estimators`.

`progress.json` fields: `status` (`running|complete|failed`), `run_id`, `table`
(`primary|secondary`), `current_model`, `adaptation` (`LP|FT|PEFT`), `current_seed`,
`seeds_completed`/`seeds_total`, `stage` (`build_dataset|features|train|evaluate|latency`),
`current_epoch`/`epochs_total`, `started_at`, `last_update_at`, `eta`, partial
`current_metrics`, `checkpoint_sha256`, `errors`.

**UI rules**
- Every value from `progress.json` is labelled **"in‑flight — not a scored result"**.
  `status != complete` rows are provisional only.
- PRIMARY (one frozen recipe, all backbones) and SECONDARY (tuned, shortlist only) are separate
  sections; their ranks are never merged.
- ResNet‑18 is **`current baseline`**; every paired delta is named `AP_delta_vs_baseline`. The old
  research‑doc column `AP_delta_vs_ResNet50` is superseded and must not be displayed.
- **While `progress.json.status == running`, GPU start/release actions are disabled** — one operator
  on the GPU box at a time, and the owner is told before each launch.
- Every number carries provenance: checkpoint SHA‑256, library versions, split id.
- **No p‑values, no "significant" claims** — n = 3 cannot support them. Show per‑seed values and
  mean ± std with "for this grouped split" wording.

**Full metric set — all 21 columns in `results.json rows[].metrics`:**
`model_id`, `pretrain_source`, `adaptation`; `seed` + `split_id`; `pos_prevalence` (PR chance
baseline, printed next to AP); AP / PR‑AUC (primary; sklearn `average_precision_score`, step AP,
version pinned); ROC‑AUC (secondary threshold‑free view); `threshold` (fixed on grouped validation,
never test); precision / recall / specificity / F1 / balanced_accuracy / MCC at threshold (F1 never
alone; MCC shows counts, undefined on degenerate matrices); `confusion_matrix` raw TP/FP/FN/TN,
pooled **and** per‑site; Brier score; ECE + reliability plot with bins M stated (diagnostic, not a
ranking criterion); `latency_p50/p90/p99_ms` (CUDA‑event synchronised, batch/warmup/flags declared);
`throughput_img_s` (large‑batch/offline regime stated); `peak_VRAM_alloc_MiB` and
`peak_VRAM_reserved_MiB` (same run; reserved is allocator footprint, not the fit criterion);
config snapshot (`params_M`, resolution, epochs, `early_stop_epoch`, loss/sampler);
`AP_delta_vs_baseline` (per‑seed paired difference vs ResNet‑18).

Aggregation: mean ± std over 3 seeds for numeric columns; thresholds and early‑stop epochs per seed
(never averaged); per‑site metrics pooled and as distributions.

Charts: PR curves and confusion matrices per top model keyed by `model + table + seed`, latency
p50/p90/p99, peak vs reserved VRAM side by side, and the two result tables with the baseline row
pinned.

Caveats displayed: name the AP estimator (trapezoidal AUPRC is a different estimator and is never
mixed into one ranking column); F1 ignores true negatives; ROC‑AUC can look optimistic under skew;
accuracy is not a headline; test‑tuned thresholds are invalid; LP and zero‑shot thresholds/temperature
fitted on grouped validation only.

---

## 5. Data model

All adapters are read‑only over existing artifacts.

- `RunRecord`: `id, work_path, class, stage, status, planned, done, last_write, pid, out_dir, artifacts`.
- `MetricPoint`: `scope` (working/sealed), `class`, `arm`, `column` (`twins-allowed`/`strict`),
  `dial`, `metric`, `numerator`, `denominator`, `rate`, `wilson95`.
- `CurvePoint`: one row from `curve.csv`, all rows shown, no cherry‑picking.
- `LogRow`: `ts`, `crop_id`/`image`, `arm`, `prompt_tokens`, `completion_tokens`, `latency_s`,
  `tile_status`, parsed reply (`verdict`, `confidence`, `seen_class`), locally only.
- `SystemState`: `server`, `gpus`, `lock`, `tasks`, `gate`, `stage`, `stall`.
- `ClassifierResult`: `class`, `generated_at`, `status` (**enum `running|complete|failed`**),
  `recipe`, `split_id`, `baseline`, rows of
  `{model, table (primary/secondary), seed, metrics, provenance, in_flight: bool}`, `pr_curves`,
  `confusion_matrices`, `latency`, `vram`, `source_path`, `source_sha256`.
  Only `status == complete` rows with `in_flight == false` may feed scored tables or charts.
- `ClassifierProgress` — read from `progress.json`: `schema_version`, `class`, `status`
  (`running|complete|failed`), `run_id`, `updated_at`, `table`, `current_model`, `adaptation`,
  `current_seed`, `seeds_completed/seeds_total`, `stage`, `current_epoch/epochs_total`, `eta`,
  `current_metrics` (partial), `checkpoint_sha256`, `errors`. Never contributes to scored output.
- Audit writer: `dashboard/events.jsonl` — `ts, actor, action, target, preview_sha256, result`.
  Snapshot cache: `dashboard/state.json`. Neither touches `Datasets/`, `reports/**` or gate folders.

**Honesty rule:** every metric card carries its source artifact and SHA‑256; development/tuned
scores are labelled *development*, committed `scores.json` is the authoritative result, and
live JSONL aggregates are labelled *in‑flight — not a scored result*. Sealed sets are read‑only.

Metric vocabulary: FA, FR, flag, coverage, touches, precision and recall are each shown with
numerator/denominator and Wilson95, with the project's fixed bar (FA ≤ 1% decision line;
touches ≤ 30% PASS / 30–50% MARGINAL; FR ≤ 10% ceiling) drawn as a reference line, never edited.

Definitions are shown next to each figure and are never mixed across work paths:

- **Crop verification** — FA = human‑`bad` crops accepted; FR = human‑`good` crops rejected;
  flag/touches = crops routed to a human. `precision` of the auto‑accepted set and `recall`
  over human‑`good` are *derived* from the committed rows and labelled `derived`, not presented
  as the project's headline bar.
- **Whole‑frame annotation** — `detection` (a box on the object) and `naming` (called the target
  class) are two separate figures (47/47 boxed vs 42/47 named on the 20‑frame test); recall at
  IoU 0.1 and 0.5, det‑miss recovery and accepted‑set precision are labelled with their
  reference set. Category‑C boxes (nobody looked there) are *unknown*, never counted negative.
- **Model comparison** — binary crop classification `good` vs `bad`; `unjudged` has no human
  ground truth and is never scored. Metrics come from the harness results JSON, never from the
  VLM paths above. ECE and Brier are diagnostics, not ranking criteria.

**Session ownership contract (avoiding conflict with the classifier chat):** this chat owns
this spec, `dashboard/**` and `tests/test_dashboard_*`; the classifier chat owns
`DEEP_RESEARCH_*classifier*.md`, the `CONTEXT.md` glossary, the benchmark harness and its
results/report. Neither uses `git add -A` / `git commit -a`; commit only named files. Both use
the GPU box as `muja` (`miraz` is read‑only), so **one operator at a time**: no dashboard launch
or release while a classifier run holds the box. Do not put the dashboard in a git worktree —
`.runner.lock` is repo‑relative, and a second lock would break the machine‑wide guarantee.

---

## 6. Charts

All SVG with `viewBox` sized to the container; ≤3 small‑multiple tiles per row, each tile titled
instead of a shared legend; critical encodings use length and 2D position, not colour alone.

1. Progress stack + rows/min sparkline; throughput and latency time series via SSE.
2. Dial curve with Wilson bands for FA, FR and touches; selected dial marked.
3. KPI strip: FA, FR, flag, coverage, touches, precision, recall, token cost — each with interval.
4. Small multiples: arms × metrics, twins‑allowed vs strict, working vs sealed, by source.
5. Baselines (`always_good/bad/uncertain`) grouped bars; separation‑gate violations table.
6. Detection‑vs‑naming funnel; recall @ IoU 0.1/0.5, det‑miss recovery, proposals/frame,
   slivers, unmatched rate, box‑area ratio.
7. Config comparison (whole frame / SAHI‑2048 / SAHI‑1024@2×) with the 4–6 token cliff;
   person‑stress recall/precision and resolution study (a sub‑experiment of annotation, not a
   fourth work path).
8. GPU memory bars, gate stepper, incident/error timeline, cost projection.
9. Model comparison: two separately titled tables (primary/secondary) with mean±std, status badge,
   an "in flight — not yet scored" area, PR curves and confusion matrix for top **complete** models,
   latency p50/p90/p99 and peak/reserved VRAM side by side, per‑seed dot plots. `current baseline`
   pinned to ResNet‑18; ResNet‑50 shown as candidate.

---

## 7. Automation state machine

`IDLE → PREFLIGHT → AWAIT_SERVER → RUNNING → PAUSED_AT_GATE | DEGRADED → SCORING → DONE | FAILED | CANCELLED`

- **PREFLIGHT** — lock free; GPUs 1,2 only; `MAXLEN=65536` frame / `8192` crop; port 9013
  checked; artifact hashes and gate answers present; sealed set immutable.
- **AWAIT_SERVER** — one SSH call via `launch_gpu.ps1`; health over HTTP, no SSH polling.
- **RUNNING** — inner command under the machine‑wide lock; long jobs owned by scheduled task.
- **PAUSED_AT_GATE** — gate on disk; dashboard shows `answers.txt` path, never auto‑approves.
- **DEGRADED** — stall, server down, SSH failure: fail closed, no placeholder rows.

---

## 8. Failure handling

- **GPU/server crash** — HTTP health + log staleness; abort, kill by port 9013 (never
  `pkill -f 'vllm serve'`), verify GPU release and closed port; no phantom zero rows.
- **SSH loss** — one connection per operation, never polled; strip every `\r` from here‑strings;
  on failure mark UNKNOWN and require manual acknowledgement, no retry loop.
- **Stop/cancel** — two‑step confirm; stop scheduled task, interrupt inner process, release by
  port, verify.
- **Resume last frame** — validate JSONL tail (NULL‑padded crash‑tail incident), skip complete
  rows, at most the one in‑flight pair repeats; sealed sets never re‑opened.
- **Fail‑closed** — missing/unreadable artifact is an error state, not zero; second runner
  instance FATAL; gates never auto‑approved.
- **Classifier results missing/stale/malformed/unknown status** — panel shows an availability
  message or `failed`, never a zero score; no fallback to VLM metrics.
- **Partial classifier rows** — `running` status or `in_flight: true` rows are routed to the
  in‑flight area only; they never enter a scored table, mean±std, ranking or chart.
- **Competing GPU owners** — launch/release refuses while `progress.json.status == running` (or
  while the VLM runner lock is held); the operator gets a clear "owned by another run" state
  instead of a half-started server. The owner is told before each launch.
- **In‑flight classifier data** — `progress.json` values are provisional only and are labelled
  "in‑flight — not a scored result"; a malformed atomic file is an error state, never a zero.

---

## 9. Testing strategy

- Unit tests at deterministic seams with pytest: state builders (lock/port/GPU parsing),
  metric adapters (exact `scores.json`/`curve.csv` values, Wilson intervals, no recompute),
  action gateway (allowlist, preview hash, confirm requirement, audit record, refusal paths),
  chart builders (stable data, viewBox, point counts), classifier adapter (missing/malformed file, ResNet‑18 baseline label, no cross‑path mixing, no remote calls), classifier progress reader (both files, in-flight never scored, GPU-action suppression while running, 21 columns, no p-values/significance claims, provenance rendering).
- Regression: committed `scores.json` re‑read byte‑identically; no writes into `reports/**`.
- UI test with the `webapp-testing` skill: serve the real ASGI app on an ephemeral port, verify
  live SSE updates, chart rendering, responsive geometry, and confirm/cancel flows.

---

## 10. Local run instructions (draft — finalised in implementation plan)

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
# open http://127.0.0.1:8123
python -m pytest tests/test_dashboard_*.py -q
```

No network egress beyond the on‑prem inference box. Secrets: none introduced.

---

## 11. Sources

[1] NN/g — https://www.nngroup.com/articles/dashboards-preattentive/
[2] UXmatters (2025-08) — https://www.uxmatters.com/mt/archives/2025/08/from-data-to-decisions-ux-best-practices-for-real-time-performance-dashboard-design.php
[3] CDC COVE Small Multiples — https://www.cdc.gov/cove/data-visualization-types/small-multiples.html
[4] FastAPI SSE — https://fastapi.tiangolo.com/tutorial/server-sent-events/
[5] Ably WebSockets vs SSE — https://ably.com/blog/websockets-vs-sse
[6] Temporal Resumable Activity — https://docs.temporal.io/design-patterns/resumable-activity
[7] Binomial proportion CI (Wilson) — https://en.wikipedia.org/wiki/Binomial_proportion_confidence_interval
[8] Omni data visualisation — https://omni.co/articles/data-visualization-best-practices-for-better-decision-making
[9] FusionCharts Canvas vs SVG — https://www.fusioncharts.com/blog/canvas-vs-svg-charts
[10] Dash0 logs/metrics/traces — https://www.dash0.com/knowledge/logs-metrics-and-traces-observability

Web search returned HTTP 402 in this environment; sources were retrieved and verified with
Firecrawl search and page fetches.

**Project evidence for the model‑comparison section:** `DEEP_RESEARCH_backbone-benchmark-metrics.md`
(metric protocol), `DEEP_RESEARCH_classifier-design-and-comparison-strategy.md` (build/compare
strategy), `DEEP_RESEARCH_current-classifier-baseline.md` (observed ResNet‑18 baseline), and the
owner decisions recorded in the `classifier` session on 2026‑11‑25 (Q17–Q21), and the classifier
feed contract pasted by the owner on 2026‑11‑25 (`results.json` + `progress.json`, 21 columns).

# UI Redesign Brief — Auto-Annotate Control Panel

**Purpose:** give a fresh designer/agent everything needed to design a proper UI for this project.
This is a **read-mostly operator console** for local AI annotation runs, not a generic SaaS dashboard.

## 0. Sources of truth (read these before designing)

- `docs/superpowers/specs/2026-11-24-dashboard-control-panel-design.md` — approved design spec (§4.1–§4.6, §5–§9). §4.6 was amended by commit `dec8814` and is **binding**.
- `docs/superpowers/plans/2026-11-25-dashboard-control-panel-phase2.md` — implementation plan; **Amendment A at the end is binding** for classifier, GPU guard, and classifier UI.
- `CLAUDE.md` (repo) + global `AGENTS.md` — hard rules: file-scoped commits only (`git add <named files>`, never `-A`/`.`/`-a`), do-not-touch list, 127.0.0.1-only, browser-testing config.
- Code: `dashboard/{app,config,state,actions,charts,classifier,logs,metrics,events}.py`, `dashboard/static/{index.html,styles.css,app.js}`, `tests/test_dashboard_*.py`.

## 1. Non-negotiables

1. **Stack:** FastAPI + vanilla JS + inline SVG. **No CDN, no external fonts, no third-party JS/chart libraries.**
2. **Binding:** `127.0.0.1` only — no labels, images, verdicts, or telemetry leave the machine.
3. **Transport:** Server-Sent Events for live updates. Backend polls **local files and HTTP :9013 only — never SSH on the polling path**. `/api/stream` is an **endless** SSE stream; browser tests must use `domcontentloaded` + rendered-selector waits, never `networkidle`.
4. **Control authority:** every action is preview-by-default, explicit confirm, audit log. User input never reaches a shell string — allowlisted templates only.
5. **Fail-closed:** missing/unreadable/malformed artifact = explicit error/availability state, never zero or invented data.
6. **One GPU operator at a time.** No launch/release while a classifier run holds the box or the runner lock is held.
7. **No worktrees** (`.runner.lock` is machine-wide). File-scoped commits. Do not touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/**`, `docs/superpowers/specs/**`, chapters, `DEEP_RESEARCH_*`, `HANDOFF*`, `dashboard/events.jsonl`, `.planning/**`, `.scratch/**`, or the classifier harness.

## 2. Users and core scenarios

Operator at a single local machine who needs to:
- **Start / stop / cancel / resume** whole-frame annotation runs, monitor the vLLM server and GPUs, and wait at owner gates.
- Read **live progress** (frames, tokens, ETA, latency, errors, tile accounting).
- Read **dial curves** for crop verification with Wilson intervals and fixed decision bars.
- Search **logs and run history** with artifact hashes/provenance.
- Read **model comparison** results (classifier benchmark) without ever writing to it.

Information density is a stated requirement: "many metrics and many live diagrams, not 2–3 numbers."

## 3. Work paths — must stay visually separate

1. **Whole-frame annotation** — the only *controlled* path (run/stop/gate).
2. **Crop verification** — read-only metrics (dials, Wilson bands).
3. **Annotation sub-experiment (person stress)** — read-only; a sub-experiment of annotation, **not a fourth work path**.
4. **Model comparison / classifier benchmarking** — read-only local results feed; never mixed into the VLM metric panels; no integration with `192.168.55.23:8090`.

Never mix definitions or numbers across paths. Show definitions next to each figure.

## 4. Screen inventory (current panels — redesign these)

| Panel id | Current purpose |
|---|---|
| `statusbar` | Pills: vLLM :9013 UP/DOWN, runner lock, scheduled tasks, GPU 0/5 "other user — NEVER touched", SSE live |
| `gpus` | GPU tiles from cached one-shot nvidia-smi snapshot, with age; one SSH on Refresh only |
| `kpis` | Metric-point counts per scores.json source |
| `progress` | Bar + metric grid: frames, tokens, tok/s, ETA, p50/p95/max, errors, quarantine, tiles, stall; source line |
| `charts` | Small multiples: dial curves with Wilson band, decision bar, tooltips, metric filter, selected-tile detail |
| `logs` | Filters (text/severity), log table, run-history table with sha256 |
| `control` | Stage/class/gate selectors, action buttons, preview→modal→confirm, audit note |
| `confirm-modal` | Preview detail + Confirm/Cancel; focus + Escape + Tab trap |
| `classifier` | Status badge, in-flight engine, two titled tables, per-row provenance, source hash |

## 5. Control surface — exact actions (do not invent others)

| Action | Behaviour |
|---|---|
| `launch_gpu` | `scripts/launch_gpu.ps1` — one SSH; **refused with 409** while classifier progress is `running` or the runner lock is held |
| `release_gpu` | `scripts/release_gpu.ps1 -StopTasks` — also 409-guarded |
| `gpu_status` | `scripts/gpu_status.ps1` — **read-only, one nvidia-smi SSH**, no pkill/tmux/tasks; never polled; writes timestamped snapshot to `dashboard/state.json` |
| `start_annotate` | `Start-ScheduledTask -TaskName annotate_full` |
| `stop_annotate` | `Stop-ScheduledTask -TaskName annotate_full` |
| `cancel` | Stops **both** `annotate_full` and `annotate_verify150` |
| `resume_last_frame` | Starts `annotate_full` again; runner continues by frame; must validate JSONL tail, skip complete rows, repeat at most one in-flight pair |
| `open_gate` | **Display-only**: shows owner's `reports/confirmation/<class>/gates/<gate>/answers.txt` path. **Never writes an answer, never advances a gate, never calls subprocess.** |

Plus:
- **Stage selector**: `propose` / `verify` / `score` — **display-only context**; tasks continue by frame.
- **Class selector**: `concrete_mixer_truck` / `telehandler` — used by actions; the classifier panel auto-discovers `results.json` and does **not** filter by it.
- **Gate selector**: 9 allowlisted gates (`01-design-screening` … `07-verdict`).
- Allowlisting rejects anything else with an error.
- State machine to reflect: `IDLE → PREFLIGHT → AWAIT_SERVER → RUNNING → PAUSED_AT_GATE | DEGRADED → SCORING → DONE | FAILED | CANCELLED`.
- **Pausing** = stop/cancel actions; resuming = `resume_last_frame`. There is no generic "pause training" button. **The dashboard does NOT train models and cannot start/pause the classifier harness** — that is owned by another chat; the dashboard only reads its two files.

Interaction contract: click → `POST /api/actions/preview` (returns exact argv, guardrail checks, preview SHA-256) → modal shows command/checks/answer-file → explicit Confirm → `POST /api/actions/execute` with `{preview, confirm:true}` → audit record → state re-poll. A non-ok preview must show "preview failed", not a confirmable dialog. Every execution is written to `dashboard/events.jsonl`.

## 6. Live status and progress

- vLLM health via HTTP :9013 (`/health`, `/v1/models`) — genuinely live.
- GPU 0–5 memory: **0 and 5 are "other user — NEVER touched"**; 1 and 2 are ours; 3/4 not ours. Colour must never be the only encoding — label each tile.
- `.runner.lock` owner/PID; tasks `annotate_full`, `annotate_verify150`; current stage; waiting gate; stall timer.
- Progress data: frames done/planned, tokens and tok/s, ETA, latency p50/p95/max, errors, quarantine, tile accounting (`sum(tile_status) == n_slices`), last frame, last write. Every number carries unit + source; stalled state must be visually explicit.

## 7. Metrics and charts (crop verification)

- Metrics: FA, FR, flag/touches, coverage, precision, recall — each with **numerator/denominator and Wilson 95% interval**.
- Fixed decision bars, drawn as reference lines, never editable: **FA ≤ 1%**, **touches ≤30% PASS / 30–50% MARGINAL**, **FR ≤10% ceiling**.
- Dial curve with Wilson band and a **marked selected dial**; small multiples ≤3 per row, each tile titled; PR curves; baselines (`always_good/bad/uncertain`) grouped bars; separation-gate violation table; detection-vs-naming funnel (detection and naming are *separate* figures; Category-C boxes unknown, never negative); recall @ IoU 0.1/0.5; config comparison with 4–6 token cliff; person-stress recall/precision; resolution study; GPU memory bars; gate stepper; incident/error timeline; cost projection.
- All SVG with `viewBox` sized to container. Critical encodings use length and 2D position, not colour alone.
- **Honesty rule:** every metric card carries source artifact + SHA-256. Committed `scores.json` is authoritative; development/tuned scores labelled *development*; live JSONL aggregates labelled *in-flight — not a scored result*.

## 8. Logs and run history

Tailed JSONL + console logs, filterable by crop/image, arm, verdict, severity. Run history shows artifact path, row count, sha256, last ts. Read-only.

## 9. Classifier feed contract (binding §4.6 / Amendment A)

Two local files per class; dashboard only reads them:
1. `reports/model_comparison/<class>/results.json` — **FINAL, authoritative scored numbers**.
2. `reports/model_comparison/<class>/progress.json` — **IN-FLIGHT, never scored**, atomically rewritten.

UI rules:
- Every value from `progress.json` is labelled **"in-flight - not a scored result"**; `status != complete` rows are provisional only and never enter a scored table, mean±std, ranking or chart.
- `status` enum: `running | complete | failed`; unknown/missing → fail-closed; missing results → "Model comparison — results not yet available".
- **Two separately titled, never-merged sections:** "PRIMARY — frozen production recipe" and "SECONDARY — labelled ablations", plus a separate "In flight - not yet scored" area and an in-flight engine panel (status/run/table/model/adaptation/seed/stage/epoch/ETA/checkpoint/metrics/errors).
- **ResNet-18 = `current baseline`; ResNet-50 = `candidate`.** Only paired delta: `AP_delta_vs_baseline`. **Never display `AP_delta_vs_ResNet50`.**
- **No p-values, no "significant" claims** (n=3). Use exact wording **"for this grouped split"**, per-seed values and mean ± std.
- Full metric columns (27 in code; spec prose says 21): model_id, pretrain_source, adaptation, seed, split_id, pos_prevalence, AP/PR-AUC, ROC-AUC, threshold, precision, recall, specificity, F1, balanced_accuracy, MCC, confusion_matrix (pooled **and** per-site), Brier, ECE (diagnostic, not ranking), latency p50/p90/p99, throughput, peak VRAM alloc/reserved, config snapshot, AP_delta_vs_baseline.
- **Threshold/seed are per-seed values only — never averaged** (render without `mean ± std`).
- Charts keyed by `model|table|seed` (not rank): PR curves, confusion matrices for top complete models, latency p50/p90/p99, peak vs reserved VRAM side by side, per-seed dot plots, run status/progress.
- Provenance per row: checkpoint SHA-256, library versions, split id, source JSON path + SHA-256.
- Caveats displayed: AP estimator named (trapezoidal AUPRC never mixed into one ranking), F1 ignores true negatives, ROC-AUC optimistic under skew, accuracy not headline, test-tuned thresholds invalid, LP/zero-shot thresholds & temperature fitted on grouped validation only.
- **GPU actions disabled while `progress.json.status == "running"`**; server-side 409 is authoritative.

## 10. Failure handling and edge cases (must be visible)

- GPU/server crash → HTTP health + log staleness; abort, release by port 9013, never `pkill -f 'vllm serve'`; no phantom zero rows.
- SSH loss → one connection per operation, never polled; strip `\r`; on failure mark UNKNOWN, require manual acknowledgement, no retry loop.
- Stop/cancel → two-step confirm; verify task stopped and GPU released.
- Resume → validate JSONL tail (NULL-padded crash tail), skip complete rows, at most one in-flight pair repeats; sealed sets never reopened.
- Missing/unreadable artifact → error state, not zero; second runner instance FATAL; gates never auto-approved.
- Competing GPU owners → clear "owned by another run" state.
- Snapshot age shown; stale snapshots labelled.

## 11. Backend data contracts the UI consumes

Endpoints: `/api/status`, `/api/state`, `/api/progress`, `/api/metrics`, `/api/curve`, `/api/charts`, `/api/logs`, `/api/classifier`, `/api/events`, `/api/stream` (SSE; status + GPU + progress), `/api/actions/preview`, `/api/actions/execute`.

Key payload fields:
- state: `server`, `gpu`, `lock`, `tasks`, `metrics_available`, `progress`.
- progress: `done`, `planned`, `tokens`, `tokens_per_s`, `ETA`, `latency_p50/p95/max`, `errors`, `quarantine`, `tiles_ok/expected/balanced`, `stalled`, `source`, `rate_basis`, `last_write`, `last_frame`.
- charts: `dials` (metric/arm/column/title/viewBox/points/intervals/band/source), `multiples`, `progress`.
- logs: `logs[]` (ts/source/crop/arm/verdict/severity/detail), `history[]` (path/sha256/rows/last_ts).
- classifier: `status`, `message`, `wording`, `primary`, `secondary`, `primary_aggregate`, `secondary_aggregate`, `scored`, `in_flight`, `progress`, `progress_label`, `split_id`, `baseline`, `ap_estimator`, `n_seeds`, `metric_columns`, `source_path`, `source_sha256`; rows carry `provenance_view`.
- actions preview: `action`, `argv`, `options`, `checks`, `answer_file`, `preview_sha256`.

## 12. Visual direction

- Current tokens (keep): dark control-room surface `--bg #0a0f14`, `--surface #111a22`, `--surface-2 #0d151c`, lines `#263643/#1b2833`, text `#dce7ef/#93a8b7`; accents cyan `--accent #4cc9f0` (instrument), green `--up #6ee7a8`, amber `--flight #f0b429` (in-flight), red `--down #f2716b` (fault), slate `--baseline #839cad`; local fonts `--font-data` (Cascadia Mono/Consolas) and `--font-display` (Bahnschrift/DIN Alternate).
- Principles: dense instrument surface, tabular numerals, every number carries unit + source, colour never sole encoding, in-flight visually separated from scored/committed, readable at a glance, generous but controlled density.
- Responsive: must work at 390px with **0px horizontal overflow**; grids use `minmax(min(100%,…),1fr)`; no fixed pixel widths that overflow.
- Accessibility: focus-visible outlines, modal focus restoration + Escape + Tab trap, `role`/`aria` wiring, `prefers-reduced-motion`, progressbar aria-label/valuetext, labels on all controls.
- Avoid generic AI aesthetics: no purple gradients, Inter font, generic SaaS cards. No external assets.

## 13. Verification the new UI must pass

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
python -m pytest tests -q -k dashboard
python tests/dashboard_browser_check.py   # app must be running on 8123
```
- Chromium fallback: `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe` when global `CHROME_EXECUTABLE_PATH` is broken.
- Browser check waits for rendered selectors, checks 1440px + 390px geometry, preview→Cancel flows, classifier placeholder/scored branches, console errors, all endpoints non-empty.
- UI contract tests in `tests/test_dashboard_ui_contract.py` assert renderer function names, required labels, DOM ids, and absence of `AP_delta_vs_ResNet50`.

## 14. Coordination notes for the other agent

- This is a **UI/UX redesign brief**, not permission to change backend contracts. Keep endpoint payload keys and action semantics; if a change is needed, coordinate it.
- Do not reintroduce placeholders or fake data; every panel must render real data or an explicit availability/error state.
- Do not run real GPU/SSH/scheduled-task actions in tests; always mock at the subprocess seam.
- The running app on port 8123 serves static files from disk, so UI edits are visible on a fresh page load; Python changes require a restart on the **same port**.

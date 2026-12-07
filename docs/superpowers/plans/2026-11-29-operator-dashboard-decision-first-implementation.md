# Operator Dashboard Decision-First Redesign — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development or executing-plans discipline. Steps use `- [ ]` checkboxes.
> This plan implements the owner-approved design at `C:\Users\Hasan\.opencode\plan\2026-11-29-operator-dashboard-decision-first-design.md` verbatim. Do not re-litigate the design.

**Goal:** Turn the Overview into a decision surface (is a job running, where, on which GPU, what was the last result) and put a top-right host/GPU widget on every page, with honest, timestamped GPU telemetry.

**Architecture:** Keep the server-rendered static multipage app. Add one shared browser module `operator.js` for the top-right widget; `shell.js` owns only the shell (collapse at top, icon theme, four workflow groups). Add a small backend module `operators.py` holding the host registry, local connection/selection state and timestamped GPU history; expose narrow same-origin endpoints that reuse the existing allowlist/guard in `actions.py` and `app.py`. Active-job state is derived server-side from runner lock + progress freshness, never from scheduled-task existence.

**Tech Stack:** FastAPI (sync endpoints, `asyncio.to_thread` for subprocesses), vanilla JS (no framework), CSS variables in `tokens.css`, pytest + TestClient (hermetic mocks), Playwright browser harness.

**Hard rules carried forward:** named `git add -- <paths>` / `git commit -m "..." -- <paths>` only; no `-A`, `.`, `-a`, `-am`, push, PR, force, stash. Never sweep owner uncommitted work. Do not touch `CONTRACT.md`/`CONTEXT.md`/`CLAUDE.md`, `docs/agents/*`, `.planning/*`, `.scratch/*`, report/chapter markdown, classifier harness, `scripts/annotation/*`, `inference.py`, C1 files, `scripts/run_safety.py`, or any results data. Five legacy failures in `tests/test_dashboard_ui_contract.py` remain failing. PowerShell 5.1: chain with `;`, never `&&`.

---

## Measured host inventory (recorded in the registry, not assumed)

| id | name | address | user | measured GPUs | evidence |
|---|---|---|---|---|---|
| `megabeast` | megabeast | 192.168.55.23 | muja | 0,1,2,3,4,5 | nvidia-smi rows in `tests/test_dashboard_state.py` / `HANDOFF-ANNOTATION.md`; ownership informational only |
| `bigbeast` | bigbeast | 192.168.55.22 | miraz | 0,1 | 2026-11-27T00:27:16Z read-only nvidia-smi: 2× RTX A5000 24564 MiB; GPU 0 idle 1 MiB/0%; GPU 1 vLLM 22446 MiB/100% (`docs/handoffs/2026-11-26-ticket-18-gated-run-ready.md`, ticket-18 plan §8.0) |

Owner names are used. `bigbeast` has two GPUs, correcting the old "single-GPU" doc note. GPU 0/5 are **not** forbidden: any GPU is selectable when free; selecting an occupied GPU requires explicit confirm.

---

## Slice 1 — shell + Overview + backend host/GPU + charts + selector + job derivation

### Task 1: Backend host/GPU registry and timestamped history (`dashboard/operators.py`)

**Files:** Create `dashboard/operators.py`; Modify `dashboard/config.py` (add path constants only).

- [x] **Step 1:** Add to `dashboard/config.py`: `GPU_HISTORY_PATH = DASHBOARD_DIR / "gpu_history.jsonl"`, `OPERATOR_STATE_PATH = DASHBOARD_DIR / "operator_state.json"`, `GPU_SAMPLE_LIMIT = 720`, `GPU_OCCUPIED_MIB = 256`. Do NOT alter `ALLOWED_GPUS`/`FORBIDDEN_GPUS` semantics elsewhere; the new module owns selection policy.
- [x] **Step 2:** Implement `operators.py`:
  - `HOSTS` (ordered dict) with the measured inventory above and `inventory_source` strings.
  - `_load_state()` / `_write_state()` atomic JSON in `OPERATOR_STATE_PATH` (tmp + `os.replace`), shape `{"connected": null|"megabeast"|"bigbeast", "selected": null|{"host":..., "index":...}}`.
  - `parse_gpu_sample(stdout, host, now_ts=None, state_path=config.GPU_HISTORY_PATH, limit=config.GPU_SAMPLE_LIMIT)`: accept 2- or 3-column nvidia-smi CSV (`index, memory.used[, utilization.gpu]`), reject empty, return `{"ts", "host", "gpus":[{"index","mib","util_pct"|null}]}`; `util_pct` stays null when absent. Append one line to the history file, prune to `limit`, and return the sample. Injectable path for hermetic tests.
  - `history(host=None, limit=60, path=...)`: read JSONL, filter by host, return newest `limit` samples ascending by ts; skip malformed lines.
  - `latest_sample(host, path=...)`: newest sample or None.
  - `hosts_snapshot(path=...)`: for each registry host → `{id, name, address, user, gpu_indices, inventory_source, connected, selected, sample_age_s, stale}` using `latest_sample`; `stale` = no sample or age > `config.STALL_SECONDS`.
  - `connect(host)`, `disconnect()`: validate host against registry (`ValueError` otherwise), update state atomically, append an audit event via `events.append_event(config.EVENTS_PATH, ...)`; connect is local intent only (no SSH).
  - `select_gpu(host, index, confirm=False, sample=None, path=...)`: validate host/index against registry; compute occupancy from latest sample (`mib > GPU_OCCUPIED_MIB` or `util_pct >= 5`); if occupied and `confirm is not True`, raise `ValueError("GPU N is occupied ... confirm required")`; otherwise persist selection and audit. GPU 0/5 have no special block.
  - `recent_runs(events_path=config.EVENTS_PATH, limit=3)`: last `limit` events whose `action` in `("start_annotate","stop_annotate","launch_gpu","release_gpu","resume_last_frame","cancel")`, returning `{ts, action, result, href:"/controls"}`.
- [x] **Step 3:** Tests `tests/test_dashboard_operators.py` (all paths in `tmp_path`, no host/network): parsing 2/3-column CSV, null util, empty stdout refusal, history pruning, stale age, connect validation, disconnect, occupied select refuses without confirm and succeeds with confirm, GPU 0/5 selectable when free, recent runs capped at 3.
- [x] **Step 4:** Run `python -m pytest tests/test_dashboard_operators.py -q` → all pass.

### Task 2: Active-job derivation (`dashboard/state.py`)

**Files:** Modify `dashboard/state.py`; extend `tests/test_dashboard_state.py`.

- [x] **Step 1:** Add `active_job(lock=None, tasks=None, progress=None, now_ts=None, stall_seconds=config.STALL_SECONDS)`:
  - `held = (lock or lock_snapshot()).get("state") == "held"`.
  - `fresh = bool(progress and progress.get("last_write") and not progress.get("stalled") and age <= stall_seconds)`.
  - `running = held or fresh`; idle result `{"state":"idle","text":"Idle — no job running","stats":null,"source":...}`; running result includes `frames_done`, `frames_planned`, `tokens_per_s`, `eta_s`, `latency_p50`, `latency_p95`, `tiles_ok`, `tiles_expected`, `errors`, `last_update`, `source` — all from the real progress snapshot, null when unmeasured. Scheduled task existence (`Ready`) is **never** used as proof of running.
- [x] **Step 2:** Tests: task `Ready` + free lock + stale progress → idle; held lock → running; fresh progress → running; null fields stay null; "Idle — no job running" exact text.
- [x] **Step 3:** Run `python -m pytest tests/test_dashboard_state.py -q` → all pass.

### Task 3: Allowlisted commands and narrow endpoints (`dashboard/actions.py`, `dashboard/app.py`)

**Files:** Modify `dashboard/actions.py`, `dashboard/app.py`; extend `tests/test_dashboard_app.py`.

- [x] **Step 1:** Add two **read-only, host-baked** commands to `COMMANDS` (no client-controlled host/user):
  - `gpu_status_megabeast`: `powershell -NoProfile -File scripts/gpu_status.ps1 -SshHost 192.168.55.23 -SshUser muja`
  - `gpu_status_bigbeast`: `powershell -NoProfile -File scripts/gpu_status.ps1 -SshHost 192.168.55.22 -SshUser miraz`
  - Update `scripts/gpu_status.ps1` query to `index,memory.used,utilization.gpu` (one SSH connection; no writes), keeping the legacy 2-column parser working.
- [x] **Step 2:** Add endpoints to `app.py` (all same-origin, JSON, errors via HTTPException):
  - `GET /api/operator/hosts` → `operators.hosts_snapshot()`.
  - `POST /api/operator/hosts/{host}/connect`, `POST /api/operator/hosts/disconnect` → local state via operators; 400 on unknown host.
  - `POST /api/operator/gpu/sample` → require a connected host; run the matching allowlisted `gpu_status_*` action through `actions.preview` + `actions.execute` (in `asyncio.to_thread`), feed stdout to `operators.parse_gpu_sample`, return the sample; on action failure return `{"ts":..., "host":..., "gpus":[], "error":...}` with **no invented values**, and audit the failure.
  - `GET /api/operator/gpu/history?host=&limit=` → bounded 1..720, allowlisted host only.
  - `POST /api/operator/gpu/select` body `{host, index, confirm}` → `operators.select_gpu`, 409 with confirm hint when occupied.
  - `GET /api/operator/job` → `state.active_job()`.
  - `GET /api/operator/summary` → `{attention, job, hosts, recent_runs}`: attention is `null` unless (job stalled/failed, no host connected, latest sample stale for the connected host, or selected GPU occupied); one sentence + one action target per true condition, first condition wins.
- [x] **Step 3:** Extend the autouse hermetic fixture in `tests/test_dashboard_app.py` with fake `operators` state (tmp paths) and fake `actions.execute` output; add tests: registry names/addresses/GPU indices, unknown host 400, connect/disconnect, sample uses allowlisted command only (assert argv contains no raw shell/SSH string from the client), history bounded, occupied select 409→200 with confirm, job idle wording, summary attention null when all clear and non-null when disconnected/stale.
- [x] **Step 4:** Run `python -m pytest tests/test_dashboard_app.py tests/test_dashboard_actions.py -q` → all pass.

### Task 4: Top-right operator widget (`dashboard/static/js/operator.js`, CSS)

**Files:** Create `dashboard/static/js/operator.js`; Modify `dashboard/static/css/shell.css`, `dashboard/static/css/tokens.css` (state colors only if needed).

- [x] **Step 1:** Implement an IIFE exposing `window.Operator = { mount, refresh, onUpdate }`:
  - `mount(hostEl)` renders `<div class="compute-widget">` with two named host rows, connection state, selected target, compact GPU summary, an expand button, a `Refresh` button and a `<details>` area with one Task-Manager-style mini chart per GPU (memory MiB polyline + util % polyline) plus per-GPU FREE/OCCUPIED, MiB, util and `updated Ns ago` / STALE.
  - `getJson` from `window.Dash`; `postJson(path, body)` same-origin fetch with `Content-Type: application/json`.
  - Refresh: `POST /api/operator/gpu/sample`, then `GET /api/operator/gpu/history` and re-render charts from **timestamped samples only**; never synthesize points.
  - While connected, `setInterval(refresh, 60000)`; on disconnect, clear interval. Manual Refresh works any time a host is connected.
  - GPU row click → `select_gpu` POST; if the 409 confirm hint arrives, show an explicit confirm button (`data-confirm-gpu`) that re-posts with `confirm:true`. GPU 0/5 have no client-side block.
  - State vocabulary rendered as colour + word + size + shape: RUNNING, IDLE, STALE, DISCONNECTED, BLOCKED, OCCUPIED, FREE, with a compact `<details>` legend (not a decorative strip).
- [x] **Step 2:** CSS: `.compute-widget` (top-right, absolutely positioned inside header, never inside `.rail`), `.gpu-chart`, `.state-token[data-state=...]`, `.shell.is-collapsed`, `.collapse-top`, `.theme-icon`, `.attention-line`, `.job-block`, `.job-stats`, `.run-list`. Reuse existing tokens; no new localStorage keys beyond `ls-collapsed`.
- [x] **Step 3:** Add browser harness assertions (extend only): widget present on all ten routes, never inside `.rail`, two named hosts, theme control is an icon button, collapse control is above the canvas.

### Task 5: Shell rewrite (`dashboard/static/js/shell.js`)

**Files:** Modify `dashboard/static/js/shell.js`; update `tests/test_dashboard_shell_contract.py` and `tests/dashboard_browser_check.py` to the approved design (replace obsolete assertions with stricter new ones; never delete coverage).

- [x] **Step 1:** Keep the single SSE owner (`new EventSource("/api/stream")` once), `onSnapshot`, `Dash.onSnapshot`, theme persistence and `mount()` class order (contract invariants). Remove `statusHtml`, `gpuHtml`, `LEGEND`, `chip`-based status strip, footer legend and `holds`/`state` page-directory metadata.
- [x] **Step 2:** `PAGES` = ten route rows with `n`, `label`, `href` only; `GROUPS` = four workflow groups: `Workflows` (crop-verification, annotation, inference), `Results` (classifier results, classifier analysis, export), `Monitor` (overview, progress), `System` (logs, controls). No decorative chips; active row marked by `aria-current`.
- [x] **Step 3:** `mount()` renders a top collapse button (`#collapse-top`, persisted `ls-collapsed`), an icon theme button (`#theme-toggle`, sun/moon glyph, persisted `ls-theme`), a `<div id="compute-host">` in the header for `Operator.mount`, and `<main id="page">`. Relocate `#page-panels` into `#page` as today. Apply `.is-collapsed` on `#shell` and write `ls-collapsed` on click. No status strip, no page chips, no GPU snapshot block, no legend footer.
- [x] **Step 4:** `boot()` calls `Operator.mount(document.getElementById("compute-host"))` after `mount()`, then starts SSE and `onSnapshot(renderStatus)` where `renderStatus` only updates the widget's connection pulse from `sseState` (no chips).
- [x] **Step 5:** Realign `tests/test_dashboard_shell_contract.py`: assert one SSE, `Dash.onSnapshot`, collapse + icon theme + localStorage keys limited to `ls-theme`/`ls-collapsed`, four group names, no `status-strip`/`LEGEND`/`detail-table`/`gpuHtml`, widget host outside `.rail`, theme toggle has no fetch, mount class order, all ten page files still load shell + own module, page routes refuse filename override. Ensure the five `test_dashboard_ui_contract.py` legacy failures are still exactly the same five.
- [x] **Step 6:** Extend `tests/dashboard_browser_check.py`: replace the obsolete overview `NO`/READY detail-table and `legend .chip == 7` assertions with widget/job-block assertions; add a check that no `.status-strip` or footer `.legend` exists and that the widget is inside `.canvas`.
- [x] **Step 7:** Run `python -m pytest tests/test_dashboard_shell_contract.py tests/test_dashboard_ui_contract.py -q` → shell contract passes; UI contract still 5 failed / rest passed.

### Task 6: Overview rewrite (`dashboard/static/js/pages/overview.js`)

**Files:** Modify `dashboard/static/js/pages/overview.js`.

- [x] **Step 1:** `paint(summary)`: (1) attention line only when `summary.attention` truthy — one sentence + one action link; (2) current job block — running shows real stats (frames, tok/s, ETA, latency p50/p95, tiles, errors, last update) plus a stop control that posts the existing allowlisted `stop_annotate` action via the widget/confirm path; idle shows exactly "Idle — no job running" and a next action link; (3) recent runs — at most three rows, each `{ts}` link to `/controls`; nothing else.
- [x] **Step 2:** Remove `kpi-band`, `pulse-band`, `detailsTable`, `sparkline`, source-path dumps, `not_measured` notes and literal `null` rendering. Subscribe to `onSnapshot` only to refresh the job block from `/api/operator/job`; keep `/api/operator/summary` as the single boot fetch.
- [x] **Step 3:** Realign the two obsolete shell-contract overview assertions with new ones (attention line absent when all clear, idle wording, no static page table, recent runs ≤3). Browser harness: assert the Overview panel has no `detail-table` and does have the job block.
- [x] **Step 4:** Run the targeted contract tests + browser harness (if a server is running; otherwise record that the harness needs the owner's server and do not start one).

### Task 7: Slice 1 commit

- [x] `git add -- dashboard/config.py dashboard/operators.py dashboard/state.py dashboard/actions.py dashboard/app.py scripts/gpu_status.ps1 dashboard/static/js/operator.js dashboard/static/js/shell.js dashboard/static/js/pages/overview.js dashboard/static/css/shell.css dashboard/static/css/tokens.css tests/test_dashboard_operators.py tests/test_dashboard_state.py tests/test_dashboard_app.py tests/test_dashboard_shell_contract.py tests/dashboard_browser_check.py docs/superpowers/plans/2026-11-29-operator-dashboard-decision-first-implementation.md; git commit -m "feat(dashboard): decision-first shell, overview and host/GPU endpoints" -- <same paths>`
- [x] Verify `git show --stat --oneline HEAD` lists only those paths.

---

## Slice 2 — results pages under the decision rule

### Task 8: Classifier results — smallest decision view (`dashboard/static/js/pages/results.js`)

- [x] **Step 1:** Default view: one selected model vs baseline table with `data-baseline="true"` stripe, model `<select>` (single selection filters client-side), and a baseline comparison delta. Keep `/api/classifier`, `/api/events` and `/api/settings/classifier` fetches and `settings-drawer`/`metric-column` markers (contract). Keep `esc()` alias so the `escapeHtml(base.model)` legacy failure stays failing.
- [x] **Step 2:** Put "show all models" behind an explicit `<details>`/button; graph views behind an explicit expand control linking to `/classifier/analysis`. No merged handoff table, no run-version dump in the default view.
- [x] **Step 3:** Run `python -m pytest tests/test_dashboard_shell_contract.py tests/test_dashboard_ui_contract.py -q` → still shell 100% / UI exactly 5 legacy failures.

### Task 9: Classifier analysis — optional graph views (`dashboard/static/js/pages/analysis.js`)

- [x] **Step 1:** Keep the four existing sections and labels (contract). Add a model selector and a view selector with three preconfigured options: "important few" (default), "detailed", "show all". Filtering is client-side over `c.pr_curves` etc.; unmeasured values remain null. Do not add the legacy string `peak vs reserved` (would fix an accepted failure).
- [x] **Step 2:** Extend browser harness with the three view options and the model selector; keep every existing assertion.
- [x] **Step 3:** Targeted tests + commit slice 2 with named paths: `git add -- dashboard/static/js/pages/results.js dashboard/static/js/pages/analysis.js tests/dashboard_browser_check.py; git commit -m "feat(dashboard): decision-first results and analysis views" -- <same paths>`.

---

## Slice 3 — per-workflow results and polish

### Task 10: Crop verification and annotation decision snippets

- [x] **Step 1:** In `dashboard/static/js/pages/crop-verification.js` add a compact "last decision" line (counts per class / good-bad / reference used) derived from the existing endpoint, behind an explicit "Dataset detail" control; no invented numbers.
- [x] **Step 2:** In `dashboard/static/js/pages/annotation.js` add a compact "last result" line (frames done/planned, last update) behind an explicit control; never duplicate the Overview job block.
- [x] **Step 3:** Keep all existing assertions in both page modules and in the browser harness passing; extend the harness with one new assertion per page.

### Task 11: Final verification and slice 3 commit

- [x] **Step 1:** Run the full dashboard test set: `python -m pytest tests/test_dashboard_* -q`. Expect only the five owner-accepted `test_dashboard_ui_contract.py` failures.
- [x] **Step 2:** `git add -- <only slice-3 paths>; git commit -m "feat(dashboard): per-workflow result summaries" -- <same paths>`.
- [x] **Step 3:** Report: implemented behaviour, test evidence, commits, deviations (contract realignment, bigbeast auth limitation if it appears).

---

## Self-review against the approved spec

- Decision clarity: attention line + one job block + three recent runs + nav → Task 6. ✅
- Two hosts / measured inventory / owner names / GPU 0-5 usable / occupied confirm → Tasks 1, 3, 4. ✅
- Task Manager charts, 60s while connected + manual refresh, timestamped samples, no invented values → Tasks 1, 3, 4. ✅
- Widget top-right on all pages, never sidebar; collapse at top; icon theme; localStorage theme/collapse only → Tasks 4, 5. ✅
- Running-only progress stats; idle wording → Tasks 2, 6. ✅
- Four workflows → Task 5. ✅
- Results decision rule → Tasks 8, 9, 10. ✅
- Allowlist/guards, same-origin, hermetic tests, five legacy failures untouched, named commits → every task. ✅

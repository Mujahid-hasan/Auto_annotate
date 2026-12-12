# Dashboard live progress: the running job's bar, status and facts

Owner feedback (2026-12-12), relayed by the classifier-comparison lead: on the
dashboard the owner could **not see any progress bar or the status of the
current job**. This document is the rationale first, the evidence later -
every element below is answered by real recorded data or says "not recorded".

## The user question

**"What is running right now, how far along is it, and how long until it is
done?"**

The Progress page could already draw a bar for the *annotation* log - but the
bar sat at the bottom of the page inside the chart grid, and the only
concurrency statement was `No run is active now`, because the actually running
job (the excavator classifier comparison) lives in a **different checkout**:
`G:\Project\Insite\Auto_annotate-worktrees\classifier-comparison\reports\model_comparison\excavator\real-run\...`.
The dashboard read exactly one flat file per class:
`<root>/<class>/progress.json`.

Measured before this round (real state, `http://127.0.0.1:8124`):

| What the owner asked for | Before |
|---|---|
| A visible progress bar for the current job | 1 bar exists (`overall`, annotation log) but it is the last chart on the page, below facts and selector |
| Status of the current job | `No run is active now` - the running classifier job is not discovered |
| Current model / task | not shown anywhere |
| Elapsed time / ETA | only as text in the classifier facts, no ETA (the file records no numeric one) |
| Done / total | as text (`307 of 680 frames`) for annotation; epochs text for classifier; no bar |
| Every concurrent run | 2 identified entries (annotation + the one flat classifier file) |
| GPU count / VRAM / RAM | annotation entry only, from `gpu_history.jsonl`; the run's own `hardware.jsonl` was unread |
| Staleness | a banner for the annotation log only; a classifier entry read "Running" from a 15-day-old file with no age on its status |

## Element ledger

Every element states the user question it answers, why it exists, and what it
replaces or removes.

| # | Element | Add / change | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| A | **Now running** hero at the top of Progress: status badge, progress bar, done/total, model/task, elapsed, ETA, last-update age | add | "What is running right now and how far along is it?" | The answer must be the first thing on the page, not the last chart; the bar is the fastest read of "how far" | The bar buried in the chart grid; `No run is active now` as the only headline |
| B | **Multi-root discovery**: configured roots (`DASHBOARD_RUNS_ROOT`, pathsep-separated) and, by default, this checkout's `reports/model_comparison` plus sibling worktrees' comparison roots | change | "Is the running job visible at all?" | The active out-dir lives in the classifier-comparison worktree; a single-root flat glob cannot see it. Read-only: the dashboard never writes there | `<root>/*/progress.json` only |
| C | **Run-attempt model**: every `progress.json`, `hardware.jsonl`, `sampler.pid` and `release_proof.json` under a root is one attempt; duplicates by `run_id` merge; an attempt with `sampler.pid` and no release proof is *in flight* | add | "Which one is running now?" | The harness fetches artifacts at the end; the active attempt is only provable from its pid/release files, so the page must not invent progress for it | One entry per class folder, always the first sorted file |
| D | **Progress math**: done/total from seeds x epochs (epoch steps), percent, elapsed, ETA from the measured rate, throughput from the recorded image rate or steps/hour | add | "How far, how fast, how long left?" | The numbers exist in `progress.json` (`seeds_completed`, `seeds_total`, `current_epoch`, `epochs_total`, `started_at`, `updated_at`); ETA is only computed when rate and remaining work are both real | Text-only epoch line; no ETA at all |
| E | **Hardware facts from the run's own `hardware.jsonl`**: GPU count, cards in use, VRAM used/total, RAM used/total, max util/temp, sample age - normalised into the existing `hardware_summary` | change | "How many GPUs, how much memory?" | The file really carries `gpus[].mem_used_mib/mem_total_mib` and `ram_used_mib/ram_total_mib`; the earlier round could only say RAM was not recorded because it read `gpu_history.jsonl` | "RAM used - not recorded" when the run records it |
| F | **Per-entry bars + status in the run list**, and the concurrency sentence counts in-flight attempts | change | "Which of these is active, and how far is each?" | Several attempts can exist at once (r7, r8, r10 in one out-dir); each keeps its own state, never merged | Text-only `N of M epochs`; `No run is active now` when one is |
| G | **Honest degradation**: a malformed or half-written file is a `failed` entry with a reason, never a crash; every missing field is `not recorded` with the source that lacks it | change | "Why is this empty?" | The writer may be mid-write; an empty bar must not read as 0% | A page error / a silent zero |
| H | **Unit, API, UI-contract and real-browser tests** | add | all | Parsing, ETA, staleness and merge are pure and fully unit-tested; the JS only maps payload to DOM | Untested wiring |

## What "running now" means (the state rule)

Derived only from recorded files, newest first:

1. **In flight** - a run directory has `sampler.pid` and no `release_proof.json`.
   The harness unlinks the pid file and writes the release proof when it stops,
   so this is the recorded sign of an active attempt. Its progress file may not
   exist yet: the artifacts are fetched at the end, so the page says
   "progress not published yet" instead of drawing a fake percentage.
2. **Running** - `progress.json` says `status: running` and its last update is
   inside the dashboard's stall threshold (`config.STALL_SECONDS`).
3. **Stalled** - `status: running` but the last update is older than that
   threshold (or the file says so): the bar keeps the last recorded value,
   clearly marked stale.
4. **Complete / Failed** - the file's own status.
5. **Released** - a release proof without a status: the attempt ended, its
   result file is not here.
6. **Unknown** - nothing recorded; never presented as live.

## Data really found in the checkout (measured 2026-12-12 22:20 +06:00)

| Path (under `...\classifier-comparison\reports\model_comparison\excavator`) | What | Last write |
|---|---|---|
| `real-run\excavator\progress.json` + `hardware.jsonl` | the r8 run's fetched artifacts (`status: complete`, 8/8 epochs, 3/3 seeds, 6 GPUs + RAM per sample) | 12 Dec 02:28 / 02:33 |
| `real-run\excavator\runs\excavator-20261212-gate-v1-muja-g2-r8\...` | the same files archived per run | 12 Dec 02:33 |
| `real-run\excavator\runs\excavator-20261211-gate-v1-muja-g2-r7\...` | the r7 run's progress + hardware | 11 Dec 20:45 |
| `real-run\excavator\runs\excavator-20261212-gate-v1-muja-g2-r10\sampler.pid` | the **active** attempt (remote + transport pids; no progress fetched yet, no release proof) | 12 Dec 14:22 |
| `real-run\excavator\runs\...-r9\release_proof.json` | r9 ended (failed scoring, exit 2) without progress artifacts | 12 Dec 14:13 |
| `progress.json` (flat, this checkout) | the 27 Nov run, complete | 5 Dec 13:35 |

The active r10 process (`remote_run.py`, started 14:17) is alive on this
machine; the harness publishes `progress.json` / `hardware.jsonl` only when it
fetches artifacts, so no live percentage exists for it yet. The page shows the
in-flight attempt, the last recorded progress (clearly stale), and no invented
number.

## Implementation map

| Layer | File |
|---|---|
| Roots + discovery + defensive readers | `dashboard/config.py`, `dashboard/classifier.py` |
| Pure progress math, state, ETA, hardware normalisation, view | `dashboard/progress.py` |
| Route | `dashboard/app.py` (`/api/progress/runs`) |
| Renderer (thin) | `dashboard/static/js/pages/progress.js` |
| Styles | `dashboard/static/css/shell.css` |
| Tests | `tests/dashboard/test_progress.py`, `tests/test_dashboard_classifier.py`, `tests/test_dashboard_app.py`, `tests/test_dashboard_shell_contract.py`, `tests/dashboard_progress_live_check.py` |

## Evidence

### Files touched

New:

- `tests/dashboard_progress_live_check.py` - the Playwright evidence check: both
  viewports, the Now-running block, the active/recorded/annotation entries, and a
  controlled concurrent state (a fresh run with a 50% bar, an in-flight run with
  no published percentage, and a malformed progress file).
- `docs/dashboard-live-progress.md` - this rationale and evidence.
- `reports/figures/dashboard-live-progress/{before,after}/` - screenshots and
  measurements. `after-dark/` was verified (contrast 7.58) but is not committed,
  following slices 3-7.

Modified:

- `dashboard/config.py` - `classifier_results_roots()`: `DASHBOARD_RUNS_ROOT`
  (pathsep list) or this checkout plus sibling worktrees' comparison roots.
- `dashboard/classifier.py` - recursive run discovery (`run_attempts`), merge by
  `run_id`, normalisation of `hardware.jsonl` samples, defensive readers; the
  old `all_progress` is now a compatibility wrapper.
- `dashboard/progress.py` - the pure live-progress rules: state, epoch-step
  bar, elapsed, ETA, throughput, hardware facts, the hero (`live_now`), entries
  and the capped run list.
- `dashboard/app.py` - `/api/progress/runs` passes every discovered attempt.
- `dashboard/static/js/pages/progress.js` - renders the Now-running block, the
  bars and the per-entry state; formats nothing; refreshes the run view every
  15 s while visible.
- `dashboard/static/css/shell.css` - layout for the Now-running cards and the
  bars only.
- `dashboard/README.md` - the endpoint's new discovery and hardware facts.
- `tests/dashboard/test_progress.py` - state, bar, ETA, elapsed, throughput,
  hardware facts, multi-run entry ids, hero fallback.
- `tests/test_dashboard_classifier.py` - nested-layout discovery, merge by
  `run_id`, in-flight attempt, half-written file, multiple roots, hardware schema.
- `tests/test_dashboard_config.py` - roots: default, worktrees, env override.
- `tests/test_dashboard_app.py` - `/api/progress/runs` carries the `now` block,
  a half-written file is a 200 with an Unknown entry, the run selector's
  hermetic fixture now patches the discovery reader.
- `tests/test_dashboard_shell_contract.py` - the live section prints the server
  view and does no arithmetic.

Deliberately untouched: `dashboard/single_runs.py`, `dashboard/single_api.py`,
`dashboard/experiment_pages/single.html`, `dashboard/static/js/pages/single.js`,
`dashboard/static/css/single.css` (another lead owns them); `scripts/annotation/`
and every pipeline writer; the classifier-comparison worktree (read-only);
`:8123` (it was never running and was never touched).

### Test output (verbatim)

```
python -m pytest tests -k dashboard -q
1162 passed, 1 skipped, 1254 deselected, 1 warning in 16.82s

python -m pytest tests/dashboard -q
690 passed, 1 skipped, 1 warning in 12.96s

python -m pytest tests -q
2413 passed, 4 skipped, 2 warnings in 160.50s (0:02:40)
```

### Real-browser check (verbatim, light theme)

```
python tests/dashboard_progress_live_check.py --label after --expect-live-progress --base http://127.0.0.1:8124
[after/desktop] real overflow=False w=1905/1905 h=1980 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/desktop/real] hero OK: '1 RUN IS RUNNING NOW', statuses ['RUNNING'], bars [('true', None)]
[after/desktop/real] runs OK: 14 listed, 5 with bars, summary 'Runs this dashboard can see · 1 run is active now'
[after/desktop/real/recorded] recorded run OK: 100% bar, GPU/VRAM/RAM/throughput facts real
[after/desktop/real/active] active run OK: indeterminate bar, elapsed, named missing facts
[after/desktop/real/annotation] annotation OK: 45% bar, stale banner unmistakable
[after/narrow] real overflow=False w=760/760 h=3447 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/narrow/real] hero OK: '1 RUN IS RUNNING NOW', statuses ['RUNNING'], bars [('true', None)]
[after/narrow/real] runs OK: 14 listed, 5 with bars, summary 'Runs this dashboard can see · 1 run is active now'
[after/narrow/real/recorded] recorded run OK: 100% bar, GPU/VRAM/RAM/throughput facts real
[after/narrow/real/active] active run OK: indeterminate bar, elapsed, named missing facts
[after/narrow/real/annotation] annotation OK: 45% bar, stale banner unmistakable
[after/controlled] controlled OK: 2 active runs, 50% determinate + indeterminate, malformed file -> Unknown with its reason
wrote reports\figures\dashboard-live-progress\after\after-measurements.json
```

The same check with `--theme dark --label after-dark` passed every assertion
with the same minimum contrast (7.58).

### Before / after measurements (real state, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Page height | 1,732 | **1,980** | 3,162 | **3,447** |
| Now-running hero cards | 0 | **1** (active r10) | 0 | **1** |
| Identified runs in the selector | 2 | **14** | 2 | **14** |
| Runs with their own progress bar | 0 | **5** | 0 | **5** |
| Run is active now | no | **yes** (`1 run is active now`) | no | **yes** |
| Minimum key-text contrast | - | **7.58** | - | **7.58** |

The page grows because it now carries the hero, the bars and every discovered
attempt - height is not the goal; there is no horizontal overflow at either
width.

### Screenshots

- Before (old build on :8124): `reports/figures/dashboard-live-progress/before/before-progress-{desktop,narrow}.png`
  and `before-measurements.json`.
- After: `reports/figures/dashboard-live-progress/after/after-progress-{desktop,narrow}.png`
  (full page), `after-progress-desktop-top.png` (the first viewport, where the
  hero sits), `after-state-concurrent-desktop.png` (the controlled state) and
  `after-measurements.json`.
- Dark verification (not committed): `reports/figures/dashboard-live-progress/after-dark/`.

### Key measurements from the live data

| What | Value |
|---|---|
| Active attempt | `excavator-20261212-gate-v1-muja-g2-r10`, discovered from `real-run/excavator/runs/...`, sampler recorded, no release proof |
| Its progress | not published yet: indeterminate bar, elapsed since sampler start, no ETA |
| Last fetched run | r8: `24 of 24 epoch steps` (100%), `278 img/s (recorded)`, `3 of 6 cards in use`, `4.5 GiB of 120.0 GiB` VRAM, `21.8 GB of 184.3 GB` RAM |
| Annotation log | `307 of 680 frames` (45%), stalled, banner `STALE` |
| Runs listed | 14 entries (13 attempts + annotation), 5 with bars, 1 active |
| `/api/progress/runs` response time | ~110 ms including discovery of both roots |

### Decisions and risks

- **The active r10 has no progress.json yet.** The harness fetches
  `progress.json` / `hardware.jsonl` when it archives the run, so during the run
  only `sampler.pid` exists. The page therefore shows the attempt as in flight
  with an indeterminate bar and elapsed time, and keeps the last fetched run
  visible with its age - no percentage is invented. If the harness starts
  syncing progress mid-run, the same view renders it without a code change.
- **Hardware facts now come from the run's own `hardware.jsonl`.** It records
  `mem_used_mib` / `mem_total_mib` and `ram_used_mib` / `ram_total_mib`, so RAM
  is finally a real value for classifier runs. The annotation log still records
  no RAM or timestamps, so its facts stay honest reasons.
- **Roots cover sibling worktrees by default.** The active job lives in the
  classifier-comparison worktree; discovery is read-only there.
  `DASHBOARD_RUNS_ROOT` overrides the list explicitly.
- **The full 12-route browser sweep was not green.** It failed on the Compute
  page because `gpu_history.jsonl` has exactly 1 sample in the last 24 h, so no
  chart SVG can be drawn (a pre-existing data condition, no JS error on the
  page). The Progress check - the page this round changes - passed at both
  viewports in both themes.
- **No SSH was used.** GPU state for the run comes from its recorded
  `hardware.jsonl`; the global GPU strip keeps using the HTTP agent.

### Acceptance checklist

- [x] A clear live progress bar + status for the running job: the Now-running
      hero carries the RUNNING badge, a bar, model/task, elapsed time, ETA where
      computable, and done/total (`24 of 24 epoch steps`, `307 of 680 frames`;
      controlled `12 of 24` -> 50%).
- [x] The currently running comparison job is visible: the r10 attempt is
      discovered in the classifier-comparison worktree's out-dir, listed first,
      counted as active, and its state (in flight, progress not published) is
      stated instead of guessed.
- [x] Latest build on the free port: the :8124 instance was restarted on the
      new code and answers `{"ok":true}`; :8123 was never touched.
- [x] Richer Progress tab: GPU count and occupancy, VRAM, RAM, epoch,
      throughput and unmistakable staleness; anything unrecorded says why.
- [x] Accuracy/F1 metrics: already landed in `38068b7`; checked against
      `dashboard/results.py` (13 metrics including accuracy from the pooled
      confusion counts and F1) - nothing was missing, so nothing was redone.
- [x] Proper run names: every entry is named by `runs.run_name_for`
      (`Classifier comparison run · excavator · 12 Dec 2026`), with the run id in
      the source line.
- [x] Multiple concurrent runs: every attempt is listed per out-dir with its own
      state, bar and facts; the controlled check proves two active runs at once,
      one determinate and one indeterminate.
- [x] A malformed or half-written progress file degrades to an Unknown entry
      with its reason - never a crash or a zero (API and browser tests).
- [x] Pure parsing/formatting/ETA/staleness logic in Python is fully
      unit-tested; the renderer formats nothing.
- [x] Both required pytest gates green (1162 passed / 690 passed), and the
      full suite green (see below).
- [x] Browser DOM assertions at 1905x945 and 760x900: no horizontal overflow,
      zero banned strings, contrast >= 4.5:1 (7.58 minimum) in both themes.

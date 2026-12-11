# Owner feedback round 1 (2026-12-11) - Progress, Classifier Results, run naming, concurrent runs, failed-model tag

Relayed owner request list (items 2-6; item 1, bringing a fresh build up on
port 8124, was already done). Branch `feat/whole-frame-auto-annotation`.
Scope: the Progress page, the Classifier Results page, run naming on the Runs
page, and the shared run selector - plus what they strictly need. The shell,
tokens and every other page are not restyled.

## The owner's words, mapped to what this round changes

| # | Owner request | What was measured on the running build | What this round does |
|---|---|---|---|
| 2 | Progress must show elapsed runtime, GPUs in use, VRAM, RAM, estimated finish, epoch/throughput - and staleness must be unmistakable, not one line | The page shows the KPI strip and one provenance sentence: `Updated 23 d ago · 307 frames read · ... · No per-frame timestamps, so throughput and ETA are unavailable`. Nothing distinguishes it from a live page. `progress.json` (classifier) carries epochs, seeds, start/update times; `gpu_history.jsonl` carries GPU memory/util samples; the annotation log has no timestamps and no RAM | A full-width **stale banner** and an **operational facts table** (every requested fact either a real value or an explicit "not recorded" with the reason) |
| 3 | Classifier Results needs accuracy, F1 and the other important metrics per model | The ranking prints only AP and the delta vs baseline; the rows already carry F1, ROC AUC, balanced accuracy, precision, recall, specificity, Brier, ECE, MCC, latency, throughput, peak VRAM and confusion counts | A server-built **metrics table** per ranked model (mean over seeds), each column explained |
| 4 | Runs need proper names ("classifier comparison run v1.1") derived from real fields, documented and unit-tested, never an invented version | Runs list rows say only `Annotation` / `Started annotation`; the ID carries the date but no name | A deterministic **run name** rule shared by the Runs page and the run selector; a version is appended only when the data records one (this checkout records none) |
| 5 | Can several runs at once be handled? A run selector with per-run progress and metrics, honest if the backend tracks one | The dashboard tracks one annotation job (runner lock + one live progress log); the classifier harness writes its own `progress.json`; the audit log has no run events today | A **run selector** listing every run the dashboard can identify, each with its own progress, metrics and facts; the concurrency statement is derived, not claimed |
| 6 | Keep the failed-model tag with reasons, and a regression test | `rank_models` silently skips a row without a numeric AP; nothing keeps a gate-failed model visible | **Gate-failed rows stay listed**, tagged Failed with their recorded reasons, never ranked; a regression test locks it |

## The design rule

A page answers the user's next question, and every number says where it came
from. This round adds three rules to that one:

1. **A missing fact is a sentence, not a blank.** Every requested fact renders
   as a value or as `not recorded` plus the reason it cannot be known from the
   data. No `null`, no `0` as a stand-in, no guess.
2. **Freshness is a state, not a phrase.** Old data gets a banner that names the
   age and says the values below are the last recorded ones - it cannot be read
   as live progress.
3. **Concurrency is reported from what is really tracked.** One annotation job
   at a time (the runner lock), plus whatever independent progress files exist.
   The selector says which is which instead of drawing parallel bars it cannot
   back.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Stale / live banner on Progress (`data-state`, badge word, age headline, absolute time, "these are the last recorded values") | add | "Is this page live or is it old?" | One provenance sentence that read like live progress (`Updated 23 d ago ...`) |
| B | Operational facts table for the selected run: elapsed runtime, estimated finish, throughput, epoch, GPUs in use, VRAM used, RAM used, hardware sample age | add | "How is the run doing right now?" | Nothing: the KPI strip counted frames/tokens/errors/tiles only |
| C | Hardware facts from the stored GPU samples (latest sample per host, last sample with GPU rows, occupancy by the backend's own rule, VRAM in GiB) | add | "How many GPUs are in use, and how much memory?" | Nothing: GPU telemetry had no place on Progress |
| D | Explicit `not recorded` entries with one reason each | add | "Why is this number missing?" | Silent omission that a reader fills with zero |
| E | Provenance line reduced to what was read (frames, latest frame) | change | "What did it read?" | The freshness claim, now the banner |
| F | Run selector: every identifiable run with its own status, progress, metrics and facts; selection in the URL (`?run=`) | add | "Which run am I looking at, and are several running?" | The page's implicit assumption that there is exactly one run |
| G | Concurrency statement derived from the real sources (one annotation job tracked; independent classifier progress files; overlapping audit runs) | add | "Can it handle several runs at once?" | Nothing - the question had no answer |
| H | Classifier Results metrics table: F1, balanced accuracy, ROC AUC, precision, recall, specificity, accuracy (from confusion counts), Brier, ECE, MCC, latency p50, throughput, peak VRAM | add | "Which model is best, and on what?" | The AP-only row |
| I | Metric column help (`title` + a short note) | add | "What does ECE mean?" | The jargon footnote |
| J | Deterministic run names (`<Workflow> run · <date>`, `· v<version>` only when recorded) | add | "What is this run called?" | Generic `Annotation` + action label |
| K | Gate-failed model section: kept, tagged Failed, reasons from the row's gate verdict, never ranked | add | "Why is this model not in the ranking?" | Silent skipping of rows without a numeric AP |
| L | Regression + unit tests for naming, selection, aggregation, failed-model retention | add | all | Untested rules |

## Item 2 - Progress: real facts and unmistakable staleness

### Data that really exists (and where)

| Source | Fields found | Used for |
|---|---|---|
| Live annotation log `reports/annotation/telehandler/raw_propose_full.jsonl` (307 rows, last write 2026-11-17) | per-frame `prompt_tokens`, `n_slices`, `tile_status`, `n_bad_status`, `bad_replies`; **no `ts`, no latency, no start time, no RAM** | frames, tokens, errors, quarantine, tiles - the existing KPI strip |
| Classifier `reports/model_comparison/excavator/progress.json` | `started_at`, `updated_at`, `current_epoch`, `epochs_total`, `seeds_completed`, `seeds_total`, `status`, `eta` (text `not estimated in stub mode`), `current_metrics` (AP, F1, ... peak VRAM), `cuda_cudnn_versions.device_index/gpu` | epoch, elapsed, throughput, VRAM for the classifier run entry |
| GPU sample log `dashboard/gpu_history.jsonl` (720 rows) | `ts`, `host`, `gpus[].used_mib/total_mib/util_pct/temp_c/power_w`, or `error` with no rows | GPU count in use, VRAM used, sample age |
| Experiment `reports/experiments/*/stats.jsonl` | `ram_used_mb`, `ram_total_mb`, `cpu_pct`, `gpu`, `eta_s`, `elapsed_s` | **not** wired into Progress: they belong to separate experiment runs (their own dashboard), and mixing another run's RAM into this page would mislabel it |

`hardware.jsonl` does not exist in this checkout (searched the repo and
`G:\Project\Insite`); the dashboard's hardware sample log is
`gpu_history.jsonl` (GPU only). The facts builder accepts RAM/CPU fields when a
sample carries them, so a future hardware sample with RAM is surfaced, but
nothing is invented today - RAM is honestly `not recorded`.

### Element A - the stale banner

- **Why:** the owner could not tell live progress from 23-day-old data. A single
  muted line failed that question; freshness is the state of the whole page, so
  it gets a full-width banner with a badge word, the age as the headline, the
  absolute UTC time, and one sentence: the values below are the last recorded
  ones.
- **Rule:** `stale` when the last write is older than the backend's own stall
  threshold (`config.STALL_SECONDS`, the same 10 min rule `active_job` uses);
  `live` when it is inside it; `unknown` when no timestamp was recorded. The
  banner never says "live" when the age is unknown.
- **What it replaces:** the `Updated ...` fragment of the provenance line.

### Element B-D - the facts table

- One row per requested fact, in the owner's order: **Elapsed runtime,
  Estimated finish, Throughput, Epoch, GPUs in use, VRAM used, RAM used**, then
  the hardware sample age.
- Each row is `{key, value}` or `{key, reason}` - never both empty. The reasons
  name the source that lacks the fact (e.g. "the annotation log records no
  start time or per-frame timestamps").
- GPU facts come from the latest sample per host and the latest sample that has
  GPU rows (the newest sample can be a failed probe with zero rows - then the
  last real one is shown with its own age). Occupancy is
  `operators.is_occupied`, the same rule the GPU selection guard uses.
- VRAM is MiB below one GiB and GiB above it (`2 MiB of 48.0 GiB used`), never
  `0.0 GiB` for a real 2 MiB.
- Epoch is `not applicable` for the annotation run (it is not epoch-based) and
  a real `8 of 8` for the classifier run - not "not recorded", which would be a
  lie for a run that has no epochs.

## Item 3 - Classifier Results: the other metrics

- **Why:** the page ranks by AP and then says nothing else about the model,
  even though every row already records F1, ROC AUC, balanced accuracy,
  precision, recall, specificity, Brier, ECE, MCC, latency, throughput, peak
  VRAM and confusion counts.
- **What is shown:** one table, one row per ranked primary model in ranking
  order, one column per metric (mean over the seeds that recorded it). A metric
  no seed recorded is absent from that row, never 0.
- **Accuracy** is not a stored field: it is computed from the row's pooled
  confusion counts (`(TP+TN)/total`), labelled as such. That is aggregation of
  real fields, not invention.
- **What stays:** the AP ranking, the baseline pin/highlight, the delta with
  better/worse, the AP sentence and the filter. The metric sentence gains one
  sentence naming the new table and its caveat (mean over seeds; lower is
  better for Brier/ECE).

## Item 4 - Run names

- **Rule (documented in `dashboard/runs.py` and unit-tested):**
  `<Workflow> run · <date>` where the date is the run's start date (UTC) when
  recorded, else the last recorded event date with the word `last data`.
  A version is appended only when an event records one: `· v<version>` from
  `version`, `run_version` or an argv `--version` value. Nothing else is a
  version - a `schema_version` is a file format, not a run version, and is
  never printed as one.
- **Why:** a run must be referable by a human name, and the ID alone
  (`AN-2026-12-10-3f2a`) is an identifier, not a name. The owner's example
  `classifier comparison run v1.1` is only reproducible if the data records
  `v1.1`; this checkout records no version anywhere, so names are
  version-less - never a made-up `v1.1`.
- **Where:** the Runs list's Workflow cell, the run report header, and every
  entry of the Progress run selector.

## Item 5 - Concurrent runs

- **What the backend really tracks:** one annotation job. `active_job` derives
  "running" from the runner lock plus one live progress log
  (`config.LIVE_PROGRESS_PATH`); there is no queue and no second runner. The
  classifier harness is a separate writer with one `progress.json` per class
  folder, which the dashboard already reads (`classifier.load_progress`, and
  `any_progress_running` iterates *every* class precisely because more than one
  can exist).
- **So the selector lists, honestly:**
  1. the live annotation run (always, from the progress snapshot);
  2. every classifier comparison run with a `progress.json` (one per class),
     read via a new `classifier.all_progress()`;
  3. audit-log runs that overlap another run's window (from `runs.build_runs`),
     capped and counted - today the audit log has no run events, so this list
     is empty and the view says so.
- **Each entry** carries its own name, source, status word, progress (frames or
  epoch/seeds), at most a handful of metrics and its facts. Nothing is shared
  between entries.
- **The concurrency sentence** is computed: `N runs identified · M active now`
  with a note that the dashboard tracks one annotation job at a time (runner
  lock) and that classifier runs are read from their own progress files. With
  the real data (annotation stalled 23 d, classifier complete) it says no run
  is active - it does not fake two running bars.
- **Selection** is Python: `select_run(entries, requested)` marks exactly one
  selected entry, falls back to the first when the id is unknown, and is
  unit-tested. The URL keeps `?run=<id>` so a view can be shared.

## Item 6 - the failed-model tag

- **Why:** the comparison harness's documented schema v2 gives every row a
  `gate` verdict; rows that fail are excluded from the ranking by design but
  must stay visible with their reasons. Today the dashboard silently skips a
  row without a numeric AP, so a failed model would just disappear.
- **What:** `rank_models` splits rows into ranked and gate-failed
  (`gate.passed is False`); the page lists the failed ones in their own section
  with a `Failed` tag and every recorded failure string. A gate-failed row is
  never ranked and never shown as 0. If the verdict carries no failure strings,
  the row says the gate failed without a recorded reason - never blank.
- **Regression:** unit tests that a gate-failed row remains listed with its
  reasons while absent from the ranking, and that a results payload with such a
  row still renders the section. The real results file is schema v1 (no gate),
  so the section is empty on the live page today; the handling is proven by
  the tests and the controlled browser state.

## Tests planned

- **Unit** (`tests/dashboard/test_progress.py`, `test_results.py`,
  `test_runs.py`, `test_classifier.py`): freshness states; every fact value and
  every `not recorded` reason; hardware aggregation (latest vs last successful,
  occupancy, VRAM units); run entries from each source; concurrency counting;
  `select_run`; metric means/accuracy/omissions; gate-failed retention; run
  name stability and version rule.
- **API contract** (`tests/test_dashboard_app.py`): `/api/progress` keeps its
  keys and carries `freshness`; `/api/progress/runs` returns the facts and the
  selector with the selection; `/api/classifier/ranking` carries the metric
  table and the failed list; `/api/runs` rows carry names; no banned strings.
- **UI contract** (`tests/test_dashboard_shell_contract.py`): the Progress
  renderer prints the banner/facts/selector from the server view and formats
  nothing; the Results renderer prints the metric table and the failed section.
- **Real browser** (`tests/dashboard_owner_feedback_check.py`): both viewports,
  DOM assertions for the stale banner, the real facts and the `not recorded`
  reasons, the classifier metric table, named runs, the selector switching
  runs, and the failed-model tag (controlled state), plus overflow, contrast,
  banned strings and the 12-route x 2-theme sweep.

## Evidence

### Files touched in this round

New:

- `tests/dashboard_owner_feedback_check.py` - the Playwright evidence check for the
  three pages (real data at both viewports, contrast, overflow, banned strings,
  the stale banner, the seven facts, run switching, the metric table, and the
  controlled gate-failed / named-run states).
- `docs/dashboard-owner-feedback-1.md` - this rationale and evidence.
- `reports/figures/dashboard-owner-feedback/{before,after}/` - screenshots and
  measurements (`after-dark/` was verified but is not committed, following
  slices 3-7).

Modified:

- `dashboard/progress.py` - the freshness banner (`freshness_view`), the
  hardware summary over stored GPU samples, the per-run facts (annotation and
  classifier), the run selector entries, the concurrency summary and
  `select_run`. All pure functions.
- `dashboard/classifier.py` - `all_progress()`: every class folder's
  `progress.json` (concurrent classifier runs are possible; the GPU guard
  already reads all of them).
- `dashboard/runs.py` - the run-name rule (`run_name_for` / `run_name` /
  `recorded_version`), printed by the list row and the report header.
- `dashboard/results.py` - the per-model metric means (`model_metrics`), the
  accuracy derived from confusion counts, the metric table, and the
  gate-failed section (`gate_failures` / `failed_models`); gate-failed rows are
  never ranked, in Results or Analysis.
- `dashboard/app.py` - `GET /api/progress/runs` (the selector and facts view).
- `dashboard/static/js/pages/progress.js` - renders the banner, the selected
  run's facts, the selector and the URL-addressable selection; formats nothing.
- `dashboard/static/js/pages/results.js` - renders the metric table and the
  gate-failed list; formats nothing.
- `dashboard/static/js/pages/runs.js` - prints the run name in the list and the
  report title.
- `dashboard/static/css/shell.css` - page layout for the new blocks only
  (banner, facts grid, selector, metric table, failed list). No shell/token
  restyle.
- `dashboard/README.md` - the new endpoint and the ranking additions documented.
- `tests/dashboard/test_progress.py` - freshness, hardware, facts, selector and
  concurrency unit tests (44 tests in the file).
- `tests/dashboard/test_results.py` - metric aggregation, accuracy, metric
  table, gate-failed retention regression (56 tests in the file).
- `tests/dashboard/test_runs.py` - the naming rule (stable, last-data fallback,
  version only when recorded, schema_version never a version).
- `tests/test_dashboard_classifier.py` - `all_progress` lists every class folder.
- `tests/test_dashboard_app.py` - `/api/progress/runs` contracts (entries,
  selection, fallback, concurrency note, zero banned strings) and run names on
  `/api/runs` and `/api/runs/{id}`.
- `tests/test_dashboard_results_endpoints.py` - the ranking carries the metric
  table and the gate-failed model with its reasons, not ranked.
- `tests/test_dashboard_shell_contract.py` - UI contracts for the new server
  views and the absence of formatting in the renderers.
- `tests/dashboard_browser_check.py` - two stale, runtime-dependent assertions
  made state-aware (the gold progress glyph now follows the saved `N / M done`,
  and Compute GPU rows are asserted equal to the measured card count instead of
  `>= 1`), plus a `--base` option so the read-only sweep can run against 8124.

Deliberately untouched: `dashboard/operators.py`,
`dashboard/static/js/pages/compute.js`, `dashboard/config.py`,
`scripts/gpu_agent*` (the GPU telemetry session owns them), `tokens.css`,
`shell.js`, every other page, `.env`. Runtime state (`dashboard/events.jsonl`,
`gpu_history.jsonl`, `operator_state.json`) is not committed.

### Method notes

- Baseline was captured on the fresh build at `http://127.0.0.1:8124` before any
  edit (`reports/figures/dashboard-owner-feedback/before/`); the page code served
  at that moment was branch HEAD `d74f1e3`.
- The 8124 instance was restarted so the new Python modules are loaded
  (static JS/CSS need no restart), including once more before the final browser
  pass. Its log after the restart is
  `C:\Users\Hasan\AppData\Local\Temp\opencode\uvicorn-8124-round1.{out,err}.log`;
  the older `uvicorn-8124.log` belongs to the instance that was replaced. The
  8123 instance was never touched.
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so every check falls back to
  `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`,
  exactly as `tests/dashboard_browser_check.py` already does.
- Controlled states are built by the real `dashboard/results.py` /
  `dashboard/runs.py` from fixtures and fulfilled in the browser only; the
  server and its files are untouched.

### The run-name rule (documented and unit-tested)

`dashboard/runs.py` builds `<Workflow> run · [subject ·] <date> · v<version>`:

- the date is the run's **start date** (UTC) when recorded, else its **last
  event date** prefixed with `last data`;
- a version is appended **only** when an event records one: a `version` /
  `run_version` field or an argv `--version <value>`;
- a `schema_version` is a file format, never a run version, and is never
  printed as one.

Real names on this checkout: `Annotation run · last data 17 Nov 2026` and
`Classifier comparison run · excavator · 27 Nov 2026`. No version exists in the
data, so no `v1.1` is printed - the owner's example would require the harness to
record that version first.

### Concurrency: what is really tracked

- **One annotation job at a time.** `active_job` derives running from the
  runner lock plus the one live progress log; there is no queue.
- **Classifier comparison runs are independent writers**, one `progress.json`
  per class folder; `any_progress_running` already reads all of them, and the
  new `classifier.all_progress()` exposes the same list to the selector.
- **Audit runs** are the Runs-page derivation; only running or time-overlapping
  ones enter the selector (today the audit log has no run events, so none do).
- The selector states the counts it computed (`No run is active now` with the
  real data) and the note that one annotation job is tracked at a time. With
  synthetic overlapping entries the unit test proves the overlap count.

### Before / after measurements (real state, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| Progress: `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Progress: page height | 1,338 | **1,732** | 2,444 | **3,010** |
| Progress: stale banner | 0 | **1 (`STALE - last data 23 d ago`)** | 0 | **1** |
| Progress: operational facts | 0 | **7** | 0 | **7** |
| Progress: facts with an explicit reason | 0 | **5** (elapsed, finish, throughput, epoch, RAM) | 0 | **5** |
| Progress: facts with a real value | 0 | **2** (GPUs in use, VRAM used) | 0 | **2** |
| Progress: identified runs in the selector | 0 | **2** (annotation, classifier comparison) | 0 | **2** |
| Progress: selected run's metric chips | 0 | **5** | 0 | **5** |
| Progress: banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0 / no / no / no | **0 / no / no / no** | 0 / no / no / no | **0 / no / no / no** |
| Classifier Results: metric table | 0 | **1 (14 columns, 39 rows)** | 0 | **1** |
| Classifier Results: extra metrics per model | 0 | **13** | 0 | **13** |
| Classifier Results: ranking rows | 47 | 47 (unchanged) | 47 | 47 |
| Classifier Results: page height | 3,517 | 3,574 | 4,144 | 4,202 |
| Classifier Results: failed-model tag (real data) | 0 | 0 (no gate verdict in the schema-v1 file) | 0 | 0 |
| Classifier Results: failed-model tag (controlled) | n/a | **1, with 2 reasons** | n/a | n/a |
| Runs: named runs (real data) | 0 | 0 (no runs in the audit log) | 0 | 0 |
| Runs: named runs (controlled) | n/a | **2 (`Inference run · 10 Dec 2026`)** | n/a | n/a |
| Runs: page height | 945 | 945 | 1,382 | 1,382 |
| Contrast minimum (key text) | - | **6.44** (progress/results), **6.93** (runs) | - | same |
| Contrast minimum, dark theme | - | **6.44 / 6.93** | - | same |

Reading the table: the Progress page grows because it now carries the stale
banner, seven facts and the run selector - height is not the goal, and there is
no horizontal overflow at either width in either theme. The Results page gains
the metrics table behind one disclosure (14 columns, 39 ranked rows) without
changing the ranking itself.

### Test output

```
python -m pytest tests -k dashboard -q
820 passed, 1 skipped, 1189 deselected, 1 warning in 14.71s

python -m pytest tests/dashboard -q
401 passed, 1 skipped, 1 warning in 12.59s

python -m pytest tests -q
2006 passed, 4 skipped, 2 warnings in 186.56s (0:03:06)
```

```
python tests/dashboard_owner_feedback_check.py --label after --expect-owner-feedback --base http://127.0.0.1:8124
[after/progress/desktop] real overflow=False w=1905/1905 h=1732 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/desktop] progress OK: stale banner, 7 facts, selector switches runs
[after/progress/narrow] real overflow=False w=760/760 h=3010 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/narrow] progress OK: stale banner, 7 facts, selector switches runs
[after/classifier-results/desktop] real overflow=False w=1905/1905 h=3574 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/desktop] results OK: metrics table open, 14 columns, baseline row pinned, sentence
[after/classifier-results/narrow] real overflow=False w=760/760 h=4202 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/narrow] results OK: metrics table open, 14 columns, baseline row pinned, sentence
[after/runs/desktop] real overflow=False w=1905/1905 h=945 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/runs/narrow] real overflow=False w=760/760 h=1382 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after] gate-failed tag OK: kept, tagged Failed, reasons kept, not ranked
[after] run naming OK: ['Inference run · 10 Dec 2026', 'Inference run · 10 Dec 2026']
wrote reports\figures\dashboard-owner-feedback\after\after-measurements.json
```

The same check with `--theme dark --label after-dark` passed every assertion
with contrast minimum 6.44 (progress/results) and 6.93 (runs).

```
python tests/dashboard_browser_check.py --routes-only --base http://127.0.0.1:8124
...
browser check OK: 12 routes x 2 themes
```

### Screenshots

- Before: `reports/figures/dashboard-owner-feedback/before/before-{progress,classifier-results,runs}-{desktop,narrow}.png`
  and `before-measurements.json`.
- After: `reports/figures/dashboard-owner-feedback/after/after-{progress,classifier-results,runs}-{desktop,narrow}.png`,
  the state shots `after-state-results-gate-failed-desktop.png` and
  `after-state-runs-named-desktop.png`, and `after-measurements.json`.
- Dark verification (not committed):
  `reports/figures/dashboard-owner-feedback/after-dark/`.

### Decisions made against the data (reported, not silently dropped)

- **`hardware.jsonl` does not exist in this checkout.** The hardware sample log
  here is `dashboard/gpu_history.jsonl` (720 GPU samples) plus the experiment
  runs' `stats.jsonl` (which do carry RAM/CPU but belong to other runs). The
  facts builder reads the GPU samples; RAM is `not recorded` with the reason.
  If a future sample carries `ram_used_mb` / `ram_total_mb`, it is surfaced
  (unit-tested) without any code change.
- **The annotation log records no start time and no per-frame timestamps**, so
  elapsed runtime, ETA and throughput are `not recorded` with that reason - the
  same limitation slices 3 and 5 already documented.
- **Epoch is `not applicable` for the annotation run** (it is not epoch-based)
  and real (`8 of 8`) for the classifier comparison run; it is never claimed as
  "not recorded" for a run that has no epochs.
- **The newest GPU sample is a failed probe with no GPU rows** (both hosts at
  check time). The facts show the last sample that really has GPU cards with
  its own age, and the summary says the newest sample had no rows - a failed
  probe never erases the last measurement and never becomes "0 GPUs".
- **The classifier progress file records no numeric ETA** (`eta` is a text
  "not estimated in stub mode"), so the estimated finish is `not recorded`; its
  elapsed time and seed rate are derived from the real `started_at` /
  `updated_at` timestamps.
- **The audit log has no run events**, so the Runs page is the teaching empty
  state and the selector has no audit entries; the concurrent-run overlap rule
  is proven by unit tests with seeded events, not by fabricated live runs.
- **The real results file is schema v1** - it has no per-row `gate` verdict, so
  the live Results page has no failed section. The schema-v2 handling is
  implemented from the harness plan's documented row contract
  (`gate: {passed, failures, version}`) and proven by unit, API and controlled
  browser tests; a gate-failed row is kept visible, tagged Failed with its
  reasons, and excluded from the ranking and the analysis.
- **No run version exists in the data**, so no name prints one. The rule appends
  `v<version>` the moment a real field carries it.

### Acceptance checklist

- [x] Progress shows a full-width stale banner (`STALE - last data 23 d ago` +
      absolute time + "not live progress"), not one line of text.
- [x] Progress facts cover every requested fact - elapsed, estimated finish,
      throughput, epoch, GPUs in use, VRAM, RAM - each a real value or an
      explicit reason; zero banned strings.
- [x] Hardware facts come from real stored GPU samples, with the sample age and
      the last sample that has GPU rows.
- [x] Classifier Results adds 13 real per-model metrics (F1, balanced accuracy,
      ROC AUC, precision, recall, specificity, accuracy from confusion counts,
      Brier, ECE, MCC, latency p50, throughput, peak VRAM) while keeping the
      ranking, the baseline pin and the plain-language sentence.
- [x] Run names are derived deterministically from real fields, documented and
      unit-tested; a version is never invented.
- [x] The run selector lists concurrent runs with per-run progress, metrics and
      facts, states the concurrency honestly, and selection is server-side,
      URL-addressable and unit-tested.
- [x] Gate-failed models stay shown, tagged Failed, with their reasons; a
      regression test proves they cannot disappear.
- [x] Pure formatting/aggregation in Python, fully unit-tested; the JS
      renderers format nothing.
- [x] Both required pytest gates green (820 passed / 401 passed).
- [x] Real-browser DOM assertions at 1905x945 and 760x900, no horizontal
      overflow, key-text contrast >= 4.5:1 (light and dark), and the
      12-route x 2-theme sweep of the other routes passes.


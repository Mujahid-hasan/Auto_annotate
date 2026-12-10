# Slice 5 — Runs (`/runs`): history list and run report

Slice 5 of `docs/dashboard-ux-review.md` §11 (item 5: "Runs list + run report"),
on branch `feat/whole-frame-auto-annotation`. Scope: the Runs list, the run
report and what they strictly need. Slices 1 (shell, GPU strip, Compute), 2
(Overview), 3 (Progress) and 4 (Compute detail) are accepted at HEAD and are not
redone.

## The design rule

A run is one execution of a workflow with inputs, artifacts, metrics and an
audit trail. The two surfaces answer two questions, in the order a user asks
them:

- **Runs list:** *what happened lately?* - one row per run, scannable, filterable.
- **Run report:** *did this run work, and what did it produce?* - header,
  metrics with deltas, charts, artifacts, log tail, export.

The data already exists in `dashboard/events.jsonl` (the append-only audit
log), the progress log and the output files. The page derives run identity from
those records deterministically; it never invents a run, a status or a number.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Runs page in the manifest (`/runs`, Monitor group) | add | "What happened lately?" | Runs existing only as scattered raw audit rows on Logs and Overview |
| B | Runs list: Run ID, Workflow, Started / duration, Status, key numbers, Artifacts | add | all list questions | `start_annotate` / `ok` strings with no identity, no outcome, no artifacts |
| C | Deterministic run identity (`AN-2026-12-10-3f2a`) | add | "Can I refer to this run?" | No way to name a run at all |
| D | Filters: workflow, status, date range (default 24 h), search by ID/path | add | "Was this the one from yesterday?" | Nothing; the audit tail had no filter |
| E | Teaching empty state (what a run is, why empty, one action) | add | "Why is this blank?" | A blank page |
| F | Run report, URL-addressable (`/runs?run=<id>`): header with inputs in words, started-by derivation | add | "What is this run?" | Raw argv/form and no drill-down |
| G | Summary metrics with deltas vs the previous run of the same workflow | add | "Is this better or worse than last time?" | No comparison anywhere |
| H | Per-run charts: event timeline, progress over time, latency, GPU memory - only those the data supports | add | "What happened during it?" | Nothing per run |
| I | Artifacts: every output file with size and download | add | "What did it produce?" | Output paths buried in logs |
| J | Log tail with levels, expandable rows, downloadable full log | add | "Why did it fail?" | Raw audit rows |
| K | Export this run (preview → confirm → write, reusing the Export machinery) | add | "Get this run's record out" | Nothing |
| L | Loading / empty / error / stale / data as distinct states, Retry on error | add | "Is it broken or just empty?" | An eternal "Loading…" |
| M | Server-formatted view (`dashboard/runs.py`) | add | all | Client-side formatting and `null` fallbacks |
| N | Runs layout styles | add | all | No page |

## Run identity and derivation rules (documented, not invented)

The audit log is the only durable record of executions. A run is derived from
it with these rules, each unit-tested:

1. **Which events are runs.** Only *executed* events of a workflow:
   - annotation control: `execute` events whose `target` is
     `start_annotate` / `stop_annotate` / `cancel` / `resume_last_frame`, plus
     the legacy direct-action shape (`{"action": "start_annotate", ...}`) older
     event files wrote;
   - workflow executes: `workflow_execute` with `target` `propose`
     (Annotation) or `verify_crops` (Crop verification);
   - `infer` events (Inference);
   - `export` events (Export).
   `preview` rows, GPU probes (`gpu_status*`), host connect/disconnect and GPU
   selection are **not** runs: they are not executions of a workflow. GPU box
   operations keep their home on Compute. Events with no usable timestamp are
   skipped (they cannot be dated or ordered).
2. **Pairing (annotation control only).** `start_annotate` / `resume_last_frame`
   open a run; the next `stop_annotate` / `cancel` closes it. A new open event
   while one is open closes the previous one as `stale` (superseded). A close
   with no open run is kept as its own single-event run (the log recorded a
   stop; hiding it would be a lie). Workflow executes, inference and export are
   single-event runs.
3. **Status** (fixed vocabulary `running · succeeded · failed · cancelled ·
   stale`):
   - any recorded `failed` / `error` / `backend_error` in the run → `failed`;
   - closed by `cancel` → `cancelled`;
   - closed by a normal stop with no failure → `succeeded` ("finished without
     a recorded failure", not a quality claim);
   - open, and the annotation job is running now, and it is the latest
     annotation run → `running`;
   - open with nothing running now, superseded, or with no recorded outcome →
     `stale` (no end or outcome was recorded; the page never claims success
     or failure it did not see).
4. **ID.** `<prefix>-<start date>-<4 hex>`: prefix per workflow (`AN`, `CV`,
   `IN`, `EX`), date of the run's first event (UTC), and the first four hex of
   SHA-256 over `workflow|start timestamp|ordinal`, where `ordinal` counts
   earlier runs of the same workflow with the same start timestamp. Appending
   events later never changes an existing ID (the seed uses only the start),
   and two runs can never share one (the ordinal disambiguates).
5. **Started by.** If a `preview` event with the same `preview_sha256` as the
   run's first executed event exists earlier in the log, the run was requested
   from the dashboard ("Requested from the dashboard"); otherwise only the log
   is known ("Recorded in the audit log"). The log records no user name, so the
   page never shows a "who" it does not have.
6. **Inputs in words.** From the run's own event fields, never the raw form:
   control `argv` `-TaskName X` → "Scheduled task: X"; workflow `argv` flags →
   their long names ("Dataset", "Frames", "Output", ...); inference target and
   model; export source and format. The full argv stays in the log tail.

## Data the log does not record (reported, not dropped)

- **No actor.** Events carry no user/host field; the report says how the run was
  requested (dashboard preview vs log only), never who.
- **No per-frame timestamps in the annotation progress log.** Progress rows
  carry no `ts`, so "progress over time" is an honest placeholder for a run;
  the builder is unit-tested with timestamped rows and renders when they exist.
- **No latency fields** in the progress log: the latency chart is a placeholder
  with the reason.
- **No output path for annotation control runs or inference.** The progress log
  is shared across runs and is not attributed to one; inference saves crops
  under a digest directory the event does not name. Those runs list only their
  audit log as an artifact.
- **GPU memory** is only known if stored `gpu_history.jsonl` samples fall inside
  the run's window; outside them the chart says so instead of drawing nothing
  real.

## A. Runs page in the manifest

- **Why:** `dashboard/routes.py` is the one manifest (slice 1). A Runs page is a
  manifest entry plus its page file - no third place. It joins the Monitor
  group after Overview, where §7 puts it ("memory: what happened?").
- **What it replaces:** nothing; the page did not exist.

## B. The list

- **Columns and why** (§4): Run ID (you must be able to refer to a run),
  Workflow (group/scan by task type), Started / duration ("was this the one
  from yesterday?"), Status (the single most important column), 1-2 key numbers
  (preview of the outcome), Artifacts (the reason you are here).
- **Status is a word**, never an internal: `Running`, `Succeeded`, `Failed`,
  `Cancelled`, `Stale`. Tones support the word; the word is the badge.
- **Key numbers** are only what the run really has: rows for inference/export,
  agreement and rows for crop verification, output size when an output file
  exists. A control run with none shows none (its duration is already a column).
- **Artifacts indicator** counts the downloadable files: the run log always,
  plus named output files that exist on disk.

## C-D. Identity and filters

- The ID rule is above. The list shows it in full (it is already short) in mono.
- Filters are server-side (the payload is the filtered view): workflow, status,
  range (24 h default, 7 d, 30 d, all), and a search box matching the ID or an
  artifact path. The chosen filters live in the URL query string, so a view can
  be shared and Back works.
- When the range hides everything but older runs exist, the empty state says
  how many and offers "Show all time" instead of pretending there is nothing.

## E-F. Empty state and report header

- The empty state teaches: what a run is, why it is empty (no executed run
  events in this range), and the one action that fills it (start annotation in
  Controls, or run a workflow).
- The report header states ID, workflow, action, status badge, start/end,
  duration, how it was started, and the inputs in words. No raw form.

## G. Metrics and deltas

- Metrics: duration, audit events, rows, agreement rate - each row only when
  the run has it. The delta compares against the previous run of the same
  workflow (by start time), and only when both runs have that metric; the
  direction is a word ("longer", "more", "lower"), the tone stays neutral.

## H. Charts

- **Event timeline:** the run's own events on a time-proportional track with
  labels - drawn with 2+ events, honest placeholder otherwise.
- **Progress over time:** cumulative frames done from timestamped progress rows
  (placeholder today: the log has no timestamps).
- **Latency:** placeholder with the reason (not recorded).
- **GPU memory:** peak used GiB per stored sample inside the run window, when
  two or more samples fall inside it; otherwise a placeholder with the reason.
- No chart without data, no two identical charts, units on every axis, titles
  are the question in plain words.

## I-J. Artifacts and log tail

- **Artifacts:** one row per file with kind, name, size and a download link. The
  run log (a JSONL of the run's events) is always available; output files are
  only listed when the run named them and they still exist. Downloads are
  server-resolved from the run's own events (the client never sends a path) and
  must stay inside the allowlisted roots.
- **Log tail:** the run's events, newest last, each with a level
  (`Info` / `Warning` / `Error`) from its recorded result, an expandable body
  (the event JSON, bounded), and the full log downloadable. No level is
  invented for an event with no recorded result.

## K. Export this run

- The Export page machinery (preview → SHA-256 → confirm → write under
  `reports/exports/`) is reused by adding a `run` source to `exporters.py`:
  the rows are the run's audit events, filtered by the run ID the server
  validates against the runs it derived. The report page never builds the
  export options itself - the server sends them.

## L. States

Loading (`Loading runs…`), empty (teaches), error (plain sentence + Retry),
stale (the Stale status and the last-event age), data. No state renders
`null` / `not_measured` / `NaN` / `undefined`; unknown values are omitted.

## M. Server-formatted view

- `dashboard/runs.py` builds everything the page prints: derivation, IDs,
  statuses, filters, rows, report sections, chart geometry, log rows, empty
  states. Pure functions over plain dicts with injected file-existence
  callbacks; every function is unit-tested. The renderer maps payload to HTML
  and formats nothing - the `dashboard/overview.py` / `progress.py` /
  `compute.py` pattern.

## N. Layout

- Editorial Grid: hairline rules, uppercase micro-labels, mono numbers. Two
  columns for the report at desktop, one below the shell's 900 px breakpoint.
  No shell/token restyle.

## Tests

- **Unit** (`tests/dashboard/test_runs.py`): every derivation rule (event
  shapes, pairing, supersession, orphan closes, status mapping, ID stability
  and uniqueness, started-by, inputs, metrics deltas, filters, ranges, search,
  artifacts, log levels and tail, charts and placeholders, empty states,
  banned-string guard).
- **API contract** (`tests/test_dashboard_app.py`): `/api/runs` (view shape,
  filter validation, seeded runs), `/api/runs/{id}` (report shape, 404),
  artifact downloads (log, output, unknown, path containment), and the
  `run` export source (preview/write/refusal).
- **UI contract** (`tests/test_dashboard_shell_contract.py`): the Runs module
  renders the server view, formats nothing, owns only its endpoints, contains
  no `"null"` fallback, and the manifest/page wiring exists.
- **Real browser** (`tests/dashboard_runs_check.py`): drives `/runs` at
  1905×945 and 760×900: real empty state and filters, controlled fixture for
  rows/filters/search/default range, report drill-down (URL-addressable),
  header, metrics, deltas, charts, artifacts, log tail, export preview, error
  and retry, teaching empty states, banned strings absent, overflow and
  contrast checked, plus the 11-route × 2-theme sweep of untouched routes.

## Evidence

### Files touched in this slice

New:

- `dashboard/runs.py` - derivation, identity, statuses, filters, rows, report, charts,
  log view, export rows and every display string.
- `dashboard/static/runs.html` - the page mount (`#runs-panel`).
- `dashboard/static/js/pages/runs.js` - thin renderer of both server views, URL state.
- `tests/dashboard/test_runs.py` - 50 unit tests for every rule and formatter.
- `tests/dashboard_runs_check.py` - reusable Playwright evidence check.
- `docs/dashboard-runs-slice5.md` - this rationale and evidence.
- `reports/figures/dashboard-runs/` - before/after screenshots and measurements.

Modified:

- `dashboard/routes.py` - the `/runs` manifest entry (Monitor group, after Overview).
- `dashboard/app.py` - `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/artifacts/{artifact}`.
- `dashboard/exporters.py` - the `run` export source (validated run id, rows from the
  run's events, reusing preview -> SHA-256 -> confirm -> write).
- `dashboard/README.md` - the runs endpoints and export source documented.
- `dashboard/static/css/shell.css` - Runs layout only.
- `tests/test_dashboard_app.py` - API contracts: list view + filter validation, seeded
  runs and search, report shape + 404, artifact downloads (log/output/unknown/contained),
  run export preview/write/refusal.
- `tests/test_dashboard_shell_contract.py` - UI contracts: manifest wiring, server view
  rendered, no formatting in JS, owned endpoints only, URL-addressable, links stay in
  the manifest.
- `tests/dashboard_browser_check.py` - the sweep gains the `/runs` route and the nav
  count follows the manifest (11 -> 12).

Deliberately untouched: `shell.js`, `operator.js`, `tokens.css`, every other page,
`docs/dashboard-ux-review.md`, `.env`. `dashboard/events.jsonl`,
`dashboard/gpu_history.jsonl` and `dashboard/operator_state.json` are runtime state
and are not committed. The other entries in `git status` are the session's
pre-existing work and are not part of this commit.

### Method notes

- Baseline was captured on the running dashboard (port 8123) at HEAD before any
  slice-5 edit: `/runs` was a 404, the nav had 11 entries, and the only run-shaped
  data was the raw audit tail on Logs (12 rows) - the problem the review describes.
- `/after` was captured after restarting uvicorn so the new Python module is loaded.
- The chrlauncher Chromium path in the global environment is stale on this machine,
  so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does.
- Light and dark themes were both driven; dark passed with the same counts
  (`--theme dark`, not committed as a separate figure set, following slices 3-4).
- Controlled states are built by the real `dashboard/runs.py` from synthetic events
  and fulfilled in the browser only; `/api/stream` is blocked so the live snapshot
  cannot overwrite a fixture, and every export POST is mocked (nothing is written).

### One page, URL-addressable report

The manifest is one static page per route (slice 1). The report is therefore the
same `/runs` page with `?run=<id>` (plus the list filters), not a second route:
one manifest entry, one nav item, and the URL is still shareable and Back works.
The page pushes state with `history.pushState` and re-renders on `popstate`.

### Before / after measurements (real state, light theme)

| Measure | Before @1905×945 | After @1905×945 | Before @760×900 | After @760×900 |
|---|---|---|---|---|
| `/runs` HTTP status | **404** | **200** | **404** | **200** |
| Nav entries | 11 | **12** | 11 | **12** |
| Runs nav entry | no | **yes** | no | **yes** |
| Runs page | absent | teaching empty state | absent | teaching empty state |
| Filters on the runs page | 0 | **4** (range / workflow / status / search), default 24 h | 0 | **4**, default 24 h |
| Run identity (ID + report URL) | none anywhere | **ID column + `?run=` report** | none | same |
| Teaching empty state for runs | 0 (Overview: "No runs recorded."; Logs: raw rows) | **1** (what a run is / why empty / 2 actions) | 0 | **1** |
| Raw audit rows on Logs (not this slice) | 12 | 12 | 12 | 12 |
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | 945 (Overview) | 945 (fits the viewport) | 1256 (Overview) | 1398 (controls stack) |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Compute widget on page | no | no | no | no |
| GPU strip present | yes | yes | yes | yes |
| `h1` contrast | 16.34 | 16.34 | 16.34 | 16.34 |
| Filter-label / empty-state contrast | n/a (absent) | 6.93 | n/a | 6.93 |

Reading the table: the 404 becomes a real page, the nav grows by the one manifest
entry, and the runs surface goes from "nothing" to a filterable list with
identity, outcome and artifacts. Overflow and banned strings never regress, and
every measured text contrast is >= 4.5:1. The narrow page is taller than the
viewport only because the filter controls stack in one column; the desktop page
fits exactly like Overview does.

### Controlled states (browser-only fixtures, real runs.py views)

| State | Asserted rendering |
|---|---|
| Real audit log (no run events) | teaching empty state, 4 filters, default 24 h, 0 banned strings |
| Controlled list (7 runs in 24 h) | IDs unique and prefixed, statuses `Running / Succeeded / Failed / Stale`, key numbers, artifact cells, first request carries `range=24h` |
| Filters / search | workflow narrows 7 -> 4; path search -> 1 (the export run); ID search -> 1 (the inference run); reloading the URL restores the view |
| Run report | header facts (Started / Ended / Duration / Started by), inputs in words, metrics with deltas vs the previous run, timeline chart + honest placeholders each with a reason, artifacts table with download links, log levels, export preview -> write (both mocked), the same URL reloads the same report, Back keeps the list |
| Range empty state | "No runs in the last 24 hours" + "2 runs recorded outside this range" + Show all time returns the rows |
| Error / retry | the failure teaches; Retry recovers against the real server |

### Screenshots

- Before: `reports/figures/dashboard-runs/before/before-runs-404-{desktop,narrow}.png`,
  `before-overview-{desktop,narrow}.png`, `before-logs-{desktop,narrow}.png`,
  `before-measurements.json`
- After: `reports/figures/dashboard-runs/after/after-{desktop,narrow}.png`,
  `after-state-list-desktop.png`, `after-state-filtered-desktop.png`,
  `after-state-report-desktop.png`, `after-state-report-export-desktop.png`,
  `after-state-empty-range-desktop.png`, `after-state-error-desktop.png`,
  `after-measurements.json`
- Readable-width inspection: `after/inspect-after-state-list-desktop.png`,
  `after/inspect-after-state-report-desktop.png`
- Dark theme verification (not committed): `reports/figures/dashboard-runs/after-dark/`

### Test output

```
python -m pytest tests -k dashboard -q
624 passed, 1 skipped, 1126 deselected, 1 warning in 9.49s

python -m pytest tests/dashboard -q
274 passed, 1 skipped, 1 warning in 3.99s

python -m pytest tests -q
1747 passed, 4 skipped, 2 warnings in 163.29s (0:02:43)
```

```
python tests/dashboard_runs_check.py --label before
[before/desktop] /runs status=404 body='{"detail":"Not Found"}'
[before/desktop] overview overflow=False w=1905/1905 h=945 nav=11 runsNav=False banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[before/desktop] logs raw audit rows=12
[before/narrow] /runs status=404 body='{"detail":"Not Found"}'
[before/narrow] overview overflow=False w=760/760 h=1256 nav=11 runsNav=False banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[before/narrow] logs raw audit rows=12
```

```
python tests/dashboard_runs_check.py --label after --expect-slice5
[after/desktop] real status=200 overflow=False w=1905/1905 h=945 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} nav=12 filters=4 range=24h empty=1
[after/narrow] real status=200 overflow=False w=760/760 h=1398 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} nav=12 filters=4 range=24h empty=1
[after] controlled list OK: 7 rows, statuses ['FAILED', 'RUNNING', 'STALE', 'SUCCEEDED'], numbers=4, default range=24h
[after] filters OK: workflow narrows 7->4, path search ->1, id search ->1, URL restores the view
[after] report OK: header, metrics+deltas, charts (timeline + honest placeholders), artifacts, log, export preview->write (mocked), URL reload
[after] range empty state OK: teaches, offers all time, rows return
[after] error/retry OK: failure teaches, Retry recovers from the real server
wrote reports\figures\dashboard-runs\after\after-measurements.json

python tests/dashboard_runs_check.py --label after-dark --expect-slice5 --theme dark
[after-dark/desktop] real status=200 overflow=False w=1905/1905 h=945 banned=... nav=12 filters=4 range=24h empty=1
[after-dark/narrow] real status=200 overflow=False w=760/760 h=1398 banned=... nav=12 filters=4 range=24h empty=1
[after-dark] controlled list OK: 7 rows, statuses ['FAILED', 'RUNNING', 'STALE', 'SUCCEEDED'], numbers=4, default range=24h
[after-dark] filters OK: workflow narrows 7->4, path search ->1, id search ->1, URL restores the view
[after-dark] report OK: header, metrics+deltas, charts (timeline + honest placeholders), artifacts, log, export preview->write (mocked), URL reload
[after-dark] range empty state OK: teaches, offers all time, rows return
[after-dark] error/retry OK: failure teaches, Retry recovers from the real server
```

```
python tests/dashboard_browser_check.py --routes-only
...
checking route /runs
checking route /controls
browser check OK: 12 routes x 2 themes
```

### Decisions made against the data (reported, not silently dropped)

- **The live audit log has no run events today.** It holds GPU probes, host
  connects and gold saves only, so the real page shows the teaching empty state;
  the full list/report is proven by the controlled states above. No run is
  fabricated to make the live page look busy.
- **No actor is recorded.** Events carry no user field; "Started by" says
  whether a matching dashboard preview exists, never a person.
- **Progress over time** needs per-frame timestamps the annotation log does
  not record: the chart is an honest placeholder today, and the builder is
  unit-tested with timestamped rows.
- **Latency** is not recorded anywhere per run: a placeholder with the reason.
- **GPU memory** is drawn only from stored `gpu_history.jsonl` samples inside
  the run window; outside them the chart says so.
- **Annotation control runs have no output artifact.** The progress log is
  shared across runs and is not attributed to one; inference crops live under a
  digest directory the event does not name. Those runs list their audit log.
- **"Succeeded" is not a quality claim**: it means the run finished with no
  recorded failure. The review vocabulary has no separate "interrupted" word,
  so an open run with no end and nothing running is `stale`.

### Acceptance checklist

- [x] Runs list with Run ID, Workflow, Started / duration, Status, key numbers, Artifacts.
- [x] Filters: workflow, status, date range (default 24 h), search by ID/path; URL-addressable.
- [x] Run identity derived deterministically from real event fields, documented and unit-tested
      (stable on append, unique, readable).
- [x] Run report drill-down at `?run=<id>`: header with readable inputs, metrics with deltas vs
      the previous run of the same workflow, per-run charts (only supported ones, each
      placeholder with its reason), artifacts with size and download, log tail with levels,
      expandable rows and a full-log download, export this run via the Export machinery.
- [x] Empty states teach (what, why, the one action); loading / empty / error / stale / data are
      distinct, with Retry on error.
- [x] Fixed status vocabulary; no internal words; zero banned strings in every measured state.
- [x] Pure formatting/aggregation in `dashboard/runs.py`, unit-tested; the renderer formats nothing.
- [x] Routes only from the manifest.
- [x] No horizontal overflow at 1905×945 or 760×900; key text contrast >= 4.5:1 (both themes).
- [x] Both required pytest gates green; the full suite green; the 12-route × 2-theme sweep passes.
- [x] Playwright DOM assertions for the real page and every controlled state.

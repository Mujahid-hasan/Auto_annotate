# Slice 7 - Results and System pages: Classifier Results, Classifier Analysis, Export, Logs, Controls

Slice 7 of `docs/dashboard-ux-review.md` §11 (item 7: "Classifier Results/Analysis
consolidation, Export defaults, Logs, Controls"), implementing §2 pages 06-10,
§5 and §6. Branch `feat/whole-frame-auto-annotation`. Slices 1 (shell, GPU strip,
Compute), 2 (Overview), 3 (Progress), 4 (Compute detail), 5 (Runs) and 6
(workflow forms) are accepted at HEAD and are not redone.

## The problem being solved

The review measured five pages that each fail one question:

| Page | Measured today | Why it fails the user |
|---|---|---|
| Classifier Results | a 38-model `<select>`, a one-row table, AP to 6 decimals with no units, no ranking, no chart, a delta with no better/worse signal, two unnamed 13x13 checkboxes | The page exists to answer "which model is best?" and refuses to rank anything |
| Classifier Analysis | pipe-joined machine IDs (`beit_base\|primary\|1337`), 9 repeated confusion matrices and 9 repeated latency charts per seed with no aggregation, VIEW default shows everything | The page exists to answer "why is it best?" and repeats instead of comparing |
| Export | `NO PREVIEW · No preview yet · No columns yet · SHA-256: null · destination: null` | You must guess a source before seeing anything; no row count, column list, size, destination or recent exports |
| Logs | multi-second blank "Loading logs…", a Pause button that toggles a flag nothing reads, a cryptic filter placeholder, no level colors, row expansion, download, time range, source filter or follow-tail | It is the debugging page and it neither tails nor pauses |
| Controls | three decorative selects, snake_case action identifiers, a raw audit trail dumped on the page | It looks like it configures something and does not; the good preview -> confirm with SHA-256 is buried |

## The design rule

Each page answers exactly one question, in the order a user asks it:

- **Classifier Results:** *which model is best?* -> one ranking, baseline pinned,
  one sentence explaining the metric, a filter, and the full tables behind it.
- **Classifier Analysis:** *why is that model what it is?* -> pick a model, one
  consolidated view across seeds, per-seed detail on demand.
- **Export:** *get my data out* -> defaults that preview something, a preview that
  states rows, columns, size and destination, then a confirmed write.
- **Logs:** *what happened?* -> a live tail with levels, search, a Pause that
  pauses, copy/download, source and time filtering.
- **Controls:** *act on the system* -> grouped named actions with consequences,
  dangers separated and confirmed, history summarized.

Every page has distinct **loading / empty / error (Retry) / stale / data** states.
Unknown values are omitted, never rendered (`null`, `not_measured`, `NaN`,
`undefined` are banned strings). Formatting and aggregation are pure Python in
`dashboard/results.py`; the page modules render strings and format nothing.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Server-formatted views for the five pages (`dashboard/results.py`) | add | all | Client-side formatting and `null` fallbacks in five page modules |
| B | Results: ranked model table (AP mean +/- spread, delta vs baseline with better/worse) | change | "Which model is best?" | A one-row table and a 38-model select |
| C | Results: dot/bar chart of AP per model, baseline pinned and highlighted | add | "Which model is best?" | No chart at all |
| D | Results: filter/search over models, count of matches | add | "Where is model X?" | Scrolling a 38-item dropdown |
| E | Results: one plain-language sentence explaining AP | add | "What am I reading?" | A jargon footnote |
| F | Results: named metric checkboxes with help + settings disclosure | change | "What do these boxes change?" | Two unnamed 13x13 checkboxes |
| G | Results: in-flight section and teaching empty state | change | "Why is nothing scored?" | `in flight - not yet scored` as a bare line |
| H | Analysis: model picker with plain names | change | "Which model?" | A 39-option select of raw names |
| I | Analysis: one consolidated view per model (mean +/- spread over seeds): PR curves as seed series, pooled confusion, latency, VRAM | change | "Why is it best?" | 9 repeated matrices and 9 repeated latency charts per seed |
| J | Analysis: per-seed detail on demand | add | "Show me the seeds" | VIEW default showing everything |
| K | Analysis: plain-word titles, no machine IDs | change | "What is this?" | `beit_base\|primary\|1337` |
| L | Export: defaults that auto-preview on load | add | "What can I export?" | An empty preview until you commit to a source |
| M | Export: preview states rows, columns, size, destination, format, integrity | change | "What will I get?" | `row count: undefined`-style placeholders and `SHA-256: null` |
| N | Export: recent exports and the destination root | add | "Where did my last export go?" | Nothing |
| O | Export: stale preview guard (options changed -> preview again) | add | "Is this preview still true?" | A write button that trusts any old preview |
| P | Logs: live tail polling with a Pause that actually pauses | change | "Is this live?" | A Pause toggling a flag nothing reads |
| Q | Logs: level badges, search, source filter, time range (server-side), row expansion | change | "Find the error" | A plain 7-column table and a cryptic placeholder |
| R | Logs: copy/download the visible rows | add | "Take this elsewhere" | Nothing |
| S | Logs: fast first paint (history hashing moved off the tail path) + loading/error/stale states | change | "Is it broken or slow?" | A multi-second blank "Loading logs..." |
| T | Controls: grouped named actions in sentence case with consequences | change | "What can I do?" | A select of snake_case identifiers |
| U | Controls: decorative stage/class/gate selects removed; class/gate only for the one action that uses them | remove | "Do these configure something?" | Three fake selects |
| V | Controls: danger zone separated, every mutating action confirmed; read-only actions one-step | change | "Is this safe?" | One uniform confirm for everything, no separation |
| W | Controls: history summarized with links to run reports | change | "What did I do?" | A raw audit table |
| X | Page layout styles for the five pages | add | all | Unstyled stacked hosts |

## Page decisions

### 06 - Classifier Results (`/classifier/results`)

- **Ranking, not a selector.** Every scored model is a row: name, mean AP over
  its seeds, spread (`mean +/- std`), and the delta vs the baseline mean with a
  better/worse word. Default order: AP descending. Clicking a header re-sorts
  (model / AP / delta); the baseline row stays pinned first and highlighted
  whatever the sort. The 38-model dropdown is gone.
- **Chart.** One horizontal track per model (0-1 AP scale) with a bar for the
  mean and a dot per seed; the baseline track has its own tone and a "Baseline"
  badge. The chart shows the top 15 plus the baseline by default; "Show all N"
  reveals the rest. Ticks at 0 / 0.25 / 0.5 / 0.75 / 1 come from the server.
- **Metric sentence.** "AP (average precision) is the area under the
  precision-recall curve: 1 is a perfect ranking, and a random ranking scores
  about the share of positive images. Higher is better." - fixed copy from the
  server so both pages agree.
- **Checkboxes.** The comparison-settings disclosure keeps the metric-column
  toggles but each is a labelled checkbox with its plain name and one-line help
  ("AP (PR-AUC) - the ranking score" / "Change in AP vs the baseline").
- **Sources and provenance.** The settings drawer states the allowlisted score
  and curve files, the baseline label, the split id, the AP estimator and the
  results file age in plain words. No filesystem path is printed.
- **Aggregation rule (unit-tested).** Rows are grouped by `(model, table)`; the
  ranking uses the primary table (the frozen production recipe) and a second,
  quieter table lists the secondary ablations. Mean, population spread
  (min-max shown as the dot span), seed count and per-seed values are all
  computed in Python. A model with no numeric AP is omitted from the ranking and
  named in the note - never shown as 0.
- **States.** Loading skeleton; empty (no results file -> teaching state: what
  this page is, why it is empty, the action that fills it: run the comparison);
  error + Retry; in-flight (`status: running` -> "in flight - not yet scored"
  section); data. The page never prints `not recorded`.

### 07 - Classifier Analysis (`/classifier/analysis`)

- **One model at a time, one view per model.** The picker lists plain model
  names (no `|` machine IDs). The default is the top-ranked primary model, named
  in the header ("Top-ranked model").
- **Consolidated view (default).** For the selected model, across its seeds:
  - PR curves as one chart with one thin series per seed and a legend
    (`Seed 1337`, ...), shared axes.
  - One confusion block: counts summed over seeds, per site and pooled, each
    cell with its share of the total.
  - Latency and throughput: mean +/- spread per percentile.
  - Peak VRAM: mean +/- spread for allocated and reserved, with the bar.
- **Per-seed detail on demand.** A disclosure lists each seed's own matrix,
  latency and VRAM as a compact table. Nothing repeats in the default view; the
  old VIEW select is gone because there is nothing left to hide.
- **Aggregation rules (unit-tested).** Confusion counts are summed per site
  over seeds (sites are the union, a missing site contributes nothing and is
  labelled); latency/VRAM use mean and min-max; a metric missing in every seed
  is omitted, not zero; malformed chart entries are skipped.
- **States.** Loading; empty (no chart data -> teaches); error + Retry; data.

### 08 - Export (`/export`)

- **Defaults.** Source `logs` (fast and always populated), format `json`, no
  filter. The page previews on load, so the first thing a user sees is a real
  preview instead of "No preview yet".
- **Preview as a sentence with facts.** `200 rows x 7 columns - 12.4 KB`,
  the destination path (this is a local tool), the format, the applied filter
  and the integrity hash. Columns are listed as chips with their count. No
  `null`: absent fields are omitted.
- **Size is real.** `exporters.preview` now renders the same content the write
  would produce and reports its exact UTF-8 byte size (labelled KB/MB by the
  shared formatter), so "approximate size" is actually exact and never a guess.
- **Stale guard.** Changing any option after a preview disables the write
  button and says "Settings changed - preview again". The write still sends the
  previewed SHA-256 and the server still re-validates it (the existing two-step
  safety is kept exactly).
- **Recent exports.** The last five export events (when, source, format, rows,
  destination, outcome) from the audit log, server-formatted; the destination
  root (`reports/exports`) is stated.
- **Options come from the server.** A new read-only `GET /api/export/options`
  returns the sources, formats, per-source filter fields and values, defaults
  and recent exports - the page no longer duplicates `FILTERS` in JS.
- **States.** Loading; error + Retry; empty preview for a source with zero rows
  (teaches: what will be exported); data; stale (options changed).

### 09 - Logs (`/logs`)

- **Live tail.** The page polls `/api/logs?tail=200&range=...` every 5 s. The
  Pause button stops the timer and is read by the refresh path - the bug is
  fixed at the root: `paused` is checked before every request, the badge says
  `Live` / `Paused`, and Resume triggers one immediate refresh.
- **Fast first paint.** The multi-second load was measured again at 9.3 s and
  traced to `run_history()` hashing every artifact on every poll. The tail no
  longer pays for it: `/api/logs` gains `history=0` (default stays `true` for
  compatibility) and the sources table is a separate `GET /api/logs/sources`
  fetched after the tail paints.
- **Levels as words.** `Info` / `Warning` / `Error` badges with tones, from the
  existing severity. No severity is invented for a row that has none.
- **Search, source, time.** Search matches the row text; the source filter is
  the real list of source files; the time range (`all` / `1h` / `24h` / `7d`)
  is applied server-side, and the view states how many console rows have no
  timestamp and are hidden by a time range (the console lines record none).
- **Row expansion.** Each row is a disclosure with its detail; the summary line
  carries level, time, source, crop/arm and verdict when known.
- **Copy / download.** Both act on the rows currently shown (TSV text).
- **Sources.** A disclosure with one row per log artifact (file name, rows,
  size, last entry) and its SHA-256. The raw audit tail leaves this page: audit
  history has a home on Controls and Runs.
- **States.** Loading; empty (no log files -> teaches which directory is read);
  error + Retry; stale (a failed refresh keeps the last rows and says so);
  data.

### 10 - Controls (`/controls`)

- **Actions are grouped and named.** `Annotation`: Start annotation, Stop
  annotation, Resume last frame, Cancel. `GPU`: Launch GPU, Release GPU,
  Refresh GPU status. `Gate`: Open gate. Each has a one-line consequence
  ("Stops the scheduled annotation task; the current frame may finish.").
- **No fake configuration.** The stage select is removed (no action uses it).
  Class and gate appear only when Open gate is selected - the one action that
  reads them. The action list itself comes from the server allowlist
  (`COMMANDS` + display-only), so the page can neither invent nor hide one.
- **Danger separated.** Stop annotation, Cancel and Release GPU sit in a
  visually distinct danger zone. Every mutating action keeps the two-step
  preview -> confirm (SHA-256, server re-validation). Read-only actions
  (Refresh GPU status, Open gate) preview then run in one step and say so.
- **History summarized.** The last six runs derived by `dashboard/runs.py`
  (name, when, outcome) with links to their run reports; no raw audit table.
- **New view endpoint.** `GET /api/controls` returns the actions, groups,
  option lists (classes/gates) and history summary. The existing
  `/api/workflows/controls/preview|execute` endpoints are unchanged.

## Cross-cutting rules applied

- **Formatting layer.** Every number, unit, label, sentence and state string is
  built in `dashboard/results.py` (reusing `dashboard/format.py`); the JS
  renderers only map payload to DOM. `null` / `not_measured` / `NaN` /
  `undefined` never render because unknown values are omitted server-side.
- **Fixed vocabulary.** Statuses stay `running · succeeded · failed ·
  cancelled · stale`; log levels `Info · Warning · Error`; action outcomes
  `ok · failed · refused · displayed`. No internal enum name reaches the page.
- **One accent means interactive; tones mean status.** The ranking baseline
  uses the existing `data-tone` vocabulary, not a new palette.
- **No shell or token restyle.** Only page layout rules are appended to
  `shell.css`.

## Data limitations (recorded now, re-checked after implementation)

- The classifier results file carries no per-row wall-clock time; "generated
  at" is the file's own `generated_at` field when present, and the file age is
  the mtime in words. No freshness threshold is invented: the age is stated,
  not judged.
- Console log lines have no timestamp, so a time range can only filter the
  JSONL rows; the page says how many are hidden instead of pretending.
- Export cannot open the destination folder from a browser; the full path is
  shown and the recent list repeats it.
- `open_gate` is display-only: the page shows the answer file path and never
  claims it wrote or advanced anything.
- The GPU selection is not wired into `launch_gpu.ps1` (slice 4 finding); the
  Controls consequence text never claims it is.

## Tests planned

- Unit `tests/dashboard/test_results.py`: every aggregation and formatter
  (ranking, spread, deltas, seed grouping, confusion sum, latency/VRAM spread,
  models list, chart series, export options/preview labels, log rows/levels/
  ranges/sources, controls actions/history) plus banned-string guards.
- API contract `tests/test_dashboard_results_endpoints.py` +
  `tests/test_dashboard_app.py`: `/api/classifier/ranking`,
  `/api/classifier/analysis?model=`, `/api/export/options`, the
  `/api/export/preview` size fields, `/api/logs` view + `history=0` +
  `range` validation, `/api/logs/sources`, `/api/controls`.
- UI contract: the five modules render server views and format nothing; the
  Pause flag is read; no fake selects; no raw audit table on Logs/Controls.
- Real browser `tests/dashboard_results_check.py`: ranking chart + baseline
  highlight + sorting, model consolidation vs per-seed detail, export preview
  numbers before commit (mocked writes), logs tail + working Pause + badges +
  download, controls named actions + grouped danger + preview -> confirm
  (mocked), teaching empty states, error/retry, overflow and contrast at both
  viewports, plus the existing route sweep.

## Evidence

## Evidence

### Files touched in this slice

New:

- `dashboard/results.py` - the formatted views of all five pages: ranking,
  chart geometry, analysis aggregation, export options/preview, log rows,
  controls actions/history and every display string.
- `tests/dashboard/test_results.py` - 47 unit tests for every pure function and
  state.
- `tests/test_dashboard_results_endpoints.py` - 13 API contract tests.
- `tests/dashboard_results_check.py` - reusable Playwright evidence check.
- `docs/dashboard-results-slice7.md` - this rationale and evidence.
- `reports/figures/dashboard-results/{before,after}/` - screenshots and
  measurements.

Modified:

- `dashboard/app.py` - five new read-only endpoints
  (`/api/classifier/ranking`, `/api/classifier/analysis`,
  `/api/export/options`, `/api/logs/sources`, `/api/controls`), the `range` /
  `history` query on `/api/logs`, and the display views on the existing
  export preview/write and controls preview/execute responses.
- `dashboard/exporters.py` - the preview reports the exact rendered size.
- `dashboard/logs.py` - time-range filtering (server-side), the undated count,
  and `include_history=False` for the live tail.
- `dashboard/static/js/pages/{results,analysis,export,logs,controls}.js` -
  rewritten as thin renderers of the server views.
- `dashboard/static/css/shell.css` - slice-7 page styles only (no shell or
  token restyle).
- `tests/test_dashboard_app.py`, `tests/test_dashboard_export_contract.py`,
  `tests/test_dashboard_shell_contract.py`, `tests/test_dashboard_ui_contract.py` -
  stale contracts for the five pages rewritten with equivalent-or-stronger
  assertions against the current architecture.
- `tests/dashboard_browser_check.py` - the five pages' route markers and
  route-specific assertions updated to the new surface; a race in the
  annotation step now waits for the fetched form; the Compute chart step falls
  back to the 24 h range when no sample exists in the last hour (assertions
  unchanged).
- `dashboard/README.md` - the slice-7 endpoints documented.

Deliberately untouched: `dashboard/operators.py`, `dashboard/static/js/pages/
compute.js`, `dashboard/config.py`, `scripts/gpu_agent*` (the GPU telemetry
session owns them), `dashboard/routes.py`, `shell.js`, `operator.js`,
`tokens.css`, every other page, `docs/dashboard-ux-review.md`, `.env`. Runtime
state (`dashboard/events.jsonl`, `gpu_history.jsonl`, `operator_state.json`)
is not committed; the `after-dark` figure set is not committed, following
slices 3-6. The other entries in `git status` are other sessions' work.

### Method notes

- Baseline was captured on the running dashboard (port 8123) at branch HEAD
  `6f6f10b` before any slice-7 edit. Two concurrent sessions later committed
  `7f76d65` (docs) and `84ce8db` (experiment record); neither touches these
  pages.
- `/after` was captured after restarting uvicorn so the new Python modules are
  loaded (static JS/CSS need no restart).
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does.
- Light and dark themes were both driven; dark passed with the same counts and
  its own contrast minimum (7.36), not committed as a separate figure set.
- Controlled states are built by the real `dashboard/results.py` from
  synthetic payloads and fulfilled in the browser only; `/api/stream` is
  blocked so the live snapshot cannot overwrite a fixture, and every export
  write and controls execute POST is mocked - nothing reaches the action
  gateway and no event is written.
- The real log files are weeks old, so the 1 h range is legitimately empty in
  the browser check; the check asserts the request carries `range=1h` and the
  note explains the hidden undated rows, then returns to all time to prove row
  expansion.

### Endpoint latency (warm, measured on the running dashboard)

| Read | Before (the pages' old path) | After (the pages' new path) |
|---|---|---|
| `/api/classifier` (kept for compatibility) | 5.61 s, 7,882.8 KB | unchanged |
| `/api/classifier/ranking` | - | **1.36 s, 45.5 KB** |
| `/api/classifier/analysis` | - | **1.44 s, 19.5 KB** |
| `/api/logs?tail=200` (history included) | 9.26 s cold, 0.12 s warm | same endpoint kept |
| `/api/logs?tail=200&history=0` (the live tail) | - | **0.08 s, 60.7 KB** |
| `/api/logs/sources` | - | 0.07 s |
| `/api/export/options` | - | 0.05 s |
| `/api/controls` | - | 0.09 s |
| `POST /api/export/preview` (logs) | - | 0.11 s |

The classifier pages no longer download 7.9 MB; the analysis page reads only
the selected model's chart entries. The Logs tail no longer hashes every
artifact on every poll (that was the multi-second blank load).

### Before / after measurements (real data, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| Results: model chooser | 38-option select | **ranking of 39 models** | 38-option select | **39** |
| Results: comparison rows | 1 | **39 ranked + 8 ablations** | 1 | same |
| Results: AP chart | none | **16 rows (baseline + top 15), 48 seed dots, 5 ticks** | none | same |
| Results: baseline pinned and highlighted | no | **yes (first row, badge)** | no | yes |
| Results: filter over models | none | **1** | none | 1 |
| Results: AP explained in one sentence | no | **yes** | no | yes |
| Results: six-decimal numbers | 2 | **0** | 2 | **0** |
| Results: metric checkboxes | 2 named `AP_PR_AUC`, `AP_delta_vs_baseline` | **2 named "AP (PR-AUC)", "Delta AP vs baseline" with help** | same | same |
| Results: page height | 945 | 3517 | 1308 | 4161 |
| Analysis: `scrollWidth / clientWidth` | **3492 / 1905 (overflow)** | **1905 / 1905** | **1321 / 760 (overflow)** | **760 / 760** |
| Analysis: machine-ID titles | 15 | **0** | 15 | **0** |
| Analysis: confusion matrices | 9 | **3 (pooled + 2 sites, summed over seeds)** | 9 | 3 |
| Analysis: latency rows | 9 | **4 (p50/p90/p99/throughput, mean over seeds)** | 9 | 4 |
| Analysis: PR charts | 3 (one per seed) | **1 chart, 3 seed series** | 3 | 1 |
| Analysis: per-seed detail | always shown | **closed disclosure (3 rows when opened)** | always | same |
| Analysis: `null` / `not_measured` | 1 / yes | **0 / no** | 1 / yes | **0 / no** |
| Analysis: page height | 1264 | 1044 | 2610 | 1866 |
| Export: preview on load | none | **200 rows x 7 columns x 40.7 KB** | none | same |
| Export: column list | "No columns yet" | **7 chips** | same | 7 |
| Export: SHA-256 / destination | `null` / `null` | **64-char hash / full path** | `null` | 64-char / full path |
| Export: visible `null`s | 2 | **0** | 2 | **0** |
| Export: size stated | no | **40.7 KB** | no | 40.7 KB |
| Export: page height | 945 | 945 | 1560 | 1784 |
| Logs: page height | **9852** | **955** | **11106** | **1598** |
| Logs: level badges | 0 | **200** | 0 | 200 |
| Logs: expandable rows | 0 | **200** | 0 | 200 |
| Logs: filters (search / level / source / range) | 2 | **4** | 2 | 4 |
| Logs: source filter | none | **8 real sources** | none | 8 |
| Logs: time range | none | **4 options (all / 1 h / 24 h / 7 d)** | none | 4 |
| Logs: copy / download | 0 / 0 | **1 / 1** | 0 / 0 | 1 / 1 |
| Logs: Pause | toggled a flag nothing read | **stops the tail (0 requests in 6.5 s), Resume refreshes** | same | same |
| Logs: raw audit tail on the page | yes (third table) | **no (history is on Controls and Runs)** | yes | no |
| Logs: filter placeholder | `crop / image / detail` | **`text, crop, arm, verdict`** | same | same |
| Controls: snake_case action names | 7 of 8 | **0** | 7 of 8 | **0** |
| Controls: grouped actions | 0 | **4 groups** | 0 | 4 |
| Controls: separated danger zone | 0 | **1 (3 actions)** | 0 | 1 |
| Controls: decorative selects on load | 1 (stage; class/gate were inputs) | **0** | 1 | **0** |
| Controls: raw audit rows on the page | 12 | **0 (summary links to run reports)** | 12 | 0 |
| Controls: consequence text | none | **on selection (proven in the browser)** | none | same |
| All five: banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0-2 / sometimes / no / no | **0 / no / no / no on every page** | same | same |
| All five: horizontal overflow | analysis yes | **none** | analysis yes | **none** |
| Contrast minimum, light | not captured in this baseline | **4.55** | - | **4.55** |
| Contrast minimum, dark | - | **7.36** | - | **7.36** |

Reading the table: the analysis page stops overflowing (the measured 3492 px
in a 1905 px viewport is gone) and stops repeating one matrix and one latency
chart per seed; the baseline is pinned in a real ranking chart, six-decimal
numbers disappear, and every checkbox has a human name. Export previews
something on load with the exact size, the full destination and the hash before
anything is written. Logs drops from a 9,852 px dump to a 955 px scrollable
live tail with levels, filters and a Pause that provably stops requests. The
Results page is *taller* at both widths - it now ranks 39 models with a chart
and per-seed spread instead of showing one row - height is not the goal, and
there is no overflow at either width in either theme.

### Controlled states (browser-only fixtures, real server views)

| State | Asserted rendering |
|---|---|
| Results, real data | Sort by AP and by model (baseline stays pinned), filter narrows both tables, "Show all" expands the capped chart, each metric checkbox hides/restores its column |
| Results, empty | Teaching empty state with one action (controlled `/api/classifier/ranking`) |
| Results, error | Plain error with Retry; Retry recovers against the real server |
| Analysis, real data | Per-seed detail opens (3 rows), model switch re-renders the consolidated view |
| Analysis, empty | Teaching empty state with one action |
| Export, real page | Auto-preview of the defaults; stale guard disables the write after any option change; preview again re-enables it |
| Export, write | Preview -> mocked write carries the previewed SHA-256 and `confirm: true`; written view shows the destination |
| Export, error | Aborted preview shows the error; Retry recovers against the mocked endpoint |
| Export, recent | Controlled audit event renders the recent-export row with its destination |
| Logs, real data | Live polling observed; Pause -> `Paused`, zero requests for 6.5 s; Resume -> requests again; search narrows, a nonsense needle empties, the level filter shows only that level, `range=1h` is requested and the note explains hidden undated rows, row expansion, TSV download |
| Logs, empty | Teaching empty state |
| Logs, error | Plain error with Retry; Retry recovers |
| Controls, real page | Four groups, ten named actions, no snake_case, danger zone separated, zero selects on load |
| Controls, preview -> confirm | Selecting "Stop annotation" shows its consequence; mocked preview shows `Will run: Stop annotation` + SHA-256; confirm posts the preview without the display view and `confirm: true`; the result line renders |
| Controls, gate options | "Open gate" is the only action that reveals class/gate selects |
| Controls, read-only | "Refresh GPU status" previews and executes in one step (mocked) |
| Controls, history | Controlled runs render summary rows that link the run reports |

### Screenshots

- Before: `reports/figures/dashboard-results/before/before-{classifier-results,classifier-analysis,export,logs,controls}-{desktop,narrow}.png`
  and `before-measurements.json`
- After: `reports/figures/dashboard-results/after/after-{classifier-results,classifier-analysis,export,logs,controls}-{desktop,narrow}.png`,
  the state shots `after-state-{results-all,analysis-seed-detail,export-written,export-recent,logs-paused,controls-confirmed,controls-history}.png`
  and `after-measurements.json`
- Dark theme verification (not committed): `reports/figures/dashboard-results/after-dark/`

### Test output

```
python -m pytest tests -k dashboard -q
771 passed, 1 skipped, 1153 deselected, 1 warning in 7.28s

python -m pytest tests/dashboard -q
370 passed, 1 skipped, 1 warning in 4.25s

python -m pytest tests -q
1921 passed, 4 skipped, 2 warnings in 161.46s (0:02:41)
```

```
python tests/dashboard_results_check.py --label after --expect-slice7
[after/classifier-results/desktop] overflow=False w=1905/1905 h=3517 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=4.55
[after/classifier-analysis/desktop] overflow=False w=1905/1905 h=1044 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.44
[after/export/desktop] overflow=False w=1905/1905 h=945 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.93
[after/logs/desktop] overflow=False w=1905/1905 h=955 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.93
[after/controls/desktop] overflow=False w=1905/1905 h=945 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=7.58
[after/classifier-results/narrow] overflow=False w=760/760 h=4161 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=4.55
[after/classifier-analysis/narrow] overflow=False w=760/760 h=1866 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.44
[after/export/narrow] overflow=False w=760/760 h=1784 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.93
[after/logs/narrow] overflow=False w=760/760 h=1598 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=6.93
[after/controls/narrow] overflow=False w=760/760 h=1664 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} contrast_min=7.58
wrote reports\figures\dashboard-results\after\after-measurements.json
[after] results OK: sort (AP and model), baseline pinned, filter, show-all, metric checkbox toggles
[after] /classifier/results empty state teaches with an action
[after] analysis OK: per-seed detail opens (3 rows), model switch re-renders the consolidated view
[after] export OK: auto-preview, stale guard, mocked write with the previewed hash, error -> retry
[after] logs OK: live tail, Pause stops every request, Resume restarts it, search/level/range filters, expansion, download
[after] controls OK: named grouped actions, consequence, preview -> confirm (mocked), gate options only for the gate, read-only runs in one step
[after] controls history OK: summary rows link the run reports
[after] export history OK: recent export with its destination
[after] /classifier/analysis empty state teaches with an action
[after] /logs empty state teaches with an action
[after] results error/retry OK: failure teaches, Retry recovers
[after] logs error/retry OK: failure teaches, Retry recovers
```

```
python tests/dashboard_browser_check.py --routes-only
experiment pages OK: P1 table header, P2 GPU card %/GB/°C + SVG chart + stage chip, P3 Pareto SVG + one row per arm
fallback OK: probe kept the GPU card live, panels followed the detail, pollers stopped after the run ended
collapse OK @1440px: strip clear of title/nav, panel visible in both states
hero spacing OK: content starts 42 px under the title
charts OK: 64 axis labels, one 2-item legend, VRAM+util series
collapse OK @800px: strip clear of title/nav, panel visible in both states
...
browser check OK: 12 routes x 2 themes
```

### Decisions made against the data (reported, not silently dropped)

- **The ranking aggregates the rows, not the file's own aggregate block.**
  `results.json` also stores `tables.primary.aggregates`, but the rows are what
  the dashboard already loads and they keep the per-seed spread visible; the
  dashboard recomputes mean and range from them (unit-tested). A model with no
  numeric AP is omitted from the ranking and never shown as zero.
- **The baseline's AP is its mean over seeds (0.243), not one seed's value
  (0.274).** The old single-row table compared one seed pair; the ranking
  compares means and shows the spread.
- **AP has no unit.** The chart's 0-1 scale is the metric's real domain (a
  precision-recall area), not a data-derived axis; tick labels say 0.00-1.00.
- **The chart is capped at 15 models plus the baseline.** The table is
  complete; "Show all" expands the chart. A 39-row chart wall would repeat the
  Progress mistake.
- **The secondary table is not ranked against the primary.** Tuned-head
  ablations are a different recipe; they are listed separately with their own
  deltas computed against the same baseline, and their labels say what they are.
- **Analysis lists primary models as ranked entries and secondary-only models
  after them as "Tuned ablation - not ranked".** Merging them into one rank
  would contradict the Results page.
- **Confusion counts are summed over seeds; latency and VRAM are means with
  the min-max range.** Counts add; rates do not. Sites missing in one seed
  contribute nothing and are still labelled.
- **The PR chart draws one line per seed on shared axes.** Averaging curves
  with different point counts would invent a curve; three thin lines compare
  honestly.
- **Logs time range is server-side and hides undated console lines**, with
  their count stated in the page. Console lines record no timestamp, so no
  client-side guess is made.
- **The raw audit tail left the Logs page.** Audit history is a run concept and
  has two homes already: Controls (summarized, linked) and Runs (full reports).
- **The Logs artifact hashing is off the tail path, not removed.** `/api/logs`
  keeps its default payload (history included) for compatibility; the live
  poll asks for `history=0` and the sources table is a separate read.
- **Export defaults to the logs source.** It is fast and always populated; the
  classifier source reads an 89 MB results file and takes ~7 s, so
  auto-previewing it would freeze the page on arrival.
- **The export size is exact, not approximate.** The preview renders the same
  content the write produces and reports its UTF-8 length; the API test proves
  it equals the written file's size.
- **The Export page cannot open the destination folder.** A browser cannot
  launch the OS file manager; the full path is printed in the preview and in
  every recent export instead.
- **Controls' stage select was removed, not made real.** No allowlisted action
  uses it (`open_gate` reads class and gate only); class and gate appear only
  when Open gate is selected. The action list comes from the server allowlist,
  so no capability is hidden or invented.
- **Controls history is the last six runs derived by `dashboard/runs.py`**, not
  a second derivation and not the raw audit table.
- **The GPU selection is not wired into `launch_gpu.ps1`** (slice 4 finding);
  the consequence text never claims it is.
- **No artificial "stale" threshold for the classifier pages.** Their results
  file is a static artifact: the header states its age in words and the
  running status is shown as in-progress. Export (settings changed), Logs
  (failed refresh) carry the real stale states.
- **The live audit log has no executed control actions**, so the real Controls
  history is the teaching empty state; the summarized history is proven with
  controlled runs built by the real derivation.
- **The real log files are weeks old**, so the 1 h range is empty on this
  machine; the range request, the note and the return to all time are what the
  browser check proves.
- **`/api/classifier` is unchanged.** Other consumers and its contract tests
  still use it; the two redesigned pages use the two focused endpoints.

### Acceptance checklist

- [x] Classifier Results: ranked comparison - sortable table plus a dot/bar chart of AP per model with the baseline pinned and highlighted, a filter over models, one plain-language sentence explaining AP, and named/labelled checkboxes.
- [x] Classifier Analysis: pick a model -> one consolidated view per model (mean with spread across seeds), per-seed detail on demand; no repeated matrix per seed in the default view; plain-word titles, no machine IDs.
- [x] Export: defaults preview on load; the preview states row count, columns, exact size and destination before committing; recent exports and the destination path are shown.
- [x] Logs: live tail with level badges, search, a Pause that provably pauses, copy/download, source and time filtering; the no-op bug is fixed at the root (the refresh path reads the flag) and browser-tested.
- [x] Controls: grouped, named actions in sentence case with consequences; decorative selects removed; dangerous actions separated and confirmed; history summarized instead of dumped. The two-step preview -> confirm with SHA-256 is preserved.
- [x] Every page: distinct loading / empty / error (with Retry) / stale / data states; teaching empty states; zero `null` / `not_measured` / `NaN` / `undefined` rendered in any measured state.
- [x] Pure formatting/aggregation in `dashboard/results.py`, fully unit-tested; the JS renderers format nothing.
- [x] Both required pytest gates green (771 passed / 370 passed) and the full suite green (1921 passed).
- [x] Real-browser DOM assertions at 1905x945 and 760x900, no horizontal overflow, key-text contrast >= 4.5:1 in both themes, plus the 12-route x 2-theme sweep of untouched routes.

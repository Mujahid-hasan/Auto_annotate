# Progress page audit: grouped runs, and every element judged

Owner mandate (2026-12-13, relayed): on `/progress`, the owner saw a live
"Now running" block for the excavator classifier comparison, then a **STALE**
banner over an old annotation run's KPIs and charts. Two demands:

1. **Group the runs by experiment.** One collapsible group per experiment,
   attempts nested inside, newest first - e.g. `Classifier comparison ·
   excavator · 13 Dec`, then `r10` finished with its duration, `r11` running
   with elapsed, and `r12`/`r13` only if they really exist as planned attempts.
2. **Every element must earn its place.** For each text, word and chart: which
   user question it answers, why it exists, which decision it changes, and
   whether it stays, moves into a run's detail, or goes.

The page keeps its one job: answer "what is running now, how far along, how
healthy, and is what I am reading live or old?" - in that order. Nothing stale
may outrank the live answer, and no number may be shown without the run it
belongs to.

---

## 1. Grouping model (Task 1)

### Identity: what a group is

A group is an **experiment family**: the thing being experimented on plus the
kind of experiment. The real identity fields in the records are:

| Source | Family id | Kind label | Subject |
|---|---|---|---|
| classifier attempts (`classifier.run_attempts`) | `classifier:<class>` | Classifier comparison | the class folder (`excavator`) |
| annotation log (`state.progress_from_file`) | `annotation:<dataset>` | Annotation | the dataset folder in the log path (`telehandler`) |
| audit-log runs (`runs.build_runs`) | `audit:<workflow>` | the workflow label | the run id |

Attempts of one family share one `<details>` group. A gate batch (`g1`, `g2`)
is *not* a family separator: it is a launch detail of an attempt, and the
attempt id keeps it. Splitting `g1` from `g2` would turn one experiment into
two dropdowns that cannot be compared - the opposite of the owner's ask.

### Title

`<Kind> · <Subject> · <date>` - the shape the owner wrote. The date is the
newest attempt's recorded timestamp, in UTC like every other timestamp in the
dashboard (`12 Dec` for r11's sampler; the owner wrote 13 Dec because their
clock is UTC+6). With no recorded date the date is omitted rather than
invented.

### Attempt rows

Newest first by recorded timestamp (`data_ts`: progress update, else sampler /
release file mtime, else the audit window). Attempts with no timestamp go
last, ordered by their short label so the list is deterministic.

Each row is one button (selecting it drives the facts panel) and carries only
fields the records hold:

- **attempt id**: `r11` from the archive directory's trailing `-rN`; a
  non-`rN` attempt keeps its readable label (`gate-v1-muja-g1`), and a snapshot
  without an archive directory keeps `<run id prefix>-<sha prefix>`.
- **state**: the existing `attempt_state` vocabulary, one source of truth -
  `Running` (in flight: sampler recorded, **no release proof**), `Complete`
  (finished), `Failed`, `Released` (stopped, no progress artifacts),
  `Unverified` (a release proof exists but the sampler was not confirmed
  gone), `Stalled` (a running file that stopped advancing), `Unknown`.
- **start**: `Started 12 Dec 18:26 UTC` from the progress file's
  `started_at`, else the sampler's recorded write time (`Started ... - from the
  sampler`), else `Start not recorded`.
- **duration**: a finished attempt shows `Took 58 s` (recorded start-to-update
  span); a running one shows `Running 6 h 03 min` (to now); an attempt with no
  recorded times says `Duration not recorded`.
- **one short evidence line**: `in flight - no release proof`, `ended without a
  progress file (exit reason failed)`, `no verified release proof`,
  `progress not advancing`, or nothing for a plain finished/live run.

The group with the active attempt (or the selected attempt) is open by
default; the browser preserves a user's open/closed choice across the 15 s
refresh.

### No phantom attempts

Only attempts that exist on disk are rows. A "not yet started" row would be
allowed only if a real launch plan or schedule file listed it. Checked: the
`runs/` tree under the classifier-comparison out-dir is the only source of
attempt ids, and no launch/plan/schedule file lists any `r12`/`r13` (a full
text search of the worktree's non-run JSON/MD/YAML/TXT files for `r12|r13`
returns nothing; `launch_decision.json` authorises a GPU launch and names no
attempts). So no future rows are drawn.

---

## 2. Element ledger (Task 2)

Verdicts: **keep** (stays on the main surface), **demote** (moves into a run's
detail / group), **remove** (no replacement).

### Region A - the live "Now running" block

| # | Element | User question | Why it exists | Decision it changes | Verdict | Destination / replacement |
|---|---|---|---|---|---|---|
| A1 | Question heading "What is running right now, and how far along is it?" | what is live | frames the page's first answer | none directly, it names the block | keep | - |
| A2 | Headline "1 run is running now" | how many | count of active attempts, needed when several run at once | whether anything is live | keep | - |
| A3 | RUNNING badge | is it live | the state word from recorded files | trust the numbers below | keep | - |
| A4 | Task title "Excavator crop classifier comparison" | what is it | names the work, not a file path | which job you are watching | keep | - |
| A5 | Age "6 h ago" | how fresh | age of the newest evidence for this attempt | whether to believe "running" | keep | - |
| A6 | Progress bar | how far | the fastest read of progress; indeterminate when no percentage is recorded | nothing to wait for yet vs. half done | keep | - |
| A7 | Bar text "Progress not published yet" | how far | says why the bar has no percentage | explains A6 | keep | - |
| A8 | Meta "Model not recorded yet" | which model | when recorded it identifies the model under test | comparing attempts | demote | hidden in the hero when not recorded (the facts panel keeps the explicit reason); shown when a model is recorded |
| A9 | Meta elapsed "Elapsed 6 h 03 min since the sampler started" | how long | measured from the sampler's real start; names that basis | whether the attempt is stuck | keep | - |
| A10 | Meta ETA "ETA not computable - no recorded work counters yet" | how long left | the owner asked for estimated finish; says why not | whether to wait | keep | - |
| A11 | Meta done text (same string as A7) | how far | duplicates the bar text directly above | none | remove | the bar text (A7) already says it; the facts panel keeps `done_text` |
| A12 | State detail "The sampler is recorded and no release proof exists; ..." | why this state | proves RUNNING without a progress file | whether the attempt is really alive | keep | - |
| A13 | Name + source line | which run | the run id is the identity a user searches for | opening the right files | demote | the name half duplicates A4 and the group title; keep only the source (file + attempt id) |

### Region B - the stale annotation block

All of it belongs to the annotation run, which is now named in its banner and
sits **below** the live block and the run groups. It never outranks live
content.

| # | Element | User question | Why it exists | Decision it changes | Verdict | Destination / replacement |
|---|---|---|---|---|---|---|
| B1 | Freshness badge STALE | live or old | one word state, from the backend's own stall rule | whether to trust the block | keep | - |
| B2 | Banner headline "STALE - last data 25 d ago" | live or old | the age is the decisive fact | re-run or not | keep, changed | names the run: `STALE - Annotation run · Telehandler · last data 25 d ago` |
| B3 | Absolute time "Last write 2026-11-17 18:56 UTC" | when exactly | cross-reference with logs; a relative age alone cannot be checked | locating the last run in history | keep | - |
| B4 | Banner detail "Nothing has arrived since. Every number, chart and fact below ..." | so what | one sentence on what the age means | read as history, not live | keep, changed | scoped: "The annotation numbers below are the last recorded values, not live progress." (the old wording claimed *every* fact below, including live classifier groups) |
| B5 | KPI Frames 307 / 680 | how far | the run's progress | resume or not | keep | - |
| B6 | KPI Tokens 147.6M | what did it cost | token spend is the run's cost measure | budget | keep | - |
| B7 | KPI Errors 75 | is it healthy | failed tiles, the health signal | investigate | keep | - |
| B8 | KPI Quarantined 75 | is it healthy | replies that could not be used | investigate | keep | - |
| B9 | KPI Tiles 15,076 / 30,046 | did tiling work | coverage of the planned tiles; explains errors | re-tile or not | keep | - |
| B10 | KPI Latency p50/p95 (conditional) | how slow | real latency once recorded | throughput | keep | only rendered when recorded (unchanged rule) |
| B11 | KPI ETA (conditional) | how long left | real ETA once computed | planning | keep | only rendered when recorded (unchanged rule) |
| B12 | Provenance "307 frames read · Latest frame ... · No per-frame timestamps, so throughput and ETA are unavailable" | what was read | names the frames and the last frame processed | which frame was last | keep, trimmed | the last clause duplicates the facts' own reasons (throughput/ETA rows); keep "307 frames read · Latest frame ..." |

### Region C - facts of the selected run

| # | Element | User question | Why it exists | Decision it changes | Verdict | Destination / replacement |
|---|---|---|---|---|---|---|
| C1 | Title "Run facts · <run name>" | which run | scopes everything under it | none | keep | - |
| C2 | Caption (source · status · age · window) | which file, when | provenance of the selected attempt | trusting the facts | keep | - |
| C3 | Full bar | how far | selected attempt's progress | resume / wait | keep | - |
| C4 | Progress text (epochs/seeds) | how far exactly | the counters behind the bar | none | keep | - |
| C5 | Meta (model / elapsed / ETA / done) | how is it doing | per-run detail the hero only summarises | wait / investigate | keep | - |
| C6 | State detail | why this state | the long-form reason | investigate | keep | - |
| C7 | Facts grid: elapsed, finish, throughput, epoch, GPUs, VRAM, RAM | how is it doing | the owner's requested facts; each is a value or a reason | whether a run is stuck or memory-bound | keep | - |
| C8 | Metric chips (AP, F1, ROC AUC, ...) | how good is it | quality metrics of the selected attempt | model choice | keep | - |
| C9 | Detail charts (new) | why did it go wrong | the errors chart is diagnosis of one run, and only earns space in that run's detail | investigate a spike | keep | the former main-surface errors chart lives here |

### Region D - the run list

| # | Element | User question | Why it exists | Decision it changes | Verdict | Destination / replacement |
|---|---|---|---|---|---|---|
| D1 | List heading + summary "Runs this dashboard can see · 1 run is active now" | what exists | the answer to "several runs at once?" | which run to open | keep | - |
| D2 | Concurrency note (one annotation job; independent classifier writers) | can it handle several | the honest concurrency statement; owner asked exactly this | expectations | keep | - |
| D3 | One button per attempt | which one | selecting drives the facts | which run to inspect | keep | now nested in its family group |
| D4 | Mini progress bar per attempt | how far | duplicates the state badge and duration for ended attempts | none | demote | kept only on the **active** attempt (the current job's bar); ended attempts show state + duration |
| D5 | Attempt name | which run | long, repeats the group title | none | remove | replaced by the short attempt id + group title |
| D6 | Attempt status badge | what state | the state word | trust it | keep | - |
| D7 | Attempt age | how fresh | age of its last data | trust it | keep | - |
| D8 | Attempt start / duration (new) | when, how long | the owner's row contract | compare attempts | keep | - |
| D9 | Attempt source line ("Classifier progress file · <run id>") | where from | provenance | none | demote | the facts caption (C2) already names file and run id |
| D10 | Hidden note ("N older attempts are hidden") | what is missing | honesty about the cap | none | keep | - |
| D11 | Status legend | what do the words mean | teaches Running/Stalled/... once | none | keep | stays on the list, collapsed with it |

### Region E - charts

| # | Element | User question | Why it exists | Decision it changes | Verdict | Destination / replacement |
|---|---|---|---|---|---|---|
| E1 | Overall bar (annotation) | how far | the annotation run's one-shape state answer | resume or not | keep | stays in the named annotation block |
| E2 | False-accept chart | how often are bad crops accepted | the costly failure direction; sets the score threshold under a false-accept budget | threshold choice | keep | scoped: caption names the runs and the age, with a REFERENCE badge - never live |
| E3 | False-reject chart | how often are good crops rejected | the other failure direction; shows the trade-off | threshold choice | keep | same scoping as E2 |
| E4 | Errors chart (cumulative) | are errors piling up | the KPI already counts them (75), and after the run the slope changes no decision | none after the fact | demote | the annotation run's detail section (C9), with the KPI carrying the count |
| E5 | Latency panel (empty dashed frame "Not enough data yet") | is it slowing down | an empty frame with axes-less grid is noise | none until data exists | remove (chart) | one text line: `Latency p50 / p95: not recorded - the annotation log has no per-frame timestamps.` The chart returns automatically when latency is recorded |
| E6 | Chart captions | what am I looking at | scope and units | interpretation | keep | reference charts gain the run name + recorded date + age |
| E7 | Chart legends | which line is which | maps tones to arms | interpretation | keep | - |
| E8 | Chart tooltips | exact value | per-point number behind the line | diagnosis | keep | - |
| E9 | "All metrics" drill-down + filters + hint + show more | why, for another metric | the full catalog on demand; the UX review agreed to cut the wall, not the information | deep diagnosis | keep | - |

### Region F - what the page does not show (judged absent, not removed)

- A per-attempt chart wall: only the selected attempt's detail charts render.
- Future attempts: no plan file lists any (see §1).
- A "Runs" page duplicate: the run report stays on `/runs`; this page links
  nothing new because no report exists for the classifier attempts.

---

## 3. Contested verdicts argued

**Errors chart (E4) - demote.** The KPI row already reports errors and
quarantined (75 / 75). The chart only re-plots those same two counters
cumulatively over frames. While a run is live the slope could say "stop the
run", but this chart is fed by the *annotation* log, which is 25 days old and
not advancing - no decision follows from its slope. It keeps its diagnostic
value in exactly one place: the annotation run's own detail, where someone
investigating the 75 errors will look. Keeping it on the main surface spends a
full chart of attention on a question the KPI already answered.

**Latency panel (E5) - remove the empty frame.** A dashed box with "Not enough
data yet" is a chart that draws nothing: no axis labels with data, no line, no
decision. The honest information is one sentence. The moment the log carries
latencies the same builder returns the real chart, so nothing is lost by not
reserving an empty frame.

**Threshold charts (E2/E3) - keep, scoped.** These are the only charts on the
page that support a decision that will be made again: choosing the score
threshold under a false-accept budget (the 1% reference line is the backend's
own dial). They are also the oldest data on the page (curve files written
8-11 Nov). Presenting them unlabelled next to live progress was the actual
complaint. Each chart now carries, in its own caption, the runs that produced
it and how old they are, plus a REFERENCE badge; the section heading repeats
it. They are never mixed into the live/annotation chart blocks.

**Stale KPI row and banner (B1-B9) - keep, named, below live.** The KPI row is
the last recorded summary of the annotation run: frames, cost, errors,
quarantine, tile coverage. Removing it would hide the run's final state; the
fix is that it must not be mistakable for live. The banner that names the run
sits directly on top of the row, and both are below the live block and the run
groups. The banner detail is scoped to the annotation numbers so it cannot
discredit the live classifier group below/above it.

**Annotation metric chips (C8) - remove for the annotation entry only.** The
KPI row right above already prints exactly `summary_items(progress)`. The
classifier entries keep their chips: no other element prints AP/F1/ROC AUC.

**Hero meta (A8, A11) - trim.** The model line is hidden while no model is
recorded (the facts panel states the reason), and the done text is dropped
because it repeats the bar text verbatim. Both remain in the entry payload
for the facts panel and the API, so nothing is lost from the data.

**Run list naming (D4, D5, D9) - trim.** The group title + short attempt id
replace the long run name; the source line moves to the facts caption; the
mini bar survives only on the active attempt, where it is the current job's
bar in the list.

---

## 4. Implementation map

| Layer | File |
|---|---|
| Grouping, attempt rows, naming, durations, provenance, chart scoping | `dashboard/progress.py` (pure) |
| Curve file recorded times | `dashboard/app.py` (`/api/progress/curves`) |
| Annotation rows for the detail errors chart | `dashboard/app.py` (`/api/progress/runs`) |
| Renderer (thin) | `dashboard/static/js/pages/progress.js` |
| Styles | `dashboard/static/css/shell.css` |
| Unit tests | `tests/dashboard/test_progress.py` |
| API contract | `tests/test_dashboard_app.py` |
| UI contract | `tests/test_dashboard_shell_contract.py` |
| Real browser | `tests/dashboard_progress_live_check.py` |

## 5. Evidence

### Files touched

Modified:

- `dashboard/progress.py` - grouped run view (`build_run_groups`, `attempt_row`,
  `attempt_short_label`), start/duration text, the `Unverified` release state
  and its one-line evidence, the named freshness banner, reference-curve
  provenance, the latency text line, and the errors chart moved out of the
  main view (all pure functions).
- `dashboard/app.py` - `/api/progress/curves` passes each curve file's
  recorded time; `/api/progress/runs` passes the annotation rows for the
  detail errors chart.
- `dashboard/static/js/pages/progress.js` - renders the groups, attempt rows,
  named annotation block, reference section and detail charts; prints server
  strings unchanged.
- `dashboard/static/css/shell.css` - layout for the groups, attempt rows,
  reference scope and latency line only (no shell/token restyle).
- `tests/dashboard/test_progress.py` - grouping, ordering, disambiguation,
  durations, start text, unverified release, annotation detail chart, dataset
  naming, reference provenance (74 tests in the file).
- `tests/test_dashboard_app.py` - `/api/progress/runs` carries the groups;
  `/api/progress/curves` carries the reference provenance; the hero no longer
  repeats the done text.
- `tests/test_dashboard_shell_contract.py` - the renderer maps the grouped
  payload and formats nothing (the old merged-chart sort is gone).
- `tests/dashboard_progress_live_check.py` - both viewports assert the groups,
  the nested attempt rows with state/start/duration, no phantom attempts
  (rows compared with the attempts on disk), the named stale block below the
  live block, no empty latency frame, scoped reference charts, and the
  annotation detail chart.

New:

- `docs/dashboard-progress-audit.md` - this rationale and evidence.
- `reports/figures/dashboard-live-progress/before-audit/` and
  `after-audit/` - screenshots and measurements (light theme; `after-audit-dark/`
  was verified, min contrast 7.36, and is not committed following slices 3-7).

Deliberately untouched: `dashboard/single_runs.py`, `dashboard/single_api.py`,
`dashboard/experiment_pages/single.html`,
`dashboard/static/js/pages/single.js`, `dashboard/static/css/single.css`,
`scripts/annotation/`, `:8123`.

### Test output (verbatim)

```
python -m pytest tests -k dashboard -q
1178 passed, 1 skipped, 1254 deselected, 1 warning in 17.55s

python -m pytest tests/dashboard -q
706 passed, 1 skipped, 1 warning in 13.74s
```

### Real-browser check (verbatim, light theme)

```
python tests/dashboard_progress_live_check.py --label after-audit --expect-live-progress --base http://127.0.0.1:8124
[after-audit/desktop] real overflow=False w=1905/1905 h=2592 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after-audit/desktop/real] hero OK: '1 RUN IS RUNNING NOW', statuses ['RUNNING'], bars [('true', None)]
[after-audit/desktop/real] runs OK: 2 groups, 15 attempts, 1 with bars, summary '1 RUN IS ACTIVE NOW'
[after-audit/desktop/real] annotation block OK: named stale banner, 5 KPIs, no empty latency frame, below live content
[after-audit/desktop/real] reference OK: 2 charts scoped to their runs and age
[after-audit/desktop/real/recorded] recorded run OK: 100% bar, GPU/VRAM/RAM/throughput facts real
[after-audit/desktop/real/active] active run OK: indeterminate bar, elapsed, named missing facts
[after-audit/desktop/real/annotation] annotation OK: 45% bar, stale banner named, errors chart in detail
[after-audit/narrow] real overflow=False w=760/760 h=4035 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after-audit/narrow/real] hero OK: '1 RUN IS RUNNING NOW', statuses ['RUNNING'], bars [('true', None)]
[after-audit/narrow/real] runs OK: 2 groups, 15 attempts, 1 with bars, summary '1 RUN IS ACTIVE NOW'
[after-audit/narrow/real] annotation block OK: named stale banner, 5 KPIs, no empty latency frame, below live content
[after-audit/narrow/real] reference OK: 2 charts scoped to their runs and age
[after-audit/narrow/real/recorded] recorded run OK: 100% bar, GPU/VRAM/RAM/throughput facts real
[after-audit/narrow/real/active] active run OK: indeterminate bar, elapsed, named missing facts
[after-audit/narrow/real/annotation] annotation OK: 45% bar, stale banner named, errors chart in detail
[after-audit/controlled] controlled OK: 2 active runs, 50% determinate + indeterminate, malformed file -> Unknown with its reason
```

The same check with `--theme dark --label after-audit-dark` passed every
assertion; minimum key-text contrast 7.36 (light: 4.59).

### Before / after measurements (real state, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Page height | 1,980 | 2,592 | 3,447 | 4,035 |
| Run dropdowns (families) | 0 | **2** | 0 | **2** |
| Attempt rows | 0 visible (14 flat buttons behind one closed disclosure) | **15 nested** (active group open) | same | same |
| Empty latency chart frame | 1 | **0** | 1 | 0 |
| Latency text line | 0 | **1** | 0 | 1 |
| Errors chart on the main surface | 1 | **0** (in the annotation detail) | 1 | 0 |
| Reference charts with run + age | 0 | **2** | 0 | 2 |
| Stale banner names its run | no | **yes** | no | yes |
| Minimum key-text contrast | - | **4.59** | - | **4.59** |

The page is taller because the active attempt's whole experiment group is now
expanded (the owner's requirement: the active attempt visible by default)
while it used to be one closed disclosure. It has not gained horizontal
overflow at either width.

### Screenshots

- Before (old build): `reports/figures/dashboard-live-progress/before-audit/before-audit-progress-{desktop,narrow}.png`
  with `before-audit-measurements.json`.
- After: `reports/figures/dashboard-live-progress/after-audit/after-audit-progress-{desktop,narrow}.png`
  (full page) and the element shots `after-audit-runs-desktop.png`,
  `after-audit-facts-desktop.png`, `after-audit-annotation-desktop.png`,
  `after-audit-reference-desktop.png`, with `after-audit-measurements.json`.
- Dark verification (not committed): `after-audit-dark/`.

### Acceptance checklist

- [x] One collapsible group per experiment (`Classifier comparison · Excavator
      · 12 Dec 2026`, `Annotation · Telehandler · 17 Nov 2026`), attempts
      nested newest first, the active attempt's group open.
- [x] Attempt rows carry the id (`r11`), the recorded state, the start time and
      the duration (finished) or elapsed (running); a missing fact says "not
      recorded".
- [x] No phantom attempts: no launch plan or schedule lists r12/r13, so none
      are drawn; the browser check compares the rendered rows with the
      attempts on disk.
- [x] The empty latency frame is gone; one text line stands in until latency
      is recorded (the chart returns automatically then - unit-tested).
- [x] The threshold charts are scoped to their runs and age with a REFERENCE
      badge; they are never mixed into live content.
- [x] The errors chart moved into the annotation run's detail; the argument
      for and against is in §3.
- [x] The stale banner names the annotation run and dataset, and the KPI row
      and charts sit below the live block (asserted by geometry in the browser
      check).
- [x] Every element on the page has a ledger verdict (§2); the trimmed ones
      are argued in §3.
- [x] Pure logic in Python, fully unit-tested; the renderer only maps payload
      to DOM.
- [x] Both pytest gates green (1178 / 706 passed).
- [x] Both viewports: `scrollWidth === clientWidth`, zero banned strings,
      contrast >= 4.5 (4.59 light, 7.36 dark).
- [x] The :8124 instance runs the final build and answers (200).

### Open questions / decisions to confirm

- **One family per class, not per gate batch.** g1 and g2 attempts share the
  `Classifier comparison · Excavator` group. If the owner reads a gate batch
  as its own experiment, the family key can gain the batch without touching
  the attempt rows.
- **UTC dates.** The group title says 12 Dec (UTC); the owner wrote 13 Dec
  because their clock is UTC+6. The dashboard prints UTC everywhere else, so
  this page does too.
- **r10/r9 say Released with "exit reason failed", not Failed.** The release
  proof records a process exit, not a progress file's failed status; the page
  shows the word it can prove and the recorded reason beside it.


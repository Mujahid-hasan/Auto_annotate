# Slice 2 — Overview (`/`) as the reference page

Redesign slice 2 of `docs/dashboard-ux-review.md` §11, on branch
`feat/whole-frame-auto-annotation`. Scope: the Overview page only (group
Monitor). Slice 1 (nav manifest, global GPU strip, Compute page) is already in
the working tree and is not redone here.

## The design rule

Overview is the arrival page. It is designed from the four questions an
operator asks on arrival, in order:

1. **Is anything on fire?**
2. **What is running?**
3. **What did the last runs do?**
4. **Which GPU can I take?**

The default surface holds only what answers those questions: one attention
state, one job block, recent runs. No KPI inventory, no full tables, no second
Compute widget. Everything else is a link to the page that owns it.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Attention banner, always rendered | change | 1 | The conditional line that rendered *nothing* when everything was well |
| B | One job block with progress, ETA, throughput, errors, updated | change | 2 | The 8-stat dump that printed `null` for every unmeasured field |
| C | Recent runs with plain-language labels, outcome badge, relative time | change | 3 | Raw `start_annotate` / `ok` strings |
| D | Teaching empty states for job and runs | change | 2, 3 | `Idle — no job running` alone, `No runs recorded.` |
| E | GPU capacity | no page element | 4 | Answered by the global strip from slice 1; the page never duplicates its data |
| F | Server-formatted arrival view (`dashboard/overview.py`) | add | 1–3 | Client-side ad-hoc formatting and `null` fallbacks |
| G | Load-failure state with Retry | add | all | An eternal `Loading overview…` |
| H | Overview layout styles | change | all | The flat stack of three unstyled hosts |
| I | Dead `#compute-widget` links in attention actions | remove | 1, 4 | Anchors pointing at a widget Overview no longer mounts |
| J | Separate `/api/operator/job` refresh loop | remove | 2 | A second data path for the same job |

## A. Attention banner (question 1)

- **Why this element:** "is anything on fire?" is a yes/no question and must be
  answered in one line at the top. The current code only renders the line when
  `attention_line` finds a problem, so a healthy system looks identical to a
  broken fetch or an unfinished page. An explicit **All clear** line states
  what was checked (no stalled job, stale GPU telemetry, occupied GPU
  selection), so the user can trust silence instead of re-checking manually.
- **Why not something else:** a KPI band or a health table would answer the
  same question with far more surface; the detail belongs to the page that
  owns each condition (Progress, Compute, Controls).
- **What it replaces:** the empty `#attention-host` in the healthy state.

## B. One job block (question 2)

- **Why this element:** a running job is the only thing on the system that
  changes by itself. The block shows the state, a progress bar with
  `done / planned frames` and percent, then only the values an operator acts
  on: ETA, throughput, errors, last update.
- **Unknown values are omitted, never printed.** `field()` in the current
  `overview.js` renders the literal string `null` for every missing stat; the
  new renderer receives a server-built list that only contains known values.
- **Why a bar:** `307/680` needs mental division; the bar is read at a glance.
  Numbers stay tabular next to it.
- **Why these four stats and not latency/tiles:** latency p50/p95 and tile
  balance are diagnosis, owned by Progress. Errors stay because they change
  whether the run can be trusted at all.
- **Keeps:** the Stop control with the preview → confirm safety pattern (the
  one action that belongs on the page showing the job).
- **What it removes:** the eight-field stat dump, the `null` fallback, and the
  separate `/api/operator/job` polling loop (one page reads one summary).

## C. Recent runs (question 3)

- **Why this element:** "what did the last runs do?" needs three rows at most:
  when, what, outcome. Three is enough to recognise the latest activity and
  small enough to stay an arrival glance; the full history is Logs.
- **Plain language, not internals:** `start_annotate` → *Started annotation*,
  `ok` → *Succeeded*, `failed` → *Failed*, `refused` → *Refused*. An unknown
  action is humanised (`some_action` → *Some action*) and an unknown result
  gets no badge rather than a fake one.
- **Correctness fix:** `recent_runs` filtered events whose `action` is
  `start_annotate`, but the action gateway records `action: "execute"` with
  `target: "start_annotate"`. On the real event file the section would stay
  empty forever. The reader now accepts both the executed shape and the
  legacy direct-action shape.
- **What it replaces:** the raw action/result strings and `No runs recorded.`

## D. Empty states that teach

- Job: what the block is, why it is empty (no lock held, no fresh progress),
  and the one action that fills it (Controls).
- Runs: what a run is, why it is empty (nothing executed yet), and where to
  run one.
- No placeholder text, no `null`, no `not_measured`.

## E. GPU capacity (question 4)

- The global strip already answers "which GPU can I take" on every page and
  links to Compute (slice 1). The hard rule for this slice is: do not
  duplicate the widget or its data in the page. Overview therefore adds no GPU
  element; its part is to keep the strip visible (it is in the shell) and to
  send attention actions about hosts/GPUs to `/compute` instead of the
  removed `#compute-widget` anchor.

## F. Server-formatted arrival view

- **Why:** formatters and labels are pure logic. `dashboard/overview.py`
  builds exactly what the page renders (attention state, job view, run rows)
  from the existing snapshots, and every value is unit-tested in Python. This
  follows the `gpu_strip.py` pattern from slice 1: the renderer formats
  nothing, so it cannot reintroduce `null`. It also keeps the JS contract
  small.
- **Contract:** `/api/operator/summary` keeps its existing keys (`job`,
  `hosts`, `attention`, `recent_runs`) and adds `overview` with
  `{attention, job, runs}`. No other endpoint changes; the page reads only
  `/api/operator/summary` and `/api/nav` (shell) and `/api/stream` (shell).

## G. Load-failure state

- A fetch failure currently leaves the panel on `Loading overview…` forever.
  The page now shows a plain error with a Retry button. Loading, empty, error
  and data are distinct states (review §5.7).

## H. Layout

- Two columns at desktop (job 3fr, runs 2fr), one column below 900px, matching
  the shell's own breakpoint. Hairline rules and uppercase micro-labels keep
  the Editorial Grid language; numbers stay mono/tabular. No shell restyle.

## What the page deliberately does not show

KPI inventory, latency percentiles, tile balance, GPU telemetry (strip and
Compute own it), raw audit tables, source paths, or a second Compute widget.

## Tests

- **Unit** (`tests/dashboard/test_overview.py`): every formatter and every
  state of the payload (running, stalled, idle, missing stats, empty runs,
  failed/refused/unknown runs, invalid timestamps, banned-string guard).
- **API contract** (`tests/test_dashboard_app.py`): `/api/operator/summary`
  keeps its old keys and returns the `overview` view with no banned strings;
  `/api/operator/job` unchanged.
- **UI contract** (`tests/test_dashboard_shell_contract.py`,
  `tests/test_dashboard_ui_contract.py`): the Overview module renders the
  server view, contains no `"null"` fallback, and the teaching copy exists.
  The two existing Overview contract tests are updated because formatting
  intentionally moved from JS to `dashboard/overview.py`; their assertions are
  replaced by equivalent-or-stronger ones, never deleted to get green.
- **Real browser** (`tests/dashboard_overview_check.py`): drives `/` at
  1905×945 and 760×900, asserts overflow, banned strings, the three regions,
  the strip link, contrast, and the all-empty / all-well / running states with
  controlled summary payloads.

## Evidence

### Files touched in this slice

New:

- `dashboard/overview.py` — the arrival view (formatters, labels, payload).
- `tests/dashboard/test_overview.py` — unit tests for every formatter and state.
- `tests/dashboard_overview_check.py` — reusable Playwright evidence check.
- `docs/dashboard-overview-slice2.md` — this rationale and evidence.
- `reports/figures/dashboard-overview/` — screenshots and measurements.

Modified:

- `dashboard/app.py` — `/api/operator/summary` adds the `overview` view; the
  old keys are unchanged.
- `dashboard/operators.py` — `recent_runs` reads the real executed-event shape;
  attention actions point at `/compute` instead of the removed widget anchor.
- `dashboard/static/js/pages/overview.js` — renders the server view, teaching
  empty states, error/retry; no formatting and no `null` fallback.
- `dashboard/static/css/shell.css` — Overview layout only (two columns at
  desktop, one below 900px).
- `tests/test_dashboard_app.py` — Summary API contract for the new view.
- `tests/test_dashboard_operators.py` — executed-event shape, attention anchors.
- `tests/test_dashboard_shell_contract.py`,
  `tests/test_dashboard_ui_contract.py` — the two Overview contracts updated
  because formatting moved from JS to `dashboard/overview.py`; the removed
  source markers were replaced by payload-rendering assertions, not deleted to
  get green.

Deliberately untouched: the route manifest and nav order (`routes.py`),
`shell.js`, `operator.js`, `tokens.css`, every other page, `.env`. The other
entries in `git status` are slice 1's uncommitted work.

### Method notes

- Baseline was captured on the same running server before any slice-2 edit;
  `/after` was captured after restarting it so the new Python module is loaded.
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does. No assertion was
  weakened for it.

### Before / after measurements (real state, light theme)

| Measure | Before @1905×945 | After @1905×945 | Before @760×900 | After @760×900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | 945 | 945 | 1074 | 1256 |
| Banned strings (`null` word, `not_measured`, `NaN`, `undefined`) | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Attention lines | 0 (blank) | 1 | 0 (blank) | 1 |
| Job stats rendered | 0 (idle) | 0 (idle) | 0 (idle) | 0 (idle) |
| Recent-run rows | 0 | 0 | 0 | 0 |
| Teaching empty states | 1 | 2 | 1 | 2 |
| Compute widget on page | no | no | no | no |
| GPU strip present | yes | yes | yes | yes |
| `h1` contrast | 16.34 | 16.34 | 16.34 | 16.34 |
| Attention-line contrast | n/a (absent) | 15.17 | n/a (absent) | 15.17 |

Reading the table: overflow and banned strings never regress; the attention
state goes from *blank* to an explicit line; both empty regions now teach
(1 → 2 teaching states); the narrow page is 182px taller only because those
teaching sentences wrap at 760px, while the desktop page still fits the
viewport exactly. All measured text contrast is ≥ 4.5:1 (nav 17.85, job
heading 6.44, body 16.34, run links 15.17).

### Controlled states (browser-only fixtures, both viewports)

`python tests/dashboard_overview_check.py --label after --expect-slice2`
drives the real page against three fixture summaries, asserting each state:

| State | Asserted rendering |
|---|---|
| All-empty (no host, idle, no runs) | warning attention + `/compute` action, 2 teaching empty states |
| All-well (All clear, idle, 3 runs) | `All clear`, 3 labelled run rows with outcome badges |
| Running (307/680, ETA, rate, errors) | 1 progressbar at 45%, 4 known stats, 0 unknown values |

The same script also proves, with mocked POSTs only (nothing reaches the action
gateway):

- Stop flow: `#job-stop` → preview → `#job-stop-confirm` → execute with
  `confirm: true` and the preview from the first call.
- Error/retry: a failed summary fetch shows the teaching error, and Retry
  recovers to the rendered page.

### Screenshots

- Before: `reports/figures/dashboard-overview/before/before-desktop.png`,
  `reports/figures/dashboard-overview/before/before-narrow.png`
- After: `reports/figures/dashboard-overview/after/after-desktop.png`,
  `reports/figures/dashboard-overview/after/after-narrow.png`
- After states: `after/after-state-{all-empty,all-well,running}-{desktop,narrow}.png`
- Readable-width inspection shot: `after/inspect-idle-1280.png`

### Test output

```
python -m pytest tests -k dashboard -q
490 passed, 1 skipped, 1123 deselected, 1 warning in 6.66s

python -m pytest tests/dashboard -q
161 passed, 1 skipped, 1 warning in 3.84s

python -m pytest tests -q
1610 passed, 4 skipped, 2 warnings in 135.90s (0:02:15)

python tests/dashboard_browser_check.py --routes-only
experiment pages OK: P1 table header, P2 GPU card %/GB/°C + SVG chart + stage chip, P3 Pareto SVG + one row per arm
collapse OK @1440px: strip clear of title/nav, panel visible in both states
hero spacing OK: content starts 42 px under the title
charts OK: 16 axis labels, one 2-item legend, current/min/max values
collapse OK @800px: strip clear of title/nav, panel visible in both states
browser check OK: 11 routes x 2 themes

python tests/dashboard_overview_check.py --label after --expect-slice2
stop flow OK: preview -> confirm -> execute(confirm=true), all mocked
error/retry OK: failure state teaches, Retry recovers to All clear
```

### Acceptance checklist

- [x] Q1 answered by default: explicit all-clear or a warning with one action.
- [x] Q2 answered by default: one job block (idle teaching, running progress).
- [x] Q3 answered by default: at most three labelled runs, else teaching.
- [x] Q4 answered by the global GPU strip with its Compute link; no duplicate.
- [x] Empty states teach (what, why, the one action).
- [x] Zero banned strings in every measured state.
- [x] No horizontal overflow at 1905×945 or 760×900.
- [x] Both required pytest suites green; the existing browser sweep passes.
- [x] Playwright DOM assertions for real, all-empty, all-well, running,
      stop-flow and error/retry states.

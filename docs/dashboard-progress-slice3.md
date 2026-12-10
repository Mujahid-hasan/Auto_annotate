# Slice 3 — Progress (`/progress`) with a reduced default chart set

Slice 3 of `docs/dashboard-ux-review.md` §11 (item 3: "Progress with the reduced
default chart set + drill-down"), on branch `feat/whole-frame-auto-annotation`.
Scope: the Progress page and what it strictly needs. Slices 1 (shell, GPU strip,
Compute) and 2 (Overview) are accepted at HEAD and are not redone.

## The design rule

Progress answers one story in five beats, in this order: **state → quality →
health**.

1. *How far along is the run?* (state)
2. *How often are bad crops accepted?* (quality)
3. *How often are good crops rejected?* (quality)
4. *Are errors piling up?* (health)
5. *Is it slowing down?* (health)

The default surface holds exactly those five charts. The old page drew every
metric × arm × column unconditionally (48 dials today, many with one point);
everything beyond the five lives behind one "All metrics" disclosure that draws
nothing until the user asks for something.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Overall progress bar (chart 1), with ETA/throughput in the caption when known | add | 1 | Nothing: the frame count in the strip was the only answer |
| B | False-accept rate per arm with Wilson band (chart 2) | change | 2 | 16 dials titled `false_accept - arm-a / twins-allowed · Wilson 95% band · 10 points` |
| C | False-reject rate per arm with Wilson band (chart 3) | change | 3 | 16 dials |
| D | Errors / quarantined frames by frame (chart 4) | add | 4 | A bare `ERRORS 75` KPI with no trend or context |
| E | Latency p50 / p95 by frame (chart 5) | change | 5 | `LATENCY P50 null · P95 null` and 16 `touches` dials of equal weight |
| F | Summary strip: formatted numbers, unknown values omitted | change | "What has happened so far?" | The 8-KPI row that printed `null` and `147578179` |
| G | Provenance line in plain words | change | "How fresh is this?" | `source C:\...\raw_propose_full.jsonl · rate basis file mtime only - rate unavailable` |
| H | "All metrics" disclosure with metric/arm/column filters, 12-item cap and Show more | change | "Why is this number what it is?" | The unconditional wall of every dial |
| I | Server-formatted view (`dashboard/progress.py`) | add | all | Client-side formatting and `null` fallbacks in `progress.js` |
| J | Load-failure state with Retry | add | all | An eternal `Loading progress…` |
| K | Chart rules: <2-point placeholder, dedupe, axis names/units, legend, hover values, threshold line where the backend has one | add | 2–5 | One-point dials drawn as charts, unlabelled `100% / 50% / 0%` axes |

## A. Overall progress (question 1)

- **Why this element:** the first question on the page is "how far along is
  it?", and one bar answers it faster than any number. The caption carries the
  only two follow-ups an operator has: when will it finish (ETA) and how fast
  is it going (throughput).
- **Why a bar and not a dial:** progress is a part-of-whole, not a rate over a
  threshold. `progress_segments` (already in `dashboard/charts.py`) splits it
  into done / in flight / remaining without colour coding.
- **Unknowns are omitted:** ETA and throughput are only printed when the
  backend actually computed them. Today the annotation log has no per-frame
  timestamps, so both are absent and the caption says so in plain words.
- **In-flight:** the backend reports no in-flight frame count. The bar renders
  an in-flight segment whenever a payload provides one (`in_flight`), and
  otherwise shows done + remaining only. It is not guessed from the lock.
- **What it replaces:** nothing on the page; it makes the frame KPI redundant
  as a primary answer, which is why the strip stays a compact fact row.

## B–C. False-accept / false-reject per arm (questions 2–3)

- **Why these elements:** the page exists to compare arms. False accept is the
  costly failure direction (a bad crop enters the dataset); false reject is its
  price (a good crop is wasted). Two charts, one per metric, with one series
  per arm and the Wilson 95% band from the committed `curve.csv` rows
  (`*_wilson_lo/hi`), show the whole trade-off without repeating the same dial
  for every arm × column.
- **Primary column:** `twins-allowed`. It is the column the telehandler report
  carries forward ("twins-allowed matches Phase 2", `carry_forward_dial` in
  `scores.json`); `strict` is described there as the pessimistic check. Other
  columns stay in the drill-down.
- **Reference line:** the only real threshold the backend holds for these
  metrics is the 1% false-accept decision line (`decision_1pct` dials in
  `scores.json`, `docs/verification/telehandler-decision-bar.md`). It is drawn
  on the false-accept chart only when the scores document actually contains
  that dial. No false-reject limit exists anywhere in the data, so none is
  drawn (never invent a number).
- **Baseline arms:** `baseline-always-*` rows are strategies, not arms; they
  are excluded from the per-arm charts (they would flatten the scale) and stay
  available in the drill-down.
- **What it replaces:** 16 + 16 machine-titled dials, including one-point
  curves, with no legend, no x axis and no explanation.

## D. Errors / quarantined frames (question 4)

- **Why this element:** `ERRORS 75` next to `FRAMES 307` is alarming and
  unexplained. A cumulative count by frame shows whether it is a spike or
  steady noise, and whether quarantined replies follow the same pattern.
- **Time without timestamps:** the annotation log records no timestamps per
  row, so the x axis is the frame sequence ("Frame"), not clock time. That is
  the honest axis for the data that exists; it is labelled that way.
- **Dedupe:** when the error and quarantine series are identical (as they are
  today: 75 and 75), they are merged into one labelled series instead of drawn
  twice.

## E. Latency p50 / p95 (question 5)

- **Why this element:** `LATENCY P50 null` neither answers "is it slowing
  down?" nor says why it cannot. The chart draws cumulative p50/p95 of per-row
  latencies when the log records any, and otherwise shows a plain "Not enough
  data yet" placeholder with the reason. Today the log has no latency fields,
  so the placeholder is the true state.

## F. Summary strip

- **Why this element:** it is the fact row under the story: frames, tokens,
  errors, quarantined, tiles, latency p50/p95, ETA.
- **Changes:** every number is formatted once on the server (thousands
  separators, SI for large counters, fixed decimals with units per quantity
  type); an unknown value is omitted, never printed as `null`; ETA only when
  actually computed. With the current data the strip shows six facts, not
  eight placeholders.

## G. Provenance

- **Why this element:** "is this stale?" must be answerable without a path.
- **Changes:** plain language only: the age of the last write, how many frames
  were read, the latest frame identifier, and - when rate is unavailable - one
  sentence saying throughput and ETA need per-frame timestamps. No filesystem
  path, no `rate basis`, no internal reasoning.

## H. "All metrics" disclosure

- **Why this element:** the information behind the wall is real; the wall is
  not. A `<details>` with three filters (metric, arm, column) keeps it one click
  away.
- **On demand only:** opening the disclosure shows filters and a hint; no
  chart is drawn until a filter is chosen. The rendered list is capped at 12
  with a "Show more" control.
- **Dedupe:** entries whose plotted data are identical are drawn once.
- **What it replaces:** the 40+ dials that were always on the page.

## I. Server-formatted view

- **Why:** formatters and aggregation are pure logic. `dashboard/progress.py`
  builds exactly what the page renders (summary rows, provenance, chart
  geometry in data space, axis ticks and labels, tooltip strings, placeholders,
  drill-down entries and filter options) from the existing snapshots, and every
  function is unit-tested in Python. The renderer maps numbers to pixels and
  prints strings; it formats nothing. This mirrors
  `dashboard/overview.py` (slice 2) and `dashboard/gpu_strip.py` (slice 1).
- **Contract:**
  - `/api/progress` keeps every existing key and adds `view`
    (`{summary, provenance, charts}`), built inside the same read of the
    annotation log so the SSE snapshot carries it with no extra I/O.
  - `/api/progress/curves` (new) returns the two quality charts plus the
    drill-down catalog.
  - No other endpoint changes.

## J. Load-failure state

- A failed fetch currently leaves `Loading progress…` forever. The page shows a
  plain error with a Retry button. Loading, empty, error and data are distinct
  states (review §5.7).

## K. Chart rules (each one testable)

- Never draw a chart with fewer than 2 points; a plain "Not enough data yet"
  placeholder takes its place.
- Never draw two charts with identical data.
- Cap the drill-down at 12 with "Show more".
- Title = the question in plain words; a context line names the slice.
- Units on axes, hover values, threshold lines only from real backend values.

## Data limitations recorded (not dropped silently)

- **In-flight frames:** not reported by the backend; the bar supports the
  segment but omits it today.
- **ETA / throughput:** require per-frame timestamps; the log has none, so
  both are omitted with a plain explanation.
- **Latency:** not recorded in the log; chart 5 is an honest placeholder.
- **Time axis for charts 4–5:** frame sequence, labelled "Frame".
- **False-reject reference line:** no threshold exists in the data; none drawn.

## Tests

- **Unit** (`tests/dashboard/test_progress.py`): every formatter, chart
  builder, dedupe rule, placeholder rule, filter/catalog builder and the
  composed payload, including banned-string guards.
- **API contract** (`tests/test_dashboard_app.py`): `/api/progress` keeps its
  old keys and adds `view`; `/api/progress/curves` returns both charts and the
  catalog with no banned strings.
- **UI contract** (`tests/test_dashboard_shell_contract.py`,
  `tests/test_dashboard_ui_contract.py`): the Progress module renders the
  server view, formats nothing, contains no `"null"` fallback, and owns only
  its endpoints. The existing Progress contract is updated because the page's
  endpoint set intentionally changed; its assertions are replaced by
  equivalent-or-stronger ones.
- **Real browser** (`tests/dashboard_progress_check.py`): drives `/progress`
  at 1905×945 and 760×900, asserting overflow, banned strings, the five default
  charts, plain-word titles, axis labels/units, hover values, the FA threshold
  line, Wilson band + baseline series, the <2-point placeholder, dedupe, the
  disclosure being empty until opened and filtered, each filter changing the
  rendered set, the 12-chart cap + Show more, and contrast.

## Evidence

### Files touched in this slice

New:

- `dashboard/progress.py` - the five-chart view, drill-down catalog and all formatting.
- `tests/dashboard/test_progress.py` - unit tests for every formatter, chart builder,
  dedupe rule, placeholder rule, filter/catalog builder and composed payload.
- `tests/dashboard_progress_check.py` - reusable Playwright evidence check.
- `docs/dashboard-progress-slice3.md` - this rationale and evidence.
- `reports/figures/dashboard-progress/` - before/after screenshots and measurements.

Modified:

- `dashboard/format.py` - shared display formatters (`fmt_count`, `fmt_compact`,
  `fmt_latency`, `fmt_eta`, `fmt_age`) so Progress formats once on the server.
- `dashboard/state.py` - `progress_from_file` accepts an optional `view_builder`
  and calls it on the rows it already read (the SSE snapshot carries the formatted
  view with no second read of the log; the data module imports no presentation).
- `dashboard/app.py` - the `/api/progress` view wiring and the new
  `/api/progress/curves` endpoint.
- `dashboard/static/js/pages/progress.js` - thin renderer of the server view,
  the five default charts, the on-demand disclosure.
- `dashboard/static/css/shell.css` - Progress layout only (summary strip, chart
  grid, bar, disclosure, series tones).
- `tests/dashboard/test_format.py` - tests for the new shared formatters.
- `tests/test_dashboard_app.py` - API contracts for `/api/progress` (view rides the
  payload, raw keys unchanged) and `/api/progress/curves`.
- `tests/test_dashboard_shell_contract.py` - the existing Progress contract is
  updated because the page's endpoint set intentionally changed; its assertions
  were replaced by equivalent-or-stronger ones (server view, no formatting in JS,
  on-demand capped drill-down), never deleted to get green.

Deliberately untouched: `dashboard/routes.py`, `shell.js`, `operator.js`,
`tokens.css`, `dashboard/overview.py`, `/api/charts` and `/api/curve` (still used
by the analysis page), every other page, `.env`. The other entries in
`git status` are the session's pre-existing work and are not part of this commit.

### Method notes

- Baseline was captured on the running dashboard (port 8123) before any slice-3
  edit; `/after` was captured after restarting the server so the new Python
  modules are loaded.
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does.
- Light and dark themes were both driven; dark passed with identical
  measurements (`--theme dark`, not committed as a separate figure set).
- Controlled latency/in-flight/ETA state: the payload is built by the real
  `dashboard/progress.py` from synthetic rows, fulfilled in the browser only,
  with `/api/stream` blocked so the live snapshot cannot overwrite the fixture.

### Before / after measurements (real state, light theme)

| Measure | Before @1905×945 | After @1905×945 | Before @760×900 | After @760×900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | **5,812** | **1,338** | **6,576** | **2,428** |
| Chart frames on the page | **48** | **5** | 48 | 5 |
| Inline SVGs | 48 | 3 | 48 | 3 |
| Summary facts | 8 (3 of them `null`) | 5 (all known) | 8 (3 `null`) | 5 |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 3 / no / no / no | **0 / no / no / no** | 3 / no / no / no | **0 / no / no / no** |
| Compute widget on page | no | no | no | no |
| GPU strip present | yes | yes | yes | yes |
| `h1` contrast | 16.34 | 16.34 | 16.34 | 16.34 |
| Chart title contrast | n/a (no titles) | 16.34 | n/a | 16.34 |
| Caption / note / KPI-label contrast | n/a | 6.93 | n/a | 6.93 |

Reading the table: the page shrinks by 77% at desktop and 63% at narrow with the
same information reachable (the drill-down keeps every dial); chart frames drop
from 48 to 5; the three `null` values and every unformatted number are gone;
overflow and contrast never regress. The narrow page is taller than desktop
because the five charts stack in one column.

### Test output

```
python -m pytest tests -k dashboard -q
530 passed, 1 skipped, 1126 deselected, 1 warning in 6.86s

python -m pytest tests/dashboard -q
197 passed, 1 skipped, 1 warning in 3.93s

python -m pytest tests -q
1653 passed, 4 skipped, 2 warnings in 165.93s (0:02:45)
```

```
python tests/dashboard_progress_check.py --label after --expect-slice3
[after/desktop] real overflow=False w=1905/1905 h=1338 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} kpis=5 svg=3 charts=5
[after/desktop] disclosure OK: empty until picked, filters narrow, cap 12 + Show more
[after/desktop] hover OK: 'Threshold 40% · 5.6% (3%–10.3%) · 9 of 161'
[after/narrow] real overflow=False w=760/760 h=2428 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False} kpis=5 svg=3 charts=5
[after] controlled state OK: in-flight bar, ETA/rate caption, latency chart
wrote reports/figures/dashboard-progress/after/after-measurements.json

python tests/dashboard_browser_check.py --routes-only
...
browser check OK: 11 routes x 2 themes
```

### Screenshots

- Before: `reports/figures/dashboard-progress/before/before-desktop.png`,
  `reports/figures/dashboard-progress/before/before-narrow.png`
- After: `reports/figures/dashboard-progress/after/after-desktop.png`,
  `reports/figures/dashboard-progress/after/after-narrow.png`
- Controlled state (in-flight, ETA, latency p50/p95):
  `reports/figures/dashboard-progress/after/after-state-latency-desktop.png`
- Readable-width inspection: `reports/figures/dashboard-progress/after/inspect-top-1280.png`
- Measurements: `before/before-measurements.json`, `after/after-measurements.json`

### Decisions made against the data (reported, not silently dropped)

- **In-flight frames** are not reported by the backend. The bar renders the
  segment whenever a payload provides `in_flight` (proven in the controlled
  browser state) and omits it otherwise; it is never guessed from the lock.
- **ETA / throughput** need per-frame timestamps; the live log records none, so
  both are omitted and the provenance says why in plain words.
- **Latency** is not recorded in the live log: chart 5 is an honest "Not enough
  data yet" placeholder today, and is unit- and browser-tested with synthetic
  latencies.
- **"Over time"** for charts 4-5 is the frame sequence (`Frame` axis), the only
  ordering the log records.
- **"Baseline reference line"**: the progress data contains no baseline model
  series. The only real threshold the backend names for these metrics is the 1%
  false-accept decision line (`decision_1pct` dials, decision-bar record); it is
  drawn on the FA chart and nothing is invented for FR, which has no limit.

### Acceptance checklist

- [x] Default view is exactly the five charts, in order: overall, FA, FR, errors, latency.
- [x] Each default chart has a plain-word question title (no machine IDs).
- [x] Units on axes, hover values, legend per arm, Wilson band on FA/FR.
- [x] Threshold line only where the backend has one (FA 1% decision line).
- [x] No chart with fewer than 2 points: placeholder instead.
- [x] No two default charts (or drill-down charts) with identical data.
- [x] Drill-down draws nothing until opened and a filter is picked.
- [x] Metric, arm and column filters each change the rendered set.
- [x] Drill-down capped at 12 with Show more.
- [x] Summary strip: formatted numbers, unknown values omitted, ETA only when known.
- [x] Provenance in plain words: no filesystem path, no `rate basis`, no internal reasoning.
- [x] Zero `null` / `not_measured` / `NaN` / `undefined` in every measured state.
- [x] No horizontal overflow at 1905×945 or 760×900; key text contrast ≥ 4.5:1.
- [x] Both required pytest gates green; the existing 11-route × 2-theme sweep passes.
- [x] Real-browser Playwright assertions for titles, axes, hover, bands, refs,
      placeholder, dedupe, disclosure, filters, cap and Show more.

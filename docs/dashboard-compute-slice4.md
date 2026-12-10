# Slice 4 — Compute (`/compute`): the GPU story

Slice 4 of `docs/dashboard-ux-review.md` §11 (item 4: "Compute page (VRAM bars in
GiB, history range, selection with consequence)"), on branch
`feat/whole-frame-auto-annotation`. Scope: the Compute page and what it strictly
needs. Slices 1 (shell, GPU strip, Compute route), 2 (Overview) and 3 (Progress)
are accepted at HEAD and are not redone.

## The design rule

Compute answers one story in the order a GPU user asks it (§3 of the review):

1. *Is the box reachable, and what is it doing?* (host)
2. *Which GPU is free, and how free?* (card)
3. *Is anything mine running on it?* (selection)
4. *Is it hot or throttling?* (secondary)
5. *What happened over time, and did a run start or end?* (history)
6. *Can I act?* (select / connect / sample)

The page is designed from those questions. It never renders an unknown value as
a word: a value that is not measured is omitted, and a section with no data
says so in plain language.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Host card: name, address, user, connect state, last-sample age in words, Connect/Disconnect, Sample now | change | 1, 6 | `192.168.55.23 · no GPU selected · muja` + a `CONNECTED` shape token |
| B | Per-GPU row: `GPU 0 · RTX A5000`, VRAM bar (used/total GiB, free labelled inside), util, `36°C · 20W` secondary, state badge, last-hour sparkline | change | 2, 4 | `1 MiB / 24564 MiB · util 0% · VRAM 0% · 20.48 W · 36 C` |
| C | State badge `FREE` / `BUSY` / `SELECTED` as a word | change | 2, 3 | The shape-only vocabulary `▲●□⊘` and `OCCUPIED`/`FREE` tokens |
| D | Last-hour VRAM sparkline per GPU | add | 5 | Nothing: history was hidden behind a "Charts" disclosure |
| E | GPU row click selects, plus a visible "selected for next launch" note that explains the consequence | change | 3, 6 | A silent 2px outline on the row and `no GPU selected` |
| F | Time-range selector (1 h / 6 h / 24 h) + per-GPU VRAM/util chart with job annotations from real events | change | 5 | The unlabelled dual-axis chart with no range and no annotations |
| G | Occupied-GPU confirmation (409 → explicit Confirm) | keep | 6 | Keeps the existing safety pattern unchanged |
| H | Raw 8-column sample table (`ts host gpu MiB util VRAM W C`) | remove | — | It answered no question a user has; the charts carry the history |
| I | Shape-only legend (`▲●□⊘`) | remove | — | A legend nobody can decode without another legend |
| J | Server-formatted view (`dashboard/compute.py`) | add | all | Client-side `fmt()` with its literal `"null"` fallback and duplicated occupancy thresholds |
| K | Load-failure state with Retry | add | — | An eternal `Loading compute…` |
| L | Compute layout styles | change | all | The dense widget stack that treated every line with the same weight |

## A. Host card (questions 1 and 6)

- **Why this element:** the first question is whether the box is reachable and
  what its state is. The card states the facts in a fixed order: name, connect
  state as a word, sample age in plain words, address, user, then the one action
  that changes the state. Connect/Disconnect is per host, as the registry
  supports two hosts.
- **Sample age, not `updated 36.3s ago`:** the old line printed both "no
  timestamped samples yet" and "updated 36.3s ago". The age now describes the
  last stored sample, or says "No sample yet" when there is none. There is no
  second contradictory sentence.
- **Sample now:** the old widget's Refresh is the only capability removed from
  the host controls otherwise; it is kept as a labelled action on connected
  hosts so nothing is lost, and it still runs the allowlisted read-only probe.
- **Reachability:** connect state answers "did I connect it"; the last probe's
  age and the card's data answer "is it answering". A failed probe is not
  printed as a raw stderr string; the card says the last probe returned no GPU
  rows and leaves the rest to Logs.

## B. Per-GPU row (questions 2 and 4)

- **Why a bar:** `24564 MiB` needs mental division; `24.0 GiB` is how people
  talk about the card. The bar shows used against total at a glance, the free
  amount is labelled inside it (the number an operator wants before launching),
  and `used / total GiB` stays beside it for precision.
- **Why GiB with one decimal, free and total:** matches the review's rule and
  the strip's formatter (`dashboard/gpu_strip.py`), so the strip and the page
  never disagree.
- **Why util stays a number:** utilisation is a rate, not a part of the card's
  capacity; it is printed as a percentage, not drawn as a second bar.
- **Why temp/power are secondary:** they matter when something is wrong, not
  on every glance. They are one small muted line, degrees with `°C`, watts
  rounded to whole `W`. Unknown values are omitted (no `null`, no `N/A`).
- **What it removes:** every `MiB` label, two-decimal watts, bare `36 C`, and
  the `fmt()` fallback that printed the literal string `null`.

## C. State badge (questions 2 and 3)

- **Why a word:** `▲●□⊘` encodes state in symbols that need a hidden legend.
  The badge is the word itself: `FREE` (no measured load), `BUSY` (measured
  memory or utilisation above the idle threshold), `SELECTED` (this is the
  card chosen for the next launch).
- **No invented state:** a card with no usable measurement gets no badge at
  all rather than a false `FREE`.
- **Occupancy is the backend's rule:** the badge calls the same
  `operators.is_occupied` used by the selection guard, so the word and the 409
  can never disagree.

## D. Last-hour sparkline (question 5)

- **Why this element:** "did the last run OOM?" is answered by the shape of the
  recent VRAM, not by a table. It is always the last hour regardless of the
  chart range, because it is a glance, not a chart.
- **Honest limits:** fewer than two samples draw nothing; the sparkline carries
  min/max/latest labels in GiB so it is readable without a tooltip.

## E. Selection with a consequence (questions 3 and 6)

- **Why this element:** the old row click set `aria-pressed` and a thin outline
  and nothing said what it meant. Selection now has a persistent note: which
  GPU, and what happens next.
- **The real consequence, stated truthfully:** the choice is saved in the
  operator state (`operator_state.json`), written to the audit trail
  (`gpu_select`), shown as `SELECTED` on the card, and the Overview attention
  line warns when that GPU is occupied. Nothing launches automatically:
  `launch_gpu.ps1` does not read the selection today, so the note must not
  claim it does. This limitation is recorded below instead of being papered
  over with copy that sounds like automation.
- **Occupied GPUs still need a confirm:** clicking a busy GPU returns 409
  `OccupiedGpuError`; the page shows the detail plus one explicit
  "Confirm occupied GPU N" button that re-posts with `confirm: true`. The
  gateway side is unchanged.

## F. History: range selector + annotated charts (question 5)

- **Why a range selector:** "just now", "this morning" and "yesterday" are
  different questions. 1 h / 6 h / 24 h are the three the stored history can
  answer. The selected range is server-side state in the request, so the page
  can re-render without client-side filtering or arithmetic.
- **Why per-GPU charts:** the card is the entity; one chart per card with two
  labelled series (VRAM used in GiB on the left, utilisation % on the right)
  answers "what happened on this card". Shared geometry is built in Python.
- **Why annotations:** a line that rises is only explainable if a run started
  then. The annotations come from the real event log (`start_annotate`,
  `stop_annotate`, `launch_gpu`, `release_gpu`, `resume_last_frame`, `cancel`,
  in both the legacy direct-action and the executed `action: execute, target: …`
  shapes). When no event falls in the range, no mark is drawn and the chart
  says so.
- **Never invent samples:** the source is `dashboard/gpu_history.jsonl` (the
  operator's stored samples, the same file the old chart read). A range with
  fewer than two samples gets a plain "Not enough data yet" placeholder with
  the reason, never a fake line. When the stored file is shorter than the
  requested range, the chart says how much history actually exists
  ("history covers 5.6 h of the last 24 h") instead of pretending to 24 h.

## G. The removed pieces

- **Raw sample table:** `ts host gpu MiB util VRAM W C` is the file's schema,
  not a user's question. Removed from the page; the data stays in the file and
  the charts.
- **Shape legend:** `▲●□⊘` plus a paragraph about GPU 0 and GPU 5. Removed;
  the badge is a word and availability is decided by the backend.
- **Watts/temp from the main line:** moved to the secondary line, rounded, with
  units.
- **Every `null` / `not_measured` / `MiB`-for-GiB output:** the renderer only
  prints strings the server built, and the server omits unknowns.

## J. Server-formatted view

- **Why:** formatting and aggregation are pure logic and belong where they can
  be unit-tested. `dashboard/compute.py` builds the whole page payload from the
  existing snapshots (hosts, history rows, events): host cards, GPU rows, VRAM
  geometry, badges, sparkline points, chart points/axes/annotations and
  placeholders. The renderer maps the payload to HTML and formats nothing.
  This mirrors `dashboard/overview.py` (slice 2), `dashboard/progress.py`
  (slice 3) and `dashboard/gpu_strip.py` (slice 1).
- **Contract:** a new read-only `GET /api/operator/compute?hours=1|6|24`
  returns the view. The existing `/api/operator/hosts`, `/api/operator/gpu/*`,
  connect/disconnect/select endpoints are unchanged.

## Data limitations recorded (not dropped silently)

- **Selection does not drive a launch.** `scripts/launch_gpu.ps1` hardcodes
  `GPUS=1,2` and reads no selection. The note therefore explains the real
  consequences (persisted preference, audit event, occupied warning) and says
  that nothing launches automatically.
- **No run events in the current event log.** `dashboard/events.jsonl` today
  contains only GPU probe events, so the live charts have no job annotations.
  The annotation builder is unit-tested and browser-tested with real-shaped
  events; none are invented for the live page.
- **`megabeast` has no usable GPU samples** in the stored history (the probe
  fails with an NVML driver mismatch), so its card is an honest empty state,
  not a fabricated row.
- **History is ~5.6 h, not 24 h.** `gpu_history.jsonl` holds 720 samples
  (the configured cap) covering about 5.6 hours; the 24 h range shows the real
  coverage in its note.
- **Chart x-axis is UTC clock time**, the timezone the samples are stored in.

## Tests

- **Unit** (`tests/dashboard/test_compute.py`): every formatter and every state
  - empty host, no sample, failed probe, partial card fields, multi-GPU, GiB
    rounding, age words, badge vocabulary, unknown badge, sparkline
    (<2 points, flat, rising), chart (<2 samples placeholder, real geometry,
    time-proportional x, annotations in/out of window, coverage note), event
    annotation shapes and range filtering, the composed payload and a
    banned-string guard.
- **API contract** (`tests/test_dashboard_app.py`): `/api/operator/compute`
  for each range, invalid range, host card fields, no banned strings, chart
  placeholder for megabeast, selection note after a real select, and the
  existing occupied 409 flow unchanged.
- **UI contract** (`tests/test_dashboard_shell_contract.py`,
  `tests/test_dashboard_ui_contract.py`): the Compute module renders the
  server view and formats nothing, owns only its endpoints, contains no
  `"null"` fallback, no `MiB`, no shape legend and no raw sample table; the
  strip contract from slice 1 is kept. Stale widget assertions are replaced by
  equivalent-or-stronger ones, never deleted to get green.
- **Real browser** (`tests/dashboard_compute_check.py`): drives `/compute` at
  1905×945 and 760×900, asserting host-card fields, GPU bar/values/badge/
  sparkline, the selection note and its consequence, range switching,
  annotations with a controlled payload, the occupied confirm flow (mocked
  POSTs only), the raw table and shape legend gone, banned strings absent, no
  horizontal overflow, contrast ≥ 4.5:1, plus the 11-route × 2-theme sweep.

## Evidence

### Files touched in this slice

New:

- `dashboard/compute.py` - the Compute page view: host cards, GPU rows, VRAM
  geometry, badges, sparklines, history charts, job annotations and every
  display string.
- `tests/dashboard/test_compute.py` - unit tests for every formatter and state
  (27 tests).
- `tests/dashboard_compute_check.py` - reusable Playwright evidence check.
- `docs/dashboard-compute-slice4.md` - this rationale and evidence.
- `reports/figures/dashboard-compute/` - before/after screenshots and
  measurements.

Modified:

- `dashboard/app.py` - the read-only `/api/operator/compute` endpoint.
- `dashboard/static/js/operator.js` - the strip owner only; the dense widget,
  its charts, sample table and shape legend are removed.
- `dashboard/static/js/pages/compute.js` - thin renderer of the server view;
  range switching, host actions, selection and the occupied confirm.
- `dashboard/static/css/shell.css` - Compute layout only (host cards, GPU rows,
  bar, badge, sparkline, charts); the retired widget selectors are removed.
- `tests/test_dashboard_app.py` - API contracts for `/api/operator/compute`
  (4 tests).
- `tests/test_dashboard_shell_contract.py` - the stale widget contracts are
  rewritten for the new architecture (strip kept, widget retired), never
  deleted to get green.
- `tests/dashboard_browser_check.py` - the Compute-specific sweep steps now
  drive the new page. This file already carried uncommitted slice-1 test
  updates in the working tree; they were extended, not reverted.

Deliberately untouched: `dashboard/routes.py`, `shell.js`, `tokens.css`,
`dashboard/gpu_strip.py`, `dashboard/operators.py`, every other page,
`.env`. `dashboard/gpu_history.jsonl` and `dashboard/operator_state.json` are
runtime state and are not committed.

### Method notes

- Baseline was captured on the running dashboard (port 8123) before any
  slice-4 edit; `/after` was captured after restarting uvicorn so the new
  Python module is loaded.
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does.
- Light and dark themes were both driven. Dark passed with the same counts and
  its own contrast minimum (7.36); it is not committed as a separate figure set,
  following slice 3.
- Controlled states are built by the real `dashboard/compute.py` from
  synthetic snapshots and fulfilled in the browser only; `/api/stream` is
  blocked so the live snapshot cannot overwrite a fixture, and every POST in
  the occupied flow is mocked (nothing reaches the action gateway or the
  operator state on disk).

### Before / after measurements (real state, light theme)

| Measure | Before @1905×945 | After @1905×945 | Before @760×900 | After @760×900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | 945 | 1032 | 1141 | 2062 |
| Host cards | 2 | 2 | 2 | 2 |
| Host state / age / meta as words | 0 / 0 / 0 | 2 / 2 / 2 | 0 / 0 / 0 | 2 / 2 / 2 |
| GPU rows | 0 | 2 | 0 | 2 |
| State badges (word) | 0 | 2 | 0 | 2 |
| VRAM bars | 0 | 2 | 0 | 2 |
| Last-hour sparklines | 0 | 2 | 0 | 2 |
| Range options (1 h / 6 h / 24 h) | 0 | 3 | 0 | 3 |
| Selection note with consequence | no | yes | no | yes |
| History charts | 2 (hidden legacy tiles) | 2 (per-GPU, dated 1 h window) | 2 | 2 |
| Raw 8-column sample table rows | 5 | **0** | 5 | **0** |
| Shape-legend elements (`▲●□⊘`) | 10 | **0** | 10 | **0** |
| `MiB` in the DOM | 6 | **0** | 6 | **0** |
| "no timestamped samples yet · updated …" contradictions | 2 | **0** | 2 | **0** |
| Visible `null` / `not_measured` / `NaN` / `undefined` | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Minimum measured contrast | 6.93 | 5.02 | 6.93 | 5.02 |

Reading the table: every removed surface is gone (raw table, shape legend,
MiB, the contradictory age copy), and every added surface is present at both
widths. Contrast stays >= 4.5:1 (the new minimum is the 10px uppercase
`CONNECTED` word at 5.02). The page is 87px taller at desktop and stacks at
760px because it now shows host cards, GPU rows and two charts instead of
hiding the detail behind a 360px scroll box and a closed disclosure - the old
page was *shorter* by hiding content, which is not a win.

Note on the baseline: at capture time the hosts' latest probes had failed, so
the old widget showed zero GPU rows; the GPU-row measures therefore compare
"nothing usable rendered" to "two formatted rows from the stored samples".

### Test output

```
python -m pytest tests -k dashboard -q
561 passed, 1 skipped, 1126 deselected, 1 warning in 9.12s

python -m pytest tests/dashboard -q
224 passed, 1 skipped, 1 warning in 4.49s
```

The full suite was also run: `1683 passed, 4 skipped, 1 failed` - the one
failure is `tests/test_three_class_context_probe.py::test_measure_records_the_real_prompt_token_count`,
an unrelated pre-existing flake (it passes in isolation: `2 passed in 1.33s`);
no slice-4 file is involved.

```
python tests/dashboard_compute_check.py --label after --expect-slice4
[after/desktop] real overflow=False w=1905/1905 h=1032 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'MiB': 0} mibDom=0 contradiction=0 hosts=2 gpuRows=2 charts=2
[after] range switch OK: 6 h / 24 h / 1 h each requested, pressed and re-titled
[after/narrow] real overflow=False w=760/760 h=2062 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'MiB': 0} mibDom=0 contradiction=0 hosts=2 gpuRows=2 charts=2
[after] controlled state OK: SELECTED/BUSY badges, selection note, started/stopped annotations
[after] occupied flow OK: 409 -> confirm -> POST confirm=true, all mocked
wrote reports/figures/dashboard-compute/after/after-measurements.json
```

```
python tests/dashboard_browser_check.py --routes-only
...
collapse OK @1440px: strip clear of title/nav, panel visible in both states
hero spacing OK: content starts 42 px under the title
charts OK: 16 axis labels, one 2-item legend, VRAM+util series
collapse OK @800px: strip clear of title/nav, panel visible in both states
checking route / ... checking route /controls
browser check OK: 11 routes x 2 themes
```

### Screenshots

- Before: `reports/figures/dashboard-compute/before/before-desktop.png`,
  `before/before-narrow.png`, `before/before-measurements.json`
- After: `reports/figures/dashboard-compute/after/after-desktop.png`,
  `after/after-narrow.png`, `after/after-measurements.json`
- Controlled state (SELECTED/BUSY + job annotations):
  `after/after-state-controlled-desktop.png`
- Dark theme verification (not committed): `after-dark/after-dark-*.png`,
  `after-dark/after-dark-measurements.json`

### Decisions made against the data (reported, not silently dropped)

- **Selection does not drive a launch.** `scripts/launch_gpu.ps1` hardcodes
  `GPUS=1,2`; nothing reads `operator_state.json`'s selection. The note says
  "selected for the next launch" but explains only the real consequences
  (persisted preference, audit event, occupied warning on Overview) and says
  nothing launches automatically. Wiring the selection into the launch script
  would change real action behaviour and is outside this slice.
- **No job events in the live log.** `dashboard/events.jsonl` currently holds
  only GPU probe events, so live charts carry no annotations (the chart says
  "No job events in this range"). The annotation builder is unit-tested with
  both event shapes and browser-tested with a real-shaped fixture.
- **`megabeast` has no usable GPU samples** (its probe fails with an NVML
  driver mismatch), so its card shows "The last probe returned no GPU rows."
  instead of invented rows.
- **History covers ~5.6 h, not 24 h.** The stored file is capped at 720
  samples; the 24 h charts state their real coverage ("history covers 5.6 h of
  the last 24 h") rather than pretending.
- **x-axis is UTC clock time**, the timezone the samples are stored in.

### Acceptance checklist

- [x] Host card: name, address, connect state, user, last sample age in plain words, Connect/Disconnect.
- [x] Per GPU: `GPU 0 · RTX A5000`, VRAM bar (used/total GiB, free labelled inside), util, `36°C · 20W` secondary, FREE/BUSY/SELECTED badge, last-hour sparkline.
- [x] GPU row click selects; a visible "selected for next launch" note explains the consequence.
- [x] 1 h / 6 h / 24 h selector; each range is requested from the server and re-titles the per-GPU VRAM/util charts.
- [x] Job annotations from real events, in both recorded shapes; honest "no job events" when none exist.
- [x] Occupied GPUs still require confirmation (`OccupiedGpuError` -> 409 -> explicit confirm), proven with mocked POSTs.
- [x] Raw 8-column sample table, shape-only legend, main-line watts/temp and every `null`/`not_measured`/`MiB` output removed.
- [x] Real history only (`gpu_history.jsonl`); thin ranges show an honest placeholder with the reason and real coverage.
- [x] Pure formatting/aggregation in `dashboard/compute.py`, unit-tested; the JS renderer formats nothing.
- [x] Both required pytest gates green; the 11-route × 2-theme sweep passes.
- [x] No horizontal overflow at 1905×945 or 760×900; key text contrast >= 4.5:1 in both themes.

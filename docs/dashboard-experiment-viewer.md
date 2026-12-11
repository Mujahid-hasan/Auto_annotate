# Experiment viewer - owner feedback round 2: rationale and evidence

Branch `feat/whole-frame-auto-annotation`. Scope: the Experiment page (`/experiment`, P1),
the run detail page (`/experiment/run?run=<id>`, P2) and their read API. The owner's
feedback round 2 (2026-12-11) is the source; every interpretation is recorded below.

The supporting rules are the redesign brief `docs/dashboard-ux-review.md` (§2, §4, §5, §7,
§11), the sidecar contract `docs/experiments/run-sidecars.md`, the service contract
`docs/experiments/services.md`, and the accepted sidecar-overlay slice
`docs/dashboard-sidecar-overlays.md` (its overlay work must not regress).

## 1. What the owner asked, and how it is interpreted

| # | Owner's words (condensed) | Interpretation / decision |
|---|---|---|
| 1 | Run names alone make no sense; show each run's time ("6 p.m.") | Every run row shows a local-time label next to its name. `run.json.started_at` is UTC; the label is converted to the dashboard host's local time (`Astimezone`), because the owner reads it on that machine. On this host (UTC+6) `2026-12-11T12:08:37Z` is "11 Dec 2026, 6:08 p.m." - exactly the owner's example. A run without a timestamp says "time not recorded". |
| 2 | Group runs of the same experiment; the list should show EXPERIMENTS, not runs | An **experiment** is the identity a run belongs to, derived from real `run.json` fields: **arm + split** (arm = the pipeline configuration A0-A5, split = the dataset partition pilot/sealed). Runs of one experiment are nested under one row; the list is one row per experiment. Arm and split are never guessed: an absent field becomes "unknown". |
| 2 | Clicking an experiment shows the stages it has been through | Expanding an experiment fetches its staged narrative: the recorded stages in pipeline order, each with a plain-language description, the real settings recorded in that experiment's newest run, and any definition the docs give. Stages that no run recorded are named in one "Not recorded" line - never blank. |
| 3 | A run detail should describe what the experiment does ("tightening the box") | Each stage card starts with one sentence of what the stage does (e.g. tighten: "Refines a detector box onto the object itself with SAM3 - the box gets tighter"). The run header also carries a one-line purpose built from the recorded stage names. |
| 4 | Zoom works, panning does not; add fit-to-window | The drag handler now runs at every scale (not only when zoomed), calls `preventDefault` on pointer down/move, captures the pointer and disables native image drag, so dragging pans the image instead of scrolling the page. Controls become: Zoom out, Zoom in, Fit to window, 100%, plus the live zoom %. |
| 5 | Boxes are too wide/cluttered; per-category show/hide | One compact toggle row per tab. Every drawn layer has a toggle with its real count: ground truth; accurate / position / class / extra / missed / not judged; verify kept / dropped. Toggling hides that layer in the SVG. |
| 6 | Exactly two tabs: Ground truth and Current experiment result | Two tabs, labelled "Ground truth" and "Experiment result". No third tab. The recorded-boxes panel below is not a tab: it is collapsed secondary detail. |
| 7 | Slicing windows on the image are confusing - remove them | Done, then refined by owner round 2b: tile windows are a toggleable layer, OFF by default (thin grey dashes, count shown); they are never drawn unsolicited. The tiling plan remains in the tile stage card and the collapsed panel. |
| 8 | Recorded boxes and stats below the image collapsed by default | The tiling plan, verify rows, outcome rows, filters and notes live in a `<details>` that is closed on load, summarised by the recorded counts. |
| 9 | Staged view with descriptions, settings and definitions | Stage cards in pipeline order (`tile → detect → nms → tighten → verify → find_all → track → fuse`). Settings come only from recorded artifacts (summary `stage_ms`, last prediction's `stages`, `tiles.jsonl` tile size/overlap/windows, `verify_boxes.jsonl` kept/dropped/reasons, `run.json.services`). Definitions are quoted from the docs (sidecar contract fields, the checker's own per-class questions) with their source named. |
| 10 | Per-image summary; mismatches all under "wrong", grouped | The summary sentence has the owner's shape: "Ground truth has N objects; you proposed M - X accurate, Y with clearly different box positions, Z with a different class, W missed, V extra." Matching is greedy one-to-one at IoU 0.5. Wrong sub-kinds: **position** (same class, 0.1 <= IoU < 0.5), **class** (different class, IoU >= 0.1), **missed** (gold unmatched by a final box), **extra** (prediction matching nothing). A prediction of a class the humans did not annotate is "not judged", never wrong. |
| 11 | Question every element: purpose, alignment, benefit | Section 2 is the element ledger: every current element is kept with its job, changed, or removed with the reason. |
| 12 | No Experiment entry in the sidebar - add it via the manifest | `dashboard/routes.py` (the one manifest) already carries the Experiment group with "Experiment runs" and "Compare arms"; the running process on :8123 predates it and served an old nav. After restarting this session's :8124 instance the group appears. Nothing is added outside the manifest; the browser check asserts the rail entry. |
| 13 | There must be an explicit on/off toggle for the tiling windows | Tiling is a real overlay layer: thin grey dashed outlines, a toggle with its count in the toggle row of both tabs, OFF by default. It is never drawn unsolicited. |
| 14 | Two legends conflict (class colours vs decision colours); make ONE legend: colour = class, line style = source/decision | The PNG preview is now served plain (`?plain=1`) so its class legend is gone, and the decision legend under the image is replaced by one legend: colour = class (person rose, telehandler emerald, mixer violet), line style = source/decision (solid kept, dash-dot wrong, dashed ground truth, dotted discarded, grey grid tiling). |

## 2. Element ledger

Format: element - the user question it answers - why it stays/changes - what it replaces or removes.
Elements are grouped by page. "Remove" entries are deleted from the page.

### 2.1 Experiment list (`/experiment`)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| P1-1 | Page lede | keep | "What is this page?" | One sentence states the page's job. | - |
| P1-2 | KPI band: active runs, GPU-hours this week, best sealed micro-F1 | keep | "Is anything running, what did it cost, how good is the best arm?" | Three at-a-glance numbers, each one a different axis (activity, cost, quality). | - |
| P1-3 | Arm filter select | remove | - | The grouped list is already one row per arm; a filter over the same field duplicates the grouping and adds a control with no unique job. | - |
| P1-4 | Split filter select | remove | - | Split is part of each experiment's identity ("A5 · pilot"), so it is a heading, not a filter. | - |
| P1-5 | Compare arms link | keep | "Which arm is best overall?" | The one route to the Pareto/quality page. | - |
| P1-6 | Flat 11-column runs table | replace | "Which experiments exist and what happened in each?" | A flat table of runs is a log, not an experiment list; the owner asked for experiments with runs nested. | The flat table (and its Arm/Split/Progress columns: the group heading carries arm and split, frames carry progress). |
| P1-7 | Experiment row (one per arm·split) | add | "Which experiment is this and when did it last run?" | Shows the experiment name, a "current" marker (the experiment of the newest run - the only "current" the data can prove), the recorded stage chain, run count, latest status and latest local time. | The first column of the old table. |
| P1-8 | Nested run row | add | "Which run of this experiment was that, and when?" | Short run id (link to P2) + local start time + status + frames + wall + GPU + ETA + stage + exit, wrapping instead of a wide table. | The old table's remaining columns. |
| P1-9 | Staged narrative (on expand) | add | "What has this experiment been through?" | Stage cards in pipeline order (see 2.3) built from the experiment's newest run. | - |
| P1-10 | URL selection `?experiment=<key>` | add | "Can I share/reload the open experiment?" | The expanded experiment is written to the URL and restored on load; run links stay `?run=`. | Client-only state that vanished on reload. |

### 2.2 Run detail (`/experiment/run?run=<id>`)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| P2-1 | Header (id, arm/split/status tags, 9 stats, progress) | keep | "Which run is this, how far along, did it finish?" | Identity + the live state; every stat is a recorded field. | - |
| P2-2 | Purpose sentence | add | "What does this experiment do?" | One line from the recorded stages ("detects in tiles, verifies each box, ..."). | - |
| P2-3 | Frame inspector purpose line | keep (edited) | "Why is there an image here?" | States the frame viewer's job. | - |
| P2-4 | Frame selector | keep | "Which frame?" | One selection drives image, overlay and summary. | - |
| P2-5 | Preview viewport (image + SVG overlay) | keep | "What happened on this frame, in place?" | Provenance is spatial; overlay geometry is in the frame's pixel space. | - |
| P2-6 | Zoom % readout | keep | "How zoomed am I?" | Live state of the view. | - |
| P2-7 | "Reset view" button | replace | "Get back to a sane view" | Zoom in / Zoom out / Fit to window / 100% cover the four real intentions; "reset" hid two of them. | Reset view. |
| P2-8 | Hint "scroll to zoom · drag to pan" | keep | "How do I use this?" | One line, only until the gestures are learned. | - |
| P2-9 | Legend list (5 swatches) | replace with ONE legend | "What do the colours and lines mean?" | Owner round 2b: the old page had two legends that disagreed (class colours vs decision colours). There is now one legend: colour = class (person, telehandler, mixer), line style = source/decision (solid kept, dash-dot wrong, dashed ground truth, dotted discarded, grey grid tiling). | The duplicate class legend in the PNG and the decision legend under the image. |
| P2-10 | Tile-window overlay on the image | keep as a toggle, OFF by default | "Which tiles did the detector look at?" | Owner round 2 first said the slicing grid confuses (hide it), then asked for an explicit on/off toggle. It is now a real layer, thin grey dashed, off by default, with a count in the toggle row; the tiling plan also stays in the tile stage card and the collapsed panel. | The always-on tile rectangles. |
| P2-11 | Verify kept/dropped overlay | keep | "What did the checker do?" | Kept (solid green) and dropped (dashed red) boxes are the only record of discarded boxes; they are now layers with toggles. | - |
| P2-12 | Final prediction overlay | keep | "What did the run output?" | Now classified against gold (accurate / position / class / extra). | - |
| P2-13 | Gold overlay | keep | "What is the truth?" | Moved into the Ground truth tab; drawn dashed. | - |
| P2-14 | Two tabs: Ground truth · Experiment result | add | "Truth or result?" | Owner item 6. Exactly two; each tab owns its toggles and summary. | One mixed overlay. |
| P2-15 | Toggle row per tab | add | "Hide the clutter I do not need" | Owner item 5; each toggle is a real layer with a real count. | - |
| P2-16 | Per-image summary line | add | "How did this frame score?" | Owner item 10's sentence with real counts (see §4). | - |
| P2-17 | Recorded boxes and stats panel | change: collapse into `<details>` | "Why was this box kept or dropped?" | Owner item 8: the diagnostic detail exists but is closed on load; the summary carries the counts. | The always-open sidecar panel. |
| P2-18 | Standalone checker-definitions section | remove (moved) | "What did the checker ask?" | The definition belongs to the verify stage card; the existing "checker definition" links keep working by targeting the same ids inside it. | The separate section. |
| P2-19 | Stage pipeline chips | replace | "What stages are there and what do they do?" | The chips said only a name and a state; stage cards add the job, the settings and a preview. | The pipeline chip strip. |
| P2-20 | Stage recorded table (samples / span / first / last) | remove | - | The page itself said the span is not the stage cost; the summary totals are the real number and live in the cards. | - |
| P2-21 | Stage counts table (last frame) | fold into stage cards | "What did this stage see and keep on the last frame?" | In  → out / detail / ms is per stage; one table per stage card. | - |
| P2-22 | Stage totals table | fold into stage cards | "What did this stage cost in total?" | Total + per-frame ms per stage card. | - |
| P2-23 | Hardware cards GPU / RAM / CPU | keep | "What did it run on / did it hit a limit?" | Three live readings of the machine doing the work. | - |
| P2-24 | Disk card | remove | - | The dashboard drive's free space is not a fact about the run; it belongs to the Compute/System pages. | The disk hardware card. |
| P2-25 | GPU utilisation/VRAM chart | keep, conditional | "Did it use the GPU and how much?" | Real data when the run recorded GPU samples; hidden when it did not (no chart without data). | - |
| P2-26 | GPU temperature chart | keep, conditional | "Was it hot?" | Same rule. | - |
| P2-27 | Throughput chart | keep | "How fast?" | Frames/min derived from real frame indices and times. | - |
| P2-28 | Per-class recall chart | remove | - | It has no data source in this API (the page admitted it), and quality already lives on Compare; an empty chart with an excuse is noise. | The recall chart and its compare fetch. |
| P2-29 | Metrics tables (GPU/wall totals, per-class candidates/accepted) | keep | "What did the run total, per class?" | The only per-class candidate/accepted view. | - |
| P2-30 | Log and raw details (`<details>`) | keep | "Why did it do that?" | Already collapsed; the diagnostic tail. | - |

### 2.3 Stage card (shared by P1 expand and P2)

| Element | User question | Why |
|---|---|---|
| Stage title + state | "Which stage is this, did it run?" | Pipeline order; state is `recorded` or `not recorded`. |
| One-sentence description | "What does it do?" | Plain language, e.g. "the box gets tighter". |
| Real settings | "How was it configured?" | Only recorded values: ms total/per frame, tile size/overlap/windows, boxes kept/dropped/reasons, service endpoints. A stage with nothing recorded says so. |
| Preview | "Show me one bit of it" | Tile plan mini-grid from real windows; count chips for the other stages. Only where data exists. |
| Definition (`<details>`) | "What does the doc define?" | Quoted contract text with its source file; for verify also the checker's per-class questions. |
| Not-recorded line | "Why is this stage missing?" | Names every stage with no record instead of leaving a blank. |

## 3. Where the logic lives (thin renderer rule)

- `dashboard/experiment_view.py` (new, pure): time labels, experiment keys and grouping,
  stage ordering/descriptions/settings/previews, purpose line. No I/O.
- `dashboard/outcomes.py` (extended, pure): box classification (accurate / position /
  class / extra / missed / not judged), per-category counts, the owner-shaped summary
  sentence, toggle definitions. Reuses its own `iou`/`normalize_box`.
- `dashboard/experiment_api.py`: the two new experiment-list endpoints and the extra
  fields in the existing detail/outcome payloads. Every display string is built by the
  pure modules; the JS prints it.
- `dashboard/static/js/pages/experiment.js` and `experiment_run.js`: DOM and SVG only.
- `dashboard/static/css/experiment.css`: the page's own stylesheet.

## 4. Box classification rules (exact)

Inputs: the frame's final predictions (`predictions.jsonl`, last row wins) and the gold
boxes (`gold_annotation.json` references, status good and drawn). Greedy one-to-one:

1. same class, IoU >= 0.5 → **accurate** (matched gold is consumed);
2. same class, 0.1 <= IoU < 0.5 → **position** (box is on the object, not tight enough);
3. different class, IoU >= 0.1 → **class** (right place, wrong label);
4. a class the gold manifest marks `unannotated` (and no gold box of it) → **not judged**;
5. anything left → **extra**;
6. gold left unmatched → **missed**.

IoU 0.5 is the repository's matching threshold (`outcomes.IOU_THRESHOLD`); 0.1 is the
"clearly the same object" floor below which an overlap is coincidence, not a box error.
The summary counts only final predictions; verify-only boxes are drawn and toggled as
kept/dropped but never counted as accurate or wrong (they are not the run's output).
When gold is unavailable the tab still lists the boxes but says they are not scored.

## 5. Files touched

New:

- `dashboard/experiment_view.py` - pure experiment identity/grouping, local-time
  labels, stage order/descriptions/settings/previews, purpose line.
- `tests/dashboard/test_experiment_view.py` - unit tests for every rule above.
- `tests/dashboard_experiment_viewer_check.py` - the Playwright evidence check
  (real page + controlled fixtures at 1905x945 and 760x900).
- `tests/test_dashboard_experiment_viewer_contract.py` - UI contracts for the
  grouped list, the two-tab viewer, the one legend and the manifest nav.
- `docs/dashboard-experiment-viewer.md` - this rationale and evidence.
- `reports/figures/dashboard-experiment-viewer/` - before/after screenshots and
  the measurement JSONs.

Modified:

- `dashboard/outcomes.py` - the right/wrong classifier (`classify_predictions`),
  the summary sentence (`match_summary`) and the two-tab view
  (`build_match_view`, with the one legend and the tiling layer).
- `dashboard/experiment_api.py` - `/api/experiment/experiments`,
  `/api/experiment/experiments/{key}`, the staged narrative in the run detail,
  the `match` block in the outcomes endpoint, `?plain=1` on the preview and the
  plain preview URL in the sidecar view.
- `dashboard/static/js/pages/experiment.js` - the grouped experiment list.
- `dashboard/static/js/pages/experiment_run.js` - the frame viewer (tabs,
  toggles, summary, one legend, pan/fit/zoom) and the stage cards.
- `dashboard/static/js/experiment.js` - the shared stage-card and legend
  renderers.
- `dashboard/static/css/experiment.css` - the page's own styles for the new
  elements (nothing in `shell.css` / `tokens.css`).
- `dashboard/README.md` - the new endpoints and supporting modules.
- `tests/dashboard/test_outcomes.py`, `tests/dashboard/test_experiment_api.py`,
  `tests/dashboard/test_sidecars_api.py` - new assertions for the classifier,
  the group endpoints and the plain preview (no assertion deleted).
- `tests/dashboard_browser_check.py` - the experiment P1/P2 assertions follow
  the redesigned page; the fallback check proves the detail-driven re-render.
- `tests/dashboard_sidecars_check.py` - the sidecar browser check follows the
  new viewer DOM (panel rows, tabs, match boxes) instead of the removed
  tile/verify overlay classes.
- `tests/test_dashboard_sidecars_contract.py` - scoped to the new
  recorded-view section; equivalent-or-stronger assertions.

Deliberately untouched: `scripts/annotation/` (the pipeline side, owned there),
`dashboard/operators.py`, `dashboard/compute.py`,
`dashboard/static/js/pages/compute.js`, `dashboard/config.py`,
`scripts/gpu_agent*`, `dashboard/routes.py` (the manifest already has the
Experiment group), `dashboard/static/css/shell.css`, `tokens.css` and every
other page. The other entries in `git status` are concurrent sessions' work
and are not part of this change.

## 6. Evidence

### Method notes

- Baseline captured on this session's instance (port 8124) at HEAD before any
  edit, after restarting it so the manifest's Experiment nav entry was loaded;
  `:8123` was never touched. The owner's "no Experiment entry" was the stale
  process, not a missing manifest entry - `dashboard/routes.py` already lists
  the group at HEAD.
- The dashboard on 8124 was restarted again after the backend changes so the
  new Python modules are loaded; static JS/CSS are served from disk.
- The chrlauncher Chromium path is stale on this machine, so every browser
  check uses the installed ungoogled-chromium build, exactly like
  `tests/dashboard_browser_check.py`.
- Controlled states are fabricated run directories served by an in-process
  dashboard; every number is produced by the real Python modules. No real run
  or dataset is modified.
- The real runs in this checkout predate some sidecars, so the live page shows
  the honest "not recorded" notes; the full viewer states are proven on the
  controlled fixtures.

### Test output (verbatim)

```
python -m pytest tests -k dashboard -q
1028 passed, 1 skipped, 1235 deselected, 1 warning in 20.22s

python -m pytest tests/dashboard -q
579 passed, 1 skipped, 1 warning in 5.21s
```

### Browser checks (verbatim)

`python tests/dashboard_experiment_viewer_check.py --label after --expect-viewer`

```
[after/real-list/desktop] overflow=False w=1905/1905 h=1420 groups=5 runs=11 stages=6 times=['12 Dec 2026, 12:37 a.m.', '11 Dec 2026, 2:35 p.m.', '11 Dec 2026, 12:52 p.m.'] banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real-run/desktop] overflow=False w=1905/1905 h=2216 tabs=['Ground truth', 'Experiment result'] toggles=2 boxes=34 recordedOpen=False banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real-list/narrow] overflow=False w=760/760 h=2642 groups=5 runs=11 stages=6 times=['12 Dec 2026, 12:37 a.m.', '11 Dec 2026, 2:35 p.m.', '11 Dec 2026, 12:52 p.m.'] banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real-run/narrow] overflow=False w=760/760 h=3370 tabs=['Ground truth', 'Experiment result'] toggles=2 boxes=34 recordedOpen=False banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/fixture/desktop] OK: 2 experiments grouped + timed, staged drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, missing sidecars
[after/fixture/narrow] OK: 2 experiments grouped + timed, staged drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, missing sidecars
wrote reports\figures\dashboard-experiment-viewer\after\after-measurements.json
```

`python tests/dashboard_browser_check.py --experiment-only`

```
experiment pages OK: nav links, P1 grouped experiment list with run times + staged drill-down, P2 GPU card %/GB/°C + SVG chart + two-tab viewer with toggles/summary/pan/fit + collapsed recorded panel + definitions, P3 Pareto SVG + named quality checks
fallback OK: probe kept the GPU card live, panels followed the detail, pollers stopped after the run ended
```

`python tests/dashboard_sidecars_check.py --label recheck --fixture-only`

```
[recheck/fixture/desktop] OK: two tabs, one legend, classified boxes, verify styles, filters, reply, missing sidecar, unserved image, frame switch
[recheck/fixture/narrow] OK: two tabs, one legend, classified boxes, verify styles, filters, reply, missing sidecar, unserved image, frame switch
```

Route sweep: `python tests/dashboard_browser_check.py --routes-only --base http://127.0.0.1:8124`
reaches every route but aborts on `/compute`:

```
playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 30000ms exceeded.
Call log:
  - waiting for locator(".compute-chart svg.compute-svg") to be visible
```

This is environmental and unrelated to this change: the compute page's history
chart has no samples in the last 24 h on this machine
(`/api/operator/compute?hours=24` returns `samples=0` for every GPU - the stored
`gpu_history.jsonl` ends more than a day ago), and `compute.js` is owned by
another session and untouched here. The experiment routes are walked by the
dedicated check above at both viewports.

### Before / after measurements

Real page, light theme. "Before" is HEAD before this change (the owner's build);
"after" is the final build. The after list capture has one experiment expanded,
so page heights are not directly comparable - the structural counts are.

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| Experiment page `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | **880 / 760 (overflow)** | **760 / 760** |
| Experiment page height | 945 | 1420 (one experiment expanded) | 1681 | 2642 (one expanded) |
| Flat runs table / runs rows | 1 / 10 | 0 (removed) | 1 / 10 | 0 |
| Experiment groups / nested runs | 0 / 0 | 5 / 11 | 0 / 0 | 5 / 11 |
| Arm + split filter selects | 2 | 0 (removed: the grouping is the filter) | 2 | 0 |
| Run page height | 5015 | 2216 | 7315 | 3370 |
| Tabs | 0 | 2 | 0 | 2 |
| Overlay toggles | 0 | 2 (Ground truth, Tiling windows) | 0 | 2 |
| Tile windows drawn by default | 96 | 0 (toggle, off) | 96 | 0 |
| Boxes drawn on the image | 33 verify boxes (plus the PNG's own boxes) | 34 match boxes (ground truth tab) | 33 | 34 |
| Legends | 2 (PNG class legend + decision legend) | 1 (8 entries: 3 class colours + 5 styles) | 2 | 1 |
| Stage chips / tables | 8 chips + 3 tables | 7 stage cards (real run) | same | 7 |
| Recorded boxes and stats | always open | collapsed on load | open | collapsed |
| Hardware cards | 4 (incl. Disk) | 3 (GPU, RAM, CPU) | 4 | 3 |
| Charts drawn | 3 (one empty recall chart) | 1 (throughput: this run recorded no GPU samples) | 3 | 1 |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Key-text contrast (minimum measured) | not measured in this baseline | **6.93** (`.exp-frame-pick`) | not measured | 6.93 |
| Nav entries | 14 | 14 | 14 | 14 |

The narrow experiment page overflowed by 120 px before (the 11-column table);
after the grouped list it is exactly 760/760. The run page lost ~2 800 px of
height at desktop and ~3 900 px at narrow because the recorded detail is
collapsed, the slicing grid is off and the empty recall chart is gone.

### Controlled states (fixture, real Python modules, both viewports)

| State | Asserted rendering |
|---|---|
| Grouped list | 2 experiments (`A3 · pilot`, `A5 · pilot`) in newest-first order; the A3 group nests 2 runs; each run shows its local time label; `?experiment=a3-pilot` reopens the group on reload |
| Drill-down | stage cards in pipeline order, non-empty descriptions, tile mini-preview with exactly the recorded windows, verify definition with the checker's question |
| Two tabs | exactly 2: "Ground truth", "Experiment result" |
| Classification | summary "Ground truth has 4 objects; you proposed 4 - 1 accurate, 1 with clearly different box positions, 1 with a different class, 1 missed, 1 extra"; one rect per category; toggles with those counts |
| Toggles | unchecking Accurate hides its boxes; Tiling windows is unchecked by default, checking it draws the 2 thin grey tile rects |
| Box geometry | computed style: `fill: none`, `stroke-width: 1.5px`, `vector-effect: non-scaling-stroke`; tiles 1 px, dashed, translucent |
| Pan | after two zoom-ins a mouse drag changes the frame transform and `window.scrollY` does not change; a drag at 100% also does not scroll |
| Fit | the tall frame's fitted scale is < 1 and `frame height × scale <= viewport height` |
| Recorded panel | closed on load; opening shows the per-box outcome rows |
| Missing data | a frame with no sidecars shows "not recorded" for tiling and verify; a run without sidecars shows the stage "Not recorded" line |

### Screenshots

- Before: `reports/figures/dashboard-experiment-viewer/before/before-experiment-{desktop,narrow}.png`,
  `before-run-{desktop,narrow}.png`, `before-measurements.json`.
- After (real page): `after/after-real-list-{desktop,narrow}.png`,
  `after/after-real-run-{desktop,narrow}.png`.
- After (controlled): `after/after-state-list-*`, `after-state-run-*`,
  `after-state-viewer-*`, `after-state-boxes-*` (the boxes at fit-to-window),
  `after-measurements.json`.

### Decisions against the data (reported, not silently dropped)

- **Group identity is arm + split.** `run.json` records no workflow or dataset
  name; arm (the pipeline configuration) and split (the dataset partition) are
  the real identity fields. A missing field groups under "unknown".
- **"current" means the experiment of the newest run**, because nothing in the
  artifacts marks one as current. It is derived and labelled.
- **The experiment detail describes its newest run.** Stage settings are read
  from that run's artifacts; older runs are listed and open their own detail.
  Summing stage times across runs would invent a number.
- **Stage settings are only what was recorded.** Run artifacts do not store the
  arm config (tile size is only in `tiles.jsonl`; thresholds are not recorded
  at all), so a missing setting is simply absent - never a default.
- **The summary counts final predictions only.** Verify-only boxes are drawn
  and toggled as kept/dropped but never counted as accurate or wrong: they are
  not the run's output. A dropped box that overlaps a gold object leaves that
  object "missed", which is the honest reading.
- **"Not judged" is not wrong.** A prediction of a class the humans marked
  `unannotated` on that frame has no truth to compare with; it is its own small
  count (the existing outcome list already made this distinction).
- **Position floor 0.1.** Overlaps below it are coincidence, not a box-position
  error; the threshold is named and tested.
- **Filters stay server-side for the recorded rows only.** The image layers are
  owned by the toggles, so a class filter narrows the diagnostic list without
  silently changing the picture.
- **The PNG preview is plain in the viewer (`?plain=1`).** The SVG is the one
  box renderer; a boxed PNG underneath it would double every box and bring back
  the second legend. The boxed preview remains the endpoint's default.
- **The tiling grid is a toggle, off by default.** Thin grey dashes, count in
  the toggle, never drawn unsolicited.
- **One legend.** Colour = class, line style = source/decision; the class
  legend baked into the PNG is gone from the viewer because the PNG is plain.

### Owner-feedback map

| # | Item | Status |
|---|---|---|
| 1 | Runs show their time | Done - local-time label beside every run name (and per group). |
| 2 | Group by experiment; list experiments; click shows stages | Done - one row per arm·split, runs nested, staged narrative on expand, URL-addressable. |
| 3 | Run detail describes what the experiment does | Done - per-stage plain sentences + a purpose line from the recorded stages. |
| 4 | Panning broken; add fit-to-window | Done - pan works at every scale without scrolling the page; Fit to window added. |
| 5 | Box clutter; per-category show/hide | Done - toggle per layer with counts, thin outlines. |
| 6 | Exactly two tabs | Done - Ground truth / Experiment result. |
| 7 | Slicing windows confusing | Done - a thin grey layer, off by default, with an explicit toggle (owner round 2b). |
| 8 | Recorded boxes/stats collapsed | Done - `<details>` closed on load. |
| 9 | Staged view with descriptions, settings, definitions | Done - stage cards in pipeline order; documented definitions quoted with their source. |
| 10 | Per-image summary with mismatch kinds | Done - the owner-shaped sentence with real counts; wrong grouped into position/class/missed/extra. |
| 11 | Question every element | Done - the ledger in §2 keeps, changes or removes every element with its job. |
| 12 | Sidebar Experiment entry via the manifest | Already in `dashboard/routes.py`; the stale running process did not show it. After restart the rail lists it (browser-asserted). No third source of truth added. |
| 13 | Explicit tile on/off toggle | Done - toggle in both tabs, off by default. |
| 14 | One coherent legend (colour = class, style = source/decision) | Done - one legend of 8 entries; the conflicting class legend in the PNG and the decision legend are gone. |

### Acceptance checklist

- [x] Experiment list grouped one row per experiment, runs nested, each run
      labelled with its name and local start time.
- [x] Group key derived from real fields (arm + split), collapsible groups,
      URL-addressable selection.
- [x] Experiment detail staged in pipeline order with descriptions, real
      settings, previews where data exists and the docs' definitions.
- [x] Missing stages/fields say "not recorded", never blank or `null`.
- [x] Frame viewer: working drag pan (page does not scroll), zoom in/out,
      fit-to-window, 100%.
- [x] Per-category toggles (ground truth, accurate, position, class, extra,
      missed, not judged, verify kept/dropped, tiling off by default).
- [x] Exactly two tabs; result boxes right/wrong with the wrong kinds.
- [x] Summary line with real counts; recorded boxes/stats collapsed.
- [x] Sidebar Experiment entry comes from the manifest.
- [x] Pure grouping/time/stage/classification logic in Python, unit-tested;
      the JS renderer stays thin (contract-tested).
- [x] Both required pytest gates green; no assertion deleted to get there.
- [x] Real-browser DOM assertions at 1905x945 and 760x900 with
      `scrollWidth === clientWidth`, contrast >= 4.5:1 and no banned strings.
- [x] Thin box outlines proven by computed style and a screenshot.


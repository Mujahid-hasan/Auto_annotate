# Experiment results viewer - owner feedback round 3: rationale and evidence

Branch `feat/whole-frame-auto-annotation`. Scope: the experiment run page
(`/experiment/run?run=<id>`, P2), its frame viewer, and the experiment detail
narrative on `/experiment` (P1). This builds on the accepted slices
`1c5a3a9` (grouped experiments, staged narrative, two-tab viewer, unified
legend) and `f107730` (experiment nav, zoom/pan inspector, box outcomes,
checker definitions).

The owner's round-3 note (2026-12-12) is the source. It is condensed here and
every interpretation is recorded; nothing is paraphrased into a feature the
data cannot back.

## 1. What the owner asked, and how it is interpreted

| # | Owner's words (condensed) | Interpretation / decision |
|---|---|---|
| 1 | The run page no longer shows the experiment output images; the ten image results are gone. Restore the result image gallery. | A run has one result image per manifest frame - the real runs in this checkout have exactly ten frames - and the page only ever showed one at a time through a `<select>`. A gallery of every frame's result image returns, and clicking a thumbnail selects that frame in the viewer. |
| 2 | An experiment goes through stages in order; clicking it should list them - ideally as tabs above the image - and a stage tab shows that stage's output. Each stage states its purpose in one line. | A stage strip above the image, in the run's own recorded pipeline order, one tab per stage. The active tab prints the stage's one-line purpose (from the pipeline plan and the sidecar contract) and its real output for the selected frame, or "not recorded". |
| 3 | The result shows all the stages/runs (A1, A5, A4...) and produces template rather than actual result; prefer actual results and make placeholder states unmistakable. | Two changes: the experiment narrative leads with the newest run's scored result when `results.json` exists, and every stage card separates "What it does" (documented) from "Recorded result" (real numbers). A stage with no record says so explicitly instead of showing a generic description where a number should be. |
| 4 | Toggles: ground truth on/off, result/output on/off (and similar), so truth and output can be compared on the same image or viewed separately. | Each of the two tabs gets two master layer toggles. The tab's own layer is on by default and the other is off, so the default is still "viewed separately"; checking the other master overlays it for comparison. Per-category and tiling toggles stay. |
| 5 | Boxes must immediately read as right or wrong: thin outlines, distinguishable colours/styles per outcome - not thick blobs. | One style per outcome (accurate, wrong position, wrong class, wrong extra, missed, not judged, verify kept/dropped, ground truth, tiling). Colour is the outcome; line style is the source/decision. Strokes stay non-scaling and at most 1.6 px. |
| 6 | Per-image stats: how many boxes were correct and how many wrong. | A stats row under the image with real counts: correct, each wrong kind, missed, not judged - built in Python from the same classification the boxes use. When gold is unavailable it says the boxes are not scored instead of printing numbers. |

## 2. Element ledger

Format: element - the user question it answers - why it exists - what it
replaces or removes. Elements are grouped by page. Every element added is backed
by a recorded field; every element removed is named.

### 2.1 Run page - result images (owner item 1)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| R-1 | Frame gallery (`#frame-gallery`, one tile per manifest frame) | add | "What did this run produce, as a set?" | The run's output is one result image per frame; the page only exposed one at a time. The gallery shows all of them at a glance and is the selection control. | The single-image-only view (the `<select>` was the only way to reach another frame). |
| R-2 | Gallery tile image | add | "What does frame N look like?" | The plain preview PNG (`?plain=1&max=320`): no second box layer, no PNG legend, so it cannot conflict with the SVG viewer's one legend. | - |
| R-3 | Gallery tile label (`Frame N`) + selected state | add | "Which one am I looking at?" | The manifest order is the run's frame order; the selected tile is `aria-pressed="true"`. | - |
| R-4 | Unservable-frame tile | add | "Why is this one blank?" | A frame whose image is not in the frame index or missing on disk gets a labelled placeholder, never a broken image. | A silently broken `<img>`. |
| R-5 | Gallery note (unservable count / no frames) | add | "Is the gallery complete?" | States how many of the run's frames can be shown, or that the run recorded no frames. | Silence. |

History finding: `git log -S` over `experiment_run.js`, `experiment.html` and
`experiment.css` finds no gallery, thumbnail grid or multi-image element ever
(the only image element is `#preview-image` with its frame `<select>`). What the
redesign removed was the **boxed** PNG (predictions + gold + the PNG's own class
legend), replaced in `1c5a3a9` by the plain PNG plus the classified SVG overlay.
So "the ten image results" are the run's ten frames, and the gallery is the
first multi-image view of them - it does not reintroduce the double-box problem
because it serves the plain thumbnail.

### 2.2 Run page - stage navigation (owner item 2)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| S-1 | Stage strip (`#stage-strip`, one tab per stage) | add | "Which stages did this run go through, in what order?" | Pipeline order read from the run's own recorded stage keys (config order), not a hard-coded list; a stage with no record still appears so its absence is visible. | The stage cards being the only stage list (they stay as the detailed narrative further down). |
| S-2 | Stage purpose line (`#stage-purpose-line`) | add | "What is this stage for?" | One sentence per stage from the documented stage descriptions (pipeline plan + sidecar contract), printed for the active tab. | Nothing - the cards had it but the strip did not. |
| S-3 | Stage output panel (`#stage-output`) | add | "What did this stage actually produce on this frame?" | Real output only: tile windows from `tiles.jsonl`, verify kept/dropped from `verify_boxes.jsonl`, final boxes from `predictions.jsonl`, counts and time from the last prediction row and `summary.json`. A stage with no artifact says "not recorded". | The template illusion the owner flagged (a description where a result should be). |
| S-4 | Stage tab state badge (`recorded` / `not recorded`) | add | "Is there data behind this tab?" | The badge is the state, before any click. | - |
| S-5 | Stage tab layer preset | add | "Show me that stage on the image." | Stages with a drawable artifact enable exactly its layer: tiling for tile, kept/dropped for verify, the result boxes for fuse (switching to the result tab when the layer lives there). Counts-only stages change no layer and say why. | - |

### 2.3 Run page - comparing truth and output (owner item 4)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| T-1 | Ground-truth master toggle | add | "Show or hide the human boxes." | One switch for the whole ground-truth layer in both tabs. | The old ground-truth entry being just one of the result tab's category toggles. |
| T-2 | Output master toggle | add | "Show or hide the run's boxes." | One switch for the whole result layer in both tabs; on in the result tab, off in the ground-truth tab by default. | - |
| T-3 | Per-category toggles | keep | "Hide the clutter I do not need." | Each layer keeps its real count; they now filter only the result layer. | - |
| T-4 | Tiling toggle | keep | "Where did the detector look?" | Off by default, thin grey dashes, count shown, in both tabs. | - |

### 2.4 Run page - box styling and per-image stats (owner items 5, 6)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| B-1 | Outcome style vocabulary (`data-style` per box) | change | "Is this box right or wrong, and how wrong?" | One style per outcome: accurate (emerald solid), position (amber solid), class (rose dash-dot), extra (violet dash-dot), missed (rose dashed), not judged (dim dotted), verify kept (accent solid), verify dropped (rose dotted), ground truth (dashed), tiling (dim dotted). Colour = outcome, line style = source/decision. | The coarse `accurate`/`wrong` pair (a class mismatch and a pure false positive looked identical). |
| B-2 | One legend of the styles | change | "What do the colours mean?" | One entry per style actually defined, labels from Python. Class is still on every box as `data-class` and in its tooltip, but colour now encodes the outcome, which is what the owner must see first. | "Colour = class" (three colours could not distinguish six outcomes). |
| B-3 | Thin non-scaling strokes | keep (strengthened) | "Can I read this at fit-to-window?" | `vector-effect: non-scaling-stroke`, widths 1.2-1.6 px, no fills. | The 1.5 px uniform stroke that made every outcome look alike. |
| B-4 | Per-image stats row (`#frame-stats`) | add | "How many were right, how many wrong?" | Chips with real numbers from `classify_predictions`: correct, every wrong kind, missed, not judged. Gold unavailable is one sentence, not numbers. | The summary sentence being the only count line (it stays and describes the same numbers in words). |

### 2.5 Experiment detail narrative (owner item 3)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| N-1 | Scored result block (newest run's `results.json`) | add | "What did this experiment actually score?" | Micro-F1 with precision/recall, mean IoU, tightness, per-class P/R/F1 - the run's real scored output. It is labelled with the run and says "not scored yet" when `results.json` is absent. | A narrative that only described stages. |
| N-2 | "What it does" label per stage | change | "Is this text a result or a description?" | The documented sentence is explicitly a description. | An unlabelled sentence that read like a result. |
| N-3 | "Recorded result" block per stage | change | "What numbers did this stage record?" | Real settings/timings/counts under their own heading; "No output was recorded for this stage." when empty. | A bare settings list that a stage without numbers rendered as a template. |
| N-4 | Missing-stage chips | change | "Which stages are absent?" | Each unrecorded stage is a chip marked `not recorded`, not only a sentence. | The single footer sentence. |

## 3. Where the logic lives (thin renderer rule)

- `dashboard/experiment_view.py` (pure): the frame gallery model, the stage
  strip/output model, the scored-result lines, and the existing stage narrative.
- `dashboard/outcomes.py` (pure): outcome styles, the legend entries, the
  per-tab master toggles and the per-image stats.
- `dashboard/experiment_api.py`: serves the gallery on the run detail, the
  stage strip on the outcomes payload, and a bounded `max` on the preview.
- `dashboard/static/js/pages/experiment_run.js` and `experiment.js`: DOM and
  SVG only, printing the server strings.
- `dashboard/static/css/experiment.css`: the page's own styles.

## 4. Decisions against the data (reported, not silently dropped)

- **The gallery is the run's frames, not a stored artifact.** The run store
  writes no output images of its own; the result image of a frame is the
  preview of that frame (the same thumbnail the viewer shows). Ten frames means
  ten images.
- **Stage order is the run's, not a constant.** The last prediction row records
  its stage keys in config order; the strip follows that order and appends any
  documented stage the run never recorded. `merge` (added after the original
  plan) is part of the documented order.
- **A stage's output is only what it recorded.** No box artifact exists per
  stage; the strip shows counts/timings for those stages and says that no
  per-stage image exists. It never attributes a later stage's boxes to an
  earlier one.
- **Colour now encodes the outcome, not the class.** The owner's round-3
  requirement is that right and wrong be immediately distinguishable; three
  class colours cannot do that for six outcomes. Class survives as
  `data-class` and in every tooltip.
- **Master toggles are per tab.** A single global state cannot be both
  "separate by default" and "compare on demand"; each tab therefore remembers
  its own pair, with the tab's own layer on by default.
- **Stats count final predictions only** (the same unit the scorer uses).
  Verify-only boxes are drawn and toggled but not counted as right or wrong.
- **No number without data.** Gold unavailable, a stage with no record and a
  run with no frames all render as sentences, never `0`, `null` or
  `not_measured`.

## 5. Files touched

New:

- `docs/dashboard-experiment-results-round2.md` - this rationale and evidence.
- `tests/dashboard_experiment_results_check.py` - the Playwright evidence
  check (real page + controlled fixture at 1905x945 and 760x900).
- `reports/figures/dashboard-experiment-results-round2/` - before/after
  screenshots and measurements.

Modified:

- `dashboard/experiment_view.py` - `merge` in the stage order/info/verbs, the
  frame gallery model, the stage strip/output model, the scored-result lines.
- `dashboard/outcomes.py` - one style per outcome, the outcome legend, per-tab
  master layers, the per-image stats.
- `dashboard/experiment_api.py` - the gallery on the run detail, the stage
  strip on the outcomes payload, the scored result on the experiment detail,
  and the bounded `max` on the preview.
- `dashboard/static/js/pages/experiment_run.js` - gallery, stage strip,
  master toggles, stats, per-outcome box rendering.
- `dashboard/static/js/pages/experiment.js` - the scored result block.
- `dashboard/static/js/experiment.js` - the stage card's labelled blocks and
  the missing-stage chips, the outcome legend.
- `dashboard/static/css/experiment.css` - gallery, stage strip, stats,
  master toggles, per-outcome box styles.
- `dashboard/README.md` - the new payload fields and `max` query.
- `tests/dashboard/test_experiment_view.py`,
  `tests/dashboard/test_outcomes.py`,
  `tests/dashboard/test_experiment_api.py`,
  `tests/test_dashboard_experiment_viewer_contract.py` - new unit/API/UI
  contracts; the stale assertions were replaced with equivalent-or-stronger
  ones.
- `tests/dashboard_experiment_viewer_check.py` and
  `tests/dashboard_sidecars_check.py` - only their stale assertions followed
  this change (outcome legend, labelled missing stages, stage-metrics text).
- `tests/dashboard_browser_check.py` - the layer-toggle assertion now targets a
  per-category toggle (the first toggle is a master).

Deliberately untouched: `dashboard/single_runs.py`, `dashboard/single_api.py`,
`dashboard/experiment_pages/single.html`,
`dashboard/static/js/pages/single.js`, `dashboard/static/css/single.css`
(another lead's landed work), `scripts/annotation/` (the pipeline side), and
every other page.

## 6. Evidence

### Method notes

- Baseline captured on this session's instance (port 8124) at HEAD `c53ae03`
  before any edit, at 1905x945 and 760x900; `:8123` was never touched. The
  after capture is the same instance restarted after the backend changes.
- The chrlauncher Chromium path is stale on this machine, so every browser
  check uses the installed ungoogled-chromium build, exactly like
  `tests/dashboard_browser_check.py`.
- Controlled states are a fabricated run directory with TEN frames (one per
  gallery image) served by an in-process dashboard; every number is produced
  by the real Python modules. No real run or dataset is modified.
- The real runs in this checkout have ten manifest frames and both sidecars
  (`tiles.jsonl`, `verify_boxes.jsonl`) in the newest A4 run, so the live page
  proves the recorded states as well as the "not recorded" ones.

### Test output (verbatim)

```
python -m pytest tests -k dashboard -q
1114 passed, 1 skipped, 1235 deselected, 1 warning in 28.00s

python -m pytest tests/dashboard -q
658 passed, 1 skipped, 1 warning in 16.69s
```

### Browser checks (verbatim)

`python tests/dashboard_experiment_results_check.py --label after --expect-results`

```
[after/real-run/desktop] overflow=False w=1905/1905 h=3340 gallery=10/10 stageTabs=9 masters=['ground_truth', 'output'] stats=[('correct', '27'), ('wrong', '3'), ('position', '1'), ('extra', '2'), ('missed', '6')] banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real-run/narrow] overflow=False w=760/760 h=4655 gallery=10/10 stageTabs=9 masters=['ground_truth', 'output'] stats=[('correct', '27'), ('wrong', '3'), ('position', '1'), ('extra', '2'), ('missed', '6')] banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/fixture/desktop] OK: 10-image gallery, stage tabs with purpose + real output, master toggles, per-outcome styles, correct/wrong stats, two tabs, tiling toggle
[after/fixture/narrow] OK: 10-image gallery, stage tabs with purpose + real output, master toggles, per-outcome styles, correct/wrong stats, two tabs, tiling toggle
```

`python tests/dashboard_browser_check.py --experiment-only`

```
experiment pages OK: nav links, P1 grouped experiment list with run times + staged drill-down, P2 GPU card %/GB/°C + SVG chart + two-tab viewer with toggles/summary/pan/fit + collapsed recorded panel + definitions, P3 Pareto SVG + named quality checks
fallback OK: probe kept the GPU card live, panels followed the detail, pollers stopped after the run ended
```

The earlier slices' checks were re-run against this build and stay green
(only their stale assertions were updated, to equivalent-or-stronger ones):

```
python tests/dashboard_experiment_viewer_check.py --label after-round3 --expect-viewer
[after-round3/real-run/desktop] overflow=False w=1905/1905 h=3340 tabs=['Ground truth', 'Experiment result'] toggles=3 boxes=34 recordedOpen=False ...
[after-round3/fixture/desktop] OK: 2 experiments grouped + timed, staged drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, missing sidecars
[after-round3/fixture/narrow] OK: ...

python tests/dashboard_sidecars_check.py --label recheck-round3 --expect-sidecars --base http://127.0.0.1:8124
[recheck-round3/fixture/desktop] OK: two tabs, one legend, classified boxes, verify styles, filters, reply, missing sidecar, unserved image, frame switch
[recheck-round3/fixture/narrow] OK: ...
```

(`...` elides only the zero-count fields already shown in the tables; the
full payloads are in each folder's measurements JSON.)

### Before / after measurements (real page, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | 2942 | 3340 | 3872 | 4655 |
| Result images in the gallery | 0 (none existed) | 10 of 10 frames | 0 | 10 of 10 |
| Stage strip tabs | 0 | 9 (every documented stage) | 0 | 9 |
| Stage purpose + output lines | absent | present for every tab; "not recorded" when absent | absent | same |
| Master layer toggles (GT / output) | 0 | 2 (+ tiling) | 0 | 2 (+ tiling) |
| Legend entries | 8 | 10 (one per outcome) | 8 | 10 |
| Boxes drawn on load (GT tab) | 34 | 34 | 34 | 34 |
| Per-image stats | absent | 27 correct · 3 wrong (1 position, 2 extra) · 6 missed | absent | same |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Lowest measured key-text contrast | 6.93 | **5.02** (`.frame-stat`) | 6.93 | 5.02 |

Reading the table: the page grows by the gallery and the stage strip it now
carries; nothing overflows, no banned string appears, and the lowest contrast
is still above the 4.5:1 floor. The real run draws the same 34 ground-truth
boxes on load because the ground-truth tab is still the default.

### Controlled states (fixture, real Python modules, both viewports)

| State | Asserted rendering |
|---|---|
| Gallery | 10 frames -> 10 tiles and 10 images; exactly one selected (`aria-pressed=true`); clicking tile 4 sets the frame selector, the preview `src` and the selected tile to frame 4 |
| Stage strip | 9 tabs in pipeline order (`tile, detect, nms, tighten, verify, find_all, merge, track, fuse`); `track` is labelled `not recorded`; its tab prints "No output was recorded for this stage" and its purpose line starts "Track:" |
| Stage output | tile -> "2 windows on this frame", tiling toggle turns on and 2 thin tile rects draw; verify -> "1 kept · 1 dropped", the result tab opens and kept/dropped toggles are on; fuse -> "4 final boxes on this frame" |
| Master toggles | Ground-truth tab: truth on, output off; checking output draws the classified box over the truth boxes; unchecking truth hides every gold box. Result tab: output on, truth off; checking truth draws the 4 gold boxes |
| Box styles | every drawn style has `fill: none`, `vector-effect: non-scaling-stroke`, width <= 1.6 px; accurate is solid, wrong kinds are dashed/dotted in different colours; at least 3 distinct widths and distinct dash patterns |
| Per-image stats | correct 1, wrong 3 (position 1, class 1, extra 1), missed 1, matching the summary sentence "Ground truth has 4 objects; you proposed 4" |
| Tabs | exactly two: "Ground truth", "Experiment result" |
| Tiling | off by default (0 visible), checked -> 2 windows, 1 px dashed translucent non-scaling |
| Recorded panel | closed on load |
| Both viewports | no horizontal overflow, no banned strings, key-text contrast >= 4.5:1 |

### Screenshots

- Before: `reports/figures/dashboard-experiment-results-round2/before/before-run-{desktop,narrow}.png`,
  `before-measurements.json`.
- After (real page): `after/after-real-run-{desktop,narrow}.png`.
- After (controlled fixture): `after/after-state-run-{desktop,narrow}.png`.
- After (viewer detail): `after/after-viewer-{desktop,narrow}.png` and
  `after/after-viewer-verify-{desktop,narrow}.png` (the verify stage selected),
  `after-measurements.json`.

### Acceptance checklist

- [x] Owner item 1: the run's result images are visible again - a gallery of
      every manifest frame (10 on the real run), with a labelled fallback for
      unservable frames and a sentence when a run has no frames.
- [x] Owner item 2: a stage strip above the image in pipeline order; each tab
      prints a one-line purpose from the documented stage descriptions and
      that stage's real output (tile windows, verify kept/dropped, final
      boxes, counts/timings), or "not recorded".
- [x] Owner item 3: the experiment narrative leads with the newest run's
      scored result; every stage card separates "What it does" from
      "Recorded result"; missing stages are labelled chips, and no template
      text is presented as a result.
- [x] Owner item 4: ground-truth and output master toggles per tab (plus the
      existing per-category and tiling toggles); both layers can be shown on
      one image or separately; the state is a checkbox in the DOM.
- [x] Owner item 5: one thin, non-scaling style per outcome with distinct
      colours and dash patterns; proven by computed style and a screenshot.
- [x] Owner item 6: per-image correct/wrong counts with the wrong kinds, from
      the real classification; a sentence instead of numbers when gold is
      unavailable.
- [x] Pure classification/grouping/formatting logic lives in
      `experiment_view.py` / `outcomes.py` and is unit-tested; the JS renderer
      stays thin (contract-tested).
- [x] Both required pytest gates green (1114 / 658 passed).
- [x] Real-browser DOM assertions at 1905x945 and 760x900 with
      `scrollWidth === clientWidth`, contrast >= 4.5:1 and no banned strings.


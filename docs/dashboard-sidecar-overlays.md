# Dashboard sidecar overlays (P2 frame preview) - rationale and evidence

Branch `feat/whole-frame-auto-annotation`. Scope: the experiment run page's frame
preview (`/experiment/run?run=<id>`, P2), its overlay layer and the minimal read
backend for the two optional run sidecars introduced by
`feat(annotation): record per-stage box provenance sidecars` (d9d8163).

The contract is `docs/experiments/run-sidecars.md` (trusted over any brief): each
experiment run directory may contain `tiles.jsonl` (one row per frame the detect
stage tiled) and `verify_boxes.jsonl` (one row per box the verify stage
evaluated). Both are optional, append-only and written per frame. A missing file
means **not recorded** - never an empty stage. `scripts/annotation/` owns the
pipeline side and is not edited here.

## The design rule

A sidecar answers a question the final artifacts cannot: *what did each stage
see, keep, or throw away?* `predictions.jsonl` keeps only surviving boxes, so the
dropped ones are invisible today. The overlay therefore draws provenance, not a
new result: tile windows (where the detector looked) and verify boxes (what the
verifier kept or dropped), and every control narrows that provenance without
changing any aggregate.

Three rules carried from the accepted slices:

1. **A missing fact is a sentence, not a blank.** A missing sidecar, a frame with
   no row, an unservable image, an unknown size: each renders as one honest note
   with its reason. No `null`, no `not_measured`, no empty overlay with no
   explanation.
2. **Server formats, the renderer maps.** Parsing, validation, filtering,
   coordinate mapping and every display string live in
   `dashboard/sidecars.py`; the JS only creates SVG rectangles and prints the
   strings it was sent.
3. **Bad input is counted, never fatal.** A malformed row is skipped and
   reported with its line number; a bad value never takes the page down.

## Element ledger

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| A | Overlay layer (SVG) on the frame preview | add | "What happened on this frame, in place?" | Provenance is spatial: a box is only meaningful where it sits on the image. Coordinates are drawn in the frame's own pixel space (`viewBox` = real frame size), so the overlay stays exact at every display width. | The preview bitmap alone (final predicted boxes + gold only; no per-stage history) |
| B | Tiling windows from `tiles.jsonl` | add | "Which tiles did detect run on?" | The tile plan is otherwise invisible; outline-only keeps it behind the boxes. | Nothing - tiling was never drawn |
| C | Kept / dropped verify boxes from `verify_boxes.jsonl`, visually distinct by decision | add | "What did verify keep, and what did it throw away?" | The dropped boxes are the whole point of the sidecar and are absent from every other artifact. Kept and dropped must not read alike. | Nothing - `predictions.jsonl` keeps survivors only |
| D | Filters: class, reason, and a Clear control | add | "Show me only the dropped mixer boxes / only clear negatives" | A pilot frame can hold many boxes; filters are the difference between a picture and an inspector. Server-side, so counts and rows always agree. | An unfilterable stream |
| E | Per-box score / reason / reply on hover and expand | add | "Why was this box kept or dropped?" | The contract's `reply` is the only diagnostic the stage recorded. Hover (`<title>`) for the glance, a `<details>` row for the full bounded text. | A `reply` nobody can read |
| F | Teaching notes for a missing sidecar / frame / image | add | "Why is the overlay empty?" | Older runs have no sidecars; an unservable image has no preview. Silence would look like a bug or an empty stage. | An empty-looking overlay with no explanation |
| G | Malformed-row accounting (skipped, duplicates, first problem) | add | "Can I trust what is drawn?" | The reader must skip bad lines without hiding that it did. | Silent partial data |
| H | Frame selector drives preview **and** overlay | change | "What about the next frame?" | One selection for one frame; two selectors would disagree. | The selector that swapped only the image |
| I | `dashboard/sidecars.py` + `GET /api/experiment/runs/{run_id}/sidecars/{frame}` | add | all | Pure parsing/aggregation/geometry in Python, unit-tested; the endpoint is allowlisted exactly like the existing experiment reads (run id grammar, frame as a manifest lookup key only). | Client-side JSONL parsing and formatting |
| J | Sidecar panel styles in `experiment.css` only | add | all | The page's own stylesheet; shell and tokens are untouched. | No surface |

## Decisions against the data (reported, not silently dropped)

- **Real runs in this checkout predate the sidecars** (`reports/experiments/*` have
  no `tiles.jsonl` / `verify_boxes.jsonl`). The real page therefore shows the
  "not recorded" notes; the full overlays are proven on controlled fixtures that
  are built by the real parser (browser check), never by faking the live page.
- **The overlay rides the existing preview PNG.** The preview is a bounded
  thumbnail of the same frame; the SVG uses the frame's real size as its
  `viewBox` with `preserveAspectRatio="none"`, so geometry maps onto whatever scale
  the thumbnail is displayed at. No second image endpoint is added.
- **The frame size is never invented.** Canvas size is the served image's real
  pixel size when it can be read, else the tiling sidecar's recorded
  `image_size`, else unknown (boxes listed, not drawn). When the two disagree the
  geometry is scaled and the disagreement is stated.
- **A sidecar row for an unknown frame is still shown.** It is real recorded data;
  the frame list orders manifest frames first and appends the extras.
- **Filters apply to verify boxes only.** Tiling rows carry no class or reason;
  pretending a filter narrowed them would be false.
- **Stage totals stay in `predictions.jsonl` / `stats.jsonl`.** The sidecars are a
  provenance detail and never a source of aggregate numbers.

## Evidence

### Files touched in this change

New:

- `dashboard/sidecars.py` - tolerant sidecar parsing, row validation, duplicate
  accounting, class/reason filtering, box/window geometry mapped into the served
  image's space, and every display string.
- `tests/dashboard/test_sidecars.py` - 78 unit tests for every reader rule.
- `tests/dashboard/test_sidecars_api.py` - 11 API contract tests for the read
  endpoint (containment, not-recorded, filters, malformed rows, unserved image,
  unknown size).
- `tests/test_dashboard_sidecars_contract.py` - 7 UI contracts (endpoint
  ownership, server-view rendering, no formatting, escaping, coordinate space,
  style scoping, Python-owned parsing).
- `tests/dashboard_sidecars_check.py` - the Playwright evidence check (real page
  + controlled fixtures at 1905x945 and 760x900).
- `docs/dashboard-sidecar-overlays.md` - this rationale and evidence.
- `reports/figures/dashboard-sidecars/` - before/after screenshots and the
  after measurements JSON.

Modified:

- `dashboard/experiment_api.py` - the `sidecars` import, `_frame_image` (the
  non-raising resolver `_frame_path` now wraps, preserving every existing
  404 message) and `GET /api/experiment/runs/{run_id}/sidecars/{frame}`.
- `dashboard/static/js/pages/experiment_run.js` - the overlay renderer (SVG
  rectangles + DOM rows only) and the shared frame selection.
- `dashboard/static/css/experiment.css` - overlay and sidecar panel styles only.
- `dashboard/README.md` - the new endpoint and the `sidecars.py` supporting
  module.

Deliberately untouched: `scripts/annotation/` (the pipeline owns the sidecar
writers), `dashboard/operators.py`, `dashboard/compute.py`,
`dashboard/static/js/pages/compute.js`, `dashboard/config.py`,
`scripts/gpu_agent*`, the shell, `tokens.css`, `shell.css` and every other page.
The other entries in `git status` are concurrent sessions' work and are not
part of this change.

### Method notes

- Baseline captured on the running instance (port 8124) at HEAD before any
  edit: the run page's preview had no overlay and no sidecar panel. `:8123`
  was never touched.
- The dashboard on 8124 was restarted after the backend changes so the new
  Python module is loaded; static JS/CSS are served from disk, so the final
  after capture was taken against the restarted, final build.
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` does.
- Controlled states are a fabricated run directory served by an in-process
  dashboard; the sidecars are parsed by the real `dashboard/sidecars.py`. No
  real run or dataset is modified and no screenshot fakes the live page.
- The "before" capture only recorded overflow and page height (the panel to
  measure did not exist yet); everything else in the table below is present in
  the before screenshots and measured after.

### Before / after measurements (real state, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height (documentElement) | 2120 | 2230 | 3989 | 4131 |
| Sidecar sections on the frame preview | 0 (absent) | 2 (tiling + verify) | 0 | 2 |
| Tile windows / verify boxes drawn | 0 / 0 | 0 / 0 (real run has no sidecars) | 0 / 0 | 0 / 0 |
| Overlay `viewBox` | absent | `0 0 7571 2619` (real image size) | absent | same |
| "Not recorded" teaching notes | 0 (no panel) | 2 (one per sidecar) | 0 | 2 |
| Filter selects | 0 | 0 (hidden: nothing to filter) | 0 | 0 |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | not measured | 0 / no / no / no | not measured | 0 / no / no / no |
| Key-text contrast (minimum measured) | 16.34 (h1) | 6.93 (notes/labels) | 16.34 | 6.93 |
| Nav entries | 12 | 12 | 12 | 12 |

Reading the table: the real runs in this checkout predate the sidecars, so the
live page gains two honest teaching notes (and no invented geometry), while
overflow never regresses and every measured text contrast stays above the
4.5:1 floor. The overlays themselves are proven by the controlled states
below, not by pretending the live run has data.

### Controlled states (browser-only fixtures, real parser, both viewports)

`python tests/dashboard_sidecars_check.py --label after --expect-sidecars`

| State | Asserted rendering |
|---|---|
| Frame A (tiles + 4 verify rows) | 4 tiling outlines matching `tiles.jsonl`; 4 verify boxes (2 kept, 2 dropped); every rect inside the `viewBox`; kept and dropped have different stroke colours and the dropped one is dashed; the `<title>` carries score, reason and reply; expanding the row shows the reply |
| Reply escaping | a reply containing `<script>alert("x")</script>` is shown as literal text and `#sidecar-panel script` count is 0 |
| Filters | class `person` narrows boxes 4 -> 2 and rows 4 -> 2 while tiling stays 4; reason `score_gate` stacks to 1; Clear resets both selects and returns 4 |
| Frame B (verify only, unknown reason, long reply) | preview src follows the selector; 1 box; tiling note "No tiling row"; reply exactly 200 chars; notes say "outside the documented set" and "shown truncated" |
| Frame C (no servable image, tiling row only) | image hidden, `#preview-frame.is-unserved`, overlay `viewBox` = `0 0 1280 960` from the sidecar, 1 window, note names 1280x960 |
| Old run (no sidecars) | 0 windows, 0 boxes, 0 rows, both sections say "not recorded" |
| Malformed rows | Frame A notes include "malformed row was skipped" |
| Both viewports | no horizontal overflow, no banned strings, contrast >= 4.5:1 |

### Screenshots

- Before: `reports/figures/dashboard-sidecars/before/before-desktop.png`,
  `before-narrow.png`
- After (real page): `reports/figures/dashboard-sidecars/after/after-real-run-desktop.png`,
  `after-real-run-narrow.png`
- After (controlled): `after-state-overlay-{desktop,narrow}.png`,
  `after-state-filtered-{desktop,narrow}.png`,
  `after-state-unserved-image-{desktop,narrow}.png`,
  `after-state-missing-sidecar-{desktop,narrow}.png`,
  `after-measurements.json`

### Test output

```
python -m pytest tests -k dashboard -q
916 passed, 1 skipped, 1189 deselected, 1 warning in 8.52s

python -m pytest tests/dashboard -q
490 passed, 1 skipped, 1 warning in 4.87s

python -m pytest tests -q
2102 passed, 4 skipped, 2 warnings in 125.28s (0:02:05)
```

```
python tests/dashboard_browser_check.py --routes-only --base http://127.0.0.1:8124
...
browser check OK: 12 routes x 2 themes
```

```
python tests/dashboard_sidecars_check.py --label after --expect-sidecars --base http://127.0.0.1:8124
[after/real/desktop] overflow=False w=1905/1905 h=2230 sidecar={'panel': 1, 'sections': 2, 'tileWindows': 0, 'verifyBoxes': 0, 'rows': 0, 'filters': 0, ... 'tilingNote': 'Tiling was not recorded for this run: there is no tiles.jsonl...', 'verifyNote': 'Verify boxes were not recorded for this run: there is no verify_boxes.jsonl...'} banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real/narrow] overflow=False w=760/760 h=4131 sidecar={'panel': 1, 'sections': 2, ...} banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/fixture/desktop] OK: 4 windows, 2 kept + 2 dropped, filters, reply, missing sidecar, unserved image, frame switch
[after/fixture/narrow] OK: 4 windows, 2 kept + 2 dropped, filters, reply, missing sidecar, unserved image, frame switch
wrote reports\figures\dashboard-sidecars\after\after-measurements.json
```

(`...` elides only the long note strings and the zero counts already shown in
the measurements table; the full payloads are in `after-measurements.json`.)

### Decisions made against the data (reported, not silently dropped)

- **The live runs have no sidecars.** Every run under `reports/experiments/`
  predates d9d8163, so the real page shows exactly the "not recorded" state.
  No sidecar is fabricated in a real run directory.
- **The overlay rides the existing preview PNG.** A second image endpoint would
  be a second source of truth for the same thumbnail; the SVG uses the frame's
  real size as `viewBox` with `preserveAspectRatio="none"`, so it maps exactly
  onto whatever scale the preview is displayed at.
- **Frame size is resolved, never invented.** The served image's header wins,
  then the tiling row's `image_size`, else the canvas is unknown and the boxes
  are listed without geometry. A disagreement between the two is scaled and
  stated on the page.
- **An unknown reason is kept and flagged**, an unknown class is kept as
  recorded, and an unknown decision is skipped (it cannot be styled as kept or
  dropped). All three are counted where they occur.
- **Filters are verify-box only.** Tile rows have no class or reason; a filter
  that appeared to change them would be false.
- **Exact duplicate rows are ignored** (drawing the same box twice would
  overstate the stage) and repeated tiling rows for one frame are last-wins,
  like the preview's predictions.
- **The reply is bounded at 200 characters** (the contract's own bound): a
  longer excerpt is truncated and the page says so; it was never guaranteed to
  be complete JSON.
- **No aggregate is derived from the sidecars**: stage totals remain
  `predictions.jsonl` / `stats.jsonl`, per the contract.
- **The sidecar panel is not URL-addressable** and has no layer toggles; the
  brief asked for a simple frame selector and class/reason filters, which the
  page now has. Filters survive frame switches and are cleared explicitly.

### Acceptance checklist

- [x] Tiling overlay on the frame preview: tile windows from `tiles.jsonl`,
      outline only, subtle, drawn under the boxes.
- [x] Kept/dropped verify-box overlays from `verify_boxes.jsonl`, visually
      distinct by decision (colour and dashed vs solid).
- [x] Filters for class and reason, plus a Clear control; filtering is
      server-side so rows and counts always agree.
- [x] Score/reason/reply on hover (`<title>`) and on expand (`<details>`); the
      reply is escaped and bounded to the contract's 200 characters.
- [x] A missing sidecar is an honest teaching note - never a blank overlay,
      never `null` / `not_measured`.
- [x] Malformed rows are skipped and counted with their line number; the page
      keeps working.
- [x] Frame selection for many frames: the existing selector now drives both
      the preview and the overlay, and keeps the selection across live
      refreshes.
- [x] No servable image is stated; geometry comes from the recorded
      `image_size` (or is absent when nothing records it).
- [x] Pure parsing/aggregation/geometry in `dashboard/sidecars.py`,
      unit-tested including scaling, zero sizes, out-of-bounds boxes,
      duplicates, partial fields, >200-char replies and unknown class/reason.
- [x] The JS renderer stays thin: SVG rectangles, labels and the server
      strings only; no formatting in the sidecar section (contract-tested).
- [x] The read endpoint is allowlisted exactly like the other experiment
      reads (run-id grammar + containment, frame as a manifest key only).
- [x] Both required pytest gates green; the full suite green; the 12-route x
      2-theme sweep unchanged.
- [x] Real-browser DOM assertions at 1905x945 and 760x900 with
      `scrollWidth === clientWidth` and key-text contrast >= 4.5:1.


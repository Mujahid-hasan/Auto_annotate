# Experiment frame viewer - full detail and stable overlay toggles (round 3)

Branch `feat/whole-frame-auto-annotation`. Scope: the experiment run page
(`/experiment/run?run=<id>`, P2), its frame viewer and the read API behind it.
It builds on the accepted round-2 work `603b51d`
(`docs/dashboard-experiment-results-round2.md`); every behaviour and test of
that round stays.

The owner's round-3 note is the source. Both requests are condensed here and
every interpretation is recorded; nothing is turned into a feature the data
cannot back.

## 1. What the owner asked, and how it is interpreted

| # | Owner's words (condensed) | Interpretation / decision |
|---|---|---|
| 1 | "I want the frame image in full detail - the preview loses detail on the big frames." | The viewer gets an explicit **Full detail** mode. It serves the recorded frame file itself - native resolution, original encoding - instead of a bigger raster. The gallery stays on its 320 px thumbnails and the raster thumbnail stays capped at `PREVIEW_MAX_SIDE = 1600`. |
| 2 | "Why were the accurate / wrong / missed tick boxes removed?" | They were not deliberately removed, they were **unstable**: the accepted build only emits a category toggle when that category's count is above zero, and only in the result tab. On a frame with 0 wrong-class boxes the Class tick box disappears; the ground-truth tab has no category tick boxes at all (only tiling). The fix is one stable toggle set that is always present (zero counts disabled), includes Missed, and is shown in both tabs. |

## 2. Element ledger

Format: element - the user question it answers - why it exists - what it
replaces or removes.

### 2.1 Full detail (owner item 1)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| D-1 | Full detail checkbox (`#preview-full`) in the preview controls | add | "Can I see the frame at its real resolution?" | One explicit mode next to the zoom controls; off by default so the page keeps loading the small thumbnail. | Nothing - there was no way to ask for more than the 1600 px thumbnail. |
| D-2 | Size hint on the checkbox: the frame's real pixel size from the served image header | add | "How big is 'full'?" | The owner should know what they are asking for (`7571×2619` on the real frames); the number is the recorded image size, never an estimate. | A mode named "full" with no scale. |
| D-3 | Loading state (`#preview-detail-state`, `role=status`) | add | "Is it doing something?" | The image is swapped in place; while the browser decodes the original the control says it is loading. | A silent delay on a 20 MP frame. |
| D-4 | Error state + fallback | add | "Why did nothing change?" | If the original cannot be decoded (or is unservable), the page says so and returns to the thumbnail instead of showing a broken image. | A broken `<img>` or a stuck checkbox. |
| D-5 | `full=1` preview mode | add | - | Serves the frame file byte for byte with its real media type, only together with `plain=1` (the page draws the boxes in SVG). `max` does not apply and is refused with it. | A native-resolution re-encode (measured too expensive, see §4). |

### 2.2 Stable overlay toggles (owner item 2)

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| T-1 | One category toggle per outcome in `MATCH_CATEGORIES` (Accurate, Wrong · position, Wrong · class, Wrong · extra, Wrong · missed, Not judged) | change: always emitted | "Where did the wrong boxes go?" | The set no longer depends on the frame's counts; the owner's tick boxes stay where they were. | The `if counts.get(name)` filter. |
| T-2 | Verify kept / dropped toggles | change: always emitted | "Where did the checker boxes go?" | Same stability rule as T-1. | The `if counts[decision]` filter. |
| T-3 | Zero-count toggles | change: disabled, count `0` | "Why can I not hide this?" | A disabled box with its real count is honest; a missing box is not. The layer is empty, not absent. | Silence. |
| T-4 | Missed as a real layer toggle | change: present in both tabs and wired to the missed boxes | "Can I hide the missed ground-truth boxes?" | Missed boxes are drawn whenever the output layer is on; their toggle now exists wherever they can appear and hides exactly them. | A missed toggle that only existed in the result tab (and only when the count was non-zero). |
| T-5 | The same toggle set in both tabs | change | "Why does the truth tab have no tick boxes?" | The toggles filter the output layer, which either tab can show through its output master. The masters stay per tab; the layer filters are shared. | Two different toggle rows per tab. |
| T-6 | Ground-truth / output master switches | keep | "Truth or result?" | Unchanged from round 2: each tab starts with its own layer on, the other off. | - |
| T-7 | Tiling toggle | keep | "Where did the detector look?" | Off by default, in both tabs, with its count. | - |

## 3. Where the logic lives (thin renderer rule)

- `dashboard/outcomes.py` (pure): the stable toggle model - every category of
  `MATCH_CATEGORIES` plus kept/dropped, with its count, its disabled state, and
  the same list on both tabs; the master layers stay per tab.
- `dashboard/experiment_api.py`: the `full=1` preview mode (original bytes,
  original media type), the `plain`/`max` interaction, and the docs.
- `dashboard/static/js/pages/experiment_run.js`: DOM and SVG only - the Full
  detail control swaps the image URL and prints the server's toggle fields.
- `dashboard/static/css/experiment.css`: the disabled toggle and the detail
  state.

## 4. Decisions against the data (reported, not silently dropped)

- **Full detail is the original file, not a bigger raster.** Measured on a real
  20 MP frame of this checkout (`7571×2619`, 1 834 774 B JPEG) by calling the
  real `_render_preview`:

  | Served long side | PNG payload | Server render |
  |---|---|---|
  | 320 (gallery) | 65 540 B | 75 ms |
  | 1600 (today's viewer) | 1 342 431 B | 288 ms |
  | 2048 | 2 100 267 B | 459 ms |
  | 4096 | 6 913 053 B | 965 ms |
  | 7571 (native, re-encoded) | 17 247 883 B | 3152 ms |

  A native PNG is 17.2 MB and 3.2 s per request, and the 16-entry preview cache
  would hold over a hundred MB of them. The original JPEG is 1.8 MB - about the
  same bytes as today's 1600 px PNG - carries every pixel, and costs no server
  render. So there is no artificial cap: `full=1` streams the recorded file and
  the browser decodes it.
- **`full=1` requires `plain=1` and refuses `max`.** The full-detail image is
  the frame alone; the box overlay is the page's SVG (already drawn in the
  frame's original coordinate space, because `sidecars.resolve_canvas` uses the
  image header's real size). A `max` with full detail is contradictory, so it
  is a 400, not a silently ignored parameter.
- **The gallery stays small.** It keeps `?plain=1&max=320`; the raster
  thumbnail cap stays 1600 for every caller that does not ask for full detail.
- **No number without data.** The size hint only appears when the frame size is
  known; an unservable frame disables the control and the existing note says
  why; a decode failure is a sentence, not a broken image.

## 5. The final toggle model (documented)

One row per tab, rendered from the server payload:

1. **Masters, per tab** - `Ground truth` and `Experiment output` switches.
   The active tab starts with its own layer on and the other off; checking the
   other overlays both. State is remembered per tab while the page is open.
2. **Layer filters, shared by both tabs** - one tick box per entry of
   `MATCH_CATEGORIES` (Accurate; Wrong · position; Wrong · class; Wrong ·
   extra; Wrong · missed; Not judged) and per verify decision (kept, dropped).
   Each box carries its real count. A box with count 0 is rendered disabled
   with `0`: the layer exists and is empty, it is not absent. A category box
   hides exactly its boxes (`data-category`), a decision box exactly its
   checker boxes (`data-decision`).
3. **Tiling** - its own layer, off by default, present in both tabs when the
   frame has a recorded tiling row, with its window count.

The masters are per tab because "separate by default" and "compare on demand"
are two states of the same pair; the filters are shared because they describe
the output layer, not the tab. Owner choices survive tab and frame switches.

## 6. Files touched

New:

- `docs/dashboard-experiment-detail-round3.md` - this rationale and evidence.
- `reports/figures/dashboard-experiment-results-round3/` - before/after
  screenshots and measurement JSONs.

Modified:

- `dashboard/outcomes.py` - the stable toggle model (every category and
  decision always present, zero counts disabled, the same list on both tabs).
- `dashboard/experiment_api.py` - the `full=1` preview mode, the media-type
  map, the `plain`/`max` interaction, the module docstring.
- `dashboard/static/js/pages/experiment_run.js` - the Full detail control with
  its loading/error states, the disabled toggle rendering, and the gallery
  selection surviving a live refresh.
- `dashboard/static/css/experiment.css` - the detail control/state and the
  disabled toggle.
- `dashboard/README.md` - the `full=1` preview mode.
- `tests/dashboard/test_outcomes.py` - four tests for the toggle model.
- `tests/dashboard/test_experiment_api.py` - six tests for full detail and its
  refusals.
- `tests/test_dashboard_experiment_viewer_contract.py` - two UI contracts
  (disabled zero-count toggles, the Full detail mode).
- `tests/dashboard_experiment_results_check.py` - `--out`, the 3200 px fixture,
  and the new DOM assertions (stable toggles in both tabs, each toggle hides
  its layer, empty frame, full detail resolution, gallery thumbnail width).

Deliberately untouched: `dashboard/single_runs.py`, `dashboard/single_api.py`,
`dashboard/experiment_pages/single.html`,
`dashboard/static/js/pages/single.js`, `dashboard/static/css/single.css`
(another lead's work), `scripts/annotation/`, `dashboard/experiment_view.py`
(no rule changed there) and every other page.

## 7. Evidence

### Method notes

- Baseline captured on this session's instance (port 8124) at HEAD `32253de`
  before any edit, at 1905x945 and 760x900; `:8123` was never touched. The
  after capture is the same instance restarted after the backend changes
  (static JS/CSS are served from disk).
- Chromium is the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`);
  the chrlauncher path is stale on this machine and the check already falls
  back.
- Controlled states are a fabricated run directory with ten 3200x2400 frames
  served by an in-process dashboard; every number is produced by the real
  Python modules. No real run or dataset is modified.
- The real run used for the live page is `20261211T183722Z__A4__pilot__5e6358`
  (ten frames, both sidecars).

### Test output (verbatim)

```
python -m pytest tests -k dashboard -q
1134 passed, 1 skipped, 1254 deselected, 1 warning in 36.55s

python -m pytest tests/dashboard -q
676 passed, 1 skipped, 1 warning in 16.33s
```

### Browser checks (verbatim)

`python tests/dashboard_experiment_results_check.py --label after --expect-results --out reports/figures/dashboard-experiment-results-round3`

```
[after/real-run/desktop] overflow=False w=1905/1905 h=3340 gallery=10/10 stageTabs=9 masters=['ground_truth', 'output'] toggles=9 stats=[('correct', '27'), ('wrong', '3'), ('position', '1'), ('extra', '2'), ('missed', '6')] thumb=1600 full=7571 cost={'thumbnail': (1627011, 5.1), 'full': (2422688, 18.4)} banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/real-run/narrow] overflow=False w=760/760 h=4701 gallery=10/10 stageTabs=9 masters=['ground_truth', 'output'] toggles=9 stats=[('correct', '27'), ('wrong', '3'), ('position', '1'), ('extra', '2'), ('missed', '6')] thumb=1600 full=7571 cost={'thumbnail': (1627011, 5.1), 'full': (2422688, 18.4)} banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[after/fixture/desktop] OK: 10-image gallery, stage tabs with purpose + real output, master toggles, stable per-layer toggles (Missed included), full detail 1600 -> 3200 px, per-outcome styles, correct/wrong stats, two tabs, tiling toggle
[after/fixture/narrow] OK: 10-image gallery, stage tabs with purpose + real output, master toggles, stable per-layer toggles (Missed included), full detail 1600 -> 3200 px, per-outcome styles, correct/wrong stats, two tabs, tiling toggle
wrote reports\figures\dashboard-experiment-results-round3\after\after-measurements.json
```

(`toggles=9` are the non-master tick boxes in the ground-truth tab that starts
active; the two masters are counted separately. On the first uncached request
the 1600 px PNG took 435 ms to render; the cached one is the 5.1 ms above. Full
detail is the file itself: 18-28 ms over HTTP.)

The earlier rounds' checks were re-run against this build and stay green:

```
python tests/dashboard_experiment_viewer_check.py --label verify-round3 --expect-viewer
[verify-round3/real-list/desktop] overflow=False w=1905/1905 h=1765 groups=5 runs=11 stages=7 ...
[verify-round3/real-run/desktop] overflow=False w=1905/1905 h=3340 tabs=['Ground truth', 'Experiment result'] toggles=11 boxes=34 recordedOpen=False ...
[verify-round3/real-list/narrow] overflow=False w=760/760 h=3290 groups=5 runs=11 stages=7 ...
[verify-round3/real-run/narrow] overflow=False w=760/760 h=4701 tabs=['Ground truth', 'Experiment result'] toggles=11 boxes=34 recordedOpen=False ...
[verify-round3/fixture/desktop] OK: 2 experiments grouped + timed, staged drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, missing sidecars
[verify-round3/fixture/narrow] OK: 2 experiments grouped + timed, staged drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, missing sidecars

python tests/dashboard_sidecars_check.py --label verify-round3 --expect-sidecars --base http://127.0.0.1:8124
[verify-round3/real/desktop] overflow=False w=1905/1905 h=5805 ... banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[verify-round3/real/narrow] overflow=False w=760/760 h=7182 ... banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False}
[verify-round3/fixture/desktop] OK: two tabs, one legend, classified boxes, verify styles, filters, reply, missing sidecar, unserved image, frame switch
[verify-round3/fixture/narrow] OK: two tabs, one legend, classified boxes, verify styles, filters, reply, missing sidecar, unserved image, frame switch

python tests/dashboard_browser_check.py --experiment-only
experiment pages OK: nav links, P1 grouped experiment list with run times + staged drill-down, P2 GPU card %/GB/°C + SVG chart + two-tab viewer with toggles/summary/pan/fit + collapsed recorded panel + definitions, P3 Pareto SVG + named quality checks
fallback OK: probe kept the GPU card live, panels followed the detail, pollers stopped after the run ended
```

(`...` elides only the zero-count fields already shown in the round-2 document;
the full payloads are in each folder's measurements JSON.)

### Server-side cost of a bigger raster (why no cap is needed)

Measured on a real 20 MP frame of this checkout (`7571x2619` JPEG, 1 834 774 B)
by calling the real `_render_preview` with no boxes:

| Served long side | PNG payload | Server render |
|---|---|---|
| 320 (gallery) | 65 540 B | 75 ms |
| 1600 (today's viewer) | 1 342 431 B | 288 ms |
| 2048 | 2 100 267 B | 459 ms |
| 4096 | 6 913 053 B | 965 ms |
| 7571 (native, re-encoded) | 17 247 883 B | 3152 ms |

Full detail serves the recorded JPEG instead: 1.8-2.4 MB per frame, no server
render, every pixel. That is why the chosen limit is "native, unmodified" and
not a number.

### Before / after measurements (real page, light theme)

| Measure | Before @1905x945 | After @1905x945 | Before @760x900 | After @760x900 |
|---|---|---|---|---|
| `scrollWidth / clientWidth` | 1905 / 1905 | 1905 / 1905 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none |
| Page height | 3340 | 3340 | 4655 | 4701 |
| Layer tick boxes on load (ground-truth tab, without masters) | 1 (Tiling) | 9 (8 layers + Tiling) | 1 | 9 |
| Master switches | 2 | 2 | 2 | 2 |
| Missed tick box | result tab only, only when count > 0 | both tabs, always (count 6) | same | same |
| Class / Not judged at count 0 | absent | present, disabled, `0` | absent | present, disabled |
| Viewer image (default) | 1600 px thumbnail | 1600 px thumbnail | same | same |
| Full detail | not available | original frame, 7571×2619 | not available | same |
| Overlay `viewBox` at full detail | - | `0 0 7571 2619` (= the image's natural size) | - | same |
| Gallery image width | 320 | 320 | 320 | 320 |
| Thumbnail response | 1 627 011 B PNG | 1 627 011 B PNG | same | same |
| Full-detail response | - | 2 422 688 B JPEG | - | same |
| Banned strings (`null` word / `not_measured` / `NaN` / `undefined`) | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no | 0 / no / no / no |
| Lowest measured key-text contrast | 5.02 | 5.02 | 5.02 | 5.02 |

Reading the table: the page grows by 46 px at 760 only (the extra toggle row
wraps); nothing overflows, no banned string appears, and the lowest contrast
stays above the 4.5:1 floor. Full detail costs about the same bytes as the
thumbnail it replaces and is the only way to see the 7571 px original.

### Controlled states (fixture, real Python modules, both viewports)

| State | Asserted rendering |
|---|---|
| Toggle set | Both tabs render the same nine layer tick boxes (Accurate, Wrong · position, Wrong · class, Wrong · extra, Wrong · missed, Not judged, Verify kept, Verify dropped, Tiling windows) plus the two masters; the masters differ per tab, the filters do not |
| Zero counts | `Not judged` has count 0 and is disabled; a frame with no boxes renders all eight layer boxes disabled at 0 |
| Missed | Enabled with count 1; unchecking hides the missed rectangle, rechecking restores it |
| Every toggle | Unchecking each enabled box hides exactly its layer (`data-category` / `data-decision`); rechecking restores the count |
| Full detail | Thumbnail 1600 px wide -> checking Full detail loads the 3200 px original, the overlay `viewBox` is 3200 wide, then unchecking returns to 1600 |
| Gallery | Ten tiles, every loaded image at most 320 px wide |
| Masters / tiling | Ground-truth tab: truth on, output off; result tab: output on, truth off; tiling off by default, 2 thin windows when on |
| Box styles, stats, stage strip, recorded panel | Unchanged from round 2 (all assertions kept) |
| Both viewports | No horizontal overflow, no banned strings, key-text contrast >= 4.5:1 |

### Screenshots

- Before: `reports/figures/dashboard-experiment-results-round3/before/before-real-run-{desktop,narrow}.png`,
  `before-measurements.json`.
- After (real page): `reports/figures/dashboard-experiment-results-round3/after/after-real-run-{desktop,narrow}.png`,
  `after-measurements.json` (with the toggle rows and preview cost).

### Acceptance checklist

- [x] Full detail option in the viewer at native resolution (7571×2619 on the
      real frame), with a size hint, a loading state, an error fallback and a
      disabled state for unservable frames.
- [x] The gallery stays on small thumbnails (max 320, asserted from
      `naturalWidth`), and the raster thumbnail cap is unchanged.
- [x] Payloads and render times measured before/after; the chosen limit
      (native, unmodified) is documented with the numbers that justify it.
- [x] Missed is a real toggle category in both tabs; every per-category and
      decision toggle is present even at count 0 (disabled with its count).
- [x] Master ground-truth/output switches and the tiling toggle are kept.
- [x] The final toggle model is documented (§5).
- [x] Every 603b51d behaviour and test stays green; no assertion was deleted.
- [x] Pure toggle logic lives in `outcomes.py` and the `full=1` contract in
      `experiment_api.py`, both unit-tested; the JS renderer stays thin.
- [x] Both required pytest gates green (1134 / 676 passed).
- [x] Real-browser DOM assertions at 1905x945 and 760x900 with
      `scrollWidth === clientWidth`, contrast >= 4.5:1 and no banned strings.


# Experiment group UX restructure - design

- **Status:** design only, not implemented. No dashboard code was changed.
- **Repo:** `G:\Project\Insite\Auto_annotate`, branch `feat/whole-frame-auto-annotation`.
- **HEAD when this was written:** `39c0584` (the task brief said `41f2182`; `41f2182` is its parent, so the brief was one commit stale).
- **Scope:** the four Experiment pages - `/experiment` (list), `/experiment/run?run=<id>` (run detail + frame viewer), `/experiment/compare`, `/experiment/single` - the Experiment read API, and the shell pieces they share (nav, page head, GPU strip).
- **Owner requirements:** the owner's complaints and the requested structure are reproduced verbatim in section 1 and treated as requirements. Two follow-up rules arrived while this was written and are folded in: (a) expectation-first design with slogan copy banned and a copy inventory required, (b) the nav/tabs may be rearranged.
- **Evidence:** screenshots and measurements in `reports/figures/dashboard-experiment-ux-audit/` (section 2.1). Baseline test run at this HEAD: `python -m pytest tests/dashboard -q` -> **711 passed, 1 skipped** in 14.33 s.

---

## 0. Design read

Reading this as: an internal operator console for one engineer who launches auto-annotation experiment runs and then reads their results, with a dense editorial-grid language, leaning toward the existing tokens plus progressive disclosure. It is not a landing page: the design-taste skill's landing rules are read for the parts that carry over (anti-slop, copy self-audit, one accent, no decorative eyebrows), and the ui-ux-pro-max priorities are applied in order - accessibility, interaction, performance, layout, typography, navigation, data display.

Dials: `DESIGN_VARIANCE: 3` (an operator tool, not a portfolio), `MOTION_INTENSITY: 1` (no decorative motion; state changes only), `VISUAL_DENSITY: 8` (data-dense console).

One rule above all others, from the owner's added instruction:

> For every page and section, ask "what would the user expect on this page?" and design around that expectation. Every heading, label, kicker and sentence must state a fact, a number or an action, or be removed.

---

## 1. Owner requirements

### 1.1 Complaints (verbatim)

| # | Owner's words | What it means for the design |
|---|---|---|
| C1 | "currently everything is too messy, does not make sense, hard to navigate ... too many text which carry no useful information." | Information architecture first: fewer surfaces, each text line must earn its place. The copy inventory (2.4) applies the rule line by line. |
| C2 | "Experiment tab: runs like A4, A5 are not grouped; if another experiment runs with the same step there is no way to tell which run belongs to which." | The current grouping is by arm (`A4 · pilot`, `A5 · pilot`), which is exactly backwards: arms are *inside* an experiment, and repeated runs of one arm are indistinguishable (only a 6-char hash). Group by experiment, nest arms, number repeated runs as versions. |
| C3 | "The run dropdown shows step descriptions that are repeated again on the frame viewer page." | Two real duplications: (a) the frame `<select>` lists the same 10 frames the gallery already shows; (b) the stage chain on the experiment row and the stage strip/stage cards on the run page say the same thing twice. Both duplicates are cut. |
| C4 | "i dont care if gpu available, ram is free, cpu or throughput time. i finished a run those are irrelevant." | Metrics policy (3.4): machine telemetry only while a run is live; a finished run shows outcome metrics only. The GPU strip follows the same rule outside the Compute page. |
| C5 | "Logs need a useful format and structure." | The log becomes a structured, filterable, grouped view (3.5), separate from the raw JSON artifacts. |
| C6 | "Frame viewer should show the full image with proper navigation." | Full frame fitted by default, prev/next, a frame counter, a thumbnail filmstrip, keyboard navigation (3.6). |

### 1.2 The structure the owner asked for

> experiment 1 (13 December) -> arms a1, a2, a3
> experiment 2 (15 December) -> arms a1, a2, a3, a4
> Clicking an experiment shows arm tabs; an arm with several runs shows version sub-tabs (a1_v1, a1_v2); clicking a version opens the frame viewer with proper navigation. Sub-tabs only when multiple versions exist.

The owner already chose that experiment identity is an **explicit experiment record written by the launcher**, not a display-only heuristic. Section 4 specifies that record exactly.

### 1.3 What the owner gets, in three lines

1. `/experiment` lists experiments (one per dated batch), each opening to arm tabs and, only when an arm ran more than once, version sub-tabs.
2. A version opens the run page, which is a frame viewer with real navigation, one stage strip, run totals and a structured log.
3. Hardware/throughput disappears from finished runs; logs stop being a raw table.

---

## 2. Current-state audit

### 2.1 Evidence

Captured on 2026-12-13 against a local `python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123`, light theme, using the repo's walkthrough approach (`tests/dashboard_ux_walkthrough.py`) extended with the Experiment routes. Full-page screenshots and the DOM inventory are in:

- `reports/figures/dashboard-experiment-ux-audit/measurements.json` - per page and viewport: text lines, headings, buttons, selects, links, element counts, overflow, console errors.
- `reports/figures/dashboard-experiment-ux-audit/shots/`:
  - `experiment-list-desktop.png`, `experiment-list-narrow.png`
  - `experiment-list-expanded-desktop.png`, `experiment-list-expanded-narrow.png` (`?experiment=a4-pilot`)
  - `run-detail-desktop.png`, `run-detail-narrow.png`
  - `run-detail-result-tab-desktop.png` (Experiment result tab + Verify stage selected)
  - `compare-desktop.png`, `compare-narrow.png`
  - `single-desktop.png`, `single-narrow.png`, `single-run-desktop.png`, `single-run-narrow.png`

Both viewports are 1905x945 and 760x900. No page overflows horizontally, no console error is raised, and the shell GPU strip is present on all of them.

### 2.2 Measured summary (desktop, 1905x945)

`chars` is `document.body.innerText.length` (the shell contributes roughly 700 of it).

| Page | chars | height px | controls | structure |
|---|---|---|---|---|
| `/experiment` | 1,289 | 945 | 0 buttons, 0 selects | 5 experiment groups, 11 nested runs |
| `/experiment?experiment=a4-pilot` | 4,377 | 1,765 | 0 buttons | 7 stage cards, 10 `<details>` |
| `/experiment/run?run=...5e6358` | **5,482** | **3,340** | **25 buttons, 13 inputs, 4 selects** | **81 `<details>`**, 2 tables, 11 images, 6 SVG |
| `/experiment/compare` | 5,259 | 2,693 | 0 buttons | 2 tables, 2 figures, 11 identical "run" links |
| `/experiment/single` | 1,037 | 945 | 6 buttons | run list |
| `/experiment/single?run=...` | 3,182 | 2,060 | 18 buttons | 15 tables, 7 `<details>` |

The run page is 4.2x the text of the experiment list and 3.5 screens tall. It is the page the owner actually reads results on, and it is the one carrying the most machine telemetry, duplicated stage text and controls.

### 2.3 Element ledger, page by page

Format: element - the user question it answers - verdict - reason / what replaces it. Verdicts are **keep**, **cut**, **merge**, **move**.

#### 2.3.1 Shell (shared by all four pages)

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Eyebrow `FOUR WORKFLOWS · ONE DECISION` | none | **cut** | The owner's own example of slogan copy. It states no fact, number or action, and appears on every page (`shell.js:111`). |
| Top-bar label `OPERATOR CONSOLE` | "what is this?" | **cut** | Second brand layer next to `AUTO-ANNOTATE` in the rail. One brand is enough. |
| Brand `AUTO-ANNOTATE` | "what is this?" | keep | The product name. |
| GPU strip `megabeast ● reachable · GPU1 free 20.0/20.0 GiB · GPU5 free 19.7/20.0 GiB · +4 more · 79°C` | "is a GPU free?" | **cut on Experiment pages; alert-only elsewhere** | C4: the owner does not care about free GPU/RAM while reading a finished run. The strip also says `79°C` with no label and hides 4 GPUs behind `+4 more`. Keep the full strip on Compute; elsewhere render only unreachable hosts (`bigbeast ● unreachable`) as an attention line. |
| `<h1>` on the run page reads `experiment-run` | "what page is this?" | **cut / fix** | The manifest title is not shown for `nav:false` pages, so the internal page key leaks as the heading (`shell.js:62-65`). The heading becomes `Run detail`. |
| Nav group `EXPERIMENT` with `Experiment runs`, `Compare arms`, `Single image` | "where do I go?" | **keep, rename one** | `Experiment runs` becomes `Experiments` (3.2). |
| Theme and collapse glyphs `«`, `☾` | "toggle" | keep | They have aria-labels; not part of this audit's cuts. |

#### 2.3.2 `/experiment` (experiment list)

| Element | Question | Verdict | Reason |
|---|---|---|---|
| h1 `Experiment runs` | "what is this?" | **keep, rename** | `Experiments`; no collision with Monitor > Runs once the word runs is gone. |
| Lede paragraph (`One row per experiment ... inspect its frames and boxes.`) | "what is this?" | **cut** | Explains a page you are already looking at. Nothing replaces it: the rows are self-describing. If a line is wanted, it is a count: `3 experiments · 11 runs`. |
| KPI `ACTIVE RUNS 0` | "is anything running?" | **cut** | The per-row status chip already answers it; `0` is the empty case. |
| KPI `GPU-HOURS THIS WEEK 0.0 h` | "what did it cost?" | **cut** | Always `0.0 h`: `summary.gpu_s_total` is written as `0.0` today (run_arm.py says GPU-seconds are not measurable yet). A permanently zero number is a lie with a unit. |
| KPI `BEST SEALED MICRO-F1 —` | "how good is the best?" | **cut** | No sealed run exists, so it prints an em dash. Quality lives on Compare. |
| Link `Compare arms →` | "compare" | **cut** | Duplicates the nav item of the same name on the same screen. |
| Experiment row `A4 · pilot` | "which experiment?" | **keep, re-key** | Identity moves to the explicit record (`Experiment 3`, `12 Dec 2026`); arm+split was only an identity by accident (C2). |
| Badge `CURRENT` | "which is newest?" | **cut** | The list is sorted newest first; the badge repeats the order. |
| Stage chain `tile → detect → nms → verify → find_all → merge → fuse` | "what does it do?" | **cut** | Longest text in the row, repeated verbatim on the run page (C3). Stages are a run-level fact. |
| `4 runs · 12 Dec 2026, 12:37 a.m.` | "how many, when?" | **keep** | The two facts a list row needs. Becomes `4 runs · latest 12 Dec 2026`. |
| Status chip `done` | "did it finish?" | keep | - |
| Nested run row (`5e6358`, time, status, frames, wall, GPU, exit) | "which run?" | **move / merge** | Becomes the version list inside the arm tab. `GPU 00:00:00` is **cut** (fake zero; C4). `frames`, `wall`, `exit` stay. |
| `Runs (4)` heading | "what is this list?" | **cut** | The version list is the arm tab's content; a heading for one list adds nothing. |
| Placeholder `Open to see the stages this experiment has been through.` | none | **cut** | A sentence that promises content instead of being content. |
| Narrative purpose `This experiment tiles the frame, detects ...` | "what does it do?" | **cut** | Repeats the stage strip on the run page, in the longest possible way (C3). |
| `Stage data from its newest run (12 Dec ...)` | "where from?" | **cut** | Provenance for a block that is being cut. |
| Scored result block (`SCORED RESULT OF THE NEWEST RUN`, Micro-F1, mIoU, tightness, per-class) | "how good?" | **move** | Moves to the run page's Run totals, where the run it describes is. |
| Stage cards (7) with `WHAT IT DOES` / `RECORDED RESULT` / definitions | "what happened?" | **cut from list** | The run page has the same cards. A list page that embeds a full run report is why it is 1,765 px when expanded. |
| Missing-stage chips + `Not recorded in this run: Tighten, Track.` | "what is absent?" | **cut from list** | Same fact, same reason; the run page keeps one line. |

#### 2.3.3 `/experiment/run` (run detail + frame viewer)

Header region:

| Element | Question | Verdict | Reason |
|---|---|---|---|
| h2 full run id `20261211T183722Z__A4__pilot__5e6358` | "which run?" | keep, demote | It is the identity (and the URL value), but it is 37 characters of machine text as the page title. Title becomes `A4 v1 · 5e6358`, with the full id as a mono subtitle. |
| Tags `arm A4`, `pilot`, `done` | "what is it?" | **keep arm + status; split only when mixed** | `pilot` is the only split today; printing it on every run is a constant. Shown when an experiment mixes splits. |
| 9 header stats: started, wall, ETA, frames, stage, TP/FP/FN, exit, config, git | "state of the run" | **keep 6, cut 2, keep 1 live** | `STARTED` is the raw UTC ISO string while every other date on the page is local - it becomes the local label. `ETA` is `—` on a finished run: cut when finished. `STAGE find_all` is the last stats row of a finished run: stale, cut when finished. `TP/FP/FN`, `frames`, `wall`, `exit`, `config`, `git` stay (config/git in a details). |
| Progress bar `100.0% · 10/10 frames` | "how far?" | **cut when finished** | `frames 10/10` already says it; a 100% bar on a finished run is decoration. Kept while running. |
| Live sample line `sample 19:16:50 · stage find_all · frame 9/10 · CPU 7.0% · RAM ... · elapsed · ETA` | "live state" | **cut when finished** | Machine telemetry after the run ended (C4). While running it moves into the Live section, not the header. |
| Link `← All runs` | "back" | **keep, relabel** | It goes to `/experiment`, which is the experiments list, not runs: `← Experiments`. Add a breadcrumb `Experiment 2 / A4 / v2`. |

Frame viewer:

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Section h3 `FRAME VIEWER` | "what is this?" | keep | - |
| Purpose paragraph (`Pick a frame. Ground truth is the human boxes; ...`) | "how do I read it?" | **cut / shorten** | 190 characters of explanation before any image. Replaced by one line of operation: `10 frames · ← → to move · click a thumbnail`. |
| Frame `<select>` with 10 full filenames | "which frame?" | **cut** | Duplicates the gallery (C3), and the filenames are unreadable while the gallery uses `Frame 1..10` - two naming schemes for one set. |
| Gallery of 10 thumbnails (`Frame 1..10`) | "which frame?" | **keep** | It becomes the filmstrip and the only frame selector. |
| Preview viewport + SVG overlay | "what happened on this frame?" | keep | - |
| Zoom out / Zoom in / Fit to window / 100% button / `100%` readout | "how do I look closer?" | **keep buttons, cut the duplicate readout** | Two `100%` strings appear next to each other (the button and the span). The button becomes `Actual size`, the span stays the live readout. |
| `Full detail (7571×2619 px)` + loading/error states | "can I see the original?" | keep | Real capability with a real size hint and honest fallback. |
| Hint `scroll to zoom · drag to pan` | "how do I use it?" | keep | One line, operational. |
| Figcaption frame filename | "which file?" | keep | - |
| Tabs `GROUND TRUTH` / `EXPERIMENT RESULT` | "truth or result?" | keep | Exactly two, as the owner asked. |
| Masters `Ground truth 34`, `Experiment output 36` | "show/hide a layer" | keep | - |
| 9 layer toggles (Accurate, Wrong · position, Wrong · class, Wrong · extra, Wrong · missed, Not judged, Verify kept, Verify dropped, Tiling windows) | "hide clutter" | keep | - |
| 10-entry legend (same labels as the toggles, long form) | "what do colours mean?" | **merge into the toggles** | `Accurate: matches a ground-truth object` repeats the toggle `Accurate 27`. Each toggle gets its swatch; the legend list is deleted. |
| Stats chips `27 Correct · 3 Wrong · ...` | "how many right/wrong?" | keep | - |
| Summary sentence `Ground truth has 34 objects; you proposed 36 - ...` | "how did it do in words?" | keep | Owner-requested in round 2; it is the accessible label of the chips. |
| Tab summary `Ground truth: 34 objects - Mixer 1, Person 32, Telehandler 1.` | "what is the truth made of?" | keep | Real composition. |
| Stage strip: 9 tabs | "which stage?" | keep | The owner asked for stage navigation above the image. |
| Per-tab state word `RECORDED` / `NOT RECORDED` x9 | "is there data?" | **cut** | Repeated 9 times. Not-recorded tabs are styled muted with a hollow marker; one line says `7 of 9 stages recorded`. |
| Stage purpose line `Tile: Cuts the frame ...` | "what does this stage do?" | keep | The single place the description appears (the cards below are removed). |
| `RECORDED OUTPUT` + state | "what did it output?" | **keep, rename** | `Tile output`; the state is a colour or an honest sentence, not a label repeated next to the tab's own label. |
| Stage lines (time, last frame counts, windows, service) | "the numbers" | keep | - |
| Stage note `The recorded windows are drawn as a thin grey layer.` / `This stage records counts, not boxes ...` | none | **cut** | Explains the implementation, not the result. |
| `No output was recorded for this stage in this run.` | "why empty?" | keep | Honest empty state. |
| Recorded boxes `<details>` (`33 boxes recorded · 30 kept · 3 dropped`) | "the detail" | keep | Collapsed by default, as the owner asked. |
| Sidecar filters (class/reason) | "narrow the rows" | keep | Inside the details only. |
| `<h3>STAGES</h3>` + purpose line + 7 stage cards + definitions | "the narrative" | **cut from the main flow; move definitions to one collapsed reference** | The same stage descriptions and numbers as the strip above. The definitions are the only unique content; they go into a `Stage reference` details. |
| `<h3>METRICS AND CHARTS</h3>` + `Live hardware, throughput and scored quality for this run.` | "what did it cost?" | **rename** | `Run totals`; the sentence is cut. |
| GPU / RAM / CPU cards | "the machine" | **cut when finished** | They describe the dashboard host, not the run: the GPU card says `unavailable` while the shell strip reports `79°C` from the GPU box on the same screen. Cut after the run ends (C4); kept in a Live section while running. |
| Sparklines, min/avg/max ranges | "history" | **cut when finished** | Same reason. |
| GPU utilisation/VRAM chart, GPU temperature chart, throughput chart | "how did it perform?" | **cut when finished** | Machine telemetry and throughput after the fact (C4). Kept while running. |
| `GPU time 00:00:00 · wall 00:39:28 · peak VRAM 0.0 B` | "the totals" | **keep wall, cut fake zeros** | GPU time is 0.0 because it was never measured; peak VRAM is 0.0 B. Print a value only when it was recorded and is positive, else nothing. |
| Per-class counts table / `no per-class counts in this run yet` | "per class" | **keep table when it has rows, cut the placeholder** | An empty table with an excuse is noise. |
| `LOG AND RAW DETAILS` + level filter + follow + log table + raw JSON blocks | "why did it do that?" | **split** | `Log` (structured, 3.5) and `Raw artifacts` (the JSON blocks) become two separate collapsed sections. |

#### 2.3.4 `/experiment/compare`

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Lede (`One row per scored run, so two arms ... beaten by a cheaper, better arm.`) | "what is this?" | keep, shorten | One sentence: `One row per scored run. Up and to the left is better: lower cost, higher F1.` |
| Pareto figure | "which arm is best value?" | **cut when empty** | With no sealed run it draws an empty frame plus `no sealed runs scored yet`. Draw it only when at least one sealed run is scored. |
| `11 pilot run(s) are in the tables below.` | "where did they go?" | **keep as one sentence with the empty note** | Merge the two notes into one. |
| Per-class recall bars (33 rows) | "recall per class" | **keep, fix labels** | Labels are `A1 · mixer` twice for two different A1 runs - the C2 ambiguity again. Each bar is labelled with its version (`A1 v1 · mixer`). |
| `WHAT THE QUALITY CHECKS MEAN` list | "what is B1?" | keep | Real explanations of the gating bars. |
| `ARM METRICS` + purpose line | "the table" | **keep heading, cut purpose** | The table header already says what the columns are. |
| 10-column table | "compare" | **keep, drop dead columns** | `GPU-s/frame` is `0.0 s`, `Peak VRAM` is `0.0 B`, `$/1k frames` is `—` for every row. Render a column only when at least one row has a real positive value. |
| `run` link text (x11) | "open" | **replace** | Eleven links all called `run` are indistinguishable to a screen reader and a user. The link text becomes the row label (`A1 v2`). |
| Quality badges per row (B1..B5 PASS/FAIL) | "why not better?" | keep | Maybe summarised as `2/4 pass` with the badges in a details; not required. |
| `PER CLASS` + purpose line + 33-row table | "per class detail" | **keep table, cut purpose** | The table header says it. |

#### 2.3.5 `/experiment/single`

This page is another lead's landed work (`single.css`, `single_runs.py`); the audit records it but the IA changes are limited to copy and the Experiment-group nav.

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Lede | "what is this?" | keep | One sentence, factual. |
| Mode tabs `VIEW A RUN` / `START A RUN` | "what do I want?" | keep | - |
| Run list (full run id + status + wall + boxes + arm + image) | "which run?" | keep, shorten id | The long id repeats in the detail header; the list can show the short form with the full id in `title`. |
| Refresh | "update" | keep | - |
| Empty state `Pick a run on the left ...` | "what now?" | keep | Teaches. |
| Detail facts (image, size, arm, wall, generated, config) | "identity" | keep | - |
| Service chips | "what did it talk to?" | keep | Relevant to a single-image run. |
| Images viewer with two sources + zoom controls | "what did it produce?" | keep | Same viewer interaction as the run page; the keyboard map should be shared (3.6). |
| Stages table + per-stage drills | "what happened?" | keep | This is the good version of the stage detail: a table with a drill per stage, not 7 cards of prose. |
| Final boxes table | "output" | keep | - |
| `summary.md` | "raw" | keep | - |

### 2.4 Copy inventory

Every visible string on the four pages that is a kicker, lede or slogan, with its verdict. Facts that stay are marked keep and are not repeated here. Exact current strings were read from the captured DOM.

| # | Current string | Where | Verdict | Replacement / why |
|---|---|---|---|---|
| 1 | `FOUR WORKFLOWS · ONE DECISION` | shell, every page | **cut** | The owner's named failure. No fact, number or action. |
| 2 | `OPERATOR CONSOLE` | shell top bar | **cut** | Second brand layer; `AUTO-ANNOTATE` remains. |
| 3 | `experiment-run` | run page h1 | **replace** | `Run detail`. It is the internal page key. |
| 4 | `Experiment runs` | nav + list h1 | **replace** | `Experiments`. |
| 5 | `One row per experiment (an arm on a dataset split), newest first, with its runs nested under it and each run's start time. Open an experiment to see the stages it has been through; open a run to inspect its frames and boxes.` | list lede | **cut** | Describes the page to the person looking at it. |
| 6 | `ACTIVE RUNS` | list KPI | **cut** | Per-row status answers it. |
| 7 | `GPU-HOURS THIS WEEK` | list KPI | **cut** | Permanently `0.0 h`; cost is not measurable yet. |
| 8 | `BEST SEALED MICRO-F1` | list KPI | **cut** | Prints `—`; quality lives on Compare. |
| 9 | `Compare arms →` | list action | **cut** | Duplicates the nav. |
| 10 | `CURRENT` | list badge | **cut** | The sort order already says it. |
| 11 | `tile → detect → nms → verify → find_all → merge → fuse` | list row | **cut** | Repeats the run page (C3). |
| 12 | `Open to see the stages this experiment has been through.` | list placeholder | **cut** | Promises content instead of being content. |
| 13 | `This experiment tiles the frame, detects objects, merges duplicate boxes, verifies each box with the VLM, searches for missed objects, merges duplicate boxes and fuses the result.` | list narrative | **cut** | 200+ chars repeating the stage strip; `merges duplicate boxes` even appears twice. |
| 14 | `Stage data from its newest run (12 Dec 2026, 12:37 a.m.).` | list narrative | **cut** | Provenance of a cut block. |
| 15 | `SCORED RESULT OF THE NEWEST RUN` | list narrative | **move** | To the run page, as `Scored result`. |
| 16 | `WHAT IT DOES` | stage cards | **cut** | The stage strip's purpose line is the one place. |
| 17 | `RECORDED RESULT` | stage cards | **cut** | Replaced by the strip's output panel; the reference uses `Recorded settings`. |
| 18 | `Not recorded in this run: Tighten, Track.` | stage cards | **keep once** | Real absence; stays in the `Stage reference` details on the run page. |
| 19 | `Pick a frame. Ground truth is the human boxes; the experiment result marks every proposed box right or wrong against them, with the recorded checker decisions.` | run viewer | **replace** | `10 frames · ← → to move · click a thumbnail`. The tabs name themselves. |
| 20 | `Frame` (select label) + 10 filenames | run viewer | **cut** | The filmstrip is the selector. |
| 21 | `RECORDED` / `NOT RECORDED` x9 | stage strip tabs | **cut** | Style the tab; add `7 of 9 stages recorded` once. |
| 22 | `RECORDED OUTPUT` | stage output | **replace** | `Tile output` (the active stage's name). |
| 23 | `The recorded windows are drawn as a thin grey layer.` | stage output | **cut** | Describes the implementation; the checkbox and the picture show it. |
| 24 | `This stage records counts, not boxes, so there is no per-stage image; the numbers above are its output.` | stage output | **cut** | Same. |
| 25 | `No output was recorded for this stage in this run.` | stage output | **keep** | Honest empty. |
| 26 | `100%` (button) and `100%` (readout) | viewer controls | **merge** | One readout; the button is `Actual size`. |
| 27 | `scroll to zoom · drag to pan` | viewer controls | **keep** | Operational. |
| 28 | 10 legend entries (`Accurate: matches a ground-truth object`, ...) | viewer | **merge** | Into the toggles as swatches; labels shorten to the toggle text. |
| 29 | `STAGES` + its purpose line | run page | **cut** | The strip above is the stages; a second heading for the same content is the duplication. |
| 30 | `METRICS AND CHARTS` | run page | **replace** | `Run totals`. |
| 31 | `Live hardware, throughput and scored quality for this run.` | run page | **cut** | Says nothing the section does not show. |
| 32 | `GPU unavailable` / `RAM ...` / `CPU ...` / `min ... · avg ... · max ...` | run page, finished run | **cut** | Machine telemetry after the run (C4), and about the dashboard host, not the run. |
| 33 | `GPU time 00:00:00 · wall 00:39:28 · peak VRAM 0.0 B` | run page | **replace** | `Wall 00:39:28` plus a value only when recorded and positive. |
| 34 | `no per-class counts in this run yet` | run page | **cut** | Empty placeholder. |
| 35 | `LOG AND RAW DETAILS` | run page | **split** | `Log` and `Raw artifacts`. |
| 36 | `One row per scored run, so two arms can be read side by side. The cost-vs-quality chart (Pareto) puts cheap and good up and to the left; a grey point is beaten by a cheaper, better arm.` | compare lede | **shorten** | `One row per scored run. Up and to the left is better: lower cost, higher F1.` |
| 37 | `no sealed runs scored yet` + `11 pilot run(s) are in the tables below.` | compare chart | **merge** | One sentence, and no empty chart frame: `No sealed run is scored yet; 11 pilot runs are in the tables below.` |
| 38 | `One row per scored run: quality, cost and the gating checks, so two arms can be read side by side.` | compare section | **cut** | Repeats the page lede and the table header. |
| 39 | `Precision, recall and F1 for each class, per arm - the detail behind the pooled numbers above.` | compare section | **cut** | The table header says it. |
| 40 | `run` (x11 link text) | compare table | **replace** | The row label (`A1 v2`), so the links are distinguishable. |

### 2.5 Duplication matrix

| Fact | Where it appears today | New home |
|---|---|---|
| Stage descriptions | list row stage chain, expanded stage cards, run stage strip purpose, run stage cards | stage strip purpose line (one), stage reference details (definitions only) |
| Stage numbers (ms, counts) | expanded cards, run strip output, run stage cards | stage strip output |
| Frame set | frame `<select>`, gallery, figcaption | filmstrip + counter + figcaption |
| Right/wrong counts | stats chips, summary sentence, outcome list, recorded panel | stats chips + summary sentence; outcome list in the collapsed panel |
| Legend labels | legend, toggles | toggles |
| Per-class results | list scored block, run per-class table, compare tables | run totals + compare |
| Arm identity | list group, run header, compare row | breadcrumb + version labels everywhere |

### 2.6 Expectation check per page

| Page | What the user expects on arrival | What is there today | Design answer |
|---|---|---|---|
| `/experiment` | The experiments, which arms each contains, what happened last. | One row per arm, stage chains, empty KPIs. | One row per experiment (dated), arm tabs, version rows. |
| `/experiment/run` | The run's output images, frame by frame, and whether they are right. | A 3.5-screen page: header stats, frame select + gallery, stage strip, 7 stage cards, hardware cards, charts, log. | Viewer first with real navigation; one stage strip; run totals; log. |
| `/experiment/compare` | Which arm is best overall, and what it costs. | 33 unlabelled recall bars, an empty Pareto, dead columns. | Version-labelled rows, no empty charts, no zero columns. |
| `/experiment/single` | Run one image and inspect every stage. | Already close: list + viewer + stage drills. | Copy fixes only. |

---

## 3. New information architecture

### 3.1 The tree

```
Experiment (explicit record: exp-YYYYMMDD-N, label "Experiment N", date)
└── Arm tab (run.json.arm: A1..A5)
    └── Version (chronological run of that arm in the experiment: v1..vN - sub-tabs only when N > 1)
        └── Run / frame viewer (/experiment/run?run=<run_id>)
            ├── Frame (filmstrip, prev/next, counter, keyboard)
            ├── Stage strip (one stage presentation)
            ├── Run totals (outcome metrics)
            └── Log / Raw artifacts
```

### 3.2 URLs and nav

| URL | Shows |
|---|---|
| `/experiment` | Experiment list; the newest experiment is open by default |
| `/experiment?experiment=exp-20261212-1` | One experiment open |
| `/experiment?experiment=exp-20261212-1&arm=A4` | Arm tab selected |
| `/experiment?experiment=exp-20261212-1&arm=A4&v=2` | Version sub-tab selected |
| `/experiment/run?run=<run_id>` | Run detail / frame viewer |
| `/experiment/compare` | Compare scored runs |
| `/experiment/single?run=<single_run_id>` | Single-image viewer |

Proposed nav change (`dashboard/routes.py`, `dashboard/static/js/shell.js`):

| Where | Today | Change | Why |
|---|---|---|---|
| Experiment group | `Experiment runs` | `Experiments` | The page is a list of experiments; "runs" collides with Monitor > Runs. |
| Experiment group | `Compare arms`, `Single image` | unchanged | Their jobs are distinct and already in the right group. |
| Shell head | eyebrow `FOUR WORKFLOWS · ONE DECISION` | **removed** | Slogan copy (owner rule). |
| Shell head h1 | `experiment-run` on the run page | `Run detail` (from the manifest even when `nav:false`) | Internal token leaked. `nav_payload()` gains every page with a `nav` flag; the rail filters, the title does not. |
| GPU strip | every page, always | Compute keeps it; other pages render only unreachable hosts, or the full strip while a run is live | C4. The strip is capacity context, not run context. |
| Monitor group | `Runs` | unchanged | With `Experiments` in the Experiment group there is no longer a word collision. |

The run page gains a breadcrumb (`Experiments / Experiment 2 / A4 / v2`) and previous/next run links inside the arm, so the tree is navigable in both directions.

### 3.3 Page-by-page specs

#### 3.3.1 `/experiment` - Experiments

Purpose: answer "which experiments exist, what is in each, what happened last" in one screen.

Layout, top to bottom:

1. **h1 `Experiments`** (from the manifest).
2. **One status line, only when it has a fact:** `11 runs in 3 experiments · none running` or `1 running`. No KPI band.
3. **Experiment rows**, newest first, each a `<details>`-style disclosure:
   - Summary: `Experiment 3` (strong), `12 Dec 2026` (dim), `1 arm · 1 run`, status chip, `latest 12 Dec 2026, 12:37 a.m.`.
   - Open: **arm tabs** (`A1 | A2 | A3 | A4 | A5`, only arms present, ordered by arm name), each with its run count when > 1.
   - Arm panel: if one version, one row `v1 · 12 Dec 2026, 12:37 a.m. · done · 10/10 frames · 00:39:28` that links to the run page. If several, **version sub-tabs** `v1 | v2 | v3` (only then) and the selected version's row with `Open frame viewer →`.
   - No stage chain, no narrative, no stage cards, no scored block on this page.
4. **Empty state:** `No experiment runs are recorded yet. Run an arm with scripts/annotation/run_arm.py.` (keep).
5. **Unassigned bucket**, only when non-empty: `4 runs not assigned to an experiment` with a one-line reason and a link to the assignment command.

Every row states a fact; there is no lede.

#### 3.3.2 `/experiment/run?run=<id>` - Run detail / frame viewer

Purpose: answer "which run is this, what did it produce frame by frame, was it right, and why".

**Header** (compact, one block):

```
Run detail                                        ← Experiments
A4 v1 · 5e6358                                    ● done
20261211T183722Z__A4__pilot__5e6358 · started 12 Dec 2026, 12:37 a.m. · 10 frames · 00:39:28 · exit 0
Micro-F1 81.6% · mIoU 79.9% · tightness 0.97       [or: Not scored yet]
[← A4 v0] [A4 v2 →]                                [Stage reference]
```

- Title = arm + version + short id; subtitle = full id + local start + frames + wall + exit.
- The scored line comes from `results.json` (micro-F1, mIoU, tightness).
- Previous/next run links exist only within the same arm.
- A failed run opens with `Failed: <last error message>` (from the last error event) and the log open.

**Frame viewer** (the primary surface):

- Toolbar: `Frame 3 / 10` · `‹ Prev` · `Next ›` · frame filename (truncated, `title` = full) · `Full detail (7571×2619 px)`.
- View controls: `Fit` (default), `Actual size`, `−`, `+`, live `100%`, hint `scroll to zoom · drag to pan`.
- Filmstrip: every manifest frame as a 320 px thumbnail with its number; selected state; vertical rail at >=1200 px, horizontal strip below the image on narrow screens. Unservable frame: labelled placeholder with the reason.
- Viewport: the whole frame fitted on load (`Fit`), wheel zoom at cursor, drag pan, no page scroll while dragging.
- Tabs: `Ground truth` | `Experiment result` (exactly two).
- Masters + layer toggles (each with its swatch and real count; zero-count toggles disabled, never removed).
- Stats chips, then the summary sentence, then the tab summary.
- No separate legend list.

**Stage strip** (directly under the viewer):

- Tabs in the run's recorded pipeline order; not-recorded stages stay (absence is a fact) and are styled muted with a hollow marker.
- One line: `7 of 9 stages recorded`.
- Active stage purpose line (the single description).
- Output panel: `<Stage> output`, then the recorded lines for this frame; `No output was recorded for this stage in this run.` when empty.
- Selecting a stage may enable exactly its layer (the existing behaviour) and may switch to the result tab.

**Stage reference** (`<details>`, collapsed): the definitions, the checker questions and the not-recorded chip list. This is where the old stage cards' unique content lives; the descriptions and numbers do not repeat.

**Run totals** (outcome metrics only for a finished run):

- `Wall 00:39:28` · `GPU time` only if recorded and > 0 · `Peak VRAM` only if recorded and > 0.
- `TP 135 · FP 14 · FN 47` when `results.json` exists.
- Per-class candidates/accepted table when it has rows.
- Scored result: micro-F1 with precision/recall, mIoU, tightness, per-class lines inside a details.

**Log** (`<details>`, open on failure): see 3.6.

**Raw artifacts** (`<details>`, collapsed): `run.json`, last stats sample (only while running), `summary.json`, `results.json`.

**Live addendum** (status `running` only): progress bar with `7/10 frames · ETA 12 min`, current stage, and a `Live` section with the GPU/RAM/CPU cards and the GPU/temp/throughput charts. When the run finishes these elements are removed from the DOM, not greyed out.

#### 3.3.3 `/experiment/compare` - Compare arms

- h1 `Compare arms`.
- One-sentence lede (36).
- Pareto figure only when at least one sealed run is scored; otherwise one sentence.
- Recall bars, one row per run labelled `<arm> v<n> · <class>` (or `<arm> · <class>` when the arm has one scored run).
- Quality-check explanations.
- Arm metrics table with dynamic columns (drop a column when every row has no real value) and row labels as the run link text.
- Per-class table.
- No purpose lines under headings.

#### 3.3.4 `/experiment/single` - Single image

Copy and id shortening only (2.3.5); the viewer keyboard map is shared with the run page.

### 3.4 Metric vocabulary

Three layers, never mixed:

| Layer | Examples | Live only? | Where |
|---|---|---|---|
| Machine telemetry | GPU util/VRAM/temp, RAM, CPU, throughput | **yes** - while a run is running | Live section of the run page, Compute page, GPU strip on Compute |
| Run outcome | frames done, wall time, exit code, per-stage ms, TP/FP/FN, per-class candidates/accepted | no | Header, stage strip, Run totals |
| Quality | micro-F1 (CI), mIoU, tightness, per-class P/R/F1, gating bars | no | Header scored line, Run totals, Compare |

A finished run never shows a machine-telemetry element. A value is printed only when it was recorded: no `0.0`, no `0.0 B`, no `00:00:00` for an unmeasured quantity, no `—` as a stat value (the em dash stays only inside table cells that need a column).

### 3.5 Logs

A structured view of `events.jsonl` (`seq, ts, level, stage, message`):

- **Header line:** `412 events · 8 warnings · 2 errors · last 19:16:50`.
- **Filters:** Level (All/info/warning/error, default All), Stage (All + the stages that appear, default All), `Follow tail` (on while running, off when finished).
- **Rows:** local time `HH:MM:SS` · level badge (info dim, warning amber, error rose) · stage (a column, not a chip per row) · message. A row with a multi-line message (a traceback) is a `<details>` whose summary is the first line.
- **Grouping:** the Stage filter is the grouping mechanism; no separate accordions that hide errors.
- **Failure:** the last error event is mirrored at the top of the page (`Failed: ...`) and the log opens.
- **No raw JSON in the log.** The JSONL artifacts stay in `Raw artifacts`.
- The table keeps its sticky header and its scroll container; no `min`/`avg`/`max`.

### 3.6 Frame viewer navigation and keyboard

| Key | Action |
|---|---|
| `←` / `→` | previous / next frame |
| `Home` / `End` | first / last frame |
| `[` / `]` | previous / next run in the same arm (when versions exist) |
| `F` | fit to window |
| `1` | actual size (100%) |
| `+` / `-` | zoom in / out |
| `G` / `R` | ground-truth tab / result tab |
| `T` | tiling layer |
| `?` | shortcut list |

Keys are ignored while focus is in an input, select, textarea or a summary element. The frame counter is `aria-live="polite"`; tabs use `role="tablist"`/`role="tab"` with `aria-selected`; the filmstrip items are buttons with `aria-pressed` and an accessible name (`Frame 4, selected`).

### 3.7 Visual and typographic rules for the Experiment pages

- Keep `tokens.css`; no new palette. One accent (the existing `--accent`) for interaction; emerald/amber/rose/violet stay status/outcome colours.
- No text below 11 px on these pages (the current 10 px labels are below the legibility floor).
- Headings state their subject (`Run totals`, `Log`), never a slogan.
- Tables and numbers use `--font-data`; prose and labels use `--font-display`-adjacent sans where the shell already does; no mixed serif.
- A box on screen means hierarchy; otherwise use `border-top` rules and space (the existing Editorial Grid language).
- Every section has one job; a section that only repeats another section is removed rather than restyled.

---

## 4. Experiment identity model (backend)

### 4.1 Where `run.json` is written today

- `scripts/annotation/run_arm.py` builds the run id (`make_run_id`: `20261211T183722Z__A4__pilot__5e6358`) and calls `RunStore.create(out_root, run_id, {...})` (`run_arm.py:578`).
- `RunStore.create` (`scripts/annotation/experiment/record.py:493-541`) writes `run.json` once, atomically, and creates the three streams.
- `run.json` today has exactly 11 top-level fields (`RUN_FIELDS`, `record.py:41-44`): `schema, run_id, arm, config_sha256, git_sha, split, frames, benchmark_lock_sha256, services, started_at, host`. Schema version is `1`.
- The dashboard reads it read-only through `dashboard/experiment_store.py` (`read_run`, `list_runs`); `arm + split` is the only identity available, which is why `experiment_view.group_runs` groups by it.
- `results.json` hashes `run.json` (`scripts/annotation/decide.py:313`), and the run store documents `run.json` as immutable ("written once"). **A migration must therefore never rewrite an existing `run.json`.**

### 4.2 The explicit experiment record

One file per experiment:

```
reports/experiments/_registry/<experiment_id>.json
```

Why there: `reports/experiments` is already the run root; `experiment_store.list_runs` skips directories without a `run.json` (it calls `read_run` on every child dir and drops `None`), and `decide.py` globs `*/results.json`, so `_registry/` is invisible to both. The underscore marks it as not a run. One file per experiment means no shared mutable file and no cross-experiment lock.

Schema (`schema: 1`, exact fields, no others):

```json
{
  "schema": 1,
  "experiment_id": "exp-20261213-1",
  "label": "Experiment 1",
  "date": "2026-12-13",
  "split": "pilot",
  "created_at": "2026-12-13T08:42:11Z",
  "created_by": "scripts/annotation/run_arm.py",
  "host": "Hasan",
  "legacy_runs": []
}
```

| Field | Type | Rules |
|---|---|---|
| `schema` | int | exactly `1` |
| `experiment_id` | str | `^exp-[0-9]{8}-[0-9]{1,3}$`, equal to the filename stem |
| `label` | str | non-empty, <= 80 chars, what the UI shows (`Experiment 1`) |
| `date` | str | `YYYY-MM-DD`, the local date the owner sees |
| `split` | str | may be `""`; a run of another split is refused on attach unless `--experiment` is explicit |
| `created_at` | str | ISO-8601 UTC |
| `created_by` | str | the writer (`scripts/annotation/run_arm.py` or the backfill) |
| `host` | str | `platform.node()` |
| `legacy_runs` | list[str] | run ids of schema-1 runs assigned by the backfill; empty for new experiments. A run id appears in at most one record (the loader reports a duplicate and keeps the lexicographically first). |

### 4.3 `run.json` schema 2

Bump `RUN_SCHEMA_VERSION` to `2` and add one required field:

```json
{"schema": 2, "run_id": "...", "experiment_id": "exp-20261213-1", "arm": "A1", ...}
```

Validation in `record.validate_run_meta`:

- `schema == 1` -> exactly today's 11 fields (legacy runs stay valid and unchanged).
- `schema == 2` -> exactly today's 11 fields plus `experiment_id`, which must be a non-empty string matching the experiment-id grammar.
- any other schema -> the existing unsupported-schema error.

The dashboard reads the field tolerantly (`meta.get("experiment_id")`), so a schema-1 run simply has no pointer.

### 4.4 Launcher rules (`scripts/annotation/run_arm.py`)

New CLI options:

```
--experiment <id>        attach to an existing experiment
--experiment-label TEXT  create a new experiment with this label
--new-experiment         create a new experiment with the next automatic label
```

Resolution order:

1. `--experiment` -> the record must exist. Split mismatch is refused unless the flag is repeated with `--allow-split-mix` (default: refuse).
2. `--experiment-label` / `--new-experiment` -> create.
3. neither -> attach to the newest experiment whose `date` is today's local date and whose `split` matches the run's split; create one if none.

Creation:

- `label` = `Experiment N` where N = (highest existing N) + 1, unless given.
- `experiment_id` = `exp-<YYYYMMDD of date>-<k>` where k is the smallest free number for that date.
- Write with `os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)`. A concurrent launcher hits `FileExistsError`, re-reads the record and uses it; an id collision retries with the next k (bounded).
- The record is written before `RunStore.create`, so `run.json` can carry the id. If the run then fails to start, an empty experiment remains - harmless and visible (0 runs); `experiments.py prune` can remove it.
- The run's split is recorded on the experiment. Nothing else about the run is copied into the record: the record is identity, the runs are the content.

### 4.5 Migration / backfill of existing `reports/experiments/*`

Command (new module `scripts/annotation/experiment/experiments.py`):

```
python scripts/annotation/experiment/experiments.py backfill --root reports/experiments --dry-run
python scripts/annotation/experiment/experiments.py backfill --root reports/experiments --write
python scripts/annotation/experiment/experiments.py assign <experiment_id> <run_id>
```

Rules:

- Never rewrite `run.json` (immutable, hashed by `results.json`). Legacy membership is written as `legacy_runs` in the record.
- Group each unassigned schema-1 run by `(local date of started_at, split)`. The local date uses the dashboard host's timezone - the same conversion as `experiment_view.time_label` - because that is the date the owner reads. A run without `started_at` is left unassigned with a printed note rather than forced into a group.
- Experiments are created in ascending date order so the labels follow the owner's mental model (`Experiment 1` = the oldest batch). Existing records keep their numbers; the backfill continues after the highest.
- Idempotent: a run already named by `run.json.experiment_id` or by any `legacy_runs` list is skipped. Re-running writes nothing.
- The dry run prints the exact table (below) and writes no file.

Real result on this checkout (11 runs, all `pilot`, computed with the dashboard's own time conversion):

| Experiment | Date (local) | Arms (versions) | Runs |
|---|---|---|---|
| Experiment 1 | 10 Dec 2026 | A1 (v1 2:43 p.m., v2 9:16 p.m.), A3 (v1 10:33 p.m.) | 3 |
| Experiment 2 | 11 Dec 2026 | A3 (v1 7:01 a.m.), A4 (v1 12:16 p.m., v2 12:52 p.m., v3 2:35 p.m.), A2 (v1 4:40 p.m.), A5 (v1 5:17 p.m., v2 6:08 p.m.) | 7 |
| Experiment 3 | 12 Dec 2026 | A4 (v1 12:37 a.m.) | 1 |

This is exactly the owner's requested shape (a dated experiment containing arms, versions only when an arm repeated). Note the A4 run at `20261211T183722Z` belongs to **12 Dec** locally, not 11 Dec - grouping by the UTC date would put it in the wrong experiment, which is why the rule is the local date.

### 4.6 How the dashboard groups by it

`dashboard/experiment_store.py` gains `ExperimentRecord` and `list_experiments(out_root)`:

- read `_registry/*.json` tolerantly (a bad file is skipped with a `problem` note, never fatal);
- return records sorted by `(date, id)`.

`dashboard/experiment_view.py` replaces `group_runs(rows)` with `build_experiment_tree(records, runs)`:

1. Build `run_id -> experiment_id` from `legacy_runs`.
2. For each run row: `experiment_id = row.experiment_id or legacy_index.get(run_id)`; no id -> the `unassigned` bucket.
3. A run whose `experiment_id` has no record is grouped under that id with `record_missing: true` (shown with a warning chip), never silently merged elsewhere.
4. Per experiment: arms sorted by arm name; per arm, runs sorted by `started_at` ascending -> `version = index + 1`, `label = "A4 v2"` when the arm has more than one run, else `"A4"`, `show_versions = run_count > 1`.
5. Experiment order: `date` descending, then id. The newest experiment is the default selection.
6. Every field printed is built here as a display string (the existing thin-renderer rule); the JS prints it.

---

## 5. API contract

### 5.1 Endpoints

| Endpoint | Today | Design |
|---|---|---|
| `GET /api/experiment/experiments` | list of arm·split groups with nested runs + stage chains | **changed**: `{experiments: [...], unassigned: {run_count, runs}}`, the tree of 4.6 |
| `GET /api/experiment/experiments/{key}` | staged narrative + scored result of the newest run | **removed** (no consumer after 3.3.1; the run page owns stages and results). Tests for it are removed with it. |
| `GET /api/experiment/runs` | flat run rows | keep unchanged (it is the raw list the tree is built from; `tests/dashboard_sidecars_check.py` picks its run id from it) |
| `GET /api/experiment/runs/{run_id}` | detail + `display.hardware` always + `last_stats` | **changed**: adds `experiment` (breadcrumb + prev/next), removes `display.hardware` and `last_stats` when the run is not running |
| `GET /api/experiment/runs/{run_id}/stats`, `/events`, `/stream` | live streams | unchanged |
| `GET /api/experiment/runs/{run_id}/preview/{frame}` | thumbnail / `plain` / `max` / `full` | unchanged |
| `GET /api/experiment/runs/{run_id}/sidecars/{frame}` | frame sidecar view | unchanged |
| `GET /api/experiment/runs/{run_id}/outcomes/{frame}` | outcomes + `match` + `stage_tabs` | unchanged shape; the page stops printing the duplicated stage narrative |
| `GET /api/experiment/compare` | one row per scored run | **changed**: each row gains `version` and `label`; `display` gains `columns` (the columns with a real value) |
| `GET /api/system/live` | probe snapshot | unchanged; the finished-run page simply stops calling it |

### 5.2 New list payload

```json
{
  "experiments": [
    {
      "experiment_id": "exp-20261212-1",
      "label": "Experiment 3",
      "date": "2026-12-12",
      "date_label": "12 Dec 2026",
      "split": "pilot",
      "arm_count": 1,
      "run_count": 1,
      "latest_status": "done",
      "latest_time": "12 Dec 2026, 12:37 a.m.",
      "record_missing": false,
      "arms": [
        {
          "arm": "A4",
          "run_count": 1,
          "show_versions": false,
          "versions": [
            {
              "run_id": "20261211T183722Z__A4__pilot__5e6358",
              "version": 1,
              "label": "A4",
              "status": "done",
              "started_label": "12 Dec 2026, 12:37 a.m.",
              "frames": "10/10",
              "wall": "00:39:28",
              "exit_code": "0",
              "scored": true
            }
          ]
        }
      ]
    }
  ],
  "unassigned": {"run_count": 0, "runs": []}
}
```

### 5.3 Run detail additions

```json
"experiment": {
  "experiment_id": "exp-20261212-1",
  "label": "Experiment 3",
  "date_label": "12 Dec 2026",
  "arm": "A4",
  "version": 1,
  "version_label": "A4 v1",
  "show_versions": false,
  "run_count": 1,
  "prev_run_id": null,
  "next_run_id": null
}
```

### 5.4 Fields removed or gated

| Field | Where | Rule |
|---|---|---|
| `display.hardware` | run detail | only while `status == "running"` (null otherwise) |
| `last_stats` | run detail | only while running |
| `display.eta`, `display.stage`, `display.progress_pct` | run detail header | printed only while running (the fields stay in the payload for the list rows that share `_run_display`) |
| `display.gpu_time` | run rows | removed from the row display (always `00:00:00` today); `gpu_s_total` stays raw |
| Experiment narrative fields (`purpose`, `stages`, `missing`, `missing_text`, `result`, `narrative_run`) | `/api/experiment/experiments/{key}` | removed with the endpoint |
| `display` cost columns with no real value | compare page | not rendered (page rule), values stay in the payload |

---

## 6. Files touched

Backend / data:

- `scripts/annotation/experiment/record.py` - schema 2, `experiment_id` in the field set and the validator.
- `scripts/annotation/experiment/experiments.py` - **new**: record read/write, id/label allocation, backfill and assign.
- `scripts/annotation/run_arm.py` - the three experiment flags, resolution, the record write before `RunStore.create`, `experiment_id` in `run_meta`.
- `dashboard/experiment_store.py` - `ExperimentRecord`, `list_experiments`, tolerant registry reading.
- `dashboard/experiment_view.py` - `build_experiment_tree` replaces `group_runs`; version labels; date labels; the narrative builders that only the removed endpoint used are deleted (`build_stage_view` stays for the run page).
- `dashboard/experiment_api.py` - the new list payload, the run-detail `experiment` block and the field gating, the compare labels; removes `/api/experiment/experiments/{key}`.
- `dashboard/outcomes.py` - legend merged into the toggles (toggle entries carry their swatch/style), no other rule change.

Shell:

- `dashboard/routes.py` - `Experiment runs` -> `Experiments`; nav payload includes non-nav pages for their titles.
- `dashboard/static/js/shell.js` - remove the eyebrow and `OPERATOR CONSOLE`; fix the detail-page h1; GPU-strip visibility rule.
- `dashboard/static/css/shell.css` - the strip's alert-only presentation (small).

Frontend pages:

- `dashboard/experiment_pages/experiment.html` - unchanged except the script list (no new deps).
- `dashboard/experiment_pages/experiment_run.html` - script list after the JS split.
- `dashboard/static/js/pages/experiment.js` - experiment list, arm tabs, version sub-tabs.
- `dashboard/static/js/pages/experiment_run.js` - becomes the data/orchestration module; the render is split into `experiment_run_header.js`, `experiment_run_viewer.js`, `experiment_run_stages.js`, `experiment_run_log.js`.
- `dashboard/static/js/pages/experiment_compare.js` - labels, dynamic columns, no empty charts.
- `dashboard/static/js/pages/single.js` - short ids only.
- `dashboard/static/js/experiment.js` - shared chip/stage helpers after the stage-card removal.
- `dashboard/static/css/experiment.css` - split into `experiment.css` (shared + list), `experiment-run.css`, `experiment-compare.css`.

Docs and tests:

- `docs/experiments/experiment-record.md` - **new**: the record contract, the launcher rules and the backfill.
- `tests/dashboard/test_experiment_store.py`, `test_experiment_view.py`, `test_experiment_api.py`, `test_outcomes.py`, `test_experiment_pages.py`, `tests/test_dashboard_experiment_viewer_contract.py` - updated/added.
- `tests/dashboard_experiment_ux_check.py` - **new**: the Playwright check for the four pages (budgets in 8.3).
- `tests/dashboard_experiment_viewer_check.py`, `tests/dashboard_experiment_results_check.py`, `tests/dashboard_sidecars_check.py`, `tests/dashboard_browser_check.py` - stale assertions follow the redesign (never deleted without an equivalent).
- `reports/figures/dashboard-experiment-ux-audit/` - this audit's before shots; each slice adds an `after-<slice>/` folder.

Not touched: `dashboard/single_runs.py`, `dashboard/single_api.py`, `dashboard/static/css/single.css`, `scripts/annotation/experiment/config.py` (no change needed), the pipeline stages, and the untracked files in the checkout.

---

## 7. Implementation slices, ownership and parallelism

Order is dependency order; parallel lanes are named. Every slice ends with its tests green and a screenshot.

| Slice | Work | Owns (files) | Depends on | Parallel with |
|---|---|---|---|---|
| **S1 - Identity model** | Registry record, schema 2, launcher flags, backfill (dry run on real data), store reads | `scripts/annotation/experiment/record.py`, `scripts/annotation/experiment/experiments.py` (new), `scripts/annotation/run_arm.py`, `dashboard/experiment_store.py`, `docs/experiments/experiment-record.md`, `tests/dashboard/test_experiment_store.py` | - | S7 (shell) |
| **S2 - Tree API** | `build_experiment_tree`, new list payload, remove the narrative endpoint, run-detail `experiment` block, compare labels, field gating | `dashboard/experiment_view.py`, `dashboard/experiment_api.py`, `tests/dashboard/test_experiment_view.py`, `tests/dashboard/test_experiment_api.py` | S1 contract (can start against the JSON fixture in this doc) | S3 if it uses the fixture |
| **S3 - Experiments page** | List rows, arm tabs, version sub-tabs, URL state | `dashboard/static/js/pages/experiment.js`, `dashboard/experiment_pages/experiment.html`, `dashboard/static/css/experiment.css` (list block) | S2 payload | S4-S6 |
| **S4 - Run header + totals** | Compact header, breadcrumb, prev/next, metrics policy, scored line, remove live elements when finished | `dashboard/static/js/pages/experiment_run_header.js` (new), the metrics part of `experiment_run.js`, `dashboard/static/css/experiment-run.css` (header/totals block) | S2 | S5, S6 |
| **S5 - Frame viewer** | Filmstrip replaces the select, counter, prev/next, keyboard map, legend merged into toggles, fit default | `dashboard/static/js/pages/experiment_run_viewer.js` (new), `dashboard/outcomes.py`, `dashboard/static/css/experiment-run.css` (viewer block) | S4's file split | S4 (different file), S6 |
| **S6 - Stage strip + logs** | One stage presentation, stage reference details, structured log | `dashboard/static/js/pages/experiment_run_stages.js`, `experiment_run_log.js` (new), `dashboard/static/js/experiment.js`, `dashboard/static/css/experiment-run.css` (strip/log block) | S4's file split | S4, S5 |
| **S7 - Shell, nav, copy sweep** | Remove the eyebrow and `OPERATOR CONSOLE`, fix the h1, rename the nav item, GPU-strip rule | `dashboard/routes.py`, `dashboard/static/js/shell.js`, `dashboard/static/css/shell.css` | - | S1 |
| **S8 - Compare** | Version labels, dynamic columns, empty-chart rule, link text | `dashboard/static/js/pages/experiment_compare.js`, `dashboard/static/css/experiment-compare.css` (new), the compare part of `dashboard/experiment_api.py` | S2 | S3-S6 |
| **S9 - Verification** | New browser check, budgets, after screenshots, docs | `tests/dashboard_experiment_ux_check.py`, `reports/figures/dashboard-experiment-ux-audit/after/` | S1-S8 | - |

Shared-file protocol:

- A file has exactly one owner per slice. S2 owns `experiment_api.py` for the whole set of API changes in section 5; other slices send the exact field change, not a patch to that file.
- Before S4-S6 start, S4 splits `experiment_run.js` into the four modules (a no-behaviour-change commit) and `experiment.css` into three files. After the split, S4/S5/S6 own different files.
- `dashboard/outcomes.py` is owned only by S5.
- If two slices need the same file after all, the later one rebases after the earlier one merges; no parallel edits to one file.

Suggested parallel wave after S1 and the S2 fixture: S3, S4, S7, S8 (four sessions); then S5 and S6 after S4's split; S9 last.

---

## 8. Verification plan

### 8.1 Tests

- `python -m pytest tests/dashboard -q` - baseline 711 passed, 1 skipped at `39c0584`; must stay green (no assertion deleted without an equivalent).
- New unit tests:
  - registry: schema validation (exact fields, bad id, bad date, duplicate legacy run), id/label allocation, `O_EXCL` concurrent create, attach by date/split, split refusal.
  - backfill: the real 11-run shape -> 3 experiments with the versions in 4.5; idempotency; dry run writes nothing; never touches `run.json`.
  - grouping: record precedence over legacy; dangling `experiment_id`; unassigned bucket; version order by `started_at` (not by the label); sub-tabs only when > 1.
  - API: the list payload, the run-detail `experiment` block, the removed endpoint (404), `display.hardware` absent on a finished run, compare `label`/`columns`.
- Contract/UI tests (`tests/test_dashboard_experiment_viewer_contract.py`): no `FOUR WORKFLOWS`/`OPERATOR CONSOLE` in the shell source; one `<h1>` per page; the nav says `Experiments`; no hardware card on a finished run; the legend list is gone and every toggle has a swatch; the frame select is gone and the filmstrip exists.

### 8.2 Browser check (new `tests/dashboard_experiment_ux_check.py`)

Runs against the live dashboard on 8123 with Playwright at 1905x945 and 760x900, light theme, and asserts for each of the four pages:

- `document.documentElement.scrollWidth === clientWidth` (no horizontal overflow);
- no banned strings (`null` word, `not_measured`, `NaN`, `undefined`);
- key-text contrast >= 4.5:1;
- the shell has no slogan line;
- the run page on a finished run has **no** `[data-metric="gpu"]`, no GPU/temp/throughput chart, no `#last-sample`;
- the frame viewer: `←`/`→` change the selected filmstrip item and the preview `src`; `Home`/`End`; `F`/`1` change the zoom readout; the frame counter updates;
- arm tabs and version sub-tabs: a multi-arm experiment shows one tab per arm; a version sub-tab strip appears only for an arm with more than one run;
- the stage strip has one presentation: no `#stage-cards` in the main flow, one purpose line;
- the log filter by level reduces the visible rows and the error rows are expandable.

Fixtures: an in-process dashboard over a fabricated run root (as the existing checks do), with a 3-arm experiment and an arm with 3 versions, plus the real pages.

### 8.3 Budgets (asserted, so the cut is measurable)

| Page | Measure | Today | Budget |
|---|---|---|---|
| `/experiment` (collapsed) | body text chars | 1,289 | <= 900 |
| `/experiment` (one experiment open) | body text chars | 4,377 | <= 1,700 |
| `/experiment` | stage cards | 7 | 0 |
| `/experiment/run` (finished) | body text chars | 5,482 | <= 2,600 |
| `/experiment/run` (finished) | `<details>` | 81 | <= 40 |
| `/experiment/run` (finished) | buttons / inputs / selects | 25 / 13 / 4 | <= 14 / <= 8 / <= 4 |
| `/experiment/run` (finished) | hardware cards / GPU charts | 3 / 2 | 0 / 0 |
| `/experiment/compare` | body text chars | 5,259 | <= 3,800 |
| `/experiment/compare` | empty chart frames | 1 | 0 |

The budgets are not a style target: each is the measured consequence of a named cut in section 2, and the check fails if a cut is undone.

### 8.4 Screenshots

- Before (this audit): `reports/figures/dashboard-experiment-ux-audit/shots/` (13 shots) and `measurements.json`.
- After each slice: `reports/figures/dashboard-experiment-ux-audit/after-<slice>/` with the same route/viewport matrix, plus `after-measurements.json`.
- The final acceptance set is the four pages at both viewports plus the run page with the result tab and a stage selected.

---

## 9. Needs decision

These genuinely need the owner; each has a recommended default so a session can proceed.

1. **Experiment date source.** Is the experiment's date the day its first run started (my default: the launcher records today's local date at creation), or should the owner be able to name it (`--date 2026-12-13`)?
2. **Mixing splits.** Can one experiment contain `pilot` and `sealed` runs? Recommended: no by default, an explicit override flag, and the split shown per version when mixed.
3. **Experiment labels.** `Experiment 1`, `Experiment 2` auto-numbered (recommended, matches the owner's example) or free-text labels only?
4. **Where `Single image` belongs.** Keep it in the Experiment group (recommended; it is a one-image experiment) or move it under Workflows?
5. **The GPU strip.** Recommended: full strip on Compute only, an unreachable-host alert elsewhere, and the full strip while a run is live. Is the alert line wanted at all?
6. **Run page scope.** One page with the viewer first (recommended) or page-level tabs (`Frames | Stages | Log`) so each surface is short?
7. **Legacy run assignment.** Accept the date·split backfill (4.5) for the 11 existing runs, or should the owner assign them by hand with `experiments.py assign`?

---

## Appendix A - screenshot index

All in `reports/figures/dashboard-experiment-ux-audit/shots/`, light theme, full page:

| File | Route | Viewport |
|---|---|---|
| `experiment-list-desktop.png` / `-narrow.png` | `/experiment` | 1905x945 / 760x900 |
| `experiment-list-expanded-desktop.png` / `-narrow.png` | `/experiment?experiment=a4-pilot` | both |
| `run-detail-desktop.png` / `-narrow.png` | `/experiment/run?run=20261211T183722Z__A4__pilot__5e6358` | both |
| `run-detail-result-tab-desktop.png` | same, result tab + Verify stage | 1905x945 |
| `compare-desktop.png` / `-narrow.png` | `/experiment/compare` | both |
| `single-desktop.png` / `-narrow.png` | `/experiment/single` | both |
| `single-run-desktop.png` / `-narrow.png` | `/experiment/single?run=20261211T180227Z__pilot_A4` | both |

## Appendix B - method notes

- The walkthrough was the repo's `tests/dashboard_ux_walkthrough.py` pattern (measure -> screenshot -> JSON), extended to the Experiment routes in a throwaway script outside the checkout; no repo file was added for the capture.
- Chromium: `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`. The `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` value in this shell points at the chrlauncher build, which does not exist on this machine; the existing checks fall back for the same reason.
- The dashboard ran from this checkout on `127.0.0.1:8123` for the capture; it was stopped afterwards.
- No real run, dataset or dashboard code was modified. The only writes are this document and the screenshots/measurements under `reports/figures/dashboard-experiment-ux-audit/`.

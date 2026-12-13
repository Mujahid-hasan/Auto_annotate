# All-pages dashboard UX restructure - design

- **Status:** design only, not implemented. No dashboard code was changed by this document.
- **Repo:** `G:\Project\Insite\Auto_annotate`, branch `feat/whole-frame-auto-annotation`.
- **HEAD when this was written:** `f031d1d` (`feat(dashboard): S7 shell copy sweep, manifest titles and GPU strip rule`). The Experiment-group design (`docs/superpowers/specs/2026-12-13-dashboard-experiment-ux-design.md`) is approved and being implemented in this checkout; its shell slice (S7) had already landed at this HEAD, so the shell audited here is the post-S7 shell (no eyebrow, no `OPERATOR CONSOLE`, GPU strip alert-only outside Compute).
- **Scope:** every page in `dashboard/routes.py` outside the Experiment group - `/crop-verification`, `/annotation`, `/inference`, `/classifier/results`, `/classifier/analysis`, `/export`, `/` (Overview), `/runs` (list and report), `/progress`, `/compute`, `/logs`, `/controls` - plus the shell-level information architecture: what each nav group holds, and what merges, renames or disappears.
- **Out of scope:** the four Experiment pages and the experiment identity model; they are specified by the Experiment design. This document only fixes the Experiment group's nav entries and points at that document for the pages.
- **Owner requirements:** the owner's complaints are reproduced verbatim in section 1 and treated as requirements. The added copy rule is applied line by line in 2.5.
- **Evidence:** `reports/figures/dashboard-allpages-ux-audit/` - `measurements.json` (per page and viewport: text, height, controls, elements, overflow, console errors), `page-text.json` (the visible text of every page), `shell-text.json` (the shell's share of that text), and `shots/` (24 screenshots). Section 2.1.
- **Baseline test run at this checkout:** `python -m pytest tests/dashboard -q` -> **729 passed, 1 skipped** in 14.86 s.

---

## 0. Design read

Reading this as: an internal operator console for one engineer who runs auto-annotation jobs, watches them, and then reads their results, with a dense editorial-grid language (Space Grotesk headings, JetBrains Mono data, 2 px rules, 2 px radii), leaning toward the existing tokens plus progressive disclosure. It is not a landing page: the design-taste skill's landing rules are read only for the parts that carry over (anti-slop, the copy self-audit, one accent, no decorative eyebrows), and the ui-ux-pro-max priorities are applied in order - accessibility, interaction, performance, layout, typography, navigation, data display.

Dials: `DESIGN_VARIANCE: 3` (a tool, not a portfolio), `MOTION_INTENSITY: 1` (state changes only), `VISUAL_DENSITY: 8` (a data console).

Two rules decide most of this document:

> **The expectation rule (owner):** for every page and section, ask "what would the user expect on this page?" and design around that expectation. Every heading, label, kicker and sentence must state a fact, a number or an action, or be removed.

> **The relevance rule (owner):** machine telemetry (GPU, RAM, CPU, throughput) is relevant only where the machine is the subject - Compute and a live run. A finished run shows its outcome. A page that is not about hardware does not show hardware.

---

## 1. Owner requirements

### 1.1 Complaints (verbatim)

| # | Owner's words | What it means for the design |
|---|---|---|
| O1 | "everything is too messy, does not make sense, hard to navigate" | The IA is the first problem: 15 nav rows in 6 groups, two entries that both mean "one image", two meanings of "run", and a "System" group holding one action page and one log page. Section 3 restructures it. |
| O2 | "too many text which carry no useful information" | Every page gets a copy inventory entry for every kicker, lede, intro, caption and empty state (2.5), and a text budget (8.3). The main offenders are page ledes that explain the page you are looking at, group intros above one-line button lists, and two-sentence empty states stacked on top of each other. |
| O3 | "i dont care if gpu available, ram is free, cpu or throughput time. i finished a run those are irrelevant" | The same three-layer metric policy as the Experiment design (section 5.1): machine telemetry only while a run is live or on Compute; a finished run shows outcome metrics only. The shell strip already follows this after S7; the remaining hardware noise is inside pages (Progress run facts, the Runs report's GPU chart, the Overview attention line). |
| O4 | "the log could be better represented with useful format and structure" | `/logs` becomes a structured, filterable, grouped tail with a sticky header, one line per event and an expandable detail only for multi-line messages (4.7). |
| O5 | "what would the user expect on this page?"; banned: slogan copy like `FOUR WORKFLOWS · ONE DECISION` | Applied per page in 2.7 (the expectation check) and per string in 2.5 (the copy inventory). The eyebrow is already gone at this HEAD. |

### 1.2 What the owner gets, in three lines

1. A nav that says what each page is for: 5 groups, no duplicate names, Overview first.
2. Every page leading with the thing it exists to answer, and nothing else on it that repeats that answer.
3. Logs that read like a log, Compute that reads like a machine room, and no GPU number on a page that is not about a GPU.

---

## 2. Current-state audit

### 2.1 Evidence

Captured on 2026-12-13 against `python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8132`, light theme, Chromium (`D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe`), with the repo's walkthrough pattern (`tests/dashboard_ux_walkthrough.py`) extended to every route. Both viewports are **1905x945** and **760x900**. Files:

- `reports/figures/dashboard-allpages-ux-audit/measurements.json` - per page and viewport: body text chars, page height, overflow, headings, buttons, selects, `<details>`, tables, nav, links, GPU strip text, console errors.
- `reports/figures/dashboard-allpages-ux-audit/page-text.json` - the visible text of each page, for the copy inventory.
- `reports/figures/dashboard-allpages-ux-audit/shell-text.json` - the shell's own text (294 chars on a normal page: top bar 3, GPU strip 22, rail 261, page head 8).
- `reports/figures/dashboard-allpages-ux-audit/shots/` - 24 screenshots, `<route>-desktop.png` and `<route>-narrow.png` for the 12 routes (full page).

No page overflows horizontally at either viewport and no page raises a console error.

### 2.2 Measured summary

Body text is `document.body.innerText.length`, so it includes the shell. The shell contributes 294 chars on a normal page (the rail alone is 261) and 458 on Compute (the full GPU strip). `controls` counts buttons / selects / `<details>` / tables.

| Page | body chars | content chars (body - shell) | height px | controls (b/s/d/t) |
|---|---|---|---|---|
| `/` Overview | 764 | 470 | 945 | 2 / 0 / 0 / 0 |
| `/runs` | 985 | 691 | 945 | 3 / 3 / 0 / 0 |
| `/progress` | **4,996** | **4,702** | **2,191** | 19 / 0 / 2 / 0 |
| `/compute` | 2,593 | 2,135 | **1,750** | **17** / 0 / 0 / 0 |
| `/logs` | **15,727** | **15,433** | 945 | 5 / 3 / **201** / 1 |
| `/controls` | 1,122 | 828 | 945 | 12 / 0 / 0 / 0 |
| `/crop-verification` | 1,569 | 1,275 | 1,049 | 4 / 3 / 2 / 0 |
| `/annotation` | 1,408 | 1,114 | 954 | **21** / 4 / 3 / 0 |
| `/inference` | 1,241 | 947 | 993 | 8 / **8** / 3 / 0 |
| `/export` | 1,197 | 903 | 945 | 5 / 4 / 0 / 0 |
| `/classifier/results` | 4,502 | 4,208 | **4,069** | 10 / 3 / **50** / 3 |
| `/classifier/analysis` | 2,548 | 2,254 | 1,028 | 2 / 1 / 1 / 1 |

Narrow heights show how much of the console is vertical rather than horizontal: `/compute` 3,550 px, `/progress` 3,239 px, `/classifier/results` 5,222 px, `/logs` 1,701 px, `/controls` 1,767 px.

The three outliers are the ones the owner is complaining about: **Logs** is 15 thousand characters of expandable rows; **Classifier Results** is four thousand pixels of stacked tables; **Compute and Progress** are two to three screens of machine and run facts.

### 2.3 The shell

Shared by all twelve pages (`shell.js`, `shell.css`, `routes.py`).

| Element | Question it answers | Verdict | Reason / what replaces it |
|---|---|---|---|
| Brand `AUTO-ANNOTATE` | "what is this?" | keep | The product name; the only brand layer after S7. |
| Nav: 6 groups, 15 rows | "where do I go?" | **restructure** | Two entries mean "one image" (`Single-image Inference`, `Single image`), `System` holds an action console and a log, and `Controls` - the page you start annotation from - is last. Section 3.2. |
| Active nav row (2 px accent outline) | "where am I?" | keep | - |
| GPU strip, full line | "is a GPU free?" | **already alert-only outside Compute** | After S7 the strip shows only unreachable hosts outside Compute (and the full line while a run is live). The rule is right; this document only notes it and applies the same relevance test inside pages. |
| Top bar with `«` and `☾` | "collapse / theme" | **cut the band; move both controls into the rail** | Two glyph buttons on their own full-width row above everything. They are chrome, not content. One 33 px band disappears from every page. |
| `h1` (36 px display, from the manifest) | "what page is this?" | keep | Titles now come from the manifest even for detail pages (S7). |
| Page head (2 px bottom rule) | - | keep | - |
| No breadcrumb on any detail page | "where am I in the tree?" | **add** | The run report (`/runs?run=`), the run detail and the classifier analysis are dead ends except a back link. |
| Rail `position: sticky`, 206 px | - | keep | At 760 px the rail stacks on top; the nav is then a long block before the content. Consider a collapsible rail under 900 px (3.4). |

### 2.4 Element ledger, page by page

Format as in the Experiment design: element - the user question it answers - verdict - reason / what replaces it. Verdicts are **keep**, **cut**, **merge**, **move**.

#### 2.4.1 `/` - Overview

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Attention line `megabeast GPU telemetry is stale — refresh it.` + `Refresh telemetry` | "is something wrong?" | keep | A real state with a real action. |
| `h2 CURRENT JOB` | "what is running?" | **rename** | `Running now` states the subject; "current job" is a synonym for it. |
| `Idle — no job running` | "is anything running?" | keep | One honest line. |
| 2-sentence empty explanation (`A job appears here while...`, `Start annotation from Controls...`) | none | **cut, replace with one line** | Explains the page to the person looking at it (O2). `Nothing is running.` is the fact. |
| `Open Controls to start a job →` | "what now?" | keep | The action survives without the paragraph. |
| `h2 RECENT RUNS` | "what happened last?" | keep | - |
| 3-sentence empty state (`No runs yet. A run is one workflow action... Each one you run from Controls...`) | "what is a run?" | **cut to one line; move the definition** | The definition belongs on Runs, where the list lives. Here: `No runs yet.` |
| `Open Controls →` | "what now?" | keep | - |
| Two-column grid (job 3fr, runs 2fr) | - | keep | Correct hierarchy once the text is short. |

#### 2.4.2 `/runs` - Runs

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Filters: range / workflow / status / search / Apply | "narrow the list" | keep | The three selects already apply on change; `Apply` is only needed for the search box. |
| Count line `Showing the last 24 hours · 0 runs` | "what am I looking at?" | keep | States the range and the number. |
| Empty state `No runs recorded yet` | "why empty?" | keep | - |
| `A run is one execution of a workflow - annotation, crop verification, inference or export - with its inputs, artifacts and audit trail.` | "what is a run?" | **keep, shorten** | The one place the definition is useful; cut the trailing list. |
| `The audit log has no executed run events.` | "why empty?" | keep | Honest why. |
| Two actions `Start annotation from Controls`, `Run a workflow` | "what now?" | **merge** | One primary action; the other is the nav. |
| Status legend (`Running: ... · Succeeded: ... · Stale: ...`) | "what do the statuses mean?" | **move into a `<details>`** | Five definitions always on screen for a table that is empty. |
| Report header facts (id, workflow, action, status, started, duration, inputs) | "which run?" | keep | - |
| Report charts (timeline + metric charts) | "what happened?" | keep, but **cut placeholder charts** | A chart frame with an excuse is not a chart (same rule as the Experiment compare page). |
| Artifact table | "the files" | keep | - |
| Log rows as `<details>` | "why?" | keep, **one line for single-line rows** | Same rule as `/logs`. |
| Export block | "take it away" | keep | - |
| `← All runs` + `Refresh` | "back / update" | keep, **add breadcrumb** | The back link goes to the filtered list; a breadcrumb shows the filter context. |

#### 2.4.3 `/progress` - Progress

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 What is running right now, and how far along is it?` | "what is running?" | **replace** | A heading should state its subject: `Running now`. |
| Now cards (status, title, bar, model/elapsed/ETA, detail, source) | "what is running and how far?" | keep | This is the page's first job. |
| `h2 Runs this dashboard can see` | "what else?" | **rename** | `All runs` - the count is in the summary line. |
| Run summary + note | "how many?" | keep | - |
| Run groups (`<details>` per experiment) | "which run?" | keep | Grouping is right; the experiment doc's arm/version vocabulary should be reused when available. |
| Attempt buttons (17 of the page's 19 buttons; the other 2 are the shell's) | "select a run" | **merge into rows** | Each attempt is a multi-line button; as rows with one status chip, a bar and a duration they read faster and stop looking like actions. |
| `h3 Run facts · <name>` + source caption | "the selected run" | keep | Provenance line is real (file, status, last data, window). |
| `h3 How far along is the run?` | none | **cut** | The bar directly below answers it. |
| Progress bar + `%` + `seeds` | "how far?" | keep | - |
| model / elapsed / ETA meta | "when?" | keep | - |
| Facts grid | "the numbers" | keep, **hardware facts live-only** | O3: GPU/RAM/CPU facts disappear from a finished run. |
| Metric chips | "the key numbers" | keep | - |
| Per-attempt charts | "diagnosis" | keep only for the running attempt | A finished attempt's charts belong to its report. |
| Annotation freshness banner | "is this data current?" | keep, **one line** | It is a warning with a date; today it is a paragraph. |
| Annotation KPI row | "how much annotated?" | keep | - |
| Provenance sentence | "where from?" | **move to `title`** | File provenance on a section already labelled stale. |
| Annotation charts | "history" | **collapse into a details** | The page itself says the data is a month old; charts of stale data should not occupy the live page. |
| Latency note | "why slow?" | keep | - |

#### 2.4.4 `/compute` - Compute

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Lede `Which GPU can I use, and what happened on it?` | - | **cut** | The host cards and History answer it; a question is not a heading (O2). |
| Range `1 h / 6 h / 24 h` | "history window" | keep | - |
| Selection note `Selected GPU 1 on megabeast. Nothing will run on it until you launch a job from Controls.` | "what did I select?" | **keep, one sentence** | `GPU 1 on megabeast is selected. Launch a job from Controls.` |
| Host card head (name, state, age, Disconnect, Sample now) | "which host?" | keep | - |
| Host meta line | "what is it?" | keep | Facts about the host. |
| GPU tile as a full-width button containing title, badge, VRAM bar, values, util, secondary, sparkline, min/max/now, `Select this GPU` | "which GPU and can I take it?" | **restructure into a row** | It is a button the size of a card, with six stacked facts inside. A row `GPU · state · free/total · util · temp · sparkline` with `Select` at the end is the same information and one clear action. |
| VRAM: `19.7 GiB free` + `0.3 / 20.0 GiB` + a bar label | "how full?" | **merge** | Three renderings of one number. Keep `free` in the row, used/total in the bar's accessible label. |
| `util`, secondary (temp) | "how busy?" | keep | This is the page where they matter (O3). |
| Sparkline + `min · max · now` | "recent trend" | keep, **one line** | - |
| `Select this GPU` label per tile | "action" | keep, shorten to `Select` / `Selected` | - |
| `h2 HISTORY` + `the last hour · No job events in this range` | "what happened?" | **merge** | `History · last hour · no job events`. |
| 8 charts, each `h3 How busy was GPU 0 in the last hour?` | "how busy was this GPU?" | **replace the repeated question** | The GPU number is the label; one shared caption explains the axes. Eight identical question headings is the clearest copy failure on the page. |
| Chart legend (VRAM, util) | "what are the lines?" | keep, once | One legend for the whole history block. |
| Chart annotation note | "what are the marks?" | keep, once | - |
| Empty chart state + reason | "why flat?" | keep one line | - |

#### 2.4.5 `/logs` - Logs

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Live badge + `Pause` / `Resume` | "is it live?" | keep | Pause really stops the polling. |
| Search / Level / Source / Time range | "narrow" | keep | The four axes a log needs. |
| `Copy shown` / `Download shown` | "take it away" | keep | - |
| Count line `<n> entries · <n> shown` | "how many?" | keep | - |
| Notes lines | "context" | keep one | - |
| 200 rows, each a `<details>` (201 details total) | "what happened?" | **cut the wrapper for single-line rows** | Every row is expandable even when the detail is the summary repeated. Only multi-line messages (tracebacks, JSON) need a disclosure. |
| Row summary: badge, time, age, source, tags (crop/arm/verdict), message | "the event" | keep | Good fields; the age (`31 d ago`) is the useful part. |
| Sources `<details>` with a 17-row table (file, rows, size, last, SHA-256) | "where do logs come from?" | keep, **cut the SHA column** | A hash is developer provenance, not operator information; it survives in the download. |
| `No entry matches these filters.` | "why empty?" | keep | - |

#### 2.4.6 `/controls` - Controls

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 Actions` | - | **cut** | The h1 already says Controls; the groups are the content. |
| Lede `Every action is allowlisted on the server. Preview first: ... then confirm.` | - | **cut; move the rule** | The preview/confirm panel enforces it. One helper line next to Preview: `The server re-checks the SHA-256 on confirm.` |
| Group intros (`The scheduled annotation workflow.`, `The GPU box and its cards.`, `Human-in-the-loop gate answers (display only).`, `These stop or release something...`) | "what is this group?" | **cut except Danger zone** | The buttons name the actions; `Release GPU`, `Stop annotation` are unambiguous. Danger keeps one line. |
| Group `h3`s (Annotation, GPU, Gate, Danger zone) | "which kind?" | keep | - |
| Action buttons | "do it" | keep | - |
| Selected-action panel (name, consequence, options, Preview) | "what will happen?" | keep | This is the good part. |
| Preview panel (headline, argv, answer file, checks details, SHA, Confirm) | "exactly what will run?" | keep | - |
| `State NO ACTION SELECTED` | "state?" | keep, sentence case | - |
| Recent history + note + `All runs →` | "what happened?" | keep, empty state one line | Today: two sentences of note + two of empty state. |

#### 2.4.7 `/crop-verification`

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 VERIFY CROPS` | - | **cut** | Equals the h1. The form column starts with its fields. |
| Job line (title/job description) | "what does it do?" | keep | One line. |
| Form fields + `ADVANCED SETTINGS (6)` | "the options" | keep | Advanced disclosure is the right pattern. |
| `Preview what will run` / `Run verification` | "do it" | keep | - |
| `h2 RESULT` | "what came out?" | keep | - |
| Empty: `No result yet` + `This panel shows the last run of this workflow - its outcome, key numbers and files.` + `No run of this workflow is recorded in the audit log.` + `Run the form above` | "why empty?" | **merge to one line + one action** | Three stacked statements for one absence. |
| `History` details | "earlier runs" | keep | - |

#### 2.4.8 `/annotation` - Full-image Annotation

| Element | Question | Verdict | Reason |
|---|---|---|---|
| Tabs `Annotate` / `Gold set` | "what do I want?" | keep, rename | `Run annotation` / `Gold set` names the job, not the verb. |
| Form + `ADVANCED SETTINGS (10)` | "the options" | keep | - |
| `Preview what will run` / `Run annotation` | "do it" | keep | - |
| `Import progress` / `Export` | "move progress" | keep | - |
| `h2 RESULT` + empty state | "last outcome" | keep, one-line empty | - |
| `h3 LIVE PROGRESS` + summary + provenance | "is it running?" | **keep one line + bar** | The full live view is Progress; this page needs the state and a link. |
| Gold-set editor (class chips, Fit, 1x native, Undo Z, Delete, Prev/Next, Mark done & next) | "annotate gold frames" | keep | It is a real tool with a keyboard workflow; the buttons need labels/keys, not removal. |
| `History` details | "earlier" | keep | - |
| `How this fits into the experiment` details | "context" | keep collapsed | Genuine orientation, one click away. |

#### 2.4.9 `/inference` - Single-image Inference

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 INSPECT ONE IMAGE` + `Send one image to the vision model and read the verdict or the boxes it returns.` | - | **cut** | The h1 and the form labels say it (O2). |
| Tabs `Crop` / `Full image` | "which mode?" | keep | - |
| Image / class / prompt mode | "the request" | keep | - |
| `Advanced settings (4)` per tab | "optional" | **merge the shared part** | Each tab has its own disclosure, but Model server and Model are the same for both requests: hoist them to one page-level block and keep only request-specific options per tab. |
| `Preview request` / `Send request` per tab | "do it" | keep | - |
| Helper `Preview first - the request sends exactly the previewed options.` | - | keep as one line next to Send | - |
| `h2 RESULT` + `No result yet` + 2 sentences + `Run the form above` + `History` | "last outcome" | **merge to one line + one action** | - |

#### 2.4.10 `/export`

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 Export settings` | - | **cut** | Equals the h1. |
| Source / filter field / value / format | "what to export" | keep | Disabled value select when no filter is a good detail. |
| Source description line | "what is this source?" | keep | One line, changes with the source. |
| `Preview export` | "show me" | keep | - |
| `Write export` (form) **and** `Write 200 rows` (preview) | "write it" | **merge into one** | Two buttons with the same intent; the preview's button is the informed one. |
| Note `The file is written under the export folder with a name derived from the export settings.` + `Nothing is written until you confirm the preview.` | - | **merge to one line** | - |
| `h2 Preview` | "what will be written?" | keep | - |
| Headline `200 rows · 7 columns · 40.7 KB` | "how big?" | keep | A fact with numbers. |
| Facts (format, source, filter, file size) | "the settings" | keep | - |
| `Will write to <path>` | "where?" | keep once | - |
| `COLUMNS 7 COLUMNS` + chips | "what columns?" | keep, fix the label | `Columns (7)`. |
| `Integrity (SHA-256) ...` | "is it the same file?" | **collapse into a details** | Verification is for the confirm step, not reading. |
| `Exports folder <path>` | "where do exports go?" | **cut** | The destination of this export is already printed above. |
| `h2 Recent exports` + 2-sentence empty | "earlier exports" | keep, one-line empty | - |

#### 2.4.11 `/classifier/results` - Classifier Results

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 39 models ranked by AP` | "what is this?" | keep | A fact with a number: the right heading. |
| Subline `Primary table · mean over the seeds each model ran · higher AP is better` | "what am I reading?" | **shorten** | `Mean AP over seeds · higher is better`. |
| Metric sentence (the definition of AP) | "what is AP?" | **move into a help details** | A textbook definition in the header is read once; the chart axis says AP. |
| `Baseline pinned: resnet18 AP 0.243` | "what is the reference?" | keep | - |
| Rank chart (39 rows, bars, seed dots, baseline badge) | "who is best?" | keep | The one good overview. |
| `Show all` | "the rest" | keep | - |
| Model filter + count | "find one" | keep | - |
| Primary table `Primary - frozen production recipe` | "the ranking" | **rename** `Primary ranking` | "Frozen production recipe" is internal jargon. |
| Secondary table | "more" | keep | - |
| `Metric columns (13 metrics, 39 models)` details | "choose columns" | keep | - |
| Comparison settings details (provenance: results file, generated, split, estimator, score files, baseline label) | "where from?" | keep | Provenance for a table that can be wrong is real. |
| Failed models section + reasons | "what failed?" | keep | Real absence with reasons. |
| Verification threshold curves + `All curve metrics` drilldown | "quality curves" | keep collapsed | Correctly moved here from Progress. |
| Page note (bottom) | "caveat" | **collapse** | - |
| `Open the analysis view →` | "detail" | **keep, move to the header** | Analysis is demoted to a detail page, so this is its entry point. |
| Per-row seed details | "the seeds" | keep | - |

#### 2.4.12 `/classifier/analysis` - Classifier Analysis

| Element | Question | Verdict | Reason |
|---|---|---|---|
| `h2 <model>` + rank badge | "which model?" | keep | - |
| Subline `3 seeds · primary table · results generated 16 d ago` | "how good, how fresh?" | keep | Freshness is a fact. |
| `AP 0.633` + `mean (range) 0.633 (0.618-0.644)` + baseline | "the numbers" | keep | - |
| Why sentence | "what does AP mean?" | keep one line or collapse | Same sentence as Results; one place would be better. |
| Model picker | "switch model" | keep | - |
| PR chart, confusion matrices, latency, VRAM | "the detail" | keep | This page is the detail; it is the good version of the data. |
| Per-seed details | "per seed" | keep | - |
| Breadcrumb back to Results | "up" | **add** | It is a drill-down with no parent link except the nav. |

### 2.5 Copy inventory

Every visible string on the twelve pages that is a kicker, lede, intro, caption, note or empty state, with its verdict. Facts that stay are marked keep and not repeated. Strings marked with (shared) are built once in `dashboard/forms.py` and appear on all three workflow pages.

| # | Current string | Where | Verdict | Replacement / why |
|---|---|---|---|---|
| 1 | `What is running right now, and how far along is it?` | Progress | **replace** | `Running now`. A heading states its subject; the cards below answer the question. |
| 2 | `Runs this dashboard can see` | Progress | **replace** | `All runs`. |
| 3 | `How far along is the run?` | Progress run facts | **cut** | The bar and `%` answer it. |
| 4 | `Run facts · <name>` | Progress run facts | **replace** | `<name>` (the section is under All runs, the facts are of the selection). |
| 5 | Annotation banner headline/detail (stale progress paragraph) | Progress | **shorten** | `ANNOTATION DATA IS STALE · last write 18 Nov 2026` and one reason line in a details. |
| 6 | Provenance sentence (files behind the annotation numbers) | Progress | **move to `title`** | Not read; kept for the curious. |
| 7 | `Which GPU can I use, and what happened on it?` | Compute | **cut** | Host cards + History answer it. |
| 8 | `How busy was GPU 0 in the last hour?` (x8) | Compute history | **replace** | `GPU 0` as the chart label + one shared caption `VRAM used (solid) and utilisation (dashed)`. |
| 9 | `HISTORY` + `the last hour · No job events in this range` | Compute | **merge** | `History · last hour · no job events`. |
| 10 | `Selected GPU 1 on megabeast. Nothing will run on it until you launch a job from Controls.` | Compute | **shorten** | `GPU 1 on megabeast is selected. Launch a job from Controls.` |
| 11 | `min ... · max ... · now ...` (x8) | Compute GPU tiles | **keep one per tile** | It is the sparkline's legend; one line, not three spans. |
| 12 | `19.7 GiB free` + `0.3 / 20.0 GiB` + bar label | Compute GPU tiles | **merge** | One pair of numbers per GPU. |
| 13 | `A job appears here while the annotation runner holds its lock or writes progress. Start annotation from Controls and its progress, throughput and ETA show up here.` | Overview | **cut** | Replaced by `Nothing is running.` |
| 14 | `No runs yet. A run is one workflow action - start, stop, cancel, launch or release a GPU. Each one you run from Controls is listed here.` | Overview | **cut to** `No runs yet.` | The definition moves to Runs. |
| 15 | `CURRENT JOB` | Overview | **replace** | `Running now`. |
| 16 | `A run is one execution of a workflow - annotation, crop verification, inference or export - with its inputs, artifacts and audit trail.` | Runs | **shorten** | `A run is one workflow execution with its inputs, artifacts and audit trail.` |
| 17 | `Running: still open ... · Cancelled: closed by cancel · Stale: no end or outcome recorded` | Runs | **move into details** | Five definitions on every visit. |
| 18 | `Actions` | Controls | **cut** | Equals the h1. |
| 19 | `Every action is allowlisted on the server. Preview first: the server shows exactly what will run and records its SHA-256; then confirm.` | Controls | **cut; one helper** | Next to Preview: `The server re-checks the SHA-256 on confirm.` |
| 20 | `The scheduled annotation workflow.` | Controls / Annotation group | **cut** | Buttons name the actions. |
| 21 | `The GPU box and its cards.` | Controls / GPU group | **cut** | - |
| 22 | `Human-in-the-loop gate answers (display only).` | Controls / Gate group | **cut** | The `Open gate` button and the read-only badge say it. |
| 23 | `These stop or release something. Each one needs a preview and an explicit confirm.` | Controls / Danger zone | **shorten** | `Stopping or releasing needs a preview and a confirm.` |
| 24 | `Every action you run here is recorded in the audit log and appears in this list.` | Controls history | **cut** | The list's contents show it. |
| 25 | `No executed action exists in the audit log.` | Controls history | keep | Honest why. |
| 26 | `The last executions from the audit log, derived by the Runs page; open a run for its report. All runs →` | Controls history | **keep link only** | `All runs →`. |
| 27 | `VERIFY CROPS` | Crop verification | **cut** | Equals the h1. |
| 28 | `This panel shows the last run of this workflow - its outcome, key numbers and files.` (shared) | Crop / Annotation / Inference result | **cut** | The panel's title and the run history say it. |
| 29 | `No run of this workflow is recorded in the audit log.` (shared) | same | keep | The why. |
| 30 | `Run the form above` (shared) | same | keep | The action. |
| 31 | `No result yet` (shared) | same | keep | - |
| 32 | `INSPECT ONE IMAGE` | Inference | **cut** | Equals the h1's job. |
| 33 | `Send one image to the vision model and read the verdict or the boxes it returns.` | Inference | **cut** | The form labels say what is sent; the result panel says what comes back. |
| 34 | `Preview first - the request sends exactly the previewed options.` | Inference | **keep as helper** | One line next to the send button. |
| 35 | `Advanced settings (4)` (once per tab) | Inference | **merge the shared fields** | Model server and Model are identical in both tabs; one page-level block, request options stay per tab. |
| 36 | `Export settings` | Export | **cut** | Equals the h1. |
| 37 | `The file is written under the export folder with a name derived from the export settings.` + `Nothing is written until you confirm the preview.` | Export | **merge** | `Nothing is written until you confirm the preview.` |
| 38 | `Exports folder <path>` | Export | **cut** | The destination is printed in the preview. |
| 39 | `COLUMNS 7 COLUMNS` | Export preview | **replace** | `Columns (7)`. |
| 40 | `Integrity (SHA-256) <hash>` | Export preview | **collapse** | A details for the confirm step. |
| 41 | `Exports you write are listed here with their destination.` + `No export has been recorded in the audit log yet.` | Export recent | **merge** | `No export has been recorded yet.` |
| 42 | `Primary table · mean over the seeds each model ran · higher AP is better` | Classifier Results | **shorten** | `Mean AP over seeds · higher is better`. |
| 43 | AP metric sentence (`AP (average precision) is the area under ... Higher is better.`) | Classifier Results | **move to a help details** | Read once. |
| 44 | `Primary - frozen production recipe` | Classifier Results | **replace** | `Primary ranking`. |
| 45 | Page note (bottom) | Classifier Results | **collapse** | - |
| 46 | `Open the analysis view →` | Classifier Results | **keep, move to the header** | Analysis is a detail page (3.3), so Results is its only entry point. |
| 47 | `3 seeds · primary table · results generated 16 d ago` | Classifier Analysis | keep | Facts. |
| 48 | Why sentence (AP meaning, again) | Classifier Analysis | **keep one line** | It is the second copy of #43; keep it here, link from Results. |
| 49 | `31 d ago` / `last data ...` row ages | Logs / Progress | keep | Real freshness. |
| 50 | `No entry matches these filters.` | Logs | keep | - |

### 2.6 Duplication matrix

| Fact | Where it appears today | New home |
|---|---|---|
| What is running now | Overview `Current job`; Progress `Now` cards; Annotation `LIVE PROGRESS`; shell GPU strip (live) | Progress owns live state; Overview prints one line + link; Annotation prints one line + link; the strip stays alert-only |
| GPU / machine telemetry | shell strip; Compute cards and charts; Overview attention; Progress facts (hardware chips); Runs report GPU chart; Annotation live progress | Compute (always) and the Live block of a running thing (O3) |
| Run identity and status | Overview recent runs; Runs table; Runs report header; Progress now card, run group attempt, run facts | each surface owns one line of it: Progress (live), Runs (history), Overview (the last three) |
| Empty-state explanation | every page: 2-3 sentences + why + action | one sentence + why + action, once (pattern in 3.4) |
| "One image" | nav `Single-image Inference`; nav `Single image`; page `/inference`; page `/experiment/single` | distinct names: `Inference` (VLM) and `Pipeline trace` (whole stage pipeline) - or one merged page, see D1 |
| "Run" | nav `Runs` (audit actions); `Experiment runs` nav; `runs this dashboard can see`; "no run of this workflow"; "run the form above" | `Experiments` for experiment runs (Experiment design), `Runs` for audit actions, `Pipeline trace` for one image; the generic empty-state action becomes `Start the form above` |
| Export destination | preview `Will write to`, `Exports folder`, recent exports table | preview only |
| Advanced settings | Inference form + preview summary | one disclosure |
| Status words | Runs legend; status chips everywhere; Progress attempt status | one vocabulary, defined once in Runs (collapsed) |
| AP definition | Classifier Results header; Classifier Analysis why | Analysis (one line), help from Results |

### 2.7 Expectation check per page

| Page | What the user expects on arrival | What is there today | Design answer |
|---|---|---|---|
| `/` Overview | What is running, what needs me, what happened last. | Two blocks of two-sentence explanations around two empty lists. | Three blocks: attention (only when real), running now (state + one action), recent runs (3 rows or one line). |
| `/runs` | The history of what I did, searchable, and one run's report. | Filters, an empty table, a five-line legend, and a long report page. | Same structure, shorter copy, collapsed legend, breadcrumb, no empty chart frames. |
| `/progress` | What is live, how far, and the facts of one run. | 19 buttons, three overlapping run identities, a month-old annotation block with charts. | Running now; a compact run list; facts for the selection; annotation block collapsed behind its freshness line. |
| `/compute` | Which GPU can I take, and what happened on it. | Two hosts, 8 full-card GPU buttons, 8 identical question charts. | Host rows, GPU rows, one selected-GPU history chart + small multiples, one shared caption. |
| `/logs` | A log: newest first, filterable, readable. | 200 expandable rows (15.7k chars), source table with hashes. | Structured tail: header counts, 4 filters, one line per event, details only for multi-line, sources without hashes. |
| `/controls` | The actions, and a safe way to run one. | Four groups with intros, a preview panel, a state column, a history column. | Same actions without the intros; one helper line; shorter history. |
| `/crop-verification` | The form, and the last result. | Form + advanced + result + history, with a `VERIFY CROPS` heading. | Drop the duplicate heading; merge the result empty state. |
| `/annotation` | Run annotation, or edit the gold set. | Two tools in tabs + live progress + history + an experiment explainer. | Tabs named by job; live progress one line + link; explainer collapsed. |
| `/inference` | One image in, one result out. | Two tabs, 8 selects, two "advanced settings", a four-line empty result. | One advanced disclosure; one-line empty result; the helper next to Send. |
| `/export` | Choose what to export, see what will be written, write it. | Settings + always-on preview + two write buttons + three destination renderings. | Settings | Preview; one write button; destination once; hash collapsed. |
| `/classifier/results` | Which model is best and how do they compare. | A 4,069 px stack: headline, chart, 3 tables, 50 details, curves. | Same data, shorter header, one primary table, secondary/curves/settings collapsed. |
| `/classifier/analysis` | One model's detail. | Already good: header, PR, confusion, latency, VRAM, per-seed. | Keep; add a breadcrumb and cut the duplicate AP paragraph. |

---

## 3. New information architecture

### 3.1 The principle

Group by the question the user arrives with, in the order they arrive:

1. **What is happening?** - Overview, Progress, Runs, Logs (Monitor).
2. **Do something.** - Annotation, Crop verification, Inference, Controls (Work).
3. **Run and read an experiment.** - Experiments, Compare arms, Pipeline trace (Experiment).
4. **Read model quality and take it away.** - Classifier results, Analysis, Export (Results).
5. **What hardware?** - Compute.

Every nav label names its page and nothing else shares that name. A group exists only when its pages share one kind of job; a page that is a detail of another page is not in the rail. Compute stands alone because there is exactly one hardware page.

### 3.2 The nav

Before (15 rows, 6 groups) and after (14 rows, 5 groups + Overview):

```
OVERVIEW                        OVERVIEW
MONITOR                         WORK
  Overview                        Annotation
  Runs                            Crop verification
  Progress                        Inference
WORKFLOWS                         Controls
  Crop Verification             EXPERIMENT
  Full-image Annotation           Experiments
  Single-image Inference          Compare arms
EXPERIMENT                        Pipeline trace
  Experiment runs               RESULTS
  Compare arms                    Classifier results
  Single image                    Analysis        ← detail page, not in the rail
RESULTS                           Export
  Classifier Results            MONITOR
  Classifier Analysis             Progress
  Export                          Runs
COMPUTE                           Logs
  Compute                       COMPUTE
SYSTEM                            Compute
  Logs
  Controls
```

### 3.3 Nav change table

| Entry | Today | Change | Why |
|---|---|---|---|
| Overview | Monitor | **move** to the top, ungrouped | It is the arrival page; it should be the first row, not the third item of a group. |
| Progress | Monitor | keep | Live state. |
| Runs | Monitor | keep | History. |
| Logs | System | **move** to Monitor | It is diagnostics over time, the same job as Progress and Runs. |
| Controls | System | **move** to Work | It is how you start or stop work; it is not a system setting. |
| System group | - | **disappears** | Its two pages move to where their jobs already live. |
| Workflows group | - | **rename** `Work` | "Workflow" is the internal word for a form; the group is where you do work. |
| Full-image Annotation | Workflows | **rename** `Annotation` | The page's own h1 already carries the detail when opened; the rail needs a short, unique name. |
| Crop Verification | Workflows | keep | Already unique. |
| Single-image Inference | Workflows | **rename** `Inference` | The nav label must not start with "Single-image" while another item is "Single image". |
| Single image | Experiment | **rename** `Pipeline trace` | It runs one image through every stage; `Single image` collides with Inference. Alternative in D1. |
| Experiment runs | Experiment | **rename** `Experiments` | Already approved in the Experiment design. |
| Compare arms | Experiment | keep | - |
| Classifier Results | Results | keep | - |
| Classifier Analysis | Results | **demote** to a detail page (`nav:false`) | It only makes sense for a selected model, reached from a row in Results - exactly what the manifest's `nav` flag documents. The route stays. |
| Export | Results | keep | - |
| Compute | Compute | keep | - |
| Run detail | Experiment | keep `nav:false` | Experiment design. |

The page count in the rail goes from 15 to 14. No page is deleted; two entries stop being top-level.

### 3.4 URLs

| URL | Shows |
|---|---|
| `/` | Overview |
| `/progress` | Live progress + run list + selected run facts |
| `/progress?run=<id>` | One run selected (already supported) |
| `/runs` | Runs list (filters in the query, already supported) |
| `/runs?run=<id>` | One run report (already supported) |
| `/logs` | Log tail |
| `/compute` | Compute |
| `/controls` | Controls |
| `/annotation`, `/crop-verification`, `/inference` | The three workflow forms (unchanged) |
| `/export` | Export |
| `/classifier/results`, `/classifier/analysis?model=<id>` | Ranking and one model's detail |
| `/experiment`, `/experiment/compare`, `/experiment/single`, `/experiment/run?run=<id>` | Experiment group (Experiment design) |

No URL changes are required by this document. The breadcrumb on detail pages is built from the existing query state, not from a new route.

### 3.5 Shared page grammar

Every page follows the same rules (the ones the Experiment design set, applied to the rest):

1. **One `h1`**, from the manifest. No second brand layer, no eyebrow.
2. **A lede only when it states a fact that is not visible below.** Max one sentence, max 25 words. A sentence that explains the page you are on is cut.
3. **Section headings name their subject**: `Running now`, `History`, `Columns (7)`, `Sources (17)`. Never a question, never a slogan.
4. **An empty state is one sentence + why + one action**, at most three lines. If the why is unknown, say nothing rather than repeat the title.
5. **One fact, one place.** A number printed twice on a page is a bug (the duplication matrix, 2.6).
6. **Default view = what changes a decision.** Anything read once (definitions, provenance, hashes, legends, raw settings) goes behind a `<details>`, and a disclosure's summary states its count (`Sources (17)`).
7. **Machine telemetry only while live or on Compute.** A finished run never shows GPU/RAM/CPU/throughput (O3).
8. **A table column exists only if a row has a real value.** No `0.0`, no `0.0 B`, no `00:00:00` for a quantity that was never measured, no `—` as a stat value.
9. Keep the Editorial Grid: flat surfaces, `border-top` rules, 2 px radius, Space Grotesk headings, JetBrains Mono numbers. No new palette; one accent for interaction.
10. No text below 11 px; contrast >= 4.5:1 for body text (the existing check in `tests/dashboard_ux_walkthrough.py` measures `h1`, `.nav-row`, `.nav-group`, `#gpu-strip`, `body`).

### 3.6 Page roles - who owns which fact

| Fact | Owner | Everyone else |
|---|---|---|
| Live state (what is running, how far) | Progress | Overview: one line + link; Annotation: one line + link; the shell strip: alert only |
| Run history (what I executed) | Runs | Overview: last three; Controls: last five + `All runs` |
| Raw events | Logs | runs link to their log rows |
| Machine state and history | Compute | shell strip on Compute only |
| Model quality | Classifier results / Analysis | Export can export it |
| Experiment tree and frame viewer | Experiment pages | - |
| Actions that mutate | Controls | pages that start a job link to it |
| Export | Export | - |

---

## 4. Page-by-page specifications

The Experiment group pages are specified in the Experiment design; this section covers the shell and the twelve other pages.

### 4.0 Shell

- **Top bar:** removed. The collapse toggle moves to the top of the rail (a 24 px row above the brand) and the theme toggle to the bottom of the rail, both with their existing aria-labels and a visible tooltip (`title`). When the rail is collapsed, a 40 px strip keeps `»` visible.
- **Rail:** brand, then Overview as the first ungrouped row, then the five groups. 11 px uppercase group labels stay. One row per page, no numbers, no icons.
- **GPU strip:** unchanged rule (full line on Compute or while a run is live; unreachable hosts only elsewhere; absent when nothing is unreachable). The strip is a one-line alert, never a panel.
- **Page head:** `h1` + optional breadcrumb (`Runs / AN-...`), no lede by default.
- **Narrow (<900 px):** the rail stacks above the content as today; the rail starts collapsed below 900 px so the page content is the first screen.

### 4.1 `/` - Overview

Purpose: answer "what is running, what needs me, what happened last" in one screen.

Top to bottom:

1. `h1 Overview` (manifest).
2. **Attention** - only when there is one: the existing attention line (tone, one sentence, one action). Nothing when nothing needs attention.
3. **Running now** - `h2`; then either the job block (state word, headline, bar, key stats, `Open Progress →`, `Stop job` with its confirm) or one line: `Nothing is running. Start a job from Controls.`
4. **Recent runs** - `h2`; the last three rows (time, link, outcome), or `No runs yet.` + `Open Controls →`.

No other block. No lede. The two-column grid stays when both blocks exist; one column below 900 px.

Budget: body text <= 600 chars (today 764).

### 4.2 `/runs` - Runs (list and report)

Purpose: the audit history, filtered, and one run's report.

List:

1. `h1 Runs`.
2. One filter row: range, workflow, status, search, `Apply` (selects apply on change; Apply submits the search).
3. One count line: `Showing the last 24 hours · 0 runs`.
4. Table (ID, workflow, started/duration, status, key numbers, artifacts) or the empty state.
5. Empty state: `No runs recorded yet` + `The audit log has no executed run events.` + one action (`Start annotation from Controls`).
6. Status legend inside `<details><summary>Status meanings</summary>`.

Report (`?run=<id>`):

- Breadcrumb `Runs / <id>` + `Refresh`.
- Header facts (workflow, action, status, started, duration, inputs) unchanged.
- Summary metrics: one row; no delta when there is no previous run.
- Charts: rendered only when they have data; no placeholder frame.
- Artifacts table, log (4.3's row rules), export block.

Budget: list <= 900 chars (today 985); report charts: 0 empty frames.

### 4.3 Shared log presentation (Runs report, Logs)

One row component for every log surface:

- One line: `HH:MM:SS · level badge · stage/source · message`.
- A row becomes a `<details>` **only** when the message has more than one line (a traceback, a JSON body); the summary is the first line and the count of following lines (`+ 14 lines`).
- Level filter + stage filter + `Follow tail` (on while live). No min/avg/max, no raw JSON in the log (the JSONL stays an artifact).
- Failure: the last error is mirrored at the top of its page and the log opens.

### 4.4 `/progress` - Progress

Purpose: live state first, then the run list, then one run's facts.

Top to bottom:

1. `h1 Progress`.
2. **Running now** - `h2`; one card per active run (status, name, bar, `%`, model/elapsed/ETA, one detail line, source). If nothing runs: `Nothing is running.`
3. **All runs** - `h2`; summary line (`<n> runs · <n> running · <n> hidden`); groups as today (one `<details>` per experiment, open when it holds a running attempt). Each attempt is a **row**, not a multi-line button: short id · status chip · counters · started · duration · last data · mini bar. The selected row is `aria-current="true"`.
4. **Run facts** - for the selected run, directly under the list: source caption (file · status · last data · window), bar + `%`, model/elapsed/ETA, the facts grid (hardware facts only while running), metric chips, and per-attempt charts only while running.
5. **Annotation data** - the freshness banner as one line; the KPI row; the charts inside `<details><summary>Annotation history</summary>`; the latency note.

The run facts move above the annotation block (they describe the selection, not the month-old file).

Budget: body text <= 3,600 chars (today 4,996); attempt buttons <= 0 (rows are not buttons).

### 4.5 `/compute` - Compute

Purpose: which GPU can I take, and what happened on it.

Top to bottom:

1. `h1 Compute` + range `1 h / 6 h / 24 h` on the same row. No lede.
2. One status line: `2 hosts · 8 GPUs · 2 free` (built server-side).
3. Selection note only when a GPU is selected: `GPU 1 on megabeast is selected. Launch a job from Controls.` + confirm button when the GPU is occupied.
4. **Host sections** (`h2` host name, state word, age, `Disconnect`, `Sample now`, meta line). Under each host a GPU table:
   `GPU | state | free / total | util | temp | sparkline | Select`
   - `Select` is the only button per row; the selected row is highlighted and its label reads `Selected`.
   - The VRAM bar stays in the row as a background of the free/total cell; the bar label is the accessible name, not a third number.
   - `min · max · now` is one line under the sparkline.
5. **History** - `h2 History · last hour · no job events`; one legend for the block; the selected GPU's full chart first, then the other GPUs as compact charts labelled `GPU 0` ... `GPU 5` (no per-chart question); one shared caption: `VRAM used (solid) and utilisation (dashed); the amber marks are job events.`; empty charts print one line + reason.

Budget: body text <= 2,200 chars (today 2,593); repeated question headings: 0 (today 8).

### 4.6 `/logs` - Logs

Purpose: a readable tail of what the system did.

Top to bottom:

1. `h1 Logs`.
2. Toolbar in this order: `Pause` (with the live badge), search, level, source, time range, `Copy shown`, `Download shown`.
3. Meta line: `<n> events · <n> warnings · <n> errors · last <HH:MM:SS>` + one note line (sources and retention).
4. Rows (newest first) per 4.3. Sticky header row `time · level · source · event`. Default cap 200 rows with `Show older` (a real action, not a spinner).
5. **Sources** - `<details><summary>Log sources (17)</summary>` with the table `File | Rows | Size | Last` (the SHA-256 column is cut; the hash stays available in the download and as a `title` on the file name).

Error-first option: the level filter already does it; no separate accordions that hide errors.

Budget: default details expanded = 0 (today 200); table columns <= 4 (today 5); body text <= 9,000 chars for the same 200 events (today 15,727).

### 4.7 `/controls` - Controls

Purpose: run one allowlisted action safely.

Layout, two columns:

- **Left:** action groups as `h3` + a button grid. No group intros; Danger zone keeps one line (`Stopping or releasing needs a preview and a confirm.`) and a rule above it. Selected action expands an inline panel below its group: name, consequence, options, `Preview`, then the preview (headline, argv, answer file, checks details, SHA-256, `Confirm`) and its result.
- **Right:** `State` (one word), then **Recent history** (last five: status, action link, when, id) or `No actions recorded yet.`, then `All runs →`.

Budget: body text <= 800 chars (today 1,122); group intros 0 (today 4).

### 4.8 `/crop-verification` - Crop verification

- `h1 Crop Verification`; no `VERIFY CROPS` heading.
- Two columns as today: form (fields, `Advanced settings (6)`, `Preview what will run` / `Run verification`) and result (`h2 Result`, last-result panel or one-line empty state, `History`).
- Empty state: `No result yet. No run of this workflow is recorded.` + `Run the form above` (today: three separate statements).

### 4.9 `/annotation` - Annotation

- `h1 Annotation`.
- Tabs `Run annotation` | `Gold set`.
- Run tab: form (`Advanced settings (10)`), preview/run, `Import progress`, `Export`, `h2 Result` with a one-line empty state, `h3 Live progress` as one line (`<state> · <n>/<m> frames · ETA` or `Nothing running`) + bar + `Open Progress →`, `History`, and the collapsed `How this fits into the experiment` details.
- Gold tab: only the gold-set tool (its toolbar, image, class chips). No result/history blocks while the tab is open.
- Glyph buttons (`Fit`, `1x native`, `Undo`, `Delete`, `←`, `→`) keep their labels and gain `title` shortcuts (`F`, `1`, `Ctrl+Z`, `Del`, arrows).

### 4.10 `/inference` - Inference

- `h1 Inference` (manifest title; the page still states "one image" in its tab labels).
- No `INSPECT ONE IMAGE` heading, no description sentence.
- Tabs `Crop` | `Full image`; each tab: form (image, class, prompt mode, the request-specific advanced options). One page-level `Model` block (server, model) shared by both tabs instead of repeating it in each disclosure.
- `Preview request` / `Send request` with the one-line helper `Preview first: the request sends exactly the previewed options.`
- Result column: `h2 Result`, the last result or `No result yet.` + `Run the form above`, `History` collapsed.

### 4.11 `/export` - Export

- `h1 Export`; no `Export settings` heading.
- Two columns: **Settings** (source + its one-line description, filter field, value (disabled with no filter), format, `Preview export`) and **Preview** (headline `200 rows · 7 columns · 40.7 KB`, facts, destination once, `Columns (7)` chips, `SHA-256` inside a details, `Write 200 rows` - the only write button).
- One line under the settings: `Nothing is written until you confirm the preview.`
- **Recent exports** full width below; empty: `No export has been recorded yet.`

### 4.12 `/classifier/results` - Classifier results

- `h1 Classifier Results`.
- Header: `h2 39 models ranked by AP`, subline `Mean AP over seeds · higher is better`, baseline line, and an AP help `<details>` (the definition moves here from the header).
- Rank chart (top rows) with `Show all`; filter + `n of m models`.
- Primary ranking table (renamed), secondary table, `Metric columns` details, `Failed models`, `Comparison settings` details.
- `Verification threshold curves` section stays, collapsed by default, with its age badge and the `All curve metrics` drilldown.
- No trailing page note (collapse it). `Open the analysis view →` moves to the header next to the filter, and each model name links to `/classifier/analysis?model=<model>` - Analysis is no longer in the rail, so Results is its entry point (4.13).

### 4.13 `/classifier/analysis` - Analysis

- `h1 Classifier Analysis`; breadcrumb `Classifier results / <model>`; the page reads `?model=<id>` on load so the links from Results land on the right model.
- Keep the current header (model + rank badge, `3 seeds · primary table · results generated 16 d ago`, `AP` + spread + baseline), the model picker, the PR chart, confusion matrices, latency, VRAM and the per-seed details.
- The AP why sentence stays here (one line); Results links to this page instead of repeating it.

---

## 5. Metric vocabulary and relevance policy

### 5.1 Three layers, never mixed

The same policy as the Experiment design (3.4), applied to every page here:

| Layer | Examples | Live only? | Where |
|---|---|---|---|
| Machine telemetry | GPU util / VRAM / temp, RAM, CPU, throughput | **yes** - while the thing runs | Compute (always), the Live block of a running job, the shell strip on Compute |
| Run outcome | frames done, wall time, exit code, per-stage ms, TP/FP/FN, rows/columns exported | no | Progress facts, Runs report, Export preview, Logs counts |
| Quality | AP, per-class P/R/F1, confusion, mIoU, gate pass/fail | no | Classifier results / Analysis, Experiment compare |

### 5.2 Where the policy lands on each page

| Page | Machine telemetry today | After |
|---|---|---|
| Overview | GPU attention line (real alert) | keep the alert; no GPU numbers |
| Progress | GPU/RAM/CPU facts and hardware charts for the selected attempt, even when it finished | only while that attempt is running |
| Compute | the subject of the page | keep all of it |
| Runs report | GPU chart and GPU numbers | cut when the run is finished |
| Annotation | live progress (CPU/RAM in the job stats) | only while running |
| Logs | none | none |
| Every other page | none | none |

## 6. Backend / API impact

No endpoint is added or removed. The changes are view-builder strings and fields, plus the nav payload.

| Endpoint | Today | Design |
|---|---|---|
| `GET /api/nav` | every page with `group`, `nav` flag | **changed**: new group names/order, Overview ungrouped (`group: ""`), `Analysis` `nav: false`, renamed titles. `groups()` skips empty names. |
| `GET /api/operator/summary` | job + attention + recent runs + formatted overview | unchanged shape; `overview.py` empty-state copy shortened (one line each) |
| `GET /api/runs` | filters, rows, legend note | unchanged shape; the legend becomes a `details` field (`legend_title`, `legend_rows`) or is cut by the page |
| `GET /api/runs/{id}` | header, metrics, charts, artifacts, log, export | unchanged; charts that would be placeholders are omitted from `view.charts` |
| `GET /api/progress` | formatted annotation view | unchanged; the page collapses the history block |
| `GET /api/progress/runs` | now cards, groups, attempts, facts, charts | **changed**: attempt rows carry the display fields they already build (`short`, `state.word`, `counters_text`, `started_text`, `duration_text`, `age_text`, `bar`); `facts` omit hardware entries unless the attempt is running; `now.active` count added |
| `GET /api/operator/compute` | hosts, GPUs, charts | **changed**: host `summary` (`n GPUs · n free`), GPU row `free_total` merged label, chart `label` (`GPU 0`) instead of `question`; the shared caption once |
| `GET /api/logs` | rows + formatted view | **changed**: view gains `counts` (`events`, `warnings`, `errors`, `last`), `row.multiline` (bool), `row.continuation_lines`; rows are unchanged otherwise |
| `GET /api/logs/sources` | file, path, rows, size, last, sha | **changed**: `sha` no longer a column (kept in the payload for the download) |
| `GET /api/controls` | groups with intro, actions, history | **changed**: `intro` removed for all groups except the danger zone; history empty state one line |
| `GET /api/forms/{workflow}` | form + last + history | **changed**: one advanced summary; result empty `what`/`why`/`action` shortened (shared builder in `forms.py`) |
| `GET /api/export/options`, `POST /api/export/preview`, `POST /api/export` | settings, preview, write | unchanged API; the page keeps one write path |
| `GET /api/classifier/ranking` | headline, subline, metric sentence, tables, curves | **changed**: `metric_sentence` moves into `help` (a details), subline shortened, `analysis_href` stays |
| `GET /api/classifier/analysis` | one model | unchanged |
| `GET /api/operator/job`, `/api/operator/hosts`, `/api/state`, `/api/stream` | unchanged | unchanged |

## 7. Files touched

Shell and IA:

- `dashboard/routes.py` - groups, titles, order, Overview ungrouped, Analysis `nav:false`.
- `dashboard/static/js/shell.js` - remove the top bar, move the toggles into the rail, render the ungrouped row, breadcrumb slot.
- `dashboard/static/css/shell.css` - split per page (below), top-bar styles removed.

Page views and renderers (one owner per file after the split):

- `dashboard/overview.py`, `dashboard/static/js/pages/overview.js`
- `dashboard/runs.py`, `dashboard/static/js/pages/runs.js` (the report is the same module)
- `dashboard/progress.py`, `dashboard/static/js/pages/progress.js`
- `dashboard/compute.py`, `dashboard/static/js/pages/compute.js`
- `dashboard/logs.py`, `dashboard/static/js/pages/logs.js`
- `dashboard/forms.py`, `dashboard/static/js/pages/annotation.js`, `crop-verification.js`, `inference.js`, `dashboard/static/js/form_ui.js`
- `dashboard/static/js/pages/export.js`
- `dashboard/static/js/pages/results.js`, `analysis.js`
- `dashboard/results.py` - **split first** (S0): `results_classifier.py`, `results_export.py`, `results_logs.py`, `results_controls.py`.

CSS (split in S0/S1 from today's 1,040-line `shell.css`): `shell.css` (shell/nav/head/strip), `overview.css`, `runs.css`, `progress.css`, `compute.css`, `logs.css`, `controls.css`, `forms.css`, `classifier.css`, `export.css`.

Docs and tests:

- `docs/dashboard-ux-review.md` - this document supersedes it for the non-Experiment pages (mark it).
- `tests/dashboard_ux_walkthrough.py` - extended to the 12 routes and both viewports (already the capture tool here).
- `tests/dashboard_allpages_ux_check.py` - **new** browser check (9.2).
- `tests/dashboard/*` - view-builder assertions updated per slice (never deleted without an equivalent).
- `reports/figures/dashboard-allpages-ux-audit/` - this audit's before shots; each slice adds `after-<slice>/`.

Not touched: `dashboard/experiment_*`, `dashboard/single_*`, `scripts/annotation/`, the pipeline, and unrelated untracked files in the checkout.

## 8. Implementation slices, ownership and parallelism

Order is dependency order; parallel lanes are named. Every slice ends with its tests green and a screenshot at both viewports.

| Slice | Work | Owns (files) | Depends on | Parallel with |
|---|---|---|---|---|
| **S0 - Mechanical split** | No behaviour change: split `results.py` by page and `shell.css` by page; update imports and HTML `<link>` lists; all tests stay green. | `dashboard/results.py` -> 4 modules, `dashboard/static/css/shell.css` -> 10 files, `dashboard/static/*.html` link lists, `dashboard/app.py` imports | - | S1 can start on `routes.py` |
| **S1 - IA + shell** | Nav groups/labels/order, Overview ungrouped, Analysis `nav:false`, top bar removed, toggles in the rail, breadcrumb slot. | `dashboard/routes.py`, `dashboard/static/js/shell.js`, `dashboard/static/css/shell.css`, `tests/test_dashboard_routes.py` | S0 for CSS paths | S2-S8 after S0 |
| **S2 - Overview + Controls** | Three-block Overview; Controls without intros; history one line. | `dashboard/overview.py`, `dashboard/static/js/pages/overview.js`, `overview.css`, `dashboard/results_controls.py`, `dashboard/static/js/pages/controls.js`, `controls.css` | S1 | S3-S8 |
| **S3 - Progress** | Running now; run list as rows; facts above annotation; annotation block collapsed; hardware live-only. | `dashboard/progress.py`, `dashboard/static/js/pages/progress.js`, `progress.css` | S1 | S2, S4-S8 |
| **S4 - Compute** | Range row, host summaries, GPU rows, one shared caption, small multiples. | `dashboard/compute.py`, `dashboard/static/js/pages/compute.js`, `compute.css` | S1 | S2, S3, S5-S8 |
| **S5 - Logs** | Structured tail, counts header, multi-line details only, sources without hashes. | `dashboard/logs.py`, `dashboard/results_logs.py`, `dashboard/static/js/pages/logs.js`, `logs.css` | S1, S0 | S2-S4, S6-S8 |
| **S6 - Runs** | List copy, legend details, report chart rule, breadcrumb. | `dashboard/runs.py`, `dashboard/static/js/pages/runs.js`, `runs.css` | S1 | S2-S5, S7, S8 |
| **S7 - Classifier results + Analysis** | Header copy, AP help, primary table rename, collapsed notes, breadcrumb. | `dashboard/results_classifier.py`, `dashboard/static/js/pages/results.js`, `dashboard/static/js/pages/analysis.js`, `classifier.css` | S1, S0 | S2-S6, S8 |
| **S8 - Workflow forms + Export** | One advanced disclosure, one-line empty states, one write button, destination once, hash details. | `dashboard/forms.py`, `dashboard/static/js/form_ui.js`, `dashboard/static/js/pages/annotation.js`, `crop-verification.js`, `inference.js`, `export.js`, `dashboard/results_export.py`, `forms.css`, `export.css` | S1 | S2-S7 |
| **S9 - Verification** | New browser check, budgets, after screenshots, docs. | `tests/dashboard_allpages_ux_check.py`, `reports/figures/dashboard-allpages-ux-audit/after/` | S1-S8 | - |

Shared-file protocol:

- After S0 a file has exactly one owner per slice. If two slices need the same file, the later one rebases after the earlier one merges; no parallel edits to one file.
- `dashboard/forms.py` is owned by S8 for the whole set of form changes; other slices send exact string changes, not patches.
- `dashboard/progress.py` is owned by S3 only.
- The nav manifest is owned by S1; every slice that needs a nav word change asks S1.
- Suggested parallel wave after S0+S1: S2, S3, S4, S5, S6, S7, S8 (seven sessions, disjoint files); S9 last.

## 9. Verification plan

### 9.1 Tests

- `python -m pytest tests/dashboard -q` - baseline at this checkout **729 passed, 1 skipped**; must stay green (no assertion deleted without an equivalent).
- New/updated unit tests:
  - nav: the five groups, Overview first and ungrouped, Analysis not in the rail, every page title unique, every route reachable.
  - overview: the three blocks, one-line empty states.
  - runs: legend collapsed, no placeholder charts, breadcrumb.
  - progress: attempt rows carry their display fields, hardware facts absent for a finished attempt, annotation block collapsed.
  - compute: host summary, merged VRAM label, chart label not a question.
  - logs: counts header, `multiline` only for multi-line rows, sources columns.
  - forms: one advanced summary, shared empty result strings.
  - export: one write path in the rendered page.
  - classifier: help details, renamed primary table, no repeated AP paragraph in the header.
- Contract/UI tests: no `FOUR WORKFLOWS`/`OPERATOR CONSOLE` in the shell (already true after S7); one `<h1>` per page; the nav has no duplicate labels; no page prints a GPU fact outside Compute or a live block; no page prints `0.0 B`, `00:00:00` or `0.0 h` for an unmeasured value.

### 9.2 Browser check (new `tests/dashboard_allpages_ux_check.py`)

Runs against the live dashboard on 8123 with Playwright at 1905x945 and 760x900, light and dark, and asserts for each of the 12 pages:

- `document.documentElement.scrollWidth === clientWidth` (no horizontal overflow);
- no banned strings (`null` as a word, `not_measured`, `NaN`, `undefined`);
- key-text contrast >= 4.5:1 (`h1`, `.nav-row`, `.nav-group`, `#gpu-strip`, `body`);
- the nav has 5 groups + the Overview row and no duplicate labels;
- exactly one `h1`, and it equals the manifest title;
- no lede longer than 25 words;
- no question-mark heading;
- Logs: the number of expanded `<details>` on load is 0 and every single-line row is not a `<details>`;
- Compute: no chart heading contains `?`;
- Progress: no hardware fact for a finished attempt;
- Overview: no GPU number outside the attention line.

### 9.3 Budgets (asserted, so each cut is measurable)

| Page | Measure | Today | Budget |
|---|---|---|---|
| `/` | body text chars | 764 | <= 600 |
| `/runs` | body text chars | 985 | <= 900 |
| `/progress` | body text chars | 4,996 | <= 3,600 |
| `/progress` | attempt buttons (excluding the shell's 2) | 17 | 0 (rows) |
| `/compute` | body text chars | 2,593 | <= 2,200 |
| `/compute` | repeated question headings | 8 | 0 |
| `/logs` | body text chars (same 200 events) | 15,727 | <= 9,000 |
| `/logs` | `<details>` on load | 201 | <= 40 |
| `/logs` | sources table columns | 5 | 4 |
| `/controls` | body text chars | 1,122 | <= 800 |
| `/controls` | group intros | 4 | 1 |
| `/crop-verification`, `/annotation`, `/inference` | result empty-state lines | 4 | 3 |
| `/inference` | shared advanced disclosures (model/server) | 2 | 1 |
| `/export` | write buttons | 2 | 1 |
| `/export` | destination renderings | 3 | 1 |
| `/classifier/results` | header metric-definition sentences | 2 | 0 (moved to help) |
| every page | nav rows | 15 | 14 |

The budgets are not style targets: each is the measured consequence of a named cut in section 2, and the check fails if the cut is undone.

### 9.4 Screenshots

- Before (this audit): `reports/figures/dashboard-allpages-ux-audit/shots/` (24) + `measurements.json` + `page-text.json`.
- After each slice: `reports/figures/dashboard-allpages-ux-audit/after-<slice>/` with the same route/viewport matrix and `measurements.json`.
- Final acceptance set: all 12 pages at both viewports, light and dark, plus the Runs report and the Logs page with an error filter.

## 10. Needs decision

Each has a recommended default so a slice can proceed.

1. **`Single image` vs `Inference`.** Two nav entries mean "one image": `/inference` (one VLM request) and `/experiment/single` (one image through the pipeline). Recommended: keep both, rename them `Inference` and `Pipeline trace` (3.3). Alternative: merge them into one page with tabs, which touches two owners' code - say so if you want it.
2. **Classifier Analysis in the rail.** Recommended: demote it to a detail page (`nav:false`), reached from a model row in Classifier results. Keep it in the rail only if you open it directly more often than you open Results.
3. **Progress and Runs.** They both list runs and show one run's facts. Recommended: keep two pages (`Progress` = live, `Runs` = history with reports) and rename nothing further. Alternative: one Monitor page with `Live | History` tabs (a larger slice).
4. **The top bar.** Recommended: remove it and put the collapse and theme toggles in the rail. Keep it only if you use the theme toggle on pages where the rail is collapsed.
5. **Logs default window.** Recommended: all sources, newest 200, `Show older` for more. The current page loads the same 200 rows but expands them; the time-range filter stays.
6. **Compute history layout.** Recommended: the selected GPU's full chart + small multiples for the rest. Alternative: one combined chart per host with each GPU as a series (fewer charts, harder to read one GPU).
7. **Controls name.** Recommended: keep `Controls` (the Overview links say "Open Controls"). Alternative: rename to `Actions`, which says what the page does but changes the links on Overview.

---

## Appendix A - screenshot index

All in `reports/figures/dashboard-allpages-ux-audit/shots/`, light theme, full page, at the HEAD named in the header.

| File | Route | Viewport |
|---|---|---|
| `root-desktop.png` / `root-narrow.png` | `/` | 1905x945 / 760x900 |
| `runs-desktop.png` / `runs-narrow.png` | `/runs` | both |
| `progress-desktop.png` / `progress-narrow.png` | `/progress` | both |
| `compute-desktop.png` / `compute-narrow.png` | `/compute` | both |
| `logs-desktop.png` / `logs-narrow.png` | `/logs` | both |
| `controls-desktop.png` / `controls-narrow.png` | `/controls` | both |
| `crop-verification-desktop.png` / `-narrow.png` | `/crop-verification` | both |
| `annotation-desktop.png` / `-narrow.png` | `/annotation` | both |
| `inference-desktop.png` / `-narrow.png` | `/inference` | both |
| `export-desktop.png` / `-narrow.png` | `/export` | both |
| `classifier-results-desktop.png` / `-narrow.png` | `/classifier/results` | both |
| `classifier-analysis-desktop.png` / `-narrow.png` | `/classifier/analysis` | both |

Supporting data: `measurements.json`, `page-text.json`, `shell-text.json`.

## Appendix B - method notes

- The walkthrough is the repo's `tests/dashboard_ux_walkthrough.py` pattern (measure -> screenshot -> JSON) extended to every route and run from a throwaway script outside the checkout; no repo file was added for the capture itself.
- Chromium: the `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` value in this shell points at the chrlauncher build.
- The dashboard ran from this checkout on `127.0.0.1:8132` for the capture; it was stopped afterwards.
- All shots are the light theme; the dark theme uses the same layout with the dark token set (`tokens.css`), and the browser check in 9.2 runs in both.
- The copy inventory quotes the captured DOM text (`page-text.json`); where a string is built by a shared module it is marked (shared).
- Two pages (`/classifier/results`, `/classifier/analysis`) first captured their loading state; the final capture waits for their real content, so `measurements.json` and the shots show the loaded pages.
- The shell slice of the Experiment redesign (S7) landed in this checkout while the audit was being taken; the screenshots and text dumps here are all from after that commit, so they show the post-S7 shell.
- No real run, dataset or dashboard code was modified. The only writes are this document and the screenshots/measurements under `reports/figures/dashboard-allpages-ux-audit/`.

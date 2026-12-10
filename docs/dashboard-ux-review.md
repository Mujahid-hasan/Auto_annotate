# Operator console review & redesign brief

Reviewed: `http://localhost:8123/` (Auto-Annotate dashboard), branch `feat/whole-frame-auto-annotation`.
Method: all 10 routes walked in a real browser at 1905×945 (Playwright), DOM/text/layout evidence collected, frontend and backend source read, test suite run (`pytest -k dashboard`: **5 failed, 323 passed, 933 deselected**).
This review was read-only: no code changes were made.

---

## 0. One-sentence verdict

The dashboard is a faithful inventory of the backend's capabilities, but it was never designed from the user's questions — and that is why it feels like a giant waste even though the data behind it is real.

| Page | Job it exists for | Does it do that today? | Worst offender |
|---|---|---|---|
| Overview | Is anything running or broken? | No | ~60% of the page is empty; GPU widget dominates |
| Progress | How far along is the run? | Partly | ~60 flat 60px chart frames; page is 5,787px tall |
| Crop Verification | Check crops against the model | No | Results column is all `null` / `not_measured` |
| Full-image Annotation | Annotate a dataset | No | 13-field form plus a raw audit log on the page |
| Single-image Inference | Try one image quickly | No | No image preview; empty results table with headers |
| Classifier Results | Which model is best? | Partly | 38-model dropdown and a one-row table |
| Classifier Analysis | Why is it best? | Partly | Machine-key titles; 9 repeated matrices |
| Export | Get my data out | No | Preview starts empty; no column list or size |
| Logs | What happened? | Barely | Multi-second blank load; Pause is a no-op |
| Controls | Act on the system | Partly | 3 decorative selects; snake_case action names |
| Compute widget (everywhere) | Which GPU is free? | Partly | One dense unformatted line per GPU |

---

## 1. The shell every page shares

**Navigation**
- Ten items, numbered `01`–`10`, but displayed in the order **03, 04, 05, 06, 07, 08, 01, 02, 09, 10** because the code hardcodes numeric *ranges* per group (`shell.js:19-24`: `["Workflows","03","05"], ["Monitor","01","02"]`). The numbers promise a sequence; the layout breaks it.
- The numbers carry no meaning for the user. They are decoration that implies order and violates it.
- Group names (Workflows / Results / Monitor / System) mix nouns of different kinds: content type, output, activity, domain. A user cannot predict where a page lives.
- The nav is defined in **three places** that can drift: `app.py:112-122` (`PAGE_FILES`), `shell.js:7-24` (`PAGES` + `GROUPS`), and `data-page` on each HTML body.

**Branding and copy**
- Three brand layers compete: "OPERATOR CONSOLE" (top bar), "AUTO-ANNOTATE" (rail), and the page title. The eyebrow **"FOUR WORKFLOWS · ONE DECISION"** appears on every page: marketing copy inside an internal tool, promising a decision-centric product while nothing in the UI shows what decision you are making.
- Button glyphs `«` and `☾` are unlabeled visually (they do have `aria-label`s) but a first-time user has to guess.

**The Compute panel on every page**
- A full interactive panel (hosts, GPUs, connect buttons, chart details, legend) mounted identically on all ten pages; the loudest thing on most of them. On Overview it *is* the page.
- Raw technical strings: `192.168.55.23 · no GPU selected · muja`, `1 MiB / 24564 MiB · util 0% · VRAM 0% · 20.48 W · 36 C`.
- Contradictory copy: **"no timestamped samples yet · updated 36.3s ago"** (`operator.js:35-47`) — nothing to show, but it was "updated".
- Units: MiB for a 24 GiB card, watts with two decimals, temps without °. `24564 MiB` means nothing at a glance; `24.0 GiB` does.

**Typography and visual system**
- Everything is 13px monospace (`shell.css:6`), widget text at 10–11px. Monospace hurts scanning of labels; 10px is below legible size for primary info.
- The "Editorial Grid" language (hairline rules, square corners, dense mono) is consistent — but consistency applied to the wrong content still fails. There is almost no hierarchy: every label, value and button has nearly the same visual weight.
- `--edge` borders are used for every divider, so structure reads as a uniform wireframe rather than grouped meaning.
- Dark/light themes exist and `tokens.css` is genuinely well organized (36 lines, both modes).

**Missing global context**
- No indication of who you are, which run/experiment is active, when data was last refreshed (beyond per-widget ages), no breadcrumb, no global search, no docs link.
- Favicon 404s on every load.

---

## 2. Page-by-page walkthrough (as a user)

### 01 · Overview (`/`)
Shows the compute panel, "Current job → Idle", "Recent runs → No runs recorded."
- No system health, last-known results, errors, queue, or links to what needs attention.
- The attention line exists in code (`overview.js:13-17`) but only renders when the backend finds a problem; when all is well the page is nearly blank instead of a positive summary.
- "Open Controls to start a job" is a 15px-tall link buried in an empty state.
- The one number a GPU operator wants on arrival — free GPUs, running job, ETA, failures — is either absent or inside the widget's noise.
- What the user needs: "Is anything on fire? What is running? What did the last runs do? Which GPU can I take?" Everything else is drill-down.

### 02 · Progress (`/progress`)
Shows an 8-metric strip (`FRAMES 307/680 · TOKENS 147578179 · LATENCY P50 null · P95 null · ERRORS 75 · QUARANTINE 75 · TILES 15076/30046 · ETA null`), a provenance sentence, then **~60 nearly identical 60px charts**, page height **5,787px**.
- `147578179` unformatted. `null` displayed as a value. `ETA null` while 307/680 frames are done.
- Chart titles are internal keys: `false_accept - arm-a / twins-allowed · Wilson 95% band · 10 points`; axes only `100% / 50% / 0%`; no x labels, no arm legend, no explanation of twins-allowed vs strict, no baseline line, no tooltips, no grouping, no filter.
- Provenance line leaks a filesystem path and internal reasoning: `rate basis file mtime only - rate unavailable`.
- `ERRORS 75` next to `FRAMES 307` (≈24%) with zero context: retried? quarantined? fatal?
- Many charts have 1–10 points and are drawn with the same weight as a 200-point curve.
- What the user needs: one summary ("run X: 45% done, ETA 40m, 3 quarantined frames"), a switchable comparison, and drill-down charts with real axes, units, hover values and threshold lines.

### 03 · Crop Verification (`/crop-verification`)
10-field settings form (annotations path, crops dir, vLLM URL, model, class checkboxes, prompt mode strict/lenient, prompt file, manifest, limit, output path) → Preview command / Confirm and run → a results column reading `NO RUN`, `Agreement rate: null status: not_measured`, `Prompt SHA-256: null`, `Provenance: not_measured`, `Last decision: no measured run yet`, and an empty table.
- The form exposes internals with no guidance: what is a manifest? what does strict vs lenient change? `output (allowlisted path)` is a security concept leaking into a label.
- No defaults explanation, no validation UI, no grouping, no description of what the run will do or cost.
- The results column is 100% placeholder text. `not_measured` is an enum shown to a human.
- What the user needs: "Verify crops for dataset X" with 2–3 decisions up front, everything else under *Advanced*, a one-line "what will run" summary, and a result view with agreement rate + verdict, sample disagreements, and a link to the full report.

### 04 · Full-image Annotation (`/annotation`)
"Run propose.py" heading, a 13-field form (dataset, frames, explicit images, workers, tile size, overlap, upscale, resample, max tokens, discriminator wording, box rule, box expand fraction, output JSONL), Preview argv / Confirm and run, LIVE PROGRESS (idle), Last result, and an **AUDIT TAIL raw table** of timestamps.
- The title says "Annotation" but the primary action is running `propose.py`.
- 13 fields, zero grouping, zero units, zero defaults shown.
- A raw audit log (`2026-12-10T00:14:40.673071+00:00 execute ok`) sits on the page instead of behind a History link; preview rows have an empty result column.
- What the user needs: task-first framing ("Annotate images with the VLM"), simple mode = dataset + output, advanced collapsed, live progress with throughput/ETA/errors, and a per-run result summary with links to outputs.

### 05 · Single-image Inference (`/inference`)
Crop / Full image tabs, 6 fields, "Run crop inference", and an empty result table (`verdict predicted confidence reason status`) plus a History table (`ts target status`).
- **No image is ever shown.** The input is a typed path; neither input nor output crops are previewed. The biggest missed opportunity in the product.
- What the user needs: drop/pick an image → see it → run → see annotated output with boxes/verdicts/confidence per region, and clickable history.

### 06 · Classifier Results (`/classifier/results`)
A 38-model `<select>`, "Baseline: current baseline", "Open graph views →", a 5-column table with one row (`resnet18 = current baseline | 0.274161 | beit_base | 0.249026 | -0.0251`), a jargon footnote, "In flight - not yet scored", "Show all models and tables", "Comparison settings", and two unnamed 13×13 checkboxes.
- Backbone names in a 38-item dropdown with no search, no grouping, no "why these". AP to 6 decimals with no units, no chart, no ranking; the delta has no better/worse signal.
- What the user needs: a ranked comparison (sortable table + dot/bar chart of AP per model, baseline pinned and highlighted), a filter, and one plain-language sentence explaining the metric.

### 07 · Classifier Analysis (`/classifier/analysis`)
Model dropdown (39 options), VIEW select (important few / detailed / show all), a defensive sentence, then PR curves ×3, confusion matrices ×9, latency ×9, peak VRAM ×3, all titled `beit_base|primary|1337`.
- Pipe-joined machine IDs; nothing says what "primary" means or why seeds 1337/1338/1339 repeat three times.
- The same metrics repeat per seed with no aggregation view, no sorting, no "compare seeds" control. The VIEW filter exists but the default shows everything.
- First load measured a transient horizontal overflow (2,792px content in a 1,905px viewport) that did not reproduce once assets were warm.
- What the user needs: pick a model → one consolidated view per model (mean ± spread across seeds), per-seed detail on demand. Charts should compare, not repeat.

### 08 · Export (`/export`)
Source radio (classifier/annotation/infer/logs), filter field, filter value, format (json/csv/md), Preview / Run, and `NO PREVIEW · No preview yet · No columns yet · SHA-256: null · destination: null`.
- You must guess what to export before seeing anything; the preview is empty until you commit to a source. No row count, file size, column list, recent exports, or "open folder".
- What the user needs: pick source → "127 rows × 9 columns, ~48 KB, will write to exports/…" → download, with defaults so the first click previews something.

### 09 · Logs (`/logs`)
- Stayed on **"Loading logs…"** for several seconds (measured `/api/logs` ~2.3s cold / 480ms warm, and `/api/state` **3.3s** on the same load). No skeleton, spinner, or error state.
- Filter placeholder `crop / image / detail` is cryptic.
- **The Pause button is a no-op** (`logs.js:26,41-44`: `paused` is toggled but never read), and there is no auto-refresh at all, so "Pause" is meaningless.
- No level colors, row expansion, download, time range, source filter, or follow-tail.
- What the user needs: live tail with level badges, search, a pause that pauses the tail, copy/download.

### 10 · Controls (`/controls`)
Three selects (stage / class / gate) that the page itself admits are **"display-only context"**, an action select (`launch_gpu, release_gpu, gpu_status, start_annotate, stop_annotate, cancel, resume_last_frame, open_gate`), Preview command / Refresh GPU once, Confirm and run, plus a raw audit trail.
- Three decorative selects: they look like they configure something and do not.
- Snake_case action identifiers are developer vocabulary.
- The two-step preview → confirm modal (SHA-256, checks) is genuinely good and should be kept.
- What the user needs: grouped, named actions ("Stop annotation", "Launch GPU", "Refresh GPU status") with consequences explained, dangerous ones separated and confirmed, and history summarized rather than dumped.

---

## 3. The GPU / Compute display: what to show, and why

What a GPU user asks, in order:

1. Is the box reachable? (host up/down)
2. Which GPU is free, and how free? (VRAM used/free/total, utilization)
3. Is anything *mine* running on it? (ownership)
4. Is it hot/throttling? (temp, power) — secondary, not primary.
5. What happened over time? (history: "did the last run OOM?")
6. Can I act? (select GPU, launch, release)

Proposed layout:

- **Global strip (every page, one line per host, ~28px):**
  `bigbeast ● reachable · GPU0 free 23.9/24 GiB · GPU1 free 23.9/24 GiB · 36°C` with a "Compute →" link.
  *Why:* answers 1–2 at a glance without stealing the page; detail is one click away.
- **Compute page (full detail):**
  - Host card: name, address, connect state, user, last sample age, Connect/Disconnect.
  - Per GPU: `GPU 0 · RTX A5000` + **a VRAM bar** (`used / total` in GiB, free labeled inside) + `util 0%` + `36°C · 20W` as secondary small text + a state badge (FREE / BUSY / SELECTED) + a sparkline of the last hour.
    *Why a bar:* `1 MiB / 24564 MiB` requires mental division; a bar is read instantly. *Why GiB with one decimal:* matches how people talk about a 24 GB card. *Why temp/power secondary:* they matter when something is wrong, not every glance.
  - GPU row click = select, with a visible "selected for next launch" note: selection must have an explained consequence.
  - Time range selector (1h / 6h / 24h) + per-GPU VRAM/util charts with job annotations ("run X started/ended").
  - Occupied GPUs require confirm, as today (`OccupiedGpuError` → 409). That safety pattern is good.
- **Remove** from the collapsed view: watts/temp from the main line, the 8-column raw sample table, and the shape-only legend (▲●□⊘), which encodes state in symbols nobody can decode without a hidden legend.

---

## 4. Runs history and reports: what to show, and why

A run = one execution of a workflow (annotation, crop verification, inference, export) with inputs, artifacts, metrics and an audit trail. The data already exists: `/api/events`, `recent_runs`, `events.jsonl`, output files, progress files.

**Runs list (new page):**

| Column | Why |
|---|---|
| Run ID (short, human, e.g. `AN-2026-07-12-3f2a`) | You must be able to *refer* to a run |
| Workflow | Group/scan by task type |
| Started / duration | "Was this the one from yesterday?" |
| Status: running / succeeded / failed / cancelled | The single most important column |
| 1–2 key numbers (frames, errors, agreement rate) | Preview of the outcome without opening |
| Artifacts (report, output, log) | The reason you are here |

Filters: workflow, status, date range; search by ID/path. Default: last 24h.

**Run report (drill-down):**

1. **Header:** ID, workflow, status badge, start/end, duration, who/what started it, inputs as a readable summary (not the raw form).
2. **Summary metrics** with deltas vs the previous run of the same workflow (*why:* comparison is the point of history).
3. **Charts** for that run only (progress over time, error rate, latency, GPU memory peak).
4. **Artifacts:** every output file with size and download.
5. **Log tail** with levels, expandable, downloadable.
6. **Export this run** (reuse Export page machinery).

*Why this shape:* "did my last run work, and what did it produce?" is answered by header + metrics; everything else is on-demand detail.

---

## 5. Cross-cutting problems

1. **Internals leak to the user:** `null`, `not_measured`, `SSE LIVE`, `allowlisted path`, `rate basis file mtime only`, `manifest`, `prompt SHA`, `arm-a/twins-allowed`, `beit_base|primary|1337`. Rule: *the UI speaks in outcomes, the logs speak in internals.*
2. **Unformatted numbers:** `147578179`, `24564 MiB`, `0.274161`, `20.48 W`. One formatting layer: separators, SI suffixes, fixed decimals per quantity type.
3. **Empty states are placeholders, not teachers.** `NO RUN`, `null`, empty tables with headers. An empty state should say what the thing is, why it is empty, and the one action that fills it.
4. **Charts without a purpose.** A chart must answer a question: no chart without data, shared axes for comparable charts, units on axes, hover values, reference lines for thresholds, never a machine ID as a title.
5. **Forms are dumps.** 10–13 ungrouped fields, no defaults, no units, no help, no advanced section. Rule: 3 visible decisions, everything else under *Advanced*, defaults shown.
6. **The same control in multiple places** (stop job on Overview *and* Controls; GPU panel everywhere) with no single source of truth.
7. **No state model per page:** loading (skeleton), empty (teach), error (retry), stale (age), data. Today pages show a `.pending` box and then jump to raw content or stay blank.

---

## 6. Comparison with real-world dashboards

What Grafana, Datadog, GitHub Actions, MLflow/W&B, NVTOP/nvidia-smi, Home Assistant, Vercel and Kubernetes dashboards share and this one lacks:

- A home that answers "state of the world" in 5 seconds (running jobs, alerts, health, recent activity).
- Summary → drill-down, never everything at once (entity list → entity page → raw data).
- Consistent time controls (auto-refresh + range selector) and annotations on charts.
- Per-entity pages with identity, status, history, actions: a host, a GPU, a run, a model.
- Empty states that teach, with docs and a primary action.
- Alerts as first-class citizens: threshold → state color → one line explaining what changed.
- Tables you can sort, filter and export.
- URL-addressable state (filters, selected model) so views can be shared.
- Keyboard-first, dark-first, legible type: numbers in mono, labels in sans.
- Logs with levels, search, follow-tail, download.
- One action vocabulary: verbs in sentence case ("Stop annotation"), dangerous actions separated and confirmed.
- Run history as a first-class object (GitHub Actions, MLflow): list → run detail → artifacts/logs.

This dashboard has the *plumbing* of these (SSE, allowlists, audit trail, preview/confirm) but almost none of the *design*.

---

## 7. Proposed information architecture

```
Home        → attention, running job, GPU strip, last runs       (arrival: "is it OK?")
Runs        → history list → run report                           (memory: "what happened?")
Workflows   → Annotate · Verify crops · Infer                     (doing: "run the task")
Results     → Classifier results · Classifier analysis · Export  (judging: "what did I get?")
Compute     → hosts, GPUs, history, selection                     (capacity: "what's free?")
System      → Logs · Settings                                     (debugging: "why?")
```

*Why this order:* it follows the questions a user asks in time order (arrival → memory → action → judgment → capacity → debugging). No numbering; ordering is meaningful by itself. Every page has one job, stated in its title.

**Visual system rules (with reasons):**

- Sans for labels/prose, mono **only** for numbers, IDs, paths, hashes. *Reason:* scanning.
- Base 14px, nothing under 11px. *Reason:* 10px mono is unreadable.
- One accent color for interactive elements; green/amber/red reserved for status. *Reason:* color must mean one thing.
- Every panel answers one question, titled with that question in plain words ("Which model is best?").
- Status vocabulary fixed: `running · succeeded · failed · cancelled · stale`; never `null`/`not_measured`.

---

## 8. Code review

**Real bugs**
- `/api/state` takes **3.3s**: `state.py:118-126` performs `urllib.request.urlopen(f"{url}/health", timeout=3)` on every call; the SSE loop calls `snapshot()` every poll (`app.py:358-363`). When vLLM is down, every page load and SSE tick pays 3s. Fix: background/cached probe with a 200–300ms timeout, or probe on demand only.
- **Logs Pause is a no-op**: `logs.js:26,41-44` toggles `paused` but `paint()` never reads it; there is no live tail to pause.
- **Logs takes seconds to paint** with only a static "Loading logs…" (2.3s cold for `/api/logs`).
- **Favicon 404** on every page.
- **Transient horizontal overflow** on `/classifier/analysis` at first paint (2,792px measured once, not reproduced warm) — likely charts rendering before their container settles.

**Dead code / drift**
- `static/app.js` (**583 lines**) and `static/styles.css` (**259 lines**) are referenced by no HTML (verified by grep). They duplicate the per-page modules.
- **5 UI contract tests fail** because they still assert the retired monolith: `test_dashboard_ui_contract.py:8-12` expects `id="kpis"/"progress"/"charts"…` in `index.html`; `:52-78` asserts functions in `app.js`; `:93-103` asserts labels in `analysis.js`. The suite protects an architecture that no longer exists while the real UI is unguarded.
- Nav defined three times (`app.py:112-122`, `shell.js:7-24`, each HTML's `data-page`).

**Design-logic smells**
- `operator.js:49-51`: "occupied" inferred from magic thresholds (`mib > 256 || util >= 5 || vram >= 5`).
- `operator.js:40-43`: `fmt()` returns the literal string `"null"` for missing values, so null leaks into every surface.
- `operator.js:191-192`: GPU indices (`GPU 0 and GPU 5 are usable`) hardcoded in a legend.
- `operator.js:207-211`: a 60s interval runs an SSH sample per connected host **per open tab**; `render()` re-renders whole subtrees each tick (keeps `details.open`, not scroll/focus).
- `progress.js:12-38` + `charts.py:72-113`: dozens of identical dials per metric × arm × column with no cap, filter or aggregation; the Wilson band is mapped with a hardcoded `transform="scale(1.5,1)"` (their own comment admits the x-axis mismatch hack).
- `charts.py:116-124` builds `multiples` that `progress.js` never uses (dead payload).
- Duplicated helpers across `shell.js`, `operator.js`, `app.js`, pages (`escapeHtml`, number formatting, field rendering).
- Accessibility: two unnamed 13×13 checkboxes on Classifier Results; a 15px-tall link on Overview; GPU rows are `<button>`s whose accessible name is the full 100+ char telemetry line; chart SVGs are labeled but not interactive.

**What is genuinely good (keep it)**
- Consistent `escapeHtml` everywhere (XSS-aware).
- Two-step preview → confirm with SHA-256 and server-side re-validation (`actions.py` + pages).
- Server-side allowlists for commands/paths, and the fail-closed GPU ownership guard (`app.py:388-407`).
- Clean token architecture (`tokens.css`), `prefers-reduced-motion` support, aria labels on charts, tabular numerals.
- Well-modularized backend (pure functions in `metrics.py`/`charts.py`) and 323 passing dashboard tests.

---

## 9. Fix priorities

1. **Kill the noise (hours):** remove the Compute panel from every page → one-line GPU strip + one Compute page; delete dead `app.js`/`styles.css`; fix the 5 stale contract tests; fix Logs (or remove Pause); fix the vLLM probe latency; add a favicon.
2. **Make the shell honest (days):** real IA (no numbering), one source of truth for routes, sans UI + mono numbers, readable sizes, never render `null`/`not_measured`.
3. **Make one page excellent, then template it:** Overview as "attention + running job + recent runs", with an empty state that teaches. Then Run report.
4. **Design the GPU story properly:** strip → Compute page (bars in GiB, history with range, selection with consequence).
5. **Forms:** 3 fields visible + Advanced; "what will run" summary; results with real empty states.
6. **Charts:** one chart one question; axes, units, hover, thresholds; no chart without data.

---

## 10. Chart reduction (agreed direction)

Progress today renders ~60 charts (page 5,787px). They exist because every metric × arm × column is drawn unconditionally. Keep the *information*, cut the *wall*.

**Default view (5 charts, in this order):**

1. **Overall progress** — one bar: done / in flight / planned, with ETA and throughput in the caption.
   *Why:* the first question on this page is "how far along is it?", answered by one shape.
2. **False-accept rate per arm** (primary column) with Wilson band + baseline reference line.
   *Why:* false accept is the costly failure direction for an annotator; comparing arms is the reason the page exists.
3. **False-reject rate per arm** (same treatment).
   *Why:* the other failure direction; keeping it beside FA makes the trade-off visible.
4. **Errors / quarantined frames over time** (counts).
   *Why:* `ERRORS 75` is alarming and unexplained today; a trend shows whether it is a spike or steady noise.
5. **Latency p50 / p95 over time**.
   *Why:* answers "is it slowing down?" which `LATENCY P50 null` does not.

**Everything else** (per-arm × per-column × per-metric dials) moves behind an "All metrics" disclosure with three filters (metric, arm, column) and renders **on demand only**.

**Rules that make the reduction safe:**
- Never draw a chart with fewer than 2 points (show "not enough data yet" instead).
- Never draw two charts with identical data.
- Cap the drill-down list (e.g. 12) with "show more".
- Every chart: title = the question in plain words, units on axes, hover values, threshold reference lines where a threshold exists.
- No chart without a decision or a diagnosis attached to it.

Rationale for the default set: columns 1 answers *state*, 2–3 answer *quality*, 4–5 answer *health*. A user who reads only the default five knows whether to trust the run, and the drill-down answers *why*.

---

## 11. Redesign brief for the next session

**Mission:** turn this dashboard into an operator console designed from user questions, element by element, with evidence.

**Non-negotiables for every element you change:**
1. **Reason first.** Before any code, state the user question the element answers, why this element (not another), and what it replaces or removes. No element without a job; no chart without a question.
2. **Tests.** Unit tests for pure logic, API contract tests for every endpoint used by the UI, and a UI contract test that matches the *current* architecture (retire the 5 stale ones). The dashboard suite must end green.
3. **Real browser testing.** Run the dashboard locally and drive it with Playwright: navigate every route, interact with every control, assert the DOM state (not just that it loads). No "looks fine" claims without a screenshot.
4. **Visual inspection.** Capture before/after screenshots at a desktop viewport and one narrow viewport; check overflow (`document.documentElement.scrollWidth` vs `clientWidth`), contrast, and that nothing renders `null`/`not_measured`.
5. **Evidence per change.** In the final report: rationale, files touched, tests run with output, screenshot path, and the before/after measurement that proves the improvement.
6. **Verify before claiming.** No success claim without the command output or screenshot that proves it.

**Suggested order of work (one PR-sized slice at a time):**
1. Shell + IA + GPU strip (remove the per-page Compute panel, single route source of truth).
2. Overview as the reference page (attention, running job, recent runs, teaching empty states).
3. Progress with the reduced default chart set + drill-down.
4. Compute page (VRAM bars in GiB, history range, selection with consequence).
5. Runs list + run report.
6. Forms (Annotation, Crop Verification, Inference) with 3 visible decisions + Advanced.
6b. GPU telemetry without SSH: a read-only HTTP agent on the GPU box; SSH only as a cooldown-gated manual fallback (`docs/dashboard-gpu-telemetry-slice6b.md`).
7. Classifier Results/Analysis consolidation, Export defaults, Logs, Controls.
8. Cleanup: delete dead files, fix `/api/state` probe, favicon, formatting layer.

**Definition of done for a slice:** green tests, browser walkthrough of the affected routes with screenshots, no regression in the untouched routes, and a short written rationale for each element added or removed.

---

## 12. Handoff prompt (paste into the new chat)

> In this repo, read `docs/dashboard-ux-review.md` first — it is the full UX/code review of the dashboard at `localhost:8123` plus a redesign brief.
>
> Goal: redesign the dashboard from the user's point of view, element by element. For every element you add, change or remove, reason first: what user question it answers, why this design, what it replaces. Keep the default surfaces minimal (for Progress: the 5 default charts described in §10, everything else behind a filter), and never render `null`/`not_measured` as a value.
>
> Method, for every slice: (1) write the rationale, (2) implement, (3) add/update unit + API contract + UI contract tests and keep the dashboard suite green, (4) run the dashboard locally and drive it with Playwright in a real browser for each affected route, (5) capture before/after screenshots at desktop and narrow widths, check overflow and contrast, (6) report with evidence: rationale, files, test output, screenshot paths, before/after measurements. Do not claim anything works without the output or screenshot that proves it.
>
> Start with slice 1: shell + IA + GPU strip (remove the per-page Compute panel, keep one-line GPU status, single source of truth for routes). Then Overview as the reference page.

---

## 13. Detailed plan — Slice 1: shell, IA and the GPU strip

**Why this section exists:** §11 is a brief (mission, rules, order), not a task plan. This is the first fully specified slice: each element has a rationale, a design, its tests, its browser check and acceptance criteria. Later slices get their detailed plan at their start (just-in-time), because their details depend on what earlier slices actually change; the brief and the element template below keep them consistent.

**Outcome when the slice is done:**
- Navigation comes from one manifest; no page numbers; no nav item that contradicts its own order.
- No page mounts the full Compute widget except the new Compute page.
- Every page shows a one-line GPU status strip that never renders `null`, never overflows, and links to Compute.
- Dashboard test suite green, with the 5 stale UI contract tests replaced by tests of the current architecture.

**Non-goals (later slices):** visual restyle (type scale, tokens), GPU history redesign, content of the other pages, deleting dead files, `/api/state` probe latency, favicon.

### Element template

Every element is a task with: **rationale** (the user question it answers), **design**, **files**, **tests** (unit / API contract / UI contract), **browser check**, **acceptance**, **evidence**.

### 1.1 Route manifest (single source of truth)

- **Rationale:** the nav is defined in three places (`app.py` `PAGE_FILES`, `shell.js` `PAGES`/`GROUPS`, each HTML's `data-page`) and already contradicts itself: the displayed order is 03–08, 01–02, 09–10 while the numbers claim a sequence. A user cannot trust a nav that disagrees with itself, and a developer adds a page in one place and silently breaks the other two.
- **Design:** one manifest of entries `{ route, title, group, page_file }`, consumed by `app.py` (serving + `PAGE_FILES`) and by `shell.js` (nav rendering). Each HTML keeps `data-page` only as a mount hint, validated against the manifest.
- **Tests:**
  - manifest ↔ static page files is a bijection (no orphan HTML, no manifest entry without a file);
  - every route registered in `app.py` appears exactly once in the manifest;
  - every HTML's `data-page` is a manifest entry;
  - no duplicate route or title.
- **Browser check:** for every route, the nav lists all manifest entries in manifest order and marks exactly one as active.
- **Acceptance:** adding a route requires touching the manifest and its page file only; no duplicate nav item; tests green.

### 1.2 Nav presentation

- **Rationale:** the `01`–`10` numbers imply a sequence the layout violates, and group nouns mix kinds (content type, output, activity, domain), so a newcomer cannot predict where a page lives. The target IA is in §7, but regrouping before Home/Runs/Compute exist would just reshuffle names.
- **Design:** drop the numbers; order and group strictly by the manifest; keep the current grouping as the starting point and move pages only in the slice that creates their destination page (Home in slice 2, Runs in slice 5, Compute in this slice). Group labels must describe *what the user is doing there*, not the backend subsystem.
- **Tests:** UI contract test on the rendered nav: no item text matches `/^\d{2}\s/`; every item belongs to exactly one group; group order equals manifest order.
- **Browser check:** on each route, no numeric prefixes in the nav; the active item is visually distinct; keyboard focus reaches every item.
- **Acceptance:** nav contains no numbers; a first-time reader can say what each group is for without prior knowledge.

### 1.3 GPU status strip

- **Rationale:** the full Compute widget is the loudest element on every page and repeats the same data everywhere. A user working on Progress does not need a chart legend; they need "which GPU is free, right now". The current widget also shows contradictory copy ("no timestamped samples yet · updated 36.3s ago"), `24564 MiB` instead of `24.0 GiB`, watts to two decimals, and the literal string `null`. Each of those costs trust on every page.
- **Design:** a fixed-height strip (≤ 32px) in the shell, one line per host:

  `bigbeast ● reachable · GPU0 free 23.9/24 GiB · GPU1 free 23.9/24 GiB · 36°C · Compute →`

  Rules:
  - unknown values are **omitted**, never printed (`null`, `not_measured`, `MiB` for a GiB card are banned strings);
  - VRAM in GiB, one decimal; free/total, not used/total;
  - watts stay out of the strip; temperature appears only when known;
  - state is a word (`reachable` / `unreachable`), the dot only supports it;
  - the link navigates to `/compute`.
- **Files:** `operator.js` keeps ownership of host data and polling; it renders two views (strip everywhere, full widget on Compute) so there is one data owner and no duplicated polling. The strip mount point comes from the shell.
- **Tests:**
  - unit tests for the pure formatter: no host, disconnected host, host with no GPUs, GPU with no sample, multi-GPU, partial fields;
  - API contract test for the `/api/operator/hosts` fields the strip reads;
  - a UI contract test asserting the strip source contains no `"null"` fallback and no `MiB` label.
- **Browser check:** at 1905×945 and 760×900, on every route: strip renders in one line, height ≤ 32px, `document.documentElement.scrollWidth === clientWidth`, no `null`/`not_measured` text, clicking Compute navigates to the Compute page. Repeat with the host disconnected if that state can be produced locally; otherwise note it as covered by unit tests only.
- **Acceptance:** strip present on all pages, no overflow at both widths, zero banned strings in any state covered by tests.

### 1.4 Compute page

- **Rationale:** the widget is real functionality; removing it from nine pages is only honest if it gets one home with a stated purpose. The user question it answers: "Which GPU can I use, and what happened on it?"
- **Design:** a `/compute` route in the manifest hosting the existing widget unchanged in this slice (VRAM bars, history range and selection UX are slice 4). Page title states the job in plain words.
- **Tests:** route serves with 200; widget mounts; the existing operator test suite still passes unchanged.
- **Browser check:** open `/compute`; hosts render; the details section opens; no console errors; no horizontal overflow at both widths.
- **Acceptance:** every widget capability that exists today is reachable there; nothing was lost, only moved.

### 1.5 Remove the per-page mounts

- **Rationale:** today the widget is mounted identically on all ten pages; that is the noise being removed. This element proves nothing else depended on it.
- **Design:** remove the widget mount from every page except Compute; add the strip mount to the shell; keep SSE/polling behavior unchanged; do not reorder script tags blindly.
- **Tests:** UI contract test: only the Compute page references the full widget; every page references the strip.
- **Browser check:** per route: `#compute-widget` absent, strip present, console clean (checks include order: a page that lost a script must not throw).
- **Acceptance:** no JS errors on any route; strip updates as host data changes.

### 1.6 Regression gate and evidence

- Full dashboard pytest run green; the 5 stale UI contract tests are rewritten to assert the current architecture (or deleted and replaced by equivalent real assertions). Each rewritten test must fail if its behavior regresses.
- Playwright walkthrough of all 11 routes (10 existing + `/compute`) with screenshots at both widths.
- Evidence pack in the slice report: pytest output, screenshots (paths), per-route DOM measurements (strip height, scroll width), and a before/after note per element.

**Definition of done for slice 1:** all six elements accepted; suite green; every affected route walked in a real browser; no claim without its output or screenshot.

**Risks and rollback:** removing the widget may break tests or selectors that still reference it (mitigated by 1.5's contract test and the browser console check); script include order may matter (mitigated by walking every route); host polling could double if both views mount timers (mitigated by one data owner). Each element is one commit, so any element can be reverted alone.

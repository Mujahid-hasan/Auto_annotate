# Design — Dashboard redesign: editorial instrument console (light + dark), expanded scope

**Date:** 2026-11-26 · **Status:** Scope expanded by owner decision; written spec pending owner review
**Repo:** `G:/Project/Insite/Auto_annotate`, branch `main`

**Approval evidence:** brainstorming visual companion session
`G:/Project/Insite/Auto_annotate/.superpowers/brainstorm/session-20261126-123501`.
Section 1 (six-page map) was approved earlier. The visual direction was reopened and re-approved as
**variant A, Editorial Grid, in both light and dark** with a **teal** accent. Winner files:
`content/narrow-1-editorial-grid.html` and `content/dark-1-editorial-grid.html`. The earlier
instrument-cockpit direction in commit `8e487f3` is superseded. The original spec is commit
`a2aa698`; this revision is the owner-approved capability expansion recorded in §2a.

---

## 1. Context and goal

The operator's wording: *"conduct any task, see progress, performance compare and check previous
result. In a nutshell, do anything possible with my current workflow on the web."*

The current home page stacks eight sections (status, GPU, KPIs, progress, dial chart, logs,
controls, and a model-comparison panel with two tables, PR curves, confusion matrices, latency and
VRAM). The owner rejected that congestion, especially the charts. The redesign splits the views
across dedicated pages and replaces the visual world.

**Capability check that triggered this revision.** The operator asked whether the redesigned
dashboard would let them actually do crop verification, full-image annotation and classifier
comparison *with options/customization/settings*, with charts, stats, export and live progress —
and whether to add ad-hoc single-image inference. Verification against the live code found:

| Capability | Finding |
|---|---|
| Live progress, stats, performance charts | Already covered by the original spec: one SSE + `/api/progress`, `/progress`, `/classifier/results`, `/classifier/analysis`. |
| Start/stop annotation and GPU control | Covered as a small allowlisted action set only (`dashboard/actions.py` `COMMANDS`: `launch_gpu`, `release_gpu`, `gpu_status`, `start_annotate`, `stop_annotate`, `cancel`, `resume_last_frame`; `open_gate` is display-only). |
| Crop verification with settings | Results visible; no UI to configure or run a job. `scripts/verify_crops.py` is CLI-only (`--annotations`, `--crops-dir`, `--vllm-url`, `--model`, `--output`, `--limit`, `--classes`, `--lenient`, `--prompt-file`, `--manifest`). |
| Full-image annotation with settings | Start/stop of the `annotate_full` scheduled task only. `scripts/annotation/propose.py` is CLI-only (`--dataset`, `--frames`, `--images`, `--workers`, `--size`, `--overlap`, `--upscale`, `--resample`, `--max-tokens`, `--discriminators`, `--box-rule`, `--expand`, plus selection args). It already produces per-box `bbox_2d` + `label` output with prompt and discriminator hashes. |
| Single-image crop → class → VLM good/bad | `scripts/test_one_crop.py` already implements this as a CLI (`--crop`, `--label`, `--auto`, `--url`, `--model`, `--predicted-class`, `--score`, `--classes`, `--strict`; strict + lenient prompts, `qwen3-vl-verification`, default class `concrete_mixer_truck`). No HTTP endpoint, class picker or result view. |
| Full image → vLLM multi-class + bbox/crop output | The *pipeline* exists in `propose.py`/`vlm.py`, but there is no single-image ad-hoc endpoint or UI. |
| Export | No general exporter. `scripts/export_session.py` is a one-off converter with hard-coded input/output paths for one OMP session — not a results export path. |

**Owner decision (2026-11-26):** *expand the spec now*, accepting that the six-page map and the
"backend contracts unchanged" constraint are reopened. The alternative — park these capabilities as
a follow-up milestone — was rejected. Nothing else in the approved visual direction is reopened.

**Evidence used:** `docs/handoffs/2026-11-26-dashboard-redesign-context.md`, `PRODUCT.md`,
`.impeccable/critique/2026-11-26T08-34-51Z__dashboard-static-index-html.md` (17/40 Poor),
the five Stitch mockup screens, `dashboard/static/{index.html,styles.css,app.js}`, `dashboard/app.py`,
`dashboard/actions.py`, `dashboard/config.py` and the CLI scripts named above. Task-observer
observations #108, #109, #110 and #114 were applied to the visual work; #11, #107 and #116 are
applied here (do not describe a script as working without evidence; never fabricate measured numbers;
check a file's working-tree diff before editing it).

---

## 2. Locked decisions (owner-approved)

| # | Decision | Choice |
|---|---|---|
| 1 | Home page | **Option B:** shared status + GPU strip, four KPIs (stage, frames %, tok/s, ETA), **one** throughput sparkline, **one** progress bar, details table. No logs, controls or classifier charts on home. |
| 2 | Page map | **Superseded by §2a** — ten pages, grouped. |
| 3 | Scope | **Expanded (§2a):** view + run + configure + export + ad-hoc inference. Backend additions are in scope under the safety contract in §7.2. |
| 4 | Technical approach | Static multi-page HTML + shared JS modules; **no client-side router, no Jinja2**. Retained. |
| 5 | Transport / contracts | One `/api/stream` shared by the shell; each page fetches only its own endpoints. **"Backend contracts unchanged" is reopened**: new read/write endpoints are allowed, but every existing endpoint, allowlist, guard and audit behaviour stays byte-compatible. Retained fail-closed semantics. |
| 6 | Mockups | Stitch screens are **reference only**; do not copy the mockup HTML. |
| 7 | Palette authority | The critique's seven findings are hard requirements (§6). Neither supplied palette is adopted verbatim. |
| 8 | Visual direction | **Editorial Grid**: light editorial language + table-first structure, variant A, in **both light and dark** modes with a shell mode toggle and a **teal accent** (blue and indigo accents rejected). Retained in full; only the nav count changes (§2a). |

### 2a. Scope-change decision (owner, 2026-11-26)

- **Reopened:** decision 2 (six-page map → ten pages) and decision 5 (new backend endpoints allowed).
- **Retained without change:** decisions 1, 4, 6, 7, 8; §5 tokens and state vocabulary; §6 hard requirements; hermetic verification; untouched-file list; no push.
- **New capabilities:** per-workflow settings and run controls for crop verification and full-image
  annotation; classifier comparison configuration; export; ad-hoc single-image inference (crop and
  full-image); and the charts/stats needed to read their results.
- **Not a licence to invent product facts:** no new model names, scores, run IDs or GPU topology.
  Every setting exposed in the UI must map to a real CLI flag or a real config value named in §4.

### Direction contract (Impeccable new-work, recorded before build)

- **THESIS:** An operator console that reads like a well-set instrument ledger — one clear pulse at
  the top, one exact table below. It refuses the chart-stuffed home page and the decorative dark cockpit.
- **OWN-WORLD:** Cool paper and ink in light mode with an exact dark counterpart; large grotesk
  numerals, a numbered left rail, 2px ink rules, hairline table rows, tabular mono for metrics. State
  is a small shape + hue + word chip; one **teal** accent means live/selected/focus. Recognisable with
  all content removed.
- **STORY:** The operator reads four numbers, checks the single pulse, then chooses a destination
  from the details table already knowing what each page holds. The added workflow pages continue the
  same grammar: settings on the left, exact results on the right, one accent for the live selection.
- **FIRST VIEWPORT:** Numbered left rail (01–10, grouped); `Overview` heading and one-line lede;
  status strip; four-column KPI band; one ruled band holding the progress bar and sparkline; details
  table with `NO / DESTINATION / WHAT IT HOLDS / STATE` (nine rows, pages 02–10); legend footer.
- **FORM:** "Editorial Grid" — variant A of the narrowing round, chosen by the owner after a
  five-direction reopen; both modes committed, not one as an afterthought.

---

## 3. Goals / non-goals

**Goals**

1. Split the eight home sections across dedicated pages; home becomes a pulse, not an inventory.
2. Replace the incumbent palette with a measured, state-differentiated system that passes §6 in
   **both** light and dark modes.
3. Keep one shared shell and one SSE connection across all pages; page modules fetch only their own endpoints.
4. Preserve every existing backend contract, allowlist, guard and audit behaviour; add only page routes and the new §7 endpoints under the §7.2 safety contract.
5. Let the operator configure and launch crop verification and full-image annotation from the UI using the real CLI options, via preview → confirm, with the same fail-closed refusal behaviour as existing actions.
6. Let the operator run ad-hoc single-image inference: crop + chosen class → VLM verdict; full image + selected classes → bbox/crop output.
7. Let the operator export the results the dashboard already displays (JSON/CSV/Markdown) without inventing data.
8. Keep verification hermetic: mocked subprocesses, loopback-only servers, no real GPU/SSH actions.

**Non-goals**

- No rewriting of the classifier harness or the annotation CLIs; new dashboard modules may import their pure helpers or call them through a server-side allowlist, but must not edit them.
- No recomputation of authoritative metrics, no fabricated measurements (unmeasured → `null` + `status: not_measured`, observation #107).
- No client-side routing, no Jinja2, no framework, no chart library, no CDN requests.
- No invented product facts: no NEXUS branding, no eight-GPU cluster, no fabricated baseline scores, run IDs, Wilson values or latency numbers.
- No touch of `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*` (except reading), or the classifier harness. Runtime audit appends by the app are existing behaviour; this work neither hand-edits nor commits that file.
- No push or PR without explicit owner approval. Commits are file-scoped (`git add <named files>`).

---

## 4. Page map and per-page fetches

| Page | Route | Static file | Page-owned fetches (besides shared SSE) |
|---|---|---|---|
| Overview | `/` | `dashboard/static/index.html` | `/api/progress` |
| Progress | `/progress` | `dashboard/static/progress.html` | `/api/progress`, `/api/metrics`, `/api/curve`, `/api/charts` |
| Crop Verification | `/crop-verification` | `dashboard/static/crop-verification.html` | `/api/settings/crop-verification`, `/api/workflows/crop-verification/preview`, `/api/workflows/crop-verification/execute`, `/api/progress`, `/api/events` |
| Full-image Annotation | `/annotation` | `dashboard/static/annotation.html` | `/api/settings/annotation`, `/api/workflows/annotation/preview`, `/api/workflows/annotation/execute`, `/api/progress`, `/api/events` |
| Single-image Inference | `/inference` | `dashboard/static/inference.html` | `/api/settings/inference`, `/api/infer/crop`, `/api/infer/full`, `/api/events` |
| Classifier Results | `/classifier/results` | `dashboard/static/classifier/results.html` | `/api/classifier`, `/api/settings/classifier`, `/api/events` |
| Classifier Analysis | `/classifier/analysis` | `dashboard/static/classifier/analysis.html` | `/api/classifier`, `/api/metrics`, `/api/charts`, `/api/curve` |
| Export | `/export` | `dashboard/static/export.html` | `/api/export/preview`, `/api/export`, `/api/classifier`, `/api/events` |
| Logs | `/logs` | `dashboard/static/logs.html` | `/api/logs`, `/api/events` |
| Controls | `/controls` | `dashboard/static/controls.html` | `/api/state`, `/api/actions/preview`, `/api/actions/execute` |

Shared shell (all ten): server status, GPU snapshot, lock state and SSE health from `/api/stream`;
numbered navigation with group dividers, session meta, status strip and footer legend; the
light/dark mode control. Each page load opens exactly one `EventSource`; there is no second stream
and no polling duplication. Nav groups: **Monitor** (01–02), **Workflows** (03–05), **Results**
(06–08), **System** (09–10). The rail stays ~206px; ten rows still fit at a readable density.

### Page contents

- **Overview** — §2 decision 1, exactly. The navigation cards become the **details table**
  (`NO / DESTINATION / WHAT IT HOLDS / STATE`), nine rows for pages 02–10, which is the owner's
  preferred structure. A small note names the violet baseline swatch and points to Classifier
  Results; the baseline hue is never applied to home rows. KPI definitions appear inline on click;
  no modal. Home-only interactions live in `js/pages/overview.js`.
- **Progress** — full live progress: frames, tokens, latency, errors/quarantine, tile accounting,
  last frame and last write; progress bars; dial curve with Wilson band. Charts live in their own
  tiles, never on home.
- **Crop Verification** — a settings column and a results column. Settings map one-to-one to real
  `verify_crops.py` flags: annotations path, crops directory, vLLM URL, model, classes (multi-select
  from `config.CLASSES`), strict/lenient, prompt template, manifest (frozen crop keys), limit,
  output name. Run through preview → confirm; preview echoes the exact argv, the allowlist checks
  and a SHA-256, execute requires that hash plus `confirm: true`. Results: per-crop verdict table,
  agreement rate, prompt SHA-256, provenance, in-flight state. No raw image is fetched by the browser
  from an arbitrary path — only server-rooted, allowlisted paths (§7.2).
- **Full-image Annotation** — settings for `propose.py`: dataset, frames / explicit images, workers,
  tile size, overlap, upscale, resample, max tokens, discriminator wording, box rule, box expand,
  plus the selection arguments exposed by `selection.add_args`. Live proposal progress and the
  resulting box/label rows (coordinates, label, prompt and discriminator hashes) in its results
  column. Same preview → confirm run contract; GPU owner guard reused.
- **Single-image Inference** — two tabs in one page. **Crop:** pick a server-rooted crop image,
  choose one class, choose strict or lenient prompt, optional detector score; the VLM returns
  validity, predicted class, confidence and reason (the `test_one_crop.py` contract). **Full image:**
  pick a server-rooted image, choose one class, several classes, or all allowlisted classes, choose
  box rule and discriminator wording; vLLM returns `bbox_2d` + label rows plus a crop overlay and
  optional per-box crops (the `propose.py` contract, single-image form). Both tabs record prompt
  SHA-256, model and endpoint provenance. Verdicts use a neutral chip with a check/cross shape and
  the words `GOOD`/`BAD` — never emerald/rose (§5.2, hard requirement 3).
- **Classifier Results** — primary and secondary score tables, pinned baseline row (violet stripe +
  chip), in-flight rows, run progress (seeds/epochs), provenance and caveats. Adds a comparison
  settings drawer: choose which of `config.SCORES_FILES` / `config.CURVE_FILES` to display, which
  row is pinned as baseline, and which metric columns are shown. Selections are allowlisted; no new
  scores are computed.
- **Classifier Analysis** — PR curves, pooled and per-site confusion, latency, peak vs reserved
  VRAM; each chart in its own tile with ≥11px axis text. Unmeasured metrics render `null` with
  `status: not_measured`, never a plausible number.
- **Export** — choose a source (classifier results, annotation progress, inference history, logs),
  a row filter, a format (JSON/CSV/Markdown) and a destination under a repo-rooted export directory.
  Preview shows column set, row count and destination before confirm. No file outside the export
  root is writable; no fabricated rows are added.
- **Logs** — filterable tailed log pane (level chips, pause/resume, clear buffer) plus run history.
- **Controls** — stage selection, allowlisted actions, preview → confirm modal echoing the exact
  command, one-shot GPU refresh, gate paths (display-only), audit trail.

---

## 5. Visual system

### 5.1 Measured tokens — both modes

Both supplied palettes fail the 3:1 non-text boundary rule (spec bright `#323a45` = 1.61:1; mockup
line `#1e293b` = 1.34:1, outline `#475569` = 2.58:1; incumbent `#263643` = 1.55:1), so neither is
adopted. Two measured sets are committed; every value below is a WCAG contrast ratio against the
surfaces it actually borders.

| Token | Light | Dark | Light / dark measurement | Role |
|---|---|---|---|---|
| `--page` | `#f3f5f7` | `#0a0c10` | stage | shell background |
| `--surface` | `#ffffff` | `#12151a` | panel | panels, sidebar |
| `--raised` | `#e9edf1` | `#1b2027` | row/chip | rows, wells |
| `--high` | `#dde3e9` | `#262d36` | hover/selected | selected rows |
| `--edge` | `#5b6775` | `#7a8797` | **4.46–5.77:1 / 3.80–5.35:1** on all four surfaces | **every** UI boundary |
| `--text` | `#0f172a` | `#f0f3f7` | 17.85:1 / 16.44:1 on surface | primary text and numbers |
| `--dim` | `#475569` | `#a3afbe` | 7.58:1 / 8.22:1 | labels, captions, chart axes (11px) |
| `--accent` (teal) | `#0e7490` | `#2dd4bf` | 5.36:1 on white (min 4.14) / 9.83:1 on surface (min 7.47) | live data, selected, focus — nothing else |
| `--emerald` | `#047857` | `#34d399` | 5.48:1 / 9.52:1 | UP / healthy only |
| `--amber` | `#b45309` | `#fbbf24` | 5.02:1 / 10.96:1 | IN-FLIGHT / stale past threshold only |
| `--rose` | `#b91c1c` | `#fb7185` | 6.47:1 / 6.80:1 | DOWN / fault / destructive only |
| `--violet` | `#6d28d9` | `#a78bfa` | 7.10:1 / 6.72:1 | BASELINE — pinned reference rows only |

No secondary edge token: one structural line token per mode, so no boundary falls below 3:1. No
scanline texture, no decorative accents. Accent values differ by mode, but the *role* of each hue is
identical in both. The accent is **teal in both modes** — `#0e7490` on paper, `#2dd4bf` on dark ink.
The earlier blue (`#0369a1`) and indigo (`#4338ca`) accents were explicitly rejected by the owner.
Teal is distinguishable from the emerald UP marker by hue and, in every state chip, by shape and word.

**Mode switch:** a single control in the shared shell sets `data-theme="light|dark"` on `<html>`.
Default follows `prefers-color-scheme`; the choice is persisted in `localStorage`. No backend change,
no flash of the wrong theme (set the attribute in a tiny inline script before stylesheet load).

**Fonts:** Space Grotesk (UI/display) and JetBrains Mono (numbers, hashes, latency, scores), intended
faces fixed from the approved direction. To honour the standing "no CDN, no external fonts" decision,
self-host them as local `woff2` files under `dashboard/static/fonts/` with `@font-face`. If they
cannot be sourced, use a system geometric-sans + monospace stack and report the deviation rather
than silently switching to a CDN. Fixed rem scale (no fluid `clamp` headings), tabular numerals.

### 5.2 State vocabulary — one meaning per hue, shape as well as colour

| State | Marker | Hue | Word |
|---|---|---|---|
| UP / healthy | filled circle | emerald | `UP` |
| IN-FLIGHT | triangle | amber | `IN-FLIGHT` |
| DOWN / fault | diamond with slash | rose | `DOWN` |
| LIVE / selected / focus | ring (slow pulse, reduced-motion aware) | accent | `LIVE` / `SELECTED` |
| LOCKED / restricted | hollow square | `--edge` neutral | `LOCKED` / `RESTRICTED` |
| BASELINE | left row stripe + chip | violet | `BASELINE · PINNED` |
| VLM verdict (new) | check / cross shape in `--raised` chip | neutral `--dim` text | `GOOD` / `BAD` |

- Inference verdicts never borrow emerald/rose: those hues mean system health/fault, not a model's
  judgement of a crop. Confidence is a tabular numeral in `--text`, not a colour scale.
- Bounding-box overlays use `--edge` for unselected boxes and the teal accent only for the selected
  box, consistent with "accent = selected/focus". Labels are `--dim` text, never a hue.
- GPU tenancy uses the neutral `LOCKED`/`RESTRICTED` marker plus text — never red/green.
- VRAM allocated vs reserved uses segment length + text; the reserved reference is hatched `--dim`.
- Amber staleness only when a cached snapshot's `age_s` exceeds `STALE_AFTER_S = 300`, with the age
  shown beside the marker (defined in `shell.js`; no backend change).
- Hover changes surface/border neutrally; selection and focus use the accent token. Never the same cue.
- Destructive actions use a rose border/text; buttons otherwise share one shape and type treatment.
- Chart data line is the accent; Wilson band is a dashed `--dim` line + translucent `--dim` fill, not
  the data hue at a different alpha. Chart axis text is 11px and the SVG `viewBox` width is sized to
  the container at render time so scaling never shrinks text.

### 5.3 Composition and behaviour (variant A)

- **Shell:** numbered left rail ~206px — brand, ten grouped nav rows (`01`–`10`) with right-aligned
  state, session meta foot; mode toggle lives here. Main canvas runs right of it.
- **Editorial header:** eyebrow, `Overview` heading at ~46px (tight tracking), one-line lede limited
  to ~62ch. A thin status strip follows, with state marker + words.
- **KPI band:** four columns, 2px ink top rule, 1px hairline separators, ~34px tabular numerals;
  only the live stage carries the accent colour.
- **Pulse band:** one bordered band split ~1.5fr / 1fr — progress bar left, single 60s sparkline
  right. No axes on the sparkline; the full charts on other pages have 11px axes.
- **Details table:** `NO / DESTINATION / WHAT IT HOLDS / STATE`, 2px ink header rule, 1px `--edge`
  row rules, nine rows for pages 02–10. This is the owner's preferred "detail info" element and the
  primary way to leave the Overview.
- **Baseline note:** violet swatch + text explaining that pinned baseline rows live on Classifier
  Results. Baseline is never used as decoration on home.
- **Settings/results split (workflow and inference pages):** a ruled settings column on the left and
  an exact results column on the right, separated by a 2px ink rule; both use `--edge` boundaries and
  tabular values. Preview → confirm renders the echoed command as monospace text, never as decoration.
- **Legend:** shared footer with the state chips (now including the neutral verdict chip) on every
  page.
- **Loading/error/empty:** skeleton panels while a page endpoint is pending; empty states that say
  what will appear; unmeasured numeric fields render `null` with `status: not_measured` (never a
  plausible fabricated number, observation #107); a failed classifier or inference backend shows a
  state chip, not a fabricated result.
- **Motion:** 150–250ms state transitions; the SSE LIVE ring is the only pulsing element;
  `prefers-reduced-motion` disables it; no orchestrated load sequence.
- **Responsive (structural, not fluid type):** below ~900px the rail becomes a top strip, the KPI
  band goes to two columns and the pulse band stacks; the details table and settings/results split
  scroll horizontally rather than shrinking text. Axes never fall below 11px.
- **Accessibility:** preserve non-colour cues and focus rings; every interactive control has
  default / hover / focus / active / disabled / loading / error states; `<title>`/`aria-label` on charts.

### 5.4 Signatures carried / deliberately dropped

**Carried:** the numbered rail and right-aligned state idiom from the data-grid direction; the large
type scale, hairline rules, whitespace and cool-paper/dark-ink pairing from the editorial direction;
the details table; fixed-weight typography; tabular numbers; shape + hue + word state chips.

**Dropped:** the reticle cockpit panels, scanline texture and cyan-on-black instrument chrome from
the superseded direction; the NEXUS identity; the eight-GPU cluster; invented scores and run IDs;
the literal mockup HTML and all five supplied palettes as verbatim token sets.

---

## 6. Hard requirements — acceptance checklist

Every item is an acceptance condition; the critique (17/40 Poor) is the baseline. These bind in
both modes and on all ten pages, including the new workflow and inference pages.

1. **All UI boundaries ≥ 3:1 in both modes.** Nine incumbent pairs failed; one measured edge token
   per mode clears every surface it borders.
2. **State-differentiated markers.** Shape + hue + word; DOWN is never a cyan dot. The new verdict
   chip is neutral with a check/cross shape, not a hue borrowed from health/fault.
3. **One meaning per hue** in each mode: accent live/selected/focus, emerald up, amber in-flight/stale,
   rose down/fault/destructive, violet baseline. No hue reused for GPU tenancy, alloc/reserved, or
   VLM verdicts.
4. **Real `--baseline` on pinned baseline rows** (violet stripe + chip). Candidate rows have no
   hue-tinted background; their markers still carry their one-meaning hue.
5. **Restrained accent.** No scanline, no scattered accents; the accent marks live/selected/focus only.
6. **Visible legend** in the shared footer on every page and in both modes.
7. **Chart axis text ≥ 9px**, specified at 11px, with container-sized `viewBox`.

Also retained: `color-scheme` declared per mode, reduced-motion support, non-colour status cues,
legible tabular metrics.

---

## 7. Architecture and file layout

```
dashboard/
  app.py                         # + ten page routes; existing API routes unchanged; + §7.1 routes
  static/
    index.html                   # Overview /
    progress.html                # /progress
    crop-verification.html       # /crop-verification
    annotation.html              # /annotation
    classifier/results.html      # /classifier/results
    classifier/analysis.html     # /classifier/analysis
    inference.html               # /inference
    export.html                  # /export
    logs.html                    # /logs
    controls.html                # /controls
    css/tokens.css               # light :root + [data-theme="dark"] overrides
    css/shell.css                # rail, header, KPI band, pulse band, details table, legend, states
    js/shell.js                  # one EventSource, status/GPU/nav, mode toggle, legend, helpers
    js/pages/{overview,progress,crop_verification,annotation,results,analysis,inference,export,logs,controls}.js
    fonts/                       # self-hosted Space Grotesk + JetBrains Mono woff2
  settings.py                    # allowlisted settings store + validation (dashboard/settings.json)
  workflows.py                   # server-side run registry + preview/execute for batch jobs
  inference.py                   # crop + full-image inference adapters; provenance + hashes
  exporters.py                   # repo-rooted JSON/CSV/Markdown export builders
tests/
  (existing dashboard tests, unchanged in intent) + new tests for §7.1 endpoints
```

Existing API modules keep their contracts; `app.py` gains ten page routes serving the files above
and the `/` route keeps its health fallback; `/static` is already mounted.

### 7.1 New endpoint surface

| Method + path | Purpose | Backing |
|---|---|---|
| `GET /api/settings/{workflow}` | Read allowlisted settings for `crop-verification`, `annotation`, `classifier`, `inference` | `dashboard/settings.py` |
| `POST /api/settings/{workflow}` | Validate and persist allowlisted fields | `dashboard/settings.py` |
| `POST /api/workflows/{name}/preview` | Echo exact argv, checks and SHA-256 for a batch run | `dashboard/workflows.py` |
| `POST /api/workflows/{name}/execute` | Run only after hash match and `confirm: true` | `dashboard/workflows.py` |
| `POST /api/infer/crop` | One crop + class + prompt mode → VLM verdict | `dashboard/inference.py` |
| `POST /api/infer/full` | One image + selected classes → `bbox_2d` + label rows and crops | `dashboard/inference.py` |
| `POST /api/export/preview` | Column set, row count, destination for an export | `dashboard/exporters.py` |
| `POST /api/export` | Write the export inside the repo-rooted export directory | `dashboard/exporters.py` |

### 7.2 Backend safety contract (binding for every new endpoint)

- **No client-supplied commands.** Every run resolves through a server-side allowlist registry in
  `workflows.py`; the client sends an action name and allowlisted option values only. This extends
  the existing rule that "the command always comes from the server-side allowlist, never from the
  client payload" (`actions.py`).
- **Path containment.** Every path option is resolved under a repo-rooted allowlisted subtree
  (`Datasets/`, `reports/`, `configs/`, `dashboard/`); traversal and absolute client paths are refused
  with 400 before any filesystem access.
- **Value allowlists.** URL, model, class, stage, gate, prompt mode, box rule and discriminator
  wording are checked against explicit allowlists derived from `config.py` and the CLI choices.
  Defaults come from config, never from the client.
- **Run safety.** Preview returns the exact command, guardrail checks and SHA-256; execute requires
  the hash plus `confirm: true`; hash mismatch or missing confirm fails closed. The GPU owner guard
  from `app.py` is reused for anything that can touch the GPU box. Audit events are appended for
  preview, refusal and execution.
- **Inference honesty.** No endpoint fabricates a measurement. Unmeasured fields are `null` with
  `status: not_measured`; every inference row carries model, endpoint and prompt/discriminator
  SHA-256 provenance. A failed backend returns a state chip, not a plausible answer (observation #107).
- **Export containment.** Format is allowlisted (`json`, `csv`, `md`); destination is confined to a
  repo-rooted export directory; preview must be confirmed before writing; no source rows are invented.
- **No SSH on the request path**, loopback binding only, blocking I/O off the ASGI event loop via
  `asyncio.to_thread`, same as the existing stream. Real inference calls the configured vLLM endpoint
  only when the operator explicitly executes a preview-confirmed request.
- **Existing behaviour unchanged.** `/api/actions/*`, `/api/stream`, `/api/state`, `/api/progress`,
  `/api/metrics`, `/api/curve`, `/api/charts`, `/api/classifier`, `/api/logs` and `/api/events` keep
  their current request/response shapes and fail-closed semantics.

---

## 8. Verification strategy (hermetic)

1. `python -m pytest tests -q -k dashboard` — all dashboard tests green; no real subprocess/GPU/SSH.
2. `python -m pytest tests -q` — full suite green.
3. `node --check` on `js/shell.js` and each `js/pages/*.js`.
4. Pure-math contrast check of **both** token sets: every UI boundary ≥3:1 on all four surfaces, and
   every state marker has a distinct shape, including the new neutral verdict chip. No browser needed.
5. Source/network check: each page module references only its §4 endpoints; exactly one
   `EventSource('/api/stream')` exists; mode toggle writes only `data-theme` and `localStorage`.
6. New endpoint tests: allowlist refusal for unknown workflow/action/format; path-traversal refusal;
   preview-hash and `confirm: true` enforcement; GPU guard reuse; `null + not_measured` for absent
   metrics; export destination containment; provenance fields present on every inference row. All
   subprocess and HTTP calls mocked; no real GPU/SSH/network.
7. Browser check: start uvicorn on `127.0.0.1:8123`, then `python tests/dashboard_browser_check.py`.
   `/api/stream` is endless SSE — wait on rendered selectors, never `networkidle`. Chromium:
   `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`.
   Verify all ten routes in **both** modes: details table present, legend visible, DOWN not cyan,
   baseline violet only on results, verdict chip neutral, mode persistence across reload, axes
   legible at 1280px and 1440px+, settings/results split scrolls rather than shrinking text.

---

## 9. Risks and trade-offs

- **Two modes to maintain:** both token sets must pass the same checks and stay in sync; enforced by
  the dual-mode contrast test in §8 item 4.
- **Self-hosted fonts:** sourcing `woff2` files is the only asset dependency; the system-stack
  fallback must be reported, not hidden behind a CDN.
- **Editorial density:** the big type and whitespace are authored for 1200px+; below ~900px the
  composition collapses structurally rather than shrinking type — accepted trade-off.
- **Static multi-page:** navigation reloads the shell and reopens the single SSE connection; accepted
  for no-router simplicity. The mode attribute is applied before stylesheets to avoid a flash.
- **Mockup temptation:** reference screens contain plausible but fictional data; keep labels real or
  mark illustrative values explicitly.
- **New backend surface:** the §7.1 endpoints are the largest new risk. The §7.2 contract (server-side
  allowlists, path containment, preview + hash + confirm, fail-closed refusals, audit events) is the
  mitigation and is a hard acceptance condition, not guidance.
- **Inference is operator-triggered:** no background or automatic inference is added; ad-hoc requests
  go only to the configured vLLM endpoint and only after explicit action.
- **Settings persistence:** `dashboard/settings.json` is a dashboard-local store; it does not rewrite
  `config.py` or the CLI configs, so a CLI run and a UI run can diverge. The preview echo shows the
  exact resolved values each time so the divergence is visible.

---

## 10. Next step

This expanded spec awaits the owner's review. After approval, invoke `writing-plans` to create the
implementation plan (including the DESIGN.md update for the committed light/dark world). Until then:
no UI code, no `frontend-design`, no push/PR.

# Design — Dashboard redesign: six-page instrument console

**Date:** 2026-11-26 · **Status:** Design approved in companion; written spec pending owner review
**Repo:** `G:/Project/Insite/Auto_annotate`, branch `main`

**Approval evidence:** brainstorming visual companion session
`G:/Project/Insite/Auto_annotate/.superpowers/brainstorm/session-20261126-123501`.
Design section 1 (six-page map) approved earlier; design section 2 (visual direction) approved
2026-11-26 via companion page `content/visual-direction-impeccable.html`, browser event
`{"choice":"approve"}` and terminal reply `a`. The direction shown there is the contract below.

---

## 1. Context and goal

The operator's wording: *"conduct any task, see progress, performance compare and check previous
result. In a nutshell, do anything possible with my current workflow on the web."*

The current home page stacks eight sections (status, GPU, KPIs, progress, dial chart, logs,
controls, and a model-comparison panel with two tables, PR curves, confusion matrices, latency and
VRAM). The owner rejected that congestion, especially the charts. This redesign splits the views
across six pages and replaces the visual world. Product truth — endpoints, data labels, fail-closed
action behaviour — is unchanged.

**Evidence used:** `docs/handoffs/2026-11-26-dashboard-redesign-context.md`, `PRODUCT.md`,
`.impeccable/critique/2026-11-26T08-34-51Z__dashboard-static-index-html.md` (17/40 Poor),
the five Stitch mockup screens and their `code.html`, `dashboard/static/{index.html,styles.css,app.js}`,
and `dashboard/app.py`. Task-observer observations #108, #109 and #110 were applied: show the real
mockup artefacts as reference, treat implemented token values as evidence over prose token docs,
and design a fresh direction rather than tracing a replica or reducing the language to a token list.

---

## 2. Locked decisions (owner-approved — not open for redesign)

| # | Decision | Choice |
|---|---|---|
| 1 | Home page | **Option B:** shared status + GPU strip, four KPIs (stage, frames %, tok/s, ETA), **one** throughput sparkline, **one** progress bar, navigation cards. No logs, controls or classifier charts on home. |
| 2 | Page map | Six pages (table in §4). |
| 3 | Scope | Split **and** visual redesign; panel polish is in scope, not only navigation. |
| 4 | Technical approach | Static multi-page HTML + shared JS modules; six FastAPI routes; **no client-side router, no Jinja2**. |
| 5 | Transport | One `/api/stream` connection shared by the shell; each page fetches only its own endpoints. Backend contracts and fail-closed behaviour unchanged. |
| 6 | Mockups | Stitch screens are **reference only**. Use Impeccable to design; do not copy the mockup HTML literally. |
| 7 | Palette authority | The critique's seven findings are hard requirements (§6). Both the spec palette (`#0c141e` / `#00d2ff`) and the mockup implementation palette (`#080c13` / `#06b6d4`) were measured and **neither is adopted verbatim** (§5). |

### Direction contract (Impeccable new-work, recorded before build)

- **THESIS:** An operator console that can be read in one glance and acted on only through
  preview → confirm. It refuses both the "every panel on the home page" status dump and the
  decorative cyan-on-near-black look that made nine boundaries invisible.
- **OWN-WORLD:** Four measured dark surfaces and one measured reticle edge; Space Grotesk for UI,
  JetBrains Mono for every number; 1px corner reticles, panel headers with a right-aligned state
  chip, a top key/value telemetry strip and a status footer carrying a visible legend. Five hues,
  each with exactly one meaning.
- **STORY:** The operator sees one pulse, knows what is running and where, jumps to the one page
  that holds the needed detail, and never triggers an action without seeing the exact command first.
- **FIRST VIEWPORT:** Left rail (brand, session station, six nav items, stream/GPU foot); top
  telemetry chips; `OVERVIEW` header; four KPIs; progress bar + one sparkline side by side; five
  jump cards; footer legend with state shapes.
- **FORM:** "Rebuilt instrument console" — owner-pinned direction, no concept roll; staging =
  approved Option A with measured contrast (companion choice A). Denser variant (B) and neutral
  graphite (C) were offered and not chosen.

---

## 3. Goals / non-goals

**Goals**

1. Split the eight home sections across six coherent pages; home becomes a pulse, not an inventory.
2. Replace the incumbent palette with a measured, state-differentiated visual system that passes
   the seven hard requirements in §6.
3. Keep one shared shell and one SSE connection across all pages; page modules fetch only their
   own endpoints.
4. Preserve every existing backend contract, allowlist, guard and audit behaviour byte-for-byte in
   meaning; add only page-serving routes.
5. Keep verification hermetic: mocked subprocesses, loopback-only servers, no real GPU/SSH actions.

**Non-goals**

- No new API contracts, no recomputation of authoritative metrics, no writes to the classifier
  harness. No changes to `dashboard/{state,metrics,charts,classifier,actions,events}.py` are
  required by this design.
- No client-side routing, no Jinja2, no framework, no chart library, no CDN requests.
- No invented product facts: no NEXUS branding, no 8-GPU cluster, no fabricated baseline scores,
  run IDs, Wilson values or latency numbers. Illustrative values in mockups are clearly labels.
- No touch of `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, chapter/report markdown,
  `dashboard/events.jsonl`, `.planning/*`, `.scratch/*` (except reading), or the classifier harness.
- No push or PR without explicit owner approval. Commits are file-scoped (`git add <named files>`).

---

## 4. Page map and per-page fetches

| Page | Route | Static file | Page-owned fetches (besides shared SSE) |
|---|---|---|---|
| Overview | `/` | `dashboard/static/index.html` | `/api/progress` (pulse: KPI frames %, tok/s, ETA and the one sparkline) |
| Progress | `/progress` | `dashboard/static/progress.html` | `/api/progress`, `/api/metrics`, `/api/curve`, `/api/charts` |
| Classifier Results | `/classifier/results` | `dashboard/static/classifier/results.html` | `/api/classifier`, `/api/events` |
| Classifier Analysis | `/classifier/analysis` | `dashboard/static/classifier/analysis.html` | `/api/classifier`, `/api/metrics`, `/api/charts`, `/api/curve` |
| Logs | `/logs` | `dashboard/static/logs.html` | `/api/logs`, `/api/events` |
| Controls | `/controls` | `dashboard/static/controls.html` | `/api/state`, `/api/actions/preview`, `/api/actions/execute` |

Shared shell (all six): server status, GPU snapshot, lock state and SSE health from `/api/stream`;
navigation, session station, telemetry strip and footer legend. Each page load opens exactly one
`EventSource`; there is no second stream and no polling duplication. Existing `/api/status` is
used only for a health probe if needed, not as a second live feed.

### Page contents

- **Overview** — §2 decision 1, exactly. Four KPI definitions shown on click (stage, frames %,
  tok/s, ETA). One progress bar and one 60s throughput sparkline. Five jump cards to other pages.
  These home-only interactions live in `js/pages/overview.js`; all shell behaviour stays in `shell.js`.
- **Progress** — full live progress: frames, tokens, latency, errors/quarantine, tile accounting,
  last frame and last write; progress bars; dial curve with Wilson band. Charts live in their own
  tiles, never on home.
- **Classifier Results** — primary and secondary score tables, pinned baseline row, in-flight
  rows, run progress (seeds/epochs), provenance and caveats. This is where `--baseline` is used.
- **Classifier Analysis** — PR curves, pooled and per-site confusion, latency, peak vs reserved
  VRAM. Each chart in its own tile with ≥11px axis text.
- **Logs** — filterable tailed log pane (level chips, pause/resume, clear buffer) plus run history.
- **Controls** — stage selection, allowlisted actions, preview → confirm modal echoing the exact
  command, one-shot GPU refresh, gate paths (display-only), audit trail.

---

## 5. Visual system

### 5.1 Palette — measured, not inherited

Both supplied palettes fail the 3:1 non-text boundary rule with their own tokens:

| Source | Token | Measured | Verdict |
|---|---|---|---|
| Spec `DESIGN.md` | bright `#323a45` on surface `#0c141e` | 1.61:1 | rejected |
| Mockup `code.html` | line `#1e293b` on surface `#080c13` | 1.34:1 | rejected |
| Mockup `code.html` | outline `#475569` on surface `#080c13` | 2.58:1 | rejected |
| Incumbent `styles.css` | line `#263643` on background `#0a0f14` | 1.55:1 | rejected |

Derived contract (values measured as WCAG ratios against the four surfaces):

| Token | Value | Measured | One meaning |
|---|---|---|---|
| `--page` | `#070b11` | darkest stage | shell background |
| `--surface` | `#0d1420` | panel layer | panels |
| `--raised` | `#151f2d` | row/chip layer | rows, chips, inset wells |
| `--high` | `#1d2939` | selected row layer | active nav, selected rows |
| `--edge` | `#6b7d91` | **4.66 / 4.36 / 3.92 / 3.48 : 1** on page/surface/raised/high | **every** UI boundary |
| `--text` | `#e2e8f0` | 15.0:1 on surface | primary text and numbers |
| `--dim` | `#94a3b8` | 7.2:1 on surface | labels, captions, chart axes (11px) |
| `--cyan` | `#22d3ee` | 10.2:1 | live data, selected item, focus ring — nothing else |
| `--emerald` | `#34d399` | 9.6:1 | UP / healthy only |
| `--amber` | `#fbbf24` | 11.1:1 | IN-FLIGHT / stale past `STALE_AFTER_S = 300` only |
| `--rose` | `#fb7185` | 6.9:1 | DOWN / fault / destructive only |
| `--violet` | `#a78bfa` | 6.8:1 | BASELINE — pinned reference rows only |

No secondary edge token: every structural line uses `--edge`, so no boundary falls below 3:1.
No scanline texture. No decorative accents. The five hues are used only where their one state exists.

**Fonts:** the intended faces are Space Grotesk (UI/display) and JetBrains Mono (all numbers,
hashes, latency, scores). To honour the standing "no CDN, no external fonts" decision, both faces
are **self-hosted** as local `woff2` files under `dashboard/static/fonts/` with `@font-face`;
no network request is made. If the files cannot be sourced during implementation, fall back to a
system geometric-sans + monospace stack and flag that deviation to the owner rather than silently
switching to a CDN. Fixed rem scale (no fluid `clamp` headings), tabular numerals throughout.

### 5.2 State vocabulary — one meaning per hue, shape as well as colour

| State | Marker | Hue | Word always present |
|---|---|---|---|
| UP / healthy | filled circle | emerald | `UP` |
| IN-FLIGHT | triangle | amber | `IN-FLIGHT` |
| DOWN / fault | diamond with slash | rose | `DOWN` |
| LIVE | pulsing ring (the **only** animated element) | cyan | `LIVE` |
| SELECTED / FOCUS | static 2px border/outline (never the pulsing ring) | cyan | `SELECTED` |
| LOCKED / restricted | hollow square | `--edge` (neutral) | `LOCKED` / `RESTRICTED` |
| BASELINE | left row stripe + chip | violet | `BASELINE · PINNED` |

- GPU tenancy uses the neutral `LOCKED`/`RESTRICTED` marker plus text — **not** red/green.
- VRAM allocation vs reserved uses segment length + text labels; live allocated capacity may use
  cyan, the reserved reference uses `--dim` with a hatch, so hue never carries two meanings.
- Amber for staleness applies only when a cached snapshot's `age_s` exceeds `STALE_AFTER_S = 300`
  (5 minutes, defined in `shell.js`; **no backend change**), with the age in seconds shown beside
  the marker. A fresh in-flight job is never labelled stale.
- Hover changes surface/border neutrally; selection and focus use cyan. They are never the same cue.
- All action buttons share one shape and type treatment; destructive actions use a rose border/text,
  not the green used everywhere in the incumbent.
- Chart data line is cyan; Wilson band is a **dashed `--dim` line + translucent `--dim` fill**, not
  the data hue at a different alpha. Chart axis text is 11px and the SVG `viewBox` width is sized
  to the container at render time (1 SVG unit = 1 CSS px) so scaling never shrinks the text.

### 5.3 Composition and behaviour

- **Shell:** left rail 232px (brand reticle, session station, six nav items, stream/GPU foot),
  top key/value telemetry strip, canvas, status footer with the visible legend.
- **Panel header idiom:** 9px reticle (1px `--edge` border, 2px cyan top-left tick) + uppercase
  10px micro-label + right-aligned state chip. Used on every panel.
- **Home:** four KPI cards (only the live stage carries a cyan tick), progress bar, one sparkline,
  five jump cards. KPI click reveals a one-line definition inline — no modal.
- **Loading/error/empty:** skeleton panels while a page endpoint is pending; empty states say what
  the view will show once data exists; unmeasured numeric fields render `null` with an explicit
  `status: not_measured` reason (never a plausible fabricated number, per observation #107).
  A failed classifier backend renders a state chip, not a red error banner.
- **Motion:** 150–250ms state transitions only; no orchestrated load sequence; the SSE ring is the
  only pulsing element; `prefers-reduced-motion` disables it.
- **Responsive (structural, not fluid type):** below ~1100px the rail becomes a top strip; below
  ~640px tables stack and cards go single-column. Axes never shrink below 11px.
- **Accessibility:** preserve incumbent non-colour cues and focus rings; every interactive control
  has default / hover / focus / active / disabled / loading / error; `<title>`/`aria-label` on charts.

### 5.4 Signatures carried from the mockups / deliberately dropped

**Carried:** 1px reticle with a restrained cyan tick; panel header idiom; top telemetry chip strip;
persistent status footer rail; fixed-weight Space Grotesk + JetBrains Mono; dense multi-column
composition and tabular numbers.

**Dropped:** the NEXUS identity, the eight-GPU cluster, invented benchmark scores and run IDs, the
scanline texture, the five-spec-accent semantic overload, and the literal `code.html` layout.

---

## 6. Hard requirements — acceptance checklist

Every item is an acceptance condition for the implementation; the critique (17/40 Poor) is the baseline.

1. **All UI boundaries ≥ 3:1.** Nine incumbent pairs failed; the new `--edge` is measured against
   all four surfaces and is the only structural line token.
2. **State-differentiated status markers.** No cyan dot for DOWN; shape + hue + word for each state.
3. **One meaning per hue.** Cyan live/selected/focus, emerald up, amber in-flight/stale, rose
   down/fault/destructive, violet baseline; no hue reused for GPU tenancy or alloc/reserved.
4. **Real `--baseline` on pinned baseline rows** (violet stripe + chip). Candidate rows have no
   hue-tinted background; their state markers still carry their one-meaning hue.
5. **Restrained accent.** No scanline, no ~13 cyan accents; cyan only for live/selected/focus.
6. **Visible colour legend** in the shared footer rail on every page.
7. **Chart axis text ≥ 9px**, specified at 11px; viewBox sized to container so text never scales down.

Also retained from the incumbent: `color-scheme: dark`, reduced-motion support, non-colour status
cues, and legible tabular metrics.

---

## 7. Architecture and file layout

```
dashboard/
  app.py                         # + six page routes (FileResponse); API routes unchanged
  static/
    index.html                   # Overview /
    progress.html                # /progress
    classifier/results.html      # /classifier/results
    classifier/analysis.html     # /classifier/analysis
    logs.html                    # /logs
    controls.html                # /controls
    css/tokens.css               # measured tokens + reset + @font-face
    css/shell.css                # rail, telemetry strip, panel header, footer legend, components
    js/shell.js                  # one EventSource, status/GPU/nav, legend, shared helpers
    js/pages/{overview,progress,results,analysis,logs,controls}.js
    fonts/                       # self-hosted Space Grotesk + JetBrains Mono woff2
tests/
  (existing dashboard tests, unchanged in intent)
```

Existing API modules (`state.py`, `metrics.py`, `charts.py`, `classifier.py`, `actions.py`,
`events.py`, `logs.py`, `config.py`) keep their contracts. `app.py` gains six page routes that
serve the files above; the `/` route keeps its health fallback. `/static` is already mounted.

Backend rules that must not change: allowlisted actions only; preview returns the exact command,
guardrail results and preview SHA-256; execute requires that hash plus `confirm: true`; gates are
display-only; GPU refresh is a single user-triggered action; SSE polling stays off the ASGI loop
via `asyncio.to_thread`; no SSH on the polling path; loopback binding only.

---

## 8. Verification strategy (hermetic)

1. `python -m pytest tests -q -k dashboard` — all dashboard tests green; no real subprocess/GPU/SSH.
2. `python -m pytest tests -q` — full suite green.
3. `node --check` on `js/shell.js` and every `js/pages/*.js`.
4. A pure-math check that every UI boundary token is ≥ 3:1 against each surface it borders, and
   that no status state reuses the same marker shape/hue. No browser needed for this check.
5. Source/network check that each page module references only its §4 endpoints and that exactly one
   `EventSource('/api/stream')` exists in the shared shell.
6. Browser check: start uvicorn on `127.0.0.1:8123`, then `python tests/dashboard_browser_check.py`.
   `/api/stream` is endless SSE — wait on rendered selectors, never `networkidle`. Chromium:
   `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`.
   Verify the six routes render, the legend is visible on each, DOWN is not cyan, and axis text is
   legible at 1280px and at 1440px+.

---

## 9. Risks and trade-offs

- **Density at 1280px:** the instrument register is authored for 1440px+; the rail collapses and
  secondary panes stack on smaller screens rather than shrinking type — accepted trade-off.
- **Self-hosted fonts:** sourcing `woff2` files is the only asset dependency; if unavailable, the
  system-stack fallback must be reported, not hidden behind a CDN.
- **Static multi-page:** page navigation reloads the shell and reopens the single SSE connection;
  accepted because it buys no-router simplicity and matches the locked approach.
- **Mockup temptation:** the reference screens contain plausible but fictional data; implementation
  must keep labels real or explicitly mark illustrative values.

---

## 10. Next step

This spec awaits the owner's review. After approval, invoke `writing-plans` to create the
implementation plan. Until then: no UI code, no `frontend-design`, no push/PR.

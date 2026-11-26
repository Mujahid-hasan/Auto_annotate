# Design — Dashboard redesign: editorial instrument console (light + dark)

**Date:** 2026-11-26 · **Status:** Visual direction reopened and re-approved; written spec pending owner review
**Repo:** `G:/Project/Insite/Auto_annotate`, branch `main`

**Approval evidence:** brainstorming visual companion session
`G:/Project/Insite/Auto_annotate/.superpowers/brainstorm/session-20261126-123501`.
Section 1 (six-page map) approved earlier. Section 2 was reopened at the owner's request after a
five-direction wide-net round; the owner chose **variant A, Editorial Grid, in both light and dark**.
Winner files: `content/narrow-1-editorial-grid.html` and `content/dark-1-editorial-grid.html`.
The earlier instrument-cockpit direction in commit `8e487f3` is **superseded** by this document.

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
and `dashboard/app.py`. Task-observer observations #108, #109, #110 and #114 were applied: show real
mockup artefacts as reference, treat implemented tokens as evidence over prose token docs, design
rather than trace or reduce to tokens, and never present recolours as if they were alternative designs.

**Reopen history:** the first visual direction (dark reticle cockpit) and a five-palette "option" set
were rejected as too similar to the mockups and to each other. A genuine five-direction round then
produced five distinct dashboard designs; the owner selected #5's light editorial language fused
with #3's table-first structure, then requested a dark counterpart. The narrowing round produced
three body variants of that fusion; the owner chose variant A in both modes.

---

## 2. Locked decisions (owner-approved)

| # | Decision | Choice |
|---|---|---|
| 1 | Home page | **Option B:** shared status + GPU strip, four KPIs (stage, frames %, tok/s, ETA), **one** throughput sparkline, **one** progress bar, navigation cards. No logs, controls or classifier charts on home. |
| 2 | Page map | Six pages (table in §4). |
| 3 | Scope | Split **and** visual redesign; panel polish is in scope. |
| 4 | Technical approach | Static multi-page HTML + shared JS modules; six FastAPI routes; **no client-side router, no Jinja2**. |
| 5 | Transport | One `/api/stream` connection shared by the shell; each page fetches only its own endpoints. Backend contracts and fail-closed behaviour unchanged. |
| 6 | Mockups | Stitch screens are **reference only**; do not copy the mockup HTML. |
| 7 | Palette authority | The critique's seven findings are hard requirements (§6). Both supplied palettes were measured and neither is adopted verbatim. |
| 8 | Visual direction (reopened, final) | **Editorial Grid**: light editorial language + table-first structure, variant A, in **both light and dark** modes with a shell mode toggle and a **teal accent** (blue and indigo accents rejected). Supersedes the dark cockpit direction. |

### Direction contract (Impeccable new-work, recorded before build)

- **THESIS:** An operator console that reads like a well-set instrument ledger — one clear pulse at
  the top, one exact table below. It refuses the chart-stuffed home page and the decorative dark cockpit.
- **OWN-WORLD:** Cool paper and ink in light mode with an exact dark counterpart; large grotesk
  numerals, a numbered left rail, 2px ink rules, hairline table rows, tabular mono for metrics. State
  is a small shape + hue + word chip; one **teal** accent means live/selected/focus. Recognisable with
  all content removed.
- **STORY:** The operator reads four numbers, checks the single pulse, then chooses a destination
  from the details table already knowing what each page holds.
- **FIRST VIEWPORT:** Numbered left rail (01–06); `Overview` heading and one-line lede; status strip;
  four-column KPI band; one ruled band holding the progress bar and sparkline; details table with
  `NO / DESTINATION / WHAT IT HOLDS / STATE`; legend footer.
- **FORM:** "Editorial Grid" — variant A of the narrowing round, chosen by the owner after a
  five-direction reopen; both modes committed, not one as an afterthought.

---

## 3. Goals / non-goals

**Goals**

1. Split the eight home sections across six coherent pages; home becomes a pulse, not an inventory.
2. Replace the incumbent palette with a measured, state-differentiated system that passes §6 in
   **both** light and dark modes.
3. Keep one shared shell and one SSE connection across all pages; page modules fetch only their own endpoints.
4. Preserve every backend contract, allowlist, guard and audit behaviour; add only page-serving routes.
5. Keep verification hermetic: mocked subprocesses, loopback-only servers, no real GPU/SSH actions.

**Non-goals**

- No new API contracts, no recomputation of authoritative metrics, no writes to the classifier
  harness. No changes to `dashboard/{state,metrics,charts,classifier,actions,events}.py` are required.
- No client-side routing, no Jinja2, no framework, no chart library, no CDN requests.
- No invented product facts: no NEXUS branding, no eight-GPU cluster, no fabricated baseline scores,
  run IDs, Wilson values or latency numbers. Mock-up values are illustrative labels only.
- No touch of `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, chapter/report markdown,
  `dashboard/events.jsonl`, `.planning/*`, `.scratch/*` (except reading), or the classifier harness.
- No push or PR without explicit owner approval. Commits are file-scoped (`git add <named files>`).

---

## 4. Page map and per-page fetches

| Page | Route | Static file | Page-owned fetches (besides shared SSE) |
|---|---|---|---|
| Overview | `/` | `dashboard/static/index.html` | `/api/progress` (frames %, tok/s, ETA, the one sparkline) |
| Progress | `/progress` | `dashboard/static/progress.html` | `/api/progress`, `/api/metrics`, `/api/curve`, `/api/charts` |
| Classifier Results | `/classifier/results` | `dashboard/static/classifier/results.html` | `/api/classifier`, `/api/events` |
| Classifier Analysis | `/classifier/analysis` | `dashboard/static/classifier/analysis.html` | `/api/classifier`, `/api/metrics`, `/api/charts`, `/api/curve` |
| Logs | `/logs` | `dashboard/static/logs.html` | `/api/logs`, `/api/events` |
| Controls | `/controls` | `dashboard/static/controls.html` | `/api/state`, `/api/actions/preview`, `/api/actions/execute` |

Shared shell (all six): server status, GPU snapshot, lock state and SSE health from `/api/stream`;
numbered navigation, session meta, status strip and footer legend; the light/dark mode control.
Each page load opens exactly one `EventSource`; there is no second stream and no polling duplication.

### Page contents

- **Overview** — §2 decision 1, exactly. The navigation cards become the **details table**
  (`NO / DESTINATION / WHAT IT HOLDS / STATE`), which is the owner's preferred structure. A small
  note names the violet baseline swatch and points to Classifier Results; the baseline hue is never
  applied to home rows. KPI definitions appear inline on click; no modal. Home-only interactions
  live in `js/pages/overview.js`.
- **Progress** — full live progress: frames, tokens, latency, errors/quarantine, tile accounting,
  last frame and last write; progress bars; dial curve with Wilson band. Charts live in their own
  tiles, never on home.
- **Classifier Results** — primary and secondary score tables, pinned baseline row (violet stripe +
  chip), in-flight rows, run progress (seeds/epochs), provenance and caveats.
- **Classifier Analysis** — PR curves, pooled and per-site confusion, latency, peak vs reserved VRAM;
  each chart in its own tile with ≥11px axis text.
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

Teal is distinguishable from the emerald UP marker by hue and, in every state chip, by shape and word;
state markers never rely on hue alone.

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

- **Shell:** numbered left rail ~206px — brand, six nav rows (`01`–`06`) with right-aligned state,
  session meta foot; mode toggle lives here. Main canvas runs right of it.
- **Editorial header:** eyebrow, `Overview` heading at ~46px (tight tracking), one-line lede limited
  to ~62ch. A thin status strip follows, with state marker + words.
- **KPI band:** four columns, 2px ink top rule, 1px hairline separators, ~34px tabular numerals;
  only the live stage carries the accent colour.
- **Pulse band:** one bordered band split ~1.5fr / 1fr — progress bar left, single 60s sparkline
  right. No axes on the sparkline; the full charts on other pages have 11px axes.
- **Details table:** `NO / DESTINATION / WHAT IT HOLDS / STATE`, 2px ink header rule, 1px `--edge`
  row rules, five rows for pages 02–06. This is the owner's preferred "detail info" element and the
  primary way to leave the Overview.
- **Baseline note:** violet swatch + text explaining that pinned baseline rows live on Classifier
  Results. Baseline is never used as decoration on home.
- **Legend:** shared footer with the five state chips on every page.
- **Loading/error/empty:** skeleton panels while a page endpoint is pending; empty states that say
  what will appear; unmeasured numeric fields render `null` with `status: not_measured` (never a
  plausible fabricated number, observation #107); a failed classifier backend shows a state chip.
- **Motion:** 150–250ms state transitions; the SSE LIVE ring is the only pulsing element;
  `prefers-reduced-motion` disables it; no orchestrated load sequence.
- **Responsive (structural, not fluid type):** below ~900px the rail becomes a top strip, the KPI
  band goes to two columns and the pulse band stacks; the details table scrolls horizontally rather
  than shrinking its text. Axes never fall below 11px.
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

Every item is an acceptance condition; the critique (17/40 Poor) is the baseline.

1. **All UI boundaries ≥ 3:1 in both modes.** Nine incumbent pairs failed; one measured edge token
   per mode clears every surface it borders.
2. **State-differentiated markers.** Shape + hue + word; DOWN is never a cyan dot.
3. **One meaning per hue** in each mode: accent live/selected/focus, emerald up, amber in-flight/stale,
   rose down/fault/destructive, violet baseline. No hue reused for GPU tenancy or alloc/reserved.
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
  app.py                         # + six page routes (FileResponse); API routes unchanged
  static/
    index.html                   # Overview /
    progress.html                # /progress
    classifier/results.html      # /classifier/results
    classifier/analysis.html     # /classifier/analysis
    logs.html                    # /logs
    controls.html                # /controls
    css/tokens.css               # light :root + [data-theme="dark"] overrides
    css/shell.css                # rail, header, KPI band, pulse band, details table, legend, states
    js/shell.js                  # one EventSource, status/GPU/nav, mode toggle, legend, helpers
    js/pages/{overview,progress,results,analysis,logs,controls}.js
    fonts/                       # self-hosted Space Grotesk + JetBrains Mono woff2
tests/
  (existing dashboard tests, unchanged in intent)
```

Existing API modules keep their contracts; `app.py` gains six page routes serving the files above
and the `/` route keeps its health fallback; `/static` is already mounted. Backend rules unchanged:
allowlisted actions only; preview returns exact command, guardrails and SHA-256; execute requires the
hash plus `confirm: true`; gates display-only; one-shot GPU refresh; SSE polling off the ASGI loop
via `asyncio.to_thread`; no SSH on the polling path; loopback binding only.

---

## 8. Verification strategy (hermetic)

1. `python -m pytest tests -q -k dashboard` — all dashboard tests green; no real subprocess/GPU/SSH.
2. `python -m pytest tests -q` — full suite green.
3. `node --check` on `js/shell.js` and each `js/pages/*.js`.
4. Pure-math contrast check of **both** token sets: every UI boundary ≥3:1 on all four surfaces, and
   every state marker has a distinct shape. No browser needed.
5. Source/network check: each page module references only its §4 endpoints; exactly one
   `EventSource('/api/stream')` exists; mode toggle writes only `data-theme` and `localStorage`.
6. Browser check: start uvicorn on `127.0.0.1:8123`, then `python tests/dashboard_browser_check.py`.
   `/api/stream` is endless SSE — wait on rendered selectors, never `networkidle`. Chromium:
   `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`.
   Verify all six routes in **both** modes: details table present, legend visible, DOWN not cyan,
   baseline violet only on results, mode persistence across reload, axes legible at 1280px and
   1440px+.

---

## 9. Risks and trade-offs

- **Two modes to maintain:** both token sets must pass the same checks and stay in sync; enforced by
  the dual-mode contrast test in §8.4.
- **Self-hosted fonts:** sourcing `woff2` files is the only asset dependency; the system-stack
  fallback must be reported, not hidden behind a CDN.
- **Editorial density:** the big type and whitespace are authored for 1200px+; below ~900px the
  composition collapses structurally rather than shrinking type — accepted trade-off.
- **Static multi-page:** navigation reloads the shell and reopens the single SSE connection; accepted
  for no-router simplicity. The mode attribute is applied before stylesheets to avoid a flash.
- **Mockup temptation:** reference screens contain plausible but fictional data; keep labels real or
  mark illustrative values explicitly.

---

## 10. Next step

This spec awaits the owner's review. After approval, invoke `writing-plans` to create the implementation
plan (including the DESIGN.md update for the committed light/dark world). Until then: no UI code,
no `frontend-design`, no push/PR.

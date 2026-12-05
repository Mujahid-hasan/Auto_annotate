---
target: incumbent dashboard colour palette (dashboard/static/index.html)
total_score: 17
max_score: 40
na_heuristics: 
p0_count: 2
p1_count: 3
timestamp: 2026-11-26T08-34-51Z
slug: dashboard-static-index-html
---
# Critique — incumbent dashboard colour palette

Method: dual-agent (A: ses_de90651acffeEhyshsNg0Yg9qQ · B: ses_de90651abffeAZNHBd13Ympopf)

## Design Health Score

| # | Heuristic | Score | Key issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 2 | `.pill::before` is the same cyan dot for UP, DOWN and LOCKED; text labels exist but the colour channel carries no state. |
| 2 | Match System / Real World | 2 | Green/red mean health on KPIs, GPU ownership on tiles, alloc/reserved on VRAM bars; amber means both running and stale. |
| 3 | User Control and Freedom | 2 | All ten action buttons, including stop/cancel/release, share one hard-coded green. |
| 4 | Consistency and Standards | 1 | Two focus colours, hard-coded button colours beside tokenised status colours, inverted `--surface-2`, nine sub-3:1 UI boundaries. |
| 5 | Error Prevention | 2 | Restricted GPU red + "NEVER touched" is useful; destructive actions have no danger colour. |
| 6 | Recognition Rather Than Recall | 2 | The functional legend exists only as a CSS comment; no in-UI legend. |
| 7 | Flexibility and Efficiency of Use | 2 | Selection and hover both render as the same cyan border. |
| 8 | Aesthetic and Minimalist Design | 1 | ~13 cyan accents plus a scanline texture; uniform accent inflates the congestion the owner already rejected. |
| 9 | Error Recovery | 2 | Stall red + "STALLED" works; classifier `unavailable` renders as a red error. |
| 10 | Help and Documentation | 1 | No visible explanation of the colour vocabulary. |
| **Total** | | **17/40** | **Poor — substantial rework** |

All ten heuristics apply to this Operate surface; no n/a used.

## Design Specificity Verdict

**LLM assessment:** Mostly category-interchangeable with a thin veneer of product intent. The `:root` legend (cyan = instrument, green = up, amber = in-flight, red = down, slate = baseline) is a real attempt to author a language, and `--flight` and `--baseline` are genuinely domain-specific names. But `--baseline` is declared once and never used, `--flight` is reused for stale snapshots, and `--up`/`--down` are overloaded for GPU ownership and VRAM allocation. What ships is generic cyan-on-near-black.

**Deterministic scan:** Detector returned exit 0 and `[]` — zero findings. Control run proved it still exits 0 with `[]` for a missing file, but produced no warning here, so it loaded the markup; no config overrides or disable comments exist. The static detector cannot resolve `var()` tokens and its contrast rule is text-only, so it structurally cannot see the nine failing UI-boundary pairs. This is pattern-clean, not visually clean: zero findings describe the analyzer's reach, not the interface's quality. Both assessments independently found `--baseline` defined but never referenced.

**Visual overlays:** Mutable injection succeeded (probe element visible, computed background `rgb(76,201,240)`), but the in-page detector did not run: URL scanning needs puppeteer (not installed), the browser script path is outside workspace roots, and filesystem read is denied for that path. No user-visible overlay is claimed.

## Overall Impression

The text is legible and the tokens are disciplined, but the colour system does not rank urgency. It tells the operator "everything is nominal" on the most-glanced strip, makes panel boundaries nearly invisible, and spends its limited accent budget on decoration instead of the baseline comparison the tool exists to perform.

## What's Working

1. **Token discipline** — `:root` semantic tokens, `color-scheme: dark`, and a reduced-motion block are unusual rigour for a local single-operator tool.
2. **Text contrast is not the problem** — all 18 measured text pairs pass 4.5:1, ranging 5.395:1 to 15.321:1; 12px monospace with tabular numerals scans well.
3. **Non-colour cues are really present** — B verified status words in pills, explicit GPU-ownership labels, text-labelled reference lines, `<title>` tooltips and `aria-label` on charts. The palette is not relying on colour alone; it is wasting the colour channel.

## Priority Issues

### [P0] The status strip's colour channel lies
**Why it matters:** `renderStatus()` emits UP, DOWN, LOCKED and SSE live as `.pill` elements; `.pill::before` is always `var(--accent)`. A DOWN pill literally glows the nominal instrument cyan. Text labels prevent a WCAG colour-only failure, but a lone operator scanning the strip gets no triage signal and an actively misleading one.
**Fix:** Add `data-state` per pill (`up|down|locked|live`) and map `--up`/`--down`/`--baseline`/`--accent` to the marker; vary marker shape as well as hue. Suggested command: `$impeccable colorize`.

### [P0] Panel and control boundaries fail non-text contrast
**Why it matters:** B measured nine UI-boundary pairs below the 3:1 requirement of WCAG 1.4.11: `--line #263643` is 1.550:1 on page bg, 1.416:1 on `--surface`, 1.482:1 on `--surface-2`; `--line-soft #1b2833` is 1.170:1/1.225:1; panel surface is 1.095:1 against the page; `--surface-2` is 1.046:1; the green button border is 2.619:1 against its own fill. The panels and wells that structure the home page are effectively invisible as shapes, leaving only text floating on near-black.
**Fix:** Raise `--line` to at least 3:1 against every surface it borders; either raise `--line-soft` similarly or remove those dividers; make `--surface` visibly distinct from bg or give panels a real perimeter; raise the button border to 3:1. Suggested command: `$impeccable audit`, then `$impeccable colorize`.

### [P1] One hue carries three incompatible meanings
**Why it matters:** Operators learn green/red as health from stall metrics and badges, then see red for a GPU that is merely not theirs, green for one that is, amber for both running jobs and stale data, and green+amber again for alloc/reserved VRAM. `--baseline` is the only unused token; the legend lives in a source comment.
**Fix:** Split by dimension: `--restricted`/`--owned` for GPU tenancy, `--stale` applied only past a threshold, `--alloc`/`--reserved` using hue plus the length encoding already present; add a compact visible legend. Suggested command: `$impeccable colorize`.

### [P1] The baseline token is dead — the product's core comparison has no colour
**Why it matters:** Both assessments found `--baseline: #839cad` (styles.css:20) defined and never referenced. Baseline-vs-candidate is the central act of the classifier tables; only a text label and sort order mark it. This is the clearest evidence the palette was not designed for the product's actual job.
**Fix:** Apply `--baseline` to pinned baseline rows and introduce `--candidate` for the others. Suggested command: `$impeccable colorize`.

### [P1] Indiscriminate cyan flattens hierarchy
**Why it matters:** `var(--accent)` appears on pill dots, KPI borders, panel headings, badges, bar fills, chart lines, chart dots, selection, modal border, focus ring and default GPU tiles. When everything is accented, nothing is; combined with the scanline texture and a `--surface-2` that is darker than `--surface`, the page reads as uniformly loud.
**Fix:** Demote most accents to `--line`/`--text-dim`, keep cyan for live data and one unified selection/focus token, delete the scanline, and either flip the two surfaces or rename `--surface-2` to `--surface-inset`. Suggested command: `$impeccable quieter`.

## Persona Red Flags

**Alex (power user):** All-cyan status strip prevents one-glance triage; a red restricted-GPU tile reads as a fault; amber snapshot age has no threshold; baseline rows must be found by reading labels; nine identically cyan chart borders hide the selected tile.

**Sam (accessibility-dependent):** Green/red and green/amber collapse under deuteranopia/protanopia, breaking GPU tenancy and badge tones; the status dot is a fixed circle despite the "shape marker" comment; 5.5px SVG axis labels and 9-10px dim text fail at zoom; focus turns from cyan to green at buttons; the Wilson band and data line are the same hue distinguished only by alpha.

## Minor Observations

- Hard-coded colour outside `:root`: 10 occurrences in `styles.css` (scanline, dot ring, shadows, zebra, badge tint, three button greens, modal scrim), one RGBA in `app.js:109`, three SVG fill/stroke attributes; zero inline `style=` colours.
- Two focus colours: cyan globally, green on buttons.
- `.chart-dot:hover` turns points white, momentarily erasing the encoding.
- Zebra striping at 1.5% white is nearly invisible.
- Base `.badge` cyan is effectively dead because every classifier badge has a `data-tone` override.
- `button.secondary` has no distinct text treatment; close/cancel is hard to locate.
- `color-scheme: dark` and reduced-motion are correctly implemented — keep them.
- Bahnschrift 11px all-caps with 0.16em tracking slows scanning.

## Questions to Consider

1. If cyan means "instrument," why is it the colour of a DOWN pill and every panel heading — what breaks if every cyan accent except the live chart line is deleted?
2. A `--baseline` token was authored for the one comparison this tool exists to make, then never used: is baseline comparison not the hero story, or was the palette never designed for the real job?
3. Green/red mean health on KPIs, ownership on GPUs and alloc/reserved on VRAM — if one hue cannot mean one thing anywhere, is this a colour language or decoration?
4. The comment says "shape marker, not colour alone," but every status dot is the same circle — was non-colour encoding a real requirement or a box ticked in a comment?

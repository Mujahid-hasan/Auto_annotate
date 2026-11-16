# Skill Observation Log

Observations captured during task-oriented work. Each entry identifies a
potential skill improvement or new skill opportunity.

**Status key:** OPEN = not yet actioned | ACTIONED = skill updated/created |
DECLINED = user decided not to pursue

---

## 001 — SVG fixed-viewBox text clipping is silent; sweep getBBox after every edit
- **Type:** open-source
- **Status:** OPEN
- **Issue:** In a long-form HTML deck whose figures are inline SVG with a fixed
  `viewBox`, lengthening or re-wrapping a `<text>` line does not raise any layout
  error — the glyph run simply exceeds the viewBox and is clipped by
  `overflow:hidden`. Horizontal-scrollbar checks on the document and on table
  wrappers (`.tw`) all pass while the figure is silently truncated. Several
  captions were found clipped only by a dedicated sweep.
- **Suggested improvement:** Any skill that builds/edits fixed-viewBox SVG
  figures should include a mandatory post-edit verification step: for every
  `<svg>`, compare each `<text>`/shape `getBBox()` (x+width, and x) against the
  viewBox bounds, and flag overruns > ~2px (ignore ~1px font side-bearing and
  rotated-text local-bbox false positives). Pair it with the usual
  `scrollWidth > clientWidth` sweep on the document and table/console wrappers.
- **Principle:** A fixed coordinate canvas fails silently on overflow; enforce
  geometric bounds-checking as a pre-flight step, not visual inspection alone.

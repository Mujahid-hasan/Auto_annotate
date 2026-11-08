# 03 — Integrity preflight

**What to build:** A read-only check that produces the list of scoring-eligible boxes and the
exact exclusion list, keyed by image path and box position, never by filename. Proves that every
eligible box maps to exactly one crop file before anything is staged.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

- [ ] Total boxes, eligible boxes, excluded boxes and exclusion reasons are printed with counts
- [ ] Basename-collision boxes are excluded by identity and counted
- [ ] Unjudged boxes are excluded and counted
- [ ] Labels are read only from the annotation file, never inferred from a folder name
- [ ] An assertion fails loudly if two boxes resolve to the same crop
- [ ] The check confirms which single crop each eligible box resolves to

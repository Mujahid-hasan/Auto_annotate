# 03 — Integrity preflight

**What to build:** A read-only check that produces the list of scoring-eligible boxes and the
exact exclusion list, keyed by image path and box position, never by filename. Proves that every
eligible box maps to exactly one crop file before anything is staged.

**Blocked by:** None — can start immediately.

**Status:** resolved

- [x] Total boxes, eligible boxes, excluded boxes and exclusion reasons are printed with counts
- [x] Basename-collision boxes are excluded by identity and counted
- [x] Unjudged boxes are excluded and counted
- [x] Labels are read only from the annotation file, never inferred from a folder name
- [x] An assertion fails loudly if two boxes resolve to the same crop
- [x] The check confirms which single crop each eligible box resolves to

## Result

`scripts/preflight.py`, tested by `tests/test_preflight.py` (17 tests). Read-only against the
dataset; writes only `reports/phase0/telehandler/preflight.json`.

```
total boxes         :   1160
excluded            :     28
  crop_path_collision:   18
  unjudged           :   10
eligible            :   1132   (good 837 / bad 295)
distinct crop paths :   1151   (all boxes)
eligible crop paths :   1132
collisions          :      9 paths, 18 boxes
unclaimed crop files:      0
OK: every eligible box resolves to exactly one distinct crop file.
```

With a 35-crop design set supplied (`--design-set`), the arithmetic reaches the plan's
pre-registered scoring pool:

```
excluded            :     63
  crop_path_collision:   18
  unjudged           :   10
  design_set         :   35
eligible            :   1097   (good 832 / bad 265)
```

### Notes

- Collisions are detected at the resolved crop-path level, not the basename level. That is the
  plan's rule and it is what the data shows: 9 paths are claimed twice (18 boxes, all `good`).
  Two unjudged boxes share a basename with good boxes but resolve to `crops/unjudged/...`, a
  different path, so they are excluded as `unjudged` only. Treating every shared basename as a
  collision would wrongly drop 4 extra boxes.
- The unique-path assertion runs on the eligible set after collision exclusion, so it is a
  safety net against a logic error rather than the collision detector itself. Its failure path
  is covered by `test_assert_unique_crop_paths_raises_loudly`.
- `--design-set` is optional. Ticket 04 will create the real design-set file; until then the
  default run reports the pre-design pool of 1,132.

# 08 — Score and curve

**What to build:** Compute, per prompt, the false accept, false reject, flag rate, coverage,
human touches and the trivial baselines — each with its denominator and a 95% interval — plus a
full sweep of the confidence threshold. Delivers the numbers and the curve in two columns: twins
allowed, and strict.

**Blocked by:** 07 (Full run, both arms).

**Status:** resolved (2026-11-08)

- [x] Every rate carries a numerator, a denominator and an interval
- [x] `uncertain` is never counted as wrong and is split by cause
- [x] Always-good, always-bad and always-uncertain appear as baseline rows
- [x] The curve sweeps the threshold across the full range, not one point
- [x] Twins-allowed and strict columns both appear, with the gap shown
- [x] The dial recommendation is derived mechanically from the curve, not chosen by eye

## Results (2026-11-08)

Scorer: `scripts/score_phase0.py`, math seam `scripts/scoring.py` with 24 tests in
`tests/test_scoring.py` (43 total pass). Inputs validated: 1646 unique (crop, arm)
records, prompt/bar/manifest hashes match `measurement_run.json`. Labels joined
locally from `mapping_working.json`; the sealed 274 never read. Strict column drops
the 7 working crops from example images (c0238, c0252, c0414, c0415, c0597, c0598,
c0599): 816 crops, 617 good / 199 bad.

Console output of the run:

```
arm-a twins-allowed: n=823 raw FA=3/201 FR=372/622 flag=90 | dial@1%: t=0.9 FAIL touches=564/823 FA=0/201
arm-a strict:        n=816 raw FA=3/199 FR=369/617 flag=90 | dial@1%: t=0.9 FAIL touches=561/816 FA=0/199
arm-b twins-allowed: n=823 raw FA=15/201 FR=69/622 flag=0 | dial@1%: t=0.9 MARGINAL touches=389/823 FA=0/201
arm-b strict:        n=816 raw FA=15/199 FR=67/617 flag=0 | dial@1%: t=0.9 MARGINAL touches=387/816 FA=0/199
```

- Mechanical rule (tested): among thresholds with FA ≤ limit, pick minimum touches,
  ties to the lowest threshold; classify touches ≤30% PASS / ≤50% MARGINAL / else FAIL.
  All four columns land on **t=0.9**. Arm B: FA 0/201 (Wilson 95% [0, 1.88%]),
  touches 389/823 = 47.3% → **MARGINAL**. Arm A: touches 68.5% → FAIL.
- The curve has a cliff: all 15 arm-B false accepts sit at conf ≤ 0.85 (12 of 15 at
  exactly 0.85); at t=0.85 FA is still 12/201 = 5.97%, so the 2% and 3% informational
  sweeps pick the same t=0.9 dial. No threshold achieves ≤3% FA with fewer touches.
- All 15 arm-B false accepts self-report `telehandler` on partial/blurry crops — the
  same cluster discovery found in arm A (3 FAs, conf 0.85). Dial material, not a
  missing rejection category: t=0.9 defers every one of them.
- `uncertain` cause split: arm A 90/90 `unusable_crop` (partial crops, seen_class
  telehandler, no competing structure), 0 `class_ambiguity`; arm B never defers.
- Twins vs strict gap at the recommended dial is tiny (arm B touches 47.27% vs
  47.43%, FA 0 both) — no measurable example-memory effect on this set.
- Baselines (arm B twins): always-good touches 24.4% but FA 100%; always-bad touches
  0% but FR 100%; always-uncertain touches 100%. The model at t=0.9 beats them on the
  joint bar: FA 0% with touches 47.3%.
- Carry-forward dial for ticket 09: **arm B, twins-allowed, t=0.9** (plan §6: twins
  matches Phase 2; arm B carries forward). Strict check recorded alongside: same
  threshold, MARGINAL. Provisional working-set verdict: MARGINAL, pending the sealed
  box. 201 bad crops cannot certify 1% (plan §11.1) — 0/201 gives a 1.88% ceiling.

Outputs: `scores.json`, `curve.csv` (36 rows, full range incl. flag-all sentinel),
`review_queue.csv` (953 rows at the per-arm dials), `false_accepts_by_category.csv`,
contact sheets `inspect/measurement-fa/arm-a|arm-b/` (all 18 FAs) and
`inspect/uncertain-sample/` (24 of 90, seed 0). All local/gitignored except the
committed CSV/JSON summaries.

## Owner review addendum (2026-11-08, after resolution)

The owner visually reviewed the 17 human-bad crops whose arm-B `seen_class`
self-report is `telehandler` (sheets: `inspect/bad-crops/seen-telehandler/`, local):
**none of the 17 is a telehandler.** The cluster is therefore misidentification —
the model invents the target class on non-target partial/blurry crops (likely boom
lifts, crane carriers and similar, all already in the definition's confusable list) —
not usability write-offs of real telehandlers. `seen_class` is the model's claim,
never ground truth; do not cluster errors by it as if it were. Ticket 10's
false-accept category must read accordingly. Verdicts on the 17: 15 `good`
(conf 0.7–0.85, the false accepts), 2 `bad` (conf 0.6). All ≤ 0.85, so the fixed
t=0.9 dial defers all 17; rates and the MARGINAL verdict are unaffected.

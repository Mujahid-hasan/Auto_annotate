# 08 — Score and curve

**What to build:** Compute, per prompt, the false accept, false reject, flag rate, coverage,
human touches and the trivial baselines — each with its denominator and a 95% interval — plus a
full sweep of the confidence threshold. Delivers the numbers and the curve in two columns: twins
allowed, and strict.

**Blocked by:** 07 (Full run, both arms).

**Status:** ready-for-agent (07 resolved 2026-11-08)

- [ ] Every rate carries a numerator, a denominator and an interval
- [ ] `uncertain` is never counted as wrong and is split by cause
- [ ] Always-good, always-bad and always-uncertain appear as baseline rows
- [ ] The curve sweeps the threshold across the full range, not one point
- [ ] Twins-allowed and strict columns both appear, with the gap shown
- [ ] The dial recommendation is derived mechanically from the curve, not chosen by eye

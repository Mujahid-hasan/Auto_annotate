# 10 — Report

**What to build:** A one-page report in a fixed order, where every claim is backed by pasted
output. Delivers the document that answers the original question and states what it cannot
answer.

**Blocked by:** 09 (Open the sealed box, once).

**Status:** resolved (2026-11-08)

- [x] Verdict comes first, with the numbers behind it
- [x] The full curve is shown, all rows, nothing cherry-picked
- [x] Prompts with and without examples are compared
- [x] Twins-allowed versus strict is shown, and the difference is interpreted
- [x] Baselines are shown so the model has to beat them visibly
- [x] The threshold is labelled provisional, and the sample-size limit is stated plainly
- [x] Every exclusion is counted, and a "what this could not conclude" section is present
- [x] No number appears without output behind it

## Result (2026-11-08)

Delivered `reports/phase0/telehandler/REPORT.md`, in plan §12 order: verdict
(MARGINAL, provisional; working FA 0/201, touches 47.27% at t=0.9; sealed FA 0/64,
touches 43.80%, no downgrade) → all 36 curve rows (generated from committed
`curve.csv`, FA and touches with num/den/Wilson; five-metric table in the CSV) →
arm A vs B (examples bought 21.3 touch-points for ~938 tokens/crop) → twins vs
strict (gap negligible, interpreted) → baselines (model beats them on the joint
bar) → FA by category (15/15, 3/3, 8/8 — one misidentification cluster per the 08
owner addendum) → limits (1% not certifiable: ceilings 1.88% / 5.66%; single site;
dial provisional; temp-0.1 noise quantified; FR unbounded) → integrity (63
preflight exclusions itemized, split units, strict drops 7+3, the 09 double-send
and twin-check incidents, 0 retries/failures/invalid JSON across all three runs).
Console evidence pasted from `measurement_console.log`, `sealed_run_console.log`,
`sealed_console.log`, ticket 08. No new sends; assembled from committed artifacts.

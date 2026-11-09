# Phase 0 report — telehandler

**Date:** 2026-11-08 · **Class:** telehandler only (no pooling) · **Model:** Qwen3-VL-30B-A3B-Instruct-AWQ (`qwen3-vl-verification`, tp=2, GPUs 1,2, temp 0.1, max_tokens 512/4096)
**Bar (dated 2026-11-08, fixed):** FA ≤ 1% decision line; touches ≤ 30% PASS, 30–50% MARGINAL, else FAIL. 2%/3% informational only.
**Metrics:** FA = auto-accepted bad / all bad; FR = auto-rejected good / all good; touches = (flagged + FA) / all crops. Every rate below carries numerator/denominator and Wilson 95%. Sources: `scores.json`, `curve.csv`, `sealed_scores.json` (all committed).

## 1. Verdict

**MARGINAL — provisional.** Arm B (definition + 10 examples), twins-allowed, at the mechanically derived dial **t=0.9**: working FA **0/201 = 0.00% [0.00, 1.88]**, touches **389/823 = 47.27% [43.88, 50.68]**. The sealed box (opened once, 2026-11-08T16:58:04Z, same dial, unchanged prompt `adfbc102…`) confirms: FA **0/64 = 0.00% [0.00, 5.66]**, touches **120/274 = 43.80% [38.05, 49.72]** — 3.47 points *below* working. Neither §11.1 downgrade rule triggered. The headline remains the working-set number, labelled provisional: ~274 sealed crops detect gross overfitting only; they cannot certify 1%.

```
bar at the dial: working -> MARGINAL (provisional) | sealed -> MARGINAL | sealed strict -> MARGINAL (touches 118/271, FA 0/63)
FA rule  : sealed FA > 2x working FA AND sealed FA > 2% -> triggered=False (working 0.0, sealed 0.0)
flag rule: sealed flag rate > working flag rate + 10 points -> triggered=False (working 0.4727, sealed 0.4380, delta -3.47 points)
Downgrades: 0; working MARGINAL (provisional) -> final MARGINAL (provisional)
```
*(sealed_console.log)*

## 2. The curve — all 36 rows

Full five-metric table with intervals: `curve.csv` (committed). Decision axes shown here for every row; `t=1.01` is the flag-all sentinel. The dial rule — minimum touches among thresholds with FA ≤ 1%, ties to the lowest — lands on **t=0.9 in all four arm×column cells**. The 2% and 3% informational sweeps pick the same t=0.9 (the cliff: arm-B FA is still 12/201 = 5.97% at t=0.85).

| arm | column | t | FA num/den | FA % [Wilson 95%] | touches num/den | touches % [Wilson 95%] |
|---|---|---|---|---|---|---|
| arm-a | twins-allowed | 0.0 | 3/201 | 1.49 [0.51, 4.30] | 93/823 | 11.30 [9.31, 13.65] |
| arm-a | twins-allowed | 0.1 | 3/201 | 1.49 [0.51, 4.30] | 280/823 | 34.02 [30.87, 37.33] |
| arm-a | twins-allowed | 0.3 | 3/201 | 1.49 [0.51, 4.30] | 366/823 | 44.47 [41.11, 47.88] |
| arm-a | twins-allowed | 0.6 | 3/201 | 1.49 [0.51, 4.30] | 409/823 | 49.70 [46.29, 53.11] |
| arm-a | twins-allowed | 0.65 | 3/201 | 1.49 [0.51, 4.30] | 456/823 | 55.41 [51.99, 58.77] |
| arm-a | twins-allowed | 0.8 | 3/201 | 1.49 [0.51, 4.30] | 456/823 | 55.41 [51.99, 58.77] |
| arm-a | twins-allowed | 0.85 | 3/201 | 1.49 [0.51, 4.30] | 461/823 | 56.01 [52.60, 59.37] |
| arm-a | twins-allowed | 0.9 | 0/201 | 0.00 [0.00, 1.88] | 564/823 | 68.53 [65.28, 71.61] |
| arm-a | twins-allowed | 0.95 | 0/201 | 0.00 [0.00, 1.88] | 759/823 | 92.22 [90.19, 93.86] |
| arm-a | twins-allowed | 1.01 | 0/201 | 0.00 [0.00, 1.88] | 823/823 | 100.00 [99.54, 100.00] |
| arm-a | strict | 0.0 | 3/199 | 1.51 [0.51, 4.34] | 93/816 | 11.40 [9.40, 13.76] |
| arm-a | strict | 0.1 | 3/199 | 1.51 [0.51, 4.34] | 280/816 | 34.31 [31.14, 37.64] |
| arm-a | strict | 0.3 | 3/199 | 1.51 [0.51, 4.34] | 364/816 | 44.61 [41.23, 48.04] |
| arm-a | strict | 0.6 | 3/199 | 1.51 [0.51, 4.34] | 407/816 | 49.88 [46.46, 53.30] |
| arm-a | strict | 0.65 | 3/199 | 1.51 [0.51, 4.34] | 454/816 | 55.64 [52.21, 59.01] |
| arm-a | strict | 0.8 | 3/199 | 1.51 [0.51, 4.34] | 454/816 | 55.64 [52.21, 59.01] |
| arm-a | strict | 0.85 | 3/199 | 1.51 [0.51, 4.34] | 459/816 | 56.25 [52.82, 59.62] |
| arm-a | strict | 0.9 | 0/199 | 0.00 [0.00, 1.89] | 561/816 | 68.75 [65.49, 71.84] |
| arm-a | strict | 0.95 | 0/199 | 0.00 [0.00, 1.89] | 753/816 | 92.28 [90.24, 93.92] |
| arm-a | strict | 1.01 | 0/199 | 0.00 [0.00, 1.89] | 816/816 | 100.00 [99.53, 100.00] |
| arm-b | twins-allowed | 0.3 | 15/201 | 7.46 [4.57, 11.95] | 15/823 | 1.82 [1.11, 2.99] |
| arm-b | twins-allowed | 0.6 | 15/201 | 7.46 [4.57, 11.95] | 16/823 | 1.94 [1.20, 3.13] |
| arm-b | twins-allowed | 0.7 | 15/201 | 7.46 [4.57, 11.95] | 18/823 | 2.19 [1.39, 3.43] |
| arm-b | twins-allowed | 0.75 | 14/201 | 6.97 [4.19, 11.35] | 32/823 | 3.89 [2.77, 5.44] |
| arm-b | twins-allowed | 0.85 | 12/201 | 5.97 [3.45, 10.14] | 49/823 | 5.95 [4.53, 7.78] |
| arm-b | twins-allowed | 0.9 | 0/201 | 0.00 [0.00, 1.88] | 389/823 | 47.27 [43.88, 50.68] |
| arm-b | twins-allowed | 0.95 | 0/201 | 0.00 [0.00, 1.88] | 453/823 | 55.04 [51.63, 58.41] |
| arm-b | twins-allowed | 1.01 | 0/201 | 0.00 [0.00, 1.88] | 823/823 | 100.00 [99.54, 100.00] |
| arm-b | strict | 0.3 | 15/199 | 7.54 [4.62, 12.06] | 15/816 | 1.84 [1.12, 3.01] |
| arm-b | strict | 0.6 | 15/199 | 7.54 [4.62, 12.06] | 16/816 | 1.96 [1.21, 3.16] |
| arm-b | strict | 0.7 | 15/199 | 7.54 [4.62, 12.06] | 18/816 | 2.21 [1.40, 3.46] |
| arm-b | strict | 0.75 | 14/199 | 7.04 [4.24, 11.46] | 32/816 | 3.92 [2.79, 5.48] |
| arm-b | strict | 0.85 | 12/199 | 6.03 [3.48, 10.24] | 49/816 | 6.00 [4.57, 7.85] |
| arm-b | strict | 0.9 | 0/199 | 0.00 [0.00, 1.89] | 387/816 | 47.43 [44.02, 50.86] |
| arm-b | strict | 0.95 | 0/199 | 0.00 [0.00, 1.89] | 449/816 | 55.02 [51.60, 58.41] |
| arm-b | strict | 1.01 | 0/199 | 0.00 [0.00, 1.89] | 816/816 | 100.00 [99.53, 100.00] |

## 3. Arm A vs arm B — the examples earned their tokens

At each arm's twins-allowed 1% dial (both t=0.9): **A FAIL** (touches 564/823 = 68.53% [65.28, 71.61]), **B MARGINAL** (389/823 = 47.27% [43.88, 50.68]); FA 0/201 both. A defers 90 crops (90/90 `unusable_crop`); B never defers. The 10 examples cost ~938 prompt tokens/crop (avg 944.3 → 1882.3) and bought 21.3 points of touches. B's raw FA is *worse* (15/201 = 7.46% vs A's 3/201 = 1.49%) but separated: all 15 sit at conf ≤ 0.85, so one dial defers every one.

```
arm-a twins-allowed: n=823 raw FA=3/201 FR=372/622 flag=90 | dial@1%: t=0.9 FAIL touches=564/823 FA=0/201
arm-b twins-allowed: n=823 raw FA=15/201 FR=69/622 flag=0 | dial@1%: t=0.9 MARGINAL touches=389/823 FA=0/201
```
*(ticket 08 console)*

## 4. Twins vs strict — memory, not judgement, is negligible

Strict drops any crop whose image supplied an example: 7 working crops (c0238, c0252, c0414, c0415, c0597–c0599; 823→816) and 3 sealed crops (c0310, c0311, c0506; 274→271, twin-only — no sealed box is an example box). At t=0.9 the gap is tiny: arm-B working touches 47.27% vs 47.43%, FA 0 both; sealed touches 43.80% vs 43.54% (118/271), FA 0/64 vs 0/63, MARGINAL in both columns. Interpretation: the examples are not memorized answers; twins-allowed (the Phase-2-matching column) is safe to carry.

## 5. Baselines — the model beats them on the joint bar

Arm-B twins population (823; 622 good / 201 bad), from `scores.json`:

| baseline | FA | touches | note |
|---|---|---|---|
| always-good | 201/201 = 100% | 201/823 = 24.42% | leaks every bad crop |
| always-bad | 0/201 = 0% | 0/823 = 0.00% | FR 622/622 = 100% — discards every good crop |
| always-uncertain | 0/201 = 0% | 823/823 = 100% | no automation at all |
| **model @ t=0.9** | **0/201 = 0%** | **389/823 = 47.27%** | FR 68/622 = 10.93% [8.72, 13.63] |

No baseline meets FA ≤ 1% with touches ≤ 50% while keeping any good crops; the model does.

## 6. False accepts by category — one misidentification cluster

Counts, not just rates (`false_accepts_by_category.csv`, ticket 08 owner addendum): **15 of 15** arm-B raw false accepts self-report `telehandler` (c0255, c0292, c0307, c0349, c0428, c0429, c0513, c0514, c0523, c0567, c0620, c0975, c1044, c1058, c1096); arm A **3 of 3** (c0469, c0513, c0537). The owner visually reviewed the 17 human-bad crops behind the arm-B cluster: **none is a telehandler** — the model invents the target class on non-target partial/blurry crops (likely boom lifts, crane carriers, already in the definition's confusable list). This is misidentification, not usability write-offs; `seen_class` is the model's claim, never ground truth. All 17 sit at conf ≤ 0.85 (12 of the 15 FAs at exactly 0.85), so t=0.9 defers every one — no definition amend was needed. The sealed set shows the same shape: **8 of 8** raw FAs are telehandler self-reports (7 at 0.85, 1 at 0.7); the dial defers all → sealed FA 0/64.

## 7. What this could not conclude

- **1% is not certified.** 0/201 bad gives a Wilson ceiling of 1.88%; the sealed 0/64 gives 5.66%. The sealed box detects gross overfitting only (plan §11.1). Confirmation awaits a second class with the same definition shape.
- **Single class, single site, single scene.** Nothing here transfers to the mixer class or another site without its own run and its own dial.
- **The dial was found on the working set.** t=0.9 is one sanity-checked point, not a re-validated optimum; no re-tuning after opening.
- **Temp 0.1 is not fully deterministic:** of the 138 double-sent crops (ticket 09 incident), 14 got differing replies; exactly one action at t=0.9 differs (c0699, human-good, accept vs flag — no FA either way). Rates carry that noise.
- **FR is unbounded by the bar:** 68/622 = 10.93% [8.72, 13.63] of good working crops are auto-rejected at the dial (sealed 19/210 = 9.05% [5.87, 13.70]). That loss is the visible price of FA 0; the bar does not limit it.

## 8. Integrity — every exclusion, every drop

- **Preflight (ticket 03, `preflight.json`):** 1160 annotated boxes → 1097 eligible (832 good / 265 bad). Excluded 63: 18 crop-path collisions (9 paths shared by two box ids each), 35 design-set crops, 10 `unjudged` (never scored).
- **Split (ticket 05, `split.json`, seed 20261108):** 671 basename units; the 9 multi-image units are wholly outside the eligible pool. 823 working boxes / 489 images + 274 held-back / 166 images; eligibility box-id set sha256 `9f63a620…` recorded.
- **Runs:** discovery 823/823 (arm A), measurement 1646/1646 (arm A seeded verbatim from discovery, arm B sent), sealed 274/274 (arm B only). 0 retries, 0 failed pairs, 0 invalid JSON replies in all three. One crop downscaled in measurement (c0919, 1335×665→1024×510); none in sealed.
- **Label hygiene:** staging emitted 0 label tokens in 274 staged names + 274 manifest records; labels joined locally after replies existed; prompt/decision-bar/manifest hashes verified at every scoring step (`measurement_run.json`, `sealed_run.json`, `sealed_scores.json`).
- **Ticket 09 incidents (`sealed_run.json → invocation_history`):** two runner instances overlapped → 138 crops sent twice; log deduplicated keeping the earliest reply per crop, 138 redundant rows quarantined in `raw_sealed_duplicates.jsonl` (local/gitignored); verdict unaffected (§7). The scorer's example-image check was corrected to box-level (twins are legal in twins-allowed, plan §6); the strict column is reported alongside.
- **Scoring math:** `scripts/scoring.py`, 24 dedicated tests, 43 total pass (`python -m pytest tests/ -q` → `43 passed in 0.15s`).

```
=== MEASUREMENT SUMMARY ===
Records: 1646/1646 expected pairs
arm-a: records=823 prompt_tokens max=1556 avg=944.3 latency avg=1.26s invalid_json=0
arm-b: records=823 prompt_tokens max=2494 avg=1882.3 latency avg=1.24s invalid_json=0
Requests this invocation: 823; retries: 0; failed pairs: 0; still missing: 0
```
*(measurement_console.log)*

```
=== SEALED SUMMARY ===
Records: 274/274 expected pairs
arm-b: records=274 prompt_tokens max=2241 avg=1881.4 latency avg=1.42s invalid_json=0
Requests this invocation: 22; retries: 0; failed pairs: 0; still missing: 0
```
*(sealed_run_console.log — resume invocation; full history in `sealed_run.json`)*

## Owner review addendum (2026-11-09) — the misidentification cluster

Report reviewed with focus on §6. All counts re-derived read-only from the local raw
logs (`raw.jsonl`, `raw_sealed.jsonl`; labels joined locally after replies existed; no
sends, no re-tuning). Output:

```
arm-a: raw FA=3  seen_class: {'Telehandler': 3}  conf: {0.85: 3}
arm-b: raw FA=15 seen_class: {'telehandler': 15} conf: {0.85: 12, 0.75: 2, 0.7: 1}
arm-b human-bad seen telehandler: 17  verdicts: {good: 15, bad: 2}  conf: {0.85: 12, 0.75: 2, 0.7: 1, 0.6: 2}
sealed: raw FA=8 seen_class: {'Telehandler': 4, 'telehandler': 4} conf: {0.85: 7, 0.7: 1}
```

Every §6 number reproduces; crop ids match `false_accepts_by_category.csv`. Two
clarifications: (1) the visual finding "none is a telehandler" covers the 17 working
crops only (ticket-08 owner review); the sealed 8 match by self-report shape and
confidence, not visual confirmation — `seen_class` remains the model's claim, never
ground truth. (2) The cluster is contained by the fixed dial, not the definition: all
25 raw false accepts sit at conf ≤ 0.85 and t=0.9 defers every one. No definition
amend was needed; none is permitted after the box opened. Verdict unchanged
MARGINAL, provisional. Carry-forward for the confirmation class: target-class
invention on non-target partial/blurry crops is the known failure mode; verify the
confidence separation holds there before trusting a dial.
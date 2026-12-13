# DECISION - whole-frame auto-annotation arms

Decision rule (plan 5.4): an arm is gating when it passes B1, B2, B3 and B5 on the sealed split (B6 cost is recorded, never gated). Among gating arms the winner has the lowest GPU-s/frame; ties break on wall s/frame, then arm id. With no gating arm the outcome is `no-deployment` and every failed bar's gap is listed below.

## Outcome

**No deployment.** No sealed arm passes every gating bar (B1, B2, B3, B5). The protocol may only be revised by ADR (plan 5.4). Every arm's gap to each failed bar is listed below.

## Arms

| Arm | Run | B1 | B2 | B3 | B5 | Gates | micro-F1 (95% CI) | mIoU | tight in range | GPU-s/frame | wall s/frame | peak VRAM MB | USD/1k frames |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A4 | `20261213T013102Z__A4__sealed__d30061` | FAIL | FAIL | FAIL | FAIL | FAIL | 0.699 CI [0.592, 0.783] | 0.801 | 0.853 | 0.000 | 236.413 | 0 | n/a |

B1, B2, B3 and B5 are the gating bars; cost (B6) is recorded, never gated. `n/a` is an undefined metric - a null metric fails its bar.

## Pareto front

Objectives: maximise sealed micro-F1, minimise GPU-s/frame (the two axes of the plan's compare page, P3). An arm dominates another when it is at least as good on both and strictly better on one; the front is every arm no other arm dominates.

- On the front: A4

## Gaps to the bars

`margin = actual - required`: a negative margin is how far an arm is from passing, and `n/a` marks an undefined metric.

| Arm | Bar | Check | Actual | Required | Margin |
|---|---|---|---|---|---|
| A4 | B1 | person | 0.632 | 0.850 | -0.218 |
| A4 | B1 | telehandler | 0.500 | 0.900 | -0.400 |
| A4 | B2 | mixer | 0.478 | 0.800 | -0.322 |
| A4 | B2 | telehandler | 0.562 | 0.800 | -0.238 |
| A4 | B3 | micro_f1 | 0.699 | 0.820 | -0.121 |
| A4 | B5 | tightness_in_range | 0.853 | 0.900 | -0.047 |

## Portability notes

TAI stack (plan 5.4): Flask server; queue -> handler -> infer -> upload; v6 tiling + per-class YOLO proposers + clustering + gemma verify/relabel. The plan fixes no per-component checklist, so each note states what the sealed evidence supports: a failed bar names the TAI side that must be re-tuned before porting.

### A4 - `20261213T013102Z__A4__sealed__d30061`

- Gates: B1 FAIL, B2 FAIL, B3 FAIL, B5 FAIL.
- Nearest bar: B5 tightness_in_range 0.853 vs >= 0.900 (margin -0.047).
- Evidence: micro-F1 0.699 with CI [0.592, 0.783]; mIoU 0.801; tightness in range 0.853 (median 0.984, P90 1.169).
- CI reliability: every defined interval kept at least 90% of its 1000 bootstrap draws.
- Cost: 0.000 GPU-s/frame, 236.413 wall s/frame, peak VRAM 0 MB, no GPU rate configured.
- Portable to TAI: not as-is - B1 (recall: the proposer side (tiling coverage, per-class detector threshold, clustering)); B2 (precision: the verifier side (gemma verify/relabel must reject false boxes)); B3 (micro-F1: the pooled quality gate over both sides); B5 (localization: box tightening and geometry). Re-tune that TAI component or drop the arm.

## Verified inputs

Every `{sha256, bytes}` pair recorded in each sealed `results.json` was re-hashed from disk and matched (results.json is expected beside the run artifacts it hashes).

- A4 `20261213T013102Z__A4__sealed__d30061`:
  - `bars_json` - `configs\experiments\bars.json`
  - `benchmark_lock_json` - `G:\Project\Insite\Auto_annotate\reports\annotation\gold_set\benchmark.lock.json`
  - `gold_manifest_json` - `G:\Project\Insite\Auto_annotate\reports\annotation\gold_set\gold_manifest.json`
  - `gold_references_json` - `G:\Project\Insite\Auto_annotate\reports\annotation\gold_set\gold_references.json`
  - `predictions_jsonl` - `reports\experiments\20261213T013102Z__A4__sealed__d30061\predictions.jsonl`
  - `run_json` - `reports\experiments\20261213T013102Z__A4__sealed__d30061\run.json`
  - `summary_json` - `reports\experiments\20261213T013102Z__A4__sealed__d30061\summary.json`

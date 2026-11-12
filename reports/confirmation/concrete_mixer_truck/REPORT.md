# Confirmation report — concrete_mixer_truck

**Date:** 2026-11-12 · **Class:** concrete_mixer_truck only (no pooling) · **Model:** Qwen3-VL-30B-A3B-Instruct-AWQ (`qwen3-vl-verification`, tp=2, GPUs 1,2, temp 0.1, max_tokens 512, MAXLEN 8192)
**Bar (fixed):** FA <= 1% decision line; touches <= 30% PASS, 30-50% MARGINAL, else FAIL; FR <= 10% owner ceiling (plan §9); confidence separation (plan §7) is a hard stop-and-report gate. 2%/3% informational only.
**Metrics:** FA = auto-accepted bad / all bad; FR = auto-rejected good / all good; touches = (flagged + FA) / all crops. Every rate carries numerator/denominator and Wilson 95%. Sources: `scores.json`, `curve.csv`, `hitl/round-01/`, `hitl/round-02/`, `hitl/freeze.json` (all committed). Rendered by `scripts/build_report.py`; no rate is recomputed here.

## 1. Verdict

**REFUSED at the round cap — provisional; no configuration carried forward, the sealed box stays shut.**

**The template-transfer question.** Does the Phase-0 telehandler definition shape (definition + examples + mechanical dial + hard gates) transfer to `concrete_mixer_truck`? On this evidence the mechanical pipeline ran end to end — three full measurements, two owner-elected HITL rounds, a hash-chained card v00→v01→v02 — and the final selected configuration meets **every rate bar** but **fails the pre-registered confidence-separation gate**, so plan §7 stop-and-report fires and no carry-forward record exists. The shape is **not confirmed transferable** here: the mechanical dial (minimum touches, plan §8) collapsed to 0.0 because raw FA was already ≤1% at threshold 0, and at that dial the single high-confidence false accept c0127@0.85 is auto-accepted. A higher dial would defer it, but plan §7 forbids re-tuning the mechanical dial to satisfy separation ("no silent tuning").

Final selection (round 2, card v02, twins-allowed): **arm-a** at the mechanically derived dial **t=0.0**:

- touches **3/246 = 1.22% [0.42, 3.52]** — ≤30% **PASS**
- false accept **1/161 = 0.62% [0.11, 3.43]** — ≤1% **PASS**
- false rejects at the dial **1/85 = 1.18% [0.21, 6.37]** — ≤10% ceiling **PASS**
- separation **FAIL**: 1 raw false accept(s), 1 at/above the dial (c0127@0.85)

Carry-forward status: **refused**. Refusals: ["separation: 1 raw false accept(s) at/above the dial 0.0"]. Freeze reason: **round-cap** (election round 2, last completed round 2); final card **v02** `cb41fb7b8f66…`. The freeze is active — any further improvement is a NEW experiment decision for the owner; there is no round 3.

**Evidence boundary.** One site, one scene, one class; nothing is pooled. The held-back 25% (82 boxes) is label-free and was **never read or sent** (ticket 14 did not run), so no sealed number exists for this class and 1% is not certified. The headline is the working-set number, labelled provisional.

```
freeze.json -> reason=round-cap final_card=v02 carry_forward.status=refused
candidate: arm=arm-a dial=0.0 classification=PASS touches=3/246 FA=1/161
refusals: ['separation: 1 raw false accept(s) at/above the dial 0.0']
```
*(hitl/freeze.json, committed)*

## 2. The curves — all rows, all three measurements

Full decision-axes tables for every arm × column × threshold; the five-metric detail with intervals is in each committed `curve.csv`. `t=1.01` is the flag-all sentinel. The dial rule — minimum touches among thresholds with FA ≤ 1%, ties to the lowest — is mechanical (plan §8).

### 2a. Baseline measurement (ticket 11, card v00) — 34 rows

Selection: **arm-c** @ t=0.9 (PASS). Per-arm twins-allowed 1% dials: arm-a t=0.95 MARGINAL; arm-b t=0.9 PASS; arm-c t=0.9 PASS.

| arm | column | t | FA num/den | FA % [Wilson 95%] | touches num/den | touches % [Wilson 95%] |
|---|---|---|---|---|---|---|
| arm-a | twins-allowed | 0.4 | 9/161 | 5.59 [2.97, 10.28] | 17/246 | 6.91 [4.36, 10.79] |
| arm-a | twins-allowed | 0.6 | 9/161 | 5.59 [2.97, 10.28] | 17/246 | 6.91 [4.36, 10.79] |
| arm-a | twins-allowed | 0.85 | 9/161 | 5.59 [2.97, 10.28] | 17/246 | 6.91 [4.36, 10.79] |
| arm-a | twins-allowed | 0.9 | 2/161 | 1.24 [0.34, 4.42] | 31/246 | 12.60 [9.02, 17.33] |
| arm-a | twins-allowed | 0.95 | 1/161 | 0.62 [0.11, 3.43] | 123/246 | 50.00 [43.80, 56.20] |
| arm-a | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-a | strict | 0.4 | 9/156 | 5.77 [3.06, 10.60] | 17/234 | 7.27 [4.58, 11.33] |
| arm-a | strict | 0.6 | 9/156 | 5.77 [3.06, 10.60] | 17/234 | 7.27 [4.58, 11.33] |
| arm-a | strict | 0.85 | 9/156 | 5.77 [3.06, 10.60] | 17/234 | 7.27 [4.58, 11.33] |
| arm-a | strict | 0.9 | 2/156 | 1.28 [0.35, 4.55] | 31/234 | 13.25 [9.49, 18.19] |
| arm-a | strict | 0.95 | 1/156 | 0.64 [0.11, 3.54] | 115/234 | 49.15 [42.81, 55.51] |
| arm-a | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-b | twins-allowed | 0.85 | 9/161 | 5.59 [2.97, 10.28] | 9/246 | 3.66 [1.94, 6.81] |
| arm-b | twins-allowed | 0.9 | 1/161 | 0.62 [0.11, 3.43] | 21/246 | 8.54 [5.65, 12.70] |
| arm-b | twins-allowed | 0.95 | 0/161 | 0.00 [0.00, 2.33] | 49/246 | 19.92 [15.41, 25.36] |
| arm-b | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-b | strict | 0.85 | 9/156 | 5.77 [3.06, 10.60] | 9/234 | 3.85 [2.04, 7.15] |
| arm-b | strict | 0.9 | 1/156 | 0.64 [0.11, 3.54] | 20/234 | 8.55 [5.60, 12.83] |
| arm-b | strict | 0.95 | 0/156 | 0.00 [0.00, 2.40] | 46/234 | 19.66 [15.07, 25.22] |
| arm-b | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-c | twins-allowed | 0.85 | 5/161 | 3.11 [1.33, 7.06] | 5/246 | 2.03 [0.87, 4.67] |
| arm-c | twins-allowed | 0.9 | 1/161 | 0.62 [0.11, 3.43] | 13/246 | 5.28 [3.11, 8.83] |
| arm-c | twins-allowed | 0.95 | 0/161 | 0.00 [0.00, 2.33] | 44/246 | 17.89 [13.60, 23.16] |
| arm-c | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-c | strict | 0.85 | 5/156 | 3.21 [1.38, 7.28] | 5/234 | 2.14 [0.92, 4.90] |
| arm-c | strict | 0.9 | 1/156 | 0.64 [0.11, 3.54] | 13/234 | 5.56 [3.28, 9.27] |
| arm-c | strict | 0.95 | 0/156 | 0.00 [0.00, 2.40] | 40/234 | 17.09 [12.81, 22.44] |
| arm-c | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| baseline-always-good | twins-allowed | 0.0 | 161/161 | 100.00 [97.67, 100.00] | 161/246 | 65.45 [59.31, 71.11] |
| baseline-always-bad | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 0/246 | 0.00 [0.00, 1.54] |
| baseline-always-uncertain | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| baseline-always-good | strict | 0.0 | 156/156 | 100.00 [97.60, 100.00] | 156/234 | 66.67 [60.40, 72.39] |
| baseline-always-bad | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 0/234 | 0.00 [0.00, 1.62] |
| baseline-always-uncertain | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |

### 2b. HITL round 1 (ticket 12c, card v01) — 36 rows

Selection: **arm-b** @ t=0.9 (PASS). Per-arm twins-allowed 1% dials: arm-a t=0.95 MARGINAL; arm-b t=0.9 PASS; arm-c t=0.95 PASS.

| arm | column | t | FA num/den | FA % [Wilson 95%] | touches num/den | touches % [Wilson 95%] |
|---|---|---|---|---|---|---|
| arm-a | twins-allowed | 0.0 | 4/161 | 2.48 [0.97, 6.21] | 8/246 | 3.25 [1.66, 6.28] |
| arm-a | twins-allowed | 0.1 | 4/161 | 2.48 [0.97, 6.21] | 12/246 | 4.88 [2.81, 8.33] |
| arm-a | twins-allowed | 0.6 | 4/161 | 2.48 [0.97, 6.21] | 13/246 | 5.28 [3.11, 8.83] |
| arm-a | twins-allowed | 0.85 | 4/161 | 2.48 [0.97, 6.21] | 13/246 | 5.28 [3.11, 8.83] |
| arm-a | twins-allowed | 0.9 | 4/161 | 2.48 [0.97, 6.21] | 18/246 | 7.32 [4.68, 11.27] |
| arm-a | twins-allowed | 0.95 | 1/161 | 0.62 [0.11, 3.43] | 86/246 | 34.96 [29.27, 41.11] |
| arm-a | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-a | strict | 0.0 | 4/156 | 2.56 [1.00, 6.41] | 8/234 | 3.42 [1.74, 6.60] |
| arm-a | strict | 0.1 | 4/156 | 2.56 [1.00, 6.41] | 11/234 | 4.70 [2.64, 8.22] |
| arm-a | strict | 0.6 | 4/156 | 2.56 [1.00, 6.41] | 12/234 | 5.13 [2.96, 8.75] |
| arm-a | strict | 0.85 | 4/156 | 2.56 [1.00, 6.41] | 12/234 | 5.13 [2.96, 8.75] |
| arm-a | strict | 0.9 | 4/156 | 2.56 [1.00, 6.41] | 17/234 | 7.27 [4.58, 11.33] |
| arm-a | strict | 0.95 | 1/156 | 0.64 [0.11, 3.54] | 80/234 | 34.19 [28.41, 40.48] |
| arm-a | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-b | twins-allowed | 0.85 | 4/161 | 2.48 [0.97, 6.21] | 4/246 | 1.63 [0.63, 4.11] |
| arm-b | twins-allowed | 0.9 | 1/161 | 0.62 [0.11, 3.43] | 14/246 | 5.69 [3.42, 9.32] |
| arm-b | twins-allowed | 0.95 | 0/161 | 0.00 [0.00, 2.33] | 20/246 | 8.13 [5.32, 12.22] |
| arm-b | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-b | strict | 0.85 | 4/156 | 2.56 [1.00, 6.41] | 4/234 | 1.71 [0.67, 4.31] |
| arm-b | strict | 0.9 | 1/156 | 0.64 [0.11, 3.54] | 14/234 | 5.98 [3.60, 9.79] |
| arm-b | strict | 0.95 | 0/156 | 0.00 [0.00, 2.40] | 18/234 | 7.69 [4.92, 11.83] |
| arm-b | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-c | twins-allowed | 0.85 | 4/161 | 2.48 [0.97, 6.21] | 4/246 | 1.63 [0.63, 4.11] |
| arm-c | twins-allowed | 0.9 | 2/161 | 1.24 [0.34, 4.42] | 17/246 | 6.91 [4.36, 10.79] |
| arm-c | twins-allowed | 0.95 | 1/161 | 0.62 [0.11, 3.43] | 34/246 | 13.82 [10.06, 18.69] |
| arm-c | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-c | strict | 0.85 | 4/156 | 2.56 [1.00, 6.41] | 4/234 | 1.71 [0.67, 4.31] |
| arm-c | strict | 0.9 | 2/156 | 1.28 [0.35, 4.55] | 17/234 | 7.27 [4.58, 11.33] |
| arm-c | strict | 0.95 | 1/156 | 0.64 [0.11, 3.54] | 31/234 | 13.25 [9.49, 18.19] |
| arm-c | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| baseline-always-good | twins-allowed | 0.0 | 161/161 | 100.00 [97.67, 100.00] | 161/246 | 65.45 [59.31, 71.11] |
| baseline-always-bad | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 0/246 | 0.00 [0.00, 1.54] |
| baseline-always-uncertain | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| baseline-always-good | strict | 0.0 | 156/156 | 100.00 [97.60, 100.00] | 156/234 | 66.67 [60.40, 72.39] |
| baseline-always-bad | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 0/234 | 0.00 [0.00, 1.62] |
| baseline-always-uncertain | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |

### 2c. HITL round 2 (ticket 13b, card v02) — 38 rows

Selection: **arm-a** @ t=0.0 (PASS). Per-arm twins-allowed 1% dials: arm-a t=0.0 PASS; arm-b t=0.9 PASS; arm-c t=0.9 PASS.

| arm | column | t | FA num/den | FA % [Wilson 95%] | touches num/den | touches % [Wilson 95%] |
|---|---|---|---|---|---|---|
| arm-a | twins-allowed | 0.0 | 1/161 | 0.62 [0.11, 3.43] | 3/246 | 1.22 [0.42, 3.52] |
| arm-a | twins-allowed | 0.1 | 1/161 | 0.62 [0.11, 3.43] | 6/246 | 2.44 [1.12, 5.22] |
| arm-a | twins-allowed | 0.3 | 1/161 | 0.62 [0.11, 3.43] | 19/246 | 7.72 [5.00, 11.75] |
| arm-a | twins-allowed | 0.6 | 1/161 | 0.62 [0.11, 3.43] | 20/246 | 8.13 [5.32, 12.22] |
| arm-a | twins-allowed | 0.85 | 1/161 | 0.62 [0.11, 3.43] | 20/246 | 8.13 [5.32, 12.22] |
| arm-a | twins-allowed | 0.9 | 0/161 | 0.00 [0.00, 2.33] | 48/246 | 19.51 [15.04, 24.92] |
| arm-a | twins-allowed | 0.95 | 0/161 | 0.00 [0.00, 2.33] | 138/246 | 56.10 [49.85, 62.16] |
| arm-a | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-a | strict | 0.0 | 1/156 | 0.64 [0.11, 3.54] | 3/234 | 1.28 [0.44, 3.70] |
| arm-a | strict | 0.1 | 1/156 | 0.64 [0.11, 3.54] | 6/234 | 2.56 [1.18, 5.48] |
| arm-a | strict | 0.3 | 1/156 | 0.64 [0.11, 3.54] | 19/234 | 8.12 [5.26, 12.33] |
| arm-a | strict | 0.6 | 1/156 | 0.64 [0.11, 3.54] | 20/234 | 8.55 [5.60, 12.83] |
| arm-a | strict | 0.85 | 1/156 | 0.64 [0.11, 3.54] | 20/234 | 8.55 [5.60, 12.83] |
| arm-a | strict | 0.9 | 0/156 | 0.00 [0.00, 2.40] | 45/234 | 19.23 [14.69, 24.76] |
| arm-a | strict | 0.95 | 0/156 | 0.00 [0.00, 2.40] | 130/234 | 55.56 [49.15, 61.78] |
| arm-a | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-b | twins-allowed | 0.85 | 2/161 | 1.24 [0.34, 4.42] | 2/246 | 0.81 [0.22, 2.92] |
| arm-b | twins-allowed | 0.9 | 1/161 | 0.62 [0.11, 3.43] | 17/246 | 6.91 [4.36, 10.79] |
| arm-b | twins-allowed | 0.95 | 1/161 | 0.62 [0.11, 3.43] | 31/246 | 12.60 [9.02, 17.33] |
| arm-b | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-b | strict | 0.85 | 2/156 | 1.28 [0.35, 4.55] | 2/234 | 0.85 [0.23, 3.06] |
| arm-b | strict | 0.9 | 1/156 | 0.64 [0.11, 3.54] | 15/234 | 6.41 [3.92, 10.31] |
| arm-b | strict | 0.95 | 1/156 | 0.64 [0.11, 3.54] | 27/234 | 11.54 [8.05, 16.27] |
| arm-b | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| arm-c | twins-allowed | 0.85 | 2/161 | 1.24 [0.34, 4.42] | 2/246 | 0.81 [0.22, 2.92] |
| arm-c | twins-allowed | 0.9 | 1/161 | 0.62 [0.11, 3.43] | 14/246 | 5.69 [3.42, 9.32] |
| arm-c | twins-allowed | 0.95 | 0/161 | 0.00 [0.00, 2.33] | 37/246 | 15.04 [11.11, 20.04] |
| arm-c | twins-allowed | 1.01 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| arm-c | strict | 0.85 | 2/156 | 1.28 [0.35, 4.55] | 2/234 | 0.85 [0.23, 3.06] |
| arm-c | strict | 0.9 | 1/156 | 0.64 [0.11, 3.54] | 13/234 | 5.56 [3.28, 9.27] |
| arm-c | strict | 0.95 | 0/156 | 0.00 [0.00, 2.40] | 33/234 | 14.10 [10.22, 19.14] |
| arm-c | strict | 1.01 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |
| baseline-always-good | twins-allowed | 0.0 | 161/161 | 100.00 [97.67, 100.00] | 161/246 | 65.45 [59.31, 71.11] |
| baseline-always-bad | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 0/246 | 0.00 [0.00, 1.54] |
| baseline-always-uncertain | twins-allowed | 0.0 | 0/161 | 0.00 [0.00, 2.33] | 246/246 | 100.00 [98.46, 100.00] |
| baseline-always-good | strict | 0.0 | 156/156 | 100.00 [97.60, 100.00] | 156/234 | 66.67 [60.40, 72.39] |
| baseline-always-bad | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 0/234 | 0.00 [0.00, 1.62] |
| baseline-always-uncertain | strict | 0.0 | 0/156 | 0.00 [0.00, 2.40] | 234/234 | 100.00 [98.38, 100.00] |

## 3. Arms A / B / C — comparison and the C-arm rule per round

At each arm's own twins-allowed 1% dial. The C-arm rule (plan §4, informational): C inherits the template only with ≥5pp fewer touches than B at their own dials; otherwise the B template default stands.

| round | arm | dial t | class | touches | FA | raw FA count |
|---|---|---|---|---|---|---|
| baseline (v00) | arm-a | 0.95 | MARGINAL | 123/246 = 50.00% [43.80, 56.20] | 1/161 = 0.62% [0.11, 3.43] | 9 |
| baseline (v00) | arm-b | 0.9 | PASS | 21/246 = 8.54% [5.65, 12.70] | 1/161 = 0.62% [0.11, 3.43] | 9 |
| baseline (v00) | arm-c | 0.9 | PASS | 13/246 = 5.28% [3.11, 8.83] | 1/161 = 0.62% [0.11, 3.43] | 5 |
| round 1 (v01) | arm-a | 0.95 | MARGINAL | 86/246 = 34.96% [29.27, 41.11] | 1/161 = 0.62% [0.11, 3.43] | 4 |
| round 1 (v01) | arm-b | 0.9 | PASS | 14/246 = 5.69% [3.42, 9.32] | 1/161 = 0.62% [0.11, 3.43] | 4 |
| round 1 (v01) | arm-c | 0.95 | PASS | 34/246 = 13.82% [10.06, 18.69] | 1/161 = 0.62% [0.11, 3.43] | 4 |
| round 2 (v02) | arm-a | 0.0 | PASS | 3/246 = 1.22% [0.42, 3.52] | 1/161 = 0.62% [0.11, 3.43] | 1 |
| round 2 (v02) | arm-b | 0.9 | PASS | 17/246 = 6.91% [4.36, 10.79] | 1/161 = 0.62% [0.11, 3.43] | 2 |
| round 2 (v02) | arm-c | 0.9 | PASS | 14/246 = 5.69% [3.42, 9.32] | 1/161 = 0.62% [0.11, 3.43] | 2 |

**C-arm rule outcome per round** (delta = B touches − C touches, percentage points; C carries only if delta ≥ 5pp):

- baseline (v00): B 8.54% vs C 5.28% → delta +3.25pp → template default **arm-b**.
- round 1 (v01): B 5.69% vs C 13.82% → delta -8.13pp → template default **arm-b**.
- round 2 (v02): B 6.91% vs C 5.69% → delta +1.22pp → template default **arm-b**.

**Token cost** (avg prompt tokens/crop, from `scores.json`):

- baseline (v00): arm-a 774.7, arm-b 1753.7, arm-c 3373.7.
- round 1 (v01): arm-a 958.7, arm-b 1937.7, arm-c 3557.7.
- round 2 (v02): arm-a 1166.7, arm-b 2145.7, arm-c 3765.7.

**Round-2 reading.** Arm A (definition only) wins on touches (3/246 = 1.22% [0.42, 3.52]) at dial 0.0 and is the selected arm; the example arms B/C need a 0.9 dial to hold FA ≤1% and touch more crops. The card v02 wording cleared the round-2 target c0107 in arm A (verdict bad, seen_class concrete_pump_truck), but c0107 persists as a raw FA in arms B and C. The single arm-A false accept c0127@0.85 sits above the mechanical dial 0.0, so the separation gate fails there; a higher dial would defer it, but §7 forbids re-tuning.
```
arm-a twins-allowed: n=246 rawFA=1 | dial@1%: t=0.0 PASS touches=3/246 FA=1/161
arm-b twins-allowed: n=246 rawFA=2 | dial@1%: t=0.9 PASS touches=17/246 FA=1/161
arm-c twins-allowed: n=246 rawFA=2 | dial@1%: t=0.9 PASS touches=14/246 FA=1/161
```
*(hitl/round-02/scores.json, committed)*

## 4. Twins vs strict

Strict drops any crop whose image supplied an example (plan §9). 12 working crops drop out (c0042, c0056, c0057, c0081, c0101, c0113, c0114, c0161, c0162, c0163, c0191, c0192); twins-allowed 246 → strict 234. The gap at each arm's own recommended dial (round 2):

| arm | twins t | strict t | twins touches | strict touches | twins FA | strict FA |
|---|---|---|---|---|---|---|
| arm-a | 0.0 | 0.0 | 1.22% | 1.28% | 0.62% | 0.64% |
| arm-b | 0.9 | 0.9 | 6.91% | 6.41% | 0.62% | 0.64% |
| arm-c | 0.9 | 0.9 | 5.69% | 5.56% | 0.62% | 0.64% |

The gap is small in every arm: the examples are not memorized answers. Twins-allowed (the Phase-2-matching column) is the carried column; strict is reported alongside. The separation failure is present in both columns — it is not an example-twin artifact.

```
strict_dropped_crop_ids (12): ['c0042', 'c0056', 'c0057', 'c0081', 'c0101', 'c0113', 'c0114', 'c0161', 'c0162', 'c0163', 'c0191', 'c0192']
```
*(hitl/round-02/scores.json, committed)*

## 5. Baselines — the model beats them on the joint bar

Arm-A twins-allowed population (246; 85 good / 161 bad), round 2, from `scores.json`:

| baseline | FA | touches | note |
|---|---|---|---|
| always-good | 161/161 = 100.00% [97.67, 100.00] | 161/246 = 65.45% [59.31, 71.11] | leaks every bad crop |
| always-bad | 0/161 = 0.00% [0.00, 2.33] | 0/246 = 0.00% [0.00, 1.54] | discards every good crop (FR 100%) |
| always-uncertain | 0/161 = 0.00% [0.00, 2.33] | 246/246 = 100.00% [98.46, 100.00] | no automation at all |
| **model @ t=0.0** | **1/161 = 0.62% [0.11, 3.43]** | **3/246 = 1.22% [0.42, 3.52]** | FR 1/85 = 1.18% [0.21, 6.37] |

No trivial baseline meets FA ≤1% with touches ≤30% while keeping any good crops; the model does on the rate bar. The binding constraint is the separation gate (§8), not the rate bar.

```
always-good: FA=161/161 touches=161/246
always-bad: FR=85/85
always-uncertain: touches=246/246
```
*(hitl/round-02/scores.json baselines, committed)*

## 6. False accepts by category

`seen_class` is the model's self-report, never ground truth. Raw false accepts = human-bad crops the model called good, at any confidence (plan §7's raw set). Counts per arm, twins-allowed:

| round | arm | raw FA | seen_class categories | crop ids @ confidence |
|---|---|---|---|---|
| baseline (v00) | arm-a | 9 | concrete mixer truck: 9 | c0030@0.85, c0049@0.85, c0080@0.85, c0107@0.9, c0123@0.95, c0127@0.85, c0237@0.85, c0243@0.85, c0253@0.85 |
| baseline (v00) | arm-b | 9 | concrete mixer truck: 9 | c0091@0.85, c0107@0.9, c0119@0.85, c0237@0.85, c0243@0.85, c0246@0.85, c0248@0.85, c0278@0.85, c0318@0.85 |
| baseline (v00) | arm-c | 5 | concrete mixer truck: 5 | c0107@0.9, c0237@0.85, c0243@0.85, c0246@0.85, c0318@0.85 |
| round 1 (v01) | arm-a | 4 | concrete mixer truck: 4 | c0030@0.9, c0049@0.9, c0127@0.9, c0318@0.95 |
| round 1 (v01) | arm-b | 4 | concrete mixer truck: 4 | c0107@0.9, c0237@0.85, c0243@0.85, c0318@0.85 |
| round 1 (v01) | arm-c | 4 | concrete mixer truck: 4 | c0107@0.95, c0237@0.85, c0243@0.85, c0318@0.9 |
| round 2 (v02) | arm-a | 1 | concrete mixer truck: 1 | c0127@0.85 |
| round 2 (v02) | arm-b | 2 | concrete mixer truck: 2 | c0107@0.95, c0237@0.85 |
| round 2 (v02) | arm-c | 2 | concrete mixer truck: 2 | c0107@0.9, c0237@0.85 |

**Discovery (ticket 09, arm A, card v00):** 9 false accepts, all self-reporting the target class — the model invents `concrete mixer truck` on non-target crops (pump trucks, vacuum excavation, manhole rings, fragmentary crops). This is misidentification, not usability write-offs, and it is the failure mode the two HITL rounds targeted.

**Round-2 residual.** Arm A is down to a single raw false accept, c0127@0.85 — a concrete pump truck the owner labelled bad (visible stabilizer leg, no drum). It sits at confidence 0.85, above the mechanical dial 0.0, so at that dial it is auto-accepted and the separation gate fails. Raising the dial to 0.9 would defer it and still pass the rate bars (FA 0/161 = 0.00%, touches 48/246 = 19.51% PASS — §2c), but the dial is pre-registered as mechanical (minimum touches, plan §8) and §7 forbids re-tuning it to satisfy separation ("no silent tuning"). Arms B and C each retain c0107 (the round-2 target) as a raw FA at/above their 0.9 dial (B: c0107@0.95; C: c0107@0.9). The card fixed the target in arm A but not in the example arms.

```
discovery_false_accepts.json: n_false_accepts=9
```
*(discovery_false_accepts.json + per-round scores.json raw_false_accepts, committed)*

## 7. False rejects at the dial vs the ≤10% ceiling

Plan §9: a good crop is a false reject only when the dial lets its 'bad' verdict through; below the dial it is flagged (touched), and uncertain is always a deferral. Breach means strictly above the 10% owner ceiling. Carried column (twins-allowed), selected arm per round:

| round | selected arm | dial t | FR num/den | FR % [Wilson 95%] | ceiling | breach | crop ids |
|---|---|---|---|---|---|---|---|
| baseline (v00) | arm-c | 0.9 | 0/85 | 0.00% [0.00, 4.32] | 10.00% | no | — |
| round 1 (v01) | arm-b | 0.9 | 0/85 | 0.00% [0.00, 4.32] | 10.00% | no | — |
| round 2 (v02) | arm-a | 0.0 | 1/85 | 1.18% [0.21, 6.37] | 10.00% | no | c0023 |

The ceiling is never breached in any round. Round 2 arm A auto-rejects one good crop (c0023) at dial 0.0 — 1/85 = 1.18%, far under 10%. FR is reported against the owner ceiling, not the touches bar.

```
round-02 arm-a false_rejects: num=1 den=85 rate=0.011765 ceiling=0.1 breach=False crop_ids=['c0023']
```
*(per-round scores.json gates_at_dial.false_rejects, committed)*

## 8. Confidence separation gate — per round (plan §7)

Pre-registered hard gate: 100% of raw false accepts must sit STRICTLY below the dial. One at or above the dial is a violation → stop-and-report, no carry-forward, the sealed box never opens. Carried column (twins-allowed), selected arm per round:

| round | selected arm | dial t | raw FA | violations (crop@conf) | ok | carry-forward |
|---|---|---|---|---|---|---|
| baseline (v00) | arm-c | 0.9 | 5 | c0107@0.9 | NO | REFUSED |
| round 1 (v01) | arm-b | 0.9 | 4 | c0107@0.9 | NO | REFUSED |
| round 2 (v02) | arm-a | 0.0 | 1 | c0127@0.85 | NO | REFUSED |

The gate fails in every round. Baseline and round 1 fail on c0107 exactly at the 0.9 dial; round 2 fails on c0127@0.85 above the collapsed 0.0 dial. The refusals recorded in `scores.json`:

```
baseline (v00): gates.refusals = ["separation: 1 raw false accept(s) at/above the dial 0.9"]
round 1 (v01): gates.refusals = ["separation: 1 raw false accept(s) at/above the dial 0.9"]
round 2 (v02): gates.refusals = ["separation: 1 raw false accept(s) at/above the dial 0.0"]
```
*(per-round scores.json gates.separation / gates.refusals, committed)*

## 9. HITL round log — elections, verbatim answers, card chain, rates

Two owner-elected rounds (cap 2, plan §6). Each round: owner elects at a disk-file gate, answers are recorded verbatim, the card is updated as an immutable hash-chained version, all three arms re-run, all gates re-applied. The freeze is written at the cap.

### Card chain (hash-chained, immutable)

| version | round | card sha256 | previous record sha256 | prompt sha256 (A/B/C) |
|---|---|---|---|---|
| v00 | 0 | `944b8c479be062a7…` | `(genesis)…` | a7072c812db9… / 6ebb61539deb… / 2eaa47102a70… |
| v01 | 1 | `f7061f6acc509110…` | `c351aad672c908c1…` | 6794d98d2b35… / 8ea434cf9bf4… / 336a567cefd4… |
| v02 | 2 | `cb41fb7b8f66e698…` | `235b821b1735d5bb…` | e067de94c219… / f9068c753ccf… / 9991262dc5cf… |

### round-01 (card v01, gate `04-round-1`)

- Election Q1: **yes** (answer file sha256 `f9ff7cb4d9224fbe…`).
- Card update v00→v01: new card `f7061f6acc509110…`, diff `hitl/cards/v01/card.diff` (sha256 `9b92db5d94f9ced2…`), version record `235b821b1735d5bb…`.
- Selection: **arm-b** @ t=0.9 (PASS); touches 14/246 = 5.69% [3.42, 9.32], FA 1/161 = 0.62% [0.11, 3.43].
- Separation: FAIL; carry-forward REFUSED; next decision: **round-2**.

**Owner answers (verbatim, per crop):**

- `c0030`: concrete pump truck because of no cylinder drum like shape, you could see boom arm along with stablizer hydraulic leg supports extend outward from the sides of the truck frame to anchor the vehicle firmly to the ground
- `c0049`: almost same images as 1 so same case apply.
- `c0080`: almost same images as 1 so same case apply.
- `c0107`: is a concrecte pum truck on focus you can see the stablizer leg along with the extend boom arm however behind the back you could see a tiny portion of concrete mixer drum of a concrete mixer truck is visible. as this is not in focus and is partially visible this will most definetly marked as bad.
- `c0123`: heavy-duty vacuum excavation truck, it got Large Storage Tank along with Boom / Suction Hose: An articulated, heavy-duty overhead vacuum hose used to precisely suction earth, debris, or clean out trenches and utilities without risking damage to underground infrastructure. i think you are confused with the drum but concrete mixer truck have large, tilted cylindrical drum not stationary boxy like drum.
- `c0127`: concrete pump truck with clearly visible leg, no visible drum at all
- `c0237`: concrete mixer truck on focus with extended boom cut out by crop. however we could see a concrete mixer truck's drum but not in focus mark bad.
- `c0243`: manhole rings, construction element
- `c0253`: too small crop to be truck. this looks like some construction related material. mark as bad

**Election Q2 (verbatim):** one important thing is that when there is a concrete mixer truck there is often a concrete pump truck docked at the back of a mixer truck to pump the concrete. easy to distinguish is that concrete pump truck do not have titled cylinder like drum (this is the most idetifiable part of a concrete mixer truck), the pump truck also have boom arm and hydraulic leg. the chasis is empty(image 1-4, 6 part above wheel is kind of empty) when the arm are extended and full when it is folded.

**Card diff (v00→v01):**

```diff
--- v00/card.json
+++ v01/card.json
@@ -1,8 +1,8 @@
 {
   "display_name": "Concrete Mixer Truck",
-  "must_have": "a large rotating mixing drum mounted on the truck chassis, usually behind the cab, carried at an angle and often with a ladder, chute or visible rear opening\n",
-  "accept": "- the drum is visible from the front, side or rear, including a partial view\n- a rear view that shows the drum's opening, chute or discharge funnel\n- the drum is partly occluded (by a wall, another vehicle, the frame edge) but its\n  shape and mounting are still identifiable\n- the crop is small or slightly blurry but the drum is still recognizable\n",
-  "reject": "- a concrete pump truck: boom arm and pipeline, no rotating drum\n- a dump/tipper truck: open box body that tilts\n- a flatbed, chassis cab, tanker, box van or trailer\n- a mobile crane, excavator, loader, roller or forklift\n- a person, an animal, or a structure with no vehicle\n- an unrecognizable fragment, or a crop that is mostly ground / sky / background\n- the vehicle is there but the crop cuts off the drum entirely\n",
+  "must_have": "A concrete mixer truck carries a large rotating mixing drum on its chassis, usually behind the cab. The drum is a cylinder mounted at a tilt — angled upward toward the rear — with a round opening at the back, often a ladder on its side and a discharge chute under the opening. This tilted cylindrical drum is the defining feature. If you cannot clearly see it on the vehicle in focus, the answer is not a concrete mixer truck.\n",
+  "accept": "- the tilted drum is visible from the front, side or rear, even if partly occluded, provided its angled cylindrical shape AND its mounting on the vehicle in focus are both clear\n- a rear view that shows the drum's round opening, chute or discharge funnel\n- the drum is in focus and belongs to the main vehicle of the crop, not a background truck\n- a small or slightly blurry crop counts only if the tilted drum is still recognizable on the main vehicle\n",
+  "reject": "- a concrete pump truck: a long articulated boom arm with a pipeline and hydraulic stabilizer legs extended from the sides of the chassis, and NO tilted drum; the chassis above the wheels is empty when the boom is raised, full when folded. A pump truck often parks directly behind a mixer truck — judge the vehicle in focus, not its neighbour\n- a vacuum excavation or tanker truck: a large stationary horizontal or boxy storage tank, sometimes with an articulated suction hose; a stationary tank is not a tilted rotating drum\n- a dump/tipper truck (open box that tilts), flatbed, chassis cab, box van or trailer\n- a mobile crane, excavator, loader, roller or forklift\n- only a tiny out-of-focus sliver of another truck's drum in the background\n- the drum is out of focus, or cut off entirely by the crop\n- manhole rings, construction materials, a person, an animal, or any non-vehicle structure\n- a crop too small or fragmentary to identify a truck\n",
   "confusable": [
     "concrete_pump_truck",
     "dump_truck",
@@ -19,7 +19,7 @@
     },
     {
       "key": "competing_structure",
-      "question": "is a pump boom, tipping body, flat bed or crane jib visible instead?"
+      "question": "is a pump boom, suction hose, stationary tank, tipping body, flat bed or crane jib visible instead?"
     },
     {
       "key": "crop_quality",
```

### round-02 (card v02, gate `05-round-2`)

- Election Q1: **yes** (answer file sha256 `312bb8ac1fe51c62…`).
- Card update v01→v02: new card `cb41fb7b8f66e698…`, diff `hitl/cards/v02/card.diff` (sha256 `49bf1f22102d1f89…`), version record `751d35ece98e08be…`.
- Selection: **arm-a** @ t=0.0 (PASS); touches 3/246 = 1.22% [0.42, 3.52], FA 1/161 = 0.62% [0.11, 3.43].
- Separation: FAIL; carry-forward REFUSED; next decision: **freeze**.

**Owner answers (verbatim, per crop):**

- `c0107`: this is pump truck in focus so verdict bad
- `c0237`: this is pump truck in focus so verdict bad
- `c0243`: this is drum alright but one it is partial, two it is vertical not titled, three no truck attached, four size is too small, five partial crop and finally this is a manhole rings
- `c0318`: might be back part of a truck. this is bad because too zoomed in, no titled solid cylinder, no truck is within view.

**Election Q2 (verbatim):** this is pump truck in focus so verdict bad this is pump truck in focus so verdict bad this is drum alright but one it is partial, two it is vertical not titled, three no truck attached, four size is too small, five partial crop and finally this is a manhole rings might be back part of a truck. this is bad because too zoomed in, no titled solid cylinder, no truck is within view.

**Card diff (v01→v02):**

```diff
--- v01/card.json
+++ v02/card.json
@@ -1,8 +1,8 @@
 {
   "display_name": "Concrete Mixer Truck",
-  "must_have": "A concrete mixer truck carries a large rotating mixing drum on its chassis, usually behind the cab. The drum is a cylinder mounted at a tilt — angled upward toward the rear — with a round opening at the back, often a ladder on its side and a discharge chute under the opening. This tilted cylindrical drum is the defining feature. If you cannot clearly see it on the vehicle in focus, the answer is not a concrete mixer truck.\n",
+  "must_have": "A concrete mixer truck carries a large rotating mixing drum on its own chassis, usually behind the cab. The drum is a cylinder mounted at a tilt — angled upward toward the rear, never standing vertical — with a round opening at the back, often a ladder on its side and a discharge chute under the opening. This tilted cylindrical drum is the defining feature, and it must be mounted on the truck that is the main subject of the crop. Two things must both be true: the vehicle in focus is itself a truck (cab, chassis or wheels visible), and the tilted drum is clearly carried by THAT vehicle, not by a different truck in the background. If the drum belongs to a background truck, the cylinder is vertical, or no truck is in view, the answer is not a concrete mixer truck.\n",
   "accept": "- the tilted drum is visible from the front, side or rear, even if partly occluded, provided its angled cylindrical shape AND its mounting on the vehicle in focus are both clear\n- a rear view that shows the drum's round opening, chute or discharge funnel\n- the drum is in focus and belongs to the main vehicle of the crop, not a background truck\n- a small or slightly blurry crop counts only if the tilted drum is still recognizable on the main vehicle\n",
-  "reject": "- a concrete pump truck: a long articulated boom arm with a pipeline and hydraulic stabilizer legs extended from the sides of the chassis, and NO tilted drum; the chassis above the wheels is empty when the boom is raised, full when folded. A pump truck often parks directly behind a mixer truck — judge the vehicle in focus, not its neighbour\n- a vacuum excavation or tanker truck: a large stationary horizontal or boxy storage tank, sometimes with an articulated suction hose; a stationary tank is not a tilted rotating drum\n- a dump/tipper truck (open box that tilts), flatbed, chassis cab, box van or trailer\n- a mobile crane, excavator, loader, roller or forklift\n- only a tiny out-of-focus sliver of another truck's drum in the background\n- the drum is out of focus, or cut off entirely by the crop\n- manhole rings, construction materials, a person, an animal, or any non-vehicle structure\n- a crop too small or fragmentary to identify a truck\n",
+  "reject": "- a concrete pump truck: a long articulated boom arm with a pipeline and hydraulic stabilizer legs extended from the sides of the chassis, and NO tilted drum of its own; the chassis above the wheels is empty when the boom is raised, full when folded. A pump truck often parks directly behind a mixer truck — judge the vehicle in focus, not its neighbour. If the vehicle in focus is a pump truck, the verdict is bad even when a mixer truck or its drum is visible behind or beside it; a background drum never makes the crop a mixer\n- a vacuum excavation or tanker truck: a large stationary horizontal or boxy storage tank, sometimes with an articulated suction hose; a stationary tank is not a tilted rotating drum\n- a dump/tipper truck (open box that tilts), flatbed, chassis cab, box van or trailer\n- a mobile crane, excavator, loader, roller or forklift\n- a drum that belongs to another truck in the background, even a clearly visible one, while the vehicle in focus is not a mixer; a background drum sliver is not a mixer\n- the drum is out of focus, or cut off entirely by the crop\n- manhole rings or stacked concrete rings: vertical cylinders standing alone with no truck attached — vertical is not tilted, and no truck means no mixer; also construction materials, a person, an animal, or any non-vehicle structure\n- a crop too small, fragmentary or so zoomed-in that no truck (cab, chassis or wheels) is in view and no complete tilted drum can be confirmed; a curved fragment alone is not a drum\n",
   "confusable": [
     "concrete_pump_truck",
     "dump_truck",
@@ -15,11 +15,11 @@
   "checklist": [
     {
       "key": "target_part",
-      "question": "is a large rotating mixing drum visible on the vehicle?"
+      "question": "is a large rotating mixing drum mounted at a tilt on the vehicle in focus (not on a background truck)?"
     },
     {
       "key": "competing_structure",
-      "question": "is a pump boom, suction hose, stationary tank, tipping body, flat bed or crane jib visible instead?"
+      "question": "is a pump boom, suction hose, stationary tank, vertical ring stack, tipping body, flat bed or crane jib visible instead?"
     },
     {
       "key": "crop_quality",
```

### Freeze (round cap reached)

- Reason: **round-cap**; election round 2, last completed round 2.
- Final card **v02** `cb41fb7b8f66e698eca506c791764988d3f6c183f5a7848c725d41867a4fd73b`.
- Card chain head `hitl/cards/v02/record.json` `751d35ece98e08be…`; source scores `hitl/round-02/scores.json` `38649e0bc9b80c44…`.
- Final carry-forward: **refused** (arm None, dial None).

Post-freeze mutation refusal is active: any card edit is FATAL and there is no round-3 interface. Further improvement is a NEW experiment decision for the owner.

## 10. What this could not conclude

- **1% is not certified.** The selected arm's FA is 1/161 = 0.62% with a Wilson ceiling of 3.43%; a single false accept on 161 bad crops cannot establish ≤1%. The sealed box was never opened, so there is no independent confirmation.
- **The sealed 25% is unread.** 82 held-back boxes are label-free and were never sent or read (ticket 14 did not run, by plan §7). They cannot certify anything; no sealed number exists for this class.
- **Single class, single site, single scene.** Nothing here transfers to another class or site without its own run and its own dial. No pooling.
- **The separation gate is the binding result.** The rate bar passes but the one false accept (c0127@0.85) sits above the mechanical dial 0.0. A higher dial (0.9) would defer it and still pass the rate bars, but the dial is mechanically derived (minimum touches, plan §8) and §7 forbids re-tuning it to satisfy separation; this is a stop-and-report, not a PASS.
- **The dial was found on the working set.** t=0.0 is the mechanical minimum-touches point, not a re-validated optimum; no re-tuning after the freeze.
- **Temp 0.1 is not fully deterministic.** Rates carry reply noise; the card fixed c0107 in arm A but not in arms B/C, so the example arms still misidentify the round-2 target.
- **FR is bounded by the owner ceiling, not the bar.** 1/85 = 1.18% at the dial is under 10%, but the bar itself does not limit FR.

Freeze reason `round-cap`: the round cap is reached. Any further improvement is a NEW experiment decision for the owner.

## 11. Integrity — every exclusion, every drop, every incident

- **Preflight (`preflight.json`):** 419 annotated boxes → 386 eligible (116 good / 270 bad). Excluded 33: 31 contaminated-crop only + 2 crop-path collision (those 2 are also contaminated, so the reason counts {'contaminated_crop': 33, 'crop_path_collision': 2} overlap). 2 collision boxes share one crop path across two source images (`dump/api` vs `inf/cv2`) → integrity_collision → queued for human verification (`uncertain_queue.json`, needs_human_verification=true), never silently dropped. Unclaimed crop files: 0.
- **Split (`split.json`, seed 20261110):** 386 eligible − 58 spent = 328 pool (171 images); target held-back fraction 25% → 246 working (124 images) + 82 held-back (47 images), rounding deviation 0 (target 82 = achieved 82). 171 basename units, 0 multi-image units. Eligibility box-id set sha256 `33c1f418396aeb0f…`.
- **Runs (all committed `measurement_run.json`):**

| run | records | seeded | to send | prompt max/avg | latency avg/max | invalid JSON | downscaled | all fit |
|---|---|---|---|---|---|---|---|---|
| baseline (10b) | 738 | 246 | 492 | 5345/1967.3 | 1.35/23.2291 | 0 | 0 | True |
| round 1 (12c) | 738 | 0 | 738 | 5529/2151.3 | 1.44/43.9137 | 0 | 0 | True |
| round 2 (13b) | 738 | 0 | 738 | 5737/2359.3 | 1.38/22.8487 | 0 | 0 | True |

  Every matrix is complete (738/738 = 246 crops × 3 arms), 0 invalid JSON, 0 downscaled, all fit the 8192 window. The held-back 82 boxes are recorded as never read in all three runs.

- **Ticket 12c incidents (round 1, integrity log preserved in `12c-round-1-rerun.md`):** the round-1 run spanned three invocations (423 + 315 + 1 pairs).
  - *Incident A — orphaned server:* the owner's PC restarted mid-run after 423/738 pairs; the local wrapper died and the kernel released the OS lock, but the remote vLLM server (separate GPU box) kept running (port 9013 OPEN). Recovered via the wrapper's own `run_safety.ServerControl.stop_and_verify` (single SSH connection, in-connection nvidia-smi poll — no SSH polling): released=True, GPU 1/2 at 4 MiB, port 9013 open after stop=False.
  - *Incident B — NULL crash-tail merge:* the restart left an unterminated NULL-padded partial row (NTFS zero-fill). The first resume read 423 clean pairs and sent the 315 missing, but the append landed after the corrupt tail with no separating newline, merging the partial row with the first new row (c0179 arm-a) into one invalid 1962-byte line; the final read raised JSONDecodeError (inner rc=1) and the wrapper released the GPUs on that failure. Recovery was data-only (NO script change): the corrupt original was backed up outside the repo, then the single corrupt segment was atomically dropped (temp + fsync + os.replace), preserving the 737 valid rows byte-for-byte. The final resume re-sent the one missing pair (c0179 arm-a), completing 738/738. Every committed row is runner-written under v01; no rate or reply was hand-edited.
  - *Follow-up (owner requested, pending approval):* a small crash-recovery BUILD ticket (orphaned-server detection + corrupt-tail truncation). New code, so per R9 it is its own fresh chat — NOT part of ticket 15.
- **Ticket 13b (round 2) ran clean:** a single invocation, 738/738, 0 invalid JSON, 0 downscaled, all fit; no incident.
- **Label hygiene:** labels join LOCALLY from `mapping_working.json` after every reply exists; nothing is sent with a label. Manifest, mapping and prompt hashes are verified at every scoring step (`score_measurement.load_and_validate`); the held-back side is never read.
- **Automatic GPU release (R6):** the committed `gpu_release.json` (run root, written by the wrapper on the 13b completion path):

```
ts=2026-11-12T09:14:10+00:00 reason=completion inner_rc=0 released=True detail=GPU 1: 4 MiB, GPU 2: 4 MiB
```

  One-shot port check at report time: `PORT 9013 192.168.55.23: refused/closed -> ConnectionRefusedError` (server stopped). GPUs 0/5 are miraz's — never touched. No run needs the server; it was not started.
- **Freeze:** `hitl/freeze.json` reason round-cap; post-freeze mutation refusal active (any card edit FATAL, no round 3).

```
gpu_release.json: released=True detail=GPU 1: 4 MiB, GPU 2: 4 MiB
port 9013: ConnectionRefusedError (server stopped, verified one-shot)
```
*(gpu_release.json + one-shot port check, committed)*

## 12. Spot-checks — read-only re-derivation

Each number below is re-derived independently from the committed raw round-02 log (`measurement.jsonl`) with labels joined locally from `mapping_working.json` — not by calling the scorer — and compared to the committed `scores.json` / `freeze.json`. No sends, no re-tuning.

```
[PASS] working population (n, good, bad)
        independent=(246, 85, 161)
        committed  =(246, 85, 161)
[PASS] arm-a touches num/den @ dial 0.0
        independent=(3, 246)
        committed  =(3, 246)
        flagged=['c0261', 'c0278'] FA=['c0127']
[PASS] arm-a false_accept num/den
        independent=(1, 161)
        committed  =(1, 161)
        FA crop+conf=[('c0127', 0.85)]
[PASS] arm-a false_reject num/den
        independent=(1, 85)
        committed  =(1, 85)
        FR crop=['c0023']
[PASS] c0107 arm-a verdict (round-2 target cleared)
        independent='bad'
        committed  ='bad'
        seen_class='concrete_pump_truck' conf=0.95
[PASS] separation violations (crop, conf)
        independent=[('c0127', 0.85)]
        committed  =[('c0127', 0.85)]
        raw FA total=1 ok=False
[PASS] strict dropped crop count
        independent=12
        committed  =12
        ids match=True
[PASS] strict population
        independent=234
        committed  =234
[PASS] card v02 sha256
        independent='cb41fb7b8f66e698eca506c791764988d3f6c183f5a7848c725d41867a4fd73b'
        committed  ='cb41fb7b8f66e698eca506c791764988d3f6c183f5a7848c725d41867a4fd73b'
[PASS] round-02 matrix rows / distinct pairs
        independent=(738, 738)
        committed  =(738, 738)
        per-arm={'arm-a': 246, 'arm-b': 246, 'arm-c': 246}
```

**10/10 checks PASS.**
*(re-derived by scripts/build_report.py run_spot_checks, read-only)*

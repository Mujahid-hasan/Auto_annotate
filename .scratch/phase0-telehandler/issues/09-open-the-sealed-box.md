# 09 — Open the sealed box, once

**What to build:** Reveal the held-back quarter for the first time, apply the threshold fixed on
the working set unchanged, and compare the two. Delivers the overfit check and the verdict
produced mechanically by the decision bar.

**Blocked by:** 08 (Score and curve).

**Status:** resolved (2026-11-08, human present; opened once at 16:58:04 UTC)

**Fixed dial from ticket 08:** arm B, twins-allowed, confidence threshold **0.9**
(`reports/phase0/telehandler/scores.json` → `carry_forward_dial`). Working-set result at
that dial: FA 0/201, touches 389/823 = 47.3% → MARGINAL (provisional). Apply unchanged.

- [x] The held-back manifest and its labels exist only after the working-set threshold is fixed
- [x] The threshold applied is exactly the one recorded from the working set
- [x] Working versus held-back comparison is reported with intervals on both sides
- [x] The verdict is applied mechanically from the decision bar, with no adjustment
- [x] The downgrade rule is applied if the held-back result degrades past its stated limits
- [x] The box is recorded as opened, with a timestamp, and is never opened again

## How it ran

- Server had to be restarted first (9013 refused connections): one SSH,
  `GPUS=1,2 PORT=9013 MAXLEN=4096 bash ~/auto-annotate/launch_vl_only.sh`;
  `/v1/models` returned 200 with `qwen3-vl-verification`, max_model_len 4096.
  Human approved the restart and the opening before either happened.
- `scripts/stage_held_back.py` re-derived the split from seed `20261108`: the 823
  working ids **and source hashes** match the committed manifest exactly; 274
  held-back boxes / 166 images staged label-free into `staged_held/` (0 label
  tokens in 274 names + 274 records). Opening timestamp in `box_opened.json`:
  **2026-11-08T16:58:04+00:00**. The script refuses to run again.
- `scripts/run_sealed.py` sent arm B only, prompt hash
  `adfbc102e7a75293e25418093b8bf34a186845cc9369e271a45298b3b7b5c63d` (verified
  equal to the measurement run), temperature 0.1. **Incident:** two runner
  instances overlapped (this session and a parallel chat), so ~138 crops were
  sent twice; the parallel session deduplicated to one kept row per crop and
  quarantined the redundant rows in `raw_sealed_duplicates.jsonl` (gitignored).
  14 crops had differing replies; exactly one action at t=0.9 differs (c0699,
  human-good, accept vs flag — no FA either way), so rates and verdict are
  unaffected. A resume invocation sent the 22 still-missing pairs. Final:
  274/274 unique records, 0 retries, 0 failures, 0 invalid JSON, prompt tokens
  max 2241 (fits 4096), no downscaling. Full history in `sealed_run.json →
  invocation_history`. A complete `sealed_run.json` makes the runner refuse to
  re-send.
- `scripts/score_sealed.py` joined labels locally from `mapping_held_back.json`
  and applied exactly t=0.9 from `carry_forward_dial` — no sweep. One fix during
  the run: example boxes are spent, but other boxes on an example image stay
  eligible, so 3 sealed crops (c0310, c0311, c0506) come from example images;
  the strict column drops them and is reported as the pessimistic check, as in 08.

## Result (console output, `sealed_console.log`)

```
 false_accept: working 0/201 = 0.0000 [0.0000, 0.0188] | sealed 0/64 = 0.0000 [0.0000, 0.0566]
 false_reject: working 68/622 = 0.1093 [0.0872, 0.1363] | sealed 19/210 = 0.0905 [0.0587, 0.1370]
         flag: working 389/823 = 0.4727 [0.4388, 0.5068] | sealed 120/274 = 0.4380 [0.3805, 0.4972]
     coverage: working 434/823 = 0.5273 [0.4932, 0.5612] | sealed 154/274 = 0.5620 [0.5028, 0.6195]
      touches: working 389/823 = 0.4727 [0.4388, 0.5068] | sealed 120/274 = 0.4380 [0.3805, 0.4972]
population: working n=823 (good 622 / bad 201) | sealed n=274 (good 210 / bad 64)
bar at the dial: working -> MARGINAL (provisional) | sealed -> MARGINAL | sealed strict -> MARGINAL (touches 118/271, FA 0/63)
FA rule  : sealed FA > 2x working FA AND sealed FA > 2% -> triggered=False (working 0.0, sealed 0.0)
flag rule: sealed flag rate > working flag rate + 10 points -> triggered=False (working 0.4727, sealed 0.4380, delta -3.47 points)
Downgrades: 0; working MARGINAL (provisional) -> final MARGINAL (provisional)
```

Sealed FA 0/64 (Wilson ceiling 5.66% — 274 crops cannot certify 1%); touches
43.8%, 3.5 points **below** working. Neither downgrade rule triggered. The
headline stays the working-set number: **MARGINAL, provisional**. Full detail
in `sealed_scores.json`; 43 tests still pass.

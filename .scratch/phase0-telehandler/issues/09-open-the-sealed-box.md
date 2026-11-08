# 09 — Open the sealed box, once

**What to build:** Reveal the held-back quarter for the first time, apply the threshold fixed on
the working set unchanged, and compare the two. Delivers the overfit check and the verdict
produced mechanically by the decision bar.

**Blocked by:** 08 (Score and curve).

**Status:** ready-for-agent (08 resolved 2026-11-08)

**Fixed dial from ticket 08:** arm B, twins-allowed, confidence threshold **0.9**
(`reports/phase0/telehandler/scores.json` → `carry_forward_dial`). Working-set result at
that dial: FA 0/201, touches 389/823 = 47.3% → MARGINAL (provisional). Apply unchanged.

- [ ] The held-back manifest and its labels exist only after the working-set threshold is fixed
- [ ] The threshold applied is exactly the one recorded from the working set
- [ ] Working versus held-back comparison is reported with intervals on both sides
- [ ] The verdict is applied mechanically from the decision bar, with no adjustment
- [ ] The downgrade rule is applied if the held-back result degrades past its stated limits
- [ ] The box is recorded as opened, with a timestamp, and is never opened again

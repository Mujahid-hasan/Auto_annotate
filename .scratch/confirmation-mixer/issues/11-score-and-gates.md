# 11 — Score, curves, arm selection — the hard gates

**What to build:** every rate with numerator/denominator/Wilson 95%, full curves,
the mechanical dial per arm, the pre-registered arm winner, and the two fail-closed
gates (confidence separation, FR ceiling) that decide whether the sealed box may
ever open.

**Blocked by:** 10b

**Status:** ready-for-agent

- [x] TDD: failing tests first for scoring math, dial rule (minimum touches among
      FA ≤1% thresholds, ties to lowest), arm-selection rule (among arms meeting
      FA ≤1%: minimum touches, tie → lower prompt token cost), the separation
      check, and FR-at-dial. Then implement until green; paste test summary.
- [x] Full curve, ALL rows, committed as CSV; no cherry-picking. Trivial baselines
      (always-good/bad/uncertain) as rows. Twins-allowed AND strict columns.
- [x] SEPARATION GATE (fail-closed): 100% of raw false accepts must sit below the
      chosen dial's confidence. Any FA at/above the dial → FATAL, no sealed
      opening, report to owner. Paste the check output.
- [x] FR at the dial reported against the owner's ceiling (plan §9, proposed
      ≤10% of good crops; owner sets/waives it before this ticket runs). Ceiling
      breach → reported to owner, never silently accepted.
- [x] Winner arm + dial + prompt hashes written to a carry-forward record — the
      ONLY configuration ticket 14 may send.
- [x] Labels joined locally from annotations/staged mapping only; every join
      step hash-verified (Phase 0 pattern).
- [x] No sends, no server in this ticket.
- [x] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `11:`.
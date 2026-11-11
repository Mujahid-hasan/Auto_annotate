# 12a — HITL round tooling build (no sends, no owner session yet)

**What to build:** the round tooling tickets 12b/12c (and 13a/13b) will use:
confusion queue, verbatim answer recording, card update + re-hash, freeze
record + post-freeze edit refusal, re-run/re-score plumbing, round log.
Working-set inputs only. Built and dry-proven here; ZERO sends.

**Blocked by:** 11

**Status:** ready-for-agent

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build, this file), 12b (owner session), 12c (re-run + re-score).
Criteria unchanged, only distributed.

## Acceptance criteria

- [ ] TDD at the deterministic seams: input scoping (held-back/sealed paths
      REJECTED by the tooling itself — board rule R5, no attestation logs),
      card-diff/hash math, freeze-refusal logic. Failing tests first; paste the
      test summary.
- [ ] Input scoping: the round tooling accepts ONLY working-set artifacts and
      the current card as inputs.
- [ ] Confusion queue built from ticket 11's committed outputs; answer
      recording verbatim; card diff + new prompt hash (raw bytes) committed
      together; old prompt hash stays in history — nothing overwritten.
- [ ] Freeze machinery: freeze-record writer (final card hash, final prompt
      hashes, final carry-forward arm + dial) and code refusal of any card
      edit after freeze until the run closes.
- [ ] Re-run + re-score path reuses ticket 10's mechanics and re-applies all
      ticket 11 gates; carry-forward record updated; no duplicated math.
- [ ] Round log format: round number, answers, card diff, hashes, new rates —
      the log ticket 15 reproduces.
- [ ] ORCHESTRATOR PLUG-IN: named stage(s) wired into ticket 03's state machine
      invoking this ticket's committed script(s) (no duplicated math); `--dry`
      exercise covers them; the independent fallback commands still work.
- [ ] NO SENDS, and the owner election is NOT asked yet (that is 12b); the
      server stays stopped.
- [ ] One commit, message starts `12a:`.

**12b inherits:** the owner election, confusion-queue session, answers, card
diff + hash. **12c inherits:** the re-run, re-score, round log, GPU release,
round-2-or-freeze decision.
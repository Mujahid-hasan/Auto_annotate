# 12c — HITL round 1: working-set re-run + re-score

**What to do:** re-run the working set under the round-1 card (12b) and
re-score. NO new code (12a tooling, ticket 10 mechanics, ticket 11 gates).
The sealed side is neither sent nor read.

**Blocked by:** 12b — owner elected a round. If 12b recorded a skip, this
ticket is closed skipped-with-record (freeze already written there).

**Status:** ready-for-agent

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build), 12b (owner session), 12c (re-run + re-score, this file).
Criteria unchanged, only distributed.

## Acceptance criteria

- [ ] Working set re-run (all three arms, same settings) via ticket 10's
      mechanics and re-scored; all ticket 11 gates re-applied; carry-forward
      record updated. Old prompt hash stays in history — nothing overwritten.
- [ ] Round number, answers, card diff, hashes, and new rates logged in the
      round log that ticket 15 reproduces.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] Ends with the owner's recorded decision: round 2 (13a) or freeze. If
      freeze: write the freeze record here (final card hash, final prompt
      hashes, final carry-forward arm + dial) and close 13a/13b as
      skipped-with-record.
- [ ] One commit, message starts `12c:`.
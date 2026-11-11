# 13b — HITL round 2: re-run + re-score, then the card freezes

**What to do:** re-run the working set under the round-2 card (13a), re-score,
and write the FREEZE record. After this ticket the card is frozen: no further
tuning before the sealed box opens. NO new code.

**Blocked by:** 13a

**Status:** ready-for-agent

Split record: ticket 13 was split 2026-11-11 (owner-approved, R9) into 13a
(owner answers + card) and 13b (re-run + freeze record, this file). Criteria
unchanged, only distributed.

## Acceptance criteria

- [ ] Working set re-run (three arms, same settings) and re-scored via ticket
      10's mechanics; all ticket 11 gates re-applied; carry-forward record
      updated. Old prompt hash stays in history.
- [ ] FREEZE record written at the end: final card hash, final prompt hashes,
      final carry-forward (arm + dial). The 12a freeze refusal is active: any
      card edit after freeze is refused by code until the run closes.
- [ ] No round 3 exists. Any request for one goes to the owner as a NEW
      experiment decision, never as an extension of this run.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] One commit, message starts `13b:`.
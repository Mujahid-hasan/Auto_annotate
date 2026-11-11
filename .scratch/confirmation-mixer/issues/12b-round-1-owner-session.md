# 12b — HITL round 1: owner session (election, answers, card update)

**What to do:** the model's confused working-set cases reach the owner; the
owner's answers update the reference card under a new prompt hash. NO sends,
NO new code (tooling built in 12a). The sealed side is neither sent nor read.

**Blocked by:** 12a

**Status:** ready-for-agent

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build), 12b (owner session, this file), 12c (re-run + re-score).
Criteria unchanged, only distributed.

## Acceptance criteria

- [ ] OWNER ELECTION recorded: a round runs only if the owner chooses it after
      seeing ticket 11's results. Skipping is a valid, recorded outcome.
- [ ] If the owner SKIPS: record the skip, write the freeze record (card
      unchanged since approval — final card hash, final prompt hashes, final
      carry-forward arm + dial), and close 12c/13a/13b as skipped-with-record.
      Stop here.
- [ ] Confusion queue presented to the owner (HUMAN GATE); answers recorded
      verbatim.
- [ ] Card diff + new prompt hash (raw bytes) committed together; old hash
      stays in history.
- [ ] Input scoping enforced by the 12a tooling (working-set only, R5).
- [ ] NO SENDS in this ticket; the server stays stopped.
- [ ] One commit, message starts `12b:`.

**12c inherits:** the working-set re-run, re-score, round log, GPU release,
and the owner's round-2-or-freeze decision.
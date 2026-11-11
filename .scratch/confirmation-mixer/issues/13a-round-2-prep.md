# 13a — HITL round 2 prep: owner answers + card update (conditional)

**What to do:** the second and FINAL improvement round's owner session, only
if the owner elected it at the end of 12c. NO sends, NO new code (12a tooling).
The sealed side is neither sent nor read.

**Blocked by:** 12c — its log must record the owner electing round 2. If the
owner froze or skipped instead, 13a AND 13b are closed skipped-with-record —
the freeze stands, nothing runs.

**Status:** ready-for-agent

Split record: ticket 13 was split 2026-11-11 (owner-approved, R9) into 13a
(owner answers + card, this file) and 13b (re-run + freeze record). Criteria
unchanged, only distributed.

## Acceptance criteria

- [ ] Precondition verified from 12c's log: the owner elected round 2.
- [ ] Same input scoping as round 1 (12a tooling, board rule R5): working-set
      artifacts and the current card only; held-back/sealed paths rejected by
      the tooling itself.
- [ ] Owner answers recorded verbatim; card diff + new raw-byte prompt hash
      committed together; old hash stays in history.
- [ ] NO SENDS in this ticket; the server stays stopped.
- [ ] One commit, message starts `13a:`.

**13b inherits:** the re-run, re-score, freeze record, GPU release.
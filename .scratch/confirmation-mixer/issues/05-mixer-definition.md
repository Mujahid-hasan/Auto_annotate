# 05 — Mixer definition, owner-approved and hash-locked

**What to build:** the mixer class definition in the Phase 0 shape
(must-have / accept / reject / confusable), drafted from the kept design crops and
their "because X" reasons, approved by the owner BEFORE any scored run, then
hash-locked so later edits are visible.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Definition drafted into the mixer entry of `configs/classes.yaml` and a
      dated definition doc under `docs/verification/`, same shape as the approved
      telehandler definition. Confusable list includes the classes actually seen
      in the kept bad crops, not guesses.
- [ ] OWNER APPROVAL recorded with date before any measurement (HUMAN GATE).
      The approval record is a hard precondition checked by the runner — no
      approval file, no run.
- [ ] Rendered prompt text hashed over RAW BYTES (never read_text normalization);
      hash stored in the definition doc and run metadata schema.
- [ ] If discovery (ticket 08) later demands an amend: it comes back to this
      ticket, re-approves, re-hashes — the old hash stays in history. No silent
      edits.
- [ ] No sends, no server in this ticket.
- [ ] One commit, message starts `05:`.
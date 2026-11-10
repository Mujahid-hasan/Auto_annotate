# 12 — HITL round 2 (conditional) — then the card freezes

**What to build:** the second and FINAL improvement round, only if the owner elects
it at the end of ticket 11. After this ticket the card is frozen: no further
tuning before the sealed box opens.

**Blocked by:** 11

**Status:** ready-for-agent

- [ ] Precondition: ticket 11's log records the owner electing round 2. If the
      owner froze instead, this ticket is closed as skipped-with-record — the
      freeze stands, nothing runs.
- [ ] Same input scoping as ticket 11 (board rule R5): round tooling accepts
      working-set artifacts and the current card only; held-back/sealed paths
      rejected by the tooling.
- [ ] Owner answers recorded verbatim; card diff + new raw-byte prompt hash
      committed; working set re-run (three arms) and re-scored; all ticket 10
      gates re-applied; carry-forward record updated.
- [ ] FREEZE record written at the end: final card hash, final prompt hashes,
      final carry-forward (arm + dial). The runner checks the freeze record —
      any card edit after freeze is refused by code until the run closes.
- [ ] No round 3 exists. Any request for one goes to the owner as a NEW experiment
      decision, never as an extension of this run.
- [ ] AUTOMATIC GPU RELEASE (if a re-run happened): server stopped, nvidia-smi
      idle-baseline output pasted.
- [ ] One commit, message starts `12:`.
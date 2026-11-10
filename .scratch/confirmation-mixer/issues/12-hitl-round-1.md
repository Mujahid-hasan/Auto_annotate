# 12 — HITL round 1 (owner-gated, working-set inputs only)

**What to build:** the model's confused working-set cases reach the owner; the
owner's answers update the reference card; the working set re-runs and re-scores
under a new prompt hash. The sealed side is neither sent nor read.

**Blocked by:** 11

**Status:** ready-for-agent

- [ ] OWNER ELECTION recorded: this ticket runs only if the owner chooses a round
      after seeing ticket 11's results. Skipping it is a valid, recorded outcome.
- [ ] Input scoping (board rule R5): the round tooling accepts ONLY working-set
      artifacts and the current card as inputs — held-back/sealed paths are
      rejected by the tooling itself. No attestation logs, no ceremony.
- [ ] Confusion queue presented to owner (HUMAN GATE); answers recorded verbatim;
      card diff + new prompt hash (raw bytes) committed together.
- [ ] Working set re-run (all three arms, same settings) and re-scored via ticket
      10's mechanics; gates re-applied; carry-forward record updated. Old prompt
      hash stays in history — nothing overwritten.
- [ ] Round number, answers, card diff, hashes, and new rates logged in the round
      log that ticket 15 reproduces.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] Ends with the owner's recorded decision: round 2 (ticket 13) or freeze.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `12:`.
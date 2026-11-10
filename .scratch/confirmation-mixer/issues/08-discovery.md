# 08 — Discovery pass (arm A), error analysis only

**What to build:** the working set through arm A to find which rejection categories
the mixer definition misses — contact sheets and `seen_class` clusters, no reported
numbers. Ends with a recorded decision: amend (back to 05) or proceed.

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] Owner decision recorded before sending: discovery arm A only (Phase 0
      pattern); temperature 0.1. Any change requires the owner's explicit word.
- [ ] Every working crop sent exactly once (lock held, ticket 02); complete-record
      count pasted; zero invalid JSON tolerated — any parse failure halts and is
      reported, never skipped.
- [ ] Every false accept rendered to a contact sheet and clustered by `seen_class`;
      cluster counts pasted. `seen_class` is the model's claim, never ground truth.
- [ ] Decision recorded in run metadata: amend definition (ticket 05 re-opens,
      re-approves, re-hashes; measurement re-runs) or proceed with arm A records
      seeding measurement verbatim.
- [ ] Discovery produces NO reported rate. Only ticket 10 may report numbers.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] One commit, message starts `08:`.
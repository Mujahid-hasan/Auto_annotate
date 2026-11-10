# 15 — Report + owner review

**What to build:** the one-page confirmation verdict in Phase 0 §12 order, every
number traceable to a committed artifact, plus the confirmation-specific sections
(FR at dial, HITL round log, separation check). Then the owner's review addendum.

**Blocked by:** 14

**Status:** ready-for-agent

- [ ] `reports/confirmation/mixer/REPORT.md` written from committed artifacts ONLY
      — no new sends, no re-tuning, no recomputation from uncommitted sources.
- [ ] Section order: verdict first (with provisional label), full curve (all rows),
      arms A/B/C comparison incl. the C-arm decision rule outcome, twins-vs-strict,
      baselines, false accepts by category, limits (what 25% sealed cannot certify),
      integrity (every exclusion/drop/incident).
- [ ] Confirmation extras: FR at the dial vs the owner ceiling; the HITL round log
      (answers, card diffs, hashes, per-round rates); the separation-gate output.
- [ ] Every claim has pasted output or a committed artifact reference behind it;
      spot-check at least 5 numbers by re-deriving read-only (paste the checks).
- [ ] Confirmation statement: does the template transfer? Explicit answer with the
      evidence boundary stated — one site, one scene per class, no pooling.
- [ ] Server state verified stopped, GPUs released (final nvidia-smi paste).
- [ ] OWNER REVIEW (HUMAN GATE): review focus and addendum follow the Phase 0
      pattern — approved wording appended, committed separately.
- [ ] HANDOFF.md refreshed: resume point, ticket table, paste-ready prompt.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit per artifact, messages start `15:`.
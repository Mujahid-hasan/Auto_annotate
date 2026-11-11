# 10a — Measurement build: runner + orchestrator plug-in (no sends)

**What to build:** the measurement runner that will send the complete crop×arm
matrix (working set, arms A/B/C) in ticket 10b — built and dry-proven here with
ZERO sends. Reuses the discovery/dry-run machinery; no duplicated math.

**Blocked by:** 09

**Status:** ready-for-agent

Split record: ticket 10 was split 2026-11-11 (owner-approved, R9) into 10a
(build, this file) and 10b (live run). Criteria unchanged, only distributed.

## Acceptance criteria

- [ ] TDD at the deterministic seams: complete-matrix arithmetic (crop×arm
      completeness; retries/failed/invalid counted, never skipped), arm-A seed
      hash-equality check, resume/dedup logic. Failing tests first; paste the
      test summary.
- [ ] Definition approval + prompt hash precondition checked BY CODE before the
      first send (ticket 06 gate). Hash over raw bytes, recorded in run metadata.
- [ ] Every working crop × arms A/B/C sent exactly once by construction;
      retries/failed pairs/invalid JSON halt fail-closed; resume-safe under the
      ticket-02 lock.
- [ ] Arm-A seeding path: if discovery found no missing category, arm A is
      seeded VERBATIM from discovery records (hash equality proven), not re-sent.
- [ ] Temperature 0.1, max_model_len 8192, ticket-08 downscale policy
      (`max_side=0`, native bytes, fail-closed overflow) — recorded per row and
      in run metadata; owner decisions block included.
- [ ] Labels never in prompts, filenames, or server logs; label join happens
      later, locally, in scoring only.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine as a
      named stage invoking this ticket's committed script (no duplicated math);
      `--dry` exercise covers the stage; the independent fallback command still
      works.
- [ ] REAL-DIR LAUNCH DECISION recorded: gates 01/02 were settled in tickets
      05/06 before the orchestrator existed, and `--frozen-setup` skips the
      round elections the mixer plan keeps — decide here whether 10b launches
      through the orchestrator or the independent fallback, and record the
      choice with its reason.
- [ ] NO SENDS in this ticket; the server stays stopped (nothing started, so
      no GPU-release proof is required here).
- [ ] One commit, message starts `10a:`.

**10b inherits:** the live run, complete-matrix proof, arm-A seed proof,
automatic GPU release, `10b:` commit.
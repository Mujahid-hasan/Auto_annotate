# 10b — Measurement live run: all three arms, working set

**What to do:** run the complete crop×arm measurement matrix built in 10a —
the raw material for every reported number. Nothing held-back is sent or read.
NO new code in this ticket (R9 split: the build happened in 10a).

**Blocked by:** 10a

**Status:** ready-for-agent

Split record: ticket 10 was split 2026-11-11 (owner-approved, R9) into 10a
(build) and 10b (live run, this file). Criteria unchanged, only distributed.

## Acceptance criteria

- [ ] Definition approval + prompt hash precondition re-checked by code before
      the first send; hash over raw bytes recorded in run metadata (pasted).
- [ ] Every working crop × arms A/B/C present exactly once; complete-matrix
      count pasted; retries/failed pairs/invalid JSON all zero — any nonzero
      halts the ticket until explained in writing.
- [ ] If discovery found no missing category: arm A seeded VERBATIM from
      discovery records (hash equality proven, pasted), not re-sent.
- [ ] Temperature 0.1, max_model_len 8192, downscale policy from ticket 08 —
      recorded per row and in run metadata; owner decisions block included.
- [ ] Lock held throughout (ticket 02); resume-safe if interrupted.
- [ ] Labels never in prompts, filenames, or server logs; label join happens
      later, locally, in scoring only.
- [ ] Launch path follows 10a's recorded decision (orchestrator stage or
      independent fallback); both produce the same artifacts.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] One commit, message starts `10b:`.
# 10 — Measurement: all three arms, working set

**What to build:** the complete crop×arm measurement matrix on the working set —
the raw material for every reported number. Nothing held-back is sent or read.

**Blocked by:** 09

**Status:** ready-for-agent

- [ ] Definition approval + prompt hash precondition checked by code before the
      first send (ticket 06 gate). Hash over raw bytes, recorded in run metadata.
- [ ] Every working crop × arms A/B/C present exactly once; complete-matrix count
      pasted; retries/failed pairs/invalid JSON all zero — any nonzero halts the
      ticket until explained in writing.
- [ ] If discovery found no missing category: arm A seeded VERBATIM from discovery
      records (hash equality proven, pasted), not re-sent.
- [ ] Temperature 0.1, max_model_len 8192, downscale policy from ticket 08 —
      recorded per row and in run metadata; owner decisions block included.
- [ ] Lock held throughout (ticket 02); resume-safe if interrupted.
- [ ] Labels never in prompts, filenames, or server logs; label join happens
      later, locally, in scoring only.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `10:`.
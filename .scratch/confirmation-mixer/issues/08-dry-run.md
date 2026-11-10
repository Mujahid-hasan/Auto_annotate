# 08 — Dry run + token measurement, three arms

**What to build:** real token measurements for arms A/B/C on the largest and
median mixer crops before any full run, with the downscale policy fixed for
mixer's big crops (max side up to ~2,500 px) — and the GPUs returned afterwards,
automatically.

**Blocked by:** 02, 03, 07

**Status:** ready-for-agent

- [ ] OWNER SERVER GO-AHEAD recorded before launch (HUMAN GATE). Launch per
      QUICKSTART §2: `GPUS=1,2 PORT=9013 MAXLEN=8192 bash ~/auto-annotate/launch_vl_only.sh`.
      GPUs 0 and 5 never touched.
- [ ] Sample = largest ~2% of staged working crops + a ~2% median sample
      (arithmetic pasted), sent through all three arms; real `usage.prompt_tokens`
      recorded per request.
- [ ] Downscale policy decided from the measurements, written down, and applied
      identically to all later runs; any downscaled crop flagged per row.
- [ ] FAIL-CLOSED: any arm over the window → FATAL stop and report; never silently
      truncate.
- [ ] Example counts for B (~2.5% of pool) and C (~5%) rendered and token-measured;
      the C-arm decision rule (≥5 touch-points at FA ≤1%) restated in the ticket
      log so ticket 11 applies it verbatim.
- [ ] AUTOMATIC GPU RELEASE (ticket 02 wrapper): server stopped, nvidia-smi shows
      GPUs 1,2 at idle baseline; output pasted. Ticket cannot resolve without it.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `08:`.
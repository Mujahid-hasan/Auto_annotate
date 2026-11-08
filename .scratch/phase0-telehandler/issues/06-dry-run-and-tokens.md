# 06 — Dry run and token measurement

**What to build:** Run twenty crops — the ten largest and ten median — through both prompts and
record real prompt token counts and latency. Delivers a go/no-go on the context window and a
wall-clock estimate for the full run.

**Blocked by:** 02 (One crop, end to end), 05 (Staged set, split and label-free manifests).

**Status:** blocked

- [ ] Real prompt token usage is recorded per crop for both prompts
- [ ] Both prompts fit the context window, or the ticket fails loudly and stops
- [ ] Estimated full-run duration is printed
- [ ] No image is silently truncated or downscaled without being reported
- [ ] The larger of the two arms is identified explicitly

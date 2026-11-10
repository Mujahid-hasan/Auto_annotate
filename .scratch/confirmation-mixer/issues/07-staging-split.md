# 07 — Staging + 75/25 image-level split

**What to build:** opaque, label-free working and held-back sets for the mixer:
75% working / 25% sealed by image, spent crops excluded, collisions kept on one
side, eligibility hash locked. The held-back side stays label-free and UNREAD
by every tuning ticket until ticket 14 opens it.

**Blocked by:** 04, 06

**Status:** ready-for-agent

- [ ] TDD: failing tests first for split arithmetic — image-level assignment,
      75/25 ratio within rounding (documented), colliding basenames on the same
      side, spent-set exclusion, deterministic seed. Then implement until green.
      Paste test summary.
- [ ] Split sizes computed from ticket 04's pool; arithmetic pasted. Seed recorded.
- [ ] Staged filenames and both manifests contain ZERO label tokens — automated
      scan, output pasted. Labels join locally only after replies exist.
- [ ] Eligible box-id set sha256 recorded in `split.json` (Phase 0 pattern).
- [ ] Verify mode re-proves every invariant from the committed artifacts alone
      (no dataset reads needed beyond source-crop existence); paste its output.
- [ ] Held-back manifest carries no labels and no verdicts. From this ticket
      until ticket 14, no ticket may read held-back label information — index.md
      rule R5.
- [ ] Nothing written inside the dataset folder.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `07:`.
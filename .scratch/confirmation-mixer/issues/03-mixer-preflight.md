# 03 — Mixer integrity preflight

**What to build:** the measured eligible pool for the mixer class — every exclusion
itemized, every problem case accounted for, nothing silently dropped. All later
percentages are computed from this ticket's numbers, never assumed.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] TDD: failing tests first for the exclusion arithmetic — basename collisions
      (both boxes of a colliding path excluded), the contaminated-crops list
      (`docs/verification/contaminated-crops.txt`), unjudged handling, and
      unmarked problem cases. Then implement until green. Paste test summary.
- [ ] Run against `Datasets/concrete_mixer_truck_all_all_20261103_172908` via
      `datasets_root`; output to `reports/confirmation/mixer/preflight.json`.
- [ ] Every exclusion itemized with box ids and counts; totals reconcile:
      annotated boxes = eligible + sum(exclusions). Paste the console summary.
- [ ] Unmarked problem cases emitted to an `uncertain` queue file for human
      verification (owner rule 2026-11-09) — never deleted, never silently excluded.
- [ ] sha256 of `annotations.json` recorded; crop-path uniqueness checked;
      crop identity is (image path, positional box index).
- [ ] Zero writes inside the dataset folder (prove with before/after hash or
      mtime listing of the dataset root, pasted).
- [ ] The eligible-pool count and good/bad split are pasted — they feed the
      percentage arithmetic in tickets 04 and 06.
- [ ] One commit, message starts `03:`.
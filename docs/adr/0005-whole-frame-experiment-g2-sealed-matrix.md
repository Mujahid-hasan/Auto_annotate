# Whole-Frame Experiment G2: Sealed Matrix and Pilot-Informed Changes

**Status:** proposed · drafted 2026-12-12 for the owner's G2 sign-off

## Context

The pilot matrix of the whole-frame auto-annotation experiment is complete. The
best pilot arm is A4 + `find_all` `min_score` 0.85 + containment merge
(`configs/experiments/a4_find_all_merge.json`): micro P 0.906, R 0.742,
F1 0.816 (135 TP / 14 FP / 47 FN). At the G2 checkpoint, before any sealed data
is read, three things differ from the pre-registered protocol:

- The stop rule (plan section 5.3) drops an arm whose best pilot config misses
  B1 or B3 by more than 0.05. A4 misses B1: person recall 0.753 < 0.85,
  telehandler 0.500 < 0.90, mixer 0.833 < 0.85. By the letter of the rule, no
  arm would proceed to the sealed split.
- The containment merge stage was added to A4 after the pilot results were
  seen (it removed 16 FPs, 0 TPs, at 1.8 ms; its 0.8 threshold was chosen from
  the pilot's box pairs).
- A0 (VLM-only control) has no adapter in the arm runner, so it cannot run.

## Decision

1. A4 proceeds to the sealed split despite the stop rule. The sealed run
   measures the gap; it is not a deployment claim, and the decision rule still
   rejects every arm that fails the bars (section 5.4: if none pass, no
   deployment).
2. The sealed matrix is A4 and A4+merge, one single-shot run per config (two
   configs, not one arm run twice). Merge is reported as a pilot-informed
   variant; the sealed A4 run is the unbiased baseline.
3. A0 is not run. Its definition stays in the registry; a pilot-only run can be
   added later if the control number is wanted for a report.
4. Configs are frozen at HEAD `1d35725a`:

   | file | sha256 |
   |---|---|
   | `configs/experiments/a4_find_all.json` | `36a6971d9b00cf08fce6ec391f11316405959c8d4bad50f071c120172468983a` |
   | `configs/experiments/a4_find_all_merge.json` | `5806bc62a377d8cfe1e0bf6a643e592c22ef78ea14aaa4759f84accbcf36821a` |
   | `configs/experiments/bars.json` | `ee3c76eb1e715f159a44467ec662e4ba8d0fa5cfac0303ff8a836267ecb2e874` |

## Consequences

- A4+merge's sealed F1 is the honest estimate; its pilot F1 (.816) is
  optimistic because the variant was selected on pilot data.
- The verify stage is non-deterministic (one box differed between the pilot
  runs), so the A4 / A4+merge sealed difference is not perfectly paired.
- Both sealed configs record the arm label `A4` in their `run.json`, and
  `decide.py` admits one sealed result per arm. The decision is therefore
  produced by the same `decide.py` twice: `DECISION.md` for the A4 baseline and
  `DECISION-A4-merge.md` for the merge variant. A single combined table would
  need decide.py to key arms by config hash - a tooling change left for a
  later ADR if the owner wants it.
- Any further protocol change needs another ADR; any sealed re-run needs a
  `deviations.md` entry with the verified infrastructure evidence (section
  5.5).
- G2's nvidia-smi accuracy check cannot be produced on this host (no NVIDIA
  GPU), so GPU metrics stay absent from run summaries; the dashboard-side
  check remains for a GPU host.

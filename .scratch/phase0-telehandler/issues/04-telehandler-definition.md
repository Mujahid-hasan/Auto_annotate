# 04 — Telehandler definition, checked against 35 crops

**What to build:** An approved class definition — must-have, accept, reject, common confusions,
and a checklist — drafted without looking at the dataset, then checked against thirty-five crops:
five good and thirty bad, spread across the four groups and across time. All thirty-five are spent
afterwards and never scored.

The thirty bad crops exist to build a reject list from what the data actually contains, instead of
from assumption. That is the point of the asymmetry.

**Blocked by:** None — can start immediately.

**Status:** resolved — approved by the project owner on 2026-11-08

Deliverable: `docs/verification/telehandler-definition.md`

- [x] The definition is drafted from general knowledge before any crop is viewed
- [x] Thirty-five crops are chosen, five good and thirty bad, spread across groups and time
- [x] Each is recorded by image path and box position
- [x] The reject list is rewritten to name the confusions actually present, not assumed ones
- [x] The definition is checked against the crops and corrected where it misfits
- [x] All thirty-five are marked spent and excluded from every scored rate
      — enforced by `preflight.py --design-set`; eligible pool drops 1,132 → 1,097
- [x] The definition is approved by the human before it is used in a run
      — approved 2026-11-08, before any scored run
- [x] The cost of the spend is recorded: bad crops scored drops from 295 to 265

## What the crops showed

A human read of all 30 bad crops (`docs/verification/telehandler-crop-reads.json`):

| what the crop actually contains | tiles | count |
|---|---|---|
| nothing — ground, gravel, sky, texture | 6, 8, 16, 19, 21, 22, 23, 24, 26, 27, 29, 31, 32, 34, 35 | 15 |
| ground or blur, cannot tell which | 28, 30 | 2 |
| blurred beyond identification | 13, 15, 20 | 3 |
| skid steer / bobcat | 9, 14 | 2 |
| excavator, including three where only the boom is in frame | 7, 10, 12, 17, 33 | 5 |
| water truck | 11 | 1 |
| utility vehicle | 18 | 1 |
| cement mixer truck | 25 | 1 |

Ten of thirty contain a machine that is not a telehandler. Twenty contain nothing identifiable.

Two findings worth carrying forward:

- **Excavator is the biggest confusion, and three of the five are a bare boom with no chassis**
  (tiles 7, 12, 17). A long arm crossing the frame is exactly what a "must have a telescopic boom"
  rule accepts. The definition now requires the chassis or the boom pivot to be in the crop,
  otherwise the answer is uncertain rather than good.
- **Cement mixer truck** is a class already in this repository, so the telehandler/mixer overlap
  is real. Worth a check when that class is piloted.

## A measurement that failed, kept on purpose

`scripts/crop_stats.py` first claimed to separate "contains a machine" from "contains nothing"
using pixel contrast. A human read disproved it: it agreed on only **8 of 18** crops. Tile 30 has
the highest contrast of any bad crop and is ground; tile 13 is blurred and high-contrast.

The counts it produced (12 empty / 4 box-missed / 14 structured) are withdrawn and must not be
quoted. The script is kept because it is the thing that produced the disproof, and because the
reconciliation against human reads is now built into it (`--human-reads`).

This is the ticket's own rule working: no claim without something behind it, and the human check
is what caught it.

## Vision models were tried and rejected as a source

Two free vision models read all crops blind. Both passed a four-image synthetic control, so both
do read pixels — but they contradicted each other on most real crops, and one gave three different
descriptions of the same file across two runs. Readings kept in
`reports/phase0/telehandler/inspect/reads.md` as hypotheses only; nothing in the definition rests
on them. Paid models were unreachable (`Insufficient account funds`).

## Still open

- The accept side is tested against five crops only, all easy. No hard positive has been checked.
- `configs/classes.yaml` has no `telehandler` entry yet and still uses `flag` where the plan
  says `uncertain`. Wiring the approved definition into the runner is ticket 05's job; it was
  not done here so this ticket stays one ticket.

## Consequence to record before results

Ten of thirty read bad crops contain a real machine, so the bad pool is not mostly junk — but
this is a 30-crop sample of 265. If the scored bad pool turns out to be dominated by one confusion
type, the false-accept rate will flatter the model. That belongs in the plan before any number is
read.

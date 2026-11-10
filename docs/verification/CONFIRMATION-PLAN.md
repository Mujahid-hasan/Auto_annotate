# Confirmation Plan — second class (mixer), percentage-based

**Status:** APPROVED by the owner 2026-11-10, as drafted, FR ceiling ≤ 10%.
The global gate is open: ticket work may start (board: `.scratch/confirmation-mixer/`).
In-run human gates remain: definition approval (ticket 06) and server go-ahead
before the first send (ticket 08). No dataset writes at any point.
**Date:** 2026-11-10
**Supersedes:** nothing. Phase 0 (`PHASE-0-PLAN.md`, telehandler) is complete,
sealed and reviewed; its verdict stands and nothing in it may be re-run or re-tuned.
**Convention:** all data sizes are percentages of the eligible pool, never fixed
counts (owner direction, 2026-11-10). Concrete mixer counts appear only as a
derived illustration, clearly marked.

---

## 0. The decision gate — why mixer, not a telehandler re-run

Owner's rule (2026-11-10): re-run telehandler with the updated plan **only if**
grouping or another process decision would change the output or make the process
faster; otherwise run the mixer confirmation. Evaluated from existing evidence:

| Candidate | Changes output? | Faster? | Verdict |
|---|---|---|---|
| Grouping (Experiment 01) | no — simulation below shows ~zero safe savings on this data | no | **parked** |
| Parallel requests | no — same prompts, same dial, same verdicts | yes (~3–4× possible) | apply to the mixer run, not a reason to re-run telehandler |
| More examples / HITL rounds | yes, potentially | no | would be re-tuning a sealed experiment; forbidden by Phase 0 rules; test these on mixer instead |

Grouping simulation (read-only, 2026-11-10, working set only; pasted output):

```
chains: 250 | crops_in_chains: 628 | pure_chains: 148
propagated_groups: 34 | crops_auto_by_propagation: 90
touches_saved: 0 | propagation_errors: 28 | dangerous_errors: 0
chains_max_hamming<=10: 27 | chains_max_hamming<=20: 78
mixed_groups_to_human: 216
similarity-gated rescue (hamming<=10): auto_by_similarity: 3 | errors: 0
working crops: 823 | flagged at dial without grouping: 389
```

Reading: frames in this export are sparse snapshots (median gap ~53 min); even
≤60 s bursts are mostly different vehicles or views, not near-duplicates.
Propagation saved **zero** human reviews; the only errors were safe-direction
(false rejects). Grouping gets re-probed with this same cheap test if a
densely-sampled export ever arrives — not built now.

**Gate result: proceed to the mixer confirmation.** Telehandler stays final.
The front-end loader dataset is a separate experiment and is out of scope here.

## 1. The question

Does the Phase 0 template — definition + reference examples + mechanical dial +
sealed check — transfer to a second class with its own data, its own confusions,
and its own dial? Same bar, same integrity spine, no pooling across classes.

## 2. Class and data

Class: `concrete_mixer_truck`, dataset
`Datasets/concrete_mixer_truck_all_all_20261103_172908` (location since the
2026-11-10 move; resolve via `datasets_root` in `configs/classes.yaml`).

Known properties (measured 2026-11-07, `CONTEXT.md`): 218 images, 419 boxes
(good ~33% / bad ~67%), one basename collision (two boxes share one crop file),
and ~8% of boxes are contaminated (spent during prompt development; list in
`docs/verification/contaminated-crops.txt`). Crops are larger than telehandler's
(max side up to ~2,500 px) — the dry run must measure tokens, not assume.

**Eligible pool** = all boxes minus integrity exclusions (collisions, contaminated
crops), measured in preflight, never assumed. All percentages below are of this
pool. *Illustration only: on today's numbers the pool is ≈385 boxes.*

## 3. Design set — screened, percentage-sized

| step | size | rule |
|---|---|---|
| screening pool | ~15% of eligible | owner screens; labels say good/bad but never *why* bad — the reject list needs the "because X" |
| kept for definition/reject list | ~8% of eligible (the most confusing ~60% of screened) | every screened crop is **spent**, kept or not |
| composition | ~15% good / ~85% bad | false-accept direction is where missing rejections cost money |

*Illustration: ≈58 screened, ≈31 kept on today's mixer pool — close to the sizes
the owner endorsed on 2026-11-10, now derived, not hard-coded.*

## 4. Arms and examples

| arm | prompt | purpose |
|---|---|---|
| A | definition only | baseline (carried from Phase 0) |
| B | definition + baseline examples (~2.5% of eligible, half good / half bad, drawn from the kept design set) | the Phase 0 shape |
| C | definition + double examples (~5% of eligible) | does more actually help? |

Pre-registered decision rule for C (owner may amend before approval): C carries
forward only if, at its own FA ≤ 1% dial, it reduces touches by **≥ 5 percentage
points** vs B; otherwise B's example count is the template default. All three
arms run on the working set only.

*Illustration: ≈10 baseline / ≈19 double examples on today's pool.*

## 5. Split and sealed box

- **75% working / 25% sealed**, split by image, never by crop; colliding
  basenames stay on the same side.
- The arm that opens the sealed box is chosen by a pre-registered rule: among
  arms meeting FA ≤ 1% at their own dial, minimum touches; tie → lower prompt
  token cost. The dial is then fixed; the box opens **once**.
- Phase 0 downgrade rules apply unchanged (sealed FA > 2× working and > 2%;
  flag rate > working + 10 points).
- Honest limit, stated up front: a 25% sealed slice detects gross overfitting
  only; it cannot certify 1%. The headline stays the working-set number,
  labelled *provisional*.

## 6. Human-in-the-loop rounds

- Rounds happen **after a run completes**, never mid-run: run → collect the
  model's confused cases → owner answers → reference card updated → working set
  re-run with the new prompt hash.
- **Cap: 2 rounds.** After the cap, the card is frozen and the final measurement
  stands. Each round's answers, card diff, and prompt hashes are logged.
- The sealed box never participates in any round. Improvement lives in the
  card, never in the model. The headline is the final post-round working number.
- **Sealed hygiene, structural (owner-approved simplification 2026-11-10):**
  the held-back side stays label-free until opening; labels join only via the
  opening script. Round tooling accepts working-set inputs only — sealed paths
  are rejected by the tooling itself. The sealed scoring runs in its own fresh
  session (inherent to one-ticket-per-session) and makes no tuning decisions.
  No read-list attestations — protection lives in code scope, not promises.

## 7. Known failure mode — pre-registered check

Phase 0's cluster: the model invents the target class on non-target
partial/blurry crops, all at low confidence. Before any dial is trusted on
mixer: **100% of raw false accepts must sit below the dial's confidence** (the
separation that contained Phase 0's cluster). If any false accept sits at or
above the dial, stop and report — no silent tuning, no sealed opening.

## 8. Run settings

| item | value |
|---|---|
| temperature | 0.1 (owner decision, pre-registered) |
| context window | `MAXLEN=8192` (verified headroom; window is capacity, not speed) |
| dial | per-class, mechanically derived: minimum touches among thresholds with FA ≤ 1%, ties to lowest; never copied from telehandler |
| throughput | parallel requests increased until throughput plateaus; one runner instance, lock enforced in code |
| images | native crop bytes; any downscale policy fixed in the dry-run ticket and recorded per row |
| dry run | the largest ~2% of crops plus a ~2% median sample, both arms' token usage measured before the full run; stop on window overflow |
| GPUs | 1,2 only (0 and 5 are miraz's); server started only when the owner approves the run |
| GPU release | **automatic, owner rule 2026-11-10:** the run wrapper stops the server and verifies via `nvidia-smi` that GPUs 1,2 are at idle baseline — on completion AND on failure. No run ticket resolves without the pasted release output |

## 9. Scoring, bar, and the false-reject price

Phase 0 scoring carries over unchanged: verdicts good/bad/uncertain; uncertain
is a deferral split by cause; every rate with numerator, denominator, Wilson
95%; trivial baselines as rows; touches as the headline metric.

**The bar is fixed and dated, unchanged:** FA ≤ 1% decision line; touches ≤ 30%
PASS, 30–50% MARGINAL, else FAIL. 2%/3% informational only.

New visibility: **false rejects at the dial are reported as a first-class cost**,
with a ceiling of **≤ 10% of good crops** (Phase 0 paid ~11%), set by the owner
at approval (2026-11-10); it does not move the bar.

Problem crops (owner rule, 2026-11-09): unmarked integrity cases are emitted as
`uncertain` into the human queue with full counts — never silently dropped.
They remain unscored where no human label exists; existing marks are preserved.

## 10. Report

`reports/confirmation/mixer/REPORT.md`, Phase 0 §12 order (verdict, full curve,
arms, twins-vs-strict, baselines, false accepts by category, limits, integrity),
plus: FR at the dial, the HITL round log, and the §7 separation check output.
No claim without pasted output behind it.

## 11. SAHI and the whole-image question (out of scope here, recorded)

Owner's answer to detail loss on the 85 MP panos (15,224 × 5,583): **SAHI** —
slice the panorama into overlapping tiles, detect per tile, merge boxes, then
crop. This keeps the VLM in its proven role (judging native-size crops) instead
of asking it to localize on a downscaled whole pano. The full-auto path becomes:
SAHI + detector propose boxes → this verification judges them → human sees only
`uncertain`. That is a later pilot with its own bar (box recall/precision vs the
current detector); slice size and overlap are pilot parameters, deliberately not
fixed here.

## 12. Rules that hold throughout

Phase 0 §13 carries over verbatim: one class per run, no pooling; labels never
in prompts/filenames/logs; nothing written inside dataset folders; labels joined
locally after replies exist; sealed box opens once; every rate carries an
interval; no claim without pasted output. Plus: one runner instance (lock in
code); prompt hashes over raw bytes; `seen_class` is the model's claim, never
ground truth.

## 13. Approval record and remaining human gates

| # | item | state |
|---|---|---|
| 1 | Approve this plan (class, percentages, round cap, C-arm rule) | **APPROVED 2026-11-10, as drafted** |
| 2 | FR ceiling (§9) | **SET ≤ 10% at approval (2026-11-10)** |
| 3 | Confirm the mixer definition once drafted from the screened design set | in-run human gate, ticket 06 |
| 4 | Server go-ahead before the first send | in-run human gate, ticket 08 |

The global gate is open: ticket 01 may start. Items 3–4 are gates *inside* the
run, not preconditions for building the pipeline. The dataset-move updates are
committed (`0a56eaa`); the telehandler prompt bundle was already preserved in
git (`67ecc75`, `7a109f1`).

## 14. Ticket board

Execution breakdown: `.scratch/confirmation-mixer/index.md` — 15 tickets with
fail-closed acceptance criteria, breakdown approved 2026-11-10. Re-sequenced
the same day per owner choice **option B (conductor first)**: the one-command
orchestrator is ticket 03 (built right after prefactor and runner safety),
and every later stage plugs into it as its ticket lands — the mixer run is
the first fully orchestrated run ("point at a folder, pause only for humans").
The agent acts as supervisor: launch, monitor, present gates, record answers.
The board's global gate is OPEN — the owner approved this plan on 2026-11-10
(§13); ticket 01 may start.
Board rules R5 (sealed hygiene / anti-contamination firewall) and R6
(automatic GPU release) implement the owner directions of 2026-11-10.
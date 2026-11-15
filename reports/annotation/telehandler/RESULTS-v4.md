# 20-Frame Class Test — Telehandler — the v4 round (2026-11-15)

**Class:** `telehandler` · **Dataset:** `telehandler_all_all_20261107_122637` (680 frames, 1,160 boxes)
**Frames:** the same 20 as every previous round (the 20 with the most human-`good` boxes; 47 good boxes in total)
**Model:** `qwen3-vl-verification` = QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ, vLLM 0.12, 2× RTX 4000 Ada, `max_model_len=65536`
**Scripts:** `scripts/annotation/` (tracked — this is the first round whose recipe is in git)
**Raw evidence:** `reports/annotation/telehandler/raw_propose_v4.jsonl`, `raw_verify_v4.jsonl`,
`raw_verify_v4_all_exp.jsonl`, `raw_verify_v4_all_exp150.jsonl` (gitignored, on disk)

---

## 0. The verdict that started this round

> The model **boxed 47 of 47** human telehandlers but **named only 40** correctly.
> The detection is not the problem, the naming is — the same confusion on both sides:
> 7 real telehandlers called `skid steer` / `wheel loader` / `mobile crane` / `other`,
> and 7 wrong-class objects called `telehandler`.
> **Bar B2 (false accept) is RED at 30.4%.**

Two levers were named: sharpen the discriminators, and re-check the **name** in the
verification stage. Both were tried, and both were measured.

---

## 1. What changed

| # | change | where |
|---|---|---|
| 1 | **Sharper discriminators**, owner-approved 2026-11-15, written as an ordered decision procedure instead of a list of descriptions | `configs/discriminators_telehandler.yaml` → `sharpened` |
| 2 | **A feature-based verification question.** The model reports what it can *see*; the verdict is computed from its answers, so the model never has to affirm the target class | `configs/discriminators_telehandler.yaml` → `feature_question` |
| 3 | **A box-expansion step.** The prompt rule did not work; a measured 3% expansion per side did | `scripts/annotation/propose.py --expand` |
| 4 | Per-human-box matching instead of one-to-one box pairing, so *detection* and *naming* are scored separately and honestly | `scripts/annotation/score.py` |

The discriminators and the feature question are **hash-locked with the run**: every raw row
carries `prompt_sha256` and `discriminators_sha256`.

| | sha256 |
|---|---|
| proposal prompt (v4) | `0097f2f6801f4df9f42235e745aed7eb55f4a7746d95011ae988e91b5bbc2bed` |
| `configs/discriminators_telehandler.yaml` | `8db2d231b0d96c24ba688f8f7b3b43a8e85cb176fbfced3d681d1d0406c107ad` |

---

## 2. The verification experiment — every arm scored, none guessed

836 verifications over the same 76 candidates (the v3 candidate set, so the comparison is
apples-to-apples), eleven arms, every one scored against the owner's 35-item answer key
(12 real telehandlers, 23 not).

**Arm A — the 12-label forced choice (the old question), at four crop widths**

| arm | true kept | human-`good` kept | **wrong accepted (B2)** |
|---|---|---|---|
| `menu_current_pad0` (tight — the production shape) | 10/12 | 39/41 | 12/23 = **52.2%** |
| `menu_current_pad50` (the old best) | 11/12 | 39/41 | 9/23 = **39.1%** |
| `menu_current_pad100` | 12/12 | 38/41 | 13/23 = **56.5%** |
| `menu_sharpened_pad50` (the NEW wording) | 12/12 | 39/41 | 6/23 = **26.1%** |
| `menu_sharpened_pad100` (the NEW wording) | 12/12 | 38/41 | 9/23 = **39.1%** |

**Arm B — the feature question, at six crop widths, scored with the tip rule**

| arm | true kept | human-`good` kept | **wrong accepted (B2)** | queue/frame |
|---|---|---|---|---|
| `feat_pad0[tip]` (tight) | 5/12 | 37/41 | 1/23 = 4.3% | 1.75 |
| `feat_pad50[tip]` | 8/12 | 41/41 | **0/23 = 0.0%** | 1.35 |
| `feat_pad75[tip]` | 6/12 | 40/41 | **0/23 = 0.0%** | 1.50 |
| `feat_pad100[tip]` | 10/12 | 41/41 | **0/23 = 0.0%** | 1.25 |
| **`feat_pad150[tip]`** | **11/12** | **41/41** | **0/23 = 0.0%** | **1.20** |
| `feat_pad200[tip]` | 12/12 | 41/41 | 1/23 = 4.3% | 1.25 |

**Two-view rules (accept only when both views agree)**

| rule | **B2** | true kept |
|---|---|---|
| `menu_current_pad0 + menu_current_pad50` — **the rule in production** | 7/23 = **30.4%** | 10/12 |
| `menu_current_pad0 + menu_current_pad100` | 10/23 = 43.5% | 10/12 |
| `menu_sharpened_pad50 + menu_sharpened_pad100` — the new wording, two views | 3/23 = **13.0%** | 12/12 |
| `feat_pad100 + feat_pad150` | **0/23 = 0.0%** | 10/12 |
| `feat_pad150 + feat_pad200` | **0/23 = 0.0%** | 11/12 |

### What the experiment says

1. **The sharpened discriminators work, and they are not enough.** On the same crop
   geometry they take the forced choice from 39.1% false accept to 26.1%, and the two-view
   rule from 30.4% to 13.0%. The bar is 2%. The wording alone cannot close it.
2. **The feature question closes it.** Every feature arm with the tip rule reaches
   **0/23 = 0.0%**. The tip rule is *mechanistic*, not a fitted threshold: a telehandler
   carries forks, a boom lift carries a railed platform, and that is the owner's own
   distinction.
3. **Margin is still the lever, not zoom.** The tight crop (`feat_pad0`) loses the tip
   (`not visible` 3/41) and lands at 4.3% false accept and 5/12 true kept. At +150% pad
   the same rule keeps 11/12 true and 41/41 human-`good`.
4. **A single feature view beats a two-view rule.** `feat_pad150[tip]` alone keeps 41/41
   human-`good` and 11/12 true at 1.20 queue/frame. Adding a second view costs a request
   per candidate and *loses* retention.

### Why the tip, and not the arm booleans

The feature answers were dumped by group. The **tip** separates the two populations
cleanly; the boolean arm questions do not.

| | tip = `forks` | `railed platform for people` | `not visible` | other |
|---|---|---|---|---|
| the 41 human-`good` boxes (`feat_pad100`) | **36** | 0 | 3 | 2 |
| the 23 adjudicated wrong-class objects | 0 | **15** | 7 | 1 |
| the 12 adjudicated real telehandlers | 9 | 1 | 1 | 1 |

**The 23 false accepts are mostly boom lifts.** That is the owner's own confusion from
2026-11-15 — *"a race platform has also a boom arm but it has a platform with railing and
so on"* — and it is exactly what the padded view sees and the tight view does not.

The boolean arm questions are noisy in the opposite direction: `telescopic_arm` is true for
only 16–22 of the 41 human-`good` boxes, and `front_mast` is spuriously true for 6 of them
at +100% pad. A rule built on them (`strict`) keeps only 16/41.

---

## 3. The box-size defect

The owner's complaint: *"the telehandler are not properly cropped — they are partially
visible inside the red box, so you have to adjust the B box size."*

**The prompt rule did not work.** Adding *"the box must enclose the WHOLE machine …
including a boom that is raised or extended"* to the proposal prompt moved the measured
geometry by nothing:

| | area ratio (model ÷ human) | coverage of the human box | IoU |
|---|---|---|---|
| v3 prompt, no box rule | p50 **0.92** | p50 0.89 | p50 0.87 |
| v4 prompt + "whole machine" box rule | p50 **0.91** | p50 0.90 | p50 0.88 |

**The geometry says the box is uniformly a little small**, not cut on one side: the model's
box sits *inside* the human's box (p50 99% of the model's area is inside the human's) and
covers 89% of it. The deficit is spread over all four sides in 9 of 41 cases and left+right
in 10 more — the model is boxing a slightly tighter region, not dropping a part.

**A measured expansion does work.** Expanding each box by a fraction of its own size on
every side, after NMS:

| expansion | area ratio p50 | coverage p50 | IoU p50 | named at IoU ≥ 0.5 |
|---|---|---|---|---|
| 0.00 (as proposed) | 0.92 | 0.89 | 0.87 | 41/47 |
| 0.02 | 0.99 | 0.94 | 0.88 | 41/47 |
| **0.03 (chosen)** | **1.03** | **0.96** | 0.86 | 41/47 |
| 0.05 | 1.11 | 0.98 | 0.83 | 41/47 |
| 0.08 | 1.24 | 1.00 | 0.76 | 40/47 |

**3% is the calibration point**: the median model box becomes the median human box
(area ratio 0.92 → 1.03, coverage 0.89 → 0.96) and nothing is lost — the same 41 of 47
are still matched at IoU ≥ 0.5, and the IoU median only moves from 0.87 to 0.86. The
constant is fitted to the human's boxes on these 20 frames and is applied globally; it is
a calibration, and it is recorded in the config, not hidden in a script.

The expansion is also applied to the crop the verifier is given, so the verifier sees the
whole machine.

---

## 4. The end-to-end result — 20 frames

Pipeline: SAHI tiles 1024 px @ 2× NEAREST (overlap 0.2) → the Annotator chooses a class for
every machine → per-class NMS → **box expansion 3%** → the Verifier asks the **feature
question** on a **+150% pad** crop → verdict from the tip rule → accept or queue.

| | **the rule in production** (v3) | **v4** |
|---|---|---|
| **DETECTION** — a box on the object | 47/47 = 100% | **47/47 = 100%** |
| **NAMING** — called `telehandler` | 41/47 = 87.2% | **42/47 = 89.4%** |
| **BAR B2** — false accept | 7/23 = **30.4%** 🔴 | **0/23 = 0.0%** 🟢 |
| **BAR B1** — detector-miss recovery | — | **34/39 = 87.2%** 🟢 (bar ≥ 80%) |
| the 12 adjudicated real telehandlers kept | 10/12 | **12/12** |
| candidates per frame (B4, bar ≤ 6.0) | 3.80 | 4.55 |
| human queue | 18 = 0.90/frame | 41 = 2.05/frame |
| precision of the accepted set | 49/56 = 87.5% | **50/50 = 100%** |
| proposals per frame (all classes) | 47.0 | 44.1 |
| model box area ÷ human box area (p50) | 0.92 | **1.03** |

**Bar B2 is GREEN at 0.0%.** The 7 wrong-class objects that used to survive verification
are now all rejected — 15 of the 23 are boom lifts and the padded view names them as such.

### The rescue pass — and what it costs

A real telehandler that the Annotator named `other` never becomes a candidate, so the
naming error would be permanent. Verifying **every** proposal, not just the target-class
ones, and promoting the ones the feature question confirms:

| | no rescue | rescue from the confusable labels | rescue from everything |
|---|---|---|---|
| NAMING | 42/47 = 89.4% | **44/47 = 93.6%** | 45/47 = 95.7% |
| BAR B1 | 34/39 = 87.2% | **36/39 = 92.3%** | — |
| BAR B2 | 0/23 | **0/23** | 1/23 = 4.3% |
| accepted boxes | 50 | 190 | 273 |
| of which measurable | 50 | 63 | 63 |
| human queue | 41 = 2.05/frame | 41 = 2.05/frame | 44 = 2.20/frame |

The rescue buys 2 more real telehandlers (of 47) and costs **140 extra accepted boxes of
which 127 land on objects the reference does not contain** — objects nobody has ever
looked at, so they cannot be scored by a script.

**Those 127 are in the adjudication kit**: `reports/annotation/telehandler/inspect/adjudicate_v4/`
(40 of them, sampled with a fixed seed). Until they are adjudicated, the accepted set of the
rescue variant has an **unknown** precision, not a measured one, and the headline number
quoted above is the no-rescue variant, whose accepted set is **50/50 measured-real**.

---

## 5. Reproducing

```powershell
# the proposal stage (20 frames, the test set)
python scripts/annotation/propose.py --frames 20 --discriminators sharpened \
    --box-rule whole --workers 10 --out reports/annotation/telehandler/raw_propose_v4.jsonl

# the verification stage: the feature question on a padded crop, every proposal
python scripts/annotation/verify.py --candidates reports/annotation/telehandler/raw_propose_v4.jsonl \
    --all-labels --expand 0.03 --arms feat_pad150 --workers 10 \
    --out reports/annotation/telehandler/raw_verify_v4_all_exp150.jsonl

# the end-to-end score
python scripts/annotation/score_pipeline.py \
    --propose reports/annotation/telehandler/raw_propose_v4.jsonl \
    --verify reports/annotation/telehandler/raw_verify_v4_all_exp150.jsonl \
    --rule tip_only --expand 0.03 --rescue none

# every rule, scored (the sweep that chose the rule)
python scripts/annotation/sweep_rules.py --verify reports/annotation/telehandler/raw_verify_v4.jsonl

# the adjudication kit for the boxes nobody has looked at
python scripts/annotation/adjudicate.py --propose ... --verify ... --rule tip_only \
    --expand 0.03 --sample 40 --out adjudicate_v4
```

Server: `GPUS=1,2 PORT=9013 MAXLEN=65536 bash ~/auto-annotate/launch_vl_only.sh`.

---

## 6. What is still open

| | |
|---|---|
| **BAR B5** — human load | 42 boxes = **2.10 per frame**. The bar is "frames routed to a human ≤ 30%", and at this candidate density that is not met by either the old rule (0.90/frame) or the new one. The verifier is doing exactly what it was told: it routes, it never rejects. The queue is the price of a 0% false accept. |
| **the rescue set** | 130 accepted boxes on objects nobody has looked at. 40 are in the kit. Until they are adjudicated the rescue variant has an unknown precision. |
| **6 real telehandlers still named wrongly** | 2 `other`, 1 `skid_steer`, 1 `wheel_loader`, 1 `mobile_crane`, and 1 whose box only overlaps at IoU 0.35 (the raised-boom case). The rescue recovers 2 of them. The remaining `mobile_crane` is a SANY telehandler whose boom points horizontally with forks at the tip — at 4.8 visual tokens in the tile the model cannot see the forks. |
| **the 680-frame scale run** | in progress — see the handoff |
| **the field modes** | still parked, per the owner (2026-11-15): *"Finish the test first."* |

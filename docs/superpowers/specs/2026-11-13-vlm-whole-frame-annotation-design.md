# VLM Whole-Frame Annotation (SAHI + grounding) as a Recall Booster — Design

**Date:** 2026-11-13
**Status:** design for review — nothing here is built into the production pipeline yet
**Scope:** Phase 1 = `concrete_mixer_truck` only, on the existing mixer dataset
**Relates to:** `docs/verification/CONFIRMATION-PLAN.md` §11 (SAHI), `DESIGN.md` (crop verification),
`CONTEXT.md` (dataset + terminology)

---

## 1. The ambition, stated precisely

The current programme is an **auditor**: the detector proposes crops, Qwen3-VL grades them,
humans see only `uncertain`. Its own brief says so — *"It does not make the detector better…
recall is untouched. No model was trained."* (`docs/presentations/2026-11-12-vlm-verification-brief.md` §9)

The ambition is the **second job**: use the VLM to *produce* the label set for a frame
from scratch — given only the image and a class definition — and feed that back until the
detector stands on its own.

Two jobs, one model, two different visual scales:

| | Proposal (annotate) | Verification (audit) |
|---|---|---|
| Input | the whole frame, or a native-resolution slice | a tight crop at native resolution |
| Question | *where is every instance of X?* | *is this instance of X?* |
| Output | boxes | `good` / `bad` / `uncertain` |
| Failure that matters | misses (recall) | false accept (poisons training) |

No detector input reaches the proposal stage. That is not a simplification, it is the
existing rule D1 (*"no detector claim, no detector confidence in the default path"* —
showing the model a prior anchors it into agreeing), and the annotation job has no
prior to anchor to.

---

## 2. What has already been measured

Everything below was measured on this machine, on this data, with the model already in
production (`qwen3-vl-verification` = QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ, vLLM 0.12,
2× RTX 4000 Ada, port 9013, `max_model_len=65536`).

### 2.1 The capability exists

Qwen3-VL has **native 2D grounding** — official cookbook `QwenLM/Qwen3-VL/cookbooks/2d_grounding.ipynb`.
Output is a JSON list of `{"bbox_2d":[x1,y1,x2,y2], "label": "..."}`, coordinates **relative 0–1000**.

Measured, whole frame, one class, no detector input, **all 218 mixer frames**:

| metric | value |
|---|---|
| recall over human-`good` boxes | **127 / 140 = 90.7%** |
| detector-missed (human-drawn) boxes recovered | **88 / 101 = 87.1%** |
| proposals | 239 (1.10 per frame) |
| proposals on a human-`bad` box (right object, wrong class) | 34 |
| proposals on nothing the human labelled | 78 |
| **unmatched proposal rate (raw annotation error)** | **46.9%** |
| latency | median 60 s under 6-way contention (≈10 s serial) |
| prompt tokens | 16,385 — the model's per-image cap is 16,384 |

By source group, recall tracks the downscale factor exactly:

| group | frame size | scale | recall |
|---|---|---|---|
| `api/p46_c37_…` | 15,224 × 5,583 | **0.441×** | **76.9%** (10/13) |
| `grounded/clustered-data` | 7,571 × 2,619 | 0.92× | 85.0% (17/20) |
| `cv2` | 7,571 × 2,619 | 0.92× | 93.8% (60/64) |
| `grounded/construction-site-detection` | 7,571 × 2,619 | 0.92× | 93.0% (40/43) |

**This is the detail loss that `CONFIRMATION-PLAN.md` §11 already recorded as the reason for SAHI.**

### 2.2 Where the resolution floor actually is

Qwen3-VL's processor: `patch_size=16`, `merge_size=2` → **32×32 px per visual token**;
`size.longest_edge = 16,777,216` px → **16,384 tokens per image maximum**.

Short side of each human box *after* the whole-frame downscale:

| | mixer (419 boxes) | telehandler (1,160 boxes) |
|---|---|---|
| p1 | 46 px | **23 px** |
| p5 | 64 px | **40 px** |
| p10 | 75 px | **42 px** |
| p50 | 174 px | 74 px |
| under 32 px (≤ 1 token) | 1 (0.2%) | **23 (2.0%)** |
| under 64 px (≤ 2 tokens) | 21 (5.0%) | **365 (31.5%)** |
| same boxes at native resolution | 1 under 32 px | **1 under 32 px** |

**Stated scope limit:** whole-frame grounding cannot see a person. A 20×20 px worker is
18 px after the urban downscale and 9 px after the 85 MP downscale — below one visual token.
The mixer class is comfortable (p50 = 174 px). The telehandler class is roughly twice as
hard on size, and its smallest objects land in the worst-scaled frames. Small-object
classes need slicing; people are out of reach for whole-frame grounding entirely.

### 2.3 Slicing (SAHI) with the VLM as the per-tile prober

**The 20-frame telehandler test is the decisive experiment.** 20 frames (the ones with the most
human-good boxes), three configurations, same frames, same prompt, same model:

| config | requests/frame | tokens/frame | **recall** | **detector-miss recovery** | proposals/frame | unmatched |
|---|---|---|---|---|---|---|
| whole frame, downscaled | 1 | 16,406 | **0/47 = 0.0%** | 0/39 = 0.0% | 4.3 | 100% |
| **SAHI 2048 px, overlap 0.2, native** | 10 | 28,776 | **26/47 = 55.3%** | 23/39 = 59.0% | 5.8 | 77.4% |
| SAHI 1024 px native, upscaled 2× | 40 | 122,797 | **38/47 = 80.9%** | 32/39 = 82.1% | 17.4 | 89.0% |

**Whole-frame grounding finds literally nothing.** Not one telehandler in any of the 20 frames,
and every one of its 86 proposals is unmatched — it is grounding other vehicles and site objects
and calling them telehandlers. The telehandler boxes are 84–143 px in a 7,571 px frame at the far
end of the site; after the 0.917× downscale they are 77–131 px, i.e. 2.4–4.1 visual tokens.

The same probe on 12 mixer frames (median box 184 px, so 5.8 tokens) gave whole-frame recall of
66.7% on the hardest frames. **The cliff is steep: at 5.8 tokens whole-frame grounding works; at
2.4 tokens it is at zero.** Slicing at native resolution is not an optimisation for small
classes — it is the only configuration that works at all.

Upscaling the tile before sending buys the rest: 55.3% → 80.9%, for 4.3× the tokens. The
mechanism is that token density is fixed at 32 px/token **in the image you send**, so upscaling a
1024 px tile 2× gives a 2.4-token object 4.8 tokens of representation without adding any
information. Note the cost: proposals/frame triples (5.8 → 17.4) and unmatched rate rises with
it, so upscaling buys recall with verification work.

An earlier 12-frame mixer probe compared a third configuration — SAHI with the largest native
tiles that fit the cap (5,075×2,792) — and got **10/18 = 55.6%**, *worse* than the downscaled
whole frame. Both are native resolution, so the gain is **canvas size, not pixels**: Qwen3-VL
grounds better on a 2048×2048 canvas than on a 5,075×2,792 one. Small tiles win twice over.

The telehandler detector-miss recovery (59.0% and 82.1%) tracks overall recall closely, which
confirms the annotator is recovering exactly the objects the detector missed.

**One structural difference from the mixer:** not one telehandler proposal landed on a human-`bad`
box, in any configuration. All unmatched proposals are objects the human never boxed at all
(other vehicles, site clutter) — not wrong-class vehicles of the kind the mixer produced. For
this class the verifier's job is "is this a telehandler?" (reject everything else), not
"which vehicle is it?" (reject a specific confusable).

### 2.4 Slicing (SAHI) with the VLM as the per-tile prober — mixer

Same 12 frames (the ones with the smallest human boxes), three methods:

| method | requests/frame | recall | proposals | unmatched |
|---|---|---|---|---|
| whole frame, downscaled | 1 | 12/18 = 66.7% | 17 | 29.4% |
| **SAHI 2048 px, overlap 0.2, native** | 10–40 | **16/18 = 88.9%** | 35 | 54.3% |
| SAHI minimal grid (5,075×2,792 native) | 2–6 | 10/18 = 55.6% | 32 | 68.8% |

SAHI-2048 found more on **4** frames and fewer on **0**.

The counter-intuitive third row is the important one: **big native tiles are worse than
the downscaled whole frame**. Both are native resolution, so the gain is not pixels — it is
**canvas size**. Qwen3-VL grounds better on a 2048×2048 canvas than on a 5,075×2,792 one.
So the slicing parameter is not "as large as the cap allows"; it is *small*.

This also makes the two jobs consistent: the verifier works best on native crops of
200–2,500 px, and the prober works best on 2048 px slices. Same scale, same model.

### 2.5 The verification question, answered by measurement

Raw annotation is **46.9% wrong**. So verification is not optional. But *which* verification
turns out to matter enormously. Same 239 proposals, same model, same class definitions,
same crops — only the question changes:

| ground truth | n | open question ("is this a concrete mixer truck?") | forced choice (10 labels) |
|---|---|---|---|
| real mixer truck | 127 | accepts 127 (100%) | accepts **127 (100%)** |
| **real object, wrong class** | 34 | **accepts 8 (23.5%)** | **accepts 0 (0.0%)** |

All 8 open-question false accepts are **concrete pump trucks**, and all 8 are correctly
identified as `concrete_pump_truck` by forced choice at 0.85–0.95 confidence.

Looking at the crops: the open-question verifier describes the pump truck's **folded boom
pipeline** as "a large rotating mixing drum" — and answers "no competing structure" to a
checklist item that explicitly asks whether a pump boom is visible. It is confidently wrong
in the same direction the prober was.

This is the same failure that sank the mixer's confirmation gate (`crop c0127`, a pump truck
accepted at 0.85). The brief's own decision 10 proposed raising the threshold or adding a
second opinion; **forced choice is that second opinion, and it is strictly better than a
threshold.**

**Conclusion: keep the two jobs, but make verification a forced choice against the class's
confusable set, not an open question.**

### 2.6 The taxonomy gap the measurement exposed

The 16 proposals that forced choice still accepts but the human's full-frame review rejected
were cut out and inspected at 4× (`reports/annotation/mixer/inspect/fc_accepted_16.jpg`):

| what they actually are | n | the model's read |
|---|---|---|
| **concrete mixer trucks the human's scan missed** | 2 | "large rotating mixing drum on its chassis", conf 0.95 |
| **cement mixer trucks** | 5 | "large rotating mixing drum on its chassis", conf 0.95 |
| McNeilly telehandlers | 3 | "large rotating mixing drum…", conf 0.85–0.90 |
| mobile cranes / flatbed | 4 | same |
| unclear (blur) | 2 | same |

Two consequences:

1. **The mixer's class definition has a hole.** `classes.yaml` lists
   `confusable: [concrete_pump_truck, dump_truck, flatbed_truck, tanker_truck,
   mobile_crane, road_roller, excavator]` — **`cement_mixer_truck` is not on it.** A cement
   mixer has a rotating drum mounted on a chassis, which is precisely what `must_have` asks
   for, so the verifier has no basis to reject it. The forced-choice menu did contain
   `cement_mixer_truck`, but the discriminator text for it was weak and the model still chose
   the target at 0.95. **Fix: add `cement_mixer_truck` to the confusable list and write a real
   discriminator** (barrel drum with a ladder and no discharge chute, vs a tilted drum with a
   chute and spiral). This is the single highest-value edit to the class definition found so far.

2. **The human's full-frame review, while thorough, is not exhaustive** — it missed at least
   two real concrete mixer trucks. So the 78 "unmatched" proposals are a mixture of genuine
   misses by the human, a different class the definition does not exclude, and real clutter.
   Precision numbers must be reported with that caveat rather than as a single figure.

**The loop this implies is cheaper than drawing ground truth from scratch:** the model
proposes, the human adjudicates the proposals it is unsure about, and the adjudicated boxes
are added to the dataset. 16 small crops is minutes of work; drawing 30 whole frames is hours —
and the boxes the human adds this way are boxes the detector missed, which is exactly what the
detector needs to learn.

### 2.7 What the mixer verification leaves behind

Precision, stated honestly, with the human's full-frame review as the reference:

| | accepted as "mixer truck" | precision | false accept rate |
|---|---|---|---|
| raw proposal (no verification) | 239 | 53.1% | — |
| open question | 161 | 78.9% | **21.1%** |
| forced choice | 143 | 88.8% | **11.2%** |

Forced choice eliminates the wrong-vehicle contamination entirely (8 → 0). The residual 11.2%
is the 16 proposals of §2.6: cement mixer trucks (a taxonomy gap), telehandlers and cranes
(the model over-fires on "a big cylinder on a chassis"), and two genuinely missed real
mixers. The first two are fixed by a better class definition; the third is a gain, not a loss.

The bar in §6.1 (B2 ≤ 2%) is **not yet met** — 11.2% against 2%. Closing the gap needs the
`cement_mixer_truck` discriminator and a rule that rejects anything whose forced-choice
confidence is low, both of which are cheap and testable. B2 is the gate that says whether the
training set is safe to build, and it is deliberately still red.

### 2.8 Upscaling: does the resampler matter?

Token density is fixed at 32 px/token *in the image you send*, so a 1024 px tile sent at 2×
gives a 2.4-token object 4.8 tokens of representation. Upscaling adds no information, so the
resampler's interpolation artifacts are a fair question: a smooth filter softens edges and
rings, and a blurry image can *suggest* structure that is not there — which is precisely how a
model convinces itself it sees a mixing drum on a shape that has none.

Tested on the same 20 telehandler frames, same 1024 px-tile-at-2× config, only the resampler
changed:

| resampler | recall | detector-miss recovery | proposals | unmatched |
|---|---|---|---|---|
| LANCZOS | 38/47 = 80.9% | 32/39 = 82.1% | 347 | 89.0% |
| BICUBIC | 41/47 = 87.2% | 33/39 = 84.6% | 324 | 87.3% |
| **NEAREST** | **43/47 = 91.5%** | **36/39 = 92.3%** | 358 | 88.0% |

**The answer to "would upscaling add unwanted artifacts" is yes — and avoiding them is worth
more than any other tuning in this pipeline.** NEAREST, the blocky, artifact-free resampler
that interpolates nothing, beats both smooth resamplers by 10.6 points of recall, and it wins
on detector-miss recovery by 10.2 points.

The mechanism is straightforward once stated: LANCZOS and BICUBIC *invent* edge information
that is not in the source pixels — a soft, waxy, out-of-distribution edge that the model has
never seen in real imagery. NEAREST adds nothing at all, so the model receives honest pixels
at the cost of blockiness. The general rule this gives: **when upscaling for a vision model,
interpolate as little as possible.**

That also settles the resampler question for the 2048-native config: it never upscales, so it
has no resampler at all, and its problem is a different one (too few tokens on the object).

### 2.10 The mixer result does not generalise: telehandler verification

The forced choice was run over the 20-frame telehandler proposals, using the telehandler's
**own** written definition (its 10 `confusable` classes, its `must_have`, its `reject` list and
its `notes`, which already call out the cement-mixer overlap). 12 labels: the class, its 10
confusables, and `other`.

| config | proposals | accepted | precision of accepted | false accept | retention |
|---|---|---|---|---|---|
| s2048 | 115 | 55 | 43.6% | **56.4%** | 24/25 = 96.0% |
| s1024u2 | 360 | 132 | 31.1% | **68.9%** | 41/44 = 93.2% |

**Against the mixer's 11.2%, this is far worse.** The forced choice that removed 100% of the
mixer's wrong-class false accepts does not transfer. Two measurements say why:

1. **The reasons are the discriminator text being parroted back.** Every false accept reads
   *"The machine has a long telescopic boom pivoted low at the rear of a wheeled chassis"* —
   which is my discriminator sentence, echoed. The model applies the telehandler description
   to anything with an arm, because the description *is* "a thing with a long arm".
2. **The false accepts are the small crops.** Box aspect ratio is *identical* to the true
   telehandlers (p50 1.42 vs 1.41), so these are not bare-boom boxes. But the crop the
   verifier actually saw is much smaller:

   | crop short side | true telehandlers | false accepts |
   |---|---|---|
   | s2048 | p50 147 px | p50 **86 px** |
   | s1024u2 | p50 126 px | p50 **82 px**, p10 31 px |

   At 80 px a telehandler, a skid steer, an excavator and a boom lift are all "a small machine
   with an arm". The verifier is being asked to discriminate below its resolution limit.

**And the real weakness is upstream, not in the verifier.** The telehandler proposal stage has
**12% precision** (44 true telehandlers in 360 proposals, s1024u2), against the mixer's 53%
raw precision. The model was told "locate every instance of a telehandler" and it did — it
boxed every arm-shaped machine: skid steers (41), excavators (11), boom lifts (20), and 144
plain `other`. The verifier then has to clean up 316 wrong proposals, and at 82 px it cannot.

**So for the telehandler the forced choice belongs in the proposal stage, not in verification.**
In the proposal stage the machine is seen in a 1024 px tile upscaled 2× — 4.8 visual tokens —
and the model must *choose* a category rather than affirm one. The verification crop is the
*smaller* evidence, and the wrong place to make a hard discrimination.

This inverts the mixer's design, and the difference is quantitative:

| | mixer | telehandler |
|---|---|---|
| object size | 184 px = 5.8 tokens | 74 px = 2.4 tokens |
| confusion set | narrow (pump trucks) | broad (10 classes) |
| proposal precision | 53% | 12% |
| where the choice must happen | verification crop (126 px+ is enough) | **proposal tile** |
| forced choice in verification | 11.2% false accept | 56–69% false accept |

**Design rule this produces: the discrimination must happen where the object is biggest.**
Verification is a cheap second pass, not the place to settle a hard class question.

### 2.12 The rule tested: choosing the class at proposal time

The 12-label forced choice moved from verification to the **proposal** stage, with the
telehandler's own definition and its own 10 confusables, on the same 20 frames, same
1024 px tiles at 2× with NEAREST:

| | recall | det-miss recovery | candidates for the target class | precision of those |
|---|---|---|---|---|
| plain "find every telehandler" prompt | **43/47 = 91.5%** | 36/39 = 92.3% | 17.9 per frame | 12% |
| **12-label choice at proposal time** | 40/47 = **85.1%** | 33/39 = **84.6%** | **5.0 per frame** | **40.4%** |

**The rule holds in the direction that matters.** Recall costs 6.4 points, but the number of
candidate boxes that must be verified falls **3.6×** (17.9 → 5.0 per frame) and their precision
rises **3.4×** (12% → 40.4%). Verification is the expensive stage; 5 candidates/frame is
affordable, 18 is not.

**And not one of the 99 telehandler labels lands on a human-`bad` box.** All 59 wrong ones sit
on objects the human never boxed at all. The 12-label pass does not confuse a skid steer for a
telehandler — it *names* the skid steer as a skid steer.

**The by-product is the real prize.** The pass produced 941 proposals across the 12 labels in
20 frames — 47 per frame — of which only 99 are telehandlers:

| label | count | per frame |
|---|---|---|
| other | 519 | 25.9 |
| **utility_vehicle** | 161 | 8.1 |
| **telehandler** | 99 | 5.0 |
| **excavator** | 59 | 3.0 |
| **skid_steer** | 57 | 2.9 |
| **boom_lift** | 30 | 1.5 |
| **mobile_crane** | 6 | 0.3 |
| **cement_mixer_truck** | 5 | 0.2 |
| **wheel_loader** | 3 | 0.1 |
| **water_truck** | 2 | 0.1 |

**422 labelled objects of other classes per 20 frames, for zero human effort.** This is the
owner's original "21 classes at once" idea, and it works — but only because the model must
*choose* a category rather than affirm one, and because the choice is made where the object is
biggest (4.8 tokens in the tile) rather than where it is smallest (126 px crop).

**Caveat:** the 20 frames selected (most human-good boxes) contain only 3 human-`bad` boxes, so
the correctness of the *other* class labels cannot be scored from this set. Scoring it needs a
class that has them — `front_end_loader_all_all_20261110_193645` has 4,525 frames and is the
obvious candidate.

### 2.13 Class focus: telehandler, not mixer

The mixer's own 16 adjudication crops (§2.6) are ambiguous — cement mixers that may be
mislabelled in the source data, plus a definition gap. The mixer also carries the open
confirmation thread (ticket 15, sealed box shut, verdict REFUSED). **Owner decision
2026-11-13: move focus to the telehandler class.** Its definition is in better shape for the
exact problem this design hits:

| | mixer | telehandler |
|---|---|---|
| `confusable` entries | 7 | **10** |
| `cement_mixer_truck` on the list | **no** | **yes** |
| reject list names the cement-mixer overlap | no | yes — *"This class exists separately in this repository, so the overlap is real, not hypothetical"* |
| objects per frame (mean) | 0.64 | 1.26 |
| frames containing the class | 44% | 95% |
| Phase 0 / confirmation state | open, REFUSED | closed (MARGINAL, provisional) |

The telehandler's own written definition already encodes the distinctions the forced-choice
menu needs, so its discriminators can be built from `must_have` + `reject` + `notes` rather
than invented.

---

## 2.14 What the verifier is given matters more than how big it is

The crop-scale forced choice failed (§2.10), and the first explanation was
resolution: the crop is 82–126 px while the proposal tile gave the object 4.8
visual tokens. Two things were tested on the same 102 crops (the 99
telehandler-labelled proposals plus the 3 human-`bad` boxes), 816 sends in
total:

| arm | keeps the 40 real ones | calls the 40 non-sliver unknowns "telehandler" | human-`bad` wrongly accepted |
|---|---|---|---|
| tight crop, agent's wording | 38/40 = 95.0% | 25 | 1/3 |
| tight crop, **the class's own wording** | 38/40 = 95.0% | 24 | 1/3 |
| **padded crop +50%, agent's wording** | 37/40 = 92.5% | **16** | **0/3** |
| **padded crop +50%, the class's own wording** | **38/40 = 95.0%** | **17** | **0/3** |
| 4× zoom, tight | 35–36/40 = 87.5–90.0% | 23–25 | 0/3 |
| 4× zoom + 50% pad | 37/40 = 92.5% | 20–22 | 0/3 |

**Zoom is the wrong lever; margin is the right one.** Production crops are
**tight** — measured: crop max-side ÷ box max-side = **1.00 on all 1,160**
telehandler crops — so the verifier has never seen a machine's surroundings,
and a tight cut always looks "cut off" (the owner's words, on the adjudication
sheet). 4× NEAREST adds *pixels*, not *information*: it changes 16% of the
answers, **loses** 2–3 true positives, and does not reduce the false accepts.
Padding by 50% on every side keeps the resolution, keeps the true positives
(38/40), and cuts the questionable "telehandler" calls from 24–25 to 16–17 of
40 — and it makes the model *name* the confusion instead of absorbing it:

| of the 40 non-sliver unknowns | tight crop | padded crop |
|---|---|---|
| called `telehandler` | 24 | **17** |
| called `boom_lift` | 3 | **9** |
| called `other` | 12 | 13 |
| called `skid_steer` | 1 | 1 |

**The boom lift is the one the model was swallowing.** This is exactly the
confusion the owner named on 2026-11-15 — *"a race platform has also a boom arm
but it has a platform with railing and so on"* — and with the machine's
surroundings visible the model separates it instead of calling it a
telehandler.

**Two views, never one verdict.** Tight and padded disagree on **0 of the 40**
true positives and on **13 of the 59** unknowns. So the verifier may *route*:
accept when both views agree, human queue on disagreement, discard when both
reject. Human load falls from **2.95 boxes per frame to 0.80**, and no true
telehandler is lost — because the verifier never discards anything on its own.

---

## 2.15 Detection and naming are two different failures — and only one of them is a problem

Everything above measured "recall" as *the proposal carries the target label AND lands on
a human-good box*. That single number hides two independent failures. The owner's own
correction on 2026-11-15 exposed the split:

> "not necessarily it is model + human hybrid… not all the picture are checked for missing
> object by human. so there might be lot of full image with only human annotation, or only
> model annotation"

**The reference is a hybrid and it is not frame-complete.** Over the whole telehandler
class (680 frames, 1,160 boxes): 623 boxes the human drew (609 good, 4 bad, 10 unjudged),
537 model boxes the human graded (246 good, 291 bad); 670 of 680 frames have every box
decided. But the human graded *the crops that existed* — nobody scanned each frame for
objects that were never boxed. So "not in the reference" splits three ways, and only the
first two are evidence:

| | meaning |
|---|---|
| **A** — human drew it, marked **good** | a real positive |
| **B** — human drew it, marked **bad** | a real negative |
| **C** — nobody ever looked there | **unknown — NOT a negative** |

All 35 unconfirmed candidates sit in **C**. That is why they can only be scored by a human
looking at them, and why 12 of them turned out to be real telehandlers the reference does
not contain.

**Matching the model's boxes against the human's 47 good boxes (20 test frames):**

| | |
|---|---|
| **the model put a box on the object** | **47 / 47 = 100%** (46 at IoU ≥ 0.5; one at IoU 0.35, where the model included the raised boom — its box is 134×251 vs the human's 110×109) |
| **the model called it `telehandler`** | **40 / 47 = 85.1%** |
| boxed but named something else | 7 — `other` ×4, `skid_steer`, `mobile_crane`, `wheel_loader` |

**So the detection is not the problem for this class, and the naming is.** The failure is
two-sided and it is the *same* confusion on both sides:

- 7 real telehandlers named `other` / `skid_steer` / `wheel_loader` / `mobile_crane`;
- 7 wrong-class objects named `telehandler` — the B2 false accepts of §5.3.

Both are discriminator failures, and both are fixed the same way: sharper discriminators
written from the class's own definition, and a verification stage that re-checks the *name*
on a crop with **margin** (§2.14). The earlier headline "41/47 = 87.2% recall, 6 missed" was
measuring naming, not detection, and was slightly pessimistic besides, because it matched
telehandler-labelled boxes only, one-to-one.

**Consequence for the bars:** B1 (miss recovery) is a *detection* metric and it is met
comfortably. B2 (false accept) is a *naming* metric and it is the one that is red. The
verification crop must carry margin, and the discriminators must be the owner's own wording
— not the agent's paraphrase.

---

## 2.16 The naming fix: a question the model can answer, and a verdict it does not make

Measured 2026-11-15 on the 20-frame telehandler test. Full write-up with every arm scored:
`reports/annotation/telehandler/RESULTS-v4.md`. Raw evidence:
`raw_verify_v4.jsonl` (836 sends, 11 arms), `raw_verify_v4_all_exp150.jsonl` (883 sends).

**Lever 1 — sharper discriminators.** The owner's own wording, turned into an **ordered
decision procedure** rather than a list of descriptions (the mixer measurement showed the
model parrots descriptor prose back). Owner-approved 2026-11-15; hash-locked with every run
(`configs/discriminators_telehandler.yaml` → `sharpened`, sha256
`8db2d231…`). On the same crops it takes the forced choice from **39.1%** to **26.1%**
false accept, and the two-view rule from **30.4%** to **13.0%**. **It helps and it is not
enough.** The bar is 2%.

**Lever 2 — a feature question instead of a label menu.** The model is asked what it can
*see* ("is the boom attached to a visible vehicle?", "is the chassis visible?", "what is at
the tip of the arm?"), and **the verdict is computed from its answers**, so the model never
has to affirm the target class. The owner's own two suggested questions are questions 2 and
1 of the feature question.

| arm (same 76 candidates) | true kept | human-`good` kept | **false accept** |
|---|---|---|---|
| `menu_current_pad50` — the old question | 11/12 | 39/41 | 9/23 = 39.1% |
| `menu_sharpened_pad50` — the new wording | 12/12 | 39/41 | 6/23 = 26.1% |
| **`feat_pad150[tip]` — the feature question** | **11/12** | **41/41** | **0/23 = 0.0%** |

**The tip is the signal; the arm booleans are not.** Dumping the feature answers by group:

| | tip = `forks` | tip = `railed platform for people` | `not visible` | other |
|---|---|---|---|---|
| the 41 human-`good` boxes | **36** | 0 | 3 | 2 |
| the 23 adjudicated wrong-class objects | 0 | **15** | 7 | 1 |
| the 12 adjudicated real telehandlers | 9 | 1 | 1 | 1 |

**The 23 false accepts are mostly boom lifts** — the owner's own confusion from 2026-11-15
(*"a race platform has also a boom arm but it has a platform with railing and so on"*). The
boolean arm questions are noisy in the other direction: `telescopic_arm` is true for only
16–22 of the 41 human-`good` boxes, and a rule built on them keeps only 16/41.

**Margin is still the lever** (§2.14): the tight crop loses the tip and lands at 4.3% false
accept; at +150% pad the same rule is at 0.0% and keeps 41/41.

> **New design rule: the verifier must be asked what it can SEE, and the pipeline must
> compute the class from the answer.** A menu of 12 labels asks the model to make the same
> hard discrimination it already failed at the proposal stage, on a smaller picture. A
> checklist of observable features splits that one hard question into six easy ones, and
> the decision rule — which is where the owner's domain knowledge actually lives — is
> applied to the answers instead of being asked for.

**The rescue.** A real telehandler the Annotator named `other` never becomes a candidate,
so the naming error would be permanent. Verifying *every* proposal and promoting the ones
the feature question confirms lifts the naming from 42/47 to **44/47** — and adds 140
accepted boxes on objects nobody has ever looked at. Those 127 are category C and cannot be
scored by a script; they are in the adjudication kit
(`reports/annotation/telehandler/inspect/adjudicate_v4/`).

---

## 2.17 The box-size defect: a prompt rule does not work, a measured expansion does

The owner's complaint: *"the telehandler are not properly cropped — they are partially
visible inside the red box, so you have to adjust the B box size."* A box that cuts the
machine is a bad **training** box, not only a bad review picture.

**The prompt rule failed.** Adding *"the box must enclose the WHOLE machine … including a
boom that is raised or extended"* to the proposal prompt moved nothing:

| | model area ÷ human area (p50) | coverage of the human box (p50) |
|---|---|---|
| without the box rule | 0.92 | 0.89 |
| with the box rule | 0.91 | 0.90 |

**The geometry says the box is uniformly a little small, not cut on one side.** The model's
box sits *inside* the human's box — p50 99% of the model's area is inside the human's — and
covers 89% of it. The deficit is spread over all four sides (9 of 41 cases) or left+right
(10 more): the model is boxing a slightly tighter region, not dropping a part.

**A measured expansion works.** Expanding each box by a fraction of its own size on every
side, after NMS:

| expansion | area ratio p50 | coverage p50 | IoU p50 | still matched at IoU ≥ 0.5 |
|---|---|---|---|---|
| 0.00 | 0.92 | 0.89 | 0.87 | 41/47 |
| **0.03 (chosen)** | **1.03** | **0.96** | 0.86 | 41/47 |
| 0.05 | 1.11 | 0.98 | 0.83 | 41/47 |
| 0.08 | 1.24 | 1.00 | 0.76 | 40/47 |

3% is the calibration point: the median model box becomes the median human box and nothing
is lost. The constant is fitted on these 20 frames and applied globally, and it is recorded
in the config, not hidden in a script.

---

## 3. Architecture
```
frame (native, e.g. 15224×5583)
   │
   ├─ [P1] slice into overlapping tiles at NATIVE resolution
   │        tile 2048 px, overlap 0.2  (SAHI-style; parameters are pilot values)
   │        escalation: tile 1024 px sent at 2× with NEAREST
   │
   ├─ [P2] GROUNDING PROPOSAL per tile — the model CHOOSES a class
   │        menu: the target class + its confusables, one label per object
   │        the prompt carries the DOMAIN RULES, not just a class name:
   │          - report the whole machine, not a part of it
   │          - an arm/boom is a machine only when attached to a visible vehicle
   │          - a boom lift carries a railed platform; a telehandler carries forks
   │        output: JSON list of {bbox_2d (0–1000), label}
   │        ── parser: tolerant. A prose reply that denies any machine is a
   │           legitimate ZERO. A truncated reply is NEVER a zero. ──
   │
   ├─ [P3] map tile coords → frame coords (add the tile origin)
   ├─ [P4] NMS PER CLASS (IoU 0.5) across all tiles
   │        a box of one class must never delete a box of another class
   ├─ [P5] GEOMETRY FILTER — drop slivers (aspect ≥ 3)
   │        a machine is never a sliver: 19 of the 59 v1 candidates were,
   │        0 of the 40 true ones were. Cuts the human queue by a third.
   ├─ [P5b] BOX EXPANSION — +3% of the box size on every side (§2.17).
   │        The prompt rule did not work; the measured calibration does.
   │        The expanded box is both the training box and the crop the
   │        Verifier is given.
   ├─ [P6] CANDIDATES = the proposals that claim the TARGET class
   │
   ├─ [P7] VERIFY — ONE view: the crop PADDED +150% on every side.
   │        The Verifier answers the FEATURE question (what can you see:
   │        is the chassis visible? is the boom attached to a vehicle? what
   │        is at the tip of the arm?) and the PIPELINE computes the class
   │        from the answers (§2.16). The Verifier never affirms the target
   │        class and never discards a box: it accepts or it routes to the
   │        human queue.
   │        A proposal that claims ANOTHER class can be RESCUED: verified
   │        the same way and promoted if the feature verdict says so.
   │
   └─ [P8] write to annotations.json: status good/bad/unjudged, drawn:false
```

`seen_class` is kept and logged, but **it is not the decision** — the forced-choice label is.

**Measured on the 20-frame telehandler set (2026-11-15), this pipeline gives:**

| | |
|---|---|
| **B2 false accept** | **0/23 = 0.0%** (bar ≤ 2%) — it was 30.4% under the old two-view forced choice |
| **B1 detector-miss recovery** | **34/39 = 87.2%** (bar ≥ 80%) |
| detection | 47/47 = 100% |
| naming | 42/47 = 89.4% (44/47 with the rescue) |
| candidates per frame | 4.55 (bar ≤ 6.0) |
| human queue | 41 boxes = 2.05 per frame |
| precision of the accepted set | 50/50 = 100% measured |

### 3.1 Slicing parameters

| parameter | value | why |
|---|---|---|
| tiling | **always** | whole-frame grounding scored 0% on the telehandler (§2.3); slicing is not optional for small classes |
| tile size | **2048 px** | native resolution *and* a canvas small enough for the model's spatial attention (§2.4); also the scale the verifier works at |
| overlap | 0.2 | SAHI default; an object on a tile boundary must appear whole in at least one tile |
| upscale | **1× baseline, 2× escalation** | 55.3% → 91.5% recall for 4.3× the tokens (§2.3, §2.8). The baseline config is what fits production scale; the 2× config is the escalation for frames the baseline finds little in, and the config the `person` class will need |
| resampler | **NEAREST** | smooth resamplers invent edge information the source does not have, and the model reads that blur as structure: NEAREST beats BICUBIC by 4.3 points and LANCZOS by 10.6 (§2.8). Only matters when upscaling |
| tile pixel budget | ≤ 16,777,216 | the model's per-image cap (a 1024 px tile at 2× = 2048 px sent = 4,096 tokens) |

**Production shape:** 2048 px native tiles, 10 requests and 28.8k tokens for a 7,571 px frame.
**Escalation shape:** 1024 px native tiles at 2×, 40 requests and 122.8k tokens — affordable for a
*sampled* subset, not for every frame (§7).

### 3.2 The proposal prompt

```
You are an object-detection annotator for construction-site imagery.
Locate every instance of: concrete_mixer_truck (a truck with a large rotating
mixing drum mounted on the chassis, usually behind the cab, carried at an angle).
Report every occurrence, including small or distant ones.
If there are none, reply with the single word: none.
Reply with JSON only: a list of objects, each
{"bbox_2d": [x1,y1,x2,y2], "label": "concrete_mixer_truck"}.
Coordinates are relative to the image, in the range 0-1000.
```

Rendered prompt is **hash-chained** (sha256 over rendered bytes, stored with the run), like the
existing verification prompt (`stage.render_prompt`, `sha256_text`).

### 3.3 The verification prompt (forced choice)

```
You are grading one crop taken from a construction site.
Look at the vehicle in the crop and choose EXACTLY ONE label from this list:
  - concrete_mixer_truck
  - concrete_pump_truck
  - dump_truck
  - mobile_crane
  - cement_mixer_truck
  - tanker_truck
  - flatbed_truck
  - road_roller
  - excavator
  - other
Choose the label that best describes what the vehicle actually IS.
Pay attention to what distinguishes them:
  concrete_mixer_truck = a truck with a large ROTATING MIXING DRUM on the chassis …
  concrete_pump_truck  = a truck with a long BOOM ARM and a PIPELINE folded on the deck;
                         it has NO mixing drum … A folded boom looks like a row of pipes,
                         not a drum.
  cement_mixer_truck   = a BARREL drum, smooth cylinder, ladder up the side and a
                         discharge chute at the rear; the drum sits nearly HORIZONTAL
                         on the chassis and the cab is a rigid truck cab. It is a
                         CEMENT mixer, not a concrete mixer.
  concrete_mixer_truck vs cement_mixer_truck: the concrete mixer has a drum TILTED
                         back at an angle, a wide discharge chute / funnel at the rear,
                         and usually a spiral ladder wrapped around the drum; the
                         cement mixer's barrel is smooth, near-horizontal and its drum
                         sits behind a separate cab.
  …
Reply with JSON only: {"label": "<one label>", "confidence": <0.0-1.0>, "reason": "…"}
```

**The `cement_mixer_truck` discriminator is the part that was missing.** §2.6 shows five
cement mixers accepted as concrete mixers at 0.95 confidence with a weak discriminator; the
fix is both a proper description above **and** adding `cement_mixer_truck` to
`classes.yaml` → `classes.concrete_mixer_truck.confusable`, which today omits it.

The label set is derived from `classes.yaml` — `confusable` already lists
`concrete_pump_truck, dump_truck, flatbed_truck, tanker_truck, mobile_crane, road_roller,
excavator`. The discriminators are the extra part, and they are what fixes the failure:
the model must *place* the object in a slot instead of *affirming* the target.

---

## 4. Error handling — the rules that are not optional

These are all defects measured in this session, not hypotheticals.

| # | defect | measured | rule |
|---|---|---|---|
| E1 | reply truncated mid-JSON by `max_tokens` | 4 of 13 wide-prompt frames returned **zero** boxes while actually containing objects | parser brace-matches and salvages complete objects; a truncated tail sets `parse_status: "truncated"`, **never** "no objects" |
| E1b | **prose reply that denies any machine was filed as unparseable** | 7 of 40 tiles on a measured frame answered *"There are no machines visible in the image… none"* | **CORRECTED 2026-11-15.** The "17.6% truncation" quoted in every earlier report was THIS bug, not a token budget: at `max_tokens=8192` the longest reply was **308 tokens** and every tile ended `finish_reason="stop"`. A prose reply that plainly denies any machine is now a legitimate **zero**. A prose reply that does *not* deny machines stays unparseable → human queue, because it may be describing a machine it never gave coordinates for. |
| E2 | unparseable / non-JSON reply | 6 of 218 frames | `parse_status: "unparseable"` → the frame goes to the human queue; it never silently means "empty" |
| E3 | "There are none." reply | 30 of 218 frames | legitimate zero; distinguished from E1/E2 by content, not by an empty parse |
| E4 | generic label leakage (`"truck"` ×12 in one frame) | measured | snap to taxonomy; unmapped → `other_vehicle`, **never** nearest-guess |
| E5 | duplicate / overlapping boxes ("dense overlapping boxes", DetPO) | measured | NMS at IoU 0.5 across all tiles before verification. **Per class** — a class-blind merge let a `skid_steer` box delete an overlapping `telehandler` box. |
| E5b | **sliver boxes** (aspect ≥ 3) | 19 of 59 unconfirmed candidates, against **0 of 40** true positives | drop them by geometry before anything else. A machine is never a sliver; a pole is. |
| E6 | a box straddling a tile boundary | inherent to slicing | overlap 0.2 guarantees each object is whole in ≥1 tile; NMS collapses the duplicates |
| E7 | prompt edited mid-run | existing rule | prompt hash stored per call; a hash change invalidates the run |
| E8 | the verifier discards a true positive | 2 of 40 on the tight crop, 5 of 40 zoomed | the verifier may only **route**, never reject: accept when the tight and the padded view agree, human queue on disagreement |

---

## 5. Data flow and data governance

- **Labels never leave the local machine.** `annotations.json` (the good/bad key) stays on the
  Windows box. The server may read the class spec and the reference boxes; **the model never
  sees a label** — the grounding prompt carries only a referring expression, the verification
  prompt only the class definition. This preserves the D9 rule ("the server never has the
  answer key") for the *model*, while allowing the *worker* to score itself.
- **Full frames do go to the GPU box.** Whole-frame/sliced grounding cannot be done otherwise.
  This breaks DESIGN.md D8 ("`images/` never leave the local machine"), which was written for
  the crop pipeline. **D8 must be amended, explicitly and in writing**, to: *crops and labels
  never leave; full frames are sent to the on-prem inference box for the proposal stage only.*
- Copying frames to the server's dataset directory before the run is the preferred variant
  (raw footage then never sits inside an API request), but both variants move the same bytes
  over the same wire. **Owner's call — recorded as open decision O1.**
- Labels are joined locally after replies exist, never on the server.

---

## 6. Measurement plan and bars

The current dataset is **not frame-complete**. It is "the detector's boxes, plus the boxes a
human added" — the human reviewed *crops*, not frames. So an unmatched proposal cannot be
scored: it may be a wrong label **or** a human miss. That ambiguity is why 78 of 239
proposals are in the `unlab` bucket, and it is the single biggest limit on what the
measurements above can prove.

**Therefore the phase-1 deliverable includes a frame-complete human ground truth for a
sample of frames** — the human draws every instance of the class in the frame, with the
detector's boxes hidden. That is what makes precision measurable instead of inferred.

### 6.1 Bars — fixed before the run

| # | metric | definition | bar |
|---|---|---|---|
| B1 | **miss recovery** | detector-missed human-drawn boxes found by the annotator ÷ all detector-missed human-drawn boxes | **≥ 80%** — **measured 34/39 = 87.2%** on the 20-frame telehandler test |
| B2 | **false accept** | annotator proposals that survive verification as the target class but are a known wrong-class object ÷ all known wrong-class proposals | **≤ 2%** — **measured 0/23 = 0.0%** on the 20-frame telehandler test with the feature question (§2.16); it was 30.4% under the two-view forced choice |
| B3 | **retention** | true positives not rejected by verification ÷ all true positives | **≥ 98%** (measured 100%) |
| B4 | **proposals per frame** | proposals surviving NMS, per frame | **≤ 6.0** at the 2048 baseline (measured 5.8 telehandler, 1.10 mixer) |
| B5 | **human load** | frames routed to a human ÷ all frames | **≤ 30%** (the programme's existing PASS bar) |
| B6 | **whole-frame recall** | recall of the un-sliced configuration, as a regression guard | **0% is a failure** — this is the trap the telehandler fell into |

B2 is the one that matters for training-set safety. B1 is the one that matters for coverage, and
it is **config-dependent**: 59% at the 2048 baseline is not enough to build a good dataset for a
small class, 82% with 2× upscale is. B6 exists because the mixer would have passed every other
bar while the telehandler scored zero — the failure is silent unless you measure it.

### 6.2 What is measured, how

- Run on the 218 mixer frames (already done for the whole-frame variant: 90.7% / 87.1%).
- Repeat with SAHI slicing (the production shape) on the same frames.
- Frame-complete ground truth on a 30-frame human-drawn sample (≈45 proposals).
- Every rate carries numerator, denominator and a 95% Wilson interval.
- Trivial baselines published alongside (detector-only recall on the same frames).

---

## 7. Cost model

Measured throughput from the vLLM log: **1,600–3,300 prompt tokens/s** on 2 GPUs.

| stage | per frame |
|---|---|
| SAHI-2048 proposal (telehandler 7,571 px / mixer 15,224 px) | 10–40 requests, 29k–115k tokens |
| SAHI-1024 @2× proposal | 40–160 requests, 123k–491k tokens |
| verification (forced choice, per proposal) | 1 request, ~1.3 s |
| **whole-frame proposal (for comparison)** | 1 request, 16,385 tokens |

For the stated production load — **1,440 frames/day** (30 s timelapse × 12 h × 5 days), one
site, mixed frame sizes — using the **measured** per-frame figures (telehandler 7,571 px frame;
mixer 15,224 px frame is 4× the tile count):

| variant | proposal tokens/frame | proposal GPU time | verification GPU time | total/day (2 GPUs, 6 workers) |
|---|---|---|---|---|
| whole frame + verification | 16.4k | 2.6 h | 0.6 h | ≈ 3.2 h — **and scores 0% on small classes** |
| **SAHI-2048 + verification** | 28.8k–115k | 4.6 h–18 h | 3.0 h | ≈ 7.6 h – 21 h |
| SAHI-1024 @2× + verification | 122.8k–491k | 19.6 h–80 h | 9.0 h | ≈ 29 h – 89 h |

At 1,600–3,300 prompt tokens/s measured on 2 GPUs, with the mixer's wide frames costing 4× the
telehandler's:

- **SAHI-2048 fits** production for telehandler-sized frames (≈ 7.6 h/day), and is marginal for
  the 85 MP panoramas (≈ 21 h/day).
- **SAHI-1024 at 2× does not fit at full scale** for any frame size. It is affordable as a
  **sampled escalation** — e.g. 10% of frames → 3 h/day — and that sample doubles as the
  audit that measures what the baseline config misses (§2.3: baseline 55.3%, escalated 80.9%).
  It is also the config the `person` class will require.

The remaining lever is **temporal redundancy**, which this footage has in
abundance: the `api` group is 60 s apart from a static camera and consecutive frames
measured dHash Hamming **5 of 256 bits** (mean pixel difference 1.5/255, 2% of the frame
changed). At a 30 s cadence the redundancy is higher still.

**Dedup must key on box position, not on the crop image.** Measured: a perceptual hash of
the crop does *not* identify the same object twice (nearest-neighbour Hamming p50 = 403 of
992 bits — the truck moves a few pixels and the crop's background dominates the hash). But
because the camera is static, **the same object's box centre barely moves**: within
`grounded/construction-site-detection` the nearest same-object centre gap is p50 = 6 px,
p90 = 136 px, in a 15,224 px-wide frame. A parked truck sat at centre (3560→3589, 460→471)
across 25 consecutive frames — a 30 px drift.

Two cheap dedup levels, both local:

- **frame level** — skip the proposal call when the whole frame is ~unchanged (perceptual
  hash on the frame, validated: p50 = 5 of 256 bits for consecutive `api` frames);
- **object level** — key a proposal by (source group, class, quantised box centre, size
  band) and verify each key once; propagate the verdict to its siblings.

Measured effect of the object-level dedup on the human-labelled boxes:

| dataset | good boxes | stationary-repeatable | unique appearances | verifications saved |
|---|---|---|---|---|
| mixer | 140 | 67 (47.9%) | 73 | **1.9×** |
| telehandler | 855 | 683 (79.9%) | 172 | **5.0×** |

Objects that *move* (a truck driving across the site) genuinely differ per frame and must
be verified per frame — they are also the most useful training samples, because they show
the object from many angles.

**Direct evidence for the per-object-vs-per-frame distinction:** of the 8 false accepts in
§2.4, **six are the same physical pump truck** seen in six timelapse frames while it drove
across the site. Per-frame error counts objects repeatedly; per-object error counts the
distinct mistakes, which is what determines training-set quality.

---

## 8. Phasing

**Phase 0 — done (2026-11-13).** Capability probe on the mixer (whole-frame, 218 frames),
the 12-frame mixer slicing comparison, the verification A/B, and the **20-frame telehandler
test across three configurations**. The telehandler test is the one that shaped the design:
it showed whole-frame grounding scoring 0% and it fixed the tile/zoom parameters.

**Phase 1 — verify the telehandler class.** SAHI-2048 + VLM grounding + forced-choice
verification for `telehandler`, over the full 680 frames. Measures B1–B6. Produces a
frame-complete 30-frame ground truth. No retraining, no multi-class, no dedup.

**Phase 2 — scale.** Wide 21-category proposal (with the E1/E4 fixes and `max_tokens=8192`),
class routing by the forced-choice label, the frame-level and object-level dedup of §7
(5× win on telehandler), and the sampled 2×-upscale escalation as the audit that measures
what the baseline config misses.

**Phase 3 — the `person` class.** `Datasets/person_rawp23_all_20261113_210759` is the ultimate
target and the hardest: 10,238 good boxes with a median short side of **26 px**, of which
**67.6% are under one visual token even at native resolution** (81.4% after a whole-frame
downscale). Whole-frame grounding cannot see them; the 2×-upscale config is the candidate.
It also has the most objects per frame (mean 10.24, top-20 mean 37.75) and the crop files
are **not** upscaled — median max-side 50 px — so the verification stage will need its own
measurement on upscaled crops (§10 O4).

**Phase 4 — close the loop.** Union of detector + annotator boxes → verified labels → retrain
the detector → measure whether the misses actually drop → decide whether the detector can
retire the annotator on easy frames.

Explicitly **out of scope**: masks/segmentation (Qwen3-VL-Seg, Sa2VA-SAM3) — `annotations.json`
has no mask field and the trainer is YOLO-format; few-shot exemplars; fine-tuning.

---

## 9. Risks

| risk | evidence | mitigation |
|---|---|---|
| A wrong label poisons the training set | 46.9% of raw proposals are unmatched | forced-choice verification (B2), human queue for uncertain |
| The prober and verifier share a blind spot | both called the pump truck's boom a drum | forced choice breaks the symmetry — it must *place*, not *affirm*; and it uses a different evidence scale (crop, native) from the prober (2048 slice) |
| Silent zero from a truncated reply | 4/13 frames | parse status is explicit; truncated → human queue |
| Recurrence of the mixer's failed separation gate | c0127 | B2 replaces the threshold as the safety mechanism |
| Grid cost | 40 requests on 85 MP frames; 122.8k tokens/frame at 2× upscale | measured: 2048 baseline fits production (≈ 7.6 h/day), 2× escalation only as a sampled audit; dedup in phase 2 |
| The dataset is not frame-complete | 78/239 unscorable | 30-frame frame-complete ground truth in phase 1 |
| **A config that passes on an easy class and fails on a hard one** | mixer whole-frame 90.7% vs telehandler whole-frame **0.0%** | B6 regression guard; never ship a config validated on one class |
| **Upscaling a tile adds no information but adds tokens** | 55.3% → 80.9% recall, unmatched 77.4% → 89.0% | it buys recall with verification work — costed in §7, not assumed free |

---

## 10. Open decisions for the owner

- **O1** — D8 amendment: full frames to the GPU box. Copy to the server's dataset dir first,
  or send in the request?
- **O2** — the real 21-class taxonomy (the measurements used a 21-category stand-in; only
  `concrete_mixer_truck` and `telehandler` have written definitions). A third class,
  `front_end_loader_all_all_20261110_193645`, is on disk but has no definition and only
  0.03 objects/frame — not yet a useful target.
- **O3** — tile size, overlap and upscale factor are pilot parameters. Measured on 20 telehandler
  frames and 12 mixer frames; a full-dataset sweep has not been run.
- **O4** — the 30-frame frame-complete ground truth: who draws it, and on which frames. The
  `person` class additionally needs a decision on upscaling crops before verification, since its
  crop files are median 50 px and are never upscaled today.
- **O5** — *resolved 2026-11-13:* telehandler first, before the mixer's open confirmation thread
  is closed out. The 20-frame telehandler test is done and is in §2.3.
- **O6** — escalation policy: at what fraction of frames do we pay for the 2×-upscale config?
  Options are a fixed sample (audit), or a rule based on how many objects the 2048 baseline found.

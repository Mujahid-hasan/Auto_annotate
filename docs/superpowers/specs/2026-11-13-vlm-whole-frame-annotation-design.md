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

### 2.4 The verification question, answered by measurement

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

On the 78 proposals matching nothing the human labelled, forced choice says
`concrete_pump_truck` 21, `concrete_mixer_truck` 16, `other` 14, `flatbed_truck` 10,
`tanker_truck` 6 — i.e. it removes 10 more would-be-wrong labels from the training set.

**Conclusion: keep the two jobs, but make verification a forced choice against the class's
confusable set, not an open question.**

---

## 3. Architecture

```
frame (native, e.g. 15224×5583)
   │
   ├─ [P1] slice into overlapping tiles at NATIVE resolution
   │        tile 2048 px, overlap 0.2  (SAHI-style; parameters are pilot values)
   │        each tile ≤ 16,777,216 px → sent unscaled
   │
   ├─ [P2] GROUNDING PROPOSAL per tile, one class
   │        prompt: referring expression + "report every occurrence, incl. small/distant"
   │        output: JSON list of {bbox_2d (0–1000), label}
   │        ── parser: tolerant; a truncated reply is NEVER "zero boxes" ──
   │
   ├─ [P3] map tile coords → frame coords (add the tile origin)
   ├─ [P4] NMS across all tiles (IoU 0.5)      ← kills the "dense overlapping boxes" mode
   ├─ [P5] snap label → taxonomy; unmapped → `other_vehicle` (never nearest-guess)
   │
   ├─ [P6] crop each surviving box at NATIVE resolution
   │
   ├─ [P7] VERIFY — forced choice over the class's confusable set
   │        → concrete_mixer_truck        ⇒ labelled positive
   │          other class                 ⇒ labelled negative for this class
   │          uncertain / ambiguous       ⇒ human queue
   │
   └─ [P8] write to annotations.json: status good/bad/unjudged, drawn:false
```

`seen_class` is kept and logged, but **it is not the decision** — the forced-choice label is.

### 3.1 Slicing parameters

| parameter | value | why |
|---|---|---|
| tile size | **2048 px** | measured best (§2.3); matches the scale the verifier works at |
| overlap | 0.2 | SAHI default; an object on a tile boundary must appear whole in at least one tile |
| tiling trigger | tile always in phase 1 | measurement decides whether a cheaper hybrid is worth it (§8) |
| tile pixel budget | ≤ 16,777,216 | the model's per-image cap |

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
  …
Reply with JSON only: {"label": "<one label>", "confidence": <0.0-1.0>, "reason": "…"}
```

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
| E2 | unparseable / non-JSON reply | 6 of 218 frames | `parse_status: "unparseable"` → the frame goes to the human queue; it never silently means "empty" |
| E3 | "There are none." reply | 30 of 218 frames | legitimate zero; distinguished from E1/E2 by content, not by an empty parse |
| E4 | generic label leakage (`"truck"` ×12 in one frame) | measured | snap to taxonomy; unmapped → `other_vehicle`, **never** nearest-guess |
| E5 | duplicate / overlapping boxes ("dense overlapping boxes", DetPO) | measured | NMS at IoU 0.5 across all tiles before verification |
| E6 | a box straddling a tile boundary | inherent to slicing | overlap 0.2 guarantees each object is whole in ≥1 tile; NMS collapses the duplicates |
| E7 | prompt edited mid-run | existing rule | prompt hash stored per call; a hash change invalidates the run |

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
| B1 | **miss recovery** | detector-missed human-drawn boxes found by the annotator ÷ all detector-missed human-drawn boxes | **≥ 85%** (measured 87.1% whole-frame) |
| B2 | **false accept** | annotator proposals that survive verification as the target class but are a known wrong-class object ÷ all known wrong-class proposals | **≤ 2%** (measured **0%** forced choice, 23.5% open question) |
| B3 | **retention** | true positives not rejected by verification ÷ all true positives | **≥ 98%** (measured 100%) |
| B4 | **proposals per frame** | proposals surviving NMS, per frame | **≤ 3.0** (measured 1.10 whole-frame, 3.4 SAHI) |
| B5 | **human load** | frames routed to a human ÷ all frames | **≤ 30%** (the programme's existing PASS bar) |

B2 is the one that matters. B1, B3, B4, B5 all have measured values already; B2 is the one
that decides whether the training set is safe to build.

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
| SAHI-2048 proposal (mixed 7,571 / 15,224-wide) | 10–40 requests, 29k–131k tokens |
| verification (forced choice, per proposal) | 1 request, ~1.3 s |
| **whole-frame proposal (for comparison)** | 1 request, 16,385 tokens |

For the stated production load — **1,440 frames/day** (30 s timelapse × 12 h × 5 days), one
site, mixed frame sizes:

| variant | GPU time/day on 2 GPUs, 6 workers |
|---|---|
| whole-frame proposal + verification | ≈ 0.6 h |
| SAHI-2048 proposal + verification | ≈ 2.5–3 h |

Both fit. The remaining lever is **temporal redundancy**, which this footage has in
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

**Phase 1 — prove it (this spec).** SAHI-2048 + VLM grounding + forced-choice verification
for `concrete_mixer_truck`. Measures B1–B5. Produces a frame-complete 30-frame ground truth.
No retraining, no multi-class, no dedup.

**Phase 2 — scale.** Wide 21-category proposal (with the E1/E4 fixes and `max_tokens=8192`),
class routing by the forced-choice label, the frame-level and object-level dedup of §7, the
telehandler class (the harder size profile: 31.5% of its boxes are under 2 tokens after the
whole-frame downscale, and 79.9% of its objects are stationary repeats — a 5× dedup win).

**Phase 3 — close the loop.** Union of detector + annotator boxes → verified labels → retrain
the detector → measure whether the misses actually drop → decide whether the detector can
retire the annotator on easy frames.

Explicitly **out of scope**: masks/segmentation (Qwen3-VL-Seg, Sa2VA-SAM3) — `annotations.json`
has no mask field and the trainer is YOLO-format; few-shot exemplars; fine-tuning; the
`other` class (a person at 20×20 is below one visual token — whole-frame grounding cannot
see it, and no amount of slicing changes that).

---

## 9. Risks

| risk | evidence | mitigation |
|---|---|---|
| A wrong label poisons the training set | 46.9% of raw proposals are unmatched | forced-choice verification (B2), human queue for uncertain |
| The prober and verifier share a blind spot | both called the pump truck's boom a drum | forced choice breaks the symmetry — it must *place*, not *affirm*; and it uses a different evidence scale (crop, native) from the prober (2048 slice) |
| Silent zero from a truncated reply | 4/13 frames | parse status is explicit; truncated → human queue |
| Recurrence of the mixer's failed separation gate | c0127 | B2 replaces the threshold as the safety mechanism |
| Grid cost | 40 requests on 85 MP frames | measured cost fits; dedup in phase 2 |
| The dataset is not frame-complete | 78/239 unscorable | 30-frame frame-complete ground truth in phase 1 |

---

## 10. Open decisions for the owner

- **O1** — D8 amendment: full frames to the GPU box. Copy to the server's dataset dir first,
  or send in the request?
- **O2** — the real 21-class taxonomy (the measurements used a 21-category stand-in; only
  `concrete_mixer_truck` and `telehandler` have written definitions).
- **O3** — tile size and overlap are pilot parameters (2048 / 0.2 measured good on 12 frames;
  a full-dataset sweep has not been run).
- **O4** — the 30-frame frame-complete ground truth: who draws it, and on which frames.
- **O5** — whether the telehandler run starts before or after the mixer run is closed out.

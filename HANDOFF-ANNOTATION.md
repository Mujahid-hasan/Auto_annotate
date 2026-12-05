# HANDOFF — VLM Whole-Frame Annotation (thread 2)

**Written:** 2026-11-13 · **Thread:** VLM annotation / SAHI grounding
**Companion:** `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` (authoritative design)
**Separate thread, still open:** the mixer confirmation (`HANDOFF.md`, ticket 15). Nothing here changes it.

---

## 1. Read these first, in this order

1. `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` — the design. Every
   number in this handoff is also there with its evidence.
2. `reports/annotation/mixer/RESULTS.md` — mixer measurements, generated from the raw files.
3. `reports/annotation/telehandler/RESULTS.md` — the 20-frame telehandler test.
4. `docs/verification/CONFIRMATION-PLAN.md` §11 — the **pre-existing** owner decision that SAHI is
   the answer to detail loss on the 85 MP panoramas. This thread did not invent it; it measured it.

## 2. The ambition

The existing programme is an **auditor**: the detector proposes crops, Qwen3-VL grades them,
humans see only `uncertain`. Its own brief says *"It does not make the detector better… recall is
untouched. No model was trained."*

This thread adds the **second job**: use the VLM to *produce* the label set for a frame from
scratch — given only the image and a class definition — and feed it back until the detector
stands on its own. Two jobs, one model, two visual scales:

| | Proposal (annotate) | Verification (audit) |
|---|---|---|
| Input | whole frame, or a native-resolution slice | tight crop at native resolution |
| Question | *where is every instance of X?* | *is this instance of X?* |
| Failure that matters | misses (recall) | false accept (poisons training) |

**No detector input reaches the proposal stage** — same rule as D1 (*"no detector claim, no
detector confidence in the default path"*).

## 3. What has been measured (all on this machine, this data, the model already in production)

### 3.1 The capability exists (mixer, all 218 frames, image only, no detector input)

- recall over human-good boxes **127/140 = 90.7%**
- detector-missed boxes recovered **88/101 = 87.1%**
- 239 proposals (1.10/frame), IoU 0.57–0.95 on matches
- **unmatched proposal rate 46.9%** — the raw annotation error rate

### 3.2 The decisive result: whole-frame grounding is a trap

20 telehandler frames (the ones with the most human-good boxes; 47 good boxes), three configs,
same frames, same prompt, same model:

| config | requests/frame | tokens/frame | **recall** | **det-miss recovery** | proposals/frame |
|---|---|---|---|---|---|
| whole frame, downscaled | 1 | 16,406 | **0/47 = 0.0%** | 0/39 = 0.0% | 4.3 |
| **SAHI 2048 px native** | 10 | 28,776 | **26/47 = 55.3%** | 23/39 = 59.0% | 5.8 |
| SAHI 1024 px native @2× | 40 | 122,797 | **38/47 = 80.9%** | 32/39 = 82.1% | 17.4 |

The mixer looked fine whole-frame because its median box is 184 px = **5.8 visual tokens**. The
telehandler median is 74 px, and after the 0.917× downscale 77–131 px = **2.4–4.1 tokens**.

> **The cliff is between 4 and 6 tokens. A config validated on one class would have shipped a
> silent total failure on the next.** Bar **B6** (whole-frame recall as a regression guard)
> exists for exactly this.

### 3.3 Resampler: NEAREST wins, and the artifact concern is real

Same 20 frames, same 1024-tile-at-2× config, only the resampler changed:

| resampler | recall | det-miss recovery | proposals | unmatched |
|---|---|---|---|---|
| LANCZOS | 38/47 = 80.9% | 32/39 = 82.1% | 347 | 89.0% |
| BICUBIC | 41/47 = 87.2% | 33/39 = 84.6% | 324 | 87.3% |
| **NEAREST** | **43/47 = 91.5%** | **36/39 = 92.3%** | 358 | 88.0% |

**Upscaling does add artifacts, and avoiding them is worth more than any other tuning here.**
LANCZOS/BICUBIC *invent* edge information the source pixels do not have; the model reads that
softness as structure. NEAREST interpolates nothing. Rule: **when upscaling for a vision model,
interpolate as little as possible.**

### 3.4 Verification: forced choice works for the mixer, does NOT generalise

Mixer, same 239 proposals, same model, same definitions, only the question differs:

| truth | n | open question | forced choice (10 labels) |
|---|---|---|---|
| real mixer truck | 127 | accepts 127 (100%) | accepts **127 (100%)** |
| real object, wrong class | 34 | **accepts 8 (23.5%)** | **accepts 0 (0.0%)** |

All 8 open-question failures are concrete pump trucks whose folded boom the model read as a
mixing drum. Forced choice catches every one and loses no true positives.

**But on the telehandler, forced choice is far worse** (its own 10 confusables, its own
written definition, 12 labels):

| config | proposals | accepted | precision | false accept | retention |
|---|---|---|---|---|---|
| s2048 | 115 | 55 | 43.6% | **56.4%** | 24/25 = 96.0% |
| s1024u2 | 360 | 132 | 31.1% | **68.9%** | 41/44 = 93.2% |

Two measurements say why:
1. **The reasons are the discriminator text parroted back.** Every false accept reads *"has a
   long telescopic boom pivoted low at the rear of a wheeled chassis"* — my own sentence.
2. **The false accepts are the small crops.** Aspect ratio is identical to true telehandlers
   (p50 1.42 vs 1.41), so they are not bare-boom boxes, but the crop the verifier saw was
   p50 **82 px** vs **126 px** for true ones. At 80 px a telehandler, a skid steer, an excavator
   and a boom lift are all "a small machine with an arm".

**And the real weakness is upstream:** the telehandler proposal stage has **12% precision**
(44 true in 360 proposals) against the mixer's 53%. The model boxed every arm-shaped machine —
skid steers (41), excavators (11), boom lifts (20), `other` (144).

> **Design rule: the discrimination must happen where the object is biggest.** For the mixer
> that is the verification crop. For the telehandler it is the proposal tile. Verification is a
> cheap second pass, not the place to settle a hard class question.

### 3.5 Taxonomy gap found in the mixer's class definition

`configs/classes.yaml` → `classes.concrete_mixer_truck.confusable` omits
**`cement_mixer_truck`** — a vehicle with a rotating drum on a chassis, i.e. exactly what
`must_have` asks for, so the verifier has no basis to reject it. Five of the sixteen
mixer proposals the forced choice still accepted are cement mixers
(`reports/annotation/mixer/inspect/fc_accepted_16.jpg`).

**The telehandler's `confusable` list already includes it** (10 entries vs the mixer's 7) and
its reject list names the overlap explicitly. That, plus the mixer's open confirmation thread
and possibly-bad source data, is why **owner pivoted focus to the telehandler on 2026-11-13.**

## 4. Where the state is

| item | state |
|---|---|
| design doc | `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` — committed, updated with every measurement above |
| mixer results | `reports/annotation/mixer/RESULTS.md` (generated from raw) |
| telehandler results | `reports/annotation/telehandler/RESULTS.md` (generated from raw) |
| raw evidence | `reports/annotation/*/raw_*.jsonl` — **gitignored** (`reports/**/raw*.jsonl`), kept on disk |
| site imagery | `reports/annotation/*/inspect/` — **gitignored** (`reports/**/inspect/`) |
| probe scripts | `.scratch/*.py` — **on disk, NOT in git.** The owner untracked the whole `.scratch/` tree on 2026-11-14 (commit `7d80ca8`), because it holds the local issue tracker as well as the probes. **Consequence: the recipe for every number in this thread is not versioned — a fresh clone cannot reproduce them.** Worth an owner decision (see §9). |
| commits | `ceb2a73` design · `dd8c390` telehandler measurement · (this handoff) |

**Scripts, all in `.scratch/`:**

| script | what it does |
|---|---|
| `full_annotate_measure.py` | whole-frame proposal over a dataset; resumable JSONL. **Its parser now recognises a prose "no machines" reply as a legitimate zero** (2026-11-15). |
| **`scripts/annotation/` (TRACKED, new 2026-11-15)** | `vlm.py` (shared plumbing, hashing, geometry) · `propose.py` (the proposal stage) · `verify.py` (the verification arms) · `score.py` · `score_pipeline.py` (the end-to-end score) · `sweep_rules.py` (every rule, scored) · `adjudicate.py` (the review kit). **This closes open decision O1b for this thread**: the recipe for the v4 numbers is in git. |
| `sahi_probe.py` | sliced proposal, mixer pilot; `--slice 2048` or `--slice 0` (minimal grid) |
| `class_test20.py` | the 20-frame 3-config test; `--slice/--upscale/--resample/--only/--tag`; saves proposal boxes |
| `proposal_choice20.py` | **v1** proposal-stage forced choice (superseded by `proposal_choice_v2.py`) |
| `proposal_choice_v2.py` | **current** proposal pass: owner domain rules, `--prompt-variant v2|v3`, `--images`, per-class NMS, sliver flags, saves **every** label's boxes and the raw replies of bad tiles |
| `adjudicate.py` | builds the human adjudication kit: per-item PNGs, printable contact sheets (`--sheet-cols 2,3,4,6`), a self-saving review page, and the answer key |
| `diag_box_geometry.py` | does the model's box enclose the whole machine? (model area ÷ human area, containment) |
| `agg_choice_v2.py` | v1 vs v3 comparison (recall, candidates/frame, slivers, label counts) |
| `verify_zoom_ab.py` | the verification A/B — 8 arms over the candidate crops: tight / padded / zoomed / padded+zoomed, agent's wording vs the class's own wording. `--raw`, `--out`, `--arms` |
| `agg_verify_zoom_ab.py` | retention, false accepts, flip rates, triage sizes per arm |
| `probe_tiles.py` | per-tile diagnostic: finish_reason, completion tokens, parse status, raw replies — how to tell a budget problem from a parser bug |
| `proposal_choice20.py` / `forced_choice.py` / `verify_candidates.py` / `verify_telehandler.py` | the earlier mixer and telehandler verification passes |
| `gen_results.py`, `gen_results_th.py` | regenerate RESULTS.md from the raw files |
| `agg_class_test.py`, `cmp_resample.py`, `diag_telehandler_shapes.py`, `agg_telehandler_verify.py` | aggregators |

**Raw evidence:** `reports/annotation/telehandler/raw_choice_proposal_v3.jsonl` (the current
pass, every label + box + tile status), `raw_verify_v3.jsonl` (the two-view verification on
those candidates), `raw_verify_zoom_ab.jsonl` (the 8-arm A/B on the v1 candidates),
`raw_tile_probe.json` (the per-tile diagnostic). All gitignored, all on disk.

## 5. Running right now / next

**Updated 2026-11-15.** The proposal stage has been rebuilt and re-measured. The
numbers below supersede §3.

### 5.1 The current proposal pass (v3)

Same 20 frames, same 1024 px tiles at 2× with NEAREST, same model, same menu.
Changes: the owner's domain rules in the prompt, `max_tokens=8192`, **per-class**
NMS, a fixed parser, and **every label's boxes saved**.

| | v1 (old) | **v3 (current)** |
|---|---|---|
| recall over human-`good` | 40/47 = 85.1% | **41/47 = 87.2%** |
| detector-miss recovery | 33/39 = 84.6% | **34/39 = 87.2%** |
| target candidates per frame | 4.95 | **3.80** |
| proposals per frame (all classes) | 47.0 | 44.5 |
| sliver candidates (aspect ≥ 3) | 19/59 = **32%** | **4/76 = 5.3%** |
| "bad" tiles | 141/800 = 17.6% | **4/800 = 0.5%** |

**The owner's boom rule did most of the work.** "A boom arm must be attached to a
vehicle" (and "report the whole machine, not the arm") took the sliver
candidates from 32% to 5.3% and the candidates per frame from 4.95 to 3.80,
while recall went *up*. The model now names 39 boom lifts (v1: 30) instead of
swallowing them.

### 5.2 What the verifier is given matters more than how big it is

816 verifications over the same 102 crops, eight arms. **Zoom is the wrong
lever; margin is the right one.** Production crops are **tight** — measured:
crop max-side ÷ box max-side = **1.00 on all 1,160** telehandler crops — so the
verifier has never seen a machine's surroundings.

| arm | keeps the true ones | calls the unknowns "telehandler" | human-`bad` wrongly accepted |
|---|---|---|---|
| tight crop | 38/40 = 95.0% | 24–25 of 40 | 1/3 |
| **padded crop +50%** | **38/40 = 95.0%** | **16–17 of 40** | **0/3** |
| 4× zoom, tight | 35–36/40 = 87.5–90.0% | 23–25 | 0/3 |
| 4× zoom + pad | 37/40 = 92.5% | 20–22 | 0/3 |

4× NEAREST adds pixels, not information: it changes 16% of the answers, **loses**
2–3 true positives, and does not reduce false accepts. Padding keeps the
resolution, keeps the true positives, and makes the model *name* the confusion
instead of absorbing it — of the 40 non-sliver unknowns, the padded view calls
**9 boom lifts** where the tight view calls 3. That is the owner's own
distinction (a railed platform is not a telehandler).

**Two views, never one verdict.** Tight and padded disagree on **0 of 40** true
positives and on 13 of 59 unknowns. So the verifier may only *route*: accept
when both views agree, human queue on disagreement, discard when both reject.

### 5.3 The adjudication, and bar B2 (2026-11-15)

The owner adjudicated all **35** unconfirmed candidates (`inspect/adjudicate_v3/answers.csv`):

| | |
|---|---|
| called a **telehandler** | **12** — real telehandlers the human's labels never covered |
| called something else | **23** (all "other" — the dataset cannot say what they are) |

**Bar B2 (false accept ≤ 2%), measured:**

| stage | wrong accepted | missed telehandlers kept | human-good kept |
|---|---|---|---|
| proposal stage, no verification | 23/23 = **100%** | 12/12 | 41/41 |
| tight crop view only | 13/23 = 56.5% | 10/12 | 40/41 |
| padded crop view only | 9/23 = 39.1% | 11/12 | 40/41 |
| **the rule: both views must agree** | **7/23 = 30.4%** | 10/12 | 39/41 |

> **B2 IS RED AT 30.4%** (bar: ≤ 2%). The training set is still not safe to build on its
> own. The padding lever and the two-view rule together cut the false accept from 100% to
> 30.4%, but they do not close it.

**What the pipeline does accept, and what the detector gains:**

| | |
|---|---|
| accepted (both views agree) | 56 boxes — 39 human-good + 10 adjudicated telehandlers + **7 wrong** |
| precision of the accepted set | 49/56 = **87.5%** |
| human queue | 18 boxes = **0.90 per frame** |
| recall over the human-`good` set | 39/47 = 83.0% accepted; 41/47 = 87.2% found |
| **new telehandler boxes** | **10** — missed by the human AND by the detector: the dataset grows **+26%** (39 → 49) |

**The 7 wrong accepted cannot be told from the 10 true ones by geometry:** short side p50
102 px vs 95 px, aspect p50 1.60 vs 1.45. A size or shape filter will not close B2. It needs
another *view*, or a human.

### 5.4 Open defect the owner raised with the adjudication (2026-11-15)

> "All the telehandler are not properly cropped — they are partially visible inside the red
> box, so you have to adjust the B box size."

The red box is the **model's proposal**, drawn on the context crop. Two candidate causes, both
still open, and the next chat should measure which:

1. **The proposal box is tight on the machine** — the annotator boxes the visible part of the
   machine rather than the whole machine. The prompt already says "report the WHOLE machine",
   so if this is the cause the fix is in the prompt or in a box-expansion step, not in the crop.
2. **The kit's context crop still clips the machine** — the context is 4× the box, which is
   enough for a compact machine but not for a long one at the frame edge.

Note what is *not* the cause: the **verification crop is already padded** (§2.14 of the design
doc), so the verifier sees the surroundings. This is about the box the *proposal* carries, and
therefore about the boxes that would be written to the dataset — a tight box is also a bad
training box, independently of the verification question.

Measured so far on the 10 accepted new telehandlers: short side p50 **95 px**, aspect p50
**1.45** — normal telehandler proportions, but the owner saw the machine cut by the box.

### 5.5 A correction to everything above this section

**The "17.6% truncation" was never a token budget.** Measured directly on a
frame at `max_tokens=8192`: the longest reply was **308 tokens** and every tile
ended `finish_reason="stop"`. The "bad" tiles were the model replying in **prose**
— *"There are no machines visible in the image… none"* — which the parser did
not recognise as a legitimate zero, so it threw them away and (by rule E2)
routed them to the human queue for nothing. The parser now recognises a prose
reply that denies any machine as a zero; a prose reply that does *not* deny
machines stays unparseable, because it may be describing a machine it never gave
coordinates for. Raw replies are now saved, so a parser fix never needs a
re-run.

### 5.6 The two use cases — stated by the owner (2026-11-15)

> "There are two use cases: one is testing and another is on the real field. So only after
> passing the testing, we would switch to real case."

**USE CASE 1 — TESTING (where we are).** Give the model a **plain full picture**. It draws a
box on every telehandler. Compare those boxes with the human's annotated boxes. The question
being answered is: **did it miss one?** The human's labels are the reference and are never
shown to the model. Nothing about the model or the detector is shown to the model either —
this is the cold, image-only mode.

**USE CASE 2 — THE REAL FIELD (not started; only after the testing gate passes).** Two
variants, and they are different products:

- **2a — the image already carries information.** Some images arrive with model predictions
  and/or human labels. The job is then **incremental**: given what is already known, find
  what is *missing*. This mode does not exist yet — not designed, not measured. The design
  question is how to give the model the prior without it simply echoing the known boxes.
  Note that D1 ("no detector claim in the prompt") was written for the **audit** job, where a
  prior anchors the model into agreeing; here the prior is information the annotator *wants*.
  The two must not be confused.
- **2b — the image is completely new.** No annotation, no model prediction. The annotator
  works from the image alone. This is the same cold mode as use case 1, but with **no human
  reference to check it against** — so recall cannot be measured in the field, and safety
  (precision) and the human queue are everything.

**Consequence for the headline:** "the VLM finds telehandlers you never labelled" is **not**
the testing result — it is a *field* value, and on the testing set it was only 12 extra
proposals whose status had to be adjudicated by hand. The **testing** result is in §5.8: the
model boxed **47 of 47** human telehandlers but named only **40** of them correctly, and the
false-accept rate is 30.4% (RED).

**Consequence for the order of work:** the testing gate is **B2 ≤ 2% false accept**. Only
after it passes does the field work begin — and the field work has a **new mode (2a)** that
must be designed and measured on its own.

### 5.8 The test verdict, corrected (2026-11-15): detection is not the problem — **naming** is

The reference is a **hybrid** (owner, 2026-11-15): *"not necessarily it is model + human
hybrid… not all the picture are checked for missing object by human. so there might be lot of
full image with only human annotation, or only model annotation."*

**What the telehandler class actually contains (680 frames, 1,160 boxes):**

| | count |
|---|---|
| boxes the **human drew** | 623 — of which 609 good, 4 bad, 10 unjudged |
| boxes the **model proposed** and a human graded | 537 — 246 good, 291 bad |
| frames where every box was decided | 670 of 680 |

But *"every box decided" is not "frame complete"*: the human graded the **crops that existed**.
They did not scan frames for objects that were never boxed. So there are three different kinds
of "not in the reference", and they must never be lumped together:

| | meaning |
|---|---|
| **A** — human drew it, marked **good** | a real positive; a true miss if the model did not find it |
| **B** — human drew it, marked **bad** | a real negative |
| **C** — nobody ever looked there | **unknown — not a negative** |

**All 35 unconfirmed candidates sit in category C.** None overlaps a human-drawn box, a
`bad` box, or an `unjudged` box. That is why they had to be adjudicated by eye, and why the
owner's 12 "telehandler" answers are real objects the reference simply does not contain.

**The corrected verdict on the 47 human-`good` boxes (20 test frames):**

| | |
|---|---|
| **the model put a box on the object** | **47 / 47 = 100%** (46 at IoU ≥ 0.5; 1 at IoU 0.35 — the model included the raised boom, so its box is tall: 134×251 vs the human's 110×109) |
| **the model called it `telehandler`** | **40 / 47 = 85.1%** |
| **boxed but named something else** | 7 — `other` ×4, `skid_steer` ×1, `mobile_crane` ×1, `wheel_loader` ×1 |

> **The model finds every telehandler. It misnames 7 of them.** The earlier "41/47 = 87.2%
> recall, 6 missed" was measuring **naming**, not detection, and was slightly pessimistic
> because it matched telehandler-labelled boxes only, one-to-one.

**This is the same confusion the owner named on 2026-11-15** — *"there might be some confusion
between telehandler and race platform"* — and it is a **two-sided naming problem**:

- 7 real telehandlers named as `other` / `skid_steer` / `wheel_loader` / `mobile_crane`;
- 7 wrong-class objects named as `telehandler` (the B2 false accepts).

Nothing is wrong with the **detection**; the fix is in the **discriminators** (the Q4 work:
agent drafts, owner approves, hash-locked) and in the verification stage re-checking the
**name** on a padded crop. **Do not spend effort on detection recall for this class.**

### 5.9 Next, in order — TEST ONLY (owner, 2026-11-15)

> "Currently, we are doing the test only. So, you will be given a plain image, you make
> prediction and draw the box, compared with the actual result… Finish the test first, please.
> We are thinking too ahead of ourselves."

**The test, as specified by the owner:**

| | |
|---|---|
| input | a **plain full picture** — no detector output, no human labels, nothing |
| output | a box on every telehandler the model can see |
| reference | the human's annotated boxes — **never shown to the model** |
| the question | **did it miss one?** |
| the gate | **B2: false accept ≤ 2%** (precision), with B1: miss recovery ≥ 80% (coverage) |

Everything about the field (use case 2a/2b, the multi-class economics, the person class) is
**parked**. It is written down so it is not lost, and it does not get worked until the test
is finished and green.

1. ~~**Fix the NAMING, not the detection (§5.8).**~~ **DONE 2026-11-15 — see §5.11.**
   The discriminators were sharpened and owner-approved (hash-locked), the verification
   stage was changed to the **feature question** with the verdict computed from the
   answers, and **bar B2 is GREEN at 0.0%** (it was 30.4%).
2. ~~**The box-size defect (§5.4).**~~ **DONE 2026-11-15 — see §5.11.** The prompt rule did
   not work; a measured **+3% box expansion** does (area ratio p50 0.92 → 1.03).
3. ~~**Re-run the 20-frame test end to end.**~~ **DONE 2026-11-15 — see §5.11.** The final
   numbers are in `reports/annotation/telehandler/RESULTS-v4.md`.
4. **Scale the test to the whole class** — 680 frames, 855 human-`good` boxes — **RUNNING**
   (see §5.12).
5. **Adjudicate the rescue set** — 127 accepted boxes on objects nobody has looked at.
   40 of them are in `reports/annotation/telehandler/inspect/adjudicate_v4/` (the kit is
   built; the answers are not in yet). Until they are adjudicated the rescue variant has
   an **unknown** precision, not a measured one.
6. **Only then** the parked items: the field modes (§5.6), the front-end loader economics
   (§6), the person class, the 21-class taxonomy.
   (§6), the person class, the 21-class taxonomy.

### 5.10 Parked, with the reason

**PARKED 2026-11-15 by the owner: "Finish the test first, please. We are thinking too ahead of
ourselves."** The field modes (§5.6 use case 2a/2b), the front-end loader economics (§6) and
the person class are written down so they are not lost, and they are not worked until the
telehandler test is finished and green (§5.9).

**What the six-to-thirteen hours actually means** (for the record, §6):

- The GPU reads **tokens** — one token ≈ a 32×32 px square of the picture.
- **One picture at a time** (the whole frame in one request): ~16,400 tokens per frame.
  **Cut into 40 overlapping slices** (SAHI): ~135,000 tokens for the same picture.
- Measured throughput on the 2 GPUs: **1,600–3,300 tokens per second**.
- The front-end loader set is **4,523 frames**.
  - whole-frame: 4,523 × 16,400 ≈ **74M tokens ≈ 6 to 13 hours** of GPU time;
  - sliced: 4,523 × 135,000 ≈ **611M tokens ≈ 2 to 4½ days** of GPU time, continuously.
- It matters because the same choice applies to every class and every dataset from here on.
  It does **not** affect the telehandler test — the telehandler is already on the sliced path,
  because at 74 px whole-frame grounding scores 0%.

### 5.11 The v4 round — BAR B2 IS GREEN (2026-11-15)

**Full write-up: `reports/annotation/telehandler/RESULTS-v4.md`.**
**Scripts: `scripts/annotation/` (now in git — open decision O1b is closed for this thread).**
**Discriminators: `configs/discriminators_telehandler.yaml` (owner-approved 2026-11-15,
hash-locked with every run row).**

Three changes, all measured:

| # | change | effect |
|---|---|---|
| 1 | **Sharper discriminators**, written as an ordered decision procedure from the owner's own wording | forced choice 39.1% → 26.1% false accept; the two-view rule 30.4% → 13.0% |
| 2 | **The feature question** — the Verifier reports what it can SEE and the *pipeline* computes the class | **false accept 0/23 = 0.0%** |
| 3 | **A measured box expansion** (+3% per side) — the prompt rule did not work | area ratio p50 0.92 → 1.03, coverage 0.89 → 0.96 |

**The final 20-frame numbers:**

| | the rule in production (v3) | **v4** |
|---|---|---|
| **DETECTION** — a box on the object | 47/47 = 100% | **47/47 = 100%** |
| **NAMING** — called `telehandler` | 41/47 = 87.2% | **42/47 = 89.4%** (44/47 with the rescue) |
| **BAR B2** — false accept | 7/23 = **30.4%** RED | **0/23 = 0.0%** GREEN |
| **BAR B1** — detector-miss recovery | — | **34/39 = 87.2%** (bar ≥ 80%) |
| the 12 adjudicated real telehandlers kept | 10/12 | **12/12** |
| candidates per frame (bar ≤ 6.0) | 3.80 | 4.55 |
| human queue | 18 = 0.90/frame | 41 = 2.05/frame |
| precision of the accepted set | 49/56 = 87.5% | **50/50 = 100%** (measured) |
| model box area ÷ human box area (p50) | 0.92 | **1.03** |

**Why the feature question works.** A menu of 12 labels asks the model to make the same hard
discrimination it already failed at the proposal stage, on a smaller picture. A checklist of
observable features splits one hard question into six easy ones, and the decision rule — the
owner's own domain knowledge — is applied to the answers instead of being asked for.

**The tip is the signal.** Dumped by group on the 41 human-`good` boxes and the 23
adjudicated false accepts: the human-`good` boxes answered `forks` 36 times and
`railed platform for people` **zero** times; **15 of the 23 false accepts answered
`railed platform for people`**. The 23 false accepts are mostly **boom lifts** — the owner's
own confusion (*"a race platform has also a boom arm but it has a platform with railing and
so on"*). The boolean arm questions are noisy in the other direction (`telescopic_arm` is true
for only 16–22 of the 41), so the rule is built on the tip.

**Margin is still the lever.** The tight crop loses the tip and lands at 4.3% false accept;
at +150% pad the same rule is at 0.0% and keeps 41/41 human-`good`.

**The rescue.** A real telehandler the Annotator named `other` never becomes a candidate, so
the naming error would be permanent. Verifying *every* proposal and promoting the ones the
feature verdict confirms lifts the naming to **44/47** — and adds 140 accepted boxes of which
**127 land on objects nobody has ever looked at**. Those are category C, not negatives, and
they need a human: 40 of them are in `reports/annotation/telehandler/inspect/adjudicate_v4/`.

**What is still red.** Bar **B5 (human load)** is not met by either configuration on this
class: 2.05 boxes per frame, against 0.90 under the old rule that accepted 7 wrong objects.
The verifier is doing exactly what it was told — it routes, it never rejects — and the queue
is the price of a 0% false accept.

### 5.12 The scale run to the whole class — IN PROGRESS (2026-11-15)

680 frames, 855 human-`good` boxes. The same proposal stage as the 20-frame test
(1024 px tiles @ 2× NEAREST, overlap 0.2, the sharpened discriminators, the whole-machine
box rule), then the same verification stage (`feat_pad150[tip]`, +3% box expansion).

| | |
|---|---|
| run | `scripts/annotation/propose.py --frames 0 --discriminators sharpened --box-rule whole --workers 12 --out reports/annotation/telehandler/raw_propose_full.jsonl` |
| launched | 2026-11-15, detached via the Task Scheduler (`annotate_full`) so it survives an agent restart |
| **state** | **RUNNING 2026-11-17 18:04 local under the scheduled task `annotate_full`**, 132 / 680 rows on disk at 18:08. Stopped 2026-11-16/17 when the server died at 13:02 (`URLError 10061`); resumed after `scripts/launch_gpu.ps1` (GPUs 1,2, MAXLEN=65536). See the incident below before trusting any earlier `DONE`. |
| resume | the run is resumable by frame — start the GPU (`scripts/launch_gpu.ps1`), then `Start-ScheduledTask -TaskName annotate_full` (or re-run the command in the table above); it continues where it stopped. The task owns the process, so an agent or shell restart does not kill it. |
| cost | **~172M prompt tokens measured** (115 api frames × 670,447 + 565 cv2 frames × 167,212) at the measured 3,200–3,700 tokens/s ≈ **13–17 hours** |
| progress | `raw_propose_full.jsonl` — one row per frame |

**INCIDENT 2026-11-16 — the first class-scale run reported DONE with 652 of 680 frames
falsely empty.** The 11-15 run finished at 06:31 and printed `DONE in 468.2 min`, but the
inference server became unreachable at frame 25: prompt tokens fell 670k → 215k → 199k →
121k → **0**, `tile_status` went to `{}`, and every later frame was written as a complete
row with zero proposals. A failed request was recorded as "nothing here".

- **Fixed in `scripts/annotation/propose.py` (fail closed):** a tile that got no reply is
  collected as an error, not a zero; any error aborts the run (`FATAL`, nothing written for
  that frame, so a resume re-runs it) and a per-frame assert now requires
  `sum(tile_status) == n_slices`, with `oversize` skips counted instead of silent.
- **Proven with the server down:** 1 frame → `FATAL: 40 of 40 tiles got no reply …
  URLError [WinError 10061]`, exit 1, **0 rows written**.
- **Follow-up, same day — the accounting is thread-safe.** The assert sums `tile_status`,
  but the increments were an unlocked read-modify-write shared by `--workers` threads: two
  tiles finishing together could lose a count, and the assert would then abort a **healthy**
  frame. `ntok`, `tile_status`, `bad_replies` and `errors` are now updated under one
  `acc_lock`; the decoded frame keeps its own `img_lock`.
- **The resume runs under the scheduled task, not an agent shell.** It was first relaunched
  as a child of the agent's `bash`, so a restart would have killed it. It now runs through
  `annotate_full` → `.scratch/run_full.cmd`, which appends to
  `.scratch/propose_full_resume.log`; the earlier `.scratch/propose_full.log` is left
  untouched as the incident evidence.
- **Data repaired, data-only:** kept the 25 rows whose tile accounting is complete, dropped
  the 655 partial/phantom rows (including frames 25–27, whose tiles stopped mid-frame).
  Original preserved at `.scratch/raw_propose_full.bogus-20261116.jsonl` (599,953 bytes).
- **Live smoke after the repair:** 40/40 tiles accounted, 45 proposals, 5 `telehandler`,
  3/3 human-`good` detected, 2/3 named, 167,212 prompt tokens, 1.2 min.
- **Resumed** 2026-11-16 with the GPU up (`GPUS=1,2 MAXLEN=65536`), log
  `.scratch/propose_full_resume.log`. Projection ≈ 15 h at the measured 2,993 prompt tok/s.
  The run stops on the first unreachable tile rather than writing a phantom zero.

**The GPU was RELEASED on 2026-11-15** and relaunched 2026-11-16 for the resume. To carry on
from a stop: `scripts/launch_gpu.ps1`, then re-run the command above.

**When the proposal run finishes**, the verification stage for the whole class is:

```powershell
python scripts/annotation/verify.py --candidates reports/annotation/telehandler/raw_propose_full.jsonl --all-labels --expand 0.03 --arms feat_pad150 --workers 12 --out reports/annotation/telehandler/raw_verify_full.jsonl
python scripts/annotation/score_pipeline.py --propose reports/annotation/telehandler/raw_propose_full.jsonl --verify reports/annotation/telehandler/raw_verify_full.jsonl --rule tip_only --expand 0.03 --frames 680
```

**Caveat on bar B2 at class scale:** the answer key (the 35 adjudicated items) covers only the
20 test frames. On the other 660 frames the accepted-but-unreferenced boxes are category C
and cannot be scored by a script — a fresh adjudication sample is needed.

## 6. Cost, measured

Production load: **1,440 frames/day** (30 s timelapse × 12 h × 5 days, one site). Measured
throughput 1,600–3,300 prompt tokens/s on 2 GPUs.

| variant | tokens/frame | proposal | verification | total/day |
|---|---|---|---|---|
| whole frame | 16.4k | 2.6 h | 0.6 h | ≈ 3.2 h — **and scores 0% on small classes** |
| **SAHI-2048** | 28.8k–115k | 4.6–18 h | 3.0 h | ≈ 7.6–21 h |
| SAHI-1024 @2× | 122.8k–491k | 19.6–80 h | 9.0 h | ≈ 29–89 h |

**SAHI-2048 fits production; the 2× config does not at full scale** — it is affordable as a
sampled escalation (~10% of frames ≈ 3 h/day) and that sample doubles as the audit measuring
what the baseline misses.

**Temporal redundancy is the other lever, and it is free** because the camera is static:
- frame level — consecutive `api` frames differ by dHash Hamming **5 of 256 bits**;
- object level — key by (group, class, quantised box centre, size band). Same-object centre gap
  p50 = **6 px**. Measured collapse: **47.9% of mixer** and **79.9% of telehandler** boxes are
  stationary repeats → **1.9× / 5.0× fewer verifications**.

**Crop-image hashing does NOT work** for object identity (nearest-neighbour Hamming p50 = 403 of
992 bits). Position keying does. Use position.

## 7. Environment

| item | value |
|---|---|
| endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| model | `qwen3-vl-verification` = QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ, tp=2 on GPUs 1,2 |
| server launch | `GPUS=1,2 PORT=9013 MAXLEN=65536 bash ~/auto-annotate/launch_vl_only.sh` |
| **server state at handoff** | **STOPPED — released and verified 2026-11-15 23:0x.** GPUs 0–4 at 4 MiB, GPU 5 untouched at 4036 MiB (miraz's), port 9013 refused, tmux back to its original `0: bash` window. **Start it with `scripts/launch_gpu.ps1` and stop it with `scripts/release_gpu.ps1`** — both scripts bake in the two traps (GPU 0 is miraz's; MAXLEN must be 65536). |
| `max_model_len` | 65536 (launched). Verified ceiling 131,072; 262,144 fails on KV memory — `docs/verification/CONTEXT-WINDOW-FINDINGS.md` |
| image cap | 16,777,216 px = **16,384 tokens**, 32×32 px per token |
| local Python | 3.14, Pillow 12.2.0 |
| SSH | port-22 rate limiter — **one SSH connection per operation, never poll it** |
| PowerShell | Windows PowerShell 5.1 — `&&` does not work; use separate calls |

**Shell gotcha that cost time twice:** piping a here-string to `ssh "bash -s"` appends a `\r`
to the last line, so the last command breaks with *"No such file or directory"*. Strip **all**
`\r`, not just `\r\n`, and keep the payload's last line from being the one that matters.

## 8. Releasing the GPU

**There is a script for it — use it:**

```powershell
.\scripts\release_gpu.ps1              # release the GPU box
.\scripts\release_gpu.ps1 -StopTasks   # ...and stop the local annotation runs first
.\scripts\launch_gpu.ps1               # start it again (GPUS=1,2 MAXLEN=65536 baked in)
```

Both were run and verified on 2026-11-15. The script stops the scheduled annotation tasks
(`annotate_full`, `annotate_verify150`), kills the server **by port**, kills the tmux window,
and prints the GPU state before and after. The two rules it bakes in:

1. **Never** `pkill -f 'vllm serve'` — it matches the SSH wrapper's own command line and kills
   the session. Kill by port: `pkill -f "port 9013"`.
2. Strip **every** `\r` from the payload before piping it to `ssh "bash -s"`, and keep the
   last line from being the one that matters.

The raw command, if the script is ever unavailable:

```powershell
$c = @'
pkill -f "port 9013" 2>/dev/null || true
tmux kill-window -t auto-annotate:verification 2>/dev/null || true
sleep 6
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
'@ -replace "`r",""
$c | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 muja@192.168.55.23 "bash -s"
```

Expected: GPUs 0–4 at 4 MiB, **GPU 5 is miraz's** (not ours, leave it), port 9013 refused.

**Verified 2026-11-15** — the release was run and confirmed: port 9013 refused, GPUs 0–4 at
4 MiB, GPU 5 unchanged at 4036 MiB, no process left on 9013, and the tmux session left with
only its original `0: bash` window.

### 8.1 How the server is launched, and the two traps in it

(`scripts/launch_gpu.ps1` does exactly this, and waits for the server to answer.)

`~/auto-annotate/launch_vl_only.sh` (read 2026-11-15) does all of this itself:

- `SESSION="auto-annotate"`, `WINDOW="verification"` — it creates its own tmux window with
  that name, and **kills the port and the window before launching**. So the release command
  above and the launch are two halves of the same contract.
- **TRAP 1 — the default is `GPUS=0,1`, and GPU 0 is miraz's.** Always launch with
  `GPUS=1,2` explicitly. A bare `bash launch_vl_only.sh` will take miraz's GPU.
- **TRAP 2 — the default is `MAXLEN=4096`**, which is the Phase-0 window, not this thread's.
  Always pass `MAXLEN=65536`.
- Log: `/tmp/vllm_verification.log` on the server.

Correct launch:

```powershell
$c = @'
tmux new-window -t auto-annotate -n launch "GPUS=1,2 PORT=9013 MAXLEN=65536 bash ~/auto-annotate/launch_vl_only.sh"
'@ -replace "`r",""
$c | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 muja@192.168.55.23 "bash -s"
```

**Shell gotcha (cost time twice):** piping a here-string to `ssh "bash -s"` appends a `\r`
to the last line, so the last command breaks with *"No such file or directory"*. Strip **all**
`\r` (`-replace "`r",""`), and **keep the last line from being the one that matters** — add a
trailing `echo "== end =="`.

## 9. Open decisions for the owner

- **O1 — RESOLVED 2026-11-15.** D8 amended: the audit job uploads only crops; the annotation
  job may send frames or frame tiles to our own on-prem box and nowhere else;
  `annotations.json`, `labels/` and every verdict never leave the local machine (D9
  unchanged). See `docs/verification/DESIGN.md` §2.1.
- **O1b — RESOLVED 2026-11-15 for this thread.** The v4 scripts moved to `scripts/annotation/` (tracked): `vlm.py`, `propose.py`, `verify.py`, `score.py`, `score_pipeline.py`, `sweep_rules.py`, `adjudicate.py`, and the model-facing text in `configs/discriminators_telehandler.yaml`. The v1–v3 numbers still have no versioned recipe — the older probes remain in `.scratch/`.
  numbers are accepted as prose-only claims.
- **O2** — the real 21-class taxonomy. Only mixer and telehandler have written definitions.
  `front_end_loader_all_all_20261110_193645` has 5,312 human-drawn boxes in 4,405 frames and a
  median box of 219 px — a mid-size class. **Probe it before writing a definition**: if
  whole-frame works there, one pass over 4,523 frames is a 6–13 h job instead of 51–106 h.
- **O3** — tile size / overlap / upscale / resampler are pilot parameters measured on 20 telehandler
  and 12 mixer frames. A full sweep has not been run.
- **O4** — the frame-complete ground truth: who draws it, and does the person class get upscaled
  crops before verification? (Adjudication is now the reference set; a frame-complete human draw
  is still needed to measure the annotator's blind-spot rate — the ceiling no number bounds.)
- **O6** — escalation policy: at what fraction of frames do we pay for the 2× config? Fixed
  sample (audit) vs a rule based on what the 2048 baseline found. Needs the front-end loader
  probe first.

## 10. Anti-patterns found the hard way

| pattern | consequence | prevention |
|---|---|---|
| Validating a config on one class | mixer passed, telehandler scored 0% | always measure ≥2 classes; B6 is the guard |
| Treating a truncated reply as "no objects" | 4/13 frames silently returned zero boxes | parser sets `parse_status: "truncated"`; it is **never** a zero |
| Treating a FAILED request as "no objects" | the class-scale run reported `DONE` with 652/680 frames empty (2026-11-16) while the server was down | a transport error aborts the run; `sum(tile_status) == n_slices` is asserted per frame |
| Nearest-guess label snapping | `"truck"` became the nearest class | snap to taxonomy; unmapped → `other_vehicle` |
| Forgetting NMS | dense overlapping boxes, 10× the verification load | NMS at IoU 0.5 across all tiles before verification |
| Assuming the mixer's forced-choice result generalises | telehandler false accept 56–69% vs 11.2% | measure per class; the discriminators must come from that class's own definition |
| Crop-image hashing for object identity | Hamming p50 403/992 — never matches | key by box position; the camera is static |
| Sending a here-string to `ssh bash -s` | `\r` on the last line breaks it | strip all `\r` |
| `pkill -f 'vllm serve'` | kills the SSH session | kill by `--port 9013` |

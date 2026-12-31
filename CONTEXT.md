# Dataset: Concrete Mixer Truck Auto-Annotation

## Overview

Each dataset folder contains labeled images of one vehicle class for training an
auto-annotation model: full-resolution source images, cropped detections, and bounding
box annotations in both YOLO and XYXY formats.

**Class:** `concrete_mixer_truck` (class ID: 0) in the mixer dataset; `telehandler`
(class ID: 0) in its own folder. One class per folder — the class ID is always 0.

## Work paths

Three distinct activities share the imagery but are not the same job:

- **Crop verification** — the VLM grades one existing crop as `good` / `bad` / `uncertain`
  against a written class definition. It audits boxes someone else produced; it draws no
  boxes and trains no model.
- **Whole-frame annotation** — the VLM proposes bounding boxes for a class from a plain
  frame or a tile of one, with no detector claim in the default path.
- **Model comparison** — comparing classification models on one class's binary crop
  classifier (`good` vs `bad`). The current instance uses `excavator`; the comparison is
  kept class-agnostic so another class (or the earlier person test) can be run later.
  This path is starting; it is not a verification run and not an annotation run, though
  it may reuse the same test set.

Keep results from these paths separate: a number from one is not evidence about another.

### Datasets on disk (measured 2026-11-07)

**Location (2026-11-10):** all dataset folders now live under
`G:\Project\Insite\Auto_annotate\Datasets\` (moved by the owner from the repo root).
Scripts and `configs/classes.yaml` resolve them via `datasets_root: Datasets`.
Historical documents and committed run records still show the pre-move paths.

| | `concrete_mixer_truck_all_all_20261103_172908` | `telehandler_all_all_20261107_122637` |
|---|---|---|
| Images | 218 (155 inf + 63 dump) | 680 (453 inf + 227 dump) |
| Boxes | 419 | 1160 |
| Box status | good **140** / bad **279** | good **855** / bad **295** / **unjudged 10** |
| Crop files | 418 | 1151 |
| Crop bytes | 18.7 MB | 13.0 MB |
| Crop max side p50 / max | 349 px / 2467 px | 201 px / 1335 px |
| `classes.txt` | `concrete_mixer_truck` | `telehandler` |

Group breakdown (both datasets have the same four groups):

| source | group | mixer images | telehandler images |
|---|---|---|---|
| dump | `api/p46_c37_2026-09-07_2026-09-09` | 13 | 115 |
| dump | `grounded/clustered-data` | 21 | 87 |
| dump | `grounded/construction-site-detection` | 29 | 25 |
| inf | `cv2` | 155 | 453 |

**Boxes vs crop files:** the mixer set has 419 boxes but 418 crop files, because
`20260907_011241__3391834.jpg` exists byte-identically in `dump/api/...` and `inf/cv2`
(both `good`), so one file serves two boxes. Crop *files* in `crops/good/` are 139, while
box status `good` is 140. Count boxes from `annotations.json`, files from `crops/`.

**`unjudged`** means the label came from inference and has **not** been verified by a human.
It appears as its own crop directory (`crops/unjudged/<class>/`). The verifier may produce
an opinion on those crops, but they are **not scored** — there is no human ground truth
to score against.

**`bad`** means a human has verified the crop and decided it does **not** belong to the
class. It is not merely "a suspicious inference": it carries a human verdict.

---

## Model Architecture (TAI)

The detection pipeline architecture is recorded in the editable draw.io source
`G:\Material\Intership\reports\TAI.drawio` (diagram `Page-1`, top-level swimlane `TAI`).
Edit that file when the architecture changes; do not redraw from a screenshot.

Pipeline, left to right:

| Stage | Contents |
|-------|----------|
| Segmentation | `IMAGE` → `SEGMENTATION` → `TILE` |
| Detection layer | `yolo8-L`, `yolo11-L`, `yolo26-L`, `rtdetr-L` in parallel; `CONFIG` |
| Filter | `FILTER`; `CONFIG` |
| Classification layer | 11 class nodes (listed below) |
| Conflict resolver | `CONFIDENCE`; `CONFIG` |
| Combiner | `COMBINER CLASSBASED`; `IOU`; `CONFIG` |
| Output | `FINAL OUTPUT` |

Classification layer classes (11): `excavator`, `bobcat`, `utility_vehicle`,
`light_vehicle`, `truck`, `water_truck`, `forklift`, `scissor_lift`, `telehandler`,
`concrete_mixer_tryck`, `wheel_loader`.

Naming warning: the diagram spells the mixer class `concrete_mixer_tryck`. Dataset
folders and run records in this repo use `concrete_mixer_truck`. Treat them as the
same class unless the owner confirms otherwise, and fix the label in the diagram
if it is a typo.

Scope note: this diagram documents the **detector/ensemble side** only. It does not
show the vision-language-model second-stage branch evaluated in the Chapter 4
appendix (`A1`, `A3`–`A5`) or under `docs/verification/`. Do not treat it as a
complete system map.

---

## Verification System

**vLLM**: Inference server hosting vision-language models with OpenAI-compatible API.
_Avoid_: server, backend

**Qwen3-VL-30B-A3B-Instruct**: Primary verification model (30B params, vision + language).
_Avoid_: Qwen, VLM, verifier

**Qwen2.5-Coder-32B**: Coding assistance model (32B params, language only).
_Avoid_: coder, code model

**Verification prompt**: Input to Qwen3-VL: the crop image bytes plus the class definition
(display name, must-have, accept, reject, confusable) rendered from `configs/classes.yaml`.
By default it contains **no** detector claim, no detector confidence and no box
coordinates — those anchor the answer. A separate "claim" mode adds the detector's claim
for comparison only.
_Avoid_: query, input

**Verification result**: Output from Qwen3-VL: a three-way `verdict` (`good` / `bad` /
`uncertain`), a `lean` when deferred, a `checklist` of yes/no/unsure answers, `seen_class`,
`confidence`, `reason`.
_Avoid_: output, prediction

**Uncertain**: the model cannot decide from this crop. These are the crops a human
reviews; everything else is auto-accepted. `uncertain` is not a third class — it is a
deferral.
_Avoid_: flag, maybe

**Contaminated crops**: crops that were already used while developing or comparing the
prompt (32 of the mixer set). They must be excluded from any honest accuracy figure.
List: `docs/verification/contaminated-crops.txt`.
_Avoid_: train set, test set

**Human baseline**: Manually verified crops (existing `good`/`bad` labels) used as ground truth.
_Avoid_: ground truth, gold standard

---

## VLM Annotation (the second job)

The programme has two jobs. The **audit** job is the one above: the detector
proposes crops, the Verifier grades them. The **annotation** job is the second
one: the VLM produces the label set for a frame from the image alone, and the
detector is trained on the result.

**Annotator**: the VLM asked to produce a label set for a frame from the image
alone — no detector input, no human box, no confidence. The counterpart of the
Verifier, not a variant of it.
_Avoid_: prober, grounder, labeler

**Proposal**: one box the Annotator produced, together with the class it
claims. A proposal is an assertion, not an annotation.
_Avoid_: detection, prediction

**Claim**: the class the model asserted for a proposal. **A claim is never a
label until a human adjudicates it.** (`seen_class` is the same kind of thing
in the audit job — the model's claim, never ground truth.)
_Avoid_: label, prediction

**Candidate**: a proposal that claims the target class. The set the Verifier
sees. 4.55 candidates per frame on the 20-frame telehandler test, against 17.9
without the proposal-stage forced choice.

**Feature question**: the verification question that asks the Verifier what it
can *see* — is the chassis visible? is the boom attached to a visible vehicle?
is there one long sliding arm? what is at the tip of the arm? — instead of
asking it to choose a class name. The **verdict is computed from the answers**,
never asked for. Owner-approved 2026-11-15; it took the telehandler false
accept from 30.4% to **0.0%**. The model never has to affirm the target class.
_Avoid_: checklist, questions, feature extraction

**Tip rule**: the decision rule that turns the feature answers into a class. A
telehandler carries **forks**; a boom lift carries a **railed platform for
people**; a crane carries a **hook**. Accept when the tip is forks, a bucket, a
container or a digger bucket; reject a railed platform or a hook. The measured
separation on the 20-frame test: the 41 human-`good` boxes answered `forks` 36
times and `railed platform for people` **zero** times, while 15 of the 23
adjudicated false accepts answered `railed platform for people`.
_Avoid_: heuristic, rule of thumb

**Rescue**: promoting a proposal that claims a **different** class to the target
class, because the verification says it is one. A real telehandler the
Annotator called `other` never becomes a candidate, so without the rescue the
naming error is permanent. The rescue lifts the naming from 42/47 to 44/47 and
adds 140 accepted boxes on objects nobody has looked at — which are category C,
not negatives, and need a human.
_Avoid_: promotion, correction

> **Correction 2026-12-05 (owner): the rescue/promotion above is STRUCK.** The
> owner inspected the 40 promoted boxes: essentially none were telehandlers
> (one partial). "44/47" is struck — do not quote it. Honest no-promotion
> result: 47/47 detected, 42/47 named. Open owner decision: remove promotion
> entirely or restrict it to boxes first-named `other`. Until answered: no
> promotion. Full record: `docs/verification/site-and-context-rules.md` S12 and
> `docs/handoffs/2026-12-05-full-image-annotation-refinement.md` §5.

**Box expansion**: the pipeline step that grows every proposal box by 3% of its
own size on every side, after NMS. A box that cuts the machine is a bad
**training** box, not only a bad review picture. The prompt rule ("report the
whole machine") did not work — area ratio p50 stayed at 0.92 — because the
deficit is *uniform*, not a dropped part: the model's box sits inside the
human's and covers 89% of it. The expansion is a measured calibration, not a
constant of convenience.
_Avoid_: padding (that is the crop), margin (that is the crop)

**Adjudication**: the human's decision on a proposal — accept it, reject it, or
re-classify it. Adjudicated boxes are the ones added to the dataset, and they
are usually boxes the detector missed.
_Avoid_: review, grading, labelling

**Reference set**: the human-verified boxes a run is scored against — the
`good` boxes (must be found) **and** the `bad` boxes (must not be accepted).
Both are human-verified. A `bad` box says what is *not* the class; it never
says what the object actually is, because the dataset has no `bad_type` field.
_Avoid_: ground truth (banned above), answer set

**Frame-complete**: a frame in which a human has drawn a box on *every* instance
of the class, not merely graded the boxes that already existed. The datasets are
**not** frame-complete: the human graded crops, and nobody scanned each frame
for objects that were never boxed. This is why "not in the reference" splits
three ways —

- **human drew it, `good`** → a real positive
- **human drew it, `bad`** → a real negative
- **nobody looked there** → **unknown, not a negative**

Only the third kind can be scored by a human looking at it; it is never evidence
against the model. The reference set itself is **hybrid**: some boxes are
hand-drawn, some are model proposals a human graded.

**Detection** vs **naming**: two separate failures that a single "recall"
number hides. The annotator can put a box on every object (detection) and still
call it the wrong class (naming). Measured on the telehandler class: **47/47**
boxed, **40/47** named correctly. Always report the two separately.

**Discriminator**: the one-line text saying how a class differs from its
confusables. Model-facing text. Drafted by an agent, approved by the owner,
hash-locked with the run. The mixer measurement showed the model *parrots
discriminator text back*, so a discriminator that is vague ("a thing with a
long arm") buys a wrong answer, not a right one.

**Boom rule**: a boom, arm or jib is a machine only when it is attached to a
visible vehicle. A pole, a mast, or an arm crossing the frame with no chassis
under it is not a machine and must not be reported — as any class, not just the
telehandler. Owner rule, 2026-11-15. It was already in the telehandler's
approved definition ("forks plus a boom tip with no chassis visible is not
enough to accept"); the Annotator prompt did not carry it, and it was the
single largest source of wrong proposals.

**Person (class)**: a visible human counted when the image shows an identifiable
human feature — a head, a clearly visible helmet, a hand, or a leg. A high-vis
vest alone is not enough: it may be a jacket. Partial figures count; a clearly
visible helmet alone counts. The class is deliberately permissive because the
classifier and human review downstream remove false accepts.
_Avoid_: worker, human figure, PPE

**Site context**: the spatial regularities of a site image — apparent object size
follows camera distance (a full person near the camera is large, far away small),
and people tend to appear in small groups, so one person raises the expectation
of others nearby. Held for later use; it is not part of the current bars.
Registry of all such rules (groups/vicinity, ground-vs-floor, pump-at-mixer-rear,
sky-tile exclusion, work-area identification, temporal dedupe): see
`docs/verification/site-and-context-rules.md` (S1–S15, with statuses).
_Avoid_: proximity prior, coordinate awareness

## Directory Structure

Inside `Datasets/` (repo root), each dataset folder looks like:

```
concrete_mixer_truck_all_all_20261103_172908/
├── annotations.json          # Master annotation file (all boxes in one place)
├── classes.txt               # Class names (line 0 = concrete_mixer_truck)
├── images/                   # Full-resolution source images
│   ├── inf/                  # Images from "inf" source (155 images)
│   │   └── cv2/              # Grouped under "cv2"
│   └── dump/                 # Images from "dump" source (63 images)
│       └── api/              # Grouped by API batch (e.g., p46_c37_2026-09-07_2026-09-09)
├── labels/                   # YOLO-format label files (one per image)
│   ├── inf/                  # Mirrors images/inf structure
│   │   └── cv2/
│   └── dump/                 # Mirrors images/dump structure
│       └── api/
└── crops/                    # Cropped detections
    ├── good/                 # Verified correct detections (139 files, mixer)
    │   └── concrete_mixer_truck/
    ├── bad/                  # Incorrect / false positive detections (279 files)
    │   └── concrete_mixer_truck/
    └── unjudged/             # Not yet reviewed (absent in the mixer export,
        └── telehandler/      #   present with 10 files in the telehandler export)
```

---

## File Formats

### `annotations.json`

Master JSON array where each entry represents one image:

```json
{
  "image": "images/dump/api/p46_c37_2026-09-07_2026-09-09/20260907_010840__3391786.jpg",
  "source": "dump",              // "inf" or "dump"
  "group": "api/p46_c37_2026-09-07_2026-09-09",
  "width": 15224,
  "height": 5583,
  "boxes": [
    {
      "key": "dump|api/p46_c37_2026-09-07_2026-09-09|concrete_mixer_truck|20260907_010840__3391786.jpg|1288.00,3261.00,2450.00,3826.00#0",
      "class": "concrete_mixer_truck",
      "label": "Concrete Mixer Truck",
      "status": "good",           // "good" | "bad" | "unjudged"
      "drawn": true,              // manually drawn vs model-predicted
      "box_xyxy": [1288.0, 3261.0, 2450.0, 3826.0],  // [x_min, y_min, x_max, y_max]
      "box_yolo": [0.122767, 0.634695, 0.076327, 0.1012],  // [x_center, y_center, w, h] (normalized)
      "score": null               // confidence score (null for manual, float for model)
    }
  ]
}
```

**Key fields:**
- `status`: `"good"` = human-verified as belonging to the class,
  `"bad"` = human-verified as **not** belonging to the class,
  `"unjudged"` = inference-produced label **not yet verified by a human**
- `drawn`: `true` = manually annotated, `false` = model prediction
- `score`: model confidence (0-1), `null` for manual annotations
- `box_xyxy`: absolute pixel coordinates
- `box_yolo`: normalized YOLO format (0-1)

The schema has **no field for what a `bad` crop actually is** (pump truck, person,
crane…). Any "confused with X" statistic therefore comes from the model's own
`seen_class`, not from the labels, until a `bad_type` field is added.

### `labels/*.txt` (YOLO format)

One label file per image, matching the image filename:

```
0 0.122767 0.634695 0.076327 0.101200
```

Format: `<class_id> <x_center> <y_center> <width> <height>` (all normalized 0-1)

### `classes.txt`

Single line mapping class IDs to names:
```
concrete_mixer_truck
```

### Crop filenames

Crops are named with timestamp and detection index:
- `2025-12-11T02-08-53Z_1641431__0.jpg` = first detection from that timestamp
- `2025-12-11T02-13-53Z_1641461__1.jpg` = second detection from that timestamp

---

## Data Sources

### `inf` source (155 images)
- Images from continuous monitoring/infrastructure cameras
- Grouped under `cv2`
- Lower resolution (e.g., 7571×2619)
- Mix of manual and model-predicted annotations

### `dump` source (63 images)
- Images from dump truck API batches
- Grouped by API batch ID (e.g., `p46_c37_2026-09-07_2026-09-09`)
- Higher resolution (e.g., 15224×5583)
- Primarily manual annotations

---

## Annotation Workflow

1. **Full images** stored in `images/<source>/<group>/`
2. **Model predictions** generate bounding boxes with confidence scores
3. **Human verification** marks boxes as `good`, `bad`, or leaves them `unjudged`
4. **Crops** are extracted for review:
   - `crops/good/` = verified correct detections (use for training)
   - `crops/bad/` = false positives (use for negative mining)
   - `crops/unjudged/` = no decision yet
5. **Labels** exported in YOLO format for training
6. **Qwen3-VL audit** (not training): every crop gets `good` / `bad` / `uncertain`. Humans
   review only the `uncertain` queue; the rest enter the dataset automatically. See
   `docs/verification/PHASE-0-PLAN.md`.

---

## Training Implications

**Positive samples:**
- Use `crops/good/` for fine-tuning
- Use boxes with `status: "good"` and `drawn: true` as ground truth

**Negative mining:**
- Use `crops/bad/` to reduce false positives
- Use boxes with `status: "bad"` as hard negatives

**Model verification:**
- Compare model predictions (`drawn: false`) against manual annotations (`drawn: true`)
- Filter by `score` threshold to tune precision/recall

**Why the verifier's false accepts matter here:** a crop the verifier calls `good` but
which is really `bad` lands in the positive set and teaches the detector a wrong object.
A crop it calls `bad` only gets discarded. So the verifier is tuned for `good` precision,
not for overall agreement.
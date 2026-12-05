# Deep Research: Observed baseline — the current per-class binary classifier

> Observed 2026-11-24 by read-only SSH inspection of `megabeast` (`192.168.55.23`),
> authenticating as `muja` with the existing SSH key. `muja` is in group `miraz`,
> so `/home/miraz/ai-research` is group-readable. Three batched, read-only commands
> were used (no writes, no service changes, no training runs). Password fields were
> filtered from all output. Nothing here is inferred from a model card.
>
> This is **pass 3**. Pass 1 (`DEEP_RESEARCH_backbone-benchmark-metrics.md`) settles
> how to measure; pass 2 (`DEEP_RESEARCH_classifier-design-and-comparison-strategy.md`)
> settles how to build and compare. This file records **what actually exists today**,
> so neither of those documents has to guess at the baseline.

---

## TL;DR — what the baseline actually is

| Item | Observed value |
|---|---|
| Backbone | **torchvision `resnet18`**, `weights="DEFAULT"` (ImageNet), *not* ResNet-50 |
| Head | **one linear layer**: `model.fc = nn.Linear(512, 2)` |
| Framework | `getattr(torchvision.models, backbone)` — **torchvision only**, no timm/HF path |
| Loss | `CrossEntropyLoss(weight=...)` with inverse-frequency weights normalised to sum 2 |
| Optimizer | `AdamW(lr=1e-4)`; defaults `epochs=8`, `batch_size=64` |
| Selection | best **validation accuracy** (or clfmix `select_score`), not PR-AUC/F1 |
| Input | 224 px letterbox square, ImageNet mean/std, crop pad 0.15 |
| Negatives | structured "mixed" set (look-alikes / other classes / background / fragments), else 1.5× random other-class boxes |
| Checkpoint | `models/classifiers/<focus>/run_NNN/<focus>_clf.pt`, whole-module pickle (`arch: full`) |

The owner's benchmark brief says "Baseline: current ResNet". The observed current
classifier is **ResNet-18 with a single 512→2 FC layer**, so the benchmark's baseline
row and every paired delta must be labelled accordingly.

---

## 1. Model construction — `training/train_classifier.py`

- `train_classifier(..., backbone: str = "resnet18", epochs: int = 8, lr: float = 1e-4,
  batch_size: int = 64, ...)` (lines ~17–26).
- Builder (lines ~118–127):
  - Existing checkpoint for the class is loaded first. `init_from` overrides it.
  - `_same_arch(prev, backbone, models)` (lines 294–305) checks parameter names and
    shapes against a fresh torchvision model. **Code comment:** "`backbone` was
    ignored whenever a run existed, so asking a resnet18 class for resnet50 quietly
    trained resnet18 again." A different backbone now starts fresh from ImageNet.
  - If no compatible model: `builder = getattr(models, backbone)`;
    `model = builder(weights="DEFAULT")`; `model.to(device)`.
- `_replace_head` (lines 308–318): `model.fc = nn.Linear(model.fc.in_features, 2)`;
  for `classifier` attributes it replaces only the final layer, or `Sequential[-1]`.
  **Exactly one head layer.** There is no MLP-head option in the current code.
- Class folders are `datasets.ImageFolder` over `.../{train,val}/{positive,negative}`;
  alphabetical order means `negative -> 0`, `positive -> 1`, matching `positive_index: 1`.

**Consequence for the benchmark:** to test the listed ~40 backbones (including
DINOv2/v3, CLIP, SigLIP2 and LP mode), the trainer must gain a timm/HF builder and
a frozen-feature path. Passing `--clf-backbone <name>` to the *current* trainer only
resolves names that exist on `torchvision.models`, and any class with an existing
run resumes instead of starting fresh.

## 2. Loss, class weighting and checkpoint selection

- Class weights (lines ~137–142): `weights = [1/count_neg, 1/count_pos]`, normalised
  to sum 2; `nn.CrossEntropyLoss(weight=weights)`. So **weighted loss already exists**.
- Optimizer: `torch.optim.AdamW(model.parameters(), lr=lr)`.
- Per epoch, validation is computed and the model is saved whenever `sel >= best_sel`
  (lines ~170–185). `sel` is plain accuracy, except for "mixed" sets where
  `clfmix.select_score` is `0.5 × positive accuracy + 0.5 × worst negative kind's
  accuracy`. **No PR-AUC, F1, precision/recall, confusion matrix or calibration is
  recorded by the trainer** — only `best_val_acc` in `run.json`.
- `run.json` per run records: class, run id, started/finished/seconds, epochs,
  backbone, lr, batch_size, `resumed_from`, train/val counts, `best_val_acc`,
  selection, `data_root`, `mix`, `val_kinds`. Useful as baseline metadata.

## 3. Preprocessing and augmentation

- `pipeline.classification`: `crop_pad_frac: 0.15`, `input_size: 224`,
  `shared_preprocess: true`, `keep_aspect_ratio: true`, `confirm_threshold: 0.5`.
- Train transform: `_LetterboxSquare(size)` → augmentation → `ToTensor()` →
  `Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])`; val transform is
  letterbox + ToTensor + Normalize (no augmentation). Code comment: letterbox is
  used so training matches inference, rather than squashing with `Resize((size,size))`.
- `training.classifier_aug` defaults (config.yaml lines 247–261): brightness /
  contrast / saturation 0.45, hue 0.10, `hflip 0.5`, `rotation_deg 6.0` (comment:
  "camera is FIXED so keep tiny (<=8)"), `blur_p 0.35` with sigma `[0.1, 2.5]`,
  `sharpness_p 0.30`, `sharpness_factor 2.0`. No vertical flip.
- Inference batches up to `max_clf_batch: 64` crops with shared preprocessing.

## 4. Dataset construction and split — `ingest.py`, `build_dataset.py`, `clfmix.py`

- `build_focus_classifier_dataset(..., max_pos=6000, neg_per_pos=1.5,
  val_frac=0.15, ...)` (ingest.py ~1010). Seed 1337 from config.
- **Plain path:** positives = focus boxes; negatives = other classes' boxes plus
  bad dump labels; `neg_per_pos=1.5`. Crops are grouped by source image, then
  `val_cut = int(len(boxes) * val_frac)` is applied **by image order** — i.e. the
  plain path's val split is image-grouped (comment: "keeps the val split image-grouped").
- **`build_dataset.place()` (lines ~156–166) is different:** it `rng.shuffle(crops)`
  at *crop* level and takes the first `n_val` — no source-image or site grouping.
- **`clfmix.split_of(img, val_frac)` (line 254):** `"val" if (hash(img) % 10000)
  < val_frac*10000 else "train"` — image-keyed, but still random with respect to
  site/camera.
- **Mixed negatives** (config.yaml 263+ and clfmix.py): `max(min_negatives,
  neg_per_pos × positives)` split into look-alikes chosen by the *current classifier's
  highest scores*, every other class sqrt-balanced, background boxes bad in ≥2 class
  trees, and partial/oversize fragments; plus jittered positives (IoU 0.6–0.9).
  `min_kind_val` gates per-kind validation.

**Benchmark implication:** three dataset builders with three different split policies
are live. The split must be frozen once (grouped by site/camera, per the owner's brief
and pass 1) and applied identically to every backbone. The "look-alikes chosen by the
current classifier" rule makes the negative set model-dependent — it must be frozen
from one fixed classifier if it is used at all, or it must be replaced with a
model-independent rule.

## 5. Documented leakage failure (why the grouped split matters)

From `~/ai-research/docs/02-train-focus.md` §"Two numbers that are not what they look like":
- val split is per source image, but cameras are fixed and consecutive frames are
  near-duplicates, so a val frame is likely a near-duplicate of a training frame;
- measured against human review: **88% recall on `raw_images` but 40% on `api_images`**
  while val mAP50 ≈ 0.99;
- a `reference_width` mismatch between training and inference slicing accounted for
  ~1125 missed excavators in one pool.

This is first-party evidence that random/frame-level splits overstate performance on
this data. It directly supports the owner's "split by site/camera, not random" rule.

## 6. Operational facts

- `train-focus` runs one detector per GPU concurrently plus the classifier on a
  separate card (`CLF_GPU: 5` default in the driver's env table); `NCCL_P2P_DISABLE=1`
  is required on this box (no NVLink), or all_reduce deadlocks. **GPUs 0 and 5 belong
  to `miraz` — never touch them** (docs/verification/RUNBOOK.md). No remote operation
  was performed during this inspection.
- Classifiers do not chain: runs are `run_001`, `run_002`, … per class; the active run
  is `CLASSIFIER_INFERENCE_RUN`. Detectors have a chain; classifiers do not.
- `models.yaml` registers ~22 classifier entries with `num_classes: 2`,
  `positive_index: 1`, `arch: full`; `enabled` varies by class. Both
  `concrete_mixer_truck_clf` and `telehandler_clf` are enabled.
- `docs/02-train-focus.md` also warns that ranking detector checkpoints by mAP50
  alone is misleading (saturates near 1.0); the codebase ranks by a fitness score.

---

## Open questions this file does NOT settle

These are decisions for `/grill-with-docs`, not facts to assert:

1. Which class(es) the benchmark runs on (mixer, telehandler, or both), given the
   app's reviewed counts (76 / 273 labels) differ from the on-disk crop counts
   (418 / 1151).
2. Whether to extend the existing trainer or write a separate benchmark harness.
3. Whether to reuse the current structured/mixed negatives (model-dependent) or a
   frozen model-independent negative set.
4. Whether the 1-layer head is frozen as the baseline protocol or searched as a
   variable (pass 2 has the evidence for both).

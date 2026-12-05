# Deep Research: Classifier design and comparison strategy for the ~40-backbone binary benchmark

> Generated 2026-11-24 | Depth: deep | Primary sources only: original papers (arXiv / JMLR / journals), official first-party docs and source (timm, Hugging Face transformers, PyTorch, scikit-learn, statsmodels), official model cards, plus the live `vehicledet` app at `http://192.168.55.23:8090` | Sources: 26
>
> All web sources accessed 2026-11-24. This is **pass 2**. Pass 1,
> `DEEP_RESEARCH_backbone-benchmark-metrics.md`, settles **how to measure** (AP estimator, prevalence,
> grouped split, 3-seed limits, latency/VRAM protocol, LP/FT labelling). This document settles
> **how to build the classifier** and **how to run the comparison**. It does not implement anything.

**Scope:** binary classification of construction-vehicle crops (`good` vs `bad`; `unjudged` has no human
ground truth and is never scored). Per dataset folder the class ID is 0. On disk:
`concrete_mixer_truck` 218 images / 419 boxes / 140 good / 279 bad / 418 crop files; `telehandler`
680 images / 1160 boxes / 855 good / 295 bad / 10 unjudged / 1151 crop files; four site/camera groups
in each (`dump/api`, `dump/grounded/clustered-data`, `dump/grounded/construction-site-detection`,
`inf/cv2`) [CONTEXT.md]. This is a **small, imbalanced, grouped** problem. Per `CONTEXT.md`, the
"model comparison" work path is starting and is **not** crop verification and **not** whole-frame
annotation; numbers from those paths are not evidence here.

---

## TL;DR

1. **Default head = one layer.** The official DINOv3 small-dataset LP protocol is scikit-learn
   `LogisticRegression` (L-BFGS) on the class token — i.e. a single linear layer [3]; CLIP's linear
   probe is an L2-regularised logistic regression fitted on penultimate features with the L2 strength
   chosen on validation [5]; timm's documented way to get features is `forward_features()` /
   `reset_classifier(0)`, then a head [7]; PyTorch expresses the head as `nn.Linear` (or an
   `nn.Sequential` stack if you deliberately want more layers) [9][10]. Steiner et al. explicitly
   **dropped the hidden layer** in the ViT head because extra layers did not improve accuracy and
   often caused optimisation instabilities [1]. DINOv2's own LP grid does test 1 vs 4 output layers
   and CLS vs CLS+average-patch, but it *selects on validation* — that is a search, not a prescription
   that 4 is better [2].
2. **Token/pooling choice is model-specific, not universal.** DINOv3's card lists k-NN, logistic
   regression on the class token, and a linear layer on class+mean-patched tokens as valid direct
   uses [4]; SigLIP 2 pools with a MAP (attention-pooling) head instead of a CLS token [6]; CLIP uses
   penultimate features [5]. A ViT prompt-tuning ablation found CLS vs image-average pooling
   essentially tied, but pooling *prompt* tokens cost up to 8 accuracy points [14]. Freeze this choice
   on grouped validation and record it in the row label.
3. **At 140–855 positives per class, transfer beats from-scratch, and parameter-efficient adaptation
   is competitive with full fine-tuning in the low-data regime — but the vision evidence is narrower
   than it sounds.** Steiner et al. find transfer from a pretrained model is both cheaper and better
   than from-scratch training on a ~3k-image dataset [1]; He et al. show from-scratch training can
   converge with enough iterations and normalisation changes, not with a short fine-tuning schedule
   [15]. VPT (vision) reports that methods with fewer trainable parameters dominate full FT at low
   data, with the trend reversing for Linear/Adapter as data grows [14]. LoRA [12] and BitFit [13] are
   **NLP-only** primary papers; their low-data claims are MNLI/SQuAD, not construction crops. Treat
   PEFT-for-our-task as a hypothesis to measure, not an established result.
4. **Do not run all ~40 backbones at full fine-tune cost.** DINOv2 notes the LP grid is cheap because
   backbone inference is done once and reused for all heads [2]; Steiner et al. find that selecting
   one pretrained model by upstream validation is generally cost-effective, with extra compute
   sometimes buying a little more [1]. At the same time, Wightman et al. show the *same* ResNet-50
   moves from the literature's 75.2–79.5% to 80.4% with a better recipe, and state explicitly that a
   shared training procedure is not sufficient to compare architectures fairly [16]. That is the
   "best result per model vs fair comparison" tension: give evidence for both, freeze the primary
   recipe, and label any family-tuned recipe as a different experiment — **do not decide the trade-off
   in this document**; it is a grilling decision for the owner.
5. **Ranking ~40 candidates inflates false-winner risk.** Holm's step-down method and Bonferroni are
   the standard family-wise corrections [21][22]; Demšar and Cawley & Talbot supply the ML-specific
   multiple-comparison and selection-bias arguments [23][24]. With 3 seeds the metrics doc already
   shows no significance claim is reachable, so the practical defence is pre-registration plus a
   single pre-declared primary comparison, with everything else exploratory.

---

## 0. What was verified from `http://192.168.55.23:8090` (and what was not)

**Verification method and provenance.** The owner pointed this app out as holding "the required
data". I fetched the static HTML and read-only JSON endpoints on 2026-11-24 under a distinct
identity header (`X-Annotator: research-readonly`), using **GET requests only**, so no annotation,
review, flag or training state was changed. Point-in-time snapshots were saved outside the repo at
`C:\Users\Hasan\AppData\Local\Temp\opencode\vehicledet-{index.html,classes.json,models.json,status.json,inventory.json}`.
This follows the project's task-observer observation 33 ("read-only access to a live system changes
what a report can claim"): distinct identity, snapshot, provenance. Counts below are a 2026-11-24
snapshot of a **live** system and will drift.

**The counts are not in the static HTML.** The served page contains the section headings
("Status", "Training rounds", "Classifiers train one on its own", "Training data", "Uncertainty
queue", "Run classifier on every box") with `…` placeholders; the values are fetched client-side.
I report only what the JSON endpoints returned.

Verified endpoints (all `http://192.168.55.23:8090`):

| Endpoint | Result verified 2026-11-24 | Use here |
|---|---|---|
| `/` , `/status`, `/data`, `/classes`, `/models`, `/tools`, `/progress/`, `/pipeline/`, `/combined/` | All return the same SPA HTML; feature list and page text confirm the nav routes and the section names quoted above [25] | UI/feature inventory |
| `/api/classes` | 22 classes, numbers 1–22; **14 enabled** (1 excavator … 14 dump_truck); 8 disabled (15 mobile_crane, 16 motor_grader, 17 backhoe_loader, 18 road_roller, 19 skid_steer_loader, 20 crawler_crane, 21 concrete_pump_truck, 22 boomlift) [25] | Class names/IDs |
| `/api/whoami` | Per-class generations with `n`, `judged`, `done`, `dump`, `version` (e.g. `concrete_mixer_truck` generations `cv2` n=500 judged=294 done=500; `dump:api/...` n=13 judged=0 done=0; `dump/grounded/clustered-data` n=21; `dump/grounded/construction-site-detection` n=29) [25] | Generation inventory |
| `/api/inventory` (+ `?fresh=1`) | Per-class training-data selection and `choices.reviewed` / `choices.checked` counts; detector build summary (`frames_per_class`: mixer 93, telehandler 632) [25] | Training-data counts |
| `/api/status` | `classifiers` map keyed by 12 class IDs with `run` and `age_s` (e.g. `concrete_mixer_truck`→`run_002`, `telehandler`→`run_002`); `rounds` list of detector training runs (e.g. `combined_v3`, `excavator_v4`), `people`, `jobs`, `live` [25] | "one classifier per class", training rounds |
| `/api/models` | Assist-model state (SAM catalogue, GPU list: 6× NVIDIA RTX 4000 Ada, 20475 MiB each); no classifier architecture fields [25] | Hardware context only |
| `/api/state` | 401 without `X-Annotator`; with the header it replies `{"error":"open a generation first"}` — not a source of counts without opening/changing a generation, which I did not do [25] | Explicitly not used |

Per-class training-data counts from `/api/inventory` (raw fields, 2026-11-24 snapshot) [25]:

| class | `train_on` | selection flags | `choices.reviewed` (frames / images / labels) | `choices.checked` (frames / images / labels) | `review.boxes` | `built_frames` |
|---|---|---|---|---|---|---|
| `concrete_mixer_truck` | `reviewed` | checked=false, missing=true, validated=true | 45 / 51 / 76 | 35 / 51 / 76 | 294 | 93 |
| `telehandler` | `reviewed` | checked=false, missing=true, validated=true | 417 / 226 / 273 | 175 / 216 / 263 | 886 | 632 |

The page text defines the two choices as: *"Reviewed data is every training label, plus every frame
finished in the annotate view. Checked data only is what someone has also ticked in Check"*; a click
saves `vehicles.yaml` [25]. **Do not equate these with the on-disk crop counts in `CONTEXT.md`
(140 good / 279 bad; 855 good / 295 bad / 10 unjudged).** They are different views of the data at
different times and with different definitions; mixing them would be a metric-definition error of
the kind flagged in task-observer observation 34.

The app's "classifiers" are per-class assist/hint models tied to training runs (`run_002` etc.); they
are **not** the benchmark being designed here. The app confirms the workflow exists (classifiers
train one on its own; run classifier on every box; uncertainty queue ordered by near-0.5 score or
class margin) but publishes **no classifier architecture, head depth, layer count or evaluation
metric** through the inspected endpoints [25]. Any claim about what those classifiers contain would
be a guess.

---

## 1. (a) Head design: layers, pooling, and where the head sits

### 1.1 What the first-party sources actually prescribe

| Source | Prescribed evaluation head / pooling | Exact detail worth copying | Caveat for us |
|---|---|---|---|
| DINOv2 [2] | Frozen backbone + simple classifier; LP grid over **learning rate**, **1 or 4 output layers**, **class token vs class+average-patch**; SGD, 12,500 iterations, random-resized crop; best validation accuracy reported | "We train our linear layer with SGD for 12500 iterations… grid search… report the highest accuracy value obtained on the validation set… not expensive, because at each iteration we perform inference on the backbone only once, then feed the output to all linear classifiers" | The grid is a validation search. Reporting the winning head without saying it was searched repeats pass-1's tuned-set problem (metrics doc §3). Published numbers are ImageNet-style accuracy, not AP on imbalanced crops. |
| DINOv3 [3] | Large datasets: linear layer on **final CLS features after layer norm**, SGD 10 epochs, batch 1024, LR grid, weight decay {0, 1e-5}, best on ImageNet val. Small/fine-grained datasets: "lighter weight evaluation using scikit-learn's **LogisticRegression** implementation with the **L-BFGS** solver" | Direct primary evidence that Meta's own small-dataset LP is a **single linear layer**, not an MLP | ImageNet protocol uses 1024 patch tokens and RRC; our crops are small and grouped. Copy the *head shape*, not the numbers. |
| DINOv3 card [4] | k-NN on class token; **logistic regression on class token**; **linear layer on class token + average of patch tokens**; fine-tuning "recommended to keep this option as a last resort" | Also: "Fine-tuning is expected to increase the biases in the features produced by the model as they will be tuned to the fine-tuning labels" | Card explicitly defers protocols to the paper; its table is IN-ReaL/IN-R/ObjectNet etc., not transferable expected results. |
| CLIP [5] | Zero-shot = multinomial logistic regression with L2-normalised inputs and weights, no bias, temperature scaling. Linear probe = features from **penultimate layer** (before projection to embedding space), scikit-learn **L-BFGS logistic regression**, max 1000 iterations; L2 λ swept 1e-6…1e6 on validation, then val folded back into training for the final fit | Paper notes fine-tuning generally beats linear classification and explains why they choose LP anyway (masking pretraining failures); zero-shot matches a 4-shot logistic probe on the same features | Prompt wording and label taxonomy materially change zero-shot scores. Calibration caveat is in metrics doc §7. |
| SigLIP 2 [6] | Vision and text representations pooled with a **MAP head (attention pooling)**, not CLS; dense probing uses a linear layer (or DPT decoder) on frozen features | "where the original method concatenates the CLS token to each of the patch feature vectors, we concatenate the output embedding of the MAP head instead, as we use a MAP head instead of a CLS token" | Fix one variant (FixRes vs NaFlex) for the whole benchmark; NaFlex changes resolution handling. |
| timm [7] | `model.forward_features(x)` = penultimate features "up to and including the final normalization layer… but does not include pooling / class token selection and final post-pooling layers"; `forward_head(x)` chains them; `reset_classifier(0)` / `create_model(..., num_classes=0)` removes the classifier; `forward_intermediates()` + `prune_intermediate_layers()` for intermediate tokens | This is the clean, uniform way to attach the *same* head family across ResNet/ConvNeXt/ViT/Swin backbones | Pooled vs unpooled is model-dependent; record which you used. |
| HF transformers DINOv2 [8] | `Dinov2Model` returns `last_hidden_state` = `(batch, 1+patches, hidden)`; `pooler_output` = first token (CLS); `Dinov2ForImageClassification` = "a linear layer on top of the final hidden state of the [CLS] token" | The docs also ship `facebook/dinov2-*-imagenet1k-1-layer` checkpoints — a named 1-layer head variant | HF card is HF-authored; do not quote its numbers as model-card results (metrics doc §7). |
| Steiner et al. [1] | ViT head: original has MLP with hidden layer; they **drop it**: "as empirically it does not lead to more accurate models and often results in optimization instabilities" | Fine-tuning uses SGD+momentum, LR sweep, batch 512, grad clipping, cosine schedule, 224 and 384 px; hyperparameters chosen on validation, test reported once | Study is ImageNet/VTAB multiclass, not our binary task. |
| VPT [14] | Baselines include Linear (linear head), Partial-k (last k backbone layers trainable), Mlp-k (k-layer MLP head), Bias, Adapter. Head input for ViT = final CLS; Swin = global pooled features | Mlp-3 was generally **not** better than Linear (VTAB-1k: Natural 79.80 vs 79.32; Specialized 67.80 vs 68.93; Structured 72.83 vs 77.16). Final-output ablation: CLS vs image-average pooling "essentially the same" (82.4 vs 82.3 on VTAB-Specialized); pooling prompt tokens drops up to 8 points | VTAB/FGVC, balanced, ImageNet-21k pretrained. Direction only. |
| PyTorch [9][10] | `nn.Linear(in, out)` applies the affine map `y = xAᵀ + b`; `nn.Sequential` chains modules and treats the stack as one module | Binary head = `nn.Linear(d, 1)` (logit) + `BCEWithLogitsLoss(pos_weight=...)`; a 2-layer head = `nn.Sequential(nn.Linear(d,h), nonlinearity, nn.Linear(h,1))` | PyTorch documents the primitives, not a task-specific design; the choice remains empirical. |

### 1.2 Synthesis: what to build

- **LP head:** one linear/logistic layer on frozen features. For CNN backbones, pooled features from
  timm `forward_features()`/`reset_classifier(0)` [7]; for ViT, CLS after final norm [3][8], or
  CLS+mean-patch as the second documented DINOv2/v3 option [2][4]; for SigLIP 2, the MAP-pooled
  embedding [6]. Binary output = one logit; use `class_weight='balanced'` in scikit-learn [11] or
  `BCEWithLogitsLoss(pos_weight=...)` in PyTorch [26] (metrics doc [21]) because imbalance does **not**
  disappear in a linear probe.
- **FT head:** keep one layer. Steiner et al.'s head-ablation result [1] and VPT's Mlp-3 results [14]
  are the two independent primary signals that extra head layers are not a reliable win. A 2-layer
  MLP is a legitimate *pre-registered ablation*, especially if a backbone's native head is an MLP,
  but it must be labelled as a different recipe.
- **When extra layers help:** the primary evidence is for *dense* tasks (DINOv2's `lin. 4` concatenates
  tokens from 4 transformer layers for depth estimation, and DINOv3 uses a small attentive probe for
  video) [2][3][4]. That is not evidence for global crop classification. The DINOv2 LP grid's 4-layer
  option exists but the paper does not claim it wins universally [2].
- **Where the head sits:** after the backbone's final normalisation and pooling, before any
  temperature/threshold. For DINOv3 explicitly "final features of the CLS token (after the layer
  norm)" [3]; timm's `forward_features` deliberately stops before pooling/head [7]. Temperature is a
  *calibration parameter fitted on grouped validation*, not a head layer (metrics doc §2.4, §3).

---

## 2. (b) Regime choice at ~140–855 positives per class

| Regime | What it is | Primary evidence | Fit to this scale / imbalance | Evidence strength |
|---|---|---|---|---|
| **Frozen LP, 1-layer logistic** | Freeze backbone; fit logistic head on pooled/CLS features | DINOv3 small-dataset LP = sklearn L-BFGS logistic [3]; CLIP LP = L2 logistic with validation-tuned λ on penultimate features [5]; VPT "Linear" baseline [14] | **Best first experiment.** Cheap: features computed once and reused across heads [2]. Must add class weighting and validation-fixed threshold (metrics doc §3). | Strong for head shape; **thin** for imbalanced construction crops. |
| **Frozen LP + class weighting / balanced sampler** | Same, but `class_weight='balanced'` [11] or `pos_weight` (metrics doc [21]) | Official library docs define the mechanism [11]; no primary paper in this set reports imbalanced-binary LP on our domain | Necessary adaptation, not a new regime; treat weighting value as a validation-frozen choice | Mechanism strong; effect size unknown. |
| **Full fine-tune, 1-layer head** | Update backbone + head | DINOv2: FT improves ImageNet top-1 by >2 pts over its LP, "finetuning is optional" [2]; DINOv3: FT is a "last resort" and may increase feature bias [4]; Steiner: transfer (incl. FT) beats scratch [1]; VPT: Full wins in some high-data settings [14] | Run only on the screened shortlist. Expect different calibration/variance; label rows `FT` (metrics doc §7). | Moderate for vision generally; thin at our exact size. |
| **PEFT: LoRA** | Low-rank ΔW on frozen weights; mergeable with no inference latency | LoRA paper: rank r≪d, W+BA, merges at deploy, ~10,000× fewer trainable params and 3× less VRAM on GPT-3; low-data MNLI-100 result [12] | Attractive for VRAM, but **the paper has no vision/image-classification experiments**. Vision extrapolation is unproven. | **Thin** for our task. |
| **PEFT: adapters / VPT / bias / last-k** | Small trainable modules or subset of backbone | VPT (vision, ViT/Swin): VPT-deep beats Full on 20/24 tasks with <1% params; low-data methods with fewer trainable params dominate Full, trend reverses for Linear/Adapter with more data; Bias and Partial-k are weaker than VPT but often beat LP [14]. BitFit: bias-only competitive in small-to-medium data — BERT/RoBERTa only [13] | Vision evidence exists (VPT), but datasets are VTAB-1k/FGVC, not grouped imbalanced crops. Include as one PEFT row, not as a conclusion. | Moderate (VPT), **thin** (BitFit→vision). |
| **From-scratch small CNN** | Train a compact CNN from random init | Steiner: on a ~3k-image dataset, no amount of from-scratch training reached transferred accuracy; transfer was simultaneously cheaper and better [1]; He et al.: scratch detectors can catch up with long schedules, GN/SyncBN, and careful hyperparameters, even at 10% COCO [15] | **Not the main path.** At 140–855 positives this is contrary to the strongest available evidence. Keep as a single low-priority control only. | Strong against, from two independent primary sources. |

**Recommendation (evidence-conditional):** start with frozen 1-layer LP for every candidate that can
produce features (timm `forward_features`, HF backbone outputs), then full FT or a single PEFT variant
on a shortlist. This is a budget allocation, not a claim that LP will win. DINOv3's own guidance is
that frozen features are the intended operating point [3][4]; CLIP's card warns LP can *underestimate*
CLIP performance (metrics doc §7), so an LP shortlist must not silently discard a CLIP-family model
without a labelled secondary check.

**Imbalance-specific caution:** every head protocol in [2]–[6], [14] was validated on roughly balanced
multiclass ImageNet/VTAB-style data. The class ratio here is roughly 1:2 (mixer) to 3:1 the other way
(telehandler) — moderate by PR-AUC standards but with only four groups. Use the same `pos_weight` /
`class_weight` rule for every backbone and freeze it on grouped validation (metrics doc §3). Do not
import published accuracy numbers as expected AP.

---

## 3. (c) If a custom classifier is built instead of a pretrained backbone

Primary literature on the *ingredients*, not a recipe for this dataset:

- **Residual connections.** He et al. reformulate layers as residual functions, showing deeper nets
  become easier to optimise and gain accuracy from depth (152-layer ResNet on ImageNet) [17]. This is
  evidence for *how* to build a deep CNN, not for using 152 layers on 140 positives.
- **Depth vs width.** Zagoruyko & Komodakis report diminishing feature reuse in very deep residual
  nets and show a 16-layer **wide** ResNet outperforming much deeper thin ones [18]. If a custom CNN
  is built, width with modest depth has better primary support than adding layers.
- **Regularisation.** Dropout prevents unit co-adaptation and reduces overfitting [19]. Steiner et al.
  find augmentation helps more often than model regularisation on mid-sized data, and that adding
  AugReg to a too-small model or too-short schedule can hurt [1]. RandAugment is designed so
  regularisation strength can be tailored to model and dataset size [20].
- **Training-from-scratch reality.** He et al. show scratch training is possible but needs roughly the
  pretraining-plus-finetuning compute, and BN with small batches is a concrete obstacle; GN/SyncBN
  and longer schedules were required [15]. Steiner et al. find even a heavy AugReg search on a ~3k
  dataset did not reach transferred accuracy [1].

**Honest verdict:** the primary evidence says **do not make a from-scratch custom CNN the main
path** at this sample size [1][15]. If the owner still wants one as a control, pre-register a modest
design (a few residual blocks, width over depth [17][18], dropout [19], a single declared
augmentation policy [1][20], long enough training [15]) and treat it as one labeled row — not as a
comparable "backbone" unless the same recipe is applied to all others.

---

## 4. (d) How to run the ~40-model comparison

### 4.1 Staged screening vs running everything

Evidence **for staging**:

- DINOv2's LP grid is cheap because backbone inference is performed once and reused for all heads
  [2]; a frozen-feature pass over 40 backbones is mostly feature extraction plus small fitted heads.
- Steiner et al. compare selecting one pretrained model by upstream validation vs adapting all of
  them: the cheap strategy "works equally well as the more expensive strategy in the majority of
  scenarios", with a few outliers where adapting all helps; they recommend the cheap strategy with
  extra compute as an optional upgrade [1].
- The app itself has only six GPUs of 20 GB each (verified `/api/models` [25]) and the metrics doc
  §6 requires a controlled latency/VRAM protocol — FT for 40 models × 3 seeds is a poor use of that
  budget.

Evidence **for best-effort per-family tuning**:

- Wightman et al. obtain 80.4% top-1 with an improved ResNet-50 recipe vs a literature range of
  75.2–79.5%, and state that "having the same training procedure is not sufficient for comparing the
  merits of different architectures" [16]. A single fixed recipe can understate a backbone.
- VPT shows recipe interacts strongly with backbone and data scale (ViT vs Swin; low vs high data)
  [14]; Steiner et al. call out subtle, implicit choices (augmentation implementation, LR schedule,
  resolution, splits) as sources of noise that can swamp conclusions [1].
- Family-native design choices are real: SigLIP 2 uses MAP pooling [6], DINOv3 uses class tokens and
  register tokens [3][4], Swin has no CLS token [14]. A literally identical "head" is impossible
  across all of them without a documented mapping (timm's `forward_features` is the closest thing
  [7]).

**Do not decide this here.** Present to the owner as a choice: (A) one fixed primary recipe, all 40
models, family-specific tuning only as a separate secondary table; or (B) staged LP screen → FT/PEFT
shortlist with per-family recipes. Both are source-backed; they answer different questions
("which model wins under this recipe" vs "which model can win when well tuned"). Whichever is chosen,
the metrics doc's rules apply unchanged: same grouped split, 3 seeds, paired deltas, no p-values at
n = 3 (metrics doc §4–§5).

### 4.2 Compute/data-budget allocation (source-backed shape, not a number)

1. **Feature-cache pass:** extract frozen features once per backbone at the frozen resolution and
   cache them; fit all LP heads on the same cached tensors — the DINOv2 grid's one-forward/many-heads
   argument [2]. This is where "all ~40" is affordable.
2. **Head-ablation pass:** for the shortlist only, compare the pre-registered head variants (§6).
3. **Adaptation pass:** full FT or one PEFT variant on the shortlist, 3 seeds each. Budget the 6 GPUs
   explicitly; the metric doc §6 protocol (sync, warmup, reset peaks) must run in this pass too.
4. **Hold the test set** until all choices are frozen (§5 and metrics doc §3).

### 4.3 Multiple comparisons

- Holm's step-down procedure controls family-wise error and is uniformly more powerful than the
  simple Bonferroni step; both are implemented in first-party statsmodels docs (`method='holm'`,
  `'bonferroni'`, plus FDR options) [21][22].
- Demšar recommends non-parametric tests with proper corrections when comparing many classifiers
  [23] — with the metrics doc's caveat that CD diagrams need multiple *datasets*, not multiple seeds.
- Cawley & Talbot show that over-fitting model selection biases the reported performance of the
  selected model [24]; ranking 40 candidates on one grouped validation set is exactly that risk.
- **Practical consequence:** declare one primary comparison (e.g. best shortlist model vs the current
  ResNet-50 baseline) before looking at test results; treat the other ~39 as exploratory. If any
  formal claim is made across families, correct the family of comparisons [21][22][23]. At 3 seeds
  no p < 0.05 is reachable anyway (metrics doc §5), so corrections mainly discipline *language*, not
  arithmetic.

---

## 5. (e) Pre-registration: freeze these on grouped validation only

Tie to the metric doc rather than restating it: the **grouped split** and its leakage rule are metrics
doc §4; the **threshold/temperature** validation-fit rule is §3 (plus calibration in §2.4); the
**3-seed, paired-delta, no-significance** rule is §5; the **LP vs FT row labelling** rule is §7;
**latency/VRAM protocol** is §6. What this pass adds is the *design* list that must be frozen before
those measurements:

| Choice | Freeze on grouped validation | Why / source |
|---|---|---|
| Head depth | 1 layer default; if 2-layer MLP is tested, declare it as a separate recipe | Steiner drops hidden layer [1]; VPT Mlp-3 not reliably better [14]; DINOv2 grid searches depth [2] |
| Pooling / token | CLS, CLS+mean-patch, pooled CNN features, or MAP — one per model family, written in the config snapshot | DINOv2/v3 [2][3][4], SigLIP2 [6], timm [7], VPT [14] |
| Backbone trainability | frozen LP / last-k / LoRA / full FT, labelled per row | VPT [14], LoRA [12], metrics doc §7 |
| Input resolution & preprocessing | one per family, declared (DINOv3 uses 1024 patch tokens; SigLIP2 FixRes vs NaFlex differ) | [3][6] |
| Epochs / iterations / early-stop patience | declared; DINOv3 LP = 10 epochs, DINOv2 LP = 12,500 iterations, CLIP LP = max 1000 L-BFGS iterations — none transfer as a number, but each must be fixed before test | [2][3][5] |
| Augmentation policy | declared; prefer augmentation over regularisation, but avoid over-regularising small models | [1][20] |
| LR / weight decay / λ / `C` / `pos_weight` | validation grid then frozen; CLIP sweeps L2 λ on validation, sklearn exposes `C` and `class_weight` | [5][11], metrics doc §3 |
| Threshold and temperature | validation only — already in metrics doc §3 | metrics doc; [5] for temperature as a classifier parameter |
| Seed set and feature-cache version | 0/1/2 with the fixed grouped split; cache hash recorded | metrics doc §5 |
| Screening rule | how LP results select the FT shortlist, fixed before LP results are seen | Steiner's upstream/downstream selection analysis [1]; Cawley & Talbot [24] |

---

## 6. (f) Concrete decision table, "do not do" list, and minimal experiment matrix

### 6.1 Decision table

| Regime | Head design | Layers | When to use | Source |
|---|---|---|---|---|
| Frozen LP, CNN backbone | pooled timm features → 1 linear/logistic layer | 1 | Default screen for every CNN; class-weighted | [7][11], metrics doc §7 |
| Frozen LP, ViT/SSL | CLS after final norm → 1 linear layer; optional CLS+mean-patch | 1 (patch concat is a pooling choice, not a hidden layer) | DINOv2/v3, ViT family; small-data version = sklearn L-BFGS logistic | [2][3][4][8] |
| Frozen LP, CLIP / SigLIP 2 | penultimate features (CLIP) / MAP embedding (SigLIP2) → 1 logistic layer; zero-shot prompts fixed on validation | 1 | Multimodal family; keep zero-shot as its own labelled row | [5][6] |
| LoRA on last N blocks | same 1-layer head; LoRA ΔW on attention projections | 1 + low-rank adapters | VRAM-constrained shortlist row; evidence thin for vision | [12] |
| Bias-only / last-k / VPT-style prompt | same 1-layer head | 1 + small trainable subset | Low-data PEFT row | [13][14] |
| Full FT | 1-layer head on backbone output | 1 (2-layer only as declared ablation) | Shortlist, after LP screening | [1][2][4][14] |
| From-scratch small CNN | residual blocks, width > depth, dropout, declared augmentation | task-specific, modest | Low-priority control only | [1][15][17][18][19][20] |

### 6.2 Explicit "do not do"

| Do not | Why | Source |
|---|---|---|
| Assume more head layers = better | Steiner dropped the hidden layer; VPT Mlp-3 is not reliably better than Linear | [1][14] |
| Quote DINOv2/v3/CLIP ImageNet numbers as expected AP | Different task, class balance and distribution; card defers protocols to paper | [2][3][4][5], metrics doc §7 |
| Pool prompt/register tokens into a global feature for a ViT tokenizer | VPT saw drops up to 8 points when pooling prompt outputs | [14] |
| Mix one family's native pooling with another's and call it the same head | SigLIP2 uses MAP, Swin has no CLS, DINOv3 uses CLS+registers | [4][6][14] |
| Train a backbone from scratch as the main path with 140–855 positives | Transfer is cheaper and better at this scale; scratch needs long schedules and normalisation changes | [1][15] |
| Claim LoRA/BitFit results transfer to vision without measuring | Both primary papers are NLP-only | [12][13] |
| Rank 40 models by test AP after many validation searches without correction | Selection bias and multiple comparisons | [21][22][23][24], metrics doc §3/§5 |
| Treat the app's per-class `run_002` classifiers as benchmark results or mix app counts with `CONTEXT.md` crop counts | App publishes no architecture/metrics; counts have different definitions and dates | [25] |
| Include `unjudged` boxes in scoring | No human ground truth (CONTEXT.md) | CONTEXT.md |

### 6.3 Minimal proposed experiment matrix

All rows: same grouped split, same 3 seeds, same AP estimator, threshold/temperature frozen on grouped
validation, `unjudged` excluded (metrics doc §§2–5, §7).

| Row | Regime / head | What it answers | Rationale / source |
|---|---|---|---|
| **R0** | Current ResNet-50 baseline, native head (1 layer unless measured otherwise) | Reference point for paired deltas | Owner's baseline; metrics doc §5 |
| **L1** | All candidates: frozen features + **1-layer logistic**, class-weighted | Which feature spaces separate `good` from `bad` at all? | DINOv3 small-dataset LP, CLIP LP, DINOv2 cheap one-forward grid [2][3][5] |
| **L2** | ViT/SSL shortlist: CLS vs CLS+mean-patch; SigLIP2: MAP embedding | Is the documented pooling choice better *here*? | DINOv2 grid [2], DINOv3 card [4], SigLIP2 [6] |
| **L3** | Shortlist: 2-layer MLP probe (declared as ablation, not default) | Do extra head layers help under our imbalance? | Steiner against [1], VPT against [14], DINOv2 grid as precedent for testing [2] |
| **F1** | Shortlist: full FT, 1-layer head | Does adapting the backbone beat LP, and at what VRAM/latency cost? | DINOv2 [2], DINOv3 last-resort caveat [3][4], metrics doc §6 |
| **F2** | Shortlist: full FT, 2-layer head | Is any FT gain head-depth-driven? | Same as L3 plus [1][14] |
| **P1** | Shortlist: LoRA on last N blocks, 1-layer head | Does low-rank adaptation recover FT quality at lower training memory? | LoRA mechanism [12]; **explicitly low-confidence for vision** |
| **P2** | Shortlist: bias-only or last-k blocks, 1-layer head | Cheap middle ground between LP and FT | VPT Partial-k/Bias [14], BitFit [13] (NLP) |
| **S1** | One small residual CNN from scratch, declared augmentation recipe | Sanity control only — how far behind is from-scratch? | Steiner [1], He et al. [15], ResNet/Wide-ResNet/Dropout/RandAugment [17][18][19][20] |

A minimal *first pass* is R0 + L1 + L2 for all candidates, then F1 and one PEFT row for the
shortlist; L3/F2/P1/P2/S1 are optional expansions whose rows must be labelled as separate recipes.

---

## 7. Evidence quality, disagreements and thin spots

- **Agreement:** frozen linear probing is the documented default for DINOv2/v3 [2][3][4] and the
  chosen evaluation for CLIP [5]. One layer, fitted on validation, is the common denominator.
- **Disagreement with nuance:** DINOv2 searches 1 vs 4 output layers and CLS vs CLS+patch [2];
  VPT finds CLS≈image-pool but prompt-pooling harmful [14]; SigLIP2 has no CLS at all [6]. There is
  no single universally correct pooling choice — hence pre-registration per family.
- **Fine-tuning:** DINOv2 shows a >2-point ImageNet gain from FT and calls FT optional [2]; DINOv3
  calls FT a last resort and warns of increased bias [4]. These are different claims about different
  models and objectives, not a contradiction; both argue for labelling LP and FT separately (metrics
  doc §7).
- **PEFT:** VPT is genuine vision evidence [14]; LoRA and BitFit are NLP papers [12][13]. No source
  in this pass tests PEFT on imbalanced, site-grouped construction crops. Rows P1/P2 are hypotheses.
- **Staging vs fairness:** Steiner et al. favour cheap upstream/downstream selection [1]; Wightman
  et al. warn that a common recipe can misrepresent a backbone [16]. Both are primary and both apply;
  the choice is normative and belongs to the owner, not to this report.
- **App evidence:** the `vehicledet` app exposes workflow and counts, not classifier design [25].
  The only verified per-class "classifier" fact is that one exists per class and is associated with a
  training run; no architecture, head, layers or metric were exposed by the inspected GET endpoints.
- **Holm full text:** the originating paper [21] was located bibliographically (DOI) but its full
  text was not retrievable from the publisher during this pass; the method's existence and variants
  are verified from first-party statsmodels docs [22]. This is a bibliographic, not a substantive,
  limitation.

---

## References

[1] Steiner, A., Kolesnikov, A., Zhai, X., Wightman, R., Uszkoreit, J. & Beyer, L. "How to train your ViT? Data, Augmentation, and Regularization in Vision Transformers." TMLR 2022; arXiv:2106.10270v2. https://arxiv.org/abs/2106.10270 ; full text https://arxiv.org/html/2106.10270 (accessed 2026-11-24)

[2] Oquab, M. et al. "DINOv2: Learning Robust Visual Features without Supervision." arXiv:2304.07193v2, 2024. https://arxiv.org/abs/2304.07193 ; full text https://arxiv.org/html/2304.07193v2 (accessed 2026-11-24)

[3] Siméoni, O. et al. "DINOv3." arXiv:2508.10104v1, 2025. https://arxiv.org/abs/2508.10104 ; full text https://arxiv.org/html/2508.10104v1 (accessed 2026-11-24)

[4] Meta AI. "Model Card for DINOv3" (official repository card). https://github.com/facebookresearch/dinov3/blob/main/MODEL_CARD.md ; raw https://raw.githubusercontent.com/facebookresearch/dinov3/main/MODEL_CARD.md (accessed 2026-11-24)

[5] Radford, A. et al. "Learning Transferable Visual Models From Natural Language Supervision." ICML 2021; arXiv:2103.00020. https://arxiv.org/abs/2103.00020 (accessed 2026-11-24)

[6] Tschannen, M. et al. "SigLIP 2: Multilingual Vision-Language Encoders with Improved Semantic Understanding, Localization, and Dense Features." arXiv:2502.14786v1, 2025. https://arxiv.org/abs/2502.14786 ; full text https://arxiv.org/html/2502.14786v1 (accessed 2026-11-24)

[7] Hugging Face / timm contributors. "Feature Extraction" — `forward_features()`, `forward_head()`, `reset_classifier(0)`, `forward_intermediates()`, `prune_intermediate_layers()`. https://huggingface.co/docs/timm/en/feature_extraction (accessed 2026-11-24)

[8] Hugging Face. "DINOv2" model documentation, transformers v5.24.0 — `last_hidden_state`, `pooler_output`, `Dinov2ForImageClassification` (linear layer on final `[CLS]` hidden state). https://huggingface.co/docs/transformers/en/model_doc/dinov2 (accessed 2026-11-24)

[9] PyTorch contributors. `torch.nn.Linear` — affine transform `y = xAᵀ + b`, input/output feature shapes, optional bias. https://docs.pytorch.org/docs/stable/generated/torch.nn.Linear.html (PyTorch 2.15 docs; accessed 2026-11-24)

[10] PyTorch contributors. `torch.nn.Sequential` — sequential container chaining modules. https://docs.pytorch.org/docs/stable/generated/torch.nn.Sequential.html (PyTorch 2.15 docs; accessed 2026-11-24)

[11] scikit-learn developers. `sklearn.linear_model.LogisticRegression` — L2/`C`, solvers (`lbfgs`), `class_weight='balanced'`, `decision_function`/`predict_proba`. https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LogisticRegression.html (accessed 2026-11-24)

[12] Hu, E. J. et al. "LoRA: Low-Rank Adaptation of Large Language Models." ICLR 2022; arXiv:2106.09685v2. https://arxiv.org/abs/2106.09685 ; full text https://arxiv.org/html/2106.09685 (accessed 2026-11-24)

[13] Zaken, E. B., Ravfogel, S. & Goldberg, Y. "BitFit: Simple Parameter-efficient Fine-tuning for Transformer-based Masked Language-models." arXiv:2106.10199. https://arxiv.org/abs/2106.10199 ; full text https://arxiv.org/html/2106.10199 (accessed 2026-11-24)

[14] Jia, M. et al. "Visual Prompt Tuning." ECCV 2022; arXiv:2203.12119v2. https://arxiv.org/abs/2203.12119 ; full text https://arxiv.org/html/2203.12119 (accessed 2026-11-24)

[15] He, K. et al. "Rethinking ImageNet Pre-training." ICCV 2019; arXiv:1811.08883. https://arxiv.org/abs/1811.08883 ; full text https://arxiv.org/html/1811.08883 (accessed 2026-11-24)

[16] Wightman, R., Touvron, H. & Jégou, H. "ResNet Strikes Back: An Improved Training Procedure in timm." arXiv:2110.00476. https://arxiv.org/abs/2110.00476 ; full text https://arxiv.org/html/2110.00476 (accessed 2026-11-24)

[17] He, K., Zhang, X., Ren, S. & Sun, J. "Deep Residual Learning for Image Recognition." CVPR 2016; arXiv:1512.03385. https://arxiv.org/abs/1512.03385 (accessed 2026-11-24)

[18] Zagoruyko, S. & Komodakis, N. "Wide Residual Networks." BMVC 2016; arXiv:1605.07146v4. https://arxiv.org/abs/1605.07146 (accessed 2026-11-24)

[19] Srivastava, N., Hinton, G., Krizhevsky, A., Sutskever, I. & Salakhutdinov, R. "Dropout: A Simple Way to Prevent Neural Networks from Overfitting." JMLR 15(56):1929–1958, 2014. https://www.jmlr.org/papers/v15/srivastava14a.html (accessed 2026-11-24)

[20] Cubuk, E. D., Zoph, B., Shlens, J. & Le, Q. V. "RandAugment: Practical automated data augmentation with a reduced search space." arXiv:1909.13719v2. https://arxiv.org/abs/1909.13719 (accessed 2026-11-24)

[21] Holm, S. "A Simple Sequentially Rejective Multiple Test Procedure." Scandinavian Journal of Statistics 6(2):65–70, 1979. https://doi.org/10.1111/j.1467-9469.1979.tb00726.x (bibliographic record located; full text not retrieved, 2026-11-24)

[22] statsmodels developers. `statsmodels.stats.multitest.multipletests` — Bonferroni, Holm step-down, Holm–Sidak, FDR methods. https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html (accessed 2026-11-24)

[23] Demšar, J. "Statistical Comparisons of Classifiers over Multiple Data Sets." JMLR 7(1):1–30, 2006. https://www.jmlr.org/papers/v7/demsar06a.html (also metrics doc [14]; accessed 2026-11-24)

[24] Cawley, G. C. & Talbot, N. L. C. "On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation." JMLR 11(70):2079–2107, 2010. https://www.jmlr.org/papers/v11/cawley10a.html (also metrics doc [11]; accessed 2026-11-24)

[25] `vehicledet` app (live internal system), read-only GET inspection with `X-Annotator: research-readonly`, 2026-11-24. Endpoints: `http://192.168.55.23:8090/` , `/api/classes` , `/api/whoami` , `/api/inventory` , `/api/status` , `/api/models` ; `/api/state` requires an open generation and was not used. Snapshots: `C:\Users\Hasan\AppData\Local\Temp\opencode\vehicledet-{index.html,classes.json,status.json,inventory.json,models.json}` (accessed 2026-11-24; the `/api/whoami` response was inspected but not snapshotted)

[26] PyTorch contributors. `torch.nn.BCEWithLogitsLoss` — `pos_weight` shifts recall vs precision; negatives/positives ratio as the weight. https://docs.pytorch.org/docs/stable/generated/torch.nn.BCEWithLogitsLoss.html (also metrics doc [21]; accessed 2026-11-24)

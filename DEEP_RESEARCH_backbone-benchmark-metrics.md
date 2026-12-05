# Deep Research: Metric and evaluation methodology for a rigorous ~40-backbone binary-classifier benchmark

> Generated 2026-11-24 | Depth: deep | Primary sources only: papers (arXiv / JMLR / PLoS / BMC / Ecography), official library docs and source (scikit-learn, PyTorch, timm, Hugging Face, MLCommons) | Sources: 33
>
> All web sources accessed 2026-11-24. Version notes are given in the reference list where a
> version exists.

**Scope:** the owner's planned experiment — one binary classification task on construction-site
imagery, the same train/validation/test split for every backbone, split by site/camera rather
than at random, the same augmentation / epochs / early stopping / input resolution, 3 seeds per
model, mean ± std, weighted loss or balanced sampler when classes are imbalanced, PR-AUC rather
than accuracy as the headline, and latency/VRAM as first-class results. This document researches
**how to measure**, not which backbone will win. It does not implement anything.

---

## TL;DR

1. **Headline metric: average precision (AP, a.k.a. PR-AUC computed as step-function average
   precision)**, reported alongside the positive-class prevalence of the test set so the chance
   baseline is interpretable. AP is threshold-free, and under heavy negative dominance a PR curve
   exposes differences that ROC curves hide [1][2][3][4]. But AP implementations disagree enough
   to change model rankings: pin the tool, version and interpolation method (scikit-learn
   `average_precision_score` = non-interpolated step AP), and do not silently mix with trapezoidal
   AUPRC [1][2][5].
2. **Everything requiring a threshold must be computed at one threshold fixed on validation, not
   chosen on test** — F1, precision, recall, specificity, balanced accuracy, MCC and the confusion
   matrix all live downstream of that decision [6][9][10]. Report threshold-free metrics first and
   the thresholded operating point second; this is the defence against the "tuned-set headline"
   problem.
3. **3 seeds are enough to report a spread, not to prove superiority.** With three paired
   observations the exact two-sided Wilcoxon signed-rank test cannot reach p < 0.05 (minimum
   p = 0.25), and Demšar's critical-difference diagrams assume multiple *datasets*, not repeated
   seeds on one split [14]. Three seeds also capture only a subset of the variance sources that
   matter (initialisation / augmentation randomness, not data-sampling or split variance) [15].
   Report per-seed values, mean ± std, and treat rankings as split-conditional.
4. **Latency and VRAM need a written protocol, not a stopwatch.** Synchronise CUDA or use CUDA
   events because GPU work is asynchronous; use `torch.cuda.memory.reset_peak_memory_stats()` +
   `torch.cuda.memory.max_memory_allocated()` after warmup; note that `nvidia-smi` includes
   allocator-cached memory that is not live tensors; declare batch size, warmup count, precision
   flags (`cudnn.benchmark`, TF32) and what is inside the timed region [16][17][18][19][20][22].
5. **LP and FT results are different experiments.** Frozen-backbone linear probing is the
   documented default evaluation for DINOv2/v3; their own papers/cards say the frozen features are
   the intended operating point and fine-tuning is a last resort [24][26][27]. CLIP's card warns
   that linear probes can *underestimate* performance and that zero-shot behaviour depends strongly
   on the class taxonomy [29]. Zero-shot CLIP-style scores are demonstrably miscalibrated and need
   validation-fit temperature/threshold calibration [33]. None of these model cards report
   imbalanced binary metrics on construction imagery — their published numbers are ImageNet-style
   top-1 accuracy and must not be imported as expected results here [27][30][31].

---

## 1. Separate four questions the benchmark must not conflate

A single number cannot answer all of these, and the primary sources treat them as distinct:

| Layer | Question | Metric family | Source |
|---|---|---|---|
| **Ranking** | Can the model order positives above negatives? | AP / PR-AUC, ROC-AUC (secondary) | [1][3][4] |
| **Decision** | At the chosen operating point, how many misses and false alarms? | precision, recall, specificity, F1, balanced accuracy, MCC, confusion matrix | [1][6][9] |
| **Probability** | Do the scores mean what they say? | Brier score (strictly proper), ECE + reliability curve (diagnostic) | [1][7][8] |
| **Cost** | What does an inference cost in time and memory? | ms/image, images/s, peak VRAM, params | [17][18][22][23] |

scikit-learn's own guidance makes the ranking/decision split explicit: first predict scores with
`predict_proba` / `decision_function`, then make an action by thresholding; strictly proper scoring
rules (Brier, log loss) are for the probability layer, while F1/precision/recall score the decision
layer [1][9]. The same separation is the right structure for the results table.

---

## 2. (a) Metrics for imbalanced binary classification — and why

### 2.1 AP / PR-AUC is the primary metric

- AP is defined as `AP = Σ_n (R_n − R_{n−1}) P_n` — the weighted mean of precision at each
  threshold with the recall increment as weight; with random predictions AP equals the positive
  class fraction [1][2]. That last fact is why **the test-set prevalence must be printed next to
  AP**: at 5% positives, a chance ranker scores ≈0.05, not 0.5 [2][4].
- Davis & Goadrich show that with highly skewed data PR curves are more informative, that ROC can
  present an overly optimistic picture, and that an algorithm optimising ROC AUC is *not*
  guaranteed to optimise PR AUC [3]. Their mechanism is the one relevant here: when negatives
  vastly outnumber positives, a large absolute change in false positives produces only a small
  change in false-positive *rate*, so ROC compresses exactly the errors you care about [3].
- Saito & Rehmsmeier demonstrate that ROC curves are unchanged when prevalence changes from 1:1 to
  1:10 while PR curves and their area change, and that the PR chance baseline moves to
  P/(P+N) [4]. They also give the direct accuracy failure mode: with the same confusion matrix,
  accuracy reads 0.6 on balanced and imbalanced data while precision drops from 0.6 to 0.33 [4].
- **Do not use trapezoidal AUPRC as a drop-in synonym for AP.** scikit-learn warns that linear
  interpolation of PR points gives an overly optimistic summary, and `average_precision_score`
  deliberately does not implement an interpolated variant [1]. Chen et al. tested 10 widely used
  tools and found AUPRC values from 0.416 to 0.684 on the same predictions, rank reversals between
  classifiers, and five concrete implementation faults (including linear interpolation between
  tied scores) [5]. Their recommendation is to disclose the tool, its version and the underlying
  interpolation method, and where feasible report more than one method [5].

**Decision:** primary metric = `sklearn.metrics.average_precision_score(y_true, y_score)`
(step AP), with library version and prevalence recorded. Optional diagnostic: trapezoidal AUPRC
via `auc(recall, precision)` clearly *labelled as a different estimator*, never mixed into one
ranking column [1][2][5].

### 2.2 ROC-AUC: keep it, but demote it

ROC AUC is threshold-free and scikit-learn notes it does not require optimising a threshold per
label, which is a real advantage [1]. But Chicco & Jurman explicitly recommend checking both PR-AUC
and ROC-AUC when no threshold is available **with emphasis on PR-AUC**, and note criticism of ROC
AUC's behaviour under imbalance [6]. Report it as a secondary column so readers can see whether an
AP difference is driven by ranking changes or by prevalence [3][4][6].

### 2.3 F1, precision, recall, specificity, balanced accuracy, MCC

- **Precision / recall** have direct operational meaning for an annotation pipeline: precision is
  "of the items we accepted, how many are right"; recall is "of the real positives, how many we
  found" [1][4]. The pair is more informative than sensitivity/specificity under imbalance [4][6].
- **F1** is the harmonic mean of precision and recall [1]. Its weakness is structural: F1 is
  independent of true negatives and is not symmetric under class swapping, so two classifiers with
  very different false-positive behaviour can share an F1 [6]. Use it because the owner asked for
  it and because it is comparable to prior work, but never alone [6].
- **Specificity (TNR) and sensitivity (TPR)** are the two halves of balanced accuracy; scikit-learn
  defines balanced accuracy as their arithmetic mean, equal to inverse-prevalence-weighted raw
  accuracy, and notes it falls to 1/n_classes when accuracy is high only because of imbalance [1].
  In a site/camera benchmark, per-site specificity is the natural detector of "this backbone
  works on the training sites but floods the queue on new ones" [1][12].
- **MCC** uses all four confusion-matrix cells and is high only when performance is good across
  them; scikit-learn defines it in [−1,+1] with 0 as random, and Chicco & Jurman recommend it over
  F1 and accuracy when a threshold exists [1][6]. Caveat from the same primary paper: MCC is
  undefined when a whole row or column of the confusion matrix is zero (a degenerate all-negative
  prediction), so guard the computation and report the raw counts [6].

### 2.4 Probability quality: Brier score and ECE

- **Brier score** is a strictly proper scoring rule: it is minimised in expectation only by the
  true probabilities, and scikit-learn lists it as the consistent scoring function for the
  conditional mean in classification [1]. This makes it the right *single number* for probability
  quality. But scikit-learn also reports the Murphy decomposition caveat: a lower Brier score can
  come from better discrimination rather than better calibration, so a lower Brier does not prove
  better calibration [1]. The official calibration example likewise evaluates calibration with
  Brier score and fits the calibrator on a separate training portion [8].
- **ECE / reliability diagram** are the diagnostic that Brier alone cannot provide. Guo et al.
  define ECE as `Σ_m (|B_m|/n)·|acc(B_m) − conf(B_m)|` over M equally spaced confidence bins, and
  find modern networks systematically miscalibrated, with temperature scaling (a one-parameter
  variant of Platt scaling) effective on most datasets [7]. The temperature T is optimised on a
  **validation set** with respect to negative log-likelihood [7] — the same leakage rule as
  threshold tuning [9].
- **Evidence is thin on ECE as a headline metric.** Guo et al. supply the binning estimator but the
  paper does not give a primary-source bound on its finite-sample bias that I could verify in the
  material retrieved; ECE also depends on bin count. Treat ECE as a plot plus a number with the bin
  count stated, not as a ranking criterion. Brier is the decision-grade probability metric [1].

---

## 3. (b) Threshold selection without test-set leakage

- The default `predict()` cut-off of P(y|X) > 0.5 is explicitly described by scikit-learn as
  "most certainly not ideal for most use cases" [9]. For an imbalanced task with asymmetric costs
  (a missed machine vs a false queue item), fix the threshold deliberately.
- scikit-learn's `TunedThresholdClassifierCV` tunes the threshold using internal cross-validation
  on training/validation data; its `cv="prefit"` mode is permitted only when the classifier was
  trained elsewhere and the threshold is found on **a new validation set**. The docs warn that
  using the same data to train the classifier and tune the threshold risks overfitting [9].
- The general rule is the same one scikit-learn states for all preprocessing: never `fit` on test
  data, including any step that learns from the data [10]. Threshold selection, temperature
  scaling, class-weight values and the early-stopping epoch are all such steps [7][9][10][11].
- **Consequence for this benchmark:** freeze the recipe before any test evaluation — threshold,
  temperature, `pos_weight` / sampler ratio, augmentation policy, epoch budget, early-stopping
  patience, input resolution — using grouped validation only [9][11][12]. Then evaluate once on the
  held-out sites. AP, AP's prevalence baseline, ROC-AUC and Brier are threshold-free and can be
  reported for every model without any selection step [1][4].

> Applied principle from the owner's earlier critique: iterating on examples to author a class
> specification is legitimate; what is invalid is quoting the number from those examples as field
> performance. The same split applies here — tuning is not the sin, reporting the tuned score as
> an unbiased estimate is [9][10][11].

---

## 4. (c) Grouped split by site/camera

- scikit-learn's cross-validation guide is explicit: the i.i.d. assumption is broken when samples
  form dependent groups (subjects, experiments, devices); to estimate generalisation to *unseen
  groups*, every validation sample must come from a group absent from the training fold [12].
  Site and camera are exactly such group identifiers; a random image-level split puts frames from
  the same camera/lighting/background into both train and test, so the reported score measures
  within-site interpolation, not cross-site deployment [12].
- The available splitters are named in the docs: `GroupKFold` (groups never in both sides),
  `StratifiedGroupKFold` (adds approximate class-frequency preservation), `LeaveOneGroupOut`,
  `GroupShuffleSplit` (randomised held-out groups, independent splits), and `LeavePGroupsOut`
  [12]. For a single fixed split, take indices from `GroupShuffleSplit` / `StratifiedGroupKFold`;
  the convenience `train_test_split` wraps `ShuffleSplit` and **cannot account for groups** [12].
- Stratification is not free: the docs warn that stratified folds hide some variability and can
  artificially shrink the spread of the metric across folds when classes are rare [12]. With few
  sites, prefer a small number of whole held-out sites over many tiny folds, and report the group
  count and per-site results [12].
- The peer-reviewed rationale agrees and adds a warning: random CV performs poorly when dependence
  structures persist in model residuals, violating independence; blocking by space/time/random
  effects addresses that, but can also induce extrapolation by restricting the predictor ranges
  available for training, so held-out-site numbers may look worse than in-domain numbers [13].

**Decision:** choose the held-out sites/cameras once, before tuning, keep the grouping metadata in
the results file, and report per-site AP/precision/recall in addition to the pooled numbers [12][13].
All backbones must see the identical group assignment [10][12].

---

## 5. (d) Statistical rigor: 3 seeds, mean ± std, and what they can support

- Bouthillier et al. model the benchmarking pipeline and show that variance from **data sampling,
  parameter initialisation and hyperparameter choice** materially affects results; they analyse
  common comparison methods in light of that variance and recommend accounting for multiple
  sources of variation rather than cutting corners [15]. scikit-learn's own guidance reinforces
  the seed semantics: an integer `random_state` gives the same result across repeated fits, while
  a `RandomState` instance advances each call; passing integers to CV splitters keeps folds
  comparable across estimators [10].
- **What 3 seeds do support:** a per-model spread over training randomness; a visible flag when a
  backbone is unstable (large std relative to the mean gap); honest error bars written as
  "mean ± std over 3 seeds, fixed grouped split".
- **What 3 seeds do not support:**
  - They do not measure split/data-sampling variance, because the split is fixed by design [12][15].
  - They do not license a strong significance claim. Demšar recommends Wilcoxon signed-rank for
    two classifiers and Friedman + post-hoc tests with critical-difference (CD) diagrams for many
    classifiers over multiple datasets [14]. His setting is *multiple datasets*. Treating three
    seeds as three "datasets" is a category error and would understate uncertainty [14][15].
  - Even taken literally as an exact paired Wilcoxon on 3 paired seed differences, the two-sided
    p-value cannot go below 0.25 (only 2^3 = 8 sign configurations exist); no p < 0.05 claim is
    reachable at n = 3. Report the per-seed deltas and note that the test is underpowered rather
    than manufacturing significance [14].
- **If significance is required**, the defensible upgrades are: more seeds (to characterise
  training variance), repeated *grouped* splits (to characterise data-sampling variance), or
  treating held-out sites as the paired units for a Wilcoxon/Friedman analysis across backbones,
  with Holm correction for post-hoc comparisons [12][14][15]. A CD diagram is meaningful only in
  that multi-unit setting [14].
- Always report the paired delta against the ResNet-50 baseline per seed, not just two independent
  mean±std columns: paired comparisons remove split-level difficulty and are what Demšar's
  non-parametric tests are built around [14].

---

## 6. (e) Latency per image and peak VRAM, measured correctly

### 6.1 Timing

- PyTorch states that GPU operations are asynchronous — calls enqueue work — and that
  **"time measurements without synchronizations are not accurate"**; the prescribed remedies are
  `torch.cuda.synchronize()` before measuring, or CUDA events with `enable_timing=True`,
  `start.record()`, `end.record()`, `torch.cuda.synchronize()`, then
  `start.elapsed_time(end)` in milliseconds [17][20].
- `torch.backends.cudnn.benchmark` makes cuDNN benchmark multiple convolution algorithms and pick
  the fastest; `torch.backends.cudnn.deterministic` restricts it to deterministic algorithms, and
  TF32 for matmul/cuDNN is controlled by separate flags whose defaults have changed across PyTorch
  versions [16]. **Warmup is therefore not optional**: the first iterations include algorithm
  autotuning and allocator setup. Use a declared warmup count (e.g. 20–50 images) before timing,
  keep the flags fixed for all backbones, and state them in the results [16][17].
- MLPerf's official rules supply the boundary discipline even though this is not an MLPerf
  submission: sample-independent preprocessing that matches the reference model is untimed but
  must be pre-approved; all other preprocessing/postprocessing time is inside wall-clock; queries
  may not be cached; runs last a fixed minimum duration (600 s in the listed scenarios) with
  minimum query counts chosen to bound percentile-latency variance; randomness must use fixed seeds
  and a deterministic generator; the same code is used for accuracy and performance runs [22].
  **Adopt the spirit:** declare exactly what is inside `ms/img` (decode? resize/normalise? H2D
  copy? forward pass? sigmoid/argmax? postprocessing?), use a long enough run to stabilise the
  tail, and never reuse a cached score as a measured latency [22].
- Report: median, p90 and p99 ms/image plus throughput (images/s) at a stated batch size and
  resolution, on one GPU, with the same precision policy (e.g. FP32 vs AMP) for every backbone
  [17][22]. Batch size matters: MLPerf distinguishes single-stream (batch 1, 90th-percentile
  latency estimate) from offline (throughput, large batches) precisely because they answer
  different questions [22]. If the deployment is image-by-image, report batch-1 single-stream
  latency as the primary cost column [22].

### 6.2 Peak VRAM

- `torch.cuda.memory.max_memory_allocated()` returns the maximum bytes occupied by tensors on a
  device; by default it is the peak since program start, and the docs explicitly say pairing it
  with `reset_peak_memory_stats()` measures peak memory of each iteration in a loop [18][19].
- PyTorch's memory-management docs give the crucial caveat: because of the caching allocator,
  **unused memory still shows as "used" in `nvidia-smi`**. Use `memory_allocated()` /
  `max_memory_allocated()` for live tensor memory and `memory_reserved()` /
  `max_memory_reserved()` for memory managed by the caching allocator [17]. That is a direct,
  first-party answer to the "`nvidia-smi` caveat" question.
- **Protocol:** after warmup, call `torch.cuda.synchronize()`,
  `torch.cuda.memory.reset_peak_memory_stats()`, run the full measured image batch, synchronise,
  then read `torch.cuda.memory.max_memory_allocated()` (and `max_memory_reserved()` as a
  secondary figure) [17][18][19]. Report the unit (MiB), device, CUDA/PyTorch versions, batch size,
  input resolution, precision mode and whether the number is inference-only or training peak
  [16][17][22]. For training peak, reset once before the measured epoch/step, not before the whole
  program [18][19].
- Report both and **label them**: `max_memory_allocated` is the live tensor working set and is the
  fair comparability column across backbones; `max_memory_reserved` is the caching allocator's
  footprint and is the more conservative figure for "will it fit in 20 GB", because an OOM occurs
  when the allocator cannot reserve more [17][18]. The two are not interchangeable, and
  `nvidia-smi` will roughly track the reserved/context figure rather than the allocated one [17].

---

## 7. (f) LP vs FT for SSL / multimodal backbones

### 7.1 What the official sources actually report

| Family | Official claim / reported protocol | Caveat for this benchmark | Source |
|---|---|---|---|
| **DINOv2** | Paper: features work "across image distributions and tasks without finetuning"; smaller distilled models compared on image- and pixel-level benchmarks. Paper's LP protocol: frozen backbone, linear layer trained with SGD, grid over learning rate, 1 vs 4 output layers and CLS vs CLS+avg-patch, **reporting the best validation accuracy**. | Their headline is ImageNet-style accuracy; no imbalanced-binary PR-AUC. LP grid itself is a validation-time search and must stay off the test set. | [24] |
| **DINOv2 (HF card)** | Card written by HF, not the releasing team; "does not include any fine-tuned heads"; use `AutoModel` features and put a linear layer on the `[CLS]` token. | The card reports no benchmark numbers at all — anything you quote must come from the paper, not the card. | [25] |
| **DINOv3** | Paper: " Throughout our experiments, unless otherwise specified, we keep DINOv3 frozen and solely use its representations… finetuning is not necessary to obtain strong performance." Official card: direct use via k-NN, logistic regression on class token, or linear layer on class+average-patched tokens; "fine-tuning… recommended to keep this option as a last resort". | Card reports ImageNet-ReaL/IN-R/ObjectNet/etc. numbers (e.g. ViT-B/16: 89.3 IN-ReaL) and explicitly refers readers to the paper for protocols — not transferable to our imbalanced task. Card also warns fine-tuning may increase feature bias. | [26][27] |
| **CLIP** | Paper: trained on 400M image-text pairs; after pretraining, language references learned concepts enabling **zero-shot** transfer; zero-shot matches original ResNet-50 on ImageNet. HF card (adapted from OpenAI's card): intended for research and task-specific testing; logits → softmax; "in many cases we have used linear probes… there is evidence suggesting that linear probes can underestimate model performance". | Zero-shot, linear probe and fine-tuned are three different experiments. Published zero-shot/linear-probe numbers are multiclass top-1 on 30+ datasets; the card warns that performance depends strongly on class design and that deployed use is out of scope without in-domain testing. | [28][29] |
| **SigLIP 2** | Paper reports zero-shot classification (ImageNet, ObjectNet, ImageNet-v2, ImageNet ReaL), retrieval, transfer and dense tasks; checkpoints ViT-B / L / So400m / g. HF card reports the paper's evaluation table and recommends zero-shot classification and use as a vision encoder. | HF docs require prompt template `This is a photo of {label}.`, lowercased text, padding/truncation to `max_length=64`; `torch.sigmoid(logits_per_image)` is the "probability" shown in the example. NaFlex and FixRes variants process resolution differently — fix one variant for all runs. Note the paper is **arXiv:2502.14786**. | [30][31][32] |

### 7.2 Metric caveats specific to LP vs FT and zero-shot

1. **Do not put LP and FT rows in one ranking column without the protocol in the row label.**
   DINOv2/v3 treat frozen features as the primary result [24][26][27]; a fine-tuned backbone has a
   different capacity, different calibration and a different variance profile [7][15]. Label rows
   `DINOv2-B LP (frozen + logistic head)` and `DINOv2-B FT (full)` explicitly.
2. **Zero-shot ≠ linear probe ≠ fine-tune.** Zero-shot CLIP/SigLIP2 is a prompt-conditioned score,
   not a trained classifier; its quality depends on the candidate label set and prompt wording
   [29][32]. For a binary task, fix the pair of prompts before touching test data [9][29].
3. **Zero-shot scores are not calibrated probabilities.** LeVine et al. find zero-shot CLIP
   miscalibrated across prompt, dataset and architecture, and propose a modified temperature
   scaling whose single learned temperature generalises within a given CLIP model [33]. For
   SigLIP2, HF's own example applies a sigmoid to the logits and prints it as a percentage [32];
   that is a model output transform, not evidence of calibration [7][33]. Fit temperature and
   decision threshold on grouped validation data [7][9][33].
4. **LP does not solve imbalance.** A logistic/linear head on frozen features still needs the same
   class weighting or balanced sampling, the same validation-fixed threshold, and the same AP
   reporting as a trained CNN [1][9][21]. PyTorch documents `BCEWithLogitsLoss(pos_weight=...)`
   with `p_c > 1` increasing recall and `p_c < 1` increasing precision, and gives the
   negatives/positives ratio as the weight [21].
5. **Evidence thin / do not guess:** none of [24]–[33] report PR-AUC, specificity or confusion
   matrices for an imbalanced construction-site binary task. Any expected-number claim for these
   models on our data would be speculation; the benchmark is the measurement [24][27][29][31].

---

## 8. (g) Concrete recommended metric table

One row per (backbone, adaptation mode, seed) plus an aggregate row per (backbone, adaptation
mode). Columns, in this order:

| # | Column | Definition / computation | Why it is here | Source |
|---|---|---|---|---|
| 1 | `model_id`, `pretrain_source`, `adaptation` | exact checkpoint, label (IN-1k / IN-22k / LVD-1689M / WebLI / WSL…), LP or FT or zero-shot | pretraining data and licence differ and are not interchangeable; timm documents both ImageNet-only and proprietary pretraining sets | [23] |
| 2 | `seed` | e.g. 0/1/2, plus grouped split id | makes mean±std auditable; integer seeds are reproducible | [10][15] |
| 3 | `pos_prevalence` | positives / total in held-out test | PR chance baseline moves with prevalence | [2][4] |
| 4 | **AP / PR-AUC (primary)** | `average_precision_score`, step AP, tool+version stated | threshold-free, informative under skew | [1][2][3][5] |
| 5 | `ROC-AUC` | `roc_auc_score` | secondary threshold-free view; shows ranking independent of prevalence | [1][6] |
| 6 | `threshold` | single value fixed on grouped validation | decision layer must not be tuned on test | [9][10] |
| 7 | `precision` | TP/(TP+FP) at column 6 | quality of accepted annotations | [1][4] |
| 8 | `recall` / `sensitivity` | TP/(TP+FN) at column 6 | misses | [1][4] |
| 9 | `specificity` | TN/(TN+FP) at column 6 | false-alarm behaviour on negatives; per-site view | [1] |
| 10 | `F1` | 2TP/(2TP+FP+FN) at column 6 | requested; comparable to prior work; never alone | [1][6] |
| 11 | `balanced_accuracy` | (sensitivity+specificity)/2 at column 6 | defeats majority-class accuracy inflation | [1] |
| 12 | `MCC` | full 2×2 correlation at column 6 | high only if all four cells behave; guard degenerate rows | [1][6] |
| 13 | `confusion_matrix` | raw TP, FP, FN, TN counts (plus per-site) | everything above is derived from it; counts show degeneracy | [1][6][12] |
| 14 | `Brier` | `brier_score_loss`, lower better | strictly proper probability score | [1][8] |
| 15 | `ECE` + reliability plot | M equal-width bins, M stated; temperature-fit data stated | calibration diagnostic, not a ranking criterion | [7] |
| 16 | `latency_p50/p90/p99_ms` | CUDA-event or synchronised wall-clock, batch/resolution/precision/flags/warmup declared | deployment cost; tail matters | [16][17][20][22] |
| 17 | `throughput_img_s` | from a long run, large-batch/offline regime stated | complementary to single-image latency | [22] |
| 18 | `peak_VRAM_alloc_MiB` | reset peaks → run → `max_memory_allocated` | live tensor working set | [17][18][19] |
| 19 | `peak_VRAM_reserved_MiB` | same run, `max_memory_reserved` | allocator footprint; not the fit criterion | [17] |
| 20 | `params_M`, `resolution`, `epochs`, `early_stop_epoch`, `loss/sampler` | config snapshot | reproducibility; same protocol for every backbone | [10][11][21][23] |
| 21 | `AP_delta_vs_ResNet50` per seed | paired difference to baseline | paired comparison is what the significance tests assume | [14][15] |

**Aggregation rule:** mean ± std over the 3 seeds for numeric columns; for thresholds and
early-stopping epochs report the selected values per seed rather than averaging them into a
meaningless "mean threshold"; for per-site metrics report both pooled and site-wise distributions
[10][12][15].

### Explicit "skip these" list

| Skip | Why | Source |
|---|---|---|
| **Accuracy as the headline** | majority-class classifier reaches prevalence ≈ 1; same confusion matrix can read 0.6 under both balanced and skewed data | [4][6] |
| **ROC-AUC as the single ranking metric** | under skew it can look optimistic and optimising it need not optimise PR-AUC | [3][4][6] |
| **AUPRC from an unlabelled tool / mixed libraries** | tools disagree, sometimes reversing the ranking; some linear-interpolate ties and inflate the score | [1][5] |
| **Any thresholded metric computed at the test-set optimum** | threshold is part of the model; selecting it on test invalidates the estimate | [9][10][11] |
| **F1 alone / MCC alone** | F1 ignores TN; MCC is undefined for degenerate confusion matrices | [1][6] |
| **Cohen's κ as a classifier-quality metric** | designed for inter-annotator agreement, not classifier-vs-ground-truth; scikit-learn says so explicitly, and Chicco & Jurman cite its marginal-sensitivity problems | [1][6] |
| **Zero-shot softmax / sigmoid percentage as a calibrated probability** | zero-shot CLIP is miscalibrated; sigmoid of a logit is only a transform | [7][32][33] |
| **Published ImageNet top-1 numbers as expected results** | different task, class balance and input distribution; DINOv3's card defers to the paper for protocols | [24][27][30][31] |
| **`nvidia-smi` peak as peak VRAM** | caching allocator holds unused memory that appears used; not a tensor working set | [17] |
| **Unsynchronised `time.time()` around a GPU forward pass** | GPU work is asynchronous; measurements are inaccurate without synchronisation/events | [17][20] |
| **First-iteration latency as steady-state** | cuDNN autotunes algorithms and the allocator warms up | [16][17] |
| **Seed-level p-values or CD diagrams at n = 3** | exact signed-rank cannot reach p < 0.05 at 3 pairs; CD diagrams assume multiple datasets | [14][15] |
| **Per-backbone thresholds / per-backbone early stopping chosen on test** | data-dependent choices cause selection bias and overfitting of the evaluation criterion | [9][10][11] |

---

## 9. Evidence quality, disagreements, and open caveats

- **PR-AUC vs ROC-AUC is a consensus with different emphases**, not a contradiction: Davis &
  Goadrich prove dominance equivalence for individual curves but warn that AUC objectives differ
  under skew [3]; Saito & Rehmsmeier show the prevalence dependence empirically [4]; Chicco &
  Jurman recommend reporting both, prioritising PR-AUC, and using MCC once a threshold is fixed
  [6]. This document follows that combined recommendation.
- **AP implementations genuinely disagree.** This is a measured finding, not a stylistic worry
  [5]. The benchmark must name one estimator and version [1][5].
- **MCC has a degenerate case** (zero confusion-matrix row/column); the same primary paper that
  recommends it documents this [6]. Report counts alongside it.
- **ECE's finite-sample behaviour is not settled by the material retrieved.** Guo et al. define the
  binned estimator and demonstrate miscalibration; they do not, in the retrieved text, provide a
  primary-source guarantee for small held-out sets [7]. Brier is therefore the probability-quality
  decision metric, ECE the diagnostic [1][7].
- **Grouped blocking has a real cost.** Roberts et al. warn it can force extrapolation and inflate
  estimated error relative to interpolation within known sites [13]. That is not a reason to avoid
  grouped splits; it is a reason to state that the held-out-site number is the deployment-relevant
  one [12][13].
- **3 seeds is a budget, not a statistical design.** Bouthillier et al. argue for accounting for
  multiple variance sources [15]; with a fixed split, this benchmark deliberately does not. The
  resulting claim is explicitly conditional: "for this grouped split, these seeds, this protocol" [10][12][15].
- **Model-card evidence is uneven.** DINOv2's HF card is HF-authored and has no numbers [25];
  DINOv3's official card has results but defers protocols to the paper [27]; CLIP's card has
  caveats but no per-checkpoint metric table [29]; SigLIP2's card embeds the paper's evaluation
  table as an image and names arXiv:2502.14786 [31]. Where a card is silent, this document says so
  rather than inferring performance [24][25][27][29][31].

---

## 10. Pre-run reporting checklist

- [ ] Freeze the grouped split (by site/camera) and publish the group ids; verify no group appears in both train and test [12].
- [ ] Freeze augmentation, epochs, early-stopping rule, resolution, loss/sampler weighting, threshold and temperature using grouped validation only [9][10][11][21].
- [ ] Record library versions: scikit-learn (1.9.X at access), PyTorch (2.15 docs at access), timm (1.0.31 at access), transformers (v5.24.0 docs at access), plus CUDA/cuDNN [1][16][17][23][32].
- [ ] Record every checkpoint and its pretraining source/licence; do not mix IN-1k and WebLI/WSL/LVD pretraining without labeling it [23][27][31].
- [ ] Compute AP with one named estimator; also print test prevalence [1][2][5].
- [ ] Emit raw TP/FP/FN/TN per seed and per site [1][12].
- [ ] Benchmark latency with warmup, CUDA events/synchronisation, declared flags and timed-region boundary; separate batch-1 and throughput regimes [16][17][20][22].
- [ ] Benchmark VRAM with reset peaks + `max_memory_allocated`, after warmup, and report reserved separately [17][18][19].
- [ ] Publish per-seed values, mean ± std, and paired deltas vs ResNet-50; do not claim statistical significance at n = 3 [14][15].

---

## References

[1] scikit-learn developers. "3.4. Metrics and scoring: quantifying the quality of predictions" (User Guide, stable 1.9.X), including §3.4.1 strictly consistent scoring functions, §3.4.4.4 balanced accuracy, §3.4.4.9 precision/recall/F, §3.4.4.13 MCC, §3.4.4.15 ROC, §3.4.4.18 Brier score. https://scikit-learn.org/stable/modules/model_evaluation.html (accessed 2026-11-24)

[2] scikit-learn developers. "Precision-Recall" example (AP definition, chance level = positive fraction). https://scikit-learn.org/stable/auto_examples/model_selection/plot_precision_recall.html (accessed 2026-11-24)

[3] Davis, J. & Goadrich, M. "The Relationship Between Precision-Recall and ROC Curves." ICML 2006. https://mark.goadrich.com/articles/davisgoadrichcamera2.pdf (accessed 2026-11-24)

[4] Saito, T. & Rehmsmeier, M. "The Precision-Recall Plot Is More Informative than the ROC Plot When Evaluating Binary Classifiers on Imbalanced Datasets." PLoS ONE 10(3):e0118432, 2015. https://doi.org/10.1371/journal.pone.0118432 (accessed 2026-11-24)

[5] Chen, W. et al. "Commonly used software tools produce conflicting and overly-optimistic AUPRC values." Genome Biology 25:118, 2024. https://doi.org/10.1186/s13059-024-03266-y (accessed 2026-11-24)

[6] Chicco, D. & Jurman, G. "The advantages of the Matthews correlation coefficient (MCC) over F1 score and accuracy in binary classification evaluation." BMC Genomics 21:6, 2020. https://doi.org/10.1186/s12864-019-6413-7 (accessed 2026-11-24)

[7] Guo, C., Pleiss, G., Sun, Y. & Weinberger, K. Q. "On Calibration of Modern Neural Networks." ICML 2017; arXiv:1706.04599v2. https://arxiv.org/abs/1706.04599 ; full text https://arxiv.org/html/1706.04599v2 (accessed 2026-11-24)

[8] scikit-learn developers. "Probability calibration of classifiers" example. https://scikit-learn.org/stable/auto_examples/calibration/plot_calibration.html (accessed 2026-11-24)

[9] scikit-learn developers. "3.3. Tuning the decision threshold for class prediction" (User Guide). https://scikit-learn.org/stable/modules/classification_threshold.html (accessed 2026-11-24)

[10] scikit-learn developers. "12. Common pitfalls and recommended practices" (data leakage, randomness). https://scikit-learn.org/stable/common_pitfalls.html (accessed 2026-11-24)

[11] Cawley, G. C. & Talbot, N. L. C. "On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation." JMLR 11(70):2079–2107, 2010. https://www.jmlr.org/papers/v11/cawley10a.html (accessed 2026-11-24)

[12] scikit-learn developers. "3.1. Cross-validation: evaluating estimator performance" (grouped splitters, stratification caveat, permutation test). https://scikit-learn.org/stable/modules/cross_validation.html (accessed 2026-11-24)

[13] Roberts, D. R. et al. "Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure." Ecography 40(8):913–929, 2017. https://doi.org/10.1111/ecog.02881 (accessed 2026-11-24)

[14] Demšar, J. "Statistical Comparisons of Classifiers over Multiple Data Sets." JMLR 7(1):1–30, 2006. https://www.jmlr.org/papers/v7/demsar06a.html (accessed 2026-11-24)

[15] Bouthillier, X. et al. "Accounting for Variance in Machine Learning Benchmarks." MLSys 2021; arXiv:2103.03098. https://arxiv.org/abs/2103.03098 (accessed 2026-11-24)

[16] PyTorch contributors. "torch.backends" (cuDNN `benchmark`, `deterministic`, `benchmark_limit`, TF32 flags), PyTorch 2.15 docs. https://docs.pytorch.org/docs/2.15/backends.html (accessed 2026-11-24)

[17] PyTorch contributors. "CUDA semantics" (asynchronous execution timing note, Memory management / caching allocator and nvidia-smi caveat), PyTorch 2.15 docs; page last updated 2026-09-05. https://docs.pytorch.org/docs/2.15/notes/cuda.html (accessed 2026-11-24)

[18] PyTorch contributors. "torch.cuda.memory.max_memory_allocated", PyTorch 2.15 docs. https://docs.pytorch.org/docs/2.15/generated/torch.cuda.memory.max_memory_allocated.html (accessed 2026-11-24)

[19] PyTorch contributors. "torch.cuda.memory.reset_peak_memory_stats", PyTorch 2.15 docs. https://docs.pytorch.org/docs/2.15/generated/torch.cuda.memory.reset_peak_memory_stats.html (accessed 2026-11-24)

[20] PyTorch contributors. "torch.cuda.Event" (`enable_timing`, `elapsed_time`, `synchronize`), PyTorch 2.15 docs. https://docs.pytorch.org/docs/2.15/generated/torch.cuda.Event.html (accessed 2026-11-24)

[21] PyTorch contributors. "torch.nn.BCEWithLogitsLoss" (`pos_weight`, recall/precision trade-off), PyTorch 2.15 docs. https://docs.pytorch.org/docs/2.15/generated/torch.nn.BCEWithLogitsLoss.html (accessed 2026-11-24)

[22] MLCommons. "MLPerf Inference Rules" (scenarios, 600 s duration and minimum query counts, deterministic RNG, quality targets, timed vs untimed preprocessing, caching prohibitions). https://github.com/mlcommons/inference_policies/blob/master/inference_rules.adoc (accessed 2026-11-24)

[23] Wightman, R. et al. "PyTorch Image Models (timm)" README, release 1.0.31 noted 2026-11-03 (model families including ResNet/ResNeXt, ResNet-RS, ECA/SE, ConvNeXt/V2, EfficientNet/V2, RegNet, DenseNet, Swin/V2, DeiT, ViT, CoAtNet, MaxViT, FastViT, DINOv2/v3, CLIP and SigLIP 2 encoders; pretraining-data and licence notes; `forward_features` / `reset_classifier` API). https://github.com/huggingface/pytorch-image-models (accessed 2026-11-24)

[24] Oquab, M. et al. "DINOv2: Learning Robust Visual Features without Supervision." arXiv:2304.07193v2, 2023/2024. https://arxiv.org/abs/2304.07193 ; full text https://arxiv.org/html/2304.07193v2 (accessed 2026-11-24)

[25] Hugging Face team. Model card `facebook/dinov2-base` (card authored by HF, not the DINOv2 team; no fine-tuned heads; linear layer on `[CLS]`). https://huggingface.co/facebook/dinov2-base (accessed 2026-11-24)

[26] Siméoni, O. et al. "DINOv3." arXiv:2508.10104, 2025. https://arxiv.org/abs/2508.10104 ; full text https://arxiv.org/html/2508.10104v1 (accessed 2026-11-24)

[27] Meta AI. "Model Card for DINOv3" (official repository card; frozen-backbone use; fine-tuning as last resort; reported evaluation table). https://github.com/facebookresearch/dinov3/blob/main/MODEL_CARD.md (accessed 2026-11-24)

[28] Radford, A. et al. "Learning Transferable Visual Models From Natural Language Supervision." arXiv:2103.00020, 2021. https://arxiv.org/abs/2103.00020 (accessed 2026-11-24)

[29] OpenAI. Model card `openai/clip-vit-base-patch16` on Hugging Face (adapted from OpenAI's card; task-specific testing warning; linear probes may underestimate; softmax usage). https://huggingface.co/openai/clip-vit-base-patch16 (accessed 2026-11-24)

[30] Tschannen, M. et al. "SigLIP 2: Multilingual Vision-Language Encoders with Improved Semantic Understanding, Localization, and Dense Features." arXiv:2502.14786, 2025. https://arxiv.org/abs/2502.14786 ; full text https://arxiv.org/html/2502.14786v1 (accessed 2026-11-24)

[31] Google. Model card `google/siglip2-base-patch16-224` on Hugging Face. https://huggingface.co/google/siglip2-base-patch16-224 (accessed 2026-11-24)

[32] Hugging Face. "SigLIP2" model documentation, transformers v5.24.0 (sigmoid on logits, prompt template, lowercase text, `max_length=64`, NaFlex vs FixRes, embedding normalisation). https://huggingface.co/docs/transformers/en/model_doc/siglip2 (accessed 2026-11-24)

[33] LeVine, W., Pikus, B., Raja, P. & Amat Gil, F. "Enabling Calibration In The Zero-Shot Inference of Large Vision-Language Models." arXiv:2303.12748v4, 2023. https://arxiv.org/abs/2303.12748 (accessed 2026-11-24)

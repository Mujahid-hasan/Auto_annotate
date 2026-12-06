# Spec — Model Comparison: binary classifier backbone benchmark

> Date: 2026-11-25 · Status: ready for agent · Repo: `G:/Project/Insite/Auto_annotate`
>
> Companion evidence: `CONTEXT.md`, `docs/adr/0002-class-discrimination-at-proposal-time.md`,
> `DEEP_RESEARCH_backbone-benchmark-metrics.md`,
> `DEEP_RESEARCH_classifier-design-and-comparison-strategy.md`,
> `DEEP_RESEARCH_current-classifier-baseline.md`, `docs/REMOTE_SERVERS.md`.

## Problem Statement

The production per-class binary classifier is a torchvision ResNet-18 with a single
512→2 head, weighted cross-entropy and a best-validation-accuracy checkpoint rule. The
owner wants to know which backbone should replace it, but there is no way to compare the
~40 candidate backbones fairly on the same grouped data: the existing trainer cannot
express timm/Hugging Face backbones or frozen linear probing, its dataset builders use
three different split policies, and it records no PR-AUC, calibration, latency or VRAM.
Results from crop verification and whole-frame annotation must not be conflated with the
model-comparison path (`CONTEXT.md`). A local dashboard owned by another chat needs a
stable, read-only feed of both final results and in-flight progress. Without a frozen
protocol, a "winner" would be an artefact of split, negatives or recipe rather than of
the backbone.

## Solution

A class-agnostic benchmark harness in this repository that builds one frozen,
site/camera-grouped split and one frozen model-independent negative set for the chosen
class (excavator first); runs linear probing on all ~40 backbones, then full
fine-tuning / parameter-efficient adaptation on an eight-model shortlist; applies one
frozen primary recipe to every primary row and a labelled secondary tuned recipe to the
shortlist; computes the full 21-column metric set with pinned estimators over three
seeds; and writes an authoritative results JSON plus an atomically-updated in-flight
progress JSON under a class-keyed reports directory. The decision it supports: pick the
best backbone under the frozen primary recipe within the measured latency/VRAM budget,
with the secondary table showing each shortlisted model's ceiling.

## User Stories

1. As the owner, I want a fair comparison of ~40 backbones on excavator crops, so that I can choose a replacement for the current ResNet-18.
2. As the owner, I want the baseline row labelled "current baseline: ResNet-18", so that ResNet-50 is not mistaken for it.
3. As the owner, I want one frozen primary recipe used for every backbone, so that the ranking compares architectures rather than recipes.
4. As the owner, I want a separate secondary tuned table, so that I can see each shortlisted model's achievable ceiling without mixing it into the rank.
5. As a benchmark operator, I want linear probing on all backbones first and fine-tuning only on a shortlist, so that compute stays bounded.
6. As a benchmark operator, I want the shortlist configurable, so that DINOv2 and DINOv3 can both be included or dropped later.
7. As an annotation engineer, I want the split grouped by site/camera, so that fixed-camera near-duplicate frames cannot leak across train and test.
8. As an annotation engineer, I want `unjudged` crops excluded entirely, so that no score uses missing human ground truth.
9. As an annotation engineer, I want only on-disk human `good`/`bad` verdicts, so that the label source is explicit and auditable.
10. As an engineer, I want the split id and the group ids recorded with every row, so that a result can be tied to one exact split.
11. As an engineer, I want one model-independent negative set built once at seed 1337, so that every backbone sees the same negatives.
12. As an engineer, I want the structured mixed negatives only as a labelled secondary ablation with look-alikes picked by the baseline and then frozen, so that model-dependent negatives cannot contaminate the primary comparison.
13. As a benchmark operator, I want three seeds with per-seed values and mean ± std, so that spread is visible rather than hidden.
14. As a reviewer, I want no p-values or "significant" claims at three seeds, so that the report does not overclaim.
15. As a reviewer, I want paired AP deltas against ResNet-18 per seed, so that improvement is measured against what is actually deployed.
16. As a reviewer, I want AP computed with one pinned estimator and the test prevalence printed beside it, so that a chance level of ≈prevalence is interpretable and rankings are reproducible.
17. As a reviewer, I want ROC-AUC kept as a secondary column, so that I can see ranking independent of prevalence.
18. As a reviewer, I want precision, recall, specificity, F1, balanced accuracy and MCC at one validation-fixed threshold, so that the decision layer is comparable.
19. As a reviewer, I want the raw TP/FP/FN/TN counts pooled and per site, so that degenerate confusion matrices and site-specific failures are visible.
20. As a reviewer, I want Brier score and ECE with a stated bin count, so that probability quality is reported without letting ECE become a ranking criterion.
21. As an operator, I want latency p50/p90/p99 with CUDA events, warmup and flags declared, so that timing is valid and the tail is visible.
22. As an operator, I want throughput measured in a stated large-batch regime, so that single-image latency and throughput are not confused.
23. As an operator, I want peak allocated VRAM and reserved VRAM reported separately, so that allocator cache is not mistaken for the live working set.
24. As an engineer, I want checkpoint SHA-256, library versions and the command recorded per row, so that every number has provenance.
25. As an engineer, I want the harness class-agnostic through a class argument and dataset root, so that a future class can be compared with the same protocol.
26. As the owner, I want the excavator dataset to mirror the existing folder convention, so that the existing ingest patterns can be reused.
27. As a dashboard owner, I want final results at a class-keyed reports path with the agreed shape, so that my reader has a stable contract.
28. As a dashboard owner, I want in-flight progress in a separate atomically rewritten file explicitly labelled as not scored, so that partial rows are never presented as results.
29. As a dashboard owner, I want a status enum on progress, so that dashboard actions which start or release a GPU server can be disabled during a run.
30. As an operator, I want to be told before every GPU launch, so that the one-operator rule on the GPU box is respected.
31. As an engineer, I want writes allowed on `muja`'s account only and `miraz` strictly read-only, so that production repositories stay untouched.
32. As an engineer, I want a dry-run CLI seam that needs no GPU, so that the harness can be tested locally with a synthetic fixture.
33. As a reviewer, I want each ticket implemented test-first and then reviewed on two axes, so that quality is enforced before a commit.
34. As the owner, I want commits limited to files the ticket owns, so that unrelated work is never swept into a commit.
35. As a future researcher, I want the protocol and the decision recorded, so that the same comparison can be repeated for another class without re-deriving it.
36. As the owner, I want the model-comparison path kept separate from crop verification and whole-frame annotation, so that a number from one path is never used as evidence about another.
37. As an operator, I want GPUs released automatically when a run completes, fails, or the chat is interrupted, so that no GPU is left occupied by an abandoned task.
38. As a dashboard owner, I want a release-proof artifact per run, so that the dashboard can confirm the GPUs were actually freed before another operator starts.

## Implementation Decisions

- The harness lives in this repository as a command-line tool. It does not modify the
  production repository on the GPU box, the web app, or the dashboard's files.
- The tool is data-driven: class name and dataset root are arguments, class folder names
  and label names come from the dataset/config, and no label name is hardcoded.
  Excavator is the first validation instance.
- Dataset convention mirrors the existing per-class folders with `annotations.json`,
  crop directories for `good` and `bad`, and YOLO labels. `unjudged` never enters the
  dataset.
- Exactly one frozen split, grouped by site/camera, is built before any run. Its id and
  group ids are recorded. The decision threshold and any temperature are fitted on
  grouped validation only; the test split is never used for a choice.
- The frozen negative set is the plain rule: other-class boxes at 1.5× positives plus
  bad labels, built at seed 1337, then stored unchanged. Structured mixed negatives
  are a separate, labelled secondary ablation with look-alikes chosen once by the
  baseline and then frozen.
- Backbone registry covers torchvision, timm and Hugging Face encoders, with a frozen
  linear-probe path and a fine-tune path. The default head is one linear layer; the
  secondary table searches one versus two layers and LP versus FT on the shortlist only.
- Primary recipe is the observed production recipe verbatim: eight epochs, batch 64,
  AdamW at 1e-4, weighted cross-entropy, 224 px letterbox, rotation 6°, horizontal flip
  0.5, colour jitter 0.45, blur 0.35, sharpness 0.30, validation fraction 0.15.
  Every deviation belongs to the labelled secondary table.
- Shortlist for fine-tuning: ResNet-18 as the baseline row (not a candidate), ResNet-50,
  ConvNeXtV2-Tiny, EfficientNetV2-S, Swin-T, DINOv2 ViT-B LP, DINOv3 ViT-B LP and
  SigLIP2 B/16 LP.
- Three seeds per row. Numeric columns aggregate as mean ± std; thresholds and
  early-stopping epochs are shown per seed, never averaged.
- The full 21-column metric set is implemented. AP is scikit-learn
  `average_precision_score` (step AP) with library version recorded; trapezoidal AUPRC
  is never mixed into the same ranking column. No significance claims at n = 3.
- Two result tables are published separately and never merged. This is recorded in
  `docs/adr/0003-primary-and-secondary-result-tables.md`.
- Final results are written under a class-keyed reports directory as `results.json`
  with `schema_version`, class, generation time, status, recipe, split id, baseline
  identity, rows with metrics and provenance, PR curves, confusion matrices, latency
  percentiles and VRAM. Additive provenance fields include harness commit, command,
  CUDA/cuDNN versions, seed count, prevalence, per-seed thresholds, group ids and
  metric estimators. This path and shape are the agreed reader contract.
- In-flight progress is written to a separate `progress.json` in the same directory,
  rewritten atomically, carrying status (`running`/`complete`/`failed`), current model,
  adaptation, seed and epoch counters, stage, timestamps, ETA, partial metrics and
  checkpoint hash. It is explicitly not a scored result.
- Execution is on `muja`'s account on the GPU box only, using GPUs 1–4; GPUs 0 and 5
  belong to another operator. Writes stay in a dedicated scratch area under that
  account. Every launch requires an explicit go-ahead from the owner, announced in
  advance. `miraz`'s account, the web app on port 8090, and the production repositories
  are strictly read-only.
- GPU release is fail-closed in a finally-style path covering completion, failure,
  cancellation and chat interruption. A run releases only resources it started, verifies
  that its GPUs are idle and its port is closed, writes a release-proof artifact with the
  exit reason, and exits non-zero if release cannot be verified. The existing safe-run
  wrapper is the prior art for this pattern; do not invent a second mechanism.
- Testing uses one seam: the command-line tool with a dry-run mode against a committed
  synthetic fixture, exercised as a subprocess.

## Testing Decisions

A good test asserts external behaviour only: the files the tool writes, the JSON schema
and invariants inside it, and the exit status. It does not import or assert private
functions, and it does not require a GPU or a network. Tests use the existing `scripts/`
plus `tests/` seam: `conftest.py` already puts `scripts/` on the import path, and prior
art calls a CLI as a subprocess and compares committed artifacts (`test_score_seam.py`,
`test_run_safety.py`, `test_scoring.py`). The GPU release path is tested on all exit
paths — completion, failure and interruption — with the proof artifact and the
verification verdict asserted externally, and with a case proving a server the run did
not start is never stopped.

Modules/behaviours covered through that seam: dataset assembly excludes `unjudged` and
keeps groups disjoint; one frozen negative set is reused across rows; the final JSON has
the agreed shape and all 21 metric columns for every seed; primary and secondary rows
are labelled and never ranked together; the baseline row is ResNet-18; progress JSON is
valid at every rewrite and labelled in-flight; and dry-run performs no remote writes.
The full relevant test suite is run before any completion claim.

## Out of Scope

- Editing the dashboard specification, dashboard code or `test_dashboard_*` files; those
  belong to another chat. No writes to the web app on port 8090.
- Any write to `miraz`'s account, `~/ai-research`, or the repository on `muja` used by
  the VLM verification service; GPU launches without explicit owner go-ahead.
- Crop verification, whole-frame annotation, detector training, and the earlier person
  test. Results from those paths are never mixed into this comparison.
- Mixer and telehandler as comparison classes in this spec (the harness must accept
  them later, but the first run is excavator only).
- From-scratch training, LoRA/adapters, large head-search grids, statistical significance
  testing at three seeds, and accuracy as a headline metric.
- Publishing the spec to the issue tracker and creating tickets; those are separate,
  explicitly authorised steps.

## Further Notes

- The owner will download the excavator dataset into the conventional per-class folder
  before any real run. Until then only dry-run work is possible.
- Final results live at the class-flexible path `reports/model_comparison/<class>/results.json`;
  the first instance is `reports/model_comparison/excavator/results.json`. Progress uses
  `progress.json` beside it. The other chat owns the reader.
- The two-table decision is recorded in `docs/adr/0003-primary-and-secondary-result-tables.md`.
- Fail-closed GPU release follows the existing safe-run wrapper and its tests rather than
  a new bespoke mechanism; an interrupted chat must still leave the GPUs idle with proof.
- The primary table picks the winner; the secondary table is illustrative only. A change
  to the primary recipe invalidates previous comparisons and must be treated as a new
  experiment.
- Context hygiene: keep the grilling, spec and ticket creation in one unbroken context
  window; start each implementation ticket in a fresh session from its ticket.

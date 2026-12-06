# Spec: Small-Scale Three-Class Whole-Frame Annotation Experiment

## Problem Statement

The owner wants to know whether the VLM Annotator can produce useful bounding boxes for three relevant classes — telehandler, mixer (`concrete_mixer_truck`) and person — from a full construction-site image, and how good it is at each class. The current pipeline is single-class: its scripts pin one target and one discriminator file, and the reference data for the three classes lives in three separate, non-overlapping collections. A number from one class cannot be pooled with another, and a prediction on a frame where that class was never annotated cannot be scored as accuracy. The experiment must stay small, use only references that already exist, and back every claim with measured metrics and raw results.

## Solution

Run a bounded **whole-frame annotation** experiment (one of the three work paths in the project glossary — distinct from crop verification and model comparison). Generalize the existing proposal → verification → scoring recipe to take a per-class target and discriminator config, then run it on two frame sets:

- **66 shared frames** where both telehandler and mixer have a human `good` box — these give a real reference for two classes on the same image.
- **66 person frames** drawn from the fully-judged person frames that have at least one human-drawn `good` person box — these give a real reference for person, the class the owner identified as the main challenge.

On each frame, the Annotator proposes boxes for all three target classes from tiled full frames. The Verifier runs a per-class feature question on each candidate. Scoring uses an explicit label state per image × class (`present`, `verified absent`, `unannotated`): a class is scored only where a reference exists; elsewhere its boxes are reported as **unscoreable drawn counts** in a separate, clearly labelled table. No new human annotation is created. All three classes get measured per-class results from data the owner already has.

## User Stories

1. As the owner, I want a small-scale three-class whole-frame annotation experiment, so that I can judge the approach before committing GPU time to a corpus run.
2. As the owner, I want the experiment to stay in the whole-frame annotation work path, so that its numbers are not confused with crop-verification or model-comparison numbers.
3. As the owner, I want the 66 shared mixer+telehandler frames used as the two-class reference, so that two classes are scored on the same image.
4. As the owner, I want 66 frames from the verified person collection used as the person reference, so that the main challenge has a measured result.
5. As the owner, I want no new annotation work, so that the experiment uses only references that already exist.
6. As the owner, I want person boxes on the shared frames reported as unscoreable drawn counts, so that an unmeasured output is never presented as accuracy.
7. As the owner, I want mixer and telehandler boxes on the person frames reported as unscoreable drawn counts, so that the same rule applies in both directions.
8. As the owner, I want an explicit label state for every image × class, so that `unannotated` classes are excluded from scoring rather than silently treated as negatives.
9. As the owner, I want `verified absent` distinguished from `unannotated`, so that a wrong box on a verified-absent frame counts as a false accept.
10. As the owner, I want detection and naming reported separately for each class, so that a box on the right object with the wrong class is not hidden by a single recall number.
11. As the owner, I want bar B1 (miss recovery) reported per class, so that coverage is visible for each class independently.
12. As the owner, I want bar B2 (false accept) reported per class, so that the precision bar is not diluted by pooling.
13. As the owner, I want precision of the accepted set reported per class, so that the cost of a wrong accept is visible.
14. As the owner, I want a per-class confusion table, so that cross-class errors are visible even without an interference A/B.
15. As the owner, I want IoU reported as a distribution with the matching threshold stated, so that box quality is not reduced to a single pass/fail flag.
16. As the owner, I want bootstrap confidence intervals on every reported rate, so that small-sample numbers are not read as point truths.
17. As the owner, I want calibration error measured, so that confidence values can be trusted or explicitly distrusted.
18. As the owner, I want prompt-sensitivity dispersion measured, so that a wording change cannot silently alter the result.
19. As the owner, I want tokens, wall-clock time and cost recorded per frame, so that the expense of each class is known.
20. As the owner, I want parse rate, finish reasons and tile accounting recorded, so that a failed request can never be mistaken for an empty frame.
21. As the owner, I want prompt and discriminator hashes stored with each raw row, so that every number is tied to the exact text that produced it.
22. As the owner, I want box geometry (model area ÷ human area, containment) recorded, so that box quality beyond IoU is visible.
23. As the owner, I want per-class bar charts, a confusion heatmap and precision-recall curves, so that the result can be read at a glance.
24. As the owner, I want an editable source file alongside every chart delivered as an image, so that the figure can be corrected later.
25. As the owner, I want a 20-frame-per-class pilot on disjoint frames used only for prompt and threshold tuning, so that tuning cannot contaminate the reported result.
26. As the owner, I want the run to fail closed on any tile that gets no reply, so that a dead server cannot produce phantom empty frames.
27. As the owner, I want a per-frame checkpoint and resume, so that a restart continues from the last complete frame.
28. As the owner, I want the target and discriminator config selectable per run, so that the recipe is one generalised pipeline rather than three copies.
29. As the owner, I want a person discriminator config drafted from the glossary's person definition, so that the new class has the same hash-locked treatment as the other two.
30. As the owner, I want raw JSONL kept locally and a tracked results document generated from it, so that narrative claims are traceable to raw evidence.
31. As the owner, I want the experiment tracked as a GitHub issue, so that the work and its decisions are visible in the project tracker.
32. As the owner, I want the scorer's command-line boundary tested with small fixed fixtures, so that metric logic is verified without a GPU.
33. As the owner, I want a byte-for-byte regression of a committed scoring baseline, so that a change to the scorer cannot quietly alter old numbers.
34. As the owner, I want failure examples retained as inspectable images, so that I can judge errors by eye as well as by metric.
35. As the owner, I want the unscoreable drawn-count table to name the class and frame set explicitly, so that it cannot be mistaken for the scored table.
36. As the owner, I want front-end loader excluded from this experiment, so that the scope stays at three classes.
37. As the owner, I want the classifier verification stage left out of this experiment, so that the annotation result stands on its own.
38. As the owner, I want no interference A/B claim, so that I am not told a comparison was made when it was not.
39. As the owner, I want the glossary's person definition and site context carried into the configs, so that the experiment uses the vocabulary we agreed.
40. As the owner, I want the results to say plainly which classes were scored on which frames, so that the experiment can be reproduced.

## Implementation Decisions

- **Generalise the target selection.** The proposal, verification, scoring and adjudication stages currently pin one class target and one discriminator file. They will take a per-run target and a per-class discriminator config path. One recipe serves all three classes.
- **Per-class discriminator configs.** Each target class gets its own config with a label menu, an ordered decision procedure and a feature question. The telehandler config is already owner-approved and hash-locked; the mixer config derives from the existing class definition; the person config is drafted from the glossary person definition — identifiable head, clearly visible helmet, hand or leg; a high-vis vest alone is not enough; partial figures count; the class is intentionally permissive because downstream classifier and human review remove false accepts.
- **Model-facing text is hash-locked.** Every raw row carries the prompt and discriminator hashes, as in the existing run records.
- **Fixed tiling recipe.** Full frames are cut into tiles at the existing measured configuration (1024 px tiles, 2× upscale, NEAREST resampling, overlap 0.2), proposals are NMS-merged, and the measured box expansion is applied after NMS. This recipe is not re-swept in this experiment.
- **Per-class verification.** The Verifier answers the class's feature question on a padded crop; the verdict is computed from the answers. The verifier stage covering all three classes is in scope; the separate classifier stage is not.
- **Label-state loader.** The scorer reads the dataset annotations into a per-image × per-class state map (`present`, `verified absent`, `unannotated`) before matching any proposals. Predictions on `unannotated` classes are excluded from scoring and counted separately; predictions on `verified absent` classes are scored as false accepts.
- **Two frame sets.** The scored sets are the 66 shared frames with a `good` box in both vehicle classes, and 66 person frames selected from the fully-judged person frames with at least one human-drawn `good` box. No frame is added or annotated for this experiment.
- **Matching and metrics.** IoU-based pairing at a stated threshold; detection and naming reported separately; B1, B2, precision and confusion counts per class; bootstrap intervals at the frame level; calibration error and prompt-sensitivity dispersion; box geometry relative to the human box.
- **Run-level telemetry.** Tokens, latency, cost, parse rate, finish reasons, tile accounting and hashes are written per frame alongside the proposals.
- **Fail-closed and resumable.** A tile with no reply is an error that aborts the frame; the scorer asserts that every tile was accounted for. A completed frame is a checkpoint; a restart resumes from there.
- **Pilot separation.** A 20-frame-per-class pilot on frames disjoint from the scored sets fixes wording and thresholds; those frames never appear in the reported result.
- **Reporting split.** A tracked results document holds narrative, per-class metrics, uncertainty and charts; raw JSONL and inspect imagery stay local. Charts delivered as images get an editable source file in the project's figure format.
- **Out-of-scope vocabulary.** The glossary terms *Proposal*, *Claim*, *Candidate*, *reference set*, *Detection* vs *naming*, *category C*, *unscoreable drawn counts* and *site context* are used as defined; the term "ground truth" is avoided.

## Testing Decisions

- **What makes a good test:** it checks external behaviour through the scorer's command-line boundary using small fixed fixtures, never internal functions or implementation details; it is deterministic and needs no GPU; it fails on a wrong metric rather than on a changed internal shape.
- **The single seam:** the scorer command-line boundary — raw proposal and verification JSONL plus per-class config in, metrics and results tables out. This is the highest existing seam and the only automated test seam; the GPU-side run is an integration exercise on the 66+66 frames, not a unit-tested seam.
- **Modules covered by tests:** the scorer's target/config selection, label-state filtering, IoU-based pairing, per-class B1/B2 and precision computation, unscoreable drawn-count separation, bootstrap interval generation, and hash stamping in the output rows.
- **Prior art:** the existing score-seam regression re-scores a committed baseline in an isolated directory with a fixed date and requires byte-identical output; the same pattern will be reused for the three-class scorer. An additional regression will assert that an `unannotated` class contributes only to the drawn-count table and never to B2, and that a `verified absent` prediction does contribute to B2.

## Out of Scope

- Front-end loader class, and any class beyond the three targets.
- The classifier verification stage and the real-field modes (images with existing predictions or labels, and completely new field images).
- An interference A/B comparing single-class prompts with the three-class prompt; the experiment reports three-class behaviour only.
- A corpus-scale run over all downloaded frames; this is a 66+66 frame experiment.
- New human annotation of any kind, including frame-complete reference drawing and adjudication of person proposals.
- Blind-spot measurement and the "did it miss an unlabelled person?" question, which remain explicitly unmeasured without a frame-complete reference.
- Tiling, overlap, upscale and resampler sweeps; the measured recipe is fixed.
- SAM-based box refinement, detector replacement, and detector training or fine-tuning.
- Publication of raw JSONL or inspect imagery to version control; raw evidence stays local.

## Further Notes

- External methodology evidence is recorded in two documents under the verification docs: one covering multi-class evaluation label states and scoring rules, one covering related work and measurement practice. Both are inputs to this spec, not instructions to implement their entire contents.
- The project glossary now defines the *Person (class)* and *Site context* terms. Site context — apparent size follows camera distance and people tend to appear in small groups — is noted for later use and is deliberately not part of this experiment's scoring.
- ADR-0001 (vLLM-based verification system) and ADR-0002 (class discrimination at proposal time, including the feature-question amendment) remain in force; this spec extends both to three classes rather than overturning them.
- The 66-frame person set is drawn from the 492 fully-judged person frames that contain at least one human-drawn `good` box; the selection rule and the exact frame list must be recorded in the results document.
- The drawn-count table is not a performance metric. It exists so that unmeasured outputs are visible without being mistaken for accuracy.

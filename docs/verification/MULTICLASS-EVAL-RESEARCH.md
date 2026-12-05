# Multiclass VLM evaluation — methodology research, 2026-11-24

External evidence only. Nothing here repeats our own dataset scan. Every claim is
traced to the source that owns it: benchmark papers, official evaluation
documentation, or official evaluation code.

---

## VERDICT

**Conditionally sound, with one invalidating scoring rule and one under-specified
annotation step.** Steps 4 and 5 are broadly aligned with official practice;
steps 1 and 2 are methodologically legitimate only if restated precisely; step 3
is a recognized annotation pattern but too weak as written.

The invalidating issue: step 1 says to discard the model's other-class
predictions on class-verified frames. That is correct *only* for classes that are
genuinely **unannotated** on those frames; it is wrong for classes **verified
absent** there, and it makes cross-class confusion unmeasurable by construction.
The stated goal — does the VLM handle several classes in one image — can then
only be answered on the 176 shared frames. So the "three-class" experiment is a
small-subset experiment, not a whole-corpus one, and it must be reported as such.

Fix: build an explicit per-image × per-class label state (present / verified
absent / unannotated / present-but-not-exhaustive); keep step 1 only for
truly unannotated classes; make the person top-up exhaustive and independently
verified on the shared subset; and run a single-class prompt control alongside
the three-class prompt so prompt interference is measured rather than assumed.

---

## 1. Per-class scoring on class-specific frames is an accepted design

The authoritative precedent is LVIS's *federated dataset*. It is built as a union
of single-class datasets, each guaranteeing exhaustive annotation of its class,
and the paper states the evaluation rule verbatim: "The evaluation oracle only
judges the algorithm on a category *c* over the subset of images in which *c* has
been exhaustively annotated; if a detector reports a detection of category *c*
on an image *i* ∉ *P_c* ∪ *N_c*, the detection is *not* evaluated" (LVIS, §2.2
"Federated Datasets", [arXiv:1908.03195](https://arxiv.org/abs/1908.03195)). The
same source requires a **negative set** *N_c* of images in which the category is
verified absent; *P_c* ∪ *N_c* together is what permits standard COCO-style AP.
Open Images states the same rule operationally: "all unannotated classes are
excluded from evaluation in that image. If a detection has a class label
unannotated on that image, it is ignored. Otherwise, it is evaluated... All
detections with negative image labels are counted as false positives" (Open
Images Challenge, "Handling non-exhaustive image-level labeling",
[official evaluation doc](https://storage.googleapis.com/openimages/web/evaluation.html)).
The official LVIS evaluator implements exactly this filter, with a comment that
it discards detections for categories "not present in gt and not present in the
negative list" so the detector "is not penalized for categories about which we
don't have gt information" (`lvis/eval.py`, `_prepare`,
[github.com/lvis-dataset/lvis-api](https://github.com/lvis-dataset/lvis-api/blob/master/lvis/eval.py)).

Two documented limits matter here. First, **confusion is invisible when the
other class has no label state**. Per the rules above, a "mixer" prediction on a
person-only frame is either ignored (mixer unannotated) or a false positive
(mixer verified absent) — but if we never record which, the event cannot be
scored at all. Second, **vanilla COCO evaluation is not valid on partially
annotated data**: `cocoeval.py` matches detections only within an
(image, category) pair and treats every unmatched, non-ignored detection as an FP
in `accumulate()` (`fps = dtm==0 and dtIg==0`), because COCO assumes all
categories are exhaustively annotated in all images (COCO API,
[`pycocotools/cocoeval.py`](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py);
that exhaustiveness assumption is stated explicitly in LVIS §1.1 "COCO"). We must
therefore emulate LVIS/Open Images filtering, not call the stock COCO scorer on
the union of our single-class datasets.

## 2. Top-up annotation of one class on verified frames is legitimate

Open Images' annotation process does exactly this: "For each positive
image-level label in an image, every instance of that object class in that image
is annotated with a ground-truth box" (Open Images, "Handling non-exhaustive
image-level labeling", op. cit.). LVIS's pipeline does it in two separate stages:
"Exhaustive Instance Marking" asks annotators to "mark all other instances of
the same category", and "Full Recall Verification" asks up to five annotators
whether any instance remains unsegmented, requiring four to agree before the
frame is accepted (LVIS §3.1, stages 2 and 5). Negative labels are a separate,
explicit stage: sample images, ask up to five annotators whether the category
appears, and reject the image if **any** annotator says it does (LVIS §3.1,
"Negative Sets, Stage 6").

So "a human marks every person on a subset" is a recognized pattern — but three
conditions are missing as written: (a) recording *zero* persons as a verified
negative, not as an empty annotation; (b) an exhaustiveness check, because LVIS
§2.3 "Non-Exhaustive Annotations" says that when `e_i^c` is false, false positives
for that class are **not** counted while recall still is — an unrecorded
exhaustiveness flag silently changes the metric; and (c) verification beyond one
pass, given the five-annotator/three-of-five agreement standard above. Also note
that "only bad boxes" is not equivalent to verified absence: negative labels
must assert the class does not appear, not merely that previously proposed boxes
were rejected.

## 3. Report per-class; never use a pooled number as the headline

All three benchmarks report per-category AP and define the summary as a mean over
categories: Open Images computes "AP... for each of the 500 classes" and "final
mAP is computed as the average AP over the 500 classes" (op. cit., "Aggregating
AP over classes"); COCO's `_summarize()` takes `np.mean(s[s>-1])` over the category
axis and assigns −1 to categories with no GT, so absent categories are excluded
(`cocoeval.py`, op. cit.); LVIS uses COCO AP with additional rare/common/frequent
bins (`APr/APc/APf`, LVIS §2.3; `lvis/eval.py`, `summarize()`). So per-class B1/B2
in step 4 is right.

But the pooled mean is not innocuous. LVIS deliberately withholds per-category
AP: "given that tail categories are rare, there will be few examples for
evaluation in some cases, which makes per-category AP unstable" and "by averaging
over a large number of categories, the overall category-averaged AP has lower
variance" (LVIS §2.3). With three classes, averaging buys almost none of that
variance reduction. LVIS's own subsampling study found that positive sets as
small as five increase variance, though the 1st-to-3rd-quartile gap stayed under
2% absolute, and concluded that "including smaller evaluation sets for each
category is viable for evaluation" (LVIS §4.3 "Federated Dataset Simulations").
Translation: a small adjudicated subset is defensible, but it must be reported
with frame-level uncertainty (e.g. bootstrap intervals), not as point estimates.

## 4. VLM-specific pitfalls with primary-source support

**Prompt competition is real and measurable.** Grounding DINO notes that
concatenating category names "introduces unnecessary dependencies among
categories, especially when the input text is a concatenation of multiple
category names in an arbitrary order... some unrelated words interact during
attention"; their fix (attention masks blocking cross-category attention,
"sub-sentence" representation) gave +0.5 AP on LVIS (Grounding DINO, §3.4 and
§4.5, [arXiv:2303.05499](https://arxiv.org/abs/2303.05499)). OWL-ViT likewise
processes each text query as a *separate* token sequence rather than combining
them, and notes that single-text-query formulations "limit the number of object
categories that can be processed per forward pass" (OWL-ViT, §3.1 and §2,
[arXiv:2205.06230](https://arxiv.org/abs/2205.06230)). The single three-class
prompt is therefore a treatment, not a neutral delivery mechanism. OWL-ViT also
ensembles predictions over seven CLIP prompt templates at test time and shows
that no prompting costs up to −10.2 points on one metric (§4.3; Appendix A1.9
"Prompting"), so prompt wording must be fixed and reported, ideally ensembled.

**Class imbalance and absent-object FPs.** LVIS §4.3 measured AP falling ~2%
absolute as the negative:positive image ratio grew with fixed positives.
OWL-ViT responds by adding randomly sampled "pseudo-negatives" until each image
has at least 50 negative categories (§3.2; Appendix A1.5 "Random Negatives").
Open Images counts every detection on a negatively labelled image as an FP
(op. cit.). Our design currently has no negative labels for person on the two
vehicle datasets and no negative labels for either vehicle on person frames, so
absent-object false accepts for the adjudicated class are scoreable only on the
subset where all three label states exist.

**Small positive sets bias.** LVIS §4.3 reports an "upward bias in AP appears"
with small positive sets, investigated in Appendix C.2 of the same paper. Treat
impressive small-subset numbers as suspect until checked against a larger set.

## 5. Minimum changes

1. Replace step 1 with a label-state rule: ignore other-class predictions only
   on frames where that class is *unannotated*; score them as FPs where it is
   *verified absent*; record both states explicitly.
2. Restrict the multi-class claim to the adjudicated subset; state plainly that
   single-class frames test per-class recall/precision only.
3. On the subset, adjudicate all three classes for label state, mark *every*
   person (zero included), record an exhaustiveness flag, and add one
   verification pass.
4. Run two prompt conditions on the identical frames — one class per pass vs all
   three in one pass — with identical wording and threshold; the difference is
   the multi-class-interference result.
5. Keep B1/B2 per class; add a per-class confusion table and bootstrap intervals.
   If a single summary is required, show it beside the per-class values with an
   explicit small-sample caveat.
6. Use the 20-frame pilot only to fix prompt wording and thresholds; draw the
   reported numbers from frames not used for that tuning.

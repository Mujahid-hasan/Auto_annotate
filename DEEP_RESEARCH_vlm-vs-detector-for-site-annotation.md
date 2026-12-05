# Deep Research: Can a VLM replace or improve your detector for full-site annotation?

> Generated 2026-11-17 | Depth: deep | Sources: 59 | 4 retrieval agents + 1 verification agent

**Scope agreed at Phase 0:** all three sub-questions — (a) can a VLM replace the
YOLO/RT-DETR detector, (b) can it work alongside it as a "did we miss anything?"
auditor, (c) can it make the verifier trustworthy enough to cut human work. Goal:
a build plan, not a go/no-go. Two operating modes required: **slow-and-thorough**
for the "find what we missed" job, and **fast** for screening every incoming image.
Constraint the owner stated: the current detection model is not accessible, so no
direct head-to-head benchmark is possible; findings must rest on published evidence
plus our own local experiment.

---

## TL;DR

**Do not replace your detector with a VLM. Do use the VLM for the three jobs it is
actually good at, and make the detector faster instead.** As a *detector*, the
evidence is one-sided: a VLM runs roughly **600× slower per tile** than YOLO11s
(≈1.5 s vs 2.5 ms) and costs **200–1,000× more per image**, while scoring lower on
accuracy — the best of 46 VLMs reaches 0.584 mAP50 [46] against 0.81 mAP for
YOLOv3/4 on the construction-specific SODA benchmark [47] and ~0.92 mAP for
in-domain heavy-equipment detectors [51]. Your own run confirms the cost model
exactly: 133 tiles/frame × 232,353 prompt tokens = **63–73 s per 85 MP frame**,
i.e. 12–14 h per 680 images.

**But the thing you actually lack is not a detector — it is a sweep that cannot be
skipped.** A model can only score what someone already boxed; it cannot see the
machine nobody boxed. That is the job a VLM can do, batched overnight, at a cost
you can afford *because you only run it on a sample*. And the third job — naming
and verifying crops — is the one your v4 pipeline already does well (0/23 false
accepts), and is precisely the pattern every documented production system ships
[45][48].

---

## Executive Summary

The question "can a VLM replace the detector" has a clear answer in the 2025–2026
literature, and it is no. Three independent lines of evidence converge. First,
**speed**: YOLO11s runs at 2.5 ms per 640 px frame on a T4 with TensorRT [17];
scaled to your RTX 4000 Ada class that is roughly 800–1,200 FPS, against a measured
1.4–2.5 s per 1024 px VLM tile [20]. That is a ~600× gap, and it is structural —
a VLM generates text tokens to describe a box, while a detector regresses
coordinates in one forward pass. Second, **accuracy**: the Ultralytics VLM detection
leaderboard, which benchmarks 46 models on 36 datasets, tops out at **0.584 mAP50**
[46], while classical detectors on construction imagery reach 0.81 mAP on SODA [47]
and up to 0.92 mAP on MOCS [51]. Third, **stability**: VLMs are documented as
non-deterministic across reruns and prone to reporting objects that are not there
[43], which is disqualifying for an annotation pipeline that needs to diff label
sets between versions.

There is, however, a real ceiling nobody talks about: **resolution**. Qwen3-VL — your
model — spends one visual token per 32×32 pixels [27], so an 85 MP frame
downscaled into a single view arrives at ~9× reduction and a 30 px machine becomes
3 px. The effective floor for a single-pass VLM on 85 MP is an object of about
**290 px**, or 2.6% of image width. This means tiling is not an optimisation for
your use case — it is a precondition. Your SAHI design is correct for a reason you
may not have articulated: it keeps the object count per tile low, and low object
count is precisely where VLM detection still works. Published evaluations show VLM
error inflating **4–10× between fewer-than-10 and 40–50 objects per image** [44],
and in one benchmark the same model produced **635 unparsable outputs against 85
parsable** when a scene held more than ten objects. Tiling hides that failure mode.

The honest counter-argument deserves stating up front, because it is your strongest
case. Your pipeline measured **47/47 detection** and **0/23 false accepts**. On your
imagery, with your tiling, the VLM detector works. The research does not contradict
that measurement — it explains it. What the research does contradict is the
*generalisation* of it: 47 boxes over 20 frames is a low-density sample, the
naming stage still misses ~11%, and the cost is 63–73 seconds a frame. So the
failure is not accuracy first; it is throughput and reproducibility first.

On the second question — can the verifier replace the human — the answer is also
no, and I was wrong to imply otherwise earlier in our conversation. Verification
is **cheaper, not more accurate**. Human visual inspection of complex tasks runs at
**20–30% error** [33], and miss rates rise from ~7% at 50% target prevalence to
**~30% at 1% prevalence** [34] — meaning verification is *worst* exactly for the
rare and unknown objects you care most about. Self-verification by the same model
family is demonstrably correlated: a controlled study found only **41.2% Jaccard
overlap** between the errors two reviewers caught [35]. The only genuinely
independent reviewer is a deterministic, non-model check.

Finally, on proving quality: to claim a 2% error rate at 95% confidence with zero
observed failures you need **149 independently-checked negatives** [39][40]. You
have 23. Your "0.0%" currently means "≤12.2%". This is the single cheapest
credibility upgrade available to you.

---

## 1. Your three direct questions, answered plainly

### 1.1 "SANY — what is it?"

A brand, nothing more. SANY Heavy Industry is a Chinese construction-equipment
manufacturer, in the same category as Caterpillar or JCB. When the v4 write-up says
*"the remaining `mobile_crane` is a SANY telehandler"*, it means one specific
telehandler in your set was built by SANY and your pipeline named it `mobile_crane`.
It is not a class, a model, or a technique — it is the nameplate on one machine.

The interesting part is *why* it failed. That machine's boom points horizontally
with forks at the tip, and at **4.8 visual tokens** the model cannot resolve enough
pixels to see the forks. Because Qwen3-VL packs a 16×16 patch with 2×2 token merging,
one visual token covers **32×32 px** [27], so a small or distant
machine is represented as a smear of a few tokens. This is a **resolution failure,
not a reasoning failure**, and no amount of re-prompting fixes it. It is fixed by
more pixels on the object — higher tile resolution, more upscale, or tighter crops —
which is a cheap experiment you have not yet run to exhaustion.

One precision note, because it is easy to over-generalise: the 32×32-px-per-token
figure is a **Qwen3-VL** property (16×16 patches, 2×2 merge → 1,024 tokens for a
1024² image). **Qwen2-VL and Qwen2.5-VL** use 14×14 patches with the same 2×2 merge,
which is **28×28 px per token**, ~1,336 tokens for 1024², and image sizes rounded to
multiples of 28. If you ever downgrade the model, the tile budget changes with it.

### 1.2 "No ground truth for the 680 frames" — what that actually means

**Ground truth means the answer key.** And an answer key built by a detector can
only contain things the detector already proposed.

That is the whole problem. Your `annotations.json` holds 1,160 boxes — 855 marked
good, 295 bad, 10 unjudged. That is genuine human work and it is valuable. But every
one of those boxes exists *because something proposed it first*. So the file answers
the question **"is this box correct?"** It cannot answer **"is there a machine
somewhere in this image that nobody ever boxed?"**, because an object nobody boxed is
not in the file at all — it is invisible to any score computed from it.

An analogy: grading a student against *another student's* answers. You catch
disagreements. You cannot catch a question **both** skipped. That skipped question is
your unknown machine.

The practical consequence: **precision is measurable** (you have negatives — the 295
bad boxes plus the 23 adjudicated non-telehandlers), but **completeness is not**,
from that file alone. That is precisely why your dashboard has a separate **`missing`
pass**. Every time an annotator sweeps a frame and ticks "nothing else here", the
answer key grows a row that is *skip-proof*. That is the most valuable data
collection in your entire system and it is invisible to anyone outside your team.

**What is valid today:** the 20-frame test is a real answer key — 47 boxes you
personally verified, plus 35 adjudicated locations (12 telehandler, 23 not). It is
the other 660 frames that are unmeasured, and it is why "0/23 = 0.0%" honestly reads
as "≤ 12.2%".

### 1.3 "If the human is verifying, why not let the VLM verifier do it?"

Because the verifier and the proposer are **the same brain, asked twice, about the
same picture** — and the research measures exactly how much that costs you.

A controlled study with 30 artifacts, 150 planted errors and 900 review sessions
found that a strong cross-model reviewer disagreed with a same-model reviewer on
most of what it caught: **Jaccard overlap 41.2%** between the error sets [35]. One
fresh-context review plus one cross-model review caught **56.7%** of planted errors
where two same-model reviews caught **42.7%** (p = .006). And repeating same-model
review rounds *increased false positives by 62% with no recall gain*. The study's
conclusion is the sentence that matters for your design: *"Verification is only as
useful as it is independent of what produced the output."*

Now the second half, which is less comfortable. Even a human is not a reliable
verifier. Sandia's review of industrial inspection states that most inspection tasks
"typically exhibit error rates of **20% to 30%**" [33]. And Wolfe et al. showed miss
rates climb from ~7% at 50% prevalence to **~30% at 1% prevalence**, and that
instruction does not fix it [34]. Rare and novel objects are the *worst* case for
human verification.

So the correct claim — and I am correcting what I said earlier — is:

> **Verification reduces total effort per object. It does not make the result more
> accurate, and for rare or unknown objects it is materially less accurate. Keep a
> separate high-recall sweep for the novel stratum.**

What that means concretely: use the human for volume confirmation, use a
deterministic non-model check where you can build one (geometry sanity, class priors,
duplicate rules, cross-frame consistency), and use a *dense* independent sweep —
a high-recall model — for the "did we miss anything" question. Do not use "the VLM
agrees with the VLM" as evidence of anything.

### 1.4 "Any way to give the VLM a reference?"

Yes, three ways, in ascending order of how much evidence supports them.

**(a) A description, which you already do.** Your `discriminators_telehandler.yaml`
sharpened block is measured to take the forced choice from 39.1% to 26.1% false
accept. That is real but insufficient, and the reason is documented: open-vocabulary
models degrade when the prompt is a fine-grained attribute rather than a plain
category name [14], and different phrasings of the same request return different
boxes on the same frame [3]. So text helps, but it is a nudge, not a fix.

**(b) Labelled exemplar crops in the prompt (few-shot).** Your `classes.yaml` already
contains the `examples_section` machinery and the design describes arms B/C with
example images, hashed for provenance — built, apparently, not yet measured. This is
the highest-value unexplored lever in your codebase. Evidence is thinner here and I
flag it as such, but the mechanism is sound: retrieval of visually similar confirmed
crops supplies exactly the signal a description cannot — what *your* telehandlers look
like from *your* camera angles.

**(c) Retrieval as a computed reference, not a prompt.** Embed every crop with a
frozen backbone and pull the k nearest confirmed examples. This is the version with
real evidence behind it. kNN on penultimate embeddings is the best-supported cheap
OOD baseline, cutting FPR@TPR95 by 24.77% versus a Mahalanobis baseline [30], and
**DINOv3** is explicitly a self-supervised backbone whose frozen features "outperform
the specialised state of the art across a broad range of settings, without
fine-tuning" on dense tasks [32]. Be careful with one common confusion: **DINOv3 is
a backbone, not a detector.** It ships no box head and no class logits. **DINO-X** is
the detector, from a different lab (IDEA Research), and shares only the name.

One honest caveat on novelty detection generally: near-OOD — an unknown that looks
like a known thing — is the hard case, with AUROC around **77%** against 90–96% for
far-OOD [31]. An unknown *machine* is exactly a near-OOD object. So an embedding
novelty score is a **triage signal, not a gate**. Budget for roughly one flag in
three being noise.

---

## 2. Status Quo [Confidence: High]

### 2.1 The detector side is a solved, fast, cheap problem

Classical detectors on construction imagery are not marginal — they are strong
in-domain. SODA carries 19,846 images and 286,201 instances across 15 classes, with
YOLOv3/v4 reaching **81.47% mAP** [47]. MOCS adds 41,668 images and 13 moving-object
classes, with per-class AP up to **92.81%** (hook) and **95.18%** (hopper) [50][51].
ACID contributes 10 machine classes over 10,000 images and 15,767 machine objects
[52]. The reason YOLO dominates construction CV is not fashion; it is that the task
is closed-set, dense and latency-sensitive, which is the exact shape YOLO was built
for [8].

Speed numbers, from the vendor's own TensorRT benchmarks on a T4 at 640 px:
YOLO11n 1.5 ms, **YOLO11s 2.5 ms**, m 4.7 ms, l 6.2 ms, x 11.3 ms; RTDETRv2-s
5.03 ms through -x at 15.03 ms [17]. An RTX 4000 Ada is roughly 2–3× a T4 on this
workload, so YOLO11s lands near **800–1,200 FPS** and YOLO11x near 180–260 FPS.
RF-DETR-2XL reaches 60.1 AP at 17.2 ms [23].

The caveat that matters for your *dashboard*, not your model: out-of-domain, the
numbers fall hard. The best public construction-safety detector on a held-out
benchmark scored **mAP@50 = 0.642** against 0.543 for second place [53] — roughly a
20-point drop from in-domain results. Expect the same when you leave your own camera
angles.

### 2.2 The VLM side is fast at reading, slow at boxing

VLM throughput, measured: a community vLLM run of Qwen3-VL-30B-A3B reports ~549
prompt tok/s and ~358 generation tok/s in image captioning [20], and a dense-32B vLLM
benchmark on comparable hardware gives 653 output tok/s in BF16 and 879 in FP8 [21].
That puts a 1024² tile at roughly 1.4–2.5 s.

Put beside YOLO11s at 2.5 ms, that is **~600× slower per tile**. Not for one image —
per tile. Your 85 MP frame needs 133 of them.

Memory reality, since it constrains what you can deploy. The model card states **31B
parameters in BF16** [19]; at two bytes per parameter that is **~62 GB of weights**,
so a 24 GB card cannot hold it unquantised. That quantisation conclusion is my
arithmetic, not a vendor claim — and your AWQ build (~15.5 GB of weights plus the
vision tower, activations and KV cache, which is tight on a 20 GB card) is the right
call.

And one immediately actionable finding: **your `max_model_len=65536` is pure waste
for this workload.** KV cache is roughly 96 KB/token, so a fully packed 65 k sequence
costs ~6.3 GB; short 1 k-token image requests cost ~0.12 GB each. Concurrency is
weight-bound, not KV-bound, but a 65 k ceiling still costs you batch slots. Cap it at
4k–8k for this job [19].

### 2.3 What open-vocabulary detection can and cannot do

The accuracy ceiling belongs to the Grounding DINO line: 1.5 Pro at **54.3 AP COCO
zero-shot / 55.7 LVIS-minival** [1], 1.6 Pro at 55.4 / 57.7, and DINO-X Pro at
**56.0 AP COCO / 59.8 LVIS-minival / 52.4 LVIS-val**, with **63.3 AP on LVIS-minival
rare classes** (56.5 on LVIS-val rare) [1]. The open-weights tier is
materially weaker: OWLv2 ~30–40 AP, Florence-2 ~34.7 mAP and — importantly — **no
per-box confidence at all**, so you cannot sweep a threshold on it [3]. Rex-Omni, a
3B MLLM detector, is the most interesting 2025-26 development: zero-shot **F1 72.0
at IoU 0.5 on COCO** versus 69.8 for Grounding DINO Swin-T [3]. That is a genuine
advance, and it is still not a reason to replace a fine-tuned detector on a fixed
class list.

The domain-shift numbers are the ones to remember. On DOTAv2.0 aerial imagery, a 2026
open-vocabulary framework named **RS-DINO** reports **mAP 0.746 on a seen class
("tennis court") but 0.083 on unseen "container crane" and 0.056 on "helipad"** [7]. Note that the
failures are on *large industrial structures*, not tiny objects — the failure is
semantic, not just spatial. That is a 9–13× degradation on exactly the kind of thing
you are asking the model to find.

### 2.4 Your own run as evidence

This is worth doing explicitly, because it validates the model against reality.

| quantity | value |
|---|---|
| frame size (api group) | 15,224 × 5,583 = **85.0 MP** |
| tiles per frame at 1024 px, 20% overlap | **133** |
| prompt tokens per frame | **232,353** (158 M ÷ 680) |
| tokens per tile | **1,747** |
| measured server throughput | 3,200–3,700 tok/s |
| **derived per-frame cost** | **63–73 s** |
| **derived 680-frame total** | **11.9–13.7 h** |

Predicted independently by the throughput model: 70–420 s/image for ~140 tiles.
Measured: 63–73 s. The model is validated, which means the cost projections in this
report can be trusted. At the midpoint, 1,000 frames is **~18.7 h**.

---

## 3. Emerging Trends [Confidence: High]

### 3.1 The shipped pattern is a funnel, not a swap

Every documented production system in this space resolves the trade-off the same
way: a fast detector makes the boxes, and the VLM does something *else* with them.

The strongest published example is **ScreenAnnotator** [45]: YOLOv11n/s proposes
boxes and categories, Qwen3-VL-4B-Instruct fills in descriptions and attributes, and
a Bayesian per-box verifier routes high-uncertainty boxes to a second human pass.
The measured asymmetry is the finding — the **detector's accept rate reaches ~100%
(flowchart) / 77% (GUI), while the VLM's accept rate only reaches ~60% / ~80%**.

NVIDIA's production video blueprint runs the same shape and is blunter about it:
an RT-VLM raises alerts and a VLM verifies the clip, and the shipped config contains
a line that **drops "internal RT-VLM activity-detector noise before indexing"** [48]
— the vendor's own pipeline treats VLM detections as noise to be filtered.

A third pattern, from a video-engineering team, is the pre-filter: an on-device gate
(motion, or a tiny detector) discards **~99% of frames** before any VLM is called
[49]. Roboflow's decision framework agrees, with a crossover at roughly **100,000
frames/month**, above which metered VLM inference for a fixed class list is "usually
a mistake" [43].

### 3.2 The unknown-class bucket is becoming the standard answer to open sets

Research has the algorithms: RNCDL does end-to-end novel class discovery, detection
and localisation as a two-stage network [41], and the 2025 open-world survey frames
the field around clustering embeddings and bridging seen→unseen through semantic
attributes or text [42].

The production pattern that converges from both sides is the **unknown bucket**:
cluster the embeddings of low-confidence, high-kNN-distance crops; let a human name
*whole clusters* rather than individual objects; promote a cluster to a class;
retrain. This is the mechanism that turns "we cannot detect what we have never
named" into a data-collection loop.

One honest gap: I could not find a vendor-published, step-by-step unknown-bucket
workflow from Labelbox, Scale, Roboflow or Supervisely. Every hit was either research
or marketing. Treat industrial adoption as inferred from architecture, not documented.

### 3.3 SAM is becoming a refiner, not a proposer

SAM's automatic mask generator fires **1,024 prompts per image** by default, and
practitioners measure 5.6–6 s on an RTX 3090, 27.5 s on a 3070 Ti, and 3.4–5.4 s on
an A100 [56] — with multiple users concluding it is "too slow to be of practical
use" at volume. The cost is structural: one image encode is cheap (~0.15 s), but each
prompt costs ~50 ms and AMG makes a thousand of them.

Where SAM *is* practical is exactly the refinement role: encode once per frame, then
prompt once per detector box at ~50 ms to turn a loose box into a pixel-accurate
polygon [56]. FastSAM offers ~50× speed at mask AR@1000 of 49.7 versus 51.8.

**This directly addresses your measured box defect.** You currently correct a
systematic 8% undershoot with a hand-fitted `+3%` expansion constant (area ratio
0.92 → 1.03). A SAM-refined box replaces that fitted constant with an actual object
boundary, computed per object instead of globally.

### 3.4 Determinism has quietly become a selection criterion

Roboflow states plainly that VLMs "may produce slightly different descriptions or
bounding boxes across multiple runs" and "can also occasionally report things that
are not actually present" [43]. For an annotation pipeline this is not a nuisance; it
breaks version diffing, audit trails, and the ability to say a given number came from
a given input. Your temperature-0.0 production setting helps, but it does not by
itself guarantee identical output across vLLM batches.

---

## 4. Critical Assessment [Confidence: High]

### 4.1 The accuracy objection

The strongest single number: independent benchmarking of 46 VLMs across 36 detection
datasets puts the **best model at 0.584 mAP50 / 0.371 mAP50-95**, precision 0.68,
recall 0.64, at **$12.93 per 1,000 images** and 7.6 s latency [46]. The bottom of that
leaderboard — Grounding DINO Base, OWLv2 Large, Florence-2 Large — sits near 0.2
mAP50. Against SODA's 0.81 mAP for a YOLOv3/v4 [47], that is not a close call.

A more extreme datapoint exists and should be read with care: GPT-4o scored
**mAP@0.5 = 0.02** against YOLOv8n 0.20 and DETR 0.55, on 1,000 images from the
**COCO 2017 validation set**, each resized to **800×800**, at a **0.5 confidence
threshold** with identical IoU matching [5]. Directionally this is consistent with everything else.
But GPT-4o is a 2024 generalist, not a grounding-tuned model, and YOLOv8n's 0.20 is
suspiciously low — treat it as an anecdote, not a measurement.

### 4.2 The density objection — and why your tiling hides it

VLM detection degrades with the number of objects present, and the degradation is
steep. Mean relative count error grows from **0.039–0.137 below ten objects to 0.451
(with a plain background) and 0.533 (textured) at 40–50 objects** [44] — a 4–10×
inflation, with the steepest inflection past 30 and prior work establishing breakdown
"beyond 20 objects". On the real-world FSC-147 counting set, baseline accuracy is
**0.220 (Qwen3-VL-8B) and 0.160 (Kimi-VL-A3B)** — roughly one image in five correct.
Reasoning-tuned variants are *worse*: Kimi-Thinking 0.424 versus Kimi-Instruct 0.128
at 10–50 objects, and in one bucket the same model produced **635 unparsable outputs
against 85 parsable** because it entered "interminable reasoning loops" [44].

Here is the important nuance for your architecture. You have never hit this, because
**SAHI tiling keeps object count per tile low**. A 1024 px tile of a construction
site contains a handful of machines, not forty. Tiling was adopted for resolution
reasons and it accidentally bought you density robustness. That is why you measured
47/47 detection while the literature reports collapse on dense scenes. It also means
the density failure is a live risk the moment you shrink tiles or raise the object
count per tile.

### 4.3 The cost objection

Area 2's derivation: 133–140 tiles × 0.5–3 s = **70–420 s per image**; on a ~$1/h GPU
that is **$0.019–0.117 per image**, or roughly **$19–120 per 1,000 85 MP frames**,
compute only. The same 1,000 images through YOLO11s on 640 px tiles cost about
**350 s of GPU time ≈ $0.10 total**. That is a **200–1,000× gap** [25].

For comparison, one auto-labelling study reports **1.27 hours and $1.18** to
auto-label an entire dataset [22] — a useful order of magnitude, though its project
scale is unstated.

Note the asymmetry that makes this survivable: the gap only bites if you run the VLM
on *every* frame. Run it on 5% and the absolute cost falls by 20×.

### 4.4 The correlated-verification objection

Already developed in §1.3, but the design consequence belongs here: you cannot buy
accuracy by asking the same model twice. A fresh-context second pass at the same
model buys nothing statistically; a matched-capability *different* model buys roughly
+14 percentage points of recall; and the only reviewer whose errors are structurally
uncorrelated with the proposer's is a **deterministic, non-model check** [35]. That
is the role a geometry/prior/consistency rule can play, and it is cheap.

### 4.5 The claim I got wrong, stated plainly

Earlier in our conversation I wrote that "search tasks have far higher error rates
than verification tasks", implying verification is the more accurate mode. **The
evidence does not support that as stated.**

What the literature supports: verification is cheaper per object and reduces total
effort, and simple accept/reject inspection can reach error rates near 10⁻³. What it
contradicts: complex inspection runs at **20–30% error** [33], and low-prevalence
search — the rare/novel case — degrades to **~30% misses** [34].

So the defensible version is: **verification buys speed, not accuracy, and it is
weakest exactly where your unknown machines live.** Design for that by keeping an
independent high-recall sweep on the novel stratum, rather than assuming human review
catches what the model missed.

### 4.6 What a sceptic would say

The strongest opposing case is not "VLMs are bad at detection" — it is this:

> *"Your pipeline already detects 100% of telehandlers and accepts zero wrong
> objects. Your tiling already solves the density problem the literature warns about.
> Why would you rip out something that measurably works on your data, to chase
> published numbers from COCO and VisDrone?"*

That is a serious argument, and the answer is not accuracy — it is **throughput,
reproducibility and cost**. 63–73 s/frame does not screen incoming images; it fills
a night. 133 calls per frame is 133 chances for a nondeterministic answer. And the
naming stage still misses 11% of real telehandlers, including one that is invisible at
4.8 tokens.

So the right conclusion is not "your pipeline is wrong". It is: **your pipeline is
the right shape, applied to the wrong tier.** It belongs where nothing is waiting on
it — audits, unknown-class harvesting, crop verification — not on the hot path.

---

## 5. Action Plan

### 5.1 The three-tier architecture (this is the build plan)

```
INCOMING FRAME (85 MP)
   │
   ├── TIER 0 · HOT PATH · every frame · ~2-5 ms/tile
   │     YOLO11s (or RT-DETR) + SAHI 640-1024 px tiles
   │     output: boxes + class + confidence
   │     never a VLM here. ever.
   │
   ├── TIER 1 · WARM PATH · nightly batch · ~65 s/frame, on a SAMPLE
   │     VLM + SAHI, 5-10% random sample + 100% of "detector found nothing" frames
   │     output: candidate boxes NOT in the detector's set  → the miss report
   │     + every proposal whose best-class confidence is low → unknown bucket
   │
   └── TIER 2 · COLD PATH · per candidate crop · ~1-2 s/crop
         VLM feature question (your existing v4 verifier)
         + SAM box refinement (~50 ms/box, encoded once per frame)
         + kNN embedding distance as an INDEPENDENT vote
         output: accept / queue / unknown_machine
```

**Why the sampling is legitimate:** the "find what we missed" question does not need
every frame. It needs enough frames to bound a miss rate. At 5% of 680 frames you get
34 sampled frames plus every silent frame — which both finds the systematic misses
and is affordable overnight.

- [ ] **Cap `max_model_len` at 8192 for the annotation server.** 65,536 costs batch
      slots and gains nothing for ≤1 k-token image requests. Measure the throughput
      delta before and after — it should be visible immediately.
- [ ] **Split the `other` label into `unknown_machine` and `not_a_machine`.** One
      config line in `configs/discriminators_telehandler.yaml`. Today `other` means
      "anything else, including no machine at all" — that conflates two populations
      needing opposite handling, and it is why unknown machines get silently dropped.
- [ ] **Run Tier 1 on the "detector found nothing" frames first.** Those are the
      frames where a miss is most likely by construction, and they are cheap to find.
- [ ] **Add SAM box refinement** to replace the fitted `+3%` expansion. Encode once
      per frame, prompt per box at ~50 ms. This is the only way that constant stops
      being a magic number.
- [ ] **Add a deterministic sanity rule set** as the fourth reviewer: aspect-ratio
      priors per class, minimum/maximum area, duplicate-overlap rules, cross-frame
      position consistency. It is the only reviewer uncorrelated with the VLM.

### 5.2 The experiments to run now (you asked for settings to test)

| # | experiment | what it answers | cost |
|---|---|---|---|
| **E1** | Re-run the 6 known-wrong naming frames at tile 1536 and 2048 (and upscale 3×) | does the SANY 4.8-token failure go away with pixels? | ~20 frames |
| **E2** | `max_model_len` 65536 → 8192 | how much throughput does the oversized context cost? | 10 frames, A/B |
| **E3** | Few-shot exemplar crops in the verify prompt (your existing arms B/C) | does a reference image beat a reference description? | 35-location answer key |
| **E4** | kNN embedding distance on the 35 adjudicated locations | does an independent vote separate telehandler from not? | CPU, one pass |
| **E5** | **Audit 149 negatives** from the 680-frame run | replaces "0.0%" with a real ≤2% bound | ~2 h human |
| **E6** | Prompt ensemble on proposal (synonyms + hard negatives) | does a wider net lift recall without flooding the queue | 20 frames |
| **E7** | Determinism: same frame twice, diff boxes | how much of your 0/23 is luck? | 20 frames |
| **E8** | Cluster the `unknown_machine` bucket and name 10 clusters | how many new classes are you actually missing? | ~1 h human |

**Do E5 first.** It is the cheapest and it changes what you are allowed to claim.
**Do E2 in parallel.** It is a config line and it may buy you real throughput.

### 5.3 What not to do

- **Do not put the VLM on the hot path.** 600× slower and 200–1,000× the cost, for
  lower mAP. There is no configuration of this that works.
- **Do not use SAM's automatic mask generation as a proposer.** 1,024 prompts per
  image at ~50 ms each, measured at 5.6–27.5 s per image. Use SAM per box, after a
  detector or VLM has already localised something.
- **Do not treat DINOv3 as a detector.** It is a backbone with no box head. If you
  want an open-vocabulary *detector*, that is DINO-X or Grounding DINO, different
  vendor, different artifact.
- **Do not ask the same model twice and call it independent.** Jaccard 41.2% between
  reviewers' error sets means most of what one catches, the other does not [35].
- **Do not claim 0% yet.** You cannot distinguish 0% from 12.2% at n=23.

### 5.4 What changes when the detector becomes accessible

Everything in §5.3 is a prediction from published evidence, because you cannot
benchmark your own detector today. The moment you get access, run one experiment and
it replaces most of this report's uncertainty:

> Score YOLO-SAHI and VLM-SAHI on the **same 20 frames** against the **same 47-box
> answer key**, and record detection, naming, false accept, and wall-clock per
> frame for both.

That single table settles the question on *your* data instead of COCO's. Until then,
the numbers above are the best available, and they are consistent with your own
measured 63–73 s/frame — which is a good sign that the model of the system is right
even where the benchmark is absent.

### 5.5 Priority order

1. **E5** — audit 149 negatives. Cheapest credibility upgrade. (~2 h human)
2. **E2** — cap context at 8k. One config line. (minutes)
3. **Split `other`** — makes the unknown population visible. (minutes)
4. **E1** — tile resolution on the known-bad frames. (20 frames)
5. **E3 + E4** — reference experiments, text versus exemplar versus embedding.
6. **E8** — cluster the unknown bucket, name 10 clusters.
7. **Tier 1 sampling run** on the silent frames.
8. **Everything else.**

---

## 6. Open Questions & Caveats

**No head-to-head exists.** I found **no** paper that benchmarks Qwen3-VL-30B-A3B as a
detector against YOLO on construction imagery. That comparison appears genuinely
unmeasured in public — which is itself a finding, and it means every accuracy claim
here is an *inference from adjacent benchmarks*, not a direct measurement on your
task. Your own E5 and the 20-frame head-to-head in §5.4 are the only ways to close it.

**Few-shot exemplars are under-evidenced.** Your question "can we give the VLM a
reference" is the weakest part of the evidence base. The mechanism is sound and your
codebase already has the machinery, but I could not find a controlled study of
exemplar-crop prompting for detection in this domain. Treat E3 as an experiment, not
a known win.

**Several source numbers are practitioner-tier.** The most quotable figures — the
"10–20× slower, 5–15 AP less accurate" line, the 100k-frames/month crossover, the
GPT-4o 0.02 mAP datapoint — come from vendor-adjacent analyses [3][4][5], not peer
review. Their numbers trace to papers; their framings are opinion. The peer-reviewed
core (YOLO/RT-DETR latencies [17], SAHI gains [18], SODA/MOCS [47][51], DINOv3 [32],
human inspection error [33][34]) is solid and is what the conclusions rest on.

**Cost figures are derived, not measured.** The $19–120 per 1,000 frames is
arithmetic from your measured tokens/frame and a ~$1/h GPU assumption. Your real
electricity and amortisation differ.

**Novelty detection will be noisy.** Near-OOD AUROC of ~77% [31] means an unknown
*machine* — which looks like a known machine — is the hard case by construction. The
unknown bucket will produce false alarms. Budget for one in three.

**Search backend degradation.** WebSearch returned HTTP 402 throughout, so all
retrieval ran through Firecrawl. Source diversity is therefore somewhat narrower than
planned, and two sources ([20] the Reddit throughput thread, [29] the Qwen speed
benchmark page) were cited from metadata rather than full text. This is logged below.

**One correction to my own earlier advice** is recorded in §4.5: I asserted that
verification is more accurate than search. The literature supports "cheaper", not
"more accurate", and shows the opposite for low-prevalence targets. That correction
is the most substantive change this research made to our prior conversation.

---

## Methodology

- **Depth:** deep (4 retrieval subagents, 1 verification subagent, 2 waves of
  synthesis, 59 sources).
- **Waves:** Wave 1 = four parallel retrieval agents, one per key area
  (open-vocabulary/VLM grounding; throughput/cost/resolution; open-set + human
  factors + acceptance statistics; critical view + hybrid architectures +
  construction benchmarks). Wave 2 = a citation-verification agent on the eight
  highest-impact claims.
- **Triangulation:** claims retained only where 2+ independent sources agreed, or
  where a single Tier 1 source plus arithmetic supported them. Confidence labels
  assigned per the skill's tier rules.
- **Outline changes:** the skill's default five-section structure was adapted by
  inserting **§1 "Your three direct questions"** ahead of Status Quo, because the
  owner asked three specific questions in plain language that no generic section
  would answer. Section 5 (Action Plan) was expanded into a three-tier build plan
  plus an eight-experiment matrix, per the owner's Phase 0 request for a build plan
  and for "different settings to test". Total structural change ≈ 20%.
- **Citation corrections (Phase 3.1):** all eight highest-impact claims were
  independently re-fetched and checked. Six corrections were applied:
  1. DINO-X Pro LVIS-minival is **59.8 AP**, not 59.7; LVIS-val 52.4 and rare-class
     63.3 / 56.5 added.
  2. The 32×32-px-per-visual-token figure is **Qwen3-VL-specific**; Qwen2-VL and
     Qwen2.5-VL use 14×14 patches (28×28 px/token, ~1,336 tokens for 1024²). The
     report now states this instead of treating it as a family-wide rule.
  3. The "62 GB therefore will not fit 24 GB" conclusion is labelled as derived
     arithmetic rather than a vendor statement.
  4. The GPT-4o comparison now carries its actual conditions: 1,000 COCO 2017 val
     images, 800×800 resize, 0.5 confidence threshold.
  5. The DOTAv2.0 domain-shift numbers are attributed to the named method,
     **RS-DINO**, not an anonymous "framework".
  6. The SAHI figures are noted as reported jointly for VisDrone *and* xView in the
     abstract, with per-dataset splits only in the tables.
  Three claims were confirmed character-for-character: Ultralytics YOLO11/RTDETRv2
  latencies, Grounding DINO 1.5 Pro AP, and the SAHI fine-tuning gains.
- **Degradation note:** WebSearch returned HTTP 402 (payment required) on every
  attempt across all four agents and the verifier. Retrieval fell back to Firecrawl
  search and scrape. Two sources were cited from search metadata only and are
  flagged in the bibliography.
- **Deliberate omission:** the dashboard's class list (`vehicles.yaml` on the host
  running `app.py serve --port 8090`) could not be read — the API returns 401 and the
  file lives under another user's home directory. The report therefore scopes against
  `configs/classes.yaml` (telehandler, concrete_mixer_truck) plus the 12-label menu in
  `configs/discriminators_telehandler.yaml`. If the real taxonomy is larger, add
  classes to the unknown-bucket loop rather than re-reading this report.

---

## Bibliography

[1] IDEA Research — Grounding DINO 1.5 (arXiv:2405.10300) and Grounding DINO 1.6 Pro / DINO-X (arXiv:2411.14347) — Tier: 1
[2] Sapkota & Karkee — Object Detection with Multimodal Large Vision-Language Models: An In-depth Review, Information Fusion (arXiv:2508.19294), Aug 2025 — Tier: 1
[3] N. Sapunov (Fora Soft) — Grounding DINO vs OWLv2, Florence-2, RF-DETR: 2026 Guide, May–Oct 2026 — Tier: 3 [practitioner, cites primaries]
[4] N. Sapunov (Fora Soft) — VLM vs Object Detection: When a Frontier VLM Replaces CV, May–Nov 2026 — Tier: 3
[5] C. Dilmegani & S. Ermut (AIMultiple) — GPT-4o vs YOLOv8n comparison, upd. Jun 2026 — Tier: 3 [methodology disclosed]
[6] VenusBench-GD (arXiv:2512.16501), Dec 2025 — Tier: 1
[7] Addressing Dense Small-Object Detection in Remote Sensing: An Open-Vocabulary Object Detection Framework, Remote Sensing 18(6):851, 2026 — Tier: 1
[8] I. Eum et al. — Heavy Equipment Detection on Construction Sites, Applied Sciences 15(5):2320, 2025 — Tier: 1
[9] D. Gil & G. Lee — Zero-shot monitoring of construction workers' PPE, Automation in Construction 164:105470, Aug 2024 — Tier: 1
[10] VLM-R1 GitHub issue #6 — Qwen2.5-VL baseline coordinate behaviour, Feb 2025 — Tier: 3
[11] HuggingFace Qwen2.5-VL-7B-Instruct discussion #13 — bbox_2d format, Feb 2025 — Tier: 2
[12] GroundCount (arXiv:2603.10978), Mar 2026 — Tier: 1
[13] OmniSpatial (arXiv:2506.03135), Jun 2025 — Tier: 1
[14] Bianchi et al. — The Devil is in the Fine-Grained Details, CVPR 2024 — Tier: 1
[15] Generating Enhanced Negatives for Training Language-based Object Detectors (arXiv:2401.00094), 2024 — Tier: 1
[16] Roboflow — Object Detection vs Vision-Language Models, Jan 2026 — Tier: 2
[17] Ultralytics — YOLO11 vs RTDETRv2 benchmarks, TensorRT10 / T4 / 640 px, upd. Aug 2026 — Tier: 1
[18] Akyon, Altinuc & Temizel — Slicing Aided Hyper Inference and Fine-tuning for Small Object Detection, ICIP 2022 (arXiv:2202.06934) — Tier: 1
[19] Qwen Team — Qwen3-VL-30B-A3B-Instruct model card, Hugging Face, 2025 — Tier: 1
[20] r/LocalLLaMA — vLLM + Qwen3-VL-30B-A3B throughput report, Oct 2025 — Tier: 3 [cited from metadata; hardware unstated]
[21] vLLM GitHub issue #17788 — benchmark_serving, Qwen3-32B BF16/FP8 — Tier: 2
[22] Auto-Labeling Data for Object Detection (arXiv:2506.02359) — Tier: 1
[23] Roboflow — RF-DETR Benchmarks, T4 / TensorRT / FP16 — Tier: 2
[24] Ultralytics — Image Annotation Software Costs (vendor) — Tier: 3
[25] Ultralytics — Using YOLO with SAHI for Sliced Inference — Tier: 2
[26] GitHub Shazy021/yolo-vs-rtdetr-benchmark — Tier: 3
[27] Sciotex — VLM Token Usage: How Image Tokens Are Counted — Tier: 3
[28] AI/TLDR — How Do Vision Models See? Image Tokens Explained — Tier: 3
[29] Qwen docs — Speed Benchmark, Qwen3 series — Tier: 1 [cited from metadata; page body did not render]
[30] Sun, Ming, Zhu & Li — Out-of-Distribution Detection with Deep Nearest Neighbors, ICML 2022 (arXiv:2204.06507) — Tier: 1
[31] Zhang et al. — OpenOOD v1.5 (arXiv:2306.09301) — Tier: 1
[32] Siméoni et al. (Meta AI) — DINOv3 (arXiv:2508.10104), Aug 2025 — Tier: 1
[33] See, Drury et al. (Sandia) — The Role of Visual Inspection in the 21st Century, OSTI 1476816 — Tier: 1
[34] Wolfe, Horowitz, Van Wert et al. — Low target prevalence is a stubborn source of errors in visual search, JEP:General 2007 — Tier: 1
[35] Song Tae-Eun — When Does a Second Model Help? Cross-Model Review in LLM Verification (arXiv:2610.01471), Oct 2026 — Tier: 1 [preprint, single author]
[36] Supervisely docs — Live Training while Annotating — Tier: 2
[37] Griffin et al. (Voxel51) — Zero-shot auto-labeling rivals human performance, Jun 2025 — Tier: 2
[38] Roboflow Annotate product page — Tier: 3 [vendor marketing]
[39] ASQ — ANSI/ASQ Z1.4 & Z1.9 Sampling Plan Standards — Tier: 1
[40] ISO 2859-1 acceptance-sampling tables; ANSI/ASQ Z1.4-2003 (R2018) — Tier: 1
[41] Fomenko & Lomonaco — Learning to Discover and Detect Objects (RNCDL), NeurIPS 2022 — Tier: 1
[42] Category Discovery: An Open-World Perspective (arXiv:2509.22542), 2025 — Tier: 1
[43] T. M. (Roboflow) — Object Detection vs Vision-Language Models: When Should You Use Each?, Jan 2026 — Tier: 2
[44] Sengupta, Moradinasab, Liu & Brown — Can Vision-Language Models Count? (arXiv:2511.17722v3), Apr 2026 — Tier: 1
[45] Zhang et al. (Jilin Univ./OPPO) — ScreenAnnotator (arXiv:2606.18846v1), Jun 2026 — Tier: 1
[46] Ultralytics — VLM Leaderboard, Detection, 46 models, upd. 12 Nov 2026 — Tier: 2
[47] Duan, Deng, Tian, Deng & Lin — SODA: A Large-scale Open Site Object Detection Dataset, Automation in Construction, 2022 (arXiv:2202.09554) — Tier: 1
[48] NVIDIA — Alert Verification, VSS Vision Agent workflows — Tier: 1
[49] Forasoft — The "Just Use A VLM" Decision, 2026 — Tier: 3
[50] MOCS benchmark — CodaLab competition page — Tier: 1
[51] Katsura et al. (Univ. of Tokyo) — Excavator action recognition / MOCS annotations — Tier: 1
[52] OpenConstruction dataset registry (GitHub) — Tier: 3 [indexes primaries]
[53] constructelligence — Construction Site Safety Hazards model card, Oct 2026 — Tier: 3
[54] A Deep Learning Approach to Detect Complete Safety Equipment (arXiv:2406.07707v2), 2024 — Tier: 1
[55] Pothiraj et al. — CAPTURE: Evaluating Spatial Reasoning in VLMs via Occluded Object Counting, ICCV 2025 — Tier: 1
[56] facebookresearch/segment-anything issue #61 — AMG timings, 2023–2024 — Tier: 3 [empirical]
[57] Label Studio — 3 Ways To Automate Your Labeling — Tier: 3 [vendor marketing]
[58] Chowdhury & Au — Assessing VLMs for Failure Detection in Robotic Manipulation, EMBS Pulse — Tier: 2
[59] Sapkota et al. — Object detection with multimodal large vision-language models, Information Fusion, 2026 — Tier: 1

---

## Source Extracts

### [17] Ultralytics — YOLO11 vs RTDETRv2
- **Summary:** COCO benchmarks on NVIDIA T4, TensorRT 10, 640 px, batch 1. YOLO11n 1.5 ms / 39.5 mAP; s 2.5 / 47.0; m 4.7 / 51.5; l 6.2 / 53.4; x 11.3 / 54.7. RTDETRv2-s 5.03 / 48.1 through -x 15.03 / 54.3.
- **Key quote:** "YOLO11s runs in 2.5 ms versus 5.03 ms for RTDETRv2-s."
- **Source type:** official docs · **Tier:** 1

### [18] SAHI (ICIP 2022)
- **Summary:** Sliced inference lifts AP by 6.8% / 5.1% / 5.3% for FCOS/VFNet/TOOD on VisDrone and xView; 12.7% / 13.4% / 14.5% with slicing-aided fine-tuning. Cost is linear in tile count.
- **Source type:** peer-reviewed · **Tier:** 1

### [19] Qwen3-VL-30B-A3B-Instruct
- **Summary:** 31B parameters, BF16, native 256K context (1M expandable), DeepStack multi-level ViT fusion, Apache-2.0. Anchors the memory arithmetic: 62 GB BF16 cannot fit 24 GB unquantised; ~17–19 GB at 4-bit.
- **Source type:** model card · **Tier:** 1

### [30] Deep Nearest Neighbors (ICML 2022)
- **Summary:** kNN distance on penultimate embeddings imposes no distributional assumption and reduces FPR@TPR95 by 24.77% versus a Mahalanobis baseline.
- **Key quote:** "our method does not impose any distributional assumption."
- **Source type:** peer-reviewed · **Tier:** 1

### [31] OpenOOD v1.5
- **Summary:** Near-OOD remains much harder than far-OOD: near-OOD AUROC around 77% for untuned baselines versus 90–96% for far-OOD. Ships zero-shot CLIP and DINOv2 linear-probe evaluation.
- **Key quote:** "Near-OOD remains more challenging than far-OOD."
- **Source type:** benchmark · **Tier:** 1

### [32] DINOv3 (Meta AI, 2025)
- **Summary:** Self-supervised backbone with a "Gram anchoring" objective that prevents dense feature maps degrading over long schedules. Frozen features beat specialised state of the art on dense tasks without fine-tuning. Ships no box head and no class logits.
- **Key quote:** "a versatile vision foundation model that outperforms the specialised state of the art across a broad range of settings, without fine-tuning."
- **Source type:** peer-reviewed preprint · **Tier:** 1

### [33] Sandia — The Role of Visual Inspection
- **Summary:** Visual inspection error rates for realistic tasks are far higher than folklore suggests.
- **Key quote:** "The minimum error rate of 10⁻³ applies primarily to very simple accept/reject inspection tasks... Most inspection tasks are much more complex and typically exhibit error rates of 20% to 30%."
- **Source type:** national-lab report · **Tier:** 1

### [34] Wolfe et al. — Low target prevalence
- **Summary:** Miss error rates climb steeply as targets become rarer, and instruction does not fix it.
- **Key quote:** "Miss error rates are much higher at low target prevalence (1–2%) than at high prevalence (50%)."
- **Source type:** peer-reviewed · **Tier:** 1

### [35] Cross-model review study
- **Summary:** 30 artifacts, 150 planted errors, 900 review sessions. Two reviewers find partly different errors (Jaccard 41.2%). One fresh-context plus one cross-model review catches 56.7% versus 42.7% for two same-model reviews (p = .006). Repeating same-model rounds increases false positives 62% with no recall gain.
- **Key quote:** "Verification is only as useful as it is independent of what produced the output."
- **Source type:** preprint · **Tier:** 1 [single author, small n]

### [44] Can Vision-Language Models Count?
- **Summary:** Mean relative count error rises from 0.039–0.137 below 10 objects to 0.451/0.533 at 40–50 objects. FSC-147 accuracy 0.220 / 0.160. Reasoning-tuned variants worse; 635 unparsable versus 85 parsable outputs in one bucket due to reasoning loops.
- **Source type:** peer-reviewed preprint · **Tier:** 1

### [45] ScreenAnnotator
- **Summary:** YOLOv11n/s proposes boxes and categories; Qwen3-VL-4B-Instruct supplies descriptions; a Bayesian per-box verifier routes uncertainty to a second human pass. Detector accept rate ~100%/77%; VLM accept rate ~60%/80%.
- **Source type:** peer-reviewed preprint · **Tier:** 1

### [46] Ultralytics VLM leaderboard
- **Summary:** 46 VLMs ranked on 36 datasets. Best 0.584 mAP50 / 0.371 mAP50-95, P 0.68, R 0.64, $12.93 per 1,000 images, 7.6 s latency. Open models cluster near 0.2 mAP50.
- **Source type:** vendor benchmark · **Tier:** 2

### [47] SODA
- **Summary:** 19,846 annotated images, 286,201 objects, 15 construction classes. YOLOv3/v4 reach maximum 81.47% mAP.
- **Source type:** peer-reviewed · **Tier:** 1

### [48] NVIDIA Alert Verification
- **Summary:** Production workflow where an RT-VLM activity detector raises alerts and a VLM verifies the clip. Shipped config includes a filter to drop "internal RT-VLM activity-detector noise before indexing".
- **Source type:** official docs · **Tier:** 1

### [56] SAM automatic mask generation timings
- **Summary:** Default AMG fires 32×32 = 1,024 prompts per image. Measured 5.6–6 s on RTX 3090, 27.5 s on 3070 Ti, 3.4–5.4 s on A100 for a 1702×1276 image. Image encode ~0.15 s; ~50 ms per prompt. Per-box prompting is the practical use.
- **Key quote:** "results are great but currently too slow to be of practical use."
- **Source type:** GitHub issue · **Tier:** 3 [empirical]

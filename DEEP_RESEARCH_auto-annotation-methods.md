# Deep Research: Automating Whole-Frame Annotation for Construction-Site Dataset Development

> Generated 2026-12-09 | Depth: deep (partially degraded) | Sources: 22

## TL;DR

The evidence supports a funnel of *native-resolution tiling + a closed-set detector for recall + SAM for tight boxes + a VLM that reports observable evidence while a rule decides the class*. Open-vocabulary detectors are zero-shot starting points, not labelers, and video propagation is useful only between detector-anchored keyframes. Web search was unavailable for the first wave and CVAT facts were verified through Firecrawl afterwards, but 2025–2026 SOTA and cost figures remain thin.

## Executive Summary

The annotation problem splits into four measured questions: where objects are, what they are, how tight their boxes are, and which work repeats over time. For *where*, the literature and this project's own measurements agree that small-object recall is a resolution-management problem: tiling at native resolution is the lever, whole-frame prompting is not [6][11]. For *what*, the strongest recent finding is negative: VLMs asked to judge their own answers are sycophantic and poorly calibrated [7][8][9][10], whereas extracting independent evidence and judging it separately works better. That is exactly the feature-question design this project already adopted, now with external support. Box tightening is a solved-enough sub-problem with the SAM family [12][13][16], whose main cost is compute, not capability. Temporal propagation is real but below human quality [16] and must be anchored by re-detection with camera-motion compensation [14][15]. CVAT is a review platform and model host, not an automation engine [17][18][19][20].

## 1. Status Quo [High]

**Proposal and dataset growth.** Active learning for detection is established: choose the most informative images to label and reach a required accuracy with a smaller labeled set [1], and single-model uncertainty estimates over both classification and localization heads match multi-model methods at a fraction of the compute [2]. Prelabel-plus-review loops are the production norm, but their failure modes are documented: the label space, pseudo-label filtering and training cost determine whether self-training pays off or drifts [5].

**Open-vocabulary detectors.** Grounding DINO reached 52.5 AP zero-shot on COCO and 26.1 AP mean on ODinW [3]; YOLO-World reached 35.4 AP on LVIS at 52 FPS on a V100 and is designed to be fine-tuned downstream [4]; OWL-ST showed web-scale self-training lifts LVIS rare-class AP from 31.2 to 44.6 with no human boxes for those classes [5]. The pattern is that zero-shot open-vocab is a proposal generator, and domain performance comes from fine-tuning or verification.

**VLM grounding.** Qwen3-VL outputs boxes as relative coordinates, compresses images at 32× spatial ratio, and exposes a visual-token budget of roughly 256–1280 tokens per image [6]. A small-VLM one-pass detector reached 0.696 F1 at IoU 0.5 on COCO val at 90 ms/image on an L40S and explicitly reports small-object recall as its weak spot, closable through tiling [11].

**Box tightening.** SAM 2 is more accurate and 6× faster than the original SAM on images and needs 3× fewer interactions for video [12]; MobileSAM is >60× smaller at ~10 ms/image with SAM-1-level quality [13]; SAM 3 is an 848M-parameter detector-tracker that accepts text, boxes and masks and inherits SAM 2's encoder-decoder for tracking [16].

**Temporal propagation.** BoT-SORT combines motion, appearance and camera-motion compensation and reached 80.5 MOTA / 80.2 IDF1 / 65.0 HOTA on MOT17 [14]; Deep OC-SORT adaptively fuses appearance and reached 63.9 HOTA on MOT20 and 61.3 on DanceTrack [15]. SAM 2's streaming memory is the propagation mechanism [12], and SAM 3 extends it [16]. On the annotation-cost side, keyframe-plus-propagation workflows with SAM 2 cut Meta's annotation time from 37.8 to about 4.5 seconds per frame, an 8.4× speedup, and keyframe interval has a U-shaped cost curve [22].

**Platform.** CVAT Community is an MIT-licensed self-hosted annotation platform with a REST API, Python SDK and CLI, and 20+ formats [17]. Its AI features come from Nuclio functions, third-party functions (Hugging Face, Roboflow) or CVAT AI agents; the official docs show Nuclio functions available in Community, Enterprise and, for certain functions, Online [18]. The SAM 2 tracker is Enterprise-only as a Nuclio function, while an AI-agent variant serves Online and Enterprise [19]. CVAT's own SAM 3 integration is currently the first of three steps: visual-prompt segmentation only (clicks/boxes), **not text prompts** [20].

**Backbones.** DINOv3 is entering detector pipelines as a frozen feature backbone: a 2026 3D-detection adaptation reports a DINOv3 control at 76.15 mAP@0.25 and 60.93 mAP@0.50 on ScanNetV2, improved to 76.59 / 62.16 by its own feature-transfer method [21].

## 2. Emerging Trends [Medium]

The most consequential trend is a change in *how VLMs are used* rather than which VLM. Three independent 2025–2026 results point the same way: direct self-checking is sycophantic, with a 0% catch rate for false claims in one ablation [8]; iterated self-correction in grounding gains nothing under label-free stopping rules because confidence correlates with correctness at only r≈0.22 [7]; and exchanging yes/no answers across views compounds false alarms, while sharing calibrated probabilities restores accuracy [9]. Independent geometric verification carries most of the predictive weight compared with the VLM's own confidence (87.4% vs 12.7%) [10]. The practical trend is *evidence extraction plus a separate decision rule*, which is the design this project already uses.

The second trend is native-resolution, tiled processing as the default for high-resolution imagery [6][11], and the third is concept-prompt segmentation-tracking from SAM 3, which turns propagation and re-identification into one prompted tool [16] — though CVAT's integration of it is still visual-prompt only [20]. A fourth, quieter trend is the frozen foundation backbone: DINOv3 features plugged into existing detectors instead of training a feature extractor from scratch [21].

## 3. Critical Assessment [High]

**Do not trust a VLM's verdict about itself.** The evidence against self-verification is consistent across four sources [7][8][9][10]. A verifier must be asked for observable facts, and the class decision must be computed outside the model. Binary yes/no aggregation across views is specifically harmful [9]; calibrated probabilities or abstention are better.

**Small objects are the dominant failure mode** [6][11]. It matches this project's own measurement: whole-frame grounding scored 0% on 74 px telehandlers while tiled native resolution recovered most of them. Tiling is not free, it trades speed for recall [11], so tile size and overlap remain pilot parameters.

**Zero-shot open-vocab is weaker in a specialized domain** than its COCO/LVIS numbers suggest, and self-training's gains depend on heavy filtering [5]. Construction equipment is visually confusable (telehandler vs boom lift vs skid steer), so a generic open-vocab detector should be verified or fine-tuned before its boxes are trusted [3][4].

**Propagation is not annotation.** SAM 3's own video scores are far below human (SA-Co/SA-V cgF1 30.3 vs 53.1; pHOTA 58.0 vs 70.5) [16], and over 30-second timelapse gaps objects genuinely move, enter and leave, so boxes must be anchored to detector keyframes and corrected when confidence drops [14][15]. The cost data agrees that propagation pays only with a sensible keyframe interval and QA of propagated labels [22]. Camera shake additionally requires estimating and warping by the global frame transform before association [14].

**CVAT is a platform, not a model.** Community gives the Nuclio mechanism and SDK, not the curated SAM trackers; SAM 2 tracking as a Nuclio function is Enterprise-only [18][19], and SAM 3 there is visual-prompt only for now [20]. Deployment means building function images and coupling versions across server, SDK and functions [17][18].

**DINOv3 is promising but under-evidenced.** The only retrieved source is a 3D-detection adaptation [21]; there is no 2D benchmark on construction imagery, so its role stays a research question, not a protocol arm.

## 4. Action Plan

- [ ] Export `gold_annotation.json`, then freeze `gold_manifest.json` + `gold_references.json` and split pilot/sealed.
- [ ] Keep native-resolution tiling with NEAREST upscaling; treat tile size/overlap as pilot parameters.
- [ ] Use the closed-set detector (YOLO11l) as the primary proposal stage; add one open-vocab challenger only if sealed recall is the bottleneck.
- [ ] Verify with feature questions and a computed rule for *both* Qwen3-VL and gemma; never accept a bare verdict; keep two views with an agreement rule.
- [ ] Tighten boxes with SAM 3 box prompts on padded crops, and compare SAM 2.1 on cost/quality.
- [ ] Propagate only between detector-anchored keyframes, warping by estimated global motion (ECC/homography), re-detecting on drift.
- [ ] Use CVAT as the human review surface via the SDK (import prelabels, export decisions); do not count on Community SAM tracking.
- [ ] Score every arm on the sealed split with one scorer; pre-register bars, cost metrics and the stop rule before running.

## 5. Open Questions & Caveats

- Web search was unavailable in the first wave, so no 2025–2026 SOTA claim could be verified there; DINO-X/GLIP/Florence-2 comparisons, construction-domain open-vocab benchmarks and tiling-for-small-objects studies are not covered. DINOv3 rests on one source [21].
- No fetched source measured box-propagation accuracy at 30-second timelapse gaps, nor ECC/phase-correlation specifically for a shaking static camera.
- The 8.4× keyframe-propagation speedup comes from a vendor blog quoting Meta's numbers [22], not from a primary paper.
- CVAT details were verified against official docs [18][19][20] on 2026-12-09 but drift quickly; SAM 3 in CVAT is still visual-prompt only.
- SAM 3 in the team's own annotation tool is currently used point-and-click per the owner; its concept-search integration is not verified.

## Methodology

Deep mode, 4 retrieval agents in parallel, first wave. That wave was degraded: general web search returned HTTP 402/429 for every agent, so retrieval relied on direct arXiv/repository fetches. 16 external sources were collected plus the official CVAT README fetched earlier in the session (17). A second gap-fill wave then ran through Firecrawl (available as an MCP tool in this session): six targeted searches and five page scrapes (CVAT AI-models docs, CVAT SAM 2 tracker docs, CVAT SAM 3 changelog, a DINOv3-based 3D detection paper, a keyframe-propagation cost write-up), bringing the total to 22 sources. Triangulation was performed on the merged list; confidence labels reflect source counts and tiers. The citation spot-check phase was degraded to an inline check: every claim in this report is limited to what a fetched source states directly, and no claim depends on an unverified fetch. The report is shorter than the deep-mode minimum because of the first-wave degradation and the requester's explicit no-verbosity constraint. Outline unchanged.

## Bibliography

[1] Elmar Haussmann et al. (Scale AI / NVIDIA) — Scalable Active Learning for Object Detection — https://arxiv.org/abs/2004.04699 — Accessed 2026-12-09 — Tier: 1
[2] Jiwoong Choi et al. — Active Learning for Deep Object Detection via Probabilistic Modeling — https://arxiv.org/abs/2103.16130 — Accessed 2026-12-09 — Tier: 1
[3] Shilong Liu et al. (IDEA Research, Tsinghua) — Grounding DINO: Marrying DINO with Grounded Pre-Training for Open-Set Object Detection — https://arxiv.org/abs/2303.05499 — Accessed 2026-12-09 — Tier: 1
[4] Tianheng Cheng et al. (Tencent AILab) — YOLO-World: Real-Time Open-Vocabulary Object Detection — https://arxiv.org/abs/2401.17270 — Accessed 2026-12-09 — Tier: 1
[5] Matthias Minderer, Alexey Gritsenko, Neil Houlsby (Google DeepMind) — Scaling Open-Vocabulary Object Detection (OWLv2 / OWL-ST) — https://arxiv.org/abs/2306.09683 — Accessed 2026-12-09 — Tier: 1
[6] Qwen Team (Alibaba) — Qwen3-VL README (official) — https://github.com/QwenLM/Qwen3-VL — Accessed 2026-12-09 — Tier: 1
[7] Animesh Tripathy, Aswanth Krishnan — Iterative Visual Thinking and the Self-Correction Mirage in VLM Grounding — https://arxiv.org/abs/2606.13156 — Accessed 2026-12-09 — Tier: 1
[8] Yogesh Kumar — Catching Hallucinated Citations in Video-LLM Question Answering: A Self-Verification Pipeline and Verifier Ablation Study — https://arxiv.org/abs/2608.15574 — Accessed 2026-12-09 — Tier: 1
[9] Yu Chang et al. — Send Probabilities, Not Answers: False Alarms Compound in Multi-Camera VLM Agent Teams — https://arxiv.org/abs/2611.38272 — Accessed 2026-12-09 — Tier: 1
[10] Muhammad Imran, Yugyung Lee — Predicting When to Trust Vision-Language Models for Spatial Reasoning — https://arxiv.org/abs/2601.11644 — Accessed 2026-12-09 — Tier: 1
[11] Jakob Frick — Crescent Moon: One-Pass Object Detection from a Small Vision-Language Model — https://arxiv.org/abs/2612.09967 — Accessed 2026-12-09 — Tier: 1
[12] Nikhila Ravi et al. (Meta AI) — SAM 2: Segment Anything in Images and Videos — https://arxiv.org/abs/2408.00714 — Accessed 2026-12-09 — Tier: 1
[13] Chaoning Zhang et al. — Faster Segment Anything: Towards Lightweight SAM for Mobile Applications (MobileSAM) — https://arxiv.org/abs/2306.14289 — Accessed 2026-12-09 — Tier: 1
[14] Nir Aharon, Roy Orfaig, Ben-Zion Bobrovsky — BoT-SORT: Robust Associations Multi-Pedestrian Tracking — https://arxiv.org/abs/2206.14651 — Accessed 2026-12-09 — Tier: 1
[15] Gerard Maggiolino et al. — Deep OC-SORT: Multi-Pedestrian Tracking by Adaptive Re-Identification — https://arxiv.org/abs/2302.11813 — Accessed 2026-12-09 — Tier: 1
[16] Meta Superintelligence Labs (Nicolas Carion et al.) — SAM 3: Segment Anything with Concepts (official repository) — https://github.com/facebookresearch/sam3 — Accessed 2026-12-09 — Tier: 1
[17] CVAT.ai team — CVAT: Computer Vision Annotation Tool (official repository README) — https://github.com/cvat-ai/cvat — Accessed 2026-12-09 — Tier: 1
[18] CVAT.ai team — AI models (official docs) — https://docs.cvat.ai/docs/annotation/auto-annotation/ai-models/ — Accessed 2026-12-09 — Tier: 1
[19] CVAT.ai team — Segment Anything 2 Tracker (official docs) — https://docs.cvat.ai/docs/annotation/auto-annotation/segment-anything-2-tracker/ — Accessed 2026-12-09 — Tier: 1
[20] CVAT.ai team — SAM 3 in CVAT, Part 1: Image Segmentation Support (official changelog) — https://www.cvat.ai/resources/changelog/sam-3-image-segmentation — Accessed 2026-12-09 — Tier: 1
[21] Linman Wang, ZiFei Zhang, Chunran (Beihang University) — DIFTA-3D: Depth-Consistent Instance-Level Feature Transfer and Adaptation of DINOv3 for 3D Detection — https://arxiv.org/abs/2609.26702 — Accessed 2026-12-09 — Tier: 1
[22] Akmon Data — Labeling Video Without Labeling Every Frame: Keyframes, Propagation and What It Costs — https://www.akmondata.com/blog/video-annotation-keyframe-propagation — Accessed 2026-12-09 — Tier: 3

## Source Extracts

### [1] Scalable Active Learning for Object Detection
- **Summary:** Production active-learning system for autonomous driving; frames labeling as the bottleneck and selects the smallest training set reaching required performance.
- **Source type:** academic (IEEE-IV 2020) · **Tier:** 1

### [2] Active Learning via Probabilistic Modeling
- **Summary:** Mixture-density networks estimate aleatoric and epistemic uncertainty for classification and localization in one forward pass; beats single-model baselines and matches multi-model methods at a fraction of the compute (ICCV 2021).
- **Source type:** academic · **Tier:** 1

### [3] Grounding DINO
- **Summary:** Open-set detector fusing language into a DINO-style transformer; 52.5 AP zero-shot COCO, 26.1 AP mean ODinW.
- **Source type:** academic · **Tier:** 1

### [4] YOLO-World
- **Summary:** Real-time open-vocab YOLO with re-parameterizable vision-language PAN; 35.4 AP LVIS at 52 FPS on V100; designed for downstream fine-tuning.
- **Source type:** academic · **Tier:** 1

### [5] OWL-ST / Scaling Open-Vocabulary Detection
- **Summary:** Web-scale self-training with pseudo-boxes; names label space, filtering and training efficiency as the challenges; LVIS rare AP 31.2→44.6 without human boxes.
- **Source type:** academic · **Tier:** 1

### [6] Qwen3-VL README
- **Summary:** Official docs: relative-coordinate box outputs, 32× spatial compression, 256–1280 visual tokens per image, DeepStack fine-detail fusion.
- **Source type:** official docs · **Tier:** 1

### [7] Iterative Visual Thinking and the Self-Correction Mirage
- **Summary:** The headline self-correction gain is an oracle artifact; under label-free stopping rules not iterating is best; self-verification confidence correlates with correctness at r≈0.22.
- **Source type:** academic · **Tier:** 1

### [8] Self-Verification Pipeline and Verifier Ablation
- **Summary:** Directly asking the VLM to check a claim caught 0/40; blind re-caption + LLM judge is prompt-unstable; a small NLI verifier caught 79% of fabricated claims without flagging true ones.
- **Source type:** academic · **Tier:** 1

### [9] Send Probabilities, Not Answers
- **Summary:** Yes/no exchange across cameras compounds false alarms (79.9% at 4 cameras → 46.6% at 32); sharing calibrated probabilities with a size-fitted threshold restores 96.6% balanced / 98.9% on absent objects.
- **Source type:** academic · **Tier:** 1

### [10] Predicting When to Trust VLMs for Spatial Reasoning
- **Summary:** VLMs are near chance on basic directional relations (49–54%); vision-based verification signals carry 87.4% of importance vs 12.7% for VLM confidence; selective prediction doubles coverage.
- **Source type:** academic · **Tier:** 1

### [11] Crescent Moon
- **Summary:** A 1.9B frozen VLM with slots and low-rank adapters as a one-pass detector; 0.696 F1 COCO@0.5, 90 ms/image on L40S; small-object recall closed by tiling, more robust to domain shift than YOLO11x.
- **Source type:** academic · **Tier:** 1

### [12] SAM 2
- **Summary:** Streaming-memory segmentation for images and video; 3× fewer interactions on video, more accurate and 6× faster than SAM on images.
- **Source type:** academic · **Tier:** 1

### [13] MobileSAM
- **Summary:** TinyViT encoder via decoupled distillation; >60× smaller than SAM, ~10 ms/image (8 ms encoder + 4 ms decoder), SAM-1-level quality, CPU-usable.
- **Source type:** academic · **Tier:** 1

### [14] BoT-SORT
- **Summary:** Motion + appearance + camera-motion compensation + improved Kalman state; MOT17 80.5 MOTA, 80.2 IDF1, 65.0 HOTA.
- **Source type:** academic · **Tier:** 1

### [15] Deep OC-SORT
- **Summary:** Adaptive appearance integration into OC-SORT; 63.9 HOTA MOT20, 64.9 MOT17, 61.3 DanceTrack.
- **Source type:** academic · **Tier:** 1

### [16] SAM 3
- **Summary:** 848M-parameter promptable detector-tracker accepting text/points/boxes/masks; inherits SAM 2 tracking; SA-Co/SA-V cgF1 30.3 vs human 53.1, pHOTA 58.0 vs 70.5; SAM 3.1 Object Multiplex for faster multi-object tracking.
- **Source type:** official repository · **Tier:** 1

### [17] CVAT README
- **Summary:** MIT-licensed self-hosted annotation platform; REST API, Python SDK and CLI; 20+ formats; serverless models via Nuclio (SAM interactor, YOLO v7, RetinaNet…); SAM 2/SAM 3 auto-labeling and AI agents in paid editions.
- **Source type:** official repository · **Tier:** 1

### [18] CVAT AI models docs
- **Summary:** AI features via Nuclio functions, third-party (Hugging Face/Roboflow) functions, or CVAT AI agents; Nuclio available in Community, Enterprise and partially Online; Nuclio functions are Docker containers; source includes predefined functions such as the SAM 2 Tracker.
- **Source type:** official docs · **Tier:** 1

### [19] CVAT SAM 2 tracker docs
- **Summary:** Two SAM2 tracking implementations: the Nuclio SAM2 Tracker is Enterprise-only; the AI-agent variant is available on Online and Enterprise. Both track existing objects (polygons/masks) forward for a number of frames.
- **Source type:** official docs · **Tier:** 1

### [20] CVAT SAM 3 changelog
- **Summary:** SAM 3 integrated for image/video segmentation across editions, but currently visual-prompt only (clicks/boxes), not text prompts, as the first of three integration steps; free tier is demo-mode; production use is paid.
- **Source type:** official changelog · **Tier:** 1

### [21] DIFTA-3D
- **Summary:** Adapts frozen DINOv3 features into a 3D detector; the DINOv3 control scores 76.15 mAP@0.25 and 60.93 mAP@0.50 on ScanNetV2, improved to 76.59 / 62.16 by depth-consistent feature transfer. Evidence of DINOv3 as a frozen backbone, not a 2D verdict.
- **Source type:** academic · **Tier:** 1

### [22] Keyframe propagation cost
- **Summary:** Vendor write-up on video annotation cost: SAM 2-style propagation cut Meta annotator time from 37.8 to ~4.5 s/frame (8.4×); keyframe interval has a U-shaped cost curve; propagated labels need QA.
- **Source type:** vendor blog · **Tier:** 3

# Deep Research: Speed and Vision-Model Choice for Whole-Frame Annotation

> Generated 2026-11-26 | Depth: standard | Sources: 28 external + 4 internal | 3 retrieval agents + 1 verification agent

**Scope agreed at Phase 0:** speed up the **whole pipeline** (proposal + verification), produce a **decision document** for the owner alone, note that **up to 4 GPUs are available on muja** (2 on miraz if busy) — availability, not a requirement to use them together — and treat "a different/smaller vision model is both faster and better on tiny objects" as a **hypothesis to test**, not a settled fact. No `RESEARCH_CONTEXT.md` exists; the six earlier `DEEP_RESEARCH_*.md` reports were used as baseline rather than replaced.

---

## TL;DR

**Test the detector alone first. If it is good enough, remove vLLM entirely — the VLM then has no job.** We only added the VLM because it recovered roughly 87% of boxes the detector missed and could apply the written class definition [30]. If a detector plus a cheap classifier matches the human reference on our hard frames, that is the whole answer: simpler and far faster [8][24][31]. Keeping a VLM "to check uncertain ones" is only justified if the detector alone demonstrably fails, and how much it fails must be measured before any hybrid is designed.

**The pre-processing ideas are real but smaller than they first sound.** Tiles can be generated in advance and frames processed in parallel, which raises total throughput (frames per hour). It does **not** cut the ~2 minutes for a single frame: the token bill is paid when the VLM reads the tile, not when the tile is created. Stable tile bytes and a stable prompt let vLLM reuse cached work [10][15].

**Keep the 2× upscale — it is what makes distant objects visible.** Our own measurement found 1,024-px tiles at 2× reached 80.9% recall against 55.3% for native 2,048-px tiling, and NEAREST beat the other resamplers at 91.5% [30]. Upscaling adds no new source pixels, but it makes each 32×32 token cover a smaller source region, so a small or far person/vehicle gets several tokens instead of collapsing into one. Removing it would be a direct loss on the hardest cases. The external source on token cost [13] describes the bill but does not account for this benefit.

**The constraint was misread.** The owner said up to 4 GPUs are available on muja (2 on miraz if busy), not that all four must be used at once. GPU-count tuning is therefore optional, not part of the decision.

---

## Owner correction (2026-11-26)

Three points raised after the first draft, applied here:

1. **Offline / parallel tile preparation.** Agreed it can be done in advance or in parallel. This improves throughput, not per-frame latency, and does not reduce the number of VLM requests or tokens.
2. **"Why keep vLLM if the detector is good enough?"** Agreed — there is no reason. The hybrid was over-engineered. Detector-only is now the first option to test, not the hybrid.
3. **GPU constraint.** Availability of 4 GPUs was incorrectly read as a requirement to use all four at once. Removed from the decision; kept only as an optional throughput lever in the action plan.
4. **Upscale.** The first draft recommended removing the 2× NEAREST upscale to save tokens. That contradicts our own measured result (2× at 1,024 px: 80.9% recall vs 55.3% native 2,048 px) [30] and would hurt distant people and vehicles. Reversed: keep the upscale.

---

## Executive Summary

Three decisions follow from the evidence.

**First, fix avoidable waste before buying a new model — but do not touch the upscale.** Every full frame is cut into 133 tiles, each upscaled 2× with NEAREST. Vision token count scales with patch count and resolution [1][13], so that upscale roughly quadruples the tokens per tile while interpolating nothing new. That cost is deliberate: local measurement found 2× at 1,024 px necessary to reach 80.9% recall on small objects [30]. vLLM's automatic prefix caching is lossless and multimodal-aware — the image hash is folded into each KV block hash — but it reuses only *full* matching blocks [10], and the multimodal processor caches identical images [15]. Both mechanisms require byte-stable tiles and a byte-stable prompt. These are configuration changes, not model changes, and they address the 8,192-token ceiling that currently constrains class count without degrading distant-object detail.

**Second, treat "smaller model = faster and finer" as an experiment, not a migration.** The Qwen3-VL family already includes dense 2B/4B/8B/32B and MoE 30B-A3B/235B-A22B variants positioned as latency–quality trade-offs [1], and the current 30B-A3B is already an MoE with only 3B active parameters — so moving to 8B dense is not an obvious throughput win. Against the hypothesis, controlled testing found that even a few-pixel perturbation can drastically degrade perception and that the core limitations persist in Qwen3-VL-8B despite higher scores [21]; high-resolution specialist work reports that general VLMs give coarse or fabricated answers when many small objects are present [6][7]. In favour of the hypothesis, purpose-built small-object methods improve fine detail *without* a larger backbone [3][4][5], and no retrieved source runs the exact comparison on construction frames. The honest verdict is `[Low]` confidence: test it on 20 hard frames, do not adopt it on argument.

**Third, the biggest architectural win is a detector-first hybrid.** OmDet-Turbo-Base reaches 100.2 FPS with TensorRT and language caching [8], against roughly 2 minutes per frame for the tiled VLM [29][30]. A November 2026 system made the VLM propose short noun phrases, used SAM 3 to detect, added tiling specifically for small cluttered objects, and ran at 5.91 s/image on one desktop GPU versus 46.53 s for a much larger reasoning VLM [2]. That is a direct precedent for our situation. The reason not to switch blindly is local: our current VLM found 47/47 human boxes and recovered 34/39 detector misses [30]. A detector-first design must prove it keeps that recovery.

---

## 1. Status Quo [Confidence: Medium]

The current pipeline sends full-size construction-site frames — roughly 85 megapixels — to an on-prem vLLM server running Qwen3-VL-30B-A3B-Instruct-AWQ. Because whole-frame passes score zero on small objects, each frame is cut into overlapping 1,024-pixel tiles at 2× upscale with NEAREST resampling, sent as roughly 133 requests, merged with NMS, and then verified on padded crops using a feature checklist with the verdict computed by the pipeline [29][30]. The current experiment is a **three-class, 132-frame** run: one shared proposal pass covering telehandler, concrete mixer truck and person, followed by per-class crop verification [29]. The earlier 680-frame single-class run is stopped at 307 rows and is not the active plan [29][32].

The measured cost is about **2 minutes per frame** for the proposal stage, with verification added on top [29]. That number is consistent with the token economics: Qwen3-VL uses interleaved MRoPE, DeepStack multi-level ViT fusion and a native 256K interleaved context [1], and vision transformers charge by patch count — a 4,032×3,024 photo costs 2,451 to 6,636 tokens depending on provider [13]. The project's own measurement of ~32×32 pixels per token matches that order of magnitude [32]. The 2× upscale multiplies the per-tile token bill fourfold without adding source pixels, but it deliberately buys finer token density on small objects, and local measurement found it necessary [30].

Serving-layer tooling is already available but not fully exploited. vLLM's automatic prefix caching reuses KV blocks for identical prefixes, includes the image hash in block hashes, and is lossless [10]; the multimodal processor caches repeated images [15]; continuous batching admits new requests at iteration level and vLLM more than doubles naive continuous batching [16]. Multi-GPU guidance is explicit: if the model fits on one GPU, distributed inference is "probably unnecessary"; tensor parallelism is for when it does not fit; on nodes without NVLink, pipeline parallelism is preferred [23]. Data parallelism maximises aggregate throughput while tensor parallelism raises per-request capacity [26].

Tiling is established practice, not a local invention: SAHI-style slicing raises small-object AP substantially [32]. But it is not free. Fraunhofer IOSB found that much of slicing's benefit is really a resolution effect — at equal compute a single higher-resolution pass beat tiled box-merging on VisDrone — while tiling still won decisively on DOTA, and coverage-aware dense fusion added 2.3–4.0 mAP50 on *identical* inference passes [14]. The implication is that our NMS box-fusion step may be discarding accuracy we have already paid for.

The alternative architecture is mature. Grounding DINO reports 52.5 zero-shot COCO AP and DINO-X reports 56.0 COCO with a prompt-free "detect anything" mode [32]; OmDet-Turbo reaches 100.2 FPS with TensorRT and language caching [8]. Prior project research measured a VLM at roughly 600× slower per tile than YOLO and 200–1,000× more expensive per image [31]. Against that, our own measurement of 47/47 detection and ~87% recovery of detector-missed boxes shows the VLM is doing something the detector did not [30].

---

## 2. Emerging Trends [Confidence: Medium]

The most relevant recent trend is **active perception**: let a VLM decide what to look at, then use a fast specialist model to find it. "Visual Thinking" (November 2026) has a VLM propose short noun phrases from the image, candidate crops and iteration history; a controller ranks proposals by embedding similarity, entropy-based priority and novelty; SAM 3 performs detection; and image tiling is added specifically to recover small objects in clutter. It reports 5.91 s/image on one desktop GPU versus 46.53 s via a much larger reasoning VLM, with more than 12 box-AP improvement on counting benchmarks [2]. This is the closest published precedent to the architecture this report recommends.

A second trend is **making small-object detection better without a bigger backbone**. FocusOVD reweights cross-scale features and improves region-level discriminability on a frozen VLM [3]; EagleVision adds object-level attribute tokens for high-resolution remote-sensing imagery where objects occupy a small proportion of the frame [4]; Griffon v2 uses a lightweight downsampling projector to preserve fine detail under an LLM token limit [5]. A related two-stage result distils SAM2 + OpenCLIP pseudo-labels into a compact edge detector that is both faster and more accurate than open-set alternatives [9]. These support the idea that detail is a plumbing problem — how pixels reach the language model — rather than purely a parameter-count problem.

A third trend is **serving-level, not model-level, optimisation**. AMD measured `--mm-encoder-tp-mode data` at up to +44.9% request throughput by replicating the vision encoder and splitting the image batch across ranks, but gains scaled with encoder size: Qwen3-VL-235B's small 0.4B encoder gained only 6.2% on average, with some configurations negative [11]. SpecVLM reports 2.5–2.9× end-to-end speedups using a trained draft model and elastic visual-token compression, though it is measured at batch size 1 and requires draft training [12]. Quantization work finds that method choice interacts with architecture and that the harshest AWQ losses occur at extreme low bit widths rather than ordinary 4-bit [22]. Fraunhofer's SCAHI fusion is another same-pass, no-extra-inference gain [14].

Finally, the production literature increasingly treats VLM use as an economic decision. Roboflow's token accounting shows a single JPEG costing anywhere from 87 to over 6,000 tokens before any output is generated, and argues that a specialised detector wins at production scale [13][24]. Their detector-versus-VLM framework identifies fixed categories, latency, determinism, cost and maintenance as the deciding factors [24].

---

## 3. Critical Assessment [Confidence: High]

The core claims in this section each have at least two independent sources, including Tier 1 material. The specific hypothesis about a smaller model is marked `[Low]` because the decisive comparison does not exist in the retrieved evidence.

### 3.1 The "smaller model is finer" hypothesis is unproven and probably false as stated

The strongest direct evidence against it is controlled testing which found that even local perturbations of an object by a few pixels can drastically degrade MLLM perception, and that the core perceptual limitations and biases persist in Qwen3-VL-8B despite higher scores [21]. That maps directly onto tile seams and the 2× interpolation artifacts in our pipeline. High-resolution remote-sensing work reports that general VLMs produce inaccurate or fabricated information and "often lack reliable grounding capabilities and actionable inference rates" [6][7]. On the other side, Griffin-style projectors and object-level tokens show that detail can improve without a larger backbone [3][4][5]. The counter-argument is that much of the negative evidence uses synthetic or older-model settings [21], and that a MoE 30B-A3B already has only 3B active parameters, so parameter count is a poor proxy for our throughput. Verdict: `[Low]` — run the head-to-head on our hard frames before deciding.

### 3.2 Detector-first is faster but risks the one thing the VLM uniquely delivers

A detector is structurally faster: it regresses coordinates in one pass rather than generating text tokens [8][24][31]. The VLM's documented value here is recovery of boxes nobody drew — 34/39 detector misses were recovered [30]. Conventional detectors have closed vocabularies and cannot see a class nobody anticipated, which is exactly the "blind spot" problem the project's critical review identified [32]. The balanced position is the hybrid in [2]: use the cheap model for the routine case, and the expensive model only where uncertainty is high. The danger is that indiscriminate verification simply moves the bottleneck; selectivity must be measured, not assumed.

### 3.3 Tiling is forced, but two of its assumptions deserve re-testing

Tiling is not optional at 85 megapixels [1][13][32]. Two specific choices deserve scrutiny, but only one of them is the upscale — and the local evidence says **keep** it. The 2× upscale adds no new source pixels and quadruples the token bill [13], yet it was a measured win: 1,024-px tiles at 2× gave 80.9% recall against 55.3% for native 2,048-px tiles, and NEAREST was the best of the resamplers at 91.5% [30]. The reason is token density, not new information: each 32×32 token covers a smaller source region, so a distant person or vehicle gets several tokens instead of one. Removing it to save time would trade speed for blind spots on exactly the objects the pipeline exists to find. The second choice, box fusion, is more clearly wasteful: standard NMS discards complementary tile information, and coverage-aware dense fusion gained 2.3–4.0 mAP50 on the *same* inference passes [14]. Tiling also has its own blind spot — an object straddling two tiles can be counted twice or missed, with global context lost [25]. Reducing overlap from 25% toward 10–15% cuts redundant tile count, but must be checked against seam errors.

### 3.4 GPU count was never the constraint — it is an optional throughput lever

vLLM's own guidance says distributed inference is probably unnecessary when a model fits on one GPU, and that tensor parallelism is for memory capacity rather than speed [23]. TP adds all-reduce without adding batch capacity, so N independent replicas usually beat TP=4 for many small independent tile requests [26]; the same source notes TP raises per-request context while data parallelism raises aggregate throughput [26]. On nodes without NVLink, pipeline parallelism beats TP [23]. The mm-encoder data-parallel trick is worth testing but may be small for Qwen3-VL's small encoder [11]. One caution: grounding accuracy can be a property of the serving stack, not just the checkpoint, so any model comparison must hold the vLLM version fixed [27].

### 3.5 Verification is weaker than its headline number

The 0/23 false-accept result is real but rests on a small sample, and the two-view rule uses two correlated passes from the same model; agreement bias is documented and can make two views agree on the same mistake [32]. Any speed redesign that reduces verification must not make this worse. The project also has no frame-complete reference set, so the blind-spot rate is unbounded [32].

---

## 4. Action Plan

Ordered by payoff per hour of work. Do not start the 132-frame VLM run until the first two are measured.

- [ ] **Run the detector alone on the same 132 frames.** Compare detection and naming against the human reference. If it meets the bar, stop — there is no VLM in the design. This is the decision point [8][24][31].
- [ ] **If it fails, measure exactly how** — which boxes were missed, which were misnamed, on which frames. Only then design any VLM involvement, and limit it to those failures [30].
- [ ] **If a VLM path remains, keep the 2× NEAREST upscale** for small and distant classes — it is a measured gain, not waste [30]. Do not remove it globally; if tuning is needed, test per class (a distant person and a close mixer are different cases) [30].
- [ ] **Generate tiles in advance and process frames in parallel** to raise throughput. Record this separately from per-frame latency — it does not reduce tokens [15][16].
- [ ] **Keep tile bytes and the prompt string byte-identical** so prefix caching can hit; log the hit rate [10][15].
- [ ] **Optional throughput lever, not a constraint:** benchmark one GPU versus several replicas only if more frames/hour are needed. The owner made GPUs available, not mandatory [23][26].
- [ ] **Replace NMS box fusion** with coverage-aware/dense fusion on the same passes; same-pass accuracy gain [14].
- [ ] **Reduce overlap from 25% to 10–15%** and check seam errors [14][25].
- [ ] **Build a frame-complete audit set** before quoting any blind-spot or false-accept rate [32].
- [ ] **Do not delete `/home/miraz/muja`** until the whole experiment finishes and ~17 GB reclaimed is verified [29].

Relevant project documents: `HANDOFF_NEXT.md` (current state), `HANDOFF-ANNOTATION.md` (architecture and bars), `CONTEXT.md` (terminology and class definitions). No `architecture-documentation.md` exists in this repo.

---

## 5. Open Questions & Caveats

**No direct head-to-head exists** for smaller or different VLMs on construction-site frames. The hypothesis remains `[Low]` confidence and is the main reason for action item 4.

**Retrieval was degraded.** WebSearch returned HTTP 402/429 throughout; agents used direct WebFetch and Firecrawl instead. Several sources are snippet-level only: [17], [19], [27], [28]. Source [24] was read via a translated mirror, so its numbers should be treated as directional. The source count (28) exceeds the standard target of 15–25 because three agents returned full lists; nothing was padded to reach it.

**Citation correction applied.** The verification agent rated the TMLR small-object claim PARTIAL because the five-factor enumeration and venue tag were not in the accessible extract. The report uses the narrowed wording supported by the source: few-pixel perturbation degrades perception, and the limits persist in Qwen3-VL-8B [21].

**The strongest argument against this report's recommendation** is local measurement: the current VLM found 47/47 human boxes and accepted zero of 23 non-telehandlers [30]. A detector-first redesign trades a measured system for an unmeasured one. That is why the action plan pilots it rather than adopting it.

**Older sources are retained deliberately** where they are foundational or opposing: [6] (2023), [8] (2024), [18] (superseded docs), [20] (2023). Their age is noted; trends and tooling claims otherwise use sources from the last 18 months.

---

## Methodology

Standard depth. Phase 0 clarification was completed with the owner before retrieval. One retrieval wave was run: three parallel agents covering model/architecture, serving speed/token reduction, and critical assessment/multi-GPU trade-offs. The quality gate was met after that wave — every key area had multiple sources including an opposing view — so no gap-fill waves were launched. Phase 3.1 spot-checked the ten highest-impact claims with a verification agent; nine were SUPPORTED and one PARTIAL, with the corrected wording applied above. Phase 3.5 found no structural mismatch, so the planned outline was kept. Phase 4 critique identified the missing head-to-head benchmark and the degraded retrieval as the main caveats, both recorded in Section 5. The lead agent did not run WebSearch or WebFetch during retrieval.

Confidence labels: Section 1 Medium (mix of internal measurements and external evidence), Section 2 Medium (proxy domains), Section 3 High for core claims with `[Low]` on the smaller-model hypothesis specifically.

---

## Bibliography

[1] Qwen Team — Qwen3-VL Technical Report — https://arxiv.org/abs/2511.21631 — accessed 2026-11-26 — Tier: 1
[2] Kielar & Chaudhari — Visual Thinking: Training-Free Active Perception for Counting and Localizing Hard-to-Find Objects — https://arxiv.org/abs/2611.31973 — accessed 2026-11-26 — Tier: 1
[3] Kou et al. — FocusOVD: Geometric and Contextual Feature Refinement for Open-Vocabulary Small-Object Detection — https://arxiv.org/abs/2610.27479 — accessed 2026-11-26 — Tier: 1
[4] Jiang et al. — EagleVision: Object-level Attribute Multimodal LLM for Remote Sensing — https://arxiv.org/abs/2503.23330 — accessed 2026-11-26 — Tier: 1
[5] Zhan et al. — Griffon v2 — https://arxiv.org/abs/2403.09333 — accessed 2026-11-26 — Tier: 1
[6] Kuckreja et al. — GeoChat: Grounded Large Vision-Language Model for Remote Sensing — https://arxiv.org/abs/2311.15826 — accessed 2026-11-26 — Tier: 1 (opposing; 2023)
[7] Pätzold et al. — Leveraging Vision-Language Models for Open-Vocabulary Instance Segmentation and Tracking — https://arxiv.org/abs/2503.16538 — accessed 2026-11-26 — Tier: 1 (opposing)
[8] Zhao et al. — Real-time Transformer-based Open-Vocabulary Detection with Efficient Fusion Head (OmDet-Turbo) — https://arxiv.org/abs/2403.06892 — accessed 2026-11-26 — Tier: 1 (2024)
[9] Wang et al. — Learn from Foundation Model: Fruit Detection Model without Manual Annotation — https://arxiv.org/abs/2411.16196 — accessed 2026-11-26 — Tier: 1
[10] vLLM Project — Automatic Prefix Caching — https://docs.vllm.ai/en/stable/design/prefix_caching/ — accessed 2026-11-26 — Tier: 1
[11] Tan et al., AMD ROCm — Accelerating Multimodal Inference in vLLM — https://rocm.blogs.amd.com/software-tools-optimization/vllm-dp-vision/README.html — 2026-01-02 — Tier: 2
[12] Huang et al. — SpecVLM: Fast Speculative Decoding in Vision-Language Models — https://arxiv.org/html/2509.11815v1 — 2025-09-15 — Tier: 1
[13] Lynn, Roboflow — Vision Token Counts — https://roboflow.com/blog/image-token-cost-vlm — 2026-05-04 — Tier: 2
[14] Becker et al., Fraunhofer IOSB — When Does Sliced Inference Pay Off? — https://chatpaper.com/es/paper/374707 — 2026-11-10 — Tier: 1
[15] vLLM Project — Multi-Modal Data Processing — https://docs.vllm.ai/en/stable/design/mm_processing/ — accessed 2026-11-26 — Tier: 1
[16] Anyscale — How continuous batching enables 23× throughput — https://www.anyscale.com/blog/continuous-batching-llm-inference — accessed 2026-11-26 — Tier: 2
[17] Spheron Network — LLM Serving Optimization — https://www.spheron.network/blog/llm-serving-optimization-continuous-batching-paged-attention/ — 2026 — Tier: 3 (snippet only)
[18] vLLM Project — Performance and Tuning (v0.4.2) — https://docs.vllm.ai/en/v0.4.2/models/performance.html — accessed 2026-11-26 — Tier: 1 (superseded)
[19] DLR — MARESEC 2026 high-throughput multi-camera pipeline — https://elib.dlr.de/226188/1/MARESEC_2026_paper_29.pdf — 2026 — Tier: 1 (snippet only)
[20] Shi et al. — YOLOV — https://ojs.aaai.org/index.php/AAAI/article/view/25320/25092 — 2023 — Tier: 1 (foundational)
[21] Zhang et al. — Exploring Perceptual Limitations of Multimodal LLMs on Small Visual Objects — https://openreview.net/forum?id=D8MjYW8m35 — TMLR 2026-02-20 — Tier: 1
[22] Das et al. — Towards Understanding Best Practices for Quantization of Vision-Language Models — https://arxiv.org/html/2601.15287v1 — 2026-01-21 — Tier: 2
[23] vLLM maintainers — Parallelism and Scaling — https://docs.vllm.ai/en/stable/serving/parallelism_scaling/ — accessed 2026-11-26 — Tier: 1
[24] Roboflow — Object Detection vs Vision-Language Models — https://roboflow.com/blog/object-detection-vs-vision-language-models — 2026-01 — Tier: 2
[25] AI/TLDR — Vision Model Limitations: Where VLMs Quietly Fail — https://ai-tldr.dev/learn/multimodal-ai/vision-models/vision-model-limitations/ — undated — Tier: 3
[26] vLLM community — Data parallel or tensor parallel — https://discuss.vllm.ai/t/data-parallel-or-tensor-parallel/1608 — accessed 2026-11-26 — Tier: 2
[27] vLLM issue #29595 — Qwen3-VL-235B grounding accuracy issue — https://github.com/vllm-project/vllm/issues/29595 — accessed 2026-11-26 — Tier: 3 (snippet only, unverified)
[28] Huang et al. — Reading or Guessing? Visual Grounding Failures of VLMs for OCR — https://arxiv.org/html/2605.27750v2 — 2026-05 — Tier: 2 (snippet only)
[29] Internal — `C:\Users\Hasan\AppData\Local\Temp\opencode\HANDOFF_NEXT.md` — 2026-11-26 — Internal
[30] Internal — `HANDOFF-ANNOTATION.md` — 2026-11-15 — Internal
[31] Internal — `DEEP_RESEARCH_vlm-vs-detector-for-site-annotation.md` — 2026-11-17 — Internal
[32] Internal — `DEEP_RESEARCH_critical-assessment-full-image-annotation-setup.md` — 2026-11-23 — Internal

---

## Source Extracts

### [1] Qwen3-VL Technical Report
- **Summary:** Defines the Qwen3-VL family with interleaved MRoPE, DeepStack multi-level ViT fusion, native 256K interleaved context, and dense 2B/4B/8B/32B plus MoE 30B-A3B/235B-A22B variants.
- **Key quotes:** "dense (2B/4B/8B/32B) and mixture-of-experts (30B-A3B/235B-A22B) variants to accommodate diverse latency-quality trade-offs"; "DeepStack integration, which effectively leverages multi-level ViT features".
- **Source type:** Academic / official technical report. **Tier:** 1. **Citation check:** SUPPORTED.

### [2] Visual Thinking
- **Summary:** VLM proposes noun phrases from image, candidate crops and history; controller ranks by similarity, entropy priority and novelty; SAM 3 detects; tiling added for small objects in clutter. 5.91 s/image on one desktop GPU vs 46.53 s.
- **Key quotes:** "we incorporate image tiling to recover small objects in cluttered images"; ">12" box AP gains.
- **Source type:** Academic preprint. **Tier:** 1. **Citation check:** SUPPORTED, nuance that phrases use crops and history too.

### [3] FocusOVD
- **Summary:** Cross-scale reweighting and residual gated convolution improve open-vocabulary small-object detection without changing the frozen VLM backbone; 36.3% novel-category AP on COCO-OVD.
- **Key quotes:** "struggle with small objects due to insufficient preservation of high-resolution details".
- **Source type:** Peer-reviewed conference paper. **Tier:** 1.

### [4] EagleVision
- **Summary:** Object-level attribute tokens and a 95K instruction set for remote sensing, where high resolution and small object proportion break object-centric MLLM tasks.
- **Key quotes:** "high resolution and small proportion of objects pose challenges to existing MLLMs".
- **Source type:** Academic preprint. **Tier:** 1.

### [5] Griffon v2
- **Summary:** Lightweight downsampling projector scales input resolution under LLM token limits, preserving fine detail and improving small-object perception; ICCV 2025.
- **Key quotes:** "preserves the complete contexts and fine details and significantly improves… especially for small objects".
- **Source type:** Peer-reviewed conference paper. **Tier:** 1.

### [6] GeoChat
- **Summary:** Documents general VLMs producing inaccurate or fabricated information on high-resolution overhead imagery; argues region-level reasoning is necessary. Critical/opposing source; 2023.
- **Key quotes:** "perform poorly… leading to inaccurate or fabricated information"; "region-level reasoning is necessary alongside holistic scene interpretation".
- **Source type:** Academic preprint, research lab. **Tier:** 1.

### [7] Pätzold et al. — open-vocabulary instance segmentation and tracking
- **Summary:** VLMs generate descriptions but lack reliable grounding and actionable inference rates; paired with an open-vocabulary detector and video segmentation. Critical/opposing source.
- **Key quotes:** "VLMs excel in visual understanding but often lack reliable grounding capabilities and actionable inference rates".
- **Source type:** Peer-reviewed journal (IEEE RA-L). **Tier:** 1.

### [8] OmDet-Turbo
- **Summary:** Efficient Fusion Head; 100.2 FPS with TensorRT and language caching, near SOTA on zero-shot COCO/LVIS.
- **Key quotes:** "OmDet-Turbo-Base achieves a 100.2 frames per second (FPS)".
- **Source type:** Academic preprint, code released. **Tier:** 1. **Citation check:** SUPPORTED.

### [9] Fruit detection without manual annotation
- **Summary:** SAM2 + OpenCLIP pseudo-labels, then knowledge distillation into a compact edge detector that is faster and more accurate than Grounding SAM and YOLO-World.
- **Key quotes:** "distill compact, edge-deployable models… enhancing both inference speed and perception accuracy".
- **Source type:** Peer-reviewed journal. **Tier:** 1.

### [10] vLLM Automatic Prefix Caching
- **Summary:** Lossless KV block reuse with multimodal image hashes folded into block hashes; LRU eviction; only full blocks reused.
- **Key quotes:** "we encode the image hash generated by the frontend image processor"; "We only cache full blocks".
- **Source type:** Official documentation. **Tier:** 1. **Citation check:** SUPPORTED.

### [11] AMD ROCm — multimodal inference in vLLM
- **Summary:** `--mm-encoder-tp-mode data` gives up to +44.9% request throughput on 8×MI300X, but gains scale with encoder size; Qwen3-VL-235B's 0.4B encoder +6.2% average, some negative.
- **Key quotes:** "Vision encoders represent only 0.2-2.3% of the total model parameters"; "benchmark your specific workload".
- **Source type:** Vendor engineering blog. **Tier:** 2. **Citation check:** SUPPORTED, nuance that best result was at 10 items while the *average* diminishes.

### [12] SpecVLM
- **Summary:** EagleVLM draft plus elastic visual-token compression gives 2.5–2.9× end-to-end speedups; batch size 1 only, draft must be trained.
- **Key quotes:** "the prefill stage is dominated by visual tokens whose count scales with image resolution".
- **Source type:** Academic preprint. **Tier:** 1.

### [13] Roboflow — vision token counts
- **Summary:** Tokenisation rules by provider; a 4,032×3,024 photo costs 2,451–6,636 tokens; argues specialised detectors win at production scale.
- **Key quotes:** "The same JPEG can become 87 tokens on one provider and over 6,000 on another"; "generality becomes a tax at production scale".
- **Source type:** Vendor blog. **Tier:** 2. **Citation check:** SUPPORTED.

### [14] Fraunhofer IOSB — When Does Sliced Inference Pay Off?
- **Summary:** Much of SAHI's gain is a resolution effect; at equal compute a higher-resolution single pass beats tiled box-merging on VisDrone; tiles with SCAHI win on DOTA; dense fusion adds 2.3–4.0 mAP50 on identical passes.
- **Key quotes:** "much of the benefit attributed to slicing is a resolution effect"; "the tiles provide complementary information that box fusion wastes".
- **Source type:** Research preprint via translated mirror. **Tier:** 1. **Citation check:** SUPPORTED, DOTA gain attributed to tiling *with SCAHI*.

### [15] vLLM Multi-Modal Data Processing
- **Summary:** vLLM caches HF multimodal processor outputs to avoid reprocessing identical images; enables chunked prefill and prefix caching for multimodal requests.
- **Key quotes:** "we cache the multi-modal outputs of HF processor to avoid processing the same multi-modal input (e.g. image) again".
- **Source type:** Official documentation. **Tier:** 1.

### [16] Anyscale — continuous batching
- **Summary:** Iteration-level scheduling; vLLM more than doubles naive continuous batching and up to 23× over static batching.
- **Key quotes:** "vLLM more than doubles performance compared to naive continuous batching".
- **Source type:** Company engineering blog. **Tier:** 2.

### [17] Spheron — serving optimisation
- **Summary:** Illustrative benchmark table for continuous batching, PagedAttention and chunked prefill; unverified numbers.
- **Key quotes:** "Add chunked prefill last because it slightly increases p50 TTFT".
- **Source type:** Practitioner blog. **Tier:** 3, snippet only.

### [18] vLLM Performance and Tuning v0.4.2
- **Summary:** Original chunked-prefill guidance; mechanism still applies but defaults changed.
- **Key quotes:** "We recommend you set max_num_batched_tokens > 2048 for throughput".
- **Source type:** Official documentation, superseded. **Tier:** 1.

### [19] DLR MARESEC 2026
- **Summary:** Multi-camera pipeline with SAHI-style patch extraction and batched detector inference; abstract only.
- **Source type:** Conference paper snippet. **Tier:** 1, snippet only.

### [20] YOLOV
- **Summary:** Frame-to-frame feature reuse; three global reference frames outperformed 39 local ones. Foundational (2023).
- **Key quotes:** "only 3 global reference frames has already outperformed that of using 39 local reference frames".
- **Source type:** Peer-reviewed (AAAI). **Tier:** 1.

### [21] TMLR — perceptual limitations on small objects
- **Summary:** Controlled testing; a few-pixel perturbation can drastically degrade perception; limitations persist in Qwen3-VL-8B. Reviewers noted weak external validity (synthetic, centred stimuli).
- **Key quotes:** "even local perturbations of an object by a few pixels can cause a drastic decline"; "core perceptual limitations and biases identified in prior baselines persist even in this advanced architecture".
- **Source type:** Peer-reviewed (TMLR). **Tier:** 1. **Citation check:** PARTIAL — report uses only the extract-supported wording, dropping the five-factor enumeration and venue tag from the body claim.

### [22] VLM quantization best practices
- **Summary:** GPTQ/AWQ ablation across ViT, LLM and connector; interaction effects require holistic analysis; worst AWQ losses at extreme low bit widths.
- **Key quotes:** "architectural dependencies create interaction effects that necessitate holistic pipeline analysis".
- **Source type:** Academic preprint. **Tier:** 2.

### [23] vLLM Parallelism and Scaling
- **Summary:** Official decision rules: no distributed inference if model fits one GPU; TP if it does not fit; PP over TP without NVLink; TP needs fast interconnect.
- **Key quotes:** "if the model fits on a single GPU, distributed inference is probably unnecessary"; "leverage pipeline parallelism instead of tensor parallelism for higher throughput".
- **Source type:** Official documentation. **Tier:** 1. **Citation check:** SUPPORTED.

### [24] Roboflow — object detection vs VLMs
- **Summary:** Decision framework favouring detectors for fixed categories, determinism, latency and cost; VLMs for open-ended questions and long tail; VLM outputs non-deterministic.
- **Key quotes:** "VLMs are generally non-deterministic, sometimes potentially giving slightly different answers to the same prompt across multiple runs".
- **Source type:** Company engineering blog. **Tier:** 2.

### [25] AI/TLDR — where VLMs quietly fail
- **Summary:** Practical critique of tokenisation, confident hallucination, counting failures and tiling seam errors; recommends hard-case evaluation.
- **Key quotes:** "An object straddling two tiles can get counted twice or missed"; "The dangerous thing about VLM failures is that they are confident".
- **Source type:** Practitioner explainer, undated. **Tier:** 3.

### [26] vLLM forum — data parallel or tensor parallel
- **Summary:** TP raises per-instance concurrency and context; DP maximises aggregate throughput. Automated answer, not official docs.
- **Key quotes:** "tensor parallelism will allow higher per-instance concurrency and context length, while data parallelism will maximize aggregate throughput".
- **Source type:** Vendor forum. **Tier:** 2. **Citation check:** SUPPORTED.

### [27] vLLM issue #29595
- **Summary:** Unverified report of degraded grounding accuracy under specific vLLM versions; caution to benchmark the exact serving stack.
- **Key quotes:** "The model produces incorrect bounding box coordinates".
- **Source type:** GitHub issue, unverified. **Tier:** 3, snippet only.

### [28] Reading or Guessing?
- **Summary:** VLMs including Qwen3-VL-8B produce fluent but failed grounding on difficult OCR; corroboration from a distant domain.
- **Source type:** Academic preprint, snippet only. **Tier:** 2.

### [29] Internal — HANDOFF_NEXT.md
- **Summary:** Current state of the three-class experiment: 66+66 frames, 8k context, 8,010-char prompt, Step A shared proposal failed after 32/66 frames with a connection reset; fail-closed GPU release verified; GPU cleanup deferred.
- **Source type:** Internal checkpoint. **Tier:** Internal.

### [30] Internal — HANDOFF-ANNOTATION.md
- **Summary:** Authoritative design and measurements: tiling necessity, 47/47 detection, 40–44/47 naming, 34/39 detector-miss recovery, false-accept bars, box expansion, adjudication.
- **Source type:** Internal design handoff. **Tier:** Internal.

### [31] Internal — VLM vs detector research
- **Summary:** Earlier deep research: VLM ~600× slower per tile than YOLO, 200–1,000× cost per image, and recommendation not to replace the detector.
- **Source type:** Internal research report. **Tier:** Internal.

### [32] Internal — critical assessment research
- **Summary:** Earlier critical review: "anything relevant" is not well-posed; correlated two-view verification can agree on the same mistake; reference sets are not frame-complete; 680-frame run stopped at 307 rows.
- **Source type:** Internal research report. **Tier:** Internal.

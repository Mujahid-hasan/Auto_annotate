# Deep Research: Critical Assessment of the Full-Image VLM Annotation Setup

> Generated 2026-11-23 | Depth: standard | Sources: 24

## TL;DR

The setup is right about one thing — tiled VLM inference is the only way to see few-pixel machines in an 85-megapixel photo, and the literature backs that choice [3][22]. It is wrong in three others: "annotate anything relevant" is not a well-posed task without a domain-owned definition of relevance [4][5][6]; the two-pass verification can agree confidently on the same mistake [8]; and the evaluation cannot measure the blind spots it exists to find [12]. Fix the task specification and the measurement before spending more GPU hours on scale.

## Executive Summary

This report critically assesses the project's current pipeline: an on-premises vLLM server running Qwen3-VL-30B-A3B-AWQ that receives full-size 85-megapixel construction-site photos, cuts them into overlapping 1024-pixel tiles at 2× upscale, proposes boxes for each class definition, and verifies candidates with a second VLM pass using a feature checklist and a two-view agreement rule. The user's stated goal is: "I give a full-size image, you annotate anything relevant." Internal measurements report 47/47 telehandlers detected, 0/23 false accepts, and 100% precision on the accepted set on a 20-frame test — but the full-class run is at 307/680 frames and has been stopped since 18 November 2026 [23].

The central criticism is not that the engineering is poor — the team has already found and fixed a serious silent-failure bug, hash-locked its prompts, and kept versioned scripts [23]. It is that the pipeline is **solving a task that has not been defined**. Open-vocabulary detection needs a prompt vocabulary supplied by an "oracle"; open-set detection only flags "unknown" without naming or grouping it; category discovery clusters unlabelled data but still requires estimating the number of classes, assigning labels, and deciding what counts as an object [4][5][6][20]. A VLM cannot derive construction-domain relevance from pixels alone. The written per-class discriminators are therefore not scaffolding around the real task — they *are* the task specification, and with only two of a planned 21 classes defined, "anything relevant" cannot currently be delivered [23].

Three further findings matter. First, the verification stage is more fragile than its 0/23 result suggests: MLLM verifiers exhibit a pervasive **agreement bias**, over-validating flawed candidates and generating chains of thought to rationalise wrong judgments, and the bias survives test-time scaling [8]. Two correlated VLM passes are not two independent opinions. Second, the evaluation is structurally blind: re-annotation studies of major benchmarks found missing annotations to be the dominant label error (+60% object counts on KITTI, +40% on COCO) and saw AP fall when ground truth was completed, even though *relative model rankings stayed stable* [12]. The current metrics are not useless, but the absolute blind-spot rate is unbounded — as the project's own docs already suspect [23]. Third, non-determinism is a property of the serving stack, not a model defect: Qwen3-235B produced 80 unique completions in 1000 greedy runs because batch size changes floating-point reduction order, and batch-invariant kernels fix it at a measurable throughput cost [13][14].

The recommended sequence is: define relevance in writing before scaling; replace the correlated two-view rule with one independent evidence source; build a frame-complete audit set to bound blind spots; measure the cost of tiling against a full-image-plus-slice baseline; and only then resume the 680-frame run.

---

## 1. Status Quo [Confidence: Medium]

**What the pipeline actually is.** The system under review is an annotation and audit pipeline for construction-site timelapse imagery. A vLLM server exposes Qwen3-VL-30B-A3B-AWQ on two RTX 4000 Ada cards (20 GB each) with a 65,536-token context window; the images are roughly 85 megapixels, far bigger than any vision model can ingest in one request [23]. Because a whole-frame pass scored 0% recall on small objects, the pipeline slices each frame into overlapping 1024-pixel tiles at 2× upscale with NEAREST resampling, runs a proposal pass with per-class written discriminators, merges boxes with NMS, and then runs a verification pass on candidate crops [23][24]. The user's framing — "I give a full-size image, you annotate anything relevant" — describes an open-ended, image-first workflow rather than the closed-class audit the programme originally implemented [23].

**What has been measured internally.** On the 20-frame telehandler test, the model put a box on 47 of 47 human-labelled machines, named 42 of 47 correctly, accepted zero of 23 non-telehandlers, and achieved 100% measured precision on the accepted set with a human queue of 2.05 boxes per frame [23]. The full-class run covers 680 frames and 855 human-good boxes; it had written 307 rows when last active on 18 November 2026, with no process now running and the `annotate_full` scheduled task idle [24]. Cost is projected at roughly 172 million prompt tokens and 13–17 GPU hours for the 680 frames [23]. These are internal, self-reported figures from versioned scripts and raw JSONL files, not externally validated results, which is why this section carries Medium rather than High confidence [23].

**What the outside world currently does.** The mainstream pattern is detector-first: an open-vocabulary detector such as Grounding DINO injects language into a closed-set detector so it can "detect arbitrary objects with human inputs such as category names or referring expressions," reporting 52.5 zero-shot COCO AP [1]. DINO-X extends this to a unified object-centric model trained on more than 100 million grounding samples, supporting a universal prompt for prompt-free detection and reporting 56.0 COCO, 59.8 LVIS-minival and 52.4 LVIS-val AP [2]. For small objects in large images, the established technique is exactly the one this project adopted: SAHI, which raises AP by 6.8/5.1/5.3 points for FCOS/VFNet/TOOD through inference-only slicing and by 12.7/13.4/14.5 points when slice-aware fine-tuning is added [3]. The project is therefore following recognised practice, not inventing a novel architecture.

**The token constraint is real, and recently documented.** Qwen2-VL — the tokenization family Qwen3-VL inherits — uses Naive Dynamic Resolution: a 2×2 MLP merger compresses ViT tokens so a 224×224 image becomes about 66 tokens, roughly 28×28 pixels per token, and images of varying resolutions are packed into one sequence with the packed length controlled to limit GPU memory [22]. The project measures approximately 32×32 pixels per token internally, so the two figures agree closely [23]. An 85-megapixel frame at that density would be on the order of 80,000–110,000 tokens, which is why the explicit cap — documented at 16,384 tokens for *video* frames, with a separate still-image `max_pixels` ablation — forces tiling [22]. Note the nuance: the 16,384 figure should not be generalised to all still-image packed sequences, a correction carried through this report from the citation check.

**Where the system sits today.** The programme's own documentation already records most of the weaknesses discussed here: the human-load bar B5 is unmet, the false-accept claim rests on too few checks, the answer key covers only 20 frames, and the field modes are parked until the test gate is green [23]. The contribution of this report is not to rediscover those items but to place them in a wider evidence base, to challenge assumptions the project has *not* written down, and to prioritise what should change first.

---

## 2. Emerging Trends [Confidence: Medium]

Three trends are directly relevant, though most evidence comes from proxy domains rather than construction imagery, which caps this section at Medium confidence.

**From open-vocabulary to genuinely open-ended detection.** Open-vocabulary detection still presupposes that class names are available at inference; the GenerateU line of work asks what happens when they are not, and introduces generative region-language pretraining in which a language model free-form names detected regions [6]. The motivation is precisely the relevance problem: manually defined categories introduce ambiguity — "person", "a man", "young boy" — and are never comprehensive, as when a "chain link fence" is missing [6]. In parallel, category discovery research clusters unlabelled data containing unseen classes, explicitly distinguishing itself from open-set recognition and OOD detection, which merely flag samples as "unknown" without grouping them [4][20]. The open-world detection survey formalises the same distinction, evaluating unknown objects and open-set false positives rather than treating them as invisible [19]. For a pipeline that aspires to "anything relevant", these are the relevant research frames, and they all conclude that discovery output is a proposal for human definition, not an annotation.

**Determinism as an infrastructure setting.** The assumption that greedy decoding is reproducible has been publicly debunked: Qwen3-235B produced 80 unique completions in 1000 temperature-zero runs because serving load changes batch sizes, which changes floating-point reduction order and therefore logits [13]. vLLM's official documentation now exposes `VLLM_BATCH_INVARIANT=1`, explicitly in beta, noting that batch invariance makes output independent of batch size or request order but may impact performance [14]. This turns "the model gave slightly different boxes on a rerun" from a mystery into a configurable serving property, at a cost that one measurement puts at roughly 26 seconds to 55 seconds on an unoptimised server [13].

**Production discipline for long GPU jobs and active learning.** Netflix's engineering account of reliable GPU compute describes fail-closed diagnostics, "no silent no-ops" where a check fails if a dependency is missing, per-item checkpoint/resume from the last healthy checkpoint, elastic retryable workers and scheduler-driven retries [16]. Google's guidance similarly treats long timeouts, bounded retries and preemption monitoring as declared infrastructure rather than manual intervention [17]. On the human-in-the-loop side, a peer-reviewed 2026 study under a hard expert-time budget found that sampling strategy should be *staged*: random at cold start, then uncertainty-and-diversity once the model has matured, and that precision depends on which images get reviewed, not just how many [9]. Confidence calibration work adds that post-hoc fixes such as semantically equivalent prompt ensembles can reduce calibration error, but that transfer to a different task distribution must be measured [10].

**A warning about benchmark quality.** A 2026 re-annotation study of COCO, VOC, Cityscapes and KITTI found missing annotations to be the main label error, concentrated in small, occluded and densely packed objects, with object counts rising by up to 60% on KITTI and 40% on COCO [12]. After ground truth was validated, false-negative rates roughly halved and AP fell — Grounding DINO from 56.9 to 52.1 on COCO — but model rankings stayed largely stable [12]. The trend is towards treating annotation incompleteness as a measurable property of a benchmark rather than an afterthought.

---

## 3. Critical Assessment [Confidence: High]

The core claims in this section are each backed by at least two independent sources, including Tier 1 material, and are therefore rated High. Where evidence is thin or from a proxy domain, the individual claim is labelled Medium or Low.

### 3.1 "Anything relevant" is not a well-posed target

The phrase is the single biggest weakness in the current framing. The literature separates three capabilities that the phrase conflates: open-vocabulary detection, which requires a prompt list at inference; open-set or OOD detection, which flags "unknown" but does not name or group it; and category discovery, which clusters unlabelled data but must still estimate the number of classes, assign labels, and decide what counts as an object in the first place [4][5][19][20]. Practitioner-facing terminology makes the same distinction operationally [11]. A VLM cannot infer construction-site relevance from pixels alone; relevance is a domain decision encoded in a vocabulary. The project's per-class definitions and discriminators are therefore the actual task specification, not optional scaffolding [23]. With two classes defined out of a planned 21, the system can only annotate a narrow, explicitly enumerated slice of "anything relevant" [23]. This is a specification bug, not a model bug.

Empirical work shows the failure modes are systematic. Open-vocabulary detectors "heavily rely on accurate prompts provided by an 'oracle'", misclassify near-OOD objects that resemble known classes, and silently ignore far-OOD objects — a BMVC 2025 study proposes a pseudo-unknown embedding precisely because real-world applications cannot include every object type in the prompt [5]. A 2026 narrative review catalogues wrong region–text association, missed detections, false positives, weak localisation, synonym instability and inconsistent responses to semantically equivalent prompts, and argues that AP/mAP are necessary but insufficient because they do not measure prompt robustness or unsupported-detection risk [7] (Tier 3 source — treat as directional). The practical conclusion is firm: treat discovery output as candidates for human definition, and invest the saved effort in the taxonomy rather than in more GPU time on an undefined task.

### 3.2 The VLM-as-proposer role is the wrong division of labour

Open-vocabulary detectors now offer strong zero-shot grounding at a fraction of a 30B VLM's cost: Grounding DINO reports 52.5 COCO zero-shot AP [1] and DINO-X Pro reports 56.0 COCO, 59.8 LVIS-minival and 52.4 LVIS-val AP with a prompt-free "detect anything" mode [2]. These are self-reported developer benchmarks on COCO/LVIS-style data, not 85-megapixel site photos, so they do not prove a detector would win on this task — but they do establish that the "box drawer" role is no longer exclusively a VLM role. The defensible split is **proposer versus verifier**: detectors emit boxes and scores, whereas the project's written definitions and feature checklist are language-conditioned reasoning a VLM can articulate [1][2][23]. The counter-view — that a unified model pretrained on 100M+ grounding samples may eventually cover both roles more cheaply — is credible but unmeasured on construction imagery [2]. The correct response is an internal head-to-head, not a faith-based switch.

### 3.3 Tiling is necessary, but its cost is under-measured and part of its benefit is unavailable

The choice to tile is well supported: SAHI's inference-only slicing adds 6.8/5.1/5.3 AP for FCOS/VFNet/TOOD, and on VisDrone and xView it directly addresses objects that "lack sufficient details" for conventional detectors [3]. The full paper is equally clear about the costs. Slicing "increases the computational time linearly, while keeping memory requirements fixed"; overlapping predictions must be merged with NMS; 25% overlap slightly *decreases* large-object AP because overlap-induced false positives match large ground-truth boxes; and smaller slices can fail to contain large objects at all [3]. Adding full-image inference recovers up to 3.3 points of large-object AP on xView at a small cost to small/medium AP [3]. This last point matters: the project currently runs tiled proposals only, so it captures the inference-only part of SAHI's gain while paying the full linear compute cost [3][23].

The token economics compound this. At roughly 28×28 pixels per token for Qwen2-VL-family tokenisation, an 85-megapixel frame is an order of magnitude beyond any practical single-sequence budget [22]; the project's measured 32×32 pixels per token and 172-million-token run cost are consistent with that constraint [23]. The honest conclusion is that tiling is *forced*, not chosen — but that makes measuring its efficiency more important, not less. The literature mentions alternatives (full-image-plus-slice fusion, multi-scale windowed detection, attention-based region selection, dynamic-resolution tokenisation with efficient attention) but no retrieved source quantifies their cost/benefit for 85-megapixel VLM annotation [3][22]. That gap is recorded in Section 5.

### 3.4 Verification can agree confidently on the same mistake

The two-view rule was introduced to reduce false accepts, and internally it cut them substantially [23][24]. The criticism is that two passes of the same 30B VLM are **correlated evidence**, not independent evidence. A large study of MLLM verifiers across roughly 1,300 tasks found a "strong tendency to over-validate agent behavior", that verifiers "generate chains-of-thought to rationalize incorrect judgments", and that the bias is "resilient to test-time scaling" [8]. Their Self-Grounded Verification — eliciting priors before evaluating — improved failure identification by up to 25 percentage points, showing that verification *prompting design*, not merely a second opinion, determines false-accept behaviour [8]. The transfer caveat is real: the study concerns agent behaviour in web, computer-use and robotics tasks, not crop verification, so the magnitude is indicative rather than directly applicable.

Calibration is the second weakness. Large VLM-based models display systematic over- or under-confidence that varies with architecture, objective and task horizon; post-hoc fixes such as prompt ensembles and Platt scaling reduce calibration error, but the evidence comes from fine-tuned models in simulation and must be measured in-domain before any confidence threshold means what it says [10]. The project currently routes on view agreement, not on a calibrated score [23]. The 0/23 false-accept figure is therefore weaker than it reads: zero failures in 23 checks bounds the rate at roughly 12–13% at 95% confidence, and about 149 clean checks are needed for a 2% claim [23]. This is arithmetic, not pessimism.

### 3.5 The evaluation cannot see the blind spots it exists to find

This is the most consequential critique. The answer key contains only boxes that somebody already drew; objects nobody labelled are invisible to recall, and correct VLM detections on those objects are scored as false positives [12][23]. Re-annotation of major benchmarks found exactly this to be the dominant label error, with up to 60% more objects on KITTI and 40% more on COCO and with AP falling once ground truth was completed — while, importantly, model rankings stayed largely stable [12]. Two things follow. The project's relative comparisons (v3 versus v4, tight versus padded) are probably trustworthy [12]. Its absolute claims — recall, false-accept rate, "the dataset grows by 26%" — are not bounded, because the frame-complete truth needed to measure them does not exist [23].

The same authors concede their own validated ground truth is imperfect, subject to annotator confirmation bias, and does not model spatial uncertainty in box location, so frame-complete truth is an idealisation rather than something a one-off annotation exercise delivers [12]. Inter-annotator agreement work reinforces the point: ambiguity and contradiction in human signals cap achievable model performance, and high disagreement means the model receives contradictory supervision [18][21]. The project has already identified category C — objects nobody ever looked at — as the honest label for its 35 unconfirmed candidates [23]. The fix is not to pretend category C is negative but to build a dedicated frame-complete audit set, sampled across frames, and to report blind-spot estimates with that set's own uncertainty.

### 3.6 Non-determinism is a serving property, not evidence the model is wrong

The project notes that repeated runs give slightly different boxes [23]. This is now explained: greedy decoding is not deterministic in practice because serving load changes batch sizes and hence floating-point reduction order, and Qwen3-235B produced 80 unique completions in 1000 temperature-zero runs [13]. vLLM documents batch invariance as the fix, in beta, with a performance cost [14]. The practical implication is twofold: a hash-locked prompt and a fixed seed are necessary but not sufficient for reproducibility [13][14]; and the pipeline should record the serving configuration and batch mode alongside every scored run, so a regression can be distinguished from a batch-order artefact.

### 3.7 Operations are accumulating glue-code debt

The run stalling at 307 of 680 frames after a silent server death, and restarting only through a human-triggered scheduled task, is a textbook instance of the "hidden technical debt" pattern: general-purpose packages force large glue layers, data preparation becomes a "pipeline jungle" of intermediate files, and configuration can exceed code in volume [15][24]. The project's own fix — fail-closed tile accounting, a per-frame assertion that all tiles were answered, and thread-safe counters — was correct and necessary, but it is a local patch to a systemic problem [23].

Mature practice treats machine and server failure as normal: fail-closed health checks, no silent no-ops, per-item checkpoint/resume from the last healthy state, elastic retryable workers and automatic drain/remediate [16]. Crucially, *completeness assertions* are required, not just crash detection — a run that writes a complete-looking row for every frame while the server is down is the exact failure the project already suffered once [23][16]. Monitoring versus observability matters here: crashes are caught by monitoring, while partial writes and stale data require observability [20] (Tier 3 vendor source — directional). The project's scheduled task and resumable JSONL are a reasonable start [24], but there is no alert on a stalled run, no completeness ledger across stages, and no automatic retry.

### 3.8 The single strongest argument against changing anything

A skeptic would point to 47/47 detection, 0/23 false accepts, 100% precision on accepted boxes and a versioned, hash-locked, fail-closed recipe [23]. On the 20 frames tested, the pipeline works. The answer is that the test answers a narrower question than the ambition: it validates naming on a class with a written definition and a known answer key, not "anything relevant" [23]. The false-accept claim is statistically underpowered [23], the blind-spot rate is unmeasured [12], one class is being scaled while 19 remain undefined [23], and the human-load bar is still missed [23]. Scaling first would multiply cost, not certainty.

---

## 4. Action Plan

- [ ] **Write a one-page definition of "relevant" for the current phase** — an explicit, owner-approved class list with inclusion/exclusion rules, and an explicit statement that unlisted objects are out of scope until added. Treat discovery output as proposals for this document, never as annotations [4][5][6][11].
- [ ] **Replace the correlated two-view rule with one independent evidence source** before claiming a false-accept rate — e.g. a non-VLM signal (position keying, detector score, SAM boundary check) or a Self-Grounded Verification-style prompt change, then re-measure [8][10].
- [ ] **Raise the false-accept sample from 23 to at least 149** non-target boxes, stratified across frames, before making any "under 2%" claim [23].
- [ ] **Build a frame-complete audit set** — a modest number of frames fully re-annotated by two people, with inter-annotator agreement recorded — and report blind-spot estimates and their uncertainty separately from the existing metrics [12][18][21].
- [ ] **Benchmark tiled-only against full-image-plus-slice fusion** on a sample, measuring recall, false accepts, tokens and wall-clock time; decide per class rather than globally, since SAHI's gains are scale-dependent [3][22].
- [ ] **Record serving mode with every scored run** — model, seed, temperature, batch-invariance setting and vLLM version — so non-determinism cannot be mistaken for a regression [13][14].
- [ ] **Add run-level completeness assertions and alerting**: expected frame count, per-item status ledger, stalled-run detection and bounded automatic retry, following fail-closed and no-silent-no-op practice [16][17][20].
- [ ] **Resume the 307/680 run only after items 1–3 are done**, since the proposal prompts and discriminators may change as a result [23][24].
- [ ] **Park the field modes, the front-end-loader class, the person class and the 21-class taxonomy** until the testing gate is genuinely green, as already agreed [23].

---

## 5. Open Questions & Caveats

**No construction-domain head-to-head exists in the retrieved evidence.** All external benchmarks are COCO, LVIS, VisDrone, xView or generic agent tasks. Whether a Grounding DINO-style detector beats Qwen3-VL as proposer on 85-megapixel site photos is therefore *unknown* — the recommendation to test it is a recommendation, not a finding [1][2][3]. Repeated web searches for construction-specific comparisons were rate-limited (HTTP 402), so this gap remains open by necessity and is noted in the Methodology.

**Alternatives to naive tiling are only partially evidenced.** Full-image-plus-slice fusion, multi-scale windowed detection and attention-based region selection appear in related-work sections, but no retrieved source quantifies them for 85-megapixel VLM annotation [3][22]. Treat the cost comparison in Section 3.3 as a direction, not a number.

**Several key studies are from proxy domains.** The agreement-bias study concerns agent behaviour [8], the calibration study concerns vision-language-action models in simulation [10], and the active-learning study concerns diabetic retinopathy [9]. Their mechanisms are plausible for this project but their effect sizes are not transferable. Each is labelled with that caveat where used.

**The benchmark-incompleteness source is a September 2026 preprint** [12]. Its central finding is consistent with earlier work on label errors, but it has not been through full peer review as of this report's date.

**Internal figures are self-reported.** The 47/47, 0/23, 100%, 2.05-boxes-per-frame and 172-million-token numbers come from the project's own versioned scripts and raw evidence files [23][24]. They are reproducible within the repository but have not been externally audited.

**"Relevant" remains a decision, not a discovery.** Even a perfect implementation cannot answer what the business wants annotated; that requires an owner decision. This report can only make the cost of leaving it undefined explicit [4][6].

---

## Methodology

**Depth:** standard (default — the user did not specify). **Pipeline executed:** Phase 0 clarification; Phase 1 scope with six key areas and 15 search terms; Phase 2 retrieval with three parallel retrieval subagents plus one targeted gap-fill subagent; Phase 3 triangulation and quality gate; Phase 3.1 citation spot-check via a dedicated verification subagent; Phase 3.5 outline refinement; Phase 4 self-critique; Phase 5 synthesis and report writing.

**Sources:** 3 retrieval agents returned 21 sources; the gap-fill agent added 2; deduplication by URL collapsed two copies of the SAHI paper into one, leaving 22 external sources. Four internal project sources were added under a single entry [23], plus one live run-state observation [24], for a final bibliography of 24 entries. Source counts per area after gap-fill: architecture 3, large-image handling 3, open-ended relevance 8, verification 5, evaluation 8, resilience 6 — all areas met the ≥2-source rule required by the quality gate.

**Citation verification:** 9 highest-impact claims were checked. Eight were SUPPORTED. One was PARTIAL: the Qwen2-VL 16,384-token cap is documented for video frames, not still-image packed sequences [22]; the claim was corrected throughout this report. An optional precision tweak was also applied: SAHI's compute growth is linear in the *number of slices*, not literally in overlap [3].

**Evidence limitations:** Multiple WebSearch calls failed with HTTP 402/429 (rate limiting), so retrieval relied heavily on primary papers reached by direct fetch and on search-result excerpts. Five external sources are marked `[snippet only]` in the bibliography because full fetches failed. This is why the report is strongest on mechanism and weakest on domain-specific effect sizes.

**Outline changes:** The required report structure was retained in full. Emphasis was shifted within Section 3 toward task definition, verification independence and evaluation integrity because that is where the evidence converged; this is evidence-driven emphasis, not a structural change. No sections were added beyond the specified structure.

**Critique outcome:** The red-team pass found one critical gap — no construction-domain head-to-head — which could not be filled because of rate limiting; it is disclosed in Section 5 rather than patched with tangential sources. Remaining caveats (proxy domains, preprint status, self-reported internal figures) are carried into Section 5.

---

## Bibliography

[1] Shilong Liu et al. (IDEA Research) — "Grounding DINO: Marrying DINO with Grounded Pre-Training for Open-Set Object Detection" — https://arxiv.org/abs/2303.05499 — accessed 2026-11-23 — Tier: 1. Self-reported developer benchmarks.

[2] Tianhe Ren et al. (IDEA Research) — "DINO-X: A Unified Vision Model for Open-World Object Detection and Understanding" — https://arxiv.org/abs/2411.14347 — accessed 2026-11-23 — Tier: 1. Self-reported developer benchmarks.

[3] Fatih Cagatay Akyon, Sinan Onur Altinuc, Alptekin Temizel — "Slicing Aided Hyper Inference and Fine-tuning for Small Object Detection" (ICIP 2022) — https://arxiv.org/abs/2202.06934 — accessed 2026-11-23 — Tier: 1. Merged from two retrieval results; fuller extract retained.

[4] Zhenqi He, Yuanpei Liu, Kai Han (HKU) — "Category Discovery: An Open-World Perspective" — https://arxiv.org/html/2509.22542v1 — accessed 2026-11-23 — Tier: 1.

[5] Zizhao Li, Zhengkang Xiang, Joseph West, Kourosh Khoshelham (Univ. of Melbourne) — "From Open Vocabulary to Open World: Teaching Vision Language Models to Detect Novel Objects" (BMVC 2025) — https://bmva-archive.org.uk/bmvc/2025/assets/papers/Paper_717/paper.pdf — accessed 2026-11-23 — Tier: 1.

[6] Chuang Lin, Yi Jiang, Lizhen Qu, Zehuan Yuan, Jianfei Cai — "Generative Region-Language Pretraining for Open-Ended Object Detection (GenerateU)" — https://arxiv.org/html/2403.10191v1 — accessed 2026-11-23 — Tier: 1.

[7] Sibtain Abbas et al. — "Reliability Failure Modes of VLM-Based Open-Vocabulary Object Detection" — https://zenodo.org/records/22090248 — accessed 2026-11-23 — Tier: 3. Unreviewed narrative review; directional only.

[8] Moises Andrade et al. (Georgia Tech) — "Let's Think in Two Steps: Mitigating Agreement Bias in MLLMs with Self-Grounded Verification" — https://arxiv.org/html/2507.11662v2 — accessed 2026-11-23 — Tier: 1.

[9] Hyeok Kim et al. — "Active Learning Under Expert-Budget Constraints: A Human-in-the-Loop Pipeline for Diabetic Retinopathy Lesion Detection" — https://pmc.ncbi.nlm.nih.gov/articles/PMC13403438/ — accessed 2026-11-23 — Tier: 1. Proxy domain (medical imaging).

[10] Thomas Zollo, Richard Zemel (Columbia University) — "Confidence Calibration in Vision-Language-Action Models" — https://arxiv.org/html/2507.17383v3 — accessed 2026-11-23 — Tier: 1. Proxy domain (simulation).

[11] Roboflow — "Open-Vocabulary Object Detection & When To Use It" — https://roboflow.com/blog/open-vocabulary-object-detection — accessed 2026-11-23 — Tier: 2. Vendor content; terminology only.

[12] Penquitt, Klees, van Betteray, Jashnieh, Stehr, Rottmann, Schmarje — "Object Detection Benchmarks are Incomplete: The Role of Label Errors and Annotation Uncertainty" — https://arxiv.org/html/2609.21822v1 — accessed 2026-11-23 — Tier: 1. September 2026 preprint.

[13] Horace He / Thinking Machines Lab — "Defeating Nondeterminism in LLM Inference" — https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/ — accessed 2026-11-23 — Tier: 2. Fetch-confirmed.

[14] vLLM — "Batch Invariance (official docs)" — https://docs.vllm.ai/en/latest/features/batch_invariance/ — accessed 2026-11-23 — Tier: 1.

[15] Sculley et al. (Google) — "Hidden Technical Debt in Machine Learning Systems" (NeurIPS 2015) — https://papers.neurips.cc/paper/5656-hidden-technical-debt-in-machine-learning-systems.pdf — accessed 2026-11-23 — Tier: 1. Foundational.

[16] Nick Rutigliano, Argha C, Samartha Chandrashekar / Netflix Technology Blog — "Reliable GPU compute for large training & inference jobs" — 14 Oct 2026 — https://netflixtechblog.com/reliable-gpu-compute-for-large-training-inference-jobs-d62b03a96d7a — accessed 2026-11-23 — Tier: 2.

[17] Google Cloud — "Design resilient long-running GPU jobs" — https://docs.cloud.google.com/run/docs/tutorials/long-running-gpu-jobs — accessed 2026-11-23 — Tier: 1. `[snippet only]`.

[18] arXiv — "A Meta-Algorithm for Evaluating Inter-Annotator Agreement in Complex Annotation Tasks" — https://arxiv.org/html/2603.27197v1 — accessed 2026-11-23 — Tier: 1. `[snippet only]`.

[19] arXiv — "Open World Object Detection: A Survey" — https://arxiv.org/html/2410.11301v1 — accessed 2026-11-23 — Tier: 1. `[snippet only]`.

[20] Acceldata — "Data Pipeline Monitoring: Catching the Failures Your Logs Report as Successes" — https://www.acceldata.io/blog/data-pipeline-monitoring-catching-the-failures-your-logs-report-as-successes — accessed 2026-11-23 — Tier: 3. `[snippet only]`. Vendor blog; directional only.

[21] Claru / TrueLabel — "Inter-Annotator Agreement glossaries" — https://claru.ai/glossary/inter-annotator-agreement ; https://truelabel.ai/glossary/inter-annotator-agreement — accessed 2026-11-23 — Tier: 3. `[snippet only]`.

[22] Qwen Team (Wang, P., Bai, S., Tan, S., et al.) — "Qwen2-VL: Enhancing Vision-Language Model's Perception of the World at Any Resolution" — https://arxiv.org/abs/2409.12191 — accessed 2026-11-23 — Tier: 1.

[23] Internal project documents (primary, self-reported, not externally validated) — `HANDOFF-ANNOTATION.md`; `reports/annotation/telehandler/RESULTS-v4.md`; `VLM_FINDINGS_PLAIN.md`; `FINAL_STATUS.md` — project root, `G:\Project\Insite\Auto_annotate` — accessed 2026-11-23 — Tier: internal.

[24] Internal run-state observation — `reports/annotation/telehandler/raw_propose_full.jsonl`: 307 rows, last write 2026-11-18 00:56; no python process; `annotate_full` scheduled task Ready, last run 2026-11-17 exit code 1 — measured 2026-11-23 — Tier: internal observation.

---

## Source Extracts

### [1] Grounding DINO
- **Summary:** Fuses a transformer detector with grounded pre-training for text- or expression-conditioned open-set detection; reports 52.5 zero-shot COCO AP and 26.1 mean AP on ODinW.
- **Key quotes:** "detect arbitrary objects with human inputs such as category names or referring expressions"; "52.5 AP on the COCO detection zero-shot transfer benchmark".
- **Source type:** academic preprint (developer team) · **Credibility tier:** 1

### [2] DINO-X
- **Summary:** Unified object-centric model trained on 100M+ grounding samples with a universal prompt for prompt-free detection; DINO-X Pro reports 56.0/59.8/52.4 AP on COCO/LVIS-minival/LVIS-val.
- **Key quotes:** "detect anything in an image without requiring any prompt"; "over 100 million high-quality grounding samples".
- **Source type:** academic preprint (developer team) · **Credibility tier:** 1

### [3] SAHI
- **Summary:** Slice-and-merge inference and fine-tuning for small objects. Inference-only slicing adds 6.8/5.1/5.3 AP; slice-aware fine-tuning brings cumulative gains to 12.7/13.4/14.5. Compute grows linearly with slice count; NMS merges overlaps; 25% overlap slightly lowers large-object AP; full-image inference recovers up to 3.3 large-object AP on xView.
- **Key quotes:** "Such objects are represented by small number of pixels in the image and lack sufficient details"; "increases the computational time linearly, while keeping memory requirements fixed"; "slightly decreases large object AP".
- **Source type:** peer-reviewed conference paper (ICIP 2022) · **Credibility tier:** 1

### [4] Category Discovery: An Open-World Perspective
- **Summary:** 2025 survey distinguishing category discovery from open-set/OOD recognition: the latter flag "unknown", the former clusters unlabelled data into coherent groups. Label assignment, class-number estimation and multi-object scaling remain open.
- **Key quotes:** "Open-Set Recognition (OSR) and Out-Of-Distribution (OOD) Detection focus on flagging novel samples as 'unknown' but stop short of grouping them"; "challenges remain in the design of label assignment, the estimation of class numbers, and scaling to complex multi-object scenarios".
- **Source type:** academic survey · **Credibility tier:** 1

### [5] From Open Vocabulary to Open World
- **Summary:** BMVC 2025 paper on OVD's dependence on correct prompts and its failure on OOD objects; proposes a pseudo-unknown embedding with multi-scale contrastive anchors.
- **Key quotes:** "OVD heavily relies on accurate prompts provided by an 'oracle'"; "misclassify near-out-of-distribution (NOOD) objects... and ignore far-out-of-distribution (FOOD) objects".
- **Source type:** peer-reviewed conference paper · **Credibility tier:** 1

### [6] GenerateU
- **Summary:** Introduces generative open-ended detection in which a language model free-form names regions; documents the ambiguity and incompleteness of manual category lists.
- **Key quotes:** "manually defining object categories might introduce language ambiguities (e.g., similar object names like 'person', 'a man', 'young boy') or be not comprehensive enough (e.g. missing 'chain link fence')".
- **Source type:** academic preprint · **Credibility tier:** 1

### [7] Reliability Failure Modes of VLM-Based OVD
- **Summary:** Unreviewed narrative review cataloguing region–text misalignment, prompt sensitivity, weak localisation and absent-object false positives; argues mAP is insufficient.
- **Key quotes:** "remain vulnerable to failures that arise when image-level language supervision is transferred to region-level localization".
- **Source type:** unreviewed review · **Credibility tier:** 3

### [8] Agreement Bias / Self-Grounded Verification
- **Summary:** ~1,300-task study showing MLLM verifiers over-validate flawed behaviour and rationalize with CoT; the bias survives test-time scaling; eliciting priors first improves failure identification by up to 25 pp.
- **Key quotes:** "a strong tendency to over-validate agent behavior, a phenomenon we call agreement bias"; "resilient to test-time scaling".
- **Source type:** academic preprint · **Credibility tier:** 1

### [9] Active Learning Under Expert-Budget Constraints
- **Summary:** Peer-reviewed 2026 HITL study; random sampling wins at cold start, uncertainty-and-diversity later; precision depends on which images are reviewed.
- **Key quotes:** "AL strategy choice should be staged: random sampling for cold start, uncertainty-and-diversity sampling once the model has matured".
- **Source type:** peer-reviewed journal article (medical imaging) · **Credibility tier:** 1

### [10] Confidence Calibration in VLA Models
- **Summary:** Large VLM-based models show systematic miscalibration varying with architecture and task horizon; prompt ensembles and Platt scaling reduce error; transfer to other distributions must be measured.
- **Key quotes:** "modern neural networks still display some persistent miscalibration, especially when the task distribution does not match the training distribution".
- **Source type:** academic preprint · **Credibility tier:** 1

### [11] Roboflow: Open-Vocabulary Object Detection
- **Summary:** Practitioner terminology separating open-vocabulary (prompt-defined), open-set (known plus "unknown") and open-world (incremental) detection.
- **Key quotes:** "The model detects known classes and labels everything else as 'unknown' without trying to classify it further."
- **Source type:** vendor blog · **Credibility tier:** 2

### [12] Object Detection Benchmarks are Incomplete
- **Summary:** Re-annotation of COCO/VOC/Cityscapes/KITTI; missing annotations are the main label error; object counts +60% KITTI / +40% COCO; validated GT halves false-negative rates and lowers AP but preserves rankings; limitations include confirmation bias and no box-uncertainty model.
- **Key quotes:** "benchmark quality is limited by annotation incompleteness"; "model rankings remain largely stable, indicating that annotation quality mainly affects absolute performance"; "there is no perfect data".
- **Source type:** academic preprint (NeurIPS-style submission, Sept 2026) · **Credibility tier:** 1

### [13] Defeating Nondeterminism in LLM Inference
- **Summary:** Greedy decoding is nondeterministic because load changes batch size and reduction order; Qwen3-235B gave 80 unique completions in 1000 runs; batch-invariant kernels gave 1000 identical outputs at a throughput cost. Fetch-confirmed.
- **Key quotes:** "even when we adjust the temperature down to 0... LLM APIs are still not deterministic in practice"; "the reduction order for each element must be fixed regardless of the batch-size".
- **Source type:** research-lab engineering blog · **Credibility tier:** 2

### [14] vLLM Batch Invariance docs
- **Summary:** Official documentation for `VLLM_BATCH_INVARIANT=1`, beta, with tensor-parallel caveats and an explicit performance cost.
- **Key quotes:** "Batch invariance ensures that the output of a model is deterministic and independent of the batch size or the order of requests in a batch"; "currently in beta".
- **Source type:** official documentation · **Credibility tier:** 1

### [15] Hidden Technical Debt in ML Systems
- **Summary:** Canonical account of glue code, pipeline jungles, configuration debt and the CACE principle. Foundational.
- **Key quotes:** "a jungle of scrapes, joins, and sampling steps, often with intermediate files output"; "Changing Anything Changes Everything".
- **Source type:** peer-reviewed conference paper (NeurIPS 2015) · **Credibility tier:** 1 · `[foundational]`

### [16] Netflix: Reliable GPU compute
- **Summary:** Production practice: fail-closed diagnostics, no silent no-ops, checkpoint/resume, elastic retryable workers, tolerance windows to prevent remediation cascades.
- **Key quotes:** "Failing closed: if the driver or the diagnostic tool is unresponsive, the check times out and marks the machine unhealthy"; "No silent no-ops"; "resume from the last healthy checkpoint rather than restarting from the beginning".
- **Source type:** company engineering blog · **Credibility tier:** 2

### [17] Google Cloud: Resilient long-running GPU jobs
- **Summary:** Long timeouts, bounded retries, preemption monitoring and declared restart policy. Snippet only.
- **Source type:** official documentation · **Credibility tier:** 1 · `[snippet only]`

### [18] Meta-Algorithm for Inter-Annotator Agreement
- **Summary:** Frames IAA as a foundational pipeline component; contradictory and ambiguous human signals cap achievable model performance. Snippet only.
- **Source type:** academic preprint · **Credibility tier:** 1 · `[snippet only]`

### [19] Open World Object Detection: A Survey
- **Summary:** Problem definitions, benchmarks and metrics for detectors that must identify unknown-class objects. Snippet only.
- **Source type:** academic survey · **Credibility tier:** 1 · `[snippet only]`

### [20] Acceldata: Data Pipeline Monitoring
- **Summary:** Monitoring catches crashes; observability is needed for silent failures such as schema drift, stale data and partial writes. Snippet only; vendor source.
- **Key quotes:** "Silent failures such as schema drift, stale data, partial writes."
- **Source type:** vendor blog · **Credibility tier:** 3 · `[snippet only]`

### [21] Inter-Annotator Agreement glossaries
- **Summary:** IoU as standard geometric agreement; high disagreement (~30%) yields contradictory supervision and an averaged decision boundary. Snippet only; vendor glossaries.
- **Key quotes:** "When annotators disagree on 30% of labels, the model receives contradictory supervision for those examples".
- **Source type:** vendor glossary · **Credibility tier:** 3 · `[snippet only]`

### [22] Qwen2-VL
- **Summary:** Naive Dynamic Resolution with 2×2 merger gives ~28×28 px/token (224×224 → 66 tokens); images packed with length controlled for GPU memory; the explicit 16,384-token cap is documented for video frames, with a separate still-image `max_pixels` ablation. Fixed-resolution downscaling loses high-resolution detail.
- **Key quotes:** "an image with a resolution of 224×224... will be compressed to 66 tokens"; "packed length controlled to limit GPU memory usage"; "limiting the total number of tokens per video to 16384"; "significant loss of detailed information in high-resolution images".
- **Source type:** academic preprint (developer team) · **Credibility tier:** 1

### [23] Internal project documents
- **Summary:** Design, results and status of the VLM whole-frame annotation thread: pipeline configuration, measurement protocol, 20-frame v4 results, human-load and false-accept bars, prompt hash-locking, the 2026-11-16 silent-failure incident and its fix, and the parked field modes.
- **Source type:** project documentation (internal, self-reported) · **Credibility tier:** internal

### [24] Internal run-state observation
- **Summary:** On 2026-11-23 the full-class proposal file held 307 rows with last write 2026-11-18 00:56; no python process was running; the `annotate_full` scheduled task was Ready with last run 2026-11-17 and exit code 1. No verification-stage output file existed.
- **Source type:** live workspace observation (internal) · **Credibility tier:** internal observation

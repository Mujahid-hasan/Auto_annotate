# Deep Research: Critique of the Crop-Verification Setup (vLLM / Qwen3-VL)

> Generated 2026-11-23 | Depth: standard | Sources: 19 external + 17 local | Scope: crop verification only (the "given one crop, is it this class?" job). The whole-frame annotation thread is out of scope except where it is needed to avoid a mix-up.

## TL;DR

The crop checker is unusually disciplined for an internal study. **Tuning the prompt on known crops is legitimate — that is how a class definition gets written — but the tuned score cannot be reported as the field score.** The setup also cannot prove what people want it to prove — with only 201 or 161 bad crops, "zero errors" is still consistent with an error rate above the 1% target — and its strong cost/speed claims come from published benchmarks, not from a test against our own detector. The good news is that the engineering (fail-closed runs, sealed sets, hash-locked prompts, verbatim owner decisions) is genuinely strong. **Keep tuning the rules, get one fresh untouched test set for the headline number, run a head-to-head with the detector, and close the stale mixer report.**

---

## Decision Brief (for the owner) — plain language

**What is working well**
- The system is an *auditor*: it grades crops someone else produced. It is honest that it does not make the detector better and does not train anything. [L16]
- The process writes down its rules before running, logs every decision verbatim, hashes the prompt text, and refuses to carry forward a configuration when a rule fails. That is better than most internal projects. [L6][L16]
- Runs now stop instead of silently writing "nothing found" when the server dies — a real bug was caught and fixed. [L10]
- Iterating the prompt on real failures is the *right* way to write a class definition for a frozen model. This report does not criticise that work; it criticises calling its score the result. [14][L7]

**The three criticisms that matter**
1. **The lab score is being used as the field score.** The dial and the prompt changes were chosen using the same crops that produced the headline numbers. That is fine for writing the rules; it is not fine for claiming accuracy. A fresh, untouched test set is needed for the claim. [3][4][14][L4][L7]
2. **"Zero errors" does not mean "less than 1% errors".** With the samples we have, the honest statement is "we saw no errors, but the real rate could be around 2%". The project's own report already admits this. [5][L1][L3]
3. **The cost argument is borrowed, not measured.** The "600× slower" and "200–1,000× more expensive" figures come from other studies. We never benchmarked our own detector. [7][9][10][L9]

**Decisions requested**
- Approve a **fresh test set** (new crops, never used in any prompt work) and a single pre-agreed scoring rule — for measurement only. Keep tuning the rules on the known crops; that work stays in the lab ledger.
- Approve a **small head-to-head** of detector vs. VLM on the same 20–30 crops.
- Approve **closing ticket 15** — the mixer report on disk still says the sealed box was never opened, although it was opened and scored in November. [L4][L5][L6]

No new hardware is needed. The first two items are a few hours of work plus ordinary GPU time; the third is a document edit.

---

## Executive Summary

The crop-verification setup takes one cropped image, asks a vision-language model served by vLLM whether it belongs to a named equipment class, and routes the answer to auto-accept, auto-reject, or a human based on a confidence threshold. Two classes have been through a full, formal experiment: telehandler (Phase 0) and concrete mixer truck (confirmation). Both produced detailed reports, fixed decision bars, sealed hold-out sets, and explicit verdicts — MARGINAL for telehandler, REFUSED for mixer. Nothing in this pipeline is currently running, and both sealed sets are spent. [L1][L4][L6]

The most important distinction in this report is between **building the definition** and **claiming the score**. The model is frozen, so prompt-card rounds do not train it — they author the instruction. Iterating those rules on real failures is legitimate and necessary, and the literature supports using examples to reduce prompt sensitivity [14]. The problem starts when the number measured on those same crops is presented as the result. In both experiments the operating threshold was derived from the working set that supplies the headline rate, and the mixer prompt was revised twice in direct response to crops from that set (c0107, then c0127). External methodology literature calls this data-dependent selection and test-set reuse, and treats it as a known cause of over-optimistic estimates [3][4]. The project's sealed sets are a genuine mitigation, but they are small — 64 and 57 bad crops — and the rules for downgrading a verdict on sealed evidence are structured so that they barely can fire when the working false-accept count is zero [L2][L5]. The reported 0/201 false accepts has a Wilson upper bound of 1.88%, above the 1% line the project itself set; the report says plainly that "1% is not certified" [L1][L3]. A small-sample rule of three makes the same point: with zero errors in 201 trials, the error rate could still be about 1.5% [5].

A second criticism is that the mixer's REFUSED verdict is a collision of two pre-registered rules rather than a demonstrated safety failure. At a threshold of 0.9 the same data would have produced zero false accepts in 161 bad crops and 19.51% touches — still inside the PASS band — but the plan forbids re-tuning the threshold to satisfy the separation check, so the configuration was frozen at 0.0 and refused [L4]. This was a defensible choice under the rules as written; it is not evidence that the model is unsafe at 0.9, and the report says so itself.

The operational side is the opposite story: the environment is fragile (a port-22 connection limiter, launcher defaults that take another user's GPU, a shell-character bug, scheduled tasks), but the mitigations are unusually strong — a machine-wide lock, fail-closed aborts, automatic GPU release with proof, and hash-verified local label joins [L6][L10][L13][L14]. Cost and speed claims are the weakest evidenced part: they rely on a vendor leaderboard and a 2022 construction dataset rather than our own detector [7][8][9][10][L9].

---

## 1. Status Quo [Confidence: High]

### 1.1 What the job actually is

The crop checker is the second half of the original annotation programme. A detector proposes boxes; the crop around each box is sent to the model; the model answers whether it really is the named class. The verdicts are `good`, `bad`, or `uncertain`, and only uncertain crops reach a human. The programme's own brief says it "does not make the detector better… recall is untouched. No model was trained." [L16] This is an **audit** of labels, not a detector and not a training loop.

The model is `Qwen3-VL-30B-A3B-Instruct-AWQ`, served by vLLM on two RTX 4000 Ada cards at temperature 0.1. Prompts and definitions are hash-locked; labels never leave the local machine; the model sees crops only. [L4][L6][L13]

### 1.2 What the two experiments found

| | Telehandler (Phase 0) | Concrete mixer truck (confirmation) |
|---|---|---|
| Verdict | MARGINAL, provisional | REFUSED at round cap, provisional |
| Selected setting | arm B (definition + 10 examples), dial 0.9 | arm A, dial 0.0, card v02 |
| Bad crops wrongly accepted | 0/201 (Wilson 0–1.88%) | 1/161 = 0.62% |
| Good crops wrongly rejected | not the headline metric | 1/85 = 1.18% |
| Crops sent to a human ("touches") | 389/823 = 47.27% | 3/246 = 1.22% |
| Sealed check | 0/64 bad accepted; 120/274 touches | 1/57 bad accepted = 1.75%; 2/82 touches |
| Status of sealed set | opened once, never re-opened | opened once as a *diagnostic*, never re-opened; verdict unchanged |

Sources: [L1][L2][L4][L5]. The telehandler result is MARGINAL rather than PASS because 47% touches exceeds the 30% PASS bar; the mixer result is REFUSED because the separation gate failed, even though all three rate bars passed [L1][L4].

### 1.3 How the process is governed

A dated bar was fixed before each run: false accept ≤1% decision line; touches ≤30% PASS, 30–50% MARGINAL, otherwise FAIL; false reject ≤10% ceiling [L3][L16]. A hidden "sealed" set of crops was withheld; a mechanical dial rule chose the threshold from the working set; owner decisions were recorded verbatim; prompt cards were versioned v00→v01→v02 with hashes; and a freeze record makes further tuning impossible [L6][L16]. This is more rigorous than an ordinary internal evaluation, and it is the main reason the reports can say things like "no claim without pasted output behind it" [L6].

### 1.4 What is not done

- The full 419-crop mixer run that was proposed in early November was **deferred and never executed** [L7].
- The 20-crop "95% accuracy" figure from the first smoke test is explicitly downgraded by the project itself as "weak evidence, not a result" (17 good, 3 bad, single error in the safe direction) [L7].
- No head-to-head comparison against the project's own detector exists; the report says access was not available [L9].
- No inter-annotator agreement statistic exists for the human labels [6][L1][L4].
- The mixer report on disk has not been updated with the sealed diagnostic; ticket 15 is the last open item [L4][L5][L6].

---

## 2. Emerging Trends [Confidence: Medium]

*For a project-specific critique, this section covers recent developments in the method and in the surrounding practice, rather than market trends.*

**Recent local developments.** The pipeline moved from a single prompt to a governed process: three measurement arms, human-in-the-loop prompt-card rounds where the owner reviews confusing crops and approves wording, a freeze record, and a one-time diagnostic sealed opening [L6][L16]. Operationally, the run machinery was hardened: a fail-closed runner that aborts when a server request fails, an OS-held single-instance lock, automatic GPU release with proof, and hash-verified local label joins [L10][L14]. These are real improvements — the false "DONE with 652 of 680 frames empty" incident is exactly the failure the new guard prevents [L10].

**Recent external practice.** From 2023 onward, two bodies of guidance are directly relevant. First, LLM-as-a-judge guidance recommends keeping part of a manually labelled set as a held-out set used only for the final prompt, using binary or low-precision scoring, sampling rather than scoring everything, and tracking judge cost as its own line [11][12][13]. Second, ML reproducibility work warns that data-dependent decisions and test-set reuse make results look better than they are, and recommends pre-registration — fix the question, metric, and selection rule before touching the test data [3][4]. Prompt-sensitivity research in 2025–2026 shows that small prompt changes can change results substantially and that underspecification is a large part of the problem [14][15][18][19].

**One important boundary.** A headline result from the *whole-frame annotation* thread — "the feature question takes false accept to 0.0%" — is often mentioned in the same breath as crop verification. It does **not** belong to this pipeline: it is a different job (proposing boxes from whole frames) and a different verification stage. It must not be used as evidence that the crop checker is safe [L10][L16].

---

## 3. Critical Assessment

**A distinction before the criticisms.** Two activities are often both called "overfitting" here, and only one of them is a problem. *Specification development* — editing the prompt and rules after looking at failing crops — is how a class definition gets written, and it should continue. *Performance measurement* — producing the number used to decide whether the system is safe — must use crops that were not used to write the rules. The owner's framing is right that the goal is to make the result work in the field; that is exactly why the second ledger matters. A score on tuned crops cannot estimate field behaviour, so insisting on clean measurement serves the deployment goal, not an abstract integrity goal.

### 3.1 Statistical validity [Confidence: High]

**The numbers were chosen on the data they describe.** The dial is derived from the working set [L3][L4], and the mixer prompt was edited in two owner-elected rounds aimed at specific working-set crops (c0107, then c0127) [L4][L6]. As development work this is legitimate. As the basis for the headline rate it is a reproducibility risk: external work says the test set should be used once, and data-dependent selection creates over-optimistic estimates [3][4]. Pecher et al. show that prompt variants produce large variance and that underspecification is a major cause; Wataoka et al. and Stureborg et al. show judges can prefer text resembling their own wording and can be internally inconsistent [14][15][16]. The criticism applies to the *claim*, not to the iteration.

**"Zero errors" is not proof of safety.** The telehandler report states working FA 0/201 with Wilson interval [0.00, 1.88] and says plainly "1% is not certified" [L1]. The rule of three gives a similar upper bound of about 3/n for zero events [5]. Modern networks are also known to be poorly calibrated, so a confidence number such as 0.85 should not be treated as a probability without a calibration check [1]. The sealed sets of 64 and 57 bad crops can detect gross overfitting but cannot certify a 1% rate; the project itself says so [L1][L3][L5].

**The downgrade rules are hard to trigger.** The telehandler downgrade condition requires the sealed false-accept rate to be both more than twice the working rate *and* above 2%. When the working rate is zero, the first part can never be met [L2]. The mixer's sealed result had a raw false-accept rate above 1% yet was classified "PASS (provisional, informational)" because neither downgrade rule fired [L5]. This is not dishonest — the report prints both facts — but a reader who skims the headline may miss it.

**The REFUSED verdict is conservative.** At dial 0.9 the mixer data give FA 0/161 and touches 48/246 = 19.51%, both inside the PASS band. The plan forbids re-tuning the dial to satisfy the separation gate, so the configuration was frozen at 0.0 and refused [L4]. The citation check confirmed these exact figures. The verdict follows the rules; it is not evidence that 0.9 would have been unsafe, and the report acknowledges this [L4].

### 3.2 Operational and reproducibility risk [Confidence: Medium]

The environment has several traps that depend on operator memory: SSH port 22 has a connection limiter that cannot be lifted from the `muja` account; the launcher defaults to GPU 0,1 (GPU 0 belongs to another user) and to a 4,096-token window when the frame job needs 65,536 (the crop job needs 8,192); `pkill -f 'vllm serve'` kills the SSH wrapper itself; and pasting a here-string over SSH appends a carriage return that broke scripts twice [L6][L10][L13]. Two data incidents occurred — a NULL-padded crash tail repaired data-only, and a run that printed DONE while 652 of 680 frames were empty — and both were caught by human vigilance [L6][L10].

Against that, the mitigation is real and unusually thorough: a machine-wide lock with kernel release, fail-closed aborts with a per-frame tile-count assertion, automatic GPU release proven by a closed port and memory readings, kill-by-port, and locally hash-verified label joins with held-box/example-disjointness checks [L6][L10][L14]. A skeptic can say the design is a house of cards; a fairer description is a fragile host wrapped in a careful process.

Reproducibility is the sharpest operational criticism: the whole `.scratch/` tree was untracked (commit `7d80ca8`), so the recipes for the earlier probe numbers are not in git, while raw logs and gate answers are gitignored [L6][L13]. Later scripts were moved to tracked `scripts/annotation/`, but the older numbers remain prose-only claims [L10]. Best-practice guidance on leakage and reproducible ML science applies directly here [4].

### 3.3 Cost and speed [Confidence: Medium]

Our own measured numbers are narrow but real: roughly 775–3,766 prompt tokens per crop depending on arm and round, about 1.24–1.44 seconds per crop, and 63–73 seconds for a whole photo in one request [L4][L9]. The human queue is the operational cost: 47% touches for telehandler, and in the whole-frame thread 2.05 boxes per frame against a human-load bar that remains unmet [L1][L10].

The big claims are borrowed. "About 600× slower than a detector" and "200–1,000× the cost" come from published benchmarks [7][9][10]; the management report states explicitly that our own detector was never benchmarked and that cost figures are calculated, not invoiced [L9]. The Ultralytics leaderboard figure of 0.584 mAP50 is a vendor benchmark over 36 datasets with 10 images each, explicitly not a certification; the 81.47% construction-detector figure is a 2022 best-case result on the SODA authors' own dataset [7][8][9]. Both are useful context, not a business case for our site.

The architecture choice — detector primary, VLM as a sampled second pair of eyes, human gold set, hold-out set — matches practitioner guidance [10][12][13]. One direct measurement (63–73 s/photo versus a 70–420 s prediction from published throughput) sits inside the expected range, so the cost model behaves sensibly [L9]. But until a head-to-head is run, "the VLM is worth it" is a belief, not a number.

### 3.4 Design and methodology [Confidence: High]

The prompt history is the clearest case of tuning on the evaluation set — and, viewed as specification work, the clearest example of the class definition being built. The original prompt accepted concrete pump trucks as mixers (1/6 bad crops correct); a strict prompt requiring a visible rotating drum got 6/6 and then 12/12 on probes of the same small set; the 20-crop "95%" came from 17 good and 3 bad crops; and 32 crops were later quarantined as prompt-development contamination [L7][L8][L12]. The full 419-crop run never happened [L7]. This is normal and useful prompt engineering — the literature finds that examples reduce variance [14] — but it means those early numbers are prompt-development evidence, not results.

Hash-locking a prompt is good provenance, not a cure: it documents *that* the wording changed, not that the change generalises [L11][L16]. The mixer class definition omits `cement_mixer_truck` from its confusable list although the telehandler list includes it — a known taxonomy gap that the model therefore has no basis to reject [L11][L17]. The telehandler definition was built from very few easy positives and a small readable slice of bad crops, and a proposed visual heuristic was disproved eight out of eighteen times [L6][L11].

Human labels are an unexamined dependency. Neither experiment reports inter-annotator agreement, which is the standard proxy for whether ground truth is reproducible and a ceiling on achievable accuracy [6][11]. Ten telehandler boxes are `unjudged`, there is no `bad_type` field, and the owner described "possibly-bad source data" as a reason to shift focus [L11][L17]. If the reference is noisy, a measured 0.6% false-accept rate partly measures agreement with one annotator's habits.

One more distinction matters: a single VLM grades crops in this pipeline; external work warns that judge models show bias and inconsistency, especially when reasoning about text resembling their own instructions [2][11][15][16]. The project's use of a frozen, written class definition is a reasonable mitigation, but calibration and an independent second reader are still missing [1][6].

### 3.5 The strongest skeptic and the strongest defence

A skeptic would say: the checker only grades boxes the detector already drew, so it can never reveal missed objects; its safety number comes from crops used to tune it; its "0%" is a small-sample illusion; and its cost case is borrowed from someone else's benchmark. All four points are at least partly true [4][5][9][16][L9][L16].

The strongest defence is provenance and honesty: the bar was fixed in advance, the sealed sets were opened once, the prompt cards are hash-chained, the owner's words are archived verbatim, failed runs abort instead of lying, and the project printed REFUSED and "MARGINAL" rather than dressing them up as PASS [L6][L14][L16]. A reviewer can audit this work; that is more than can be said for most internal evaluations.

---

## 4. Action Plan

- [ ] Close **ticket 15**: add the sealed diagnostic (FA 1/57, FR 1/25, touches 2/82, verdict unchanged) to `reports/confirmation/concrete_mixer_truck/REPORT.md` and record the owner review. The report currently contradicts its own committed artifacts. [L4][L5][L6]
- [ ] Build **one fresh, untouched test set** (new frames/crops, never used for prompt writing) and fix the metric, threshold and exclusion rule *before* running. Use it for the headline number; keep tuning the rules on the known crops. Report Wilson intervals, not just point estimates. [3][4][5][14][L3]
- [ ] Run a **head-to-head** of the current detector and the VLM checker on the same 20–30 crops; publish precision, recall, and cost per crop for both. This is the decisive missing experiment. [9][L9]
- [ ] Measure **inter-annotator agreement** on a sample of human-labelled crops; add `bad_type` and resolve the 10 `unjudged` boxes. [6][11][L11]
- [ ] Add a **calibration check** (reliability curve) on the held-out set and test whether the confidence dial actually concentrates errors into the human queue. [1][L1]
- [ ] **Version the recipes**: move the `.scratch/` probe scripts into tracked `scripts/`, or commit their hashes and raw outputs, so every published number is reproducible from a fresh clone. [4][L6][L10]
- [ ] Remove the launcher traps: make the launch script default to `GPUS=1,2` and the correct window itself, instead of relying on operators to pass overrides; keep the kill-by-port rule. [L10][L13]
- [ ] Treat the mixer dial-0.9 result as a **new experiment** requiring owner approval, not as a promotion of the frozen card; the card and sealed set stay closed. [L4][L5][L6]
- [ ] Keep the **sampled-audit** design and track human queue size as a first-class cost, not an afterthought. [10][12][13][L9]

---

## 5. Open Questions & Caveats

- No independent second annotator and no agreement statistic exist, so the ground truth's reliability is unknown [6][L1][L4].
- No head-to-head detector benchmark exists; all accuracy and cost comparisons are borrowed from published or vendor studies [7][9][10][L9].
- Most external sources study LLM judges or general classifiers, not a VLM grading single construction crops. They are analogies, not direct evidence about this model [2][11][14][15][16].
- Both headline figures come from interested parties: the Ultralytics leaderboard is a vendor benchmark with small per-dataset samples and run-to-run variation; SODA's 81.47% is a 2022 best-case mAP on its authors' own dataset [7][9].
- The claim that dial 0.9 would still pass was verified as **hypothetical**: the plan forbade re-tuning, so it was never adopted [L4].
- The mixer sealed opening is **diagnostic only**; its 1.75% false-accept rate is informational and does not promote the configuration [L5][L6].
- Scope: this report covers the crop-verification pipeline only. The whole-frame proposal/annotation thread is a different job with different numbers; its results are not used as evidence here [L10][L16].
- This critique does **not** dispute the value of iterating prompts on known failures. It disputes presenting the tuned-set score as the field score. Keep both ledgers: a development score for improving the definition, and a fresh-set estimate for decisions. [3][4][14]

---

## Methodology

**Depth:** standard. **Retrieval:** three parallel retrieval subagents (statistical validity + external evaluation practice; operations + cost/speed; design/methodology). **Quality gate:** all five key areas reached two or more sources including at least one critical source; the 15–25 external-source target was met, so no second retrieval wave was run. **Citation check:** one verification subagent checked ten high-impact claims; eight were fully supported, two were corrected for wording and attribution:
1. Guo et al. support "poorly calibrated" directly; "overconfident" is a characterisation from the full paper, not the fetched abstract. Corrected in this report.
2. Pecher et al.'s own finding is about underspecification; the "completely different rankings" line cites prior work. Corrected in this report.
3. Ultralytics and SODA figures are flagged as vendor/author benchmarks with stated limitations.

**Deduplication:** two duplicate URLs were merged (the inter-annotator agreement glossary and the LLM-as-a-judge survey). **Degradation note:** the retrieval agent's WebSearch calls returned HTTP 429/402; it substituted Firecrawl searches and successful page fetches. No key area was left without sources.

**Outline refinement:** the required "Emerging Trends" section was adapted to cover recent local changes and recent methodological guidance, because a single-project critique has no market trend to report. This is evidence-driven and stays within the project scope. **Phase 4 red-team note (internal):** gaps found — no IAA, no calibration curve, no head-to-head detector, no fresh post-tuning test set; all are surfaced in Section 5 and the Action Plan. No critical new gap emerged that required further retrieval. **Owner feedback after delivery:** the owner argued that tuning on the same crops is acceptable when the goal is to force the model to establish a class definition and make the result work in the field. The report was revised to separate specification development from performance measurement in the Decision Brief, Executive Summary, the Section 3 lead-in, Sections 3.1 and 3.4, the Action Plan, and the caveats. No source changes were needed.

**Local evidence convention:** local project files are cited as [L1]–[L17] and listed in the Bibliography; external web sources are [1]–[19].

---

## Bibliography

### External sources

[1] Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. — *On Calibration of Modern Neural Networks* — https://arxiv.org/abs/1706.04599 — accessed 2026-11-23 — Tier: 1 (peer-reviewed, ICML 2017; foundational)

[2] Zheng, L., Chiang, W.-L., Sheng, Y., et al. — *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena* — https://arxiv.org/abs/2306.05685 — accessed 2026-11-23 — Tier: 1 (peer-reviewed, NeurIPS 2023 D&B)

[3] Hofman, J. M., Chatzimparmpas, A., Sharma, A., Watts, D. J., & Hullman, J. — *Pre-registration for Predictive Modeling* — https://arxiv.org/html/2311.18807v1 — accessed 2026-11-23 — Tier: 1

[4] Kapoor, S., & Narayanan, A. — *Leakage and the Reproducibility Crisis in ML-based Science* — https://reproducible.cs.princeton.edu/ — accessed 2026-11-23 — Tier: 1 (peer-reviewed, Patterns 2023)

[5] Wikipedia contributors — *Binomial proportion confidence interval* — https://en.wikipedia.org/wiki/Binomial_proportion_confidence_interval — accessed 2026-11-23 — Tier: 3 (summarises peer-reviewed primaries)

[6] Mostipak, J. / Voxel51 — *Inter-annotator agreement: metrics and examples* — https://voxel51.com/glossary/inter-annotator-agreement — accessed 2026-11-23 — Tier: 2

[7] Ultralytics — *VLM Leaderboard: Best VLMs for Object Detection* — https://www.ultralytics.com/benchmarks/vlm — accessed 2026-11-23 — Tier: 2 (vendor benchmark, updated 2026-11-19)

[8] Ultralytics / Jocher, G. — *Gemini 4 Hydrogen Auto-Annotation: Object Detection Benchmark* — https://www.ultralytics.com/blog/gemini-4-hydrogen-auto-annotation — accessed 2026-11-23 — Tier: 2 (vendor)

[9] Duan, R., Deng, H., Tian, M., Deng, J., & Lin, J. — *SODA: A large-scale open site object detection dataset for deep learning in construction* — https://arxiv.org/abs/2202.09554 — accessed 2026-11-23 — Tier: 1 (peer-reviewed, Automation in Construction 142, 2022)

[10] Roboflow — *Object Detection vs Vision-Language Models: When Should You Use Each?* — https://roboflow.com/blog/object-detection-vs-vision-language-models — accessed 2026-11-23 — Tier: 2

[11] *A survey on LLM-as-a-judge* — https://www.sciencedirect.com/science/article/pii/S2666675825004564 — accessed 2026-11-23 — Tier: 1 (peer-reviewed survey, 2025)

[12] Evidently AI — *LLM-as-a-judge: a complete guide to using LLMs for evaluations* — https://www.evidentlyai.com/llm-guide/llm-as-a-judge — accessed 2026-11-23 — Tier: 2

[13] Future AGI — *LLM-as-Judge Best Practices in 2026: Calibration, Bias, and Cost* — https://futureagi.com/blog/llm-as-judge-best-practices-2026/ — accessed 2026-11-23 — Tier: 3 (vendor blog)

[14] Pecher, B., Spiegel, M., Belanec, R., & Cegin, J. — *Revisiting Prompt Sensitivity in Large Language Models for Text Classification: The Role of Prompt Underspecification* — https://arxiv.org/html/2602.04297v1 — accessed 2026-11-23 — Tier: 2 (preprint, 2026)

[15] Stureborg, R., Alikaniotis, D., & Suhara, Y. — *Large Language Models are Inconsistent and Biased Evaluators* — https://arxiv.org/abs/2405.01724 — accessed 2026-11-23 — Tier: 2 (preprint, 2024)

[16] Wataoka, K., Takahashi, T., & Ri, R. — *Self-Preference Bias in LLM-as-a-Judge* — https://openreview.net/forum?id=Ns8zGZ0lmM — accessed 2026-11-23 — Tier: 1 (OpenReview/ICLR, 2025)

[17] Kim, J., et al. — *Limitations of large language models in clinical problem-solving arising from inflexible reasoning* — https://pmc.ncbi.nlm.nih.gov/articles/PMC12606185/ — accessed 2026-11-23 — Tier: 1 (peer-reviewed, Scientific Reports 15, 39426, 2025)

[18] Korfiatis, P., et al. — *Evaluating prompt and data perturbation sensitivity in large language models for radiology reports classification* — https://pmc.ncbi.nlm.nih.gov/articles/PMC12343119/ — accessed 2026-11-23 — Tier: 1 (peer-reviewed, 2025)

[19] *A systematic review of vision language models: architectures, applications, datasets and challenges* — https://www.sciencedirect.com/science/article/pii/S2590005626000627 — accessed 2026-11-23 — Tier: 1 (peer-reviewed review, 2026; indexed snippets only)

### Local evidence (project files, all accessed 2026-11-23)

[L1] `reports/phase0/telehandler/REPORT.md` and `sealed_scores.json`, `curve.csv` — Phase 0 verdict and rates.
[L2] `reports/phase0/telehandler/sealed_scores.json` — sealed scoring and downgrade-rule structure.
[L3] `docs/verification/PHASE-0-PLAN.md` — fixed bar, dial rule, sealed-box rules.
[L4] `reports/confirmation/concrete_mixer_truck/REPORT.md` and `curve.csv` — mixer verdict, dial-0.9 figures, stale sealed statement.
[L5] `reports/confirmation/concrete_mixer_truck/sealed_scores.json`, `sealed_run.json`, `hitl/freeze.json` — sealed diagnostic and freeze.
[L6] `HANDOFF.md` — tickets, incidents, rules 1–21, ticket 15 outstanding.
[L7] `FINAL_STATUS.md` — first crop test, 95% correction, deferred 419-crop run.
[L8] `docs/verification/contaminated-crops.txt` — 32 prompt-development crops.
[L9] `ANNOTATION_REPORT_FOR_MANAGEMENT.md` — cost claims and their stated limitations.
[L10] `HANDOFF-ANNOTATION.md` — fail-closed incident, tasks, whole-frame boundary, §7–§10.
[L11] `configs/classes.yaml`, `docs/verification/concrete_mixer_truck-definition.md`, `docs/verification/telehandler-definition.md` — definitions, confusables, taxonomy gap.
[L12] `scripts/verify_crops.py`, `scripts/test_one_crop.py`, `scripts/probe_batch.py` — prompt versions and probes.
[L13] `.gitignore`, `scripts/launch_gpu.ps1`, `scripts/release_gpu.ps1`, `~/auto-annotate/launch_vl_only.sh` (as documented) — reproducibility and launcher traps.
[L14] `docs/verification/AGENT-FREE-RUNBOOK.md`, `docs/verification/RUNBOOK.md` — operational procedures and checks.
[L15] `VLM_FINDINGS_PLAIN.md`, `DEEP_RESEARCH_vlm-vs-detector-for-site-annotation.md` — prior cost analysis and provenance.
[L16] `docs/verification/DESIGN.md`, `docs/verification/CONFIRMATION-PLAN.md` — audit framing, D-rules, §7/§8 gates.
[L17] `reports/annotation/mixer/RESULTS.md` — raw annotation error rate and contamination context.

---

## Source Extracts

### [1] On Calibration of Modern Neural Networks
- **Summary:** Shows modern networks are poorly calibrated and that temperature scaling is a surprisingly effective fix.
- **Key quotes:** "We discover that modern neural networks, unlike those from a decade ago, are poorly calibrated"; "temperature scaling… is surprisingly effective at calibrating predictions."
- **Source type:** academic (ICML 2017) | **Tier:** 1 | **Note:** foundational; "overconfident" is from the full paper, not the abstract.

### [2] Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena
- **Summary:** LLM judges can track human preference but show position, verbosity and self-enhancement biases and limited reasoning.
- **Key quotes:** "We examine the usage and limitations of LLM-as-a-judge, including position, verbosity, and self-enhancement biases, as well as limited reasoning ability"; judges reached "over 80% agreement, the same level of agreement between humans."
- **Source type:** academic (NeurIPS 2023 D&B) | **Tier:** 1

### [3] Pre-registration for Predictive Modeling
- **Summary:** Argues that data-dependent decisions and test-set reuse make results overly optimistic; proposes two-phase pre-registration.
- **Key quotes:** "The test set… is meant to be used once and only once, to provide an honest assessment"; "(unintentional) re-use of test data" generates "overly optimistic results"; subsequent optimisation is "over-hyping."
- **Source type:** research preprint (Microsoft Research et al.) | **Tier:** 1

### [4] Leakage and the Reproducibility Crisis in ML-based Science
- **Summary:** Documents 41 papers across 30 fields where leakage produced over-optimistic claims; provides a leakage taxonomy and model info sheets.
- **Key quotes:** "Data leakage causes reproducibility failures in ML-based science"; "If an analysis choice can be shown to lead to incorrect estimates of predictive accuracy, there is usually consensus in the ML community that it is an error."
- **Source type:** academic (Patterns 2023, Princeton) | **Tier:** 1

### [5] Binomial proportion confidence interval
- **Summary:** Explains why Wilson intervals work for small samples and proportions near zero; gives the rule of three.
- **Key quotes:** Wilson "can be safely employed with small samples and skewed observations"; rule of three: "(0, 3/n)" with no observed successes.
- **Source type:** reference encyclopaedia | **Tier:** 3

### [6] Inter-annotator agreement: metrics and examples
- **Summary:** IAA (Cohen's/Fleiss' kappa, Krippendorff's alpha) is the proxy for label reliability and a ceiling on model accuracy.
- **Key quotes:** "IAA measures label consistency across annotators, a proxy for how reliable the ground truth is"; "if two qualified annotators routinely disagree, the 'right answer' is not well defined"; "It is also a ceiling on achievable model accuracy."
- **Source type:** practitioner reference (Voxel51) | **Tier:** 2

### [7] Ultralytics VLM Leaderboard
- **Summary:** Ranks VLMs on 36 UL37 datasets at 10 images each; top model 0.584 mAP50 and $12.93 per 1,000 images; updated 2026-11-19.
- **Key quotes:** "51 models ranked… Updated Nov 19, 2026"; leader "Gemini 4 Carbon 0.584 mAP50"; site warns repeated runs "move individual numbers by a few points" and not to certify a single dataset's score.
- **Source type:** vendor benchmark | **Tier:** 2 | **Note:** interested party; small per-dataset samples.

### [8] Gemini 4 Hydrogen Auto-Annotation Benchmark
- **Summary:** Documents the leaderboard methodology: 36 datasets, 10 images each, SAM 3.1 box tightening, no confidence scores emitted.
- **Key quotes:** "UL37 measures how closely a model's boxes match human labels on 360 images… Every dataset counts equally."
- **Source type:** vendor blog | **Tier:** 2

### [9] SODA: large-scale open site object detection dataset
- **Summary:** 19,846 images and 286,201 objects across 15 construction classes; YOLOv4 reaches maximum mAP 81.47%.
- **Key quotes:** "19,846 images including 286,201 objects… achieving a maximum mAP of 81.47%."
- **Source type:** academic (Automation in Construction, 2022) | **Tier:** 1 | **Note:** 2022 best-case result on the authors' own dataset, not a head-to-head with our detector.

### [10] Object Detection vs Vision-Language Models
- **Summary:** Detectors are consistent and fast; VLMs suit batch or human-in-the-loop workflows and cost grows with usage.
- **Key quotes:** "Run the same image through the model 100 times, and you'll get virtually identical results"; VLMs "work best in batch processing or human-in-the-loop workflows"; "Costs grow directly with usage."
- **Source type:** practitioner blog (Roboflow) | **Tier:** 2

### [11] A survey on LLM-as-a-judge
- **Summary:** Catalogue of judge biases; warns that judgments reused for training or annotation amplify the biases.
- **Key quotes:** "inherent biases, such as length bias, position bias, and concreteness bias… will undermine evaluation outcomes"; "When LLM-generated judgments serve as feedback for model training or data annotation, these biases risk being amplified and propagated."
- **Source type:** academic survey (2025) | **Tier:** 1

### [12] Evidently AI: LLM-as-a-judge guide
- **Summary:** Practical guidance: binary scoring, a manually labelled held-out set used only for the final prompt, sampling, and tracking judge cost separately.
- **Key quotes:** "Use binary or low-precision scoring"; "keep some part of your manually labeled dataset as a 'held-out' dataset: and only use it to test your final prompt"; "if you're handling a lot of data, you can sample a subset to track performance."
- **Source type:** practitioner guide | **Tier:** 2

### [13] LLM-as-Judge Best Practices in 2026
- **Summary:** Maintains a human gold set, samples rather than scores everything, tracks judge cost as a line item, and prefers a different model family than the generator.
- **Key quotes:** "Maintain a human gold-set"; "Sample, do not score every span"; "Track judge cost as its own line"; "Use a different model family than the generator."
- **Source type:** vendor blog | **Tier:** 3

### [14] Revisiting Prompt Sensitivity in LLMs for Text Classification
- **Summary:** Ten prompt variants across six models; much sensitivity comes from underspecification; instructions plus examples raise accuracy and reduce variance.
- **Key quotes:** "small changes in the prompt can lead to completely different rankings" (citing prior work); "in-context learning provides the most consistent benefit… reduction in standard deviation."
- **Source type:** preprint (2026) | **Tier:** 2 | **Note:** attribution corrected — the "different rankings" line is background, not this paper's own finding.

### [15] Large Language Models are Inconsistent and Biased Evaluators
- **Summary:** LLM judges show familiarity bias, skewed rating distributions and anchoring, plus low inter-sample agreement and prompt sensitivity.
- **Key quotes:** "LLMs are biased evaluators as they: (1) exhibit familiarity bias… (2) show skewed and biased distributions of ratings, and (3) experience anchoring effects"; "low 'inter-sample' agreement and sensitivity to prompt differences that are insignificant to human understanding."
- **Source type:** preprint (2024) | **Tier:** 2

### [16] Self-Preference Bias in LLM-as-a-Judge
- **Summary:** Judges prefer low-perplexity and own-generated text; a risk when a model grades text resembling its own instruction wording.
- **Key quotes:** "GPT-4 exhibits a significant degree of self-preference bias"; "LLMs assign significantly higher evaluations to outputs with lower perplexity than human evaluators."
- **Source type:** academic (OpenReview/ICLR 2025) | **Tier:** 1

### [17] Limitations of LLMs in clinical problem-solving
- **Summary:** Adversarial questions expose rigid pattern matching and miscalibrated confidence — an analogue of the folded-boom-read-as-drum false accept.
- **Key quotes:** "overconfidence in their answers, despite their limited accuracy"; "benchmark successes may stem from overfitting to statistical patterns"; "biased toward surface-level correlations."
- **Source type:** academic (Scientific Reports, 2025) | **Tier:** 1

### [18] Prompt and data perturbation sensitivity in radiology report classification
- **Summary:** Prompt and data perturbations materially change LLM classification outputs; supports perturbation testing over a single frozen prompt.
- **Key quotes:** indexed abstract/metadata only; no verbatim quote taken.
- **Source type:** academic (2025) | **Tier:** 1

### [19] Systematic review of vision language models
- **Summary:** Names prompt fragility and evaluation misalignment as first-class VLM failure modes; most papers report only in-distribution performance.
- **Key quotes (indexed table):** "Prompt Fragility | Highly variable responses to small changes"; "Evaluation Misalignment | Misleading metrics, overfitting to benchmarks"; "Most papers only report in-distribution performance."
- **Source type:** academic review (2026) | **Tier:** 1 | **Note:** full page fetch failed; indexed snippets only.

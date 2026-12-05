# CHAPTER 4: INTERNSHIP EXPERIENCE AND CONTRIBUTION

## 4.1 Organisational Placement

I completed my internship at InSite Project Solutions Pty Ltd (InSite Cam), a Perth-based company that provides technology-enabled construction project monitoring services. The organisation uses fixed-site cameras, cloud-based platforms and visual records to improve project visibility for construction stakeholders. My placement was conducted within the AI engineering and software development team, where my work focused on improving the value of information derived from construction imagery.

The internship developed in two stages. Initially, I worked on a contractual basis focused on image annotation and data preparation. This responsibility later expanded into a full-time remote internship involving dataset development, process improvement, workflow evaluation and AI-related investigations. Alongside assigned operational responsibilities, I explored whether AI-assisted visual analysis could support the organisation's existing monitoring workflow.

A central theme throughout the placement was that technology was evaluated according to its practical contribution to construction monitoring rather than its technical sophistication. Whether the task involved dataset preparation, annotation review or workflow evaluation, the objective remained the same: improving the reliability and usefulness of information obtained from construction-site imagery.

---

## 4.2 Assigned Responsibilities

My responsibilities focused on improving the quality, consistency and usability of visual information within InSite Cam's monitoring service. The work covered annotation, dataset preparation, review-process improvement and AI-assisted workflow evaluation. As the company operated with a small team, responsibilities evolved according to operational requirements rather than a fixed departmental structure.

| Status | Responsibility | Description |
|----------|----------|----------|
| Assigned at outset | Manual dataset annotation | Reviewing imagery, creating annotations and conducting quality review |
| Expanded during internship | Annotation process improvement | Improving consistency, class definitions and review procedures |
| Expanded during internship | Dataset preparation | Preparing verified machine-specific datasets for evaluation and development |
| Independently initiated | AI-supported visual analysis | Evaluating whether automated systems could assist image review while maintaining human oversight |

**Table 4.1: Major Internship Responsibilities**

Annotation and dataset work formed the foundation of my assigned responsibilities. In parallel, I proposed and conducted an exploratory investigation into AI-assisted visual analysis to assess whether automated interpretation could improve the organisation and retrieval of construction imagery. The investigation was scoped as a decision-support study: its purpose was to inform a later operational decision, not to deliver a deployable feature.

---

## 4.3 Understanding the Existing Monitoring Workflow

According to company materials, InSite Cam's monitoring service converts scheduled site imagery into accessible project records that allow stakeholders to monitor construction activity remotely. These materials describe how images are captured by purpose-built cameras and transmitted to a cloud-based platform where users can review progress, compare historical views and access project information linked to construction schedules. These capabilities are company claims and were not independently verified during the internship.

![Overview of InSite Cam's construction monitoring and information workflow](docs/figures/figure-4.1-monitoring-workflow.png)

**Figure 4.1: Overview of InSite Cam's Construction Monitoring and Information Workflow**  
*Source: Developed by the author based on company materials and internship observations.*

Through examining the customer-facing and internal platforms, I developed an understanding of how imagery moved from capture to review, classification and reporting. The internal workflow combined automated detection tools with human review processes to organise large volumes of construction imagery and maintain information quality.

A key observation was that construction imagery does not automatically become management information. The presence of a vehicle within an image indicates that equipment was visible at a particular time but does not, by itself, demonstrate construction progress, productivity or project completion. Human interpretation and project context therefore remained essential components of the monitoring process.

---

## 4.4 AI-Supported Monitoring and Workflow Improvement

A significant aspect of the internship involved evaluating whether artificial intelligence (AI) could strengthen InSite Cam's existing construction-monitoring capability. The objective was to assess whether AI could assist in organising, identifying and retrieving relevant information from large collections of construction imagery, rather than to automate monitoring decisions.

My contribution included dataset preparation, image annotation, workflow evaluation, output validation and analysis of experimental results. Annotation activities were conducted to create and verify reference data required for model evaluation and quality control. Although annotation was important, it served as a supporting activity within the broader assessment of AI-assisted monitoring.

The evaluation compared two complementary roles for AI. A conventional detector identified candidate equipment on every image, while a vision-language model — a system able to describe the contents of an image in words — was investigated as a sampled second stage. Because the vision-language model required substantially more processing time and computing resources, it was evaluated overnight on a subset of images rather than proposed as a replacement for the primary detector. This division of labour kept the evaluation focused on where AI could add information rather than on displacing an existing tool.

Reference data for the evaluation came from two verified machine-specific datasets covering telehandler and concrete mixer truck imagery, with 680 and 218 site images respectively. Human-labelled boxes in both datasets provided the reference data required to assess performance under real construction-site conditions.

![AI-supported image analysis workflow evaluated during the internship](docs/figures/figure-4.2-ai-analysis-workflow.png)

**Figure 4.2: AI-Supported Image Analysis Workflow Evaluated During the Internship**  
*Source: Developed by the author based on the workflow evaluated during the internship.*

The workflow followed a structured process in which construction imagery was prepared for analysis, AI systems generated preliminary interpretations and outputs were reviewed before potential use. Results considered reliable could be retained, while uncertain outputs were referred for human review. Human oversight was built into the design rather than added after the fact: automated results were treated as candidates for validation, not as finished information, and operational decisions remained with human reviewers.

Results varied significantly according to equipment type and image scale. Performance was generally stronger when equipment occupied a larger proportion of the image and weaker when machinery appeared small, distant or partially obscured. Improvements in image-preparation methods increased detection performance, indicating that workflow design was as important as model selection.

| Measure | Telehandler | Concrete mixer truck |
|----------|----------|----------|
| Reference data | 680 frames / 1,160 boxes, including 855 verified target boxes | 218 frames / 419 boxes, including 140 verified target boxes |
| Evaluated sample | 20 selected frames containing 47 verified target boxes | All 218 frames |
| Whole-frame proposal | 0 of 47 located | 127 of 140 (90.7%) |
| Tiled-analysis result on the specified sample | 38 of 47 (80.9%) | 16 of 18 on smallest-box subset (88.9%) |
| Detector misses recovered | 32 of 39 (82.1%) | 88 of 101 (87.1%) |

**Table 4.2: Selected Results of the AI-Supported Visual Analysis Evaluation**

*Note: Results are not direct class-to-class comparisons because the evaluated samples and image-preparation conditions differed. Telehandler testing used a selected 20-frame sample, while the concrete mixer evaluation included the complete dataset for whole-frame analysis and a smaller difficult-image subset for tiled analysis.*

*All figures in Table 4.2 were measured on the organisation's own imagery. External benchmark comparisons were kept separate from these results and are documented in the Technical Evaluation Appendix.*

Validation also exposed limits that a headline figure alone would conceal. Clean results were reported with their sampling limitations rather than as definitive zero-error claims, and uncertain proposals were routed to a human review queue rather than accepted automatically. This kept subsequent interpretation tied to what the evidence could actually support.

A key finding was that practical value depends not only on technical performance but also on consistency, review effort and information reliability. Strong average results alone were insufficient if outputs still required extensive validation or performed inconsistently across different conditions. Consequently, AI appeared most valuable as a decision-support tool rather than as a fully autonomous monitoring solution.

The work contributed evidence regarding how AI-supported visual analysis might complement existing construction-monitoring processes. The findings suggested potential applications in image retrieval, preliminary classification and review prioritisation while reinforcing the continued importance of validation procedures and human oversight.

---

## 4.5 Deliverables and Organisational Value

The internship generated practical evidence regarding where AI-assisted visual analysis could support construction monitoring and where significant limitations remained. Key outputs included two verified machine-specific datasets with human-labelled reference boxes, class-specific performance assessments, documented review guidelines and written evaluations supporting management decision-making.

The principal organisational value was not the creation of a deployable AI feature but the generation of evidence that informed decisions about future development opportunities. The evaluation showed that AI could assist with organising and reviewing construction imagery, particularly by identifying equipment that the primary detection process had not located, while also revealing reliability constraints that would need to be addressed before operational implementation. These constraints included scale sensitivity, variation between equipment classes, the cost of validating uncertain outputs, and the need to distinguish measured results from findings reported in published research.

One practical contribution was the reframing of the central evaluation question. Rather than asking whether the model was accurate in general, the work established *under what conditions* it was accurate: which classes, which image scales and which review arrangements. The resulting recommendation was to retain the fast detector as the primary tool on every image and use the vision-language model only on a limited, overnight sample — a conclusion that was actionable precisely because it was tied to measured evidence.

The internship therefore contributed to InSite Cam's ongoing effort to improve the conversion of visual records into useful project information while maintaining appropriate standards of information quality.

---

## 4.6 Challenges and Responses

The main challenges arose from ambiguous imagery, visually similar equipment and the difficulty of maintaining reliable performance across diverse construction environments. Objects were often partially visible, obscured or difficult to distinguish from other machine types, creating uncertainty for both manual reviewers and automated systems. The influence of image scale described in Section 4.4 was a specific instance of this broader problem.

To address these challenges, review procedures, class definitions and validation controls were refined throughout the investigation. Additional validation procedures were introduced to ensure that performance claims were supported by evidence and that uncertain results were reviewed before use. These controls prioritised information quality over automation rates and helped ensure that findings remained suitable for operational use.

The experience demonstrated that successful implementation depends not only on model performance but also on reliable processes, clearly defined rules and effective human oversight. Without these controls, automation could increase the volume of information produced without improving its practical value.

---

## 4.7 Learning and Professional Development

The internship strengthened my understanding of the relationship between digital technology, information quality and business decision-making. Rather than focusing solely on whether an AI system could generate an output, I learned to evaluate whether the output was sufficiently reliable, interpretable and cost-effective for organisational use.

Several results changed how I framed the investigation. An early result that appeared to be a limitation of the model was traced instead to the conditions under which it was used, shifting the question from whether the technology was capable to when it could be expected to work. Similarly, the absence of errors in a small validation sample would have been misleading if reported without acknowledging the limited sample size. Both cases reinforced the importance of investigating *why* a result occurred before reporting it as a finding.

I also learned to keep different kinds of evidence distinct. Some speed and accuracy comparisons came from published research rather than from our own testing, and maintaining that separation was necessary for the conclusions to be defensible. This experience reinforced the importance of evidence-based decision-making: experimental findings were evaluated according to operational implications rather than technical performance alone, and conclusions were based on documented results rather than assumptions.

Overall, the internship improved my ability to connect technology evaluation with business objectives, organisational requirements and stakeholder needs. It demonstrated that digital tools create value only when their outputs can be trusted, interpreted and integrated into existing decision-making processes.

---

## Technical Evaluation Appendix

This appendix records the technical detail supporting Section 4.4. It is not required for the managerial argument, but is retained so that the reported conclusions can be audited and so that measurement detail does not displace the discussion of organisational value in the main chapter.

### A1. Models and configuration

- Primary detector: a YOLO / RT-DETR ensemble applied to every image; its architecture is recorded in section A7.
- Second-stage model: `qwen3-vl-verification` (QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ), vLLM 0.12, 2× RTX 4000 Ada, `max_model_len=65536`.
- The second stage was run on a sample overnight, not on every image.

### A2. Reference datasets

| Dataset | Frames | Human boxes | Verified target boxes |
|----------|--------|----------|----------|
| Telehandler (`telehandler_all_all_20261107_122637`) | 680 | 1,160 | 855 |
| Concrete mixer truck (`concrete_mixer_truck_all_all_20261103_172908`) | 218 | 419 | 140 |

A verified target box is labelled `good` in the underlying run records. Boxes with other statuses are excluded from the target counts above.

- Telehandler class test: the 20 frames with the most verified target boxes (36–42 telehandlers each; 47 verified target boxes total).
- Site images were approximately 85 megapixels each.

### A3. Image scale and tiling

- Telehandler boxes: 84–143 px within a 7,571 px-wide frame; after 0.917× downscale, 77–131 px, or 2.4–4.1 visual tokens (one token = 32 px).
- Concrete mixer truck median box: 184 px (approximately 5.8 tokens), with 90.7% whole-frame recall on that class.
- Observed threshold: between four and six visual tokens.
- Telehandler configurations (20 frames): whole frame 0/47; 2048 px tiles 26/47 (55.3%); upscaled 1024 px tiles at 2× 38/47 (80.9%).
- Mixer, 12 frames with the smallest boxes: downscaled whole frame 12/18 (66.7%); 2048 px tiled pass with 0.2 overlap 16/18 (88.9%); minimal grid 10/18 (55.6%).
- Detector-miss recovery tracked recall: telehandler 32/39 (82.1%); mixer 88/101 (87.1%).

### A4. Speed, cost and published comparisons

- Published benchmark: detector approximately 2.5 ms per tile versus approximately 1.5 s per tile for the vision-language model (roughly 600×).
- Measured on the organisation's imagery: 63–73 s for a whole image in one request; approximately 1.2 s per tile in the sliced pass.
- Published cost comparison: 200–1,000× per 1,000 images.
- Published comparison of 46 vision-language models across 36 detection benchmarks: best score 0.584; a conventional detector on construction imagery scored 0.81.
- Tiled configuration: approximately 40 tiles per image; 1.5–2 hours of GPU time per 68-image sample; 13–17 hours for a full 680-image pass.
- Human review queue: 2.05 boxes per image against a target of no more than 30% of frames.

### A5. Validation and confidence

- On a hand-checked sample of 23 non-target objects, none were wrongly accepted as telehandlers. With n = 23 this bounds the error rate at up to approximately 12.2%; demonstrating an error rate below 2% at 95% confidence requires approximately 149 checks with no errors.
- Forced-choice verification on mixer proposals: the open question accepted 8 of 34 wrong-class objects (23.5%), while forced choice accepted 0 of 34. All eight were concrete pump trucks whose folded boom had been described as a rotating mixing drum.
- External benchmark figures are drawn from published research. No head-to-head benchmark of the organisation's own detector was available during the evaluation.

### A6. Source records

- `reports/annotation/telehandler/RESULTS.md`
- `reports/annotation/mixer/RESULTS.md`
- `ANNOTATION_REPORT_FOR_MANAGEMENT.md`
- `VLM_FINDINGS_PLAIN.md`

### A7. Detection pipeline architecture (TAI)

Editable source: `G:\Material\Intership\reports\TAI.drawio` (diagram `Page-1`).
This is the authoritative diagram; edit it rather than redrawing from an export.

| Stage | Components |
|-------|-----------|
| Segmentation | `IMAGE` → `SEGMENTATION` → `TILE` |
| Detection layer | `yolo8-L`, `yolo11-L`, `yolo26-L`, `rtdetr-L` in parallel, with `CONFIG` |
| Filter | `FILTER` with `CONFIG` |
| Classification layer | 11 class nodes: `excavator`, `bobcat`, `utility_vehicle`, `light_vehicle`, `truck`, `water_truck`, `forklift`, `scissor_lift`, `telehandler`, `concrete_mixer_tryck`, `wheel_loader` |
| Conflict resolver | `CONFIDENCE`, `CONFIG` |
| Combiner | `COMBINER CLASSBASED`, `IOU`, `CONFIG` |
| Output | `FINAL OUTPUT` |

The diagram labels the mixer class `concrete_mixer_tryck`; run records use
`concrete_mixer_truck`, so the two should be treated as the same class.

Scope: this diagram covers the detector ensemble only. The vision-language-model
second stage described in A1 and A3–A5 is a separate evaluated branch and is not
shown in it.

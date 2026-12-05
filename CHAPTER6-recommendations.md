# CHAPTER 6: RECOMMENDATIONS

InSite Cam should strengthen its existing construction-monitoring service before expanding its use of artificial intelligence. Its current value lies in providing remote access to construction imagery, maintaining visual project records and supporting communication among stakeholders. AI could improve access to this information, but it should support rather than replace the underlying monitoring process. Further development should therefore begin with a reliable visual record, address a defined monitoring need and proceed only when operational value can be demonstrated.

## 6.1 Protect the Monitoring Foundation

The reliability and accessibility of the existing monitoring service should remain the first operational priority when considering analytical development. Company materials describe purpose-built cameras that transmit scheduled construction imagery to a cloud-based platform. My observation of the internal and customer-facing platforms showed that image review, classification and reporting formed part of the existing workflow.

The internship datasets contained hundreds of frames and more than a thousand human-identified equipment examples [M-001][M-002][M-006][M-007]. Although these figures do not represent the company's total image archive, they illustrate how quickly visual information can accumulate and why effective retrieval matters. However, the available evidence does not establish how frequently customers use the platform or whether it reduces site visits, accelerates reporting or improves coordination.

AI cannot compensate for images that were not captured, cannot be accessed or are unsuitable for review. Management should therefore monitor image continuity, accessibility, dashboard usability and reporting reliability before committing substantial resources to additional analysis.

## 6.2 Begin with a Defined Monitoring Question

Each proposed analytical capability should address a specific monitoring question. This requires identifying the intended user, the information needed, the decision the output may support and the measure by which improvement will be assessed.

The internship investigation showed why this distinction matters. Assisted analysis identified equipment instances that were absent from the earlier review record. This improved the completeness of equipment retrieval, but it did not provide evidence of construction progress, productivity, utilisation or completion. A vehicle's presence confirms only that it was visible at a particular time and from a particular camera position.

An internal discussion recorded in November 2026 shows the form these questions can take. An employee proposed to the CTO that the reporting workflow could draw on workhour information held in the project schedule, and that clients might comment on schedule tasks through the portal while a supervisor approved or rejected any resulting change [42]. These are proposals rather than delivered features: the capture records only one mention of each idea and provides no evidence that either was implemented. They are useful as examples of the questions a pilot should define, not as evidence of customer demand.

Vehicle detection should therefore be considered as a method of locating relevant images rather than interpreting overall project performance. Defining this limited purpose would keep analytical development connected to the monitoring workflow instead of allowing technical capability to determine business priorities.

## 6.3 Use AI to Improve Image Retrieval

The initial role of AI should be to help users organise and retrieve construction imagery. The system could identify images that may contain selected equipment and direct them to a reviewer. A person would then validate the result before it was used in reporting or added to the trusted project record.

The internship evaluation showed that detection performance varied according to the equipment category, the apparent size of the object and the way in which the image was examined. A method that performed strongly for one category performed poorly for another, while examining smaller image sections improved the retrieval of less visually prominent equipment. In a 20-frame class test, the selected tiled configuration located all 47 verified telehandlers [M-047]; that result was specific to the class and arrangement tested, not a general accuracy rate. Performance observed under one set of conditions therefore cannot be assumed to apply across the wider monitoring environment.

Internal release records indicate that scheduled reporting and project-data pre-filling form part of InSite Cam's developing digital workflow [42]. The same capture identifies FARAI as the engineering name corresponding to the marketed Forge AI Reporting product and records that it was still described as under development in September 2026 [42]. These records do not independently establish customer use or business value. Any image-retrieval capability should therefore support the existing reporting process and be tested against the current manual approach.

## 6.4 Maintain Human Validation and Information Control

Human validation should remain part of AI-supported monitoring, particularly for uncertain outputs and information that may influence a project decision. In a 20-frame test, the selected arrangement referred an average of approximately 2.05 proposed object locations per frame for review [M-054]. The planned limit on the share of frames referred to a person was not met, so review effort remained part of the operating cost of the capability.

The investigation also showed why favourable headline results must be treated cautiously. One variation increased correct equipment naming from 42 of 47 to 44 of 47 [M-048][M-053] and increased accepted proposed locations from 50 to 190. However, 127 of the additional locations concerned objects that had not been independently examined [M-055][M-063]. The variation was therefore withheld because its apparent improvement could not be verified.

Each reviewed output should be recorded as accepted, corrected, withheld or rejected. Management should also maintain consistent equipment definitions and assign responsibility for approving their use. During the internship, the distinctions came from company personnel — a fork, a railed platform or a hook — and were translated into review rules a person could audit. Without a shared vocabulary, the same category could be interpreted differently during data preparation, system evaluation, reporting and customer communication. Before wider implementation, InSite Cam should confirm the contractual, access-control and privacy requirements governing project imagery and analytical outputs. The platform's use of read-only access for some reporting users shows that permission levels already form part of the company's digital workflow [42]. The same control principle should be applied to analytical outputs.

## 6.5 Measure Operational and Customer Value

AI-supported monitoring should be assessed through business and operational measures as well as technical performance. The experiments showed that selected equipment could be retrieved from construction imagery, but they did not establish reductions in reporting time, operating cost or manual workload.

**Table 6.1: Measures for Evaluating Monitoring Capabilities**

| Measure | What it records | Management purpose |
|---|---|---|
| Visual-record continuity | Completeness and time coverage of scheduled imagery | Determines whether the imagery is sufficiently complete for monitoring and analysis |
| Retrieval time | Time from a defined monitoring question to the identification of a useful image | Tests whether AI reduces the time required to locate relevant images |
| Report-preparation time | Staff time required to assemble and verify information from the visual record | Measures any improvement in reporting efficiency |
| Manual review volume | Number of images or proposed object locations referred to a person | Determines whether automation reduces work or transfers it to reviewers |
| Correction rate | Proportion of initially accepted outputs changed after review | Measures the reliability of outputs entering the monitoring record |
| Stakeholder use | Whether authorised users access and apply the resulting information | Assesses whether the capability contributes to customer value; access alone is not use |
| Development and validation effort | Staff hours, elapsed time and direct resources required to move from a question to an approved function | Assesses whether the capability can be maintained at a reasonable operational cost |

Baseline values for most of these measures were not available. Management should record the existing retrieval time, reporting effort, review volume and correction rate before beginning a pilot. Results should then be compared with the same measures. Customer outcomes such as fewer site visits or faster decisions should not be claimed unless supported by usage evidence or stakeholder feedback.

## 6.6 Conduct a Controlled Pilot

InSite Cam should test one limited analytical function through a controlled pilot. The pilot should begin with a reliable set of project images and one clearly defined monitoring question, such as retrieving images containing a selected equipment category. Its performance should then be compared with the existing manual process.

Each stage should supply the evidence the next one needs. Image continuity establishes what the archive can support; a defined question establishes what is worth measuring; a limited test establishes where the function works; and validation establishes whether it works reliably and what review workload it creates. Validation is the critical gate. A function that fails it should be refined, restricted or withdrawn rather than admitted on the strength of a favourable average.

**Figure 6.1: Staged Introduction of Analytical Capabilities**

<!-- FIGURE: reports/figures/fig-6-1-staged-pilot.png | Staged introduction of analytical capabilities -->

Continuation should depend on whether the function reduces retrieval or reporting effort, maintains information quality and avoids disproportionate review requirements. A function that does not meet these conditions should be refined, restricted or discontinued.

The pilot would require cooperation among employees who understand the monitoring platform, construction context, reporting requirements and analytical evaluation. Management should assign responsibility for defining categories, validating outputs, approving their use and communicating their limitations.

This controlled approach would allow InSite Cam to evaluate AI as a supporting capability without weakening the reliability of its construction-monitoring service.

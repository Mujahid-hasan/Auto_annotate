# CHAPTER 5: ANALYSIS OF DIGITAL PROJECT MONITORING

InSite Cam's primary business strength is its digital project-monitoring foundation: scheduled construction imagery, platform-based access and the reporting routines that turn site conditions into information stakeholders can use. An internal project record identifies FARAI, marketed as Forge AI Reporting, as an AI-supported reporting capability already delivered within that service. The experimental capability examined in this chapter is a separate, earlier-stage attempt to organise and interpret visual records. Artificial intelligence may strengthen the monitoring service where it makes that record easier to retrieve, interpret or apply to a defined decision, but the internship evidence supports a selective role rather than broad automation.

## 5.1 Business Value of Digital Monitoring

Digital project monitoring reduces the information gap between a construction site and the stakeholders who fund, supervise and deliver the work. Construction continues while project managers, consultants, owners and contractors cannot be present at every moment. A visual monitoring system replaces dependence on physical presence with dated site records that authorised users can review remotely.

According to company materials, InSite Cam captures scheduled site imagery and makes it accessible through a cloud-based platform, with functions for reviewing progress, comparing historical views and connecting visual information with construction schedules. These are company descriptions; customer-outcome evidence was not available during the internship. My own observation of the internal and customer-facing workflows confirmed that imagery passed through established processes of review, classification and reporting. The service therefore extends beyond taking photographs: its purpose is to turn changing site conditions into an organised record that can be accessed after the event.

The continuity of that record matters. A single image shows conditions at one moment; a sequence of dated images allows stakeholders to compare conditions over time and gives them a common visual reference instead of leaving them dependent on memory, verbal updates or isolated site visits. Customer usage patterns and decision outcomes were not available for evaluation during the internship. The practical effect is narrower: digital monitoring makes site information more accessible and creates a continuing visual basis for project review.

The service should be assessed through the quality and usefulness of its information, not the number of images collected. A project manager who cannot locate the frame showing a particular area on a given date gains little from a large archive. A smaller set of accessible, decision-relevant records contributes more to coordination and accountability on a live site. The same standard applies to artificial intelligence: it adds value only when it improves the accessibility, reliability or interpretation of the monitoring record.

## 5.2 Value of the Current Offering

InSite Cam is paid for a combined camera-and-platform information service, not for cameras in isolation or for a standalone analytical model. Its value rests on four functions. Scheduled cameras create visibility of selected site views; the imagery documents conditions as a dated record; platform access lets authorised stakeholders review that record without attending the site; and shared records give participants a common reference when they discuss the work. These functions answer a practical customer question: a project manager can check progress remotely, a consultant can review an emerging issue, an owner can keep visibility across several projects, and a contractor can refer to the same dated evidence as the client.

Together the functions create potential value that the available evidence describes in functional terms. Stakeholders can inspect site conditions without attending every time, refer to dated evidence during discussions, compare current and earlier conditions, rely less on fragmented verbal updates, and retain a visual record for later investigation. These are plausible contributions to coordination and accountability, not measured outcomes.

The offering already includes an analytical layer. An internal project record dated 23 November 2026 identifies FARAI as the engineering name for the feature marketed as Forge AI Reporting, and describes scheduled automatic reports, reports pre-filled with programme tasks and site data, and the ability to record, list and compare successive versions of a project schedule as released functions. The same record lists work-hours integration and client comments on schedule tasks as proposals rather than delivered features. This comes from an internal record rather than from customer evidence. Internal technical documentation also links FARAI to AI Notes and EPPM Reports, but gives no account of what those reports contain or how customers use them, so no customer-value claim is made for ePPM. The distinction matters here: AI-supported reporting is already part of the service, whereas the detection and annotation work assessed in the internship is a separate, earlier-stage capability.

The functions are complementary. A detailed image has little value if it cannot be accessed when a dispute or programme question arises, while platform access has little value if the imagery is incomplete or difficult to interpret. Reporting cannot compensate for missing records. Internship material confirmed that the system produced detailed site imagery suitable for review, but resolution alone did not guarantee usable information: equipment could still be difficult to interpret because of distance, obstruction or environmental conditions. Usefulness therefore depends on a chain of information quality from capture to stakeholder use, and weakness at any stage reduces the value of the whole process.

Management's priority should remain the monitoring foundation. The delivered reporting capability and any future analytical capability both depend on reliable capture, adequate coverage, secure access and disciplined review. An analytical system cannot reconstruct an event outside the camera's view or interpret an unreadable image. The relevant question is how far the existing capability can be trusted and where the experimental work might extend it.

## 5.3 From Visual Records to Structured Information

A large image archive is not the same as structured project information. Images record site conditions, but they do not identify which frames are relevant, what objects appear in them or how those objects should be interpreted. As the archive grows, finding specific information manually becomes harder.

A reviewer looking for a particular item of equipment may inspect many frames before finding the relevant one, and must then judge whether the object has been classified correctly and whether its presence matters to the monitoring question. Manual review supplies informed judgement, but its consistency and workload become significant as volume increases.

Historical records may also be incomplete. The evaluation datasets contained 680 frames with 1,160 human-drawn telehandler boxes and 218 frames with 419 concrete mixer truck boxes, measured on InSite Cam's imagery in November 2026. These figures describe the evaluation material, not the company's full archive. The boxes did not represent a complete examination of every object in every frame: some objects had been marked and reviewed, while other areas had not been assessed. The absence of a box therefore did not necessarily mean a vehicle was absent; it often meant that nobody had examined that area.

This distinction affects information quality. Treating an unmarked object as absent can make the record look complete while omitting relevant information; accepting every proposed object can introduce wrong labels. The workflow must separate three conditions: verified information, information shown to be incorrect and information still unexamined.

Search, classification and object detection may help organise the archive. Object detection is software that locates and labels selected objects within an image. Its business value lies in directing a reviewer toward relevant imagery: a project manager looking for evidence of a particular site activity can work from a smaller and more relevant set of frames.

Locating an object and naming it correctly are separate tasks. In the final measured configuration of the 20-frame evaluation, the detailed model located all 47 human-verified telehandlers but named only 42 correctly; the remaining cases assigned real machines to other vehicle categories. A process that ignores this distinction may give users false confidence, because a structured label can appear more certain than the evidence behind it.

Converting imagery into structured information therefore requires validation. AI may propose an interpretation, but a reviewer decides whether it is trustworthy enough for the intended use. Verified outputs can be retained and uncertain cases kept separate. The quality of this conversion matters more than the number of labels produced.

## 5.4 Role of Vehicle Detection

Vehicle detection is one method for organising and retrieving construction imagery. It may make the archive easier to search by directing reviewers to frames that are more likely to contain selected equipment, and can focus attention on relevant periods of site activity.

Vehicle presence is not evidence of construction progress. A telehandler or concrete mixer truck in an image confirms only that the equipment was visually present in the monitored area at that moment. It does not show how long the machine operated, whether it was used productively, how much work was completed or whether the activity met the programme. Those conclusions require further evidence and professional judgement.

The internship evaluation shows why this limit matters. The conventional detector located 127 of 140 verified concrete mixer trucks in complete frames but 0 of 47 verified telehandlers in the corresponding whole-frame test, measured on InSite Cam's imagery in November 2026. The difference did not mean that one class was more relevant to monitoring. Telehandlers generally appeared smaller in the wide site views and were harder for the system to recognise after the images were reduced for processing.

Examining the images in smaller sections improved telehandler recovery. The detailed image-description model recovered all 47 verified telehandlers in the 20-frame test, though it did not name every one correctly. Performance therefore depended on equipment class, image scale and processing method. A single overall accuracy figure would conceal differences that affect whether the output is useful.

The appropriate role of detection is to support search and review prioritisation, including for objects earlier records missed. A reviewer then inspects the visual evidence and decides what it means for the project. The original imagery remains the monitoring record; detection helps navigate it, while project judgement stays with the reviewer.

## 5.5 Findings from the Internship Work

The internship produced evidence of a useful but tightly bounded capability. Its clearest contribution was retrieval: I recovered 32 of 39 telehandlers and 88 of 101 concrete mixer trucks that earlier review had missed, measured on InSite Cam's imagery in November 2026. For a project manager searching for a particular machine, this turns a long list of frames into a much shorter one.

Performance was also uneven. Whole-frame analysis found 127 of 140 mixer trucks but none of 47 telehandlers, and small, distant or partly obscured machines remained difficult even after the imagery was divided into sections. Concrete pump trucks were sometimes read as mixer trucks because their folded components looked alike in these wide views. Any performance claim must therefore name the equipment class and image condition; a site-wide average would hide differences that determine whether the output is usable.

Human checking stayed inside the workflow. The final configuration referred about 2.05 proposals per frame and missed the intended limit on the share of frames referred to a person. A further finding concerned results that looked stronger but could not be verified. One variant increased correct naming from 42 of 47 to 44 of 47 and expanded the accepted set from 50 to 190 boxes, but 127 of the added boxes referred to objects nobody had examined. I kept the smaller measured result. The small check sample also limits confidence in the reliability estimate.

Table 5.1 connects the findings to the management decisions they support.

**Table 5.1: Internship Findings and Their Management Implications**

| Finding | Evidence (measured on InSite Cam's imagery, November 2026) | Management implication |
|---|---|---|
| Equipment missed by earlier review can be recovered | 32 of 39 telehandler misses; 88 of 101 mixer misses | Improve retrieval from incomplete records |
| Performance varies by class and image scale | Conventional detector: 0 of 47 telehandlers whole-frame; 127 of 140 mixer trucks | Set class- and condition-specific limits; reject site-wide claims |
| Human review remains part of the workflow | About 2.05 proposals per frame referred to a person; the 30 per cent referral limit was not met | Budget review capacity as a cost of the capability |
| Small samples limit confidence in reliability estimates | A small false-accept check cannot establish a low error rate | Report sample size and uncertainty before claiming reliability |
| An apparently stronger result was withheld | Naming rose from 42 of 47 to 44 of 47 and the accepted set from 50 to 190 boxes, but 127 added boxes were on unexamined objects | Do not admit outputs whose correctness cannot be measured |

The findings define the operating boundaries within which AI-assisted review might be useful. The controls that enforce those boundaries are considered next.

## 5.6 Human Oversight and Quality Control

Human oversight is necessary when an AI-generated interpretation may enter a project record or influence future system development. A monitoring service whose credibility rests on reliable records needs a person to decide which proposed labels are trustworthy.

The workflow separates proposal from acceptance. Construction imagery is collected and prepared, AI proposes an interpretation, and a reviewer decides whether the image supports it. Confirmed results may be recorded; uncertain or incorrect ones remain outside the trusted dataset. This prevents an automated suggestion from being treated as a verified project fact.

The variant described in Section 5.5 shows the control in operation: a higher headline figure was set aside because its correctness could not be measured. Without that refusal, untested assumptions would have entered the trusted record as operational claims.

Human judgement was also necessary because visually similar equipment could be distinguished only through construction-specific features. Employees contributed the operational definitions needed to interpret those differences. A reliable system would therefore require both analytical software and the contextual knowledge of personnel familiar with site equipment.

Quality control creates value and cost. Validation keeps unreliable labels out of the record but consumes employee time, so review capacity belongs in the operating cost of the capability. The immediate validation actions were estimated at about two hours of annotation work and one engineer-week, which suggests a limited pilot is manageable; the recurring cost at operating scale remains unknown.

Where AI supports customer-facing information, reviewers also need defined authority to confirm, reject or escalate a proposal about what a site image shows. The company should keep a record of how each result was produced and validated so that an important entry in the project file can be traced later. Oversight works best as a documented control process, with the disposition of each reviewed output recorded at the time of decision.

## 5.7 Operational Feasibility

Operational feasibility asks whether the complete workflow saves effort once validation and correction are included. The internship combined a conventional detector screening every frame with a slower image-description model used selectively on difficult cases and on frames where the detector found nothing. On InSite Cam's imagery, applying the slower model to one frame in ten — about 68 frames — took roughly two hours, against an estimated 13 to 17 hours for all 680 frames. Selective use is feasible; full-scale use would be costly.

Whether it saves work overall remains unknown. The final configuration referred about 2.05 proposals per frame and missed the intended referral limit, so uncertain outputs still need attention. Reviewer time was not measured during the internship, and the total labour effect of assisted review could not be established. A pilot tied to a specific monitoring question should record reviewer time, corrections, unresolved cases and whether the result changed the decision.

## 5.8 Strategic Value

The strategic potential of AI lies in strengthening InSite Cam's current service through a combination of site imagery, construction knowledge, the delivered reporting capability and controlled analytical processes. Access to a general-purpose model alone does not create a defensible monitoring capability. Greater value may come from connecting analytical tools to the company's historical records, platform workflow and understanding of site conditions.

The internship showed why this combination matters. Performance depended on features of InSite Cam's imagery — wide views, small distant objects and visually similar construction equipment — and employees supplied operational definitions that helped distinguish equipment categories. A generic system implemented without company-specific evaluation would not necessarily capture these conditions.

A validated body of site imagery, documented review rules and an already-delivered reporting capability could become an organisational capability. It could show which analytical functions are dependable, where human judgement remains necessary and how uncertain information should be handled. This combination is potentially more defensible than access to an AI model alone, although neither exclusivity nor commercial scale has been tested.

The strategic priority should be integration with the current service. AI-supported search, classification and review prioritisation connect directly to the company's role by making visual records easier to retrieve and interpret. An initiative disconnected from customer monitoring needs would consume engineering and review resources without strengthening the core offering.

Each proposed capability should therefore be tested against a defined construction-monitoring decision, validated on the company's imagery, bounded by known limitations and equipped with a review path for uncertain results. Its operational effect must also be measured. This approach develops analytical capability without weakening confidence in the monitoring record.

## 5.9 Risks and Limitations

The internship identified several conditions that limit AI-supported monitoring. Table 5.2 sets out each risk, its consequence for project monitoring and the condition management should attach to further use.

**Table 5.2: Risks and Conditions for Responsible Use**

| Risk | Consequence for project monitoring | Condition for responsible use |
|---|---|---|
| Incomplete visual coverage | Equipment outside the frame or obscured is missed; absence of a detection read as absence from site | Treat unexamined or invisible areas as unknown; check frames where nothing was found |
| Variable image quality and object scale | Recognition changes with weather, lighting, distance and equipment size | Validate separately for each equipment class and image condition |
| Incorrect or uncertain classification | Wrong labels enter the record with apparent authority | Keep trusted, uncertain and rejected results clearly separated |
| Overinterpretation of vehicle presence | Progress or productivity inferred from mere visibility | Do not present detection as a progress or utilisation measure |
| Human-review workload | Cost of quality shifts to reviewers; scaling creates a bottleneck | Set and monitor an explicit limit on referred frames |
| Limited evaluation scale | Site-wide reliability unsupported by the evidence | Treat results as pilot evidence and extend evaluation before scaling |
| Privacy and data governance | Site imagery handled outside agreed controls | Keep labels local; define access, retention, external processing and accountability |
| Customer interpretation risk | Users assign more certainty to an AI label than the evidence supports | Show the status of each result and do not present uncertain outputs as confirmed facts |

The principal telehandler test used 20 frames selected because they contained the most telehandlers, and one false-acceptance check covered 23 objects. These suited a class-specific test but cannot support a site-wide reliability claim. A larger full-class evaluation had been started but was not complete, and its results were unavailable for this chapter. The findings should therefore be treated as pilot evidence.

Construction imagery may contain people, equipment, site layouts and other project information. Labels were kept within company-controlled systems during the internship, but the internship did not test a complete governance framework. Wider use would require clear rules for access, retention, external processing and accountability. These conditions frame the overall assessment that follows.

## 5.10 Overall Assessment

InSite Cam's primary business strength is its digital project-monitoring foundation, not the experimental capability examined during the internship. Scheduled imagery, platform access and reporting routines create the visual record through which project managers, consultants, owners and contractors observe, document and discuss changing site conditions. The company already delivers AI-supported reporting within that service; the internship assessed a separate, earlier-stage capability for organising and interpreting visual records.

The internship points to a narrow but real contribution. AI-assisted processing recovered information that earlier review had missed and made a large archive easier to search, which can help a reviewer reach a more complete view of site activity. It also establishes the limits of that contribution: performance varied by equipment class and image condition, classification was less reliable than location, and uncertain outputs still required human judgement. Vehicle detection is useful for retrieval and review support; it is not a measure of progress, productivity or utilisation.

The digital monitoring service remains the source of customer value, and the experimental capability has not yet shown that it changes that judgement. It may strengthen the service where it improves access to relevant imagery or reveals omissions in existing records, but it has not demonstrated that it can replace review or operate reliably across site-wide conditions. Overall, the internship supports a cautious but positive assessment of AI within InSite Cam's monitoring workflow. Its greatest value lies in improving the organisation and accessibility of project information rather than replacing established review processes. The company's primary strength remains its monitoring infrastructure, visual records and reporting workflow, to which AI may contribute as a carefully validated analytical capability.

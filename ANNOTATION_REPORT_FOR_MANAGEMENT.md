# Annotation Quality: What We Measured, What It Costs, What We Need

**Prepared for:** Engineering / Operations leadership
**Prepared by:** Annotation team
**Date:** 17 November 2026
**Purpose:** To justify the annotator time and engineering effort requested in §5.

---

## Summary

We tested our annotation pipeline on 20 site photos and confirmed that, **for the one class
we are testing — telehandler — it puts a box on every telehandler a person had already
boxed.** It does **not** currently let us prove how many telehandlers it misses on photos
nobody has ever checked, and that is the number a client or an auditor will ask for.

Closing that gap costs **about 2 hours of annotator time and one engineer-week.** It
converts our quality statement from "we believe it is good" into a number we can
defend, and it gives us a way to add new equipment classes without commissioning new
training data each time.

---

## 1. Where we stand today

These figures are from our own test run on 20 photos taken from our own site cameras.
Each photo is 85 megapixels — roughly forty phone photos combined.

| What we measured | Result |
|---|---|
| Telehandlers a person had already boxed in those photos | 47 |
| Telehandlers that received a box | **47 of 47 (100%)** |
| Telehandlers given the correct name | **42 of 47 (89%)** |
| Non-target objects accepted as a telehandler | **0 of 23 hand-checked** |

The first and last rows are the important ones. It does not miss a telehandler that a
person has boxed, and it did not accept any of the 23 non-target objects we checked.

### Answer to the reviewer's question — 47 of 47, but not "and nothing else"

**On detection, yes: every one of the 47 telehandlers a human had already boxed received a
box.** That row is exact.

**On "no other object", no — that is not what the row says, and it is not true.** On those 20
photos the model proposed **about 44 machines per photo, roughly 880 boxes in total**, most of
them not telehandlers: excavators, skid steers, boom lifts, utility vehicles, unclassified
machines. What the pipeline does with them is the point:

| what happens to a proposal | count on these 20 photos |
|---|---|
| accepted as a telehandler | 50 — all 50 checked and all 50 real |
| sent to a human queue instead of accepted | 41 |
| non-target objects examined by hand, wrongly accepted | **0 of 23** |

So the accurate statement is: **it boxes everything it thinks might be a machine, then a
second stage throws out what it cannot substantiate.** It is not a system that sees only
telehandlers; it is a system that does not quietly accept anything else.

Two qualifiers that must travel with the number:

- **"Detected" and "named correctly" are different figures.** 47 of 47 boxed, but **42 of 47
  (89%) named correctly** — 44 of 47 with the rescue pass. The five misnamed ones are real
  telehandlers called `skid steer`, `wheel loader`, `mobile crane` or `other`.
- **These are the 20 hardest photos in the set**, not a random sample: they were selected
  because they hold the most telehandlers (47 of the 855 in the 680-photo set). They are the
  right photos for a class test and the wrong photos for estimating a site-wide rate.

**One qualification on the last row.** Zero out of 23 is a small sample. Statistically
it means our error rate could be as high as **12%** — not that it is zero. To state
with 95% confidence that the rate is **below 2%**, a person must check **149 objects
and find no errors.** We have checked 23. This is the single cheapest gap to close and
it is the first item in §5.

---

## 2. The question — asked about one class, not about everything in the photo

**On the reviewer's note: agreed, and this is the scope the work already uses.** A site photo
holds many kinds of machine and many people. We hold no complete crop of every object in any
single picture, so "what did the model fail to box across this whole photo" is not a number we
can obtain, and it is not the number this test needs.

Every measurement in this report is confined to **one class at a time** — today `telehandler`,
the class we have a written definition, a hash-locked set of discriminators and a
human-labelled reference for. Within that boundary the question *is* answerable:

| | |
|---|---|
| reference | 680 frames / 1,160 human-drawn boxes, of which **855 are marked `good`** |
| what the model is shown | the plain photo — no detector output, no human boxes |
| what it is compared against | the human boxes, joined on our machine after the run |
| the question | of those 855, how many did the model find, and how many did it name correctly? |

One gap remains, and it too is about **one class, not about everything**:

> *"Is there a telehandler in this photo that nobody ever boxed?"*

A telehandler with no box appears in no record, so no score computed from the records can
notice it. The honest treatment is not to guess but to look: boxes the model draws on objects
nobody has labelled are **not negatives** — they are unexamined. They are sampled and put in
front of a person (40 such boxes are already in a review kit). Each one is then either a real
telehandler the annotator missed, which is a gain, or a wrong object, which is a false accept.
That check is cheap, it is per class, and it is the only part of the miss question a script
cannot close.

---

## 3. What we tested for a solution, and what we found

We evaluated using a large vision-language model (the same class of AI model as a
chat assistant that can see images) as an alternative box-drawer.

**It does not work in that role.** Four findings, each from a published benchmark —
*not from our own run*, and labelled as such:

- **Speed.** A standard detector processes one image tile in about **2.5 milliseconds**
  (published benchmark). The vision-language model takes about **1.5 seconds** for the
  same tile — roughly **600 times slower.** On our photos, that works out to **63–73
  seconds per photo** (this figure *is* ours, measured on our own hardware).
- **Accuracy.** Across a published comparison of 46 vision-language models on 36
  detection benchmarks, the **best** model scored **0.584**. A conventional detector
  on construction imagery scores **0.81**. The best available model is still behind.
- **Stability.** The same photo processed twice can produce slightly different boxes.
  That makes it unsuitable for any output we need to version or audit.
- **Cost.** Roughly **200 to 1,000 times** the cost per 1,000 photos of the detector we
  already run.

**Where it is genuinely useful — with one correction from our own run.** The model can look
at a photo with no boxes drawn and propose the machines it sees, which is the only available
way to answer the question in §2. But **it cannot do that from the whole photo in one piece.**
Sent the full 85-megapixel frame, it boxed **0 of 47** telehandlers: at that scale each machine
lands on about three image tokens. It has to receive **sliced tiles** — about 40 per photo —
which is the configuration behind every measured result in this report.

That changes the arithmetic, so the figure is restated:

| pass | tokens per photo (measured) | 680 photos | 68 photos (1 in 10) |
|---|---|---|---|
| whole photo, one request | ~16,400 | ~75 min | ~8 min |
| **sliced tiles (the one that works)** | 167,000 (40 tiles) – 670,000 (133 tiles) | **~13–17 h** | **~1.5–2 h** |

The whole-photo row is cheap and blind. The tiled row is the affordable one at sample size —
overnight, unattended.

The conclusion is not that the model is unsuitable. It is that we have been pointing
it at the wrong job, and at the wrong resolution.

---

## 4. The proposal in one paragraph

Keep the existing detector as the primary tool on every photo — it is fast, accurate
and already working. Add the vision-language model as a **second pair of eyes on a
sample**: one photo in ten, chosen at random, plus every photo where the detector
found nothing. The first catches problems we did not know we had; the second looks
where a miss is most likely by definition. The sample runs **one class at a time** —
today the telehandler — on the tiled configuration above, never a mixed sweep of every
object in the photo. Both run overnight and require no supervision.

This is the sampling design for the **test** we are finishing, not a field rollout: the
owner's direction is to finish the single-class test first.

---

## 5. What we are asking for

| # | Work | Who | Time | Returns |
|---|---|---|---|---|
| 1 | Check **149 non-target objects** by hand | Annotator | **~2 hours** | Replaces "error rate unknown" with "under 2%, 95% confidence" |
| 2 | ~~Reduce one server setting from 65536 to 8192~~ — **withdrawn as written; see below** | Engineer | — | It does control parallelism, but the current photo job cannot run at 8,192 |
| 3 | Separate "unknown machine" from "not a machine" in the label set | Engineer | **~10 min** | Stops unidentified equipment being silently discarded |
| 4 | Re-run 6 known-failing photos at higher resolution | Engineer | **~3 hours** | Determines whether those 6 failures are fixable or fundamental |
| 5 | Wire in an existing refinement model to tighten box edges | Engineer | **~2 days** | Removes a hand-tuned fudge factor currently applied to every box |
| 6 | Test supplying example images alongside the text description | Engineer | **~1 day** | Cheapest remaining lever for the 11% naming error |

**Total: approximately 2 hours of annotator time and one engineer-week.**
No new hardware. The GPU capacity is already owned and idle overnight.

Items 1 and 3 are the priority. They cost under three hours combined, and item 1 alone
changes what we are entitled to claim. Item 2 is withdrawn pending a measurement (below).

**Ongoing cost:** the overnight sample run consumes about **1.5–2 hours of GPU time per 68
photos** on the sliced configuration, unattended. A full 680-photo pass is a **13–17 hour**
job. No additional headcount.

### Item 2, elaborated — and why it is withdrawn as written

The setting is `--max-model-len`: the longest request, in tokens, the inference server will
accept. Ours runs at **65,536**.

**What it is not.** It is not a speed control. Lowering it does not make a photo process
faster, and it does not hand back memory that is otherwise in use.

**What it actually does.** The server keeps a number of requests in flight at once. Each one
is budgeted room for its worst case, so the ceiling sets the budget per request, and the GPU's
memory divided by that budget sets how many can be in flight. Cutting 65,536 to 8,192 raises
the in-flight ceiling roughly eightfold. That is the whole of the "frees capacity" claim: it
is about **how many photos run in parallel**, not how fast one runs.

**Why it cannot simply be flipped on our job.** A request that does not fit the ceiling is
refused outright. Our measured request sizes:

| request | tokens | fits 8,192? |
|---|---|---|
| mixer crop (the crop-audit job) | 5,857 worst case | yes |
| telehandler tile (the photo job) | ~5,041 prompt **+ up to 8,192 of reply** | **no** |
| whole photo, one request | ~16,400 | **no** |

The photo job asks for up to 8,192 tokens of *reply* on top of its prompt, so it needs a
ceiling above about 13,000 before it works at all. That is why the server is set to 65,536.
The setting *can* be lowered for the crop-only job, and there it is worth a measured
experiment — but it is not a free ten-minute win, and it must never be changed while a run is
in progress: the server restarts and the throughput baseline no longer holds.

So item 2 as drafted is struck. If we want the throughput, it is a measured experiment on the
crop job, not a configuration edit on this one.

---

## 6. What we are not claiming

Stated plainly, so no one is surprised later.

- **We have not benchmarked our own detector.** Access was not available during this
  review. Every accuracy comparison above is drawn from published research on similar
  hardware and similar imagery, not from a head-to-head test on our data.
- **No published study tests this exact combination.** The recommendation is built
  from adjacent evidence. It is well-supported, but it is not yet proven on our site.
- **The cost figures are calculated, not invoiced.** They follow from our measured
  processing time and an assumed GPU rate. Actual figures will vary.
- **Item 6 is an experiment, not a known improvement.** It is included because the
  code already exists and the test is cheap, not because the outcome is certain.
- **The human queue is not yet acceptable.** It routes **2.05 boxes per photo** to a
  person (bar we set: ≤ 30% of frames). That is the price of the 0% false accept, and it
  is the next constraint after the miss question.
- **The 20-photo numbers are not a site-wide rate.** They come from the 20 photos with the
  most telehandlers. The 680-photo run now under way is what produces a class-wide number.

The one point of direct validation: our measured processing time — **63–73 seconds for a
whole photo in one request, about 1.2 seconds per tile in the sliced pass we actually use** —
sits inside the range independently predicted from published throughput figures. The model
of the system behaves as expected.

---

## 7. Recommendation

Approve items 1 and 3 immediately — under three hours, no risk, and it upgrades our
quality claim from unquantified to defensible. Approve items 4 to 6 as a one-week
engineering block once item 1 confirms the baseline. Item 2 is struck (§5): it cannot be
applied to the photo job, and the throughput it promises needs a measurement on the crop job.

The alternative is to continue reporting a quality figure we cannot defend, and to
keep discovering missed equipment after the fact rather than before.

---

## Appendix: terms used

| Term | Plain meaning |
|---|---|
| **Detector** | The existing model that draws boxes around equipment. Fast and accurate. |
| **Vision-language model** | The newer AI model that can describe an image in words. Powerful, but slow and variable. |
| **Tile** | One square cut from a large photo, because a whole 85-megapixel photo cannot be processed at once. |
| **95% confidence** | The standard threshold for a quality claim. It means the stated bound would hold in 19 out of 20 repeated samples. |
| **Box** | The rectangle drawn around an object to label it. |

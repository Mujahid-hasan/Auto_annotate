?# Design — VLM Auto-Annotation Experiment, manager briefing V2

**Date:** 2026-11-16 · **Status:** structure proposed, awaiting approval
**Artifact:** `docs/presentations/2026-11-16-vlm-verification-brief-v2.html` (new file; the 2026-11-12 deck stays untouched)

---

## 1. What this document is

A long-form, paginated HTML briefing that walks **every step** of the crop-verification
experiment, in the order the steps actually happen, and reports **every result** with its
numerator, denominator and 95% Wilson interval.

**Audience:** a manager with little or no knowledge of machine learning. Every technical
term is defined the first time it appears (and again in the glossary, Appendix A1). No
jargon survives without a plain-English gloss on the same page.

**Design rules that follow from the audience:**

1. One idea per page; a page has a claim in its heading, not a topic label.
2. A diagram wherever a diagram can exist. Tables only where the numbers *are* the point.
3. Every percentage shows `numerator / denominator` and its Wilson 95% interval.
4. Anything estimated is labelled **ESTIMATE**; anything derived is labelled **DERIVED**;
   anything measured is labelled **MEASURED**.
5. No sentence claims more than the evidence supports — including in the direction that
   flatters us.
6. Plain English first, technical term second in parentheses. Never the reverse.

---

## 2. The spine

> We built a machine that audits a detector's claims, wrapped it in a framework that is
> allowed to say no, and ran it on two vehicle classes. On one class the framework held
> and gave us a usable configuration. On the other class it stopped us — and it stopped us
> at the exact moment the numbers looked best. **The framework, not the model, is what we
> are asking to adopt.**

Six acts:

| Act | Pages | Question it answers |
|---|---|---|
| 0 — Orientation | 1–3 | Why did we run this at all, and what counts as success? |
| 1 — The machine | 4–11 | What was built, on what, and how does a crop reach it? |
| 2 — The rules | 12–18 | How is it judged, and why can the numbers be believed? |
| 3 — What happened | 19–26 | What did it actually do on two real classes? |
| 4 — Integrity | 27–28 | What went wrong, and what did we do about it? |
| 5 — Worth & ask | 29–33 | What is it worth, what does it not prove, what do we need from you? |

Page count is not a target. A page exists only if it carries something the reader needs.

---

## 3. The page-by-page structure

### ACT 0 — ORIENTATION (pages 1–3)

**P1 · Title**
*Can a self-hosted vision model clear the crop queues so a human only sees the hard cases?*
Sub: Qwen3-VL-30B-A3B-Instruct-AWQ · 1,483 eligible crops · 2 vehicle classes · one bar
fixed before the first result · Phase 0 telehandler + Phase 1 concrete mixer truck.
Footer strip: prepared 16 Nov 2026 · every figure traced to a committed run record.
Diagram: three-act reading map.

**P2 · Why this experiment exists**
A detector proposes boxes on site footage; a person opens **every** crop and grades it.
That work grows linearly with footage and with every new class, while detection models
get better every quarter.
MEASURED: 1,579 crops hand-graded for two classes (419 mixer + 1,160 telehandler).
≈20 classes on the roadmap → ≈23,200 crops per annotation cycle → ≈19.3 h at a
deliberately slow 20 crops/min.
The asymmetry that decides the whole design: a wrong **rejection** costs one discarded
crop; a wrong **acceptance** puts a non-telehandler into the positive training set and
teaches the detector the wrong thing.
Diagram: footage → detector → crops → human grading (the red bottleneck bar).

**P3 · The question and the bar**
The question: can this model auto-label detection crops *safely enough* to remove or
drastically cut human grading — not "is it accurate", but "can we trust it with
production data".
The bar, written down on 2026-11-08 before any result existed:
- **False accept (FA)** ≤ 1% — a background object auto-labelled as the target.
- **False reject (FR)** ≤ 10% (owner ceiling) — a good crop thrown away.
- **Touches** ≤30% PASS · 30–50% MARGINAL · >50% FAIL — the share of crops a human still decides.
- **Confidence-separation gate** — hard stop, not a rate.
Diagram: four dials with their decision lines, in plain English.

### ACT 1 — THE MACHINE (pages 4–11)

**P4 · The shape of the solution**
The model is an **auditor of the detector's claims**, not a classifier of vehicles. It
sees the crop image and a written definition of the class — never the detector's claim
or score — and answers **good** (accept) / **bad** (discard) / **uncertain** (escalate).
Humans review only the uncertain queue. `uncertain` is a deferral, not a third answer.
Diagram: local machine ↔ GPU box; what crosses the wire; where labels are joined.

**P5 · Why we hide the detector's answer from the model**
MEASURED (early probe, 6 good + 6 bad crops): the original lenient prompt agreed with
the human on **1 of 6** bad crops; the strict prompt agreed on **6 of 6**. The lenient
prompt ended with "if it's a vehicle but the wrong class, mark it good with the correct
class" — exactly wrong for this data, because most human-`bad` crops *are* other
construction vehicles. With the lenient prompt the model called them good at **0.85
confidence** — a dangerous false-positive bias.
**Plus the "why was that allowed at all?" answer:** the original schema
(`"validity": "good", "predicted_class": "class name or null if bad"`) was built to let
the model *repair* a wrong class claim. It is wrong for this job because (1) the dataset
has no field for what a bad crop actually is, so a "corrected class" is an unverifiable
label entering the training set; (2) we grade one class at a time, so what the crop
actually is does not change the decision; (3) on this data the instruction told the model
to call nearly every bad crop good.
Diagram: two prompt endings, side by side, with the measured result under each.

**P6 · The rig it runs on**
MEASURED: 2 × NVIDIA RTX 4000 Ada (20 GiB each), GPUs **1 and 2** of 6 on one box;
GPUs 0 and 5 belong to another user and were never touched. vLLM 0.12 / PyTorch 2.9 /
CUDA 12.8. Weights: AWQ 4-bit, ≈17 GB per card. `tensor_parallel = 2` (the two cards
split one model). OpenAI-compatible API on port 9013, inside a tmux session so it
survives an SSH drop. Model load ≈105 s (measured). One command to start, one to stop.
Why self-hosted: no data leaves the site, no per-token cost, no network round-trip in
the hot path, no vendor rate limit.
Diagram: the box, the GPU allocation (including "not ours"), the request path.

**P7 · The context window — how much it can see, and why a bigger window is not a faster one**
MEASURED ladder (text-only capacity test, 2026-11-10, same model and hardware):
6,144 ✅ · 8,192 ✅ · 16,384 ✅ · 32,768 ✅ (15.4 s) · 65,536 ✅ (28.4 s) · 131,072 ✅
(75.4 s) · 262,144 �?� **never started** — vLLM refused: the KV cache needed 12.00 GiB
against 6.38 GiB available; vLLM's own estimate of the servable maximum on this box is
139,408.
Capacity is not speed: the 130,489-token proof took 75.4 s; a normal crop takes 1.25 s.
Phase 0 ran at 4,096; the mixer at 8,192.
What the headroom buys: more reference images per request, larger inputs, grouped
requests — for future designs.
Diagram: the ladder as a bar chart of window size vs proof latency, with the failure marked.

**P8 · Which crops get to be graded at all — the same recipe for every class**
Rule zero: crop identity = (image path, box index). The collision defect: 18 telehandler
boxes / 2 mixer boxes read the wrong image.
**Census for BOTH classes, side by side, with percentages:**
boxes 1,160 / 419 → collisions −18 (1.6%) / −2 (0.5%) → unjudged −10 (0.9%) / 0 →
design set −35 (3.0%) / −20 (4.8%) → contamination 0 / −31 (7.4%) →
**eligible 1,097 (94.6%) / 386 (92.1%)** → spent during the run 0 / −58 (13.8%) →
pool 1,097 / 328 → working 823 (489 img) / 246 (124 img) → sealed 274 (166 img) / 82 (47 img).
Bad-crop mix: telehandler 24.2% bad vs mixer 69.9% bad — the structural reason the two
classes behave so differently.
**The recipe, for any class:** (1) start from human labels; (2) drop path collisions
(0.5–1.6%); (3) drop unjudged; (4) drop everything seen while writing the prompt —
design set aimed at 3–5%, contamination is whatever it turns out to be; (5) split 75/25
by image.
**P9 · Two different things get spent** — mechanism 1 (design set, chosen: telehandler 35
= 5 good/30 bad, stratified across 4 groups + time; mixer 20 of 63 screened, each with a
recorded reason) and mechanism 2 (contamination, unchosen: mixer 32). Plus the provenance
of the 20-crop probe and why "95.00%" was weak evidence.
Crop identity is **(image path, positional box index)** — never the filename.
MEASURED: 9 source basenames exist under both `dump/api/…` and `inf/cv2/`, so 9 crop
paths are claimed by two boxes each; **18 boxes** are involved and one box in each pair
silently reads the other image's crop. Those 18 are excluded.
Also excluded: **35 crops spent on the design set** (5 good / 30 bad — deliberately
asymmetric, because the false-accept direction is where a missing rejection category
costs money); **10 `unjudged`** (no human decision — never scored).
1,160 → 1,097 eligible (832 good / 265 bad).
The price of the design set, stated as a trade: with 295 bad crops the best claimable
false-accept ceiling is 1.02%; with 265 it is 1.13%. Thirty crops cost **0.11 percentage
points** on a bound we cannot certify at this sample size anyway.
MEASURED on the mixer: 32 crops were already seen while writing the prompt (20 from a
20-crop probe, 12 from a 6+6 prompt comparison, overlap 0) → 386 clean files
(116 good / 270 bad). Excluding whole frames instead of single crops removes 6 sibling
near-duplicates (same truck, seconds apart) → **380** (115 / 265).
The rule in one line: **anything we looked at while writing the prompt is spent and
cannot be scored.**
Diagram: the funnel 419 → 386 → 380 with the reason beside each drop.

**P10 · The split — 75/25 by image, never by crop**
An image goes entirely to one side. The 9 colliding basenames are grouped so both copies
stay together. Seeds recorded (20261108 telehandler, 20261110 mixer); the eligible
box-id set is hashed (`9f63a620…` / `33c1f418…`) so the split can be re-derived from the
seed and proved byte-equal.
**What a sealed box is:** label-free, never sent, opened **once**, only after the dial
is fixed. Its job is to catch gross overfitting — and the report says so in advance:
**≈274 crops cannot certify 1%.**
Diagram: split diagram with images (not crops) as the unit, and a sealed box drawn shut.
**Plus the plain-language "why should anyone care" answer:** reproducibility proves the
sealed box was really sealed (re-deriving the split from the seed gave a byte-equal
246-entry mapping), makes two runs comparable (a moved number means the method moved,
not the sample), and means the claim is checkable by an auditor rather than asserted.

**P11 · How the pixels travel — and what each request actually costs**
Original bytes, base64 data URL. **Exception, stated plainly:** one crop
(`c0919`, 1,335×665 → 1,024×510) was downscaled in both Phase 0 working-set arms,
logged with both sizes; the Phase 0 sealed run and **every** mixer run sent native
bytes (`image_max_side: 0`) with **zero** downscaled crops. `c0919` is a human-good
crop the model then called "too blurry" — it cost one extra human touch and nothing
else. The old script's 1,024-px re-encode would have silently altered 18 mixer crops
(4.3%).
**MEASURED token table** (from `usage.prompt_tokens` on 1,069 requests):

| Request shape | images | instructions | +10 ref images | +19 ref images | + the crop | largest prompt |
|---|---|---|---|---|---|---|
| Telehandler A | 1 | 920 | — | — | +10 … +636 | 1,556 |
| Telehandler B | 11 | 920 | +938 | — | +10 … +636 | 2,494 |
| Mixer A (v00) | 1 | 644 | — | — | +48 … +2,102 | 2,746 |
| Mixer B (v00) | 11 | 644 | +979 | — | +48 … +2,102 | 3,725 |
| Mixer C (v00) | 20 | 644 | — | +2,599 | +48 … +2,102 | 5,345 |

Crop area → tokens: **≈ 1 token per 1,060–1,110 px²** (measured). The earlier
pixels÷784 estimate was **1.4× too high**, so the real 4,096-window margin was 838
tokens, not 86. Average cost per crop verified: **telehandler 944+109 = 1,053 tokens**,
**mixer 775+110 = 885 tokens**. Each extra image also costs a fixed **~50 tokens**
(grid alignment + boundary) beyond its pixels — ten small examples cost 938 tokens
against ~310 tokens of picture.
Dry run: 20 crops (10 largest + 10 median) × every arm — 40 requests telehandler,
48 mixer — all requests fitted. Diagram: the 4,096-token budget bar.

### ACT 2 — THE RULES (pages 12–18)

**P12 · Label hygiene — the model never sees the answer key**
Human labels never appear in a prompt, a filename, a directory name, or a server log
line. The GPU box receives pixels and a question; it never receives `annotations.json`
or `labels/`. Labels are joined **locally, after every reply already exists**.
MEASURED: 0 label tokens in 274 staged filenames + 274 manifest records (telehandler);
prompt/decision-bar/manifest hashes verified at every scoring step.
The prompt is hashed over **raw bytes** (`prompt_sha256`), so editing one word of the
definition visibly invalidates every earlier result.
Diagram: the local/server boundary diagram, with a red line labelled "labels never cross".

**P13 · What the model is actually asked**
The class card: `must_have` / `accept` / `reject` / `confusable` / `checklist`.
The response contract (JSON): `verdict`, `lean` (when uncertain), `checklist` answers,
`seen_class`, `confidence`, `reason`.
Why a checklist instead of one question: it makes the answer auditable — "no drum
visible" together with verdict `good` is a contradiction a reader can catch.
`seen_class` is the model's claim, never ground truth.
The arms: **A** = definition only · **B** = definition + 10 example images · **C** = the
Phase 1 variant. MEASURED cost per crop (baseline round): A 774.7 avg prompt tokens ·
B 1,753.7 · C 3,373.7.
Two report columns throughout: **twins-allowed** (a test crop may share an image with
the examples — matches production) and **strict** (drop any image that supplied an
example — pessimistic). The gap between them is the answer to "how much was memory?"
Diagram: an annotated anatomy of the prompt card.

**P14 · The dial — a threshold found in the data, never chosen by hand**
The model's confidence is **miscalibrated** — the old lenient prompt produced
0.85-confidence false positives — so it is measured, not trusted.
Procedure: sort working-set crops by confidence descending; at each threshold compute
cumulative false accepts, false rejects and touches; plot the whole curve; never look at
a single point.
The mechanical rule: **the dial is the minimum touch rate among thresholds that hold
FA ≤ 1%, ties broken to the lowest threshold.** It is recorded with the run and it is
**never copied to another class** — the mixer's own dial collapsed to 0.0.
The Phase 0 cliff: at t=0.85 the winning arm still had **12/201 = 5.97%** false accepts;
at t=0.9 it is **0/201**.
Diagram: the confidence curve with the dial line and the cliff annotated.

**P15 · The separation gate — the rule that lets us say no**
100% of raw false accepts must sit **strictly below** the dial. One error at or above it
and the class is refused on the spot. The dial is never re-tuned to satisfy separation —
that is the whole point of the rule.
Diagram: a number line, the dial as a vertical rule, error dots on either side.

**P16 · The loop, end to end — nine gates, two rounds, one freeze** *(new page, from the user's roadmap question)*
The full roadmap as a flowchart, because the whole experiment is one fixed pipeline with
human gates:
`01-design-screening` → `02-definition` (the most important judgment) → `03-server-go`
→ `03b-discovery-go` → `03c-discovery-decision` (proceed / amend) → `04-round-1` →
`05-round-2` → `06-sealed-go` (only if a config carries forward) → `07-verdict`.
The orchestrator runs the mechanical stages and **pauses**; nothing advances until a human
answers, and every answer is recorded verbatim.
Three corrections to the "human reviews until the definition is strong enough" framing:
(1) the **definition precedes the reference images** — gate 02 approves the definition,
then the examples are locked into it and hashed with it; (2) it is **not emails** — a
numbered contact sheet plus a text file, and the human's written reasons become the next
card's wording *verbatim*; (3) there is **no "until shared understanding"** — the cap is
**2 rounds**, then the run freezes and the class is refused; any further round is a *new
experiment decision*, and the frozen card is immutable (any edit is FATAL).
The separation of powers to state on the page: **the human never decides whether the model
passed** — the gates do that mechanically. The human may change the definition and may
decide to spend another round. Nothing else.
Diagram: the gate flowchart with the two round loops and the freeze at the end.

**P17 · The hash-chained card — how a card version proves what changed**
The orchestrator runs mechanical stages and **pauses at each human gate**. Nothing
advances until a human answers, and every answer is recorded **verbatim** — never
paraphrased. The gates in order: `01-design-screening` → `02-definition` →
`03-server-go` → `03b-discovery-go` → `03c-discovery-decision` → `04-round-1` →
`05-round-2` → `06-sealed-go` → `07-verdict`.
The grader's own explanation becomes the next card's wording. Every card version is
**hash-chained** (v00 → v01 → v02; each record holds the previous record's sha256), and
the round cap is 2 — reaching it writes a freeze. There is no round 3.
Diagram: the card chain with the three sha256 values per version.

**P18 · How every number is produced**
The four metrics, defined exactly (FA = auto-accepted bad ÷ all bad; FR = auto-rejected
good ÷ all good; touches = (flagged + FA) ÷ all crops; coverage = 1 − flag rate).
The trivial baselines are published as rows: always-good, always-bad, always-uncertain —
a model that answers "uncertain" to everything must not be able to win by abstaining.
Every rate carries a **Wilson 95% interval** (the interval a 95%-confidence reading of
the number would span), and every number is re-derived independently from the raw JSONL
without calling the scorer: **10/10 spot-checks PASS**, plus **43 unit tests** on the
scoring code.
Diagram: the definition table + the spot-check output panel.

### ACT 3 — WHAT HAPPENED (pages 19–26)

**P19 · Phase 0 census — telehandler**
1,160 boxes → 63 excluded (18 collisions + 35 design-set + 10 unjudged) → **1,097
eligible** (832 good / 265 bad) → **823 working** (489 images) / **274 sealed**
(166 images).
Runs: discovery 823/823 (arm A) · measurement 1,646/1,646 (both arms) · sealed 274/274.
**0 retries, 0 failed pairs, 0 invalid JSON replies** in all three.
Diagram: the census waterfall.

**P20 · Phase 0 at the dial — the cliff**
Arm B (definition + 10 examples) at the mechanical dial **t=0.9**, working set:
FA **0/201 = 0.00% [0.00, 1.88]** · touches **389/823 = 47.27% [43.88, 50.68]** ·
FR **68/622 = 10.93% [8.72, 13.63]**.
Arm A (definition only) at the same 1% line: touches **564/823 = 68.53%** → FAIL.
**The 10 examples bought 21.3 points of touch rate** for ~938 prompt tokens per crop
(944.3 → 1,882.3).
Verdict **MARGINAL (provisional)** — because touches 47.27% is above the 30% PASS line,
not because anything went wrong. The cost of that safety: **10.93% of good crops are
discarded** to hold false accepts at zero. That price is the number a manager should
look at.
Diagram: the curve with both arms.

**P21 · Phase 0 failure mode — the misidentification cluster**
MEASURED: **15 of 15** raw false accepts in arm B self-report `telehandler` — the model
**invents the target class** on non-target partial or blurry crops (likely boom lifts
and crane carriers, which are already on the definition's confusable list). Arm A: 3 of
3. The owner visually reviewed the 17 human-`bad` crops behind the cluster: **none is
a telehandler.**
Every one of the 17 sits at confidence **≤ 0.85** (12 of the 15 FAs at exactly 0.85),
so the 0.9 dial defers every single one. The sealed set shows the same shape: **8 of 8**
raw FAs are telehandler self-reports (7 at 0.85, 1 at 0.7).
No definition amendment was needed — and none is permitted once the box is open.
Diagram: a confidence histogram of the error population, with the dial line at 0.9.

**P22 · Phase 0 sealed box — opened once**
274 crops, opened 2026-11-08T16:58:04Z at the same dial with an unchanged prompt hash
(`adfbc102…`):
FA **0/64 = 0.00% [0.00, 5.66]** · touches **120/274 = 43.80% [38.05, 49.72]** ·
FR **19/210 = 9.05% [5.87, 13.70]**.
Touches **3.47 points below** the working set → no downgrade rule triggered → the
verdict stands.
And the honest limit, printed on the same page: the Wilson ceiling on 0/64 is **5.66%**.
The sealed box did its job (no gross overfitting); it could not certify 1%, and it was
never asked to.
Diagram: working vs sealed, side by side, with the interval bars.

**P23 · Phase 1 census — concrete mixer truck**
419 boxes → 33 excluded (31 contaminated + 2 collisions, overlapping) → **386 eligible**
(116 good / 270 bad) → **minus 58 already spent** by the baseline and round runs →
**328 pool** → **246 working** (124 images) / **82 held back** (47 images).
The mixer's split is not a clean 75/25 of 386 because 58 crops were consumed by the
first measurement round. **Diagram:** the waterfall, with the "spent" step highlighted.

**P24 · The correction loop — 9 → 4 → 1**
Three measurements, three cards, each hash-chained and each written from the grader's
own explanation:
- **v00 baseline** — 9 raw false accepts, all self-reporting the target class.
- **v01** (owner: *"concrete pump trucks do not have a tilted cylinder like a drum …
  the chassis is empty when the arm is extended and full when it is folded"*) — **4**.
- **v02** (owner: *"it is vertical not tilted … no truck attached … this is manhole
  rings"*) — **1**.
MEASURED arm token cost per crop, baseline round: A 774.7 · B 1,753.7 · C 3,373.7.
The C-arm rule: arm C carries the template only if it is ≥5 points better on touches
than arm B at their own dials — it was not, in any round.
Diagram: the round ladder v00 → v01 → v02 with the raw-FA count falling.

**P25 · Phase 1 — the refusal**
The final selection was **arm A at the mechanically derived dial 0.0**, and it passed
**every rate bar**: touches **3/246 = 1.22% [0.42, 3.52]** PASS · FA **1/161 = 0.62%
[0.11, 3.43]** PASS · FR **1/85 = 1.18% [0.21, 6.37]** PASS.
It is **REFUSED** anyway. Why: the mechanical dial (minimum touches subject to FA ≤ 1%)
**collapsed to 0.0** because the raw false-accept rate was already ≤ 1% at threshold 0 —
and that put the one surviving false accept, **c0127 @ 0.85** (a concrete pump truck with
a visible stabilizer leg and no drum), *above* the dial.
**We had a passing configuration and did not take it.** A dial of 0.9 would have deferred
that crop and still passed every bar (FA 0/161 = 0.00%, touches 48/246 = 19.51% PASS) —
and plan §7 forbids re-tuning the dial to satisfy separation ("no silent tuning").
Verdict: **REFUSED at the round cap.** No carry-forward record exists. The card is
frozen; there is no round 3.
Diagram: the dial line with the single error dot above it, and the alternative dial shown
as a dashed line we declined to move.

**P26 · Phase 1 sealed box — opened once, as a diagnostic, and refused a second time**
The owner authorised opening the sealed 82 **once, as a diagnostic and not a
certification**, deliberately overriding plan §7 in writing: *"the owner authorizes
opening the sealed 82 ONCE as a DIAGNOSTIC, not a certification … The verdict stays
REFUSED; the sealed number is informational."*
MEASURED, arm A @ dial 0.0, twins-allowed: FA **1/57 = 1.75% [0.31, 9.29]** · touches
**2/82 = 2.44% [0.67, 8.46]** · FR **1/25 = 4.00% [0.71, 19.54]** · coverage 81/82.
**The verdict did not move.** The sealed point estimate (1.75%) is above the 1% line;
neither downgrade rule triggered; the recorded classification is PASS (provisional,
informational), derived from the working set.
Then the system was asked to open it again, and refused:
`FATAL: the sealed box opens once and never again: box_opened.json and sealed_scores.json
both exist; re-open REFUSED (zero sends)` — and `sealed.jsonl` was **byte-identical**
before and after (84,081 bytes, sha256 `5ed0f2b5…`).
Diagram: the console panel, verbatim, and the hash.

**P27 · The combined result**
MEASURED, carried column, both classes:
| | Crops scored | Touch rate | Crops a human judges | Human hour | GPU one request | GPU hour concurrent | Time saved |
|---|---|---|---|---|---|---|---|
| Telehandler (working + sealed) | 1,097 | 46.4% | 509 | 19.1 | 1.25 | 5.2 | 14.0 |
| Mixer truck (working only; sealed diagnostic excluded) | 246 | 1.2% | 3 | 0.4 | 1.25 | 5.2 | 32.7 |
| **Total** | **1,343** | **38.1%** | **512** | | | | |
One wrongly-accepted crop out of 426 bad crops — and it is the crop our own gate caught.
**It is not in production.**
Diagram: the two rows as stacked bars (cleared vs human vs wrong).

### ACT 4 — INTEGRITY (pages 27–28)

**P28 · Three incidents, and what they cost**
- **A — orphaned server.** The owner's PC restarted mid-run at 423/738 pairs. The local
  wrapper died; the kernel released the OS lock; the remote GPU box **kept running** and
  its cleanup never ran. Recovery: `run_safety.ServerControl.stop_and_verify` over a
  **single SSH connection** (never polling port 22 — it has a per-connection limiter).
  GPUs proven at 4 MiB each; port 9013 refused.
- **B — NULL crash-tail.** The restart left an unterminated NTFS zero-filled partial row.
  The first resume appended after the corrupt tail with no separating newline, merging
  the partial row with the first new row into **one invalid 1,962-byte line**. Recovery
  was **data-only, no code change**: back up the original outside the repo, atomically
  drop exactly the one corrupt segment (temp + fsync + `os.replace`), preserving all 737
  valid rows byte-for-byte, then re-send the single missing pair. **No rate and no reply
  was hand-edited.**
- **C — 138 duplicate sends.** Two runner instances overlapped; the log was deduplicated
  keeping the earliest reply per crop, and 138 redundant rows were quarantined. 14 of
  138 double-sent crops got differing replies (temperature 0.1 is not fully
  deterministic); exactly **one** decision differed at the dial, in the safe direction,
  with no false accept either way.
Diagram: the incident timeline with the three recovery mechanisms.

**P29 · The audit trail**
Every response carries a prompt hash, a manifest hash and a card hash. Labels are joined
locally and the join is hash-verified. The scored numbers are re-derived independently
from the raw JSONL without the scorer (**10/10 PASS**). The scoring code carries
**43 unit tests**. The GPU release is proven on completion, on failure and on Ctrl-C.
The sealed box has a create-once marker and a refusal path that was tested live.
Diagram: the hash-chain picture plus the spot-check panel.

### ACT 5 — WORTH, LIMITS, ASK (pages 29–33)

**P30 · Speed and capacity**
MEASURED: **4,134 calls** for the programme through the freeze (823 discovery + 823
measurement + 274 sealed for telehandler; 246 discovery + 492 + 738 + 738 for the
mixer), plus **82** for the sealed diagnostic. Mean latency **1.24–1.44 s/crop**; the
worst single request was 43.9 s (the post-start warm-up). **≈1.5 h of GPU time** for the
whole programme (DERIVED: calls × per-run mean latency). One class (≈1,160 crops) ≈
25 min; all ≈20 classes ≈ **8.4 h**. Parallel workers would multiply throughput by an
estimated 3–4× — not yet used. **0 malformed replies in 4,216 calls.**
Diagram: the scale table + a stacked bar of machine time vs human time.

**P31 · What this does not prove**
- **1% is not certified.** Best claim: 0 in 265 bad crops; the 95% ceiling is 1.88%.
  The mixer's sealed point estimate (1.75%) is *above* the 1% line.
- **Two classes, one site, one scene.** Nothing transfers without its own definition,
  its own dial and its own run. No pooling, ever, in any reported number.
- **The mixer's sealed quarter was a diagnostic, not a certification.**
- **Replies are not perfectly repeatable** (temperature 0.1; 14 of 138 double-sends
  differed, 1 changed a decision).
- **This does not make the detector better.** It cleans up what the detector already
  produced; recall is untouched. **No model was trained** — this is prompting and
  thresholds.
- **The telehandler FR ceiling was exceeded** on the working set: 10.93% vs a 10%
  ceiling (sealed 9.05%).
Diagram: a limits table, each row with the evidence for the limit.

**P32 · What it is worth — and the one number you must supply**
The workload is measured; the money is not ours to invent. One cycle, **≈20 classes ×
≈1,160 crops = ≈23,200 crops**:
| | Today | Conservative (telehandler pattern) | Optimistic (mixer pattern — hypothetical) |
|---|---|---|---|
| Crops a human judges | 23,200 (100%) | 10,765 (46.4%) | 283 (1.2%) |
| Human hours @ 20 crops/min | ≈19.3 h | ≈9.0 h | ≈0.2 h |
| **Hours returned per cycle** | — | **≈10.4 h** | **≈19.1 h** |
| Machine time, 2 GPUs | — | ≈8.4 h | ≈8.4 h |
The optimistic column is a **hypothetical**: it is the mixer's own measured touch rate
(1.22%), and the mixer configuration was **REFUSED**. It shows the shape a class would
have if it ever passed the gate — it is not a number we can promise.
Then the pluggable rate as a **live control in the page**: the reader sets their own cost
per annotation hour — and, if their roadmap differs from ours, their own class count —
and the page recalculates. At the defaults (20 classes, $25 / $50 / $100 per annotation
hour): conservative ≈ **$260 / $520 / $1,040** per cycle; optimistic ≈ **$478 / $955 /
$1,910**.
Why we quote no single number: we have no verified internal cost per annotation hour;
the saving depends on whether the freed hours are reabsorbed into more footage (cash
saving smaller, coverage gain real either way); and the spread between our two classes
is **≈38×**, so any single figure now would be false precision.
Diagram: the table + the interactive rate control.

**P33 · The decisions we need**
1. **The open safety question.** Candidate (a): raise the mixer dial to 0.9 — defers the
   failure, FA 0/161, human load 19.5%, still PASS — but that is the re-tuning we
   refused to do silently, so it needs explicit approval. Candidate (b): a second-opinion
   rule above 0.8 confidence — structural, generalises better, costs extra calls.
   *Recommend (b), validated by (a).*
2. **A third class, deliberately a visually hard one**, measured before any ≈20-class
   rollout. The 1.2% vs 46.4% spread between our two classes is the reason.
3. **Adoption posture.** Run Phase 0 as a triage gate on distinct-silhouette classes
   (52.7% of crops cleared, zero false accepts at the working dial); hold the mixer at
   100% human review; do not ship a configuration whose separation gate failed.
   *Status: decision 2 of the 2026-11-12 list (open the mixer's sealed 82) is closed —
   it was run as a diagnostic on 2026-11-12.*
Diagram: three decision cards with recommendation and status.

**P34 · The whole experiment, in one paragraph**
A single closing paragraph that a reader can forward without the rest of the document.
Diagram: none — this page is prose.

### APPENDIX (A1–A4)

- **A1 · Glossary** — every term defined once, in plain English: crop, detection,
  annotation, false accept, false reject, touches, coverage, dial, arm, sealed box,
  working set, twins-allowed vs strict, Wilson interval, KV cache, tensor parallel,
  AWQ, vLLM, temperature, prompt hash, card, gate, election, freeze, uncertain.
- **A2 · Evidence index & how to reproduce** — where every number on every page comes
  from (file path), and the five commands that regenerate the headline figures.
- **A3 · Full curve tables** — the complete dial sweeps: Phase 0 (36 rows), Phase 1
  baseline (34), round 1 (36), round 2 (38), every row with numerator, denominator, rate
  and Wilson 95%, and the decision axes.
- **A4 · The exclusion ledger & hash chain** — every excluded crop and why; every card
  version and every sha256 (prompt, manifest, card, freeze, sealed artifacts).

---

## 4. Corrections this deck makes to the current materials

| Where | Current text | Correct text | Source |
|---|---|---|---|
| `presentation.md` P5 | "auto-accepted 201 labels … sealed … [0.0%, 1.8%]" | that is the **working** set's FA; the sealed set is **0/64, [0.00, 5.66]** | phase0 `REPORT.md` §1 |
| `presentation.md` P5 | "Final Verdict: PROVISIONAL PASS" | **MARGINAL (provisional)** | phase0 `REPORT.md` §1 |
| `presentation.md` P5 | FR "< 10% · Within Spec" | working **10.93%** — above the 10% ceiling; sealed 9.05% | phase0 `REPORT.md` §5, §7 |
| `presentation.md` P6 | "Auto-Pass Rate 1.22% · FAIL" | 1.22% is the **touch** rate; auto-accepted was **98.78%**, and touches 1.22% **PASSES** the bar | mixer `REPORT.md` §1 |
| `presentation.md` P6 | "This level of throughput provides zero business value" | the refusal came from the **separation gate**, not from throughput | mixer `REPORT.md` §1 |
| `presentation.md` P8 | "Overall Verdict: PROCEED" | neither class met the PASS bar; Phase 1 is **REFUSED** with no carry-forward | both reports |
| brief §2 / `presentation.md` P2 | mixer's sealed box "never read until final verification" | it was opened **once as a diagnostic** on 2026-11-12 under a written owner override; the verdict stayed REFUSED | `box_opened.json`, `sealed_scores.json` |
| mixer `REPORT.md` §10 | "The sealed 25% is unread … ticket 14 did not run" | ticket 14b ran; the report predates it | `box_opened.json` |
| brief §5 / `presentation.md` P7 | "sub-second inference" | mean latency **1.24–1.44 s/crop** | run records |
| `presentation.md` P8 | "≈470 human-hours saved per 100,000 crops" | unsourced — replaced by the measured workload table and the pluggable rate | — |

## 5. Build order (page by page, with your review between)

1. P1–P3 (orientation) → review
2. P4–P11 (the machine) → review
3. P12–P18 (the rules) → review
4. P18–P28 (results) → review
5. P27–P28 (integrity) → review
6. P29–P34 + appendix → review

Each build step adds the pages to the existing HTML shell (typography, page frame, print
CSS, table styles, diagram styles) and stops for review before the next act.





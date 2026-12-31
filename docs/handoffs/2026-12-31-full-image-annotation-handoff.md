# Handoff — Full-Image (Whole-Frame) Auto-Annotation

**Date:** 2026-12-31 · **Branch:** `feat/whole-frame-auto-annotation`
**For:** the next person/agent picking this up. Read this file first, then
`reports/experiments/improvement-plan.md`, then §7 below.

## 0. Answer in one paragraph

The sealed whole-frame experiment is finished and the result is **no deployment**:
no arm passed every gating bar. The best sealed run (A4+merge) scored micro-F1
**0.735 against a bar of 0.82** (source: `reports/experiments/DECISION-A4-merge.md`;
matching rule: greedy one-to-one per class at IoU ≥ 0.5 against the sealed gold).
The main losses are **objects the detector stage never produced** (142 missed gold
boxes out of 386, source: same run's `results.json` via `improvement-plan.md`),
not objects the verifier wrongly deleted. The next work is already decided and
ordered in `reports/experiments/improvement-plan.md` (items P0–P6, §5 below).
**Do not tune prompts or thresholds before P0/P1 are done.**

Owner reporting rules apply to every number in this file and in any report you
write: name the source artifact and the matching rule, give a denominator and a
bar, keep "kept/dropped" (a decision) separate from "matched/unmatched" (correctness),
and write **"not recorded"** when an artifact does not contain a field. Full text:
`CLAUDE.md` → "Reporting rules".

---

## 1. The whole process, start to finish (simple version)

There are two jobs in this repo. Do not mix their numbers.

- **Job 1 — Audit (crop verification):** a detector already drew a box; the VLM
  grades that one crop `good` / `bad` / `uncertain`. It draws no boxes.
- **Job 2 — Annotate (this handoff):** nobody has drawn anything. The system must
  find every instance of a class in a full frame and draw the boxes itself.

### Step 1 — Write the class definition first (before any model run)

For each class, a human-approved written definition says what the object is and
what it is not. It lives in `configs/classes.yaml` (machine-readable) and
`docs/verification/<class>-definition.md` (human-readable), and it is hash-locked
with every run so a later edit visibly invalidates earlier results.

Each definition has five parts: **must_have** (the defining feature), **accept**
(what still counts), **reject** (what does not), **confusable** (the look-alikes),
and a **checklist** of feature questions. Two examples already approved:

- **Telehandler:** one long telescopic boom pivoted low at the rear of a wheeled
  chassis. The decisive question is what is at the tip: **forks = telehandler,
  railed platform for people = boom lift (reject), hook = crane (reject)**.
  Also the *boom rule*: a boom/arm counts only when attached to a visible vehicle
  with a chassis — a pole or a bare arm crossing the frame is not a machine.
- **Concrete mixer truck:** a large rotating mixing drum on the truck chassis.
  A concrete **pump** truck (boom + pipeline, no drum) is the main look-alike and
  must be rejected.

Rule: the agent drafts the definition, the **owner approves it**, then it is frozen.

### Step 2 — Build a frame-complete gold set (the answer key)

A human draws a box on **every** instance of every class in the frame — not only
the boxes a detector already found. Only then can "recall" (did we miss one?) be
measured. Anything not in such a set is *unknown*, never a negative.

Current benchmark (`reports/annotation/gold_set/`, hash-locked in
`benchmark.lock.json`): 30 frames, 568 human boxes total; split by seed
`20261209` into 10 pilot + 20 sealed frames. The sealed 20 frames contain
**386 gold boxes** with `status == "good"` and `drawn == true` (source:
`gold_references.json`, counted in `reports/experiments/improvement-plan.md`):
person 356, telehandler 18, mixer 12. Classes: `person`, `telehandler`, `mixer`
(the dataset name is `concrete_mixer_truck`; the experiment calls it `mixer`).

The gold files and labels **never leave the local machine** and are never shown
to any model. Frames may go only to our own on-prem box (see §7).

### Step 3 — Send the plain full frame in

Input is one complete construction-site frame (often a very wide panorama,
e.g. 15224×5583 px). No detector output, no human labels, no confidence scores
are included — those anchor the model into agreeing. Output must always be boxes
in **full-frame coordinates**, whatever happens inside.

### Step 4 — Cut the frame into tiles (SAHI-style slicing)

The frame is cut into overlapping tiles (current sealed config: tile 640 px,
overlap 0.25; VLM experiments used 1024 px at 2× upscale, overlap 0.2 — parameters
are per-config, measured, not universal). Each tile is processed at native
resolution, then tile boxes are mapped back to frame coordinates.

Why: a vision model compresses the picture to roughly 32×32 px per visual token.
Whole-frame downscaling crushes small objects below the point where they can be
seen at all. Measured on 20 telehandler frames (47 human-good boxes, median box
74 px; source: `docs/handoffs/HANDOFF-ANNOTATION.md` §3.2):

| Way of sending the frame | Boxes found (of 47) | Boxes proposed/frame |
|---|---|---|
| Whole frame, downscaled | **0 / 47 = 0%** | 4.3 |
| Tiles 2048 px native | 26 / 47 = 55.3% | 5.8 |
| Tiles 1024 px at 2× upscale | 38 / 47 = 80.9% | 17.4 |

When upscaling is needed, use **NEAREST** resampling: it invents no pixels.
LANCZOS/BICUBIC scored worse (80.9% / 87.2% vs 91.5% for NEAREST on the same
test, same source §3.3) because invented softness reads as structure.

### Step 5 — Propose boxes on each tile (two engines; the sealed experiment used the second)

- **Engine 1 — VLM proposes (arm A0, `scripts/annotation/propose.py`):** the VLM
  reads each tile plus the class definition and returns boxes with a claimed class.
- **Engine 2 — Detector proposes (arms A1–A5, the sealed experiment):** a YOLO
  detector ensemble (YOLOv8/YOLO11/YOLO26/RT-DETR family, served on port 8092)
  runs on each tile. Today the client keeps only 3 of its 12 raw classes
  (person, telehandler, mixer) — this is a known defect, see P4 in §5.

Both engines only *propose*. A proposal is a claim, not a label.

### Step 6 — Clean up duplicates (NMS, then merge)

Overlapping tiles see the same object twice, so duplicate boxes are removed
(NMS per class, IoU 0.5), and the sealed best arm adds a **containment merge**
(a box contained inside another is absorbed). Merge parentage was not recorded
in the sealed runs — see P5.

### Step 7 — Verify each candidate box (the VLM as judge, carefully)

Each surviving box is cropped out of the frame — **padded crop (+50% to +150%
context), not a tight crop** — and the VLM is asked *feature questions about what
it can see* ("is the chassis visible?", "what is at the tip of the arm?"),
never "is this a telehandler?". The **pipeline computes the class from the
answers** with a written rule; the model never has to affirm the class name.
This matters: forced-choice naming on telehandler gave a 56–69% false-accept rate,
while the feature-question rule gave **0/23 = 0.0%** on the adjudicated test set
(source: `HANDOFF-ANNOTATION.md` §5.11). Disagreement or uncertainty goes to a
human queue; it is never silently accepted.

### Step 8 — Look for what was missed (find-all auditor, arm A4)

SAM3 concept search ("find every telehandler in this region") proposes additional
boxes the detector missed. In the sealed run it added 33 boxes from 4,087
candidates (source: `improvement-plan.md` P6). Per-candidate records were not
saved — see P6.

### Step 9 — Score once, against the gold set, with one rule

One scorer (`scripts/annotation/score_arm.py`), one matching rule everywhere:
a final box matches a gold box only if same class, **IoU ≥ 0.5**, greedy
one-to-one. Report per class: TP/FP/FN, precision, recall, F1, plus micro-F1,
box tightness, and cost (wall s/frame). Pre-registered bars (plan §5.2):
B1 recall ≥ 0.85 person/mixer and ≥ 0.90 telehandler; B2 precision ≥ 0.80;
B3 micro-F1 ≥ 0.82; B5 mean IoU ≥ 0.65 and ≥ 90% of matched boxes with area ratio
in [0.7, 1.4]. **All gating bars must pass or there is no deployment.**

### Step 10 — Human decides the leftovers; only then labels exist

Boxes that are uncertain, or that sit on objects no human ever looked at
("category C"), go to a human (adjudication). Only adjudicated boxes may enter a
dataset or train a detector. If a future arm passes every bar on the sealed set,
its boxes can be exported (YOLO format) for detector training — that field use
has **not** started.

### The arms tried (A0–A5)

| Arm | Pipeline | Question it answered |
|---|---|---|
| A0 | VLM-only, tiled | Control: what the VLM alone gives (not run sealed; no adapter) |
| A1 | Detector-only | Is a closed-set detector enough? |
| A2 | A1 + SAM3 tighten | Does SAM3 improve box tightness? |
| A3 | A1 + VLM verify | Does verification add precision without killing recall? |
| A4 | A3 + SAM3 find-all | Does the auditor recover misses? (**best pilot; sealed: no deployment**) |
| A5 | A4 + tracking between keyframes | Does propagation cut cost? (not sealed) |

---

## 2. Review: why the experiments performed poorly

Two different experiments failed in two different ways. Keep them separate.

### 2a. The first VLM experiment (20 telehandler frames) — failed at naming, not finding

Headline facts (47 human-good boxes; source: `HANDOFF-ANNOTATION.md` §3, §5.8):

1. **Whole-frame input scored 0/47.** Small objects (median 74 px) shrink to
   2–4 visual tokens after downscaling; the model literally cannot see them.
   The mixer class looked fine whole-frame only because its median box gives
   ~6 tokens. *A config valid on one class silently scores zero on the next.*
2. **Detection was fine; naming was not.** The model boxed 47/47 objects but
   called only 40/47 "telehandler". Earlier reports called this "missed recall" —
   it was a naming error. **Always report detection and naming separately.**
3. **Forced-choice naming parrots the definition back.** False accepts repeated
   the discriminator sentence verbatim; on telehandler the false-accept rate was
   56.4% (2048 tiles) to 68.9% (1024@2×). Asking for a class name re-asks the
   exact question the proposer already failed.
4. **Tight verification crops hide the deciding feature.** Production crops are
   tight (crop/box ratio 1.00 on all 1,160 telehandler crops). Without context
   the tip of the boom is cut off — and the tip is what separates a telehandler
   (forks) from a boom lift (railed platform). Padded crops fixed most of this.
5. **Boxes were systematically too tight** (model area ÷ human area p50 = 0.92).
   The prompt rule "report the whole machine" did not help; a measured +3%
   per-side expansion did (p50 → 1.03). A tight box is a bad *training* label,
   not just an ugly picture.
6. **The reference was not frame-complete.** Humans had graded existing crops,
   never scanned frames for unboxed objects. Objects nobody looked at were
   counted against the model; the owner had to adjudicate them by eye (35 boxes:
   12 real telehandlers, 23 something else).
7. **Silent failures looked like "no objects".** A prose reply ("no machines
   visible") was parsed as an error and routed to humans (17.6% of tiles in v1);
   worse, when the server died during the 680-frame run, 652/680 frames were
   first written as complete-but-empty rows. Fixed: fail closed, assert
   `sum(tile_status) == n_slices` per frame, save raw replies.

What fixed 2a (measured, `HANDOFF-ANNOTATION.md` §5.11): sharper owner-approved
discriminators + feature questions with a computed tip rule + padded crops +
+3% expansion → false accept **0/23 = 0.0%** (bar B2 ≤ 2%), detection 47/47,
detector-miss recovery 34/39 = 87.2% (bar ≥ 80%). Still red: human queue
2.05 boxes/frame (bar B5 in that thread). The 680-frame scale run's last recorded
state is **307 rows on disk** in `reports/annotation/telehandler/raw_propose_full.jsonl`
(gitignored), last modified 2026-11-18; whether it is still running is
**not recorded** in any doc — check the file/server before claiming either way.

### 2b. The sealed detector-led experiment (A4+merge, 20 sealed frames, 386 gold)

Stage counts (source: `reports/experiments/improvement-plan.md`, from that run's
`predictions.jsonl`): 500 detector boxes → 305 after NMS → 282 after verify →
315 after find-all (+33) → **278 final** = 244 matched (TP) + 34 unmatched (FP);
142 gold boxes unmatched (FN). Micro-F1 **0.735** (95% CI [0.617, 0.829]) vs bar
0.82. Per class (same source):

| Class | Gold (denominator) | TP | FP | FN | Recall vs bar |
|---|---|---|---|---|---|
| person | 356 | 224 | 25 | 132 | 0.629 vs ≥ 0.85 |
| telehandler | 18 | 9 | 3 | 9 | 0.500 vs ≥ 0.90 |
| mixer | 12 | 11 | 6 | 1 | 0.917 recall, but precision 0.647 vs ≥ 0.80 |
| **Total** | **386** | **244** | **34** | **142** | micro-F1 0.735 vs ≥ 0.82 |

Why it fell short, in order of loss:

1. **Most misses happen before verification.** 142 FN are detector-side;
   verify dropped only 7 correct boxes covering 6 gold objects
   (16 of its 23 drops were correct removals). Tuning the verifier cannot fix
   objects that were never proposed.
2. **Small and medium persons are missed.** Of 132 person FN: 65 small gold
   (126 total, 61 matched), 66 medium (215 total, 149 matched), 1 large
   (15 total, 14 matched). Large objects are essentially solved; tile scale is
   the suspect — to be *measured* (P3), not assumed.
3. **Half the telehandlers are missing (9/18), and we cannot yet say if a box
   existed under a wrong label**, because the client keeps only 3 of the
   detector's 12 raw classes and sealed artifacts record 0/500 raw classes.
   A telehandler predicted as "excavator" is currently thrown away.
4. **Containment merge was chosen from pilot data** and can absorb a person
   into a vehicle box or keep machine parts as separate boxes; absorbed-box
   parentage is not recorded (37/37 absorbed boxes have no parent link).
5. **Find-all adds boxes late with no per-candidate trail** (0/4,087 candidates
   carry a concept/crop record), so its 33 additions cannot be judged TP vs FP
   per box from sealed artifacts.
6. **The sealed runs did not record the fields needed to prove any of the above
   per box**: box ids 0/278 final boxes, pre-NMS boxes 0/500, `crop_px` 0/305
   verify rows, votes 0, cache hits 0. Stage totals are known; per-box reasons
   are **not recorded** and must not be reconstructed by guessing.
7. **Box tightness also missed its bar**: 0.857 in [0.7, 1.4] vs ≥ 0.900 required
   (mean IoU 0.802 itself passes ≥ 0.65).

Pilot numbers were optimistic by construction: A4+merge was selected *because*
it removed 16 FPs on pilot data (pilot micro-F1 0.816, source: ADR 0005), and
A4 proceeded to sealed data despite missing the pilot stop rule (ADR 0005,
owner decision). Sealed results are the honest estimate.

---

## 3. Golden rules (owner/project rules — do not break these)

1. **Definition before model.** No run without an owner-approved, hash-locked
   class definition (must_have / accept / reject / confusable / checklist).
2. **Labels never travel.** Gold files, labels and verdicts never leave the local
   machine and are never shown to a model. Frames/tiles may go only to our own
   on-prem box (`192.168.55.23`). No detector claim/confidence in the prompt.
3. **Frame-complete gold, or recall is meaningless.** "Not in the reference" has
   three meanings: human-good (positive), human-bad (negative), nobody looked
   (unknown — adjudicate, never count against the model).
4. **Tile at native resolution for small objects; NEAREST when upscaling.**
   Measure every config on at least two classes — mixer-passing can be
   telehandler-zero.
5. **Ask for features, compute the verdict outside the model.** Never accept a
   bare "is it X?" verdict. Two views (tight + padded); agreement accepts,
   disagreement goes to a human.
6. **Padded crop over tight crop; zoom adds pixels, not information.**
7. **Boom rule:** an arm/boom is a machine only attached to a visible vehicle.
8. **Report the whole machine.** If a prompt rule fails, use a *measured*
   calibration (e.g. +3% expansion), never a guessed constant.
9. **Fail closed.** A failed, truncated or prose reply is never "zero objects".
   Assert per-frame tile accounting; save raw replies.
10. **Detection ≠ naming. Kept/dropped ≠ matched/unmatched.** Separate columns,
    always.
11. **Every number:** source artifact + matching rule (greedy 1-to-1, IoU ≥ 0.5,
    per class) + denominator + bar. "Not recorded" means stop, not guess.
12. **Pre-register bars and stop rules; freeze configs; sealed = single-shot.**
    Pilot-informed changes are labelled optimistic; re-runs need a
    `deviations.md` entry with evidence.
13. **Pin verify before tuning anything** (cache + votes, P0/P1). Never tune on
    non-deterministic noise.
14. **GPU/SSH discipline:** GPUs 0 and 5 belong to miraz — never touch them.
    Use `scripts/launch_gpu.ps1` / `release_gpu.ps1`. At most one SSH connection
    per operation, never poll (port 22 rate-limits). Details: `CLAUDE.md`.
15. **Site-context rules** (people in groups → search the vicinity; machinery on
    the ground, upper floor ⇒ only forklift/scissor-lift expected; pump truck
    docked at a mixer's rear; exclude sky-only tiles; identify the work area
    before tiling): full registry with statuses and proof methods in
    `docs/verification/site-and-context-rules.md` (S1–S15). Context rules
    prioritise/search/route — never auto-delete or invent boxes until measured
    on gold. Rescue/promotion is struck (S12).

---

## 4. What is done, what is not

Done: crop-verification (audit) design and Phases 0 measurements; VLM tiling
experiments incl. the 20-frame telehandler v4 result (B2 green there); 30-frame
frame-complete gold set with benchmark lock; arm runner A1–A5 stages, scorer,
decision rule; sealed A4 and A4+merge runs with `DECISION.md` /
`DECISION-A4-merge.md` (both: **no deployment**); experiment dashboard (port 8123)
extended with experiment pages.

Not done / not recorded: A0 sealed (no adapter); A5 sealed; telehandler
680-frame scale-run completion (307/680 rows on disk at last write, §2a);
adjudication of the 127 promoted ("rescue") boxes on never-looked-at objects
(category C) — note promotion itself was **struck by the owner on 2026-12-05**
(`docs/verification/site-and-context-rules.md` S12; "44/47" must not be quoted);
any field/deployment use; per-box ledger fields (P0).

## 5. Future plan — in this order (owner-chosen, `improvement-plan.md` P0–P6)

1. **P0 — Ledger + pin verify first.** Record box ids, `parent_ids`, pre-NMS
   boxes, `classes_raw`, `crop_px`/crop hash, find-all candidates, verify votes
   and an answer cache. Prove with an A/A run (same inputs twice → identical
   kept/dropped sets). *No later gain can be proved until this exists.*
2. **P1 — Verify fixes.** Drop only on a unanimous "no" (3/3 votes); never drop a
   person on `human_feature_visible = no` alone. Keep telehandler drops.
3. **P2+P4 — Keep all 12 raw detector classes** as candidates and let the VLM
   relabel from the crop. First prove, per missed gold telehandler (9/9), whether
   a wrongly-labelled box already existed. No new ensemble members (owner decision).
4. **P3 — Person misses.** Measure, per missed small gold person (65/126), whether
   any detect box overlaps it at tile 640/overlap 0.25. Adopt multi-scale tiling
   only if the measured recovery justifies the cost.
5. **P5 — Class-aware merge.** No containment merge for people; union part-boxes,
   then SAM3-tighten; record `parent_ids` for every absorbed box.
6. **P6 — Find-all last, per region.** Region-wise SAM3 find-all after verify and
   merge are pinned, with a per-candidate ledger (concept, crop, disposition).
7. **Parked until the test gate passes:** field modes (incremental labelling of
   partially-labelled images; brand-new images with no reference), front-end-loader
   economics, person-class scale-up, 21-class taxonomy, A5 tracking, smaller-VLM
   arm. Candidate model shelf (score by sealed result, never by name):
   `idea.txt` (DETR variants, open-vocab detectors, SAM family, DINO/CLIP naming,
   trackers) and `DEEP_RESEARCH_auto-annotation-methods.md`.

## 6. How to resume (commands and services)

Services (all on `192.168.55.23`; discovery contract: `docs/experiments/services.md`):

| Service | Port | Role |
|---|---|---|
| Detector (ours, YOLO11l `combined_v5`) | 8092 | `detect` stage; returns 12 raw classes, client keeps 3 today |
| SAM3 (ours, `/home/muja/sam3-ours`) | 8091 | tighten + find-all |
| SAM3 dashboard (miraz's) | 8090 | read-only history/reference — do not edit/stop |
| VLM Qwen3-VL-30B-A3B-AWQ (`qwen3-vl-verification`) | 9013 | verify / A0; start/stop only via `scripts/launch_gpu.ps1` / `release_gpu.ps1` |
| Experiment dashboard (this machine) | 8123 | run/record views |

Typical loop: verify benchmark lock → run one arm on pilot → score → compare
against bars → only then sealed, single-shot, hash predictions before scoring.

```powershell
python scripts/annotation/verify_benchmark.py
python scripts/annotation/run_arm.py --arm configs/experiments/a4_find_all_merge.json --split pilot
python scripts/annotation/score_arm.py --run reports/experiments/<run_id>
python -m pytest tests/ -q
```

## 7. Read in this order

1. This file. 2. `reports/experiments/improvement-plan.md` (P0–P6 detail).
3. `reports/experiments/DECISION-A4-merge.md` + `DECISION.md` (sealed outcome).
4. `docs/handoffs/HANDOFF-ANNOTATION.md` (VLM thread; §5.11 v4 result, §5.12 scale run).
5. `docs/superpowers/plans/2026-12-09-whole-frame-auto-annotation-experiment.md` (protocol, bars, gates).
6. `CONTEXT.md` (vocabulary: proposal, claim, candidate, feature question, tip rule, rescue, frame-complete).
7. `configs/classes.yaml` + `docs/verification/telehandler-definition.md` (definitions).
8. `docs/adr/0005-whole-frame-experiment-g2-sealed-matrix.md` (why A4 went sealed),
   `docs/experiments/services.md` (service contracts), `docs/REMOTE_SERVERS.md` (machines, SSH budget).

## 8. What this commit does and does not contain

Contains: this handoff, updated `docs/STATUS.md`, `README.md` and
`.planning/.continue-here.md` pointers, owner reporting rules in `CLAUDE.md`,
`DEEP_RESEARCH_auto-annotation-methods.md`, `idea.txt`,
`reports/experiments/improvement-plan.md` + `phase0-dashboard-verification.md`,
the two untracked superpowers plans (classifier yes/no, GPU telemetry HTTP agent),
and already-tracked file modifications. Excluded on purpose: `Datasets/` (never in
git), `ssh.json` and any credential files, raw run output
(`reports/**/raw*.jsonl`, `inspect/`), untracked run directories and figure dumps
under `reports/`, dashboard runtime state, and the local-only Qwen3.6 pilot folder
under `docs/verification/qwen36-pilot/` (separate thread; push separately if wanted).
A follow-up commit the same day adds the owner site/context rules registry
(`docs/verification/site-and-context-rules.md`), the rescue correction in
`CONTEXT.md`, and the sealed-experiment managerial report
(`reports/experiments/make_managerial_report.py` + `.html`) — still only
full-image-annotation workflow files, no local-LLM/Qwen material.
A fresh clone therefore cannot byte-reproduce every historical number — the scored
artifacts cited above (`results.json`, `predictions.jsonl`, gold set) are the record.

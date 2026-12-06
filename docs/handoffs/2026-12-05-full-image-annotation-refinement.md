# Handoff — full-image annotation discussion (2026-12-05)

**How to use this file:** open it at the start of the new chat. It is a plain-language
record of where the discussion stands. It is **not** an instruction to build or run
anything. No pipeline code, config, GPU job or answer sheet was changed in this session.

---

## 1. The user's goal

Refine the approach **before any implementation**. The user's only input is a full-size
construction-site photo. This session was about understanding and improving the
VLM-only path, not about running it.

The user twice corrected the assistant for using internal shorthand (B1/B2/B5,
"rescue pass", "box geometry") without translating it. Use plain language and define
any necessary term once before using it.

## 2. The flow as we now describe it — only what the user's photo passes through

1. One full-size photo arrives (about 85 megapixels).
2. It is cut into roughly 40 overlapping squares ("tiles"). A whole photo on its own
   scored 0 of 47 machines, so slicing is necessary, not an optimisation.
3. The vision-language model reads each tile and lists the machines it sees, with a
   name for each. It sees no detector boxes and no human boxes.
4. Duplicate boxes from overlapping tiles are merged.
5. Every box is grown by 3% on each side. This was measured: the boxes were about 8%
   too small, uniformly; words in the prompt did not fix it.
6. A second check looks at a padded crop and answers observable questions (is there a
   vehicle body, is the arm attached to it, what is at the tip). Our code decides the
   name from those answers. The model never has to say the target class name.
7. A box is accepted, or sent to a person. If a human reference exists, accepted boxes
   are compared against it; detection (a box on the object) and naming (the right
   name) are reported separately.

**No detector is involved in this flow.**

## 3. Things that are NOT part of the flow — do not reintroduce them unasked

- **The production detector ensemble** (YOLOv8-L, YOLOv11-L, YOLOv26-L, RT-DETR-L,
  then filtering, 11-class classification, conflict resolution, combining) is a
  different system described in `CONTEXT.md`. It was never run in this session. An old
  project note proposes comparing it with the VLM; the user did not ask for that, and
  the assistant has dropped the comparison from this discussion. Treat it as a
  separate, future, owner-approved experiment only.
- **537 machine-proposed / 623 hand-drawn boxes** are historical counts read from
  dataset files on disk. They are not inputs to the user's photo.
- **47/47, 42/47, 0/23, 34/39 and similar figures** come from a test recorded earlier
  on 20 photos, not from any image given in this chat.
- In this session the assistant only read files and counted rows. No image inference,
  no GPU, no detector, no pipeline command was run.

## 4. The measured picture, with its caveats

From the recorded 20-photo test (the 20 photos with the most telehandlers — good for a
class test, bad for a site-wide rate):

- 47 human-drawn telehandler boxes. The AI put a box on **47 of 47**.
- It **named** 42 of 47 correctly. The other 5 were found but called skid steer, wheel
  loader, mobile crane or "other".
- On 23 objects already known to be wrong, it wrongly accepted **0**. This is a score
  on a curated set used while shaping the rule — **not** the precision of everything
  the system accepts.
- Of 39 machines the older detector missed, the AI found **34**.
- About **2 boxes per photo** go to a person. Our own rule talks about "share of
  photos needing a person" (limit 30%), so the rule and the reported number are not
  the same measure — that mismatch is itself an open measurement problem.
- At a generous crop, the tip was "not visible" on **3 of 41 real machines** and on
  **7 of the 23 wrong objects** — so that answer cannot distinguish them.

The "pass marks" the team calls B1–B6 are just six limits: machines recovered (at
least 80%), wrong objects wrongly accepted (at most 2%), real machines lost by the
second check (at most 2%), candidate boxes per photo (at most 6), work sent to a
person (at most 30% of photos), and a whole-photo regression guard (zero recall means
the configuration is broken). Do not use the letters without explaining the question.

## 5. The decisive correction from the owner

The assistant showed six of 40 boxes that the second stage had promoted to
"telehandler". The owner inspected them and said **essentially none were telehandlers
— only one partial telehandler was present**.

Checked against the kit metadata, the first stage had called those 40 boxes:

| First name given | Count |
|---|---|
| skid steer | 19 |
| excavator | 15 |
| boom lift | 5 |
| forklift | 1 |

Zero were called telehandler. The second stage overrode all 40. The owner's visual
verdict is the first real human judgement on that set and it outweighs the earlier
framing.

**Consequences already accepted in the conversation:**

- The promotion step (called "rescue" in the docs) is almost entirely wrong.
- The figure "44 of 47 named correctly" depended on that promotion and is **struck**.
  Do not quote it again.
- The honest result is the path **without** promotion: 50 accepted boxes, all checked
  and real on the 20 test photos, 42 of 47 named correctly.
- The earlier zero wrong accepts did not catch this because it was measured on a
  known-wrong set the rule was shaped against; the promoted boxes were unseen.

The kit's answer sheet `answers.csv` is still empty. The assistant offered to record
the owner's 40 verdicts in it; the owner has not yet said yes. **Do not write them
without permission.**

## 6. Open decisions for the new chat — pick one, do not implement yet

1. **The promotion step (the question on the table).** Remove it entirely — losing the
   few real telehandlers the first stage misnamed — or restrict it to boxes the first
   stage called `other`, the one case where a naming mistake is plausible. The user
   has not answered this yet.
2. **Tip visibility.** The owner said the tip is not always visible and suggested the
   check be optional. A fallback rule could be: tip decides when visible; when not
   visible, fall back to the other observations and send to a person if still unclear.
   This can be scored on the AI replies already saved, with no GPU run. The owner has
   not confirmed this is what they meant.
3. **Recording the 40 verdicts** in `answers.csv`, if the owner asks.
4. Parked, not worked: the 30-photo gold set (13 done at last save), the written
   three-class design, the workbench draft, and the detector comparison.

## 7. Ground rules carried forward

- Plain language first. No unexplained codes, no new systems introduced into the
  image flow, no claims presented as measured when they were only proposed.
- No code changes, no GPU runs, no config edits, no commits until the owner says so.
- Say a box on an object and the right name for it are two different results.
- Say a number measured on a curated known set is not the error rate of everything
  accepted.

## 8. Artifacts

- `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` — design
  and the six pass marks (§6.1).
- `reports/annotation/telehandler/RESULTS-v4.md` — the 20-photo measurements.
- `reports/annotation/telehandler/inspect/adjudicate_v4/` — 40 PNGs, `key.json`,
  `answers.csv` (empty), contact sheets.
- `configs/discriminators_telehandler.yaml` — owner-approved wording and rules;
  `scripts/annotation/sweep_rules.py` — the rule variants, including `tip_only`.
- `HANDOFF-ANNOTATION.md` and `.planning/.continue-here.md` — older thread state.
  Treat them as history: the 680-photo proposal file has 307 rows with a last write
  of 18 November 2026, and no second-stage output file exists.

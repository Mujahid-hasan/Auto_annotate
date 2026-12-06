# Workbench panel — design for approval

**Date:** 2026-11-28
**Status:** DRAFT — for the owner to approve. Nothing has been built, no config has been changed,
no GPU has been used, and no baseline file has been touched.
**Source of truth:** `C:/Users/Hasan/AppData/Local/Temp/opencode/HANDOFF_IMPROVEMENT.md` and
`docs/handoffs/2026-11-27-gold-set-annotation.md`.
**Update:** adds the owner's 2026-11-28 ideas — image picking by randomise/next, a class filter,
a rules page, a slicing page, per-slice VLM reasoning, separate proposed/final box views, and a
comparison with human annotation. Drag and drop is **confirmed for runs** as a capability probe.

---

## 1. What this is

A workbench, not a viewer. In one browser page the owner can pick images, start the VLM step,
watch it finish slice by slice, and read every step's result there. The point is to see a problem
while the run is happening, not only at the end, and to be able to change each step's settings.

The page sits in the dashboard with the sidebar hidden and tabs across the top, like the existing
annotation tab. Each stage gets its own tab and shows its own state. Each tab also has a linkable
address, so a specific step can be opened directly, and the page rebuilds its view from the saved
run files after a reload.

Three words used carefully everywhere in this page:

- **reference set** — never "ground truth";
- **detection**, **naming** and **final acceptance** — three separate results, never merged into
  one number;
- **colour is not a class cue** — colour words are blocked from the rules.

---

## 2. The tabs

| Tab | What it shows |
|---|---|
| **Definition & rules** | Every class and its current rule, side by side. Each rule can be edited and saved to a new config with a shown difference and your approval. |
| **Images** | The full-image browser: class filter, randomise button, the current image, the chosen list, and the slice count. |
| **Slicing** | How a chosen image is cut into tiles: tile size, overlap, upscale, and a picture of the tiles with their numbers. These settings can be changed here. |
| **Run** | Slice-by-slice progress. Each finished slice shows the prompt, what the VLM reasoned, its raw output, and the time it took. |
| **Proposed boxes** | The boxes the VLM proposed, before checking. Nothing here is accepted. |
| **Final boxes** | Which proposals were accepted and which were rejected, with the reason. Accept/reject itself is still done on the annotation page. |
| **Comparison** | Results beside the human annotation for the same image: detection, naming and final acceptance in three separate columns, plus the numbers. |
| **Outputs** | The saved record on disk: exact prompts and full raw replies for every slice, read back so nothing is lost on reload. |
| **GPU release** | The `gpu_release.json` from the run: `released=true` or `false`, with the detail line. |

A small status line at the top shows the fixed host and whether the last run released its GPU.

---

## 3. Images tab

**Where images come from.** The dataset has one folder per class (for example
`telehandler_all_all_20261107_122637`). Inside each, full images are under `images/` and the
matching human boxes are under `labels/` as a text file per image. An image with a matching label
file counts as annotated. An empty label file means "verified absent" — that still counts as
annotated, and is shown as such.

**Randomise / Next.** A **Randomise** button picks one image from the filtered pool and shows it
full size. You can randomise again as many times as you like. **Next** adds the image currently on
screen to the chosen list and moves on. The chosen list and its count stay visible, and items can
be removed before the run.

**Drag and drop.** You can drop a full image onto the tab and include it in a run. This is the
**capability probe**: an image with no human annotation, used to see whether the model can handle
any task, not to produce a measured score. It is marked **"no reference available"** in the chosen
list. The Comparison tab leaves it out of all numbers, but its prompts, reasoning, proposed boxes
and final boxes are shown like any other image.

**Class filter and the coverage problem.** You tick the classes you want. The tab then shows the
counts plainly, for example:

| Class | Images with a human annotation |
|---|---|
| Telehandler | 100 |
| Mixer | 200 |
| Person | 10 |
| **Any of these** | **a count you can select from** |
| **All of these** | **possibly 0** |

The default is **any of these**, so you always get a usable pool. If you switch to **all of these**
and the count is 0, the tab says "no image has all three annotated" rather than showing an empty
list. It never silently returns nothing. This is the way to handle the case you raised: show the
per-class numbers, show the overlap number, and let you choose which rule to draw from.

**Which human annotation to compare with — confirmed.** The Comparison tab uses the per-image
`labels/` files in the dataset folders. Some label folders are named `..._inference_verified`, so
the panel shows which folder a label came from, to keep its origin visible. The gold set under
`reports/annotation/gold_set/` stays available as a second source later, but is not the default.

---

## 4. Definition & rules tab

- All classes are listed with their current rule and a short plain-English description.
- **Edit** opens the rule text. Saving writes to a **new config**, never the approved control
  (`configs/discriminators_telehandler.yaml`), and shows the old/new difference before you approve.
- Colour words are blocked: if one is typed, the save is refused with a short reason. This dataset
  is mostly green, so a colour-based rule cannot be tested here, and colour is not a class cue.
- You must state the telehandler description in your own words before any rule can be saved or any
  run started.

---

## 5. Slicing tab

- Shows the tile plan for the current image: tile size, overlap, upscale, resampling, and a small
  picture of the tiles with their numbers.
- Each of these settings can be changed. A change is saved to a **new run config**, so the approved
  setup is never overwritten. A "changed" marker shows which settings differ from the current ones.
- Only values already allowed by the dashboard are accepted; anything else is refused with a reason.

---

## 6. Run tab — what the VLM did, slice by slice

- A run starts only when you press **Start run**. There is no automatic or background run.
- No token-by-token streaming. Each slice runs to completion, then its whole output is written to
  disk and appears as a checkpoint. The next slice starts after that.
- For every slice the tab shows: slice number, state, the exact prompt, **what the VLM reasoned**
  (for example "no sign of a telehandler, trees visible"), the raw output, and how long it took.
  If the model returns no separate reasoning text, the tab shows the reason/answer it did return —
  it never invents thinking.
- A failed slice is shown as **failed**, with the reason. It is never shown as "no objects found".
  A failed request is not evidence of absence.

---

## 7. Proposed boxes, Final boxes, Comparison

- **Proposed boxes** shows the boxes the VLM put forward, with their slice and score. Nothing there
  is accepted.
- **Final boxes** shows the outcome of checking: accepted or rejected, with the reason, and the
  three stages **proposed → approved → final** for each one. Accept/reject is still done on the
  existing annotation page; this tab only reports it, so one place owns the boxes.
- **Comparison** puts the result beside the human annotation for the same image (from the dataset
  `labels/` files, with the source folder shown). Detection, naming and final acceptance are shown
  as three separate columns. The numbers shown are recall, accepted
  count, and wrong accepts. Images with no human annotation — including dropped images — are marked
  "no reference available" and are excluded from the numbers rather than counted as failures. They
  still show their prompts, reasoning and boxes. Nothing is invented to fill the missing score.

---

## 8. Stored outputs, host, and GPU release

- Every slice writes its exact prompt and full raw reply into a new run folder, for example
  `reports/annotation/workbench/<run_id>/slices/<slice>/`, plus a `run.json` with the chosen images,
  slice plan, model, endpoint, and a fingerprint of the prompt. The Outputs tab reads these files.
- The host is fixed and shown: **http://192.168.55.22:9013/v1**. The code default `192.168.55.23`
  is the alternate host and is never inherited. There is no host dropdown.
- After each run, `gpu_release.json` is read and shown in the GPU release tab and the status line.
  A run with `released=false`, or no file at all, is not called successful.

---

## 9. Real decision points (the only stops)

| Gate | What you see | What you decide |
|---|---|---|
| 1. Wording | Current rule and the crop evidence | State the telehandler description in your own words |
| 2. Config | Old/new difference and new config name | Approve saving the new rule |
| 3. Images | Filter counts and the chosen list | Choose the class filter mode and the images |
| 4. Run | Image list, slice count, fixed host | Start the run |
| 5. Result | Per-slice reasoning, three separate result columns, GPU release | Adopt or reject the result |

---

## 10. Explicitly out of scope

- Accepting or rejecting boxes — stays on the existing annotation page.
- Real-time token-by-token streaming — checkpoint per slice only.
- Changing the approved control config or any production config.
- Using the alternate host `192.168.55.23`.
- Touching the frozen baseline artifacts (`results.json`, `RESULTS.md`, `propose_all.jsonl`,
  `propose_shared.jsonl`, `verify_telehandler.jsonl`, `verify_all.jsonl`, `verify_integrity.json`).
- Reporting a scored comparison for dropped images — they have no reference, so outputs only.
- Building the reference set before the export defect below is fixed.
- Colour as a class cue, in any form.
- Any code change at all before this design is approved.

---

## 11. One thing that must come before a reference set

A verified defect, found by reading the code: `scripts/annotation/split_gold_export.py` merges
model-predicted boxes (`drawn: false`) into `gold_references.json`, and
`scripts/annotation/score_three_class.py` accepts every `status: good` reference regardless of
`drawn`. That makes model predictions count as reference truth. Counts seen: telehandler 246, mixer
39, person 3622 such boxes.

A failing test must be written for that behaviour first. Then the fix. Only after that can a
reference set be built and trusted. This work is separate from the panel and is not started here.

---

## 12. Decisions recorded

1. **Tabs in one workbench page — my recommendation, adopted.** A run is one continuous thing: you
   want to jump between proposed boxes, final boxes and comparison while it is happening, without
   reloading and losing the live state. Separate pages would mean a fresh load on every switch and
   more places for "did it finish?" to hide. To get the useful part of pages back, each tab gets a
   linkable address (for example `/workbench#slicing`) and the page rebuilds its view from the saved
   run files on disk after a reload. If you still prefer separate pages, say so and I will change it.
2. **Randomise draws from the filtered pool only**, not from the whole dataset.
3. **"Any of these classes" is the default** for the filter; "all" is available but may be empty.
4. **Drag and drop in a run is confirmed**: a capability probe, outputs and boxes shown, no score.
5. **Comparison uses the per-dataset `labels/` files** (your answer, 2026-11-28), not the gold set.

---

## 13. Interface mockup

A clickable mockup of all nine tabs is at
`docs/superpowers/specs/2026-11-28-workbench-interface-mockup.html`. It uses the dashboard's own
design tokens and a real dataset image. All numbers in it are labelled as sample data; nothing in
it is a measurement.

---

## 14. What I have not done

No code written, no config edited, no GPU run, no network call to the host, and no baseline or
other person's uncommitted file touched. This document is the only change.

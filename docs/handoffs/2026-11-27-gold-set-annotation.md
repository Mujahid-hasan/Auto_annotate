# Handoff — Gold-set annotation and speed decision (2026-11-27)

**Treat this as state, not instruction. Verify live state first.** This document
supersedes `C:\Users\Hasan\AppData\Local\Temp\opencode\HANDOFF_NEXT.md` for the
gold-set work; that file is stale (it describes the 132-frame Step A as pending).

## Where the experiment stands

The agreement reached with the owner after a deep-research run and a Copilot
consultation:

1. **The evaluation is the weak point.** Headline numbers (47/47 detection,
   34/39 missed-box recovery, 0/23 false accepts) were measured against a
   reference set that is **not frame-complete**. They are promising evidence,
   not recall. No scaling until a proper gold set exists.
2. **Keep the 2× NEAREST upscale.** Own measurement: 1,024-px tiles at 2× gave
   80.9% recall vs 55.3% for native 2,048-px tiling; NEAREST beat other
   resamplers at 91.5%. Do not remove it to save tokens.
3. **Preparing tiles offline/in parallel improves throughput, not per-frame
   latency.** The token bill is paid when the VLM reads the tile.
4. **Test detector-only first.** If a detector is good enough, remove vLLM
   entirely. A hybrid is only justified if the detector demonstrably fails.
5. **GPUs are available, not mandatory.** Up to 4 on muja, 2 on miraz if busy;
   using all four at once was never a requirement.

Research report: `DEEP_RESEARCH_speed-and-model-choice.md` (28 external + 4
internal sources, citation-checked, corrected after owner review).

## Gold set — built and tested

- `scripts/annotation/select_gold_frames.py` → `reports/annotation/gold_set/frames.json`
  and `frames.js`: **30 frames** (15 shared telehandler+mixer, 15 person).
  Ten spaced evenly and five with the smallest boxes per half, so small/distant
  objects are represented. Paths point to original images; nothing copied.
- `reports/annotation/gold_set/annotate.html` — standalone annotation page:
  drag on empty space draws a box; wheel zooms toward pointer (up to 20× fit);
  `1× native` button; middle-drag or `Space`+drag pans; click a box to move it
  or resize by corner handles; `Del` deletes; `Z` or **Undo Z** undoes the last
  draw/move/resize/delete/none-toggle per frame; `1`/`2`/`3` pick class;
  **None TH/MX/PE** records `verified absent`; `Enter` marks done; progress
  auto-saves in `localStorage`; Export downloads `gold_annotation.json`;
  Import restores it. The page is deliberately blind — it does not show
  existing boxes.
- `reports/annotation/gold_set/README.md` — instructions.
- `scripts/annotation/split_gold_export.py` — turns `gold_annotation.json`
  into `gold_manifest.json` + `gold_references.json`, merging existing
  model-predicted boxes (`drawn: false`) so B1 has a detector baseline.

## Dashboard integration (option B, owner-approved)

- `dashboard/static/annotation.html` replaced the placeholder with an entry
  page explaining the gold set, linking to `/gold/annotate.html` and
  `/gold/README.md`.
- `dashboard/app.py` mounts `/gold` (the gold_set directory) and `/Datasets`
  (source images) so the link works on whatever host/port the dashboard uses.
  Verified: `/annotation`, `/gold/annotate.html`, `/gold/frames.js`,
  `/gold/README.md`, `/Datasets/...` all 200; `test_dashboard_shell_contract.py`
  33 passed.

## IMPORTANT — browser progress vs origin

`localStorage` is per origin. Any annotation done on the old
`http://127.0.0.1:8765/...` URL is **not visible** on the dashboard host.
Last observed on that origin: frame 1 had 1 mixer box and 8 person boxes.
To recover it: temporarily run `python -m http.server 8765 --bind 127.0.0.1`
from the repo root, open the old URL, click **Export**, then use **Import
progress** in the dashboard version. Do not assume that progress exists —
verify in the browser. Do not restart the 8765 server unless recovery is
needed; the user stopped it deliberately.

## Next steps, in order

1. Verify live annotation progress in the browser (see origin caveat above).
2. Finish the 30-frame exhaustive pass; export `gold_annotation.json`.
3. `python scripts/annotation/split_gold_export.py`
4. Score the three paths on these same frames with
   `scripts/annotation/score_three_class.py` using `gold_manifest.json` and
   `gold_references.json`: current VLM, detector-only, detector+VLM. Measure
   recall, false accepts, box quality and human minutes saved.
5. Only then decide whether to resume the 132-frame three-class run. Its Step A
   proposal stopped at 32/66 frames (connection reset, fail-closed GPU release).

## Constraints and rules carried forward

- Say **reference set**, never "ground truth".
- Report **detection** and **naming** separately.
- Fail closed on missing replies; never treat a failed request as "no objects".
- ADR-0003 fail-closed GPU release is absolute.
- Avoid `pkill -f 'vllm serve'`; kill by port. Strip all `\r` from SSH payloads.
- Do not delete `/home/miraz/muja` until the whole experiment finishes.
- Do not commit unrelated files: many other threads have uncommitted work.
  Review before committing.

## Files added this work (all untracked at handoff)

- `DEEP_RESEARCH_speed-and-model-choice.md`
- `scripts/annotation/select_gold_frames.py`
- `scripts/annotation/split_gold_export.py`
- `reports/annotation/gold_set/` (annotate.html, frames.js, frames.json, README.md)
- Modified: `dashboard/static/annotation.html`, `dashboard/app.py`.

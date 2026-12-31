# Improvement plan

All correctness numbers below use one matching rule. A final box and a gold box match only if they are the same class, their overlap score (IoU) is at least 0.5, and matching is greedy and one-to-one per class. "Matched" means a final box is paired with a distinct gold box. An unmatched final box is a false positive (FP). An unmatched gold box is a missed gold box (FN). Gold means boxes with `status == "good"` and `drawn == true` in `reports/annotation/gold_set/gold_references.json`. That file gives 386 gold boxes over 20 frames, as counted in `reports/experiments/phase0-dashboard-verification.md` item check introduction. Kept or dropped is a decision. Matched or unmatched is correctness. They are reported separately, never as one thing.

## Current status

- Whole-frame annotation result: sealed A4+merge run on 20 full frames, 386 gold. Source: `20261213T024950Z__A4__sealed__merge/predictions.jsonl` and `results.json`; gold source is named above.
- Stage chain: 500 detector boxes out, then 305 after NMS (removes overlapping duplicates), 282 after verify, plus 33 from find-all to 315, then 278 after merge, and fuse changed 0. Source: summed per-frame `stages` maps in that run's `predictions.jsonl`, re-checked for this plan.
- Final boxes: 278 = 244 matched (TP) + 34 unmatched (FP). Micro-F1 is 0.735. Source: that run's `results.json` (`micro`, `iou_threshold = 0.5`).
- Person: 224 TP, 25 FP, 132 FN, out of 356 gold. Source: that run's `results.json` `per_class.person`.
- Telehandler: 9 TP, 3 FP, 9 FN, out of 18 gold. Source: that run's `results.json` `per_class.telehandler`.
- Mixer: 11 TP, 6 FP, 1 FN, out of 12 gold. Source: that run's `results.json` `per_class.mixer`.
- Outcome: no deployment. Source: `reports/experiments/DECISION-A4-merge.md`.
- Verify is the only stage that loses real objects: 7 correct boxes dropped, covering 6 gold objects (source: `verify_boxes.jsonl` plus the sealed page tables cited in the Phase 0 verification, item 8). Detector-side misses are the bigger loss: 142 FN in total (source: `results.json` `micro.fn`). Today we cannot prove per box why, because the sealed runs did not record the needed fields (P0 below).

## P0. We cannot prove per box why from the sealed whole-frame run

### 1. Problem

The sealed runs did not record box ids, parent ids, pre-NMS boxes, `crop_px`, or `classes_raw`. They did not record per-candidate find-all records or verify votes or a verify answer cache. These counts are 0 out of their totals: 0/278 final boxes carry a recorded id, 0/500 pre-NMS boxes are recorded, 0/305 verify rows carry `crop_px`, 0/500 detector boxes carry a raw class, and 0/4087 find-all candidates carry a concept or crop record. Sources: `predictions.jsonl`, `verify_boxes.jsonl`, and `services/detector.py` as checked in items 2, 4, 5, 6 and 7 of the Phase 0 verification report. So from the sealed whole-frame run we can report stage totals, but we cannot prove per box why a box was kept, dropped, merged, or missed.

### 2. Alternatives

Rebuild the pipeline recording from scratch. Extend the existing writers and stage records. Do nothing and keep guessing from final boxes only.

### 3. What the owner first suggested

Build the Phase 0 ledger first, and pin verify first, before any tuning. The ledger is the per-box record described in the Problem above.

### 4. What was chosen

Decisions 3 and 4. Pin verify before tuning: an A/A run (same inputs run twice), an answer cache, and drop only on a unanimous "no" from 3 votes. Add a box ledger with box ids, `parent_ids`, pre-NMS boxes, find-all candidates, `crop_px`, and `classes_raw`. Extend the existing `record.py` and stage writers. The pilot runner `scripts/annotation/run_single.py` already has these record shapes (source: Phase 0 verification items 4, 5, 8 and the gap list).

### 5. How it will improve

Expected, to be proved: every later claim becomes measurable per box instead of guessed from totals. Expected, to be proved: the A/A verify run gives identical answers by construction, because the cache returns the same recorded answer for the same crop and question.

### 6. How we will prove it

Needs first: the ledger fields from decision 4, and the pinned verify from decision 3 (`crop_px` or crop hash, question identity, votes, cache). Proof artifact: a fresh run on the same 20 frames whose ledger shows each field present. The counts move from 0/N to N/N for each field, with N named per field (278 final boxes, 500 pre-NMS boxes, 305 verify inputs, 4087 find-all candidates, using the same denominators as the Problem above). No later problem in this plan is judged until this exists.

## P1. Verify deletes real objects

### 1. Problem

Verify dropped 23 boxes out of 305 inputs (source: `predictions.jsonl` `stages.verify` in the merge run, and 305 rows in `verify_boxes.jsonl`). Of the 23 drops, 16 were wrong-object removals, which is correct cleaning, and 7 were correct boxes covering 6 gold objects, which is real loss (source: sealed page verify and detect tables cited in Phase 0 verification item 8; "correct" here means the dropped box matched a gold box under the matching rule at the top). The "1 duplicate" inside the 7 is aggregate arithmetic only (7 boxes minus 6 gold objects). It is not recorded per box, so no single dropped box is flagged as "the duplicate" in any artifact. Person drops happen today when the answer to `human_feature_visible` is "no": all 16 dropped person boxes in `verify_boxes.jsonl` carry `human_feature_visible: false` in their recorded reply, and no rule stops a person being dropped on that answer alone (source: `verify_boxes.jsonl` replies; Phase 0 verification item 9).

### 2. Alternatives

Tune prompts or thresholds now. Drop the verify stage entirely. Pin verify first, then tune it later.

### 3. What the owner first suggested

Pin verify before tuning.

### 4. What was chosen

Decisions 2 and 3. Never drop a person on a visibility "no". Keep telehandler drops. Run verify pinned: an A/A run, an answer cache, and drop only on a unanimous "no" from 3 votes (k=3).

### 5. How it will improve

Expected, to be proved: the loss of 6 gold objects shrinks, because one "no" can no longer delete a box on its own. Expected, to be proved: person boxes stop being dropped for visibility only, while telehandler cleaning stays in place.

### 6. How we will prove it

Needs first (Phase 0): `crop_px` or crop hash per verify row, the question text or its hash, the 3 votes per asked box, and the answer cache. At the moment votes recorded are 0 and cache hits possible are 0 (source: Phase 0 verification item 9). Proof artifact: the same 305 verify inputs re-run twice give identical kept and dropped sets (the A/A check). The ledger then shows cache hit count, votes per dropped box (must be 3/3 "no"), and zero person drops whose only reason is visibility. Correctness is then re-measured on the same 20 frames with the matching rule at the top, kept as a separate column from the kept/dropped decision.

## P2. Telehandler missed completely

### 1. Problem

Telehandler has 9 FN out of 18 gold, so half the gold telehandlers have no matched final box (source: `results.json` `per_class.telehandler`, total 18, TP 9, FN 9). This is detector-side, not verify-killed: only 2 gold telehandlers were discarded by verify (source: sealed page detect table "gold discarded", telehandler 2, cited in Phase 0 verification item 8). Whether a telehandler box already exists under a wrong raw label is not recorded today: 0/500 detector boxes carry a raw class (source: Phase 0 verification item 7).

### 2. Alternatives

Bigger tiles. Two tile sizes. Send `imgsz` (the detector input size) to the detector service; the service accepts it, but the client never sends it. Add YOLOv8. Use an instruction-based model. Add RT-DETR to the ensemble (the historical example below). Keep all 12 raw classes as candidates and let the vision-language model (VLM, the image-reading model) relabel them.

### 3. What the owner first suggested

Historical example: use DETR with the current detector as an ensemble, to catch big or unknown classes while preserving people detection. RT-DETR is already in the current 4-model ensemble today, yet telehandler is still missed 9 out of 18 (source: `results.json` `per_class.telehandler`). The owner also noted that our client keeps only 3 of 12 raw classes (see P4).

### 4. What was chosen

Decision 1: do not add ensemble members. Decision 6: keep all 12 raw classes as candidates and let the VLM relabel them. First prove, with `classes_raw` in the ledger, whether telehandler boxes already exist under a wrong raw label, before changing tiling or detectors.

### 5. How it will improve

Expected, to be proved: if the boxes exist under wrong labels, they stop being thrown away, and the VLM can name them telehandler. Expected, to be proved: if truly no box exists for a missed gold telehandler, that is now proven per gold object instead of guessed.

### 6. How we will prove it

Needs first (Phase 0): pre-NMS boxes with box ids, `classes_raw` per box (raw class name and score), tile index per box, and `crop_px` for the relabel step. Proof artifact: for each of the 9 FN gold telehandlers, the ledger either shows a detect-stage raw box overlapping it (with `class_raw` and score) or confirms none exists. Denominator is 9/9 FN gold telehandlers accounted for (source for the 9: `results.json` `per_class.telehandler.fn`). Telehandler TP and FN are then re-measured on the same 20 frames with the matching rule at the top.

## P3. Person missed most

### 1. Problem

Person has 132 FN out of 356 gold, the largest FN count of any class (source: `results.json` `per_class.person`, TP 224, FP 25, FN 132). By gold size bucket: small gold 126 in total with 61 matched, so 65 missed; medium gold 215 with 149 matched, so 66 missed; large gold 15 with 14 matched, so 1 missed (source: that run's `results.json` `per_class.person.size_bucket_recall`, re-checked for this plan; 65 + 66 + 1 = 132, which ties to the FN count). "Matched" here means matched under the matching rule at the top.

### 2. Alternatives

Bigger tiles. Two passes: small tiles plus big tiles. Larger `imgsz`. Add detector ensemble members. Keep raw classes as candidates (P4).

### 3. What the owner first suggested

Multi-scale tiling (more than one tile size), but only after measuring how many missed small gold objects it would recover.

### 4. What was chosen

Decision 5: measure first. Use the ledger to count which missed gold objects have any overlapping detect box at the current tile setting (tile 640, overlap 0.25, source: `configs/experiments/a4_find_all_merge.json`). Then add multi-scale tiling only if the recovered-small-gold count justifies it. Decision 1 also applies: no new ensemble members.

### 5. How it will improve

Expected, to be proved: small people that the current tile scale hides get found, without blind re-tuning of everything else. Expected, to be proved: people performance is preserved while vehicles are chased elsewhere, because person TP and FN are re-measured on their own, not pooled away.

### 6. How we will prove it

Needs first (Phase 0): pre-NMS boxes with tile index per box, box ids, and the gold size bucket per gold box. Proof artifact: a missed-small-gold recovery count per tile size on the same 20 frames. That is, for each missed small gold person (65 of them, source: `results.json` size buckets above), does any detect box overlap it at tile 640, and would a different tile size produce one? Multi-scale tiling is adopted only if recovery is greater than the cost, under a cost rule agreed from that measurement. Person TP and FN are then re-measured on the same 20 frames.

## P4. Only 3 of 12 raw classes survive the client

### 1. Problem

The detector ensemble (YOLOv8, YOLO11, YOLO26, RT-DETR, combined by WBF, weighted box fusion) predicts 12 machinery classes (source: detector service `/health` evidence in `docs/experiments/services.md` §2, cited in Phase 0 verification item 7). The client in `services/detector.py` reads only the canonical 3 classes (person, telehandler, mixer) and drops the raw class name. So 0/500 sealed detector boxes carry a raw class in any run artifact (source: Phase 0 verification item 7).

### 2. Alternatives

Hard-map more raw classes onto our 3 classes. Discard non-canonical classes, as today. Keep all 12 raw classes as candidates and let the VLM relabel them.

### 3. What the owner first suggested

Keep all 12 raw classes.

### 4. What was chosen

Decision 6: keep all 12 raw classes as candidates, and let the VLM relabel them from the crop.

### 5. How it will improve

Expected, to be proved: machinery predicted under a sibling label becomes a candidate instead of being thrown away. Expected, to be proved: the VLM decides the final label from the crop, so unknown-class misses such as P2 get a second chance.

### 6. How we will prove it

Needs first (Phase 0): `classes_raw` per box in the ledger, plus box ids so a raw box can be followed to its final box. Proof artifact: the `classes_raw` distribution per final/VLM label on a fresh run on the same 20 frames. Telehandler and mixer TP and FN are measured before and after on the same frames (current baselines: telehandler 9 TP and 9 FN out of 18 gold; mixer 11 TP and 1 FN out of 12 gold; source: `results.json` `per_class`). FP are watched for label confusion, using the same matching rule.

## P5. Merge can swallow people and split vehicles into parts

### 1. Problem

Merge absorbed 37 boxes: 315 in, 278 out. Fuse absorbed 0 (source: `predictions.jsonl` `stages.merge` and `stages.fuse` in the merge run). The parentage of those 37 absorbed boxes is not recorded: 37/37 absorbed boxes have no recorded parent link (source: Phase 0 verification item 3). So today we cannot say which classes the absorbed boxes belonged to, or whether a person was absorbed into a vehicle box.

### 2. Alternatives

Keep containment merge for all classes (a box inside another box is absorbed). Union sibling part-boxes first, then tighten with SAM3 (a segment model that narrows a box to the object). Use class-aware merge: different rules per class.

### 3. What the owner first suggested

Union sibling part-boxes, then SAM3-tighten. Make the merge class-aware.

### 4. What was chosen

Decision 7: union sibling part-boxes, then SAM3-tighten. Class-aware merge. No containment merge for people.

### 5. How it will improve

Expected, to be proved: a person box contained in, or overlapping, a vehicle box or another person box is no longer absorbed away. Expected, to be proved: vehicle part-boxes become one whole box for the VLM and the labeller.

### 6. How we will prove it

Needs first (Phase 0): `parent_ids` per final box in the ledger, listing every absorbed box id, plus the class of each absorbed box. Proof artifact: absorbed-box counts per class before and after, on the same 20 frames. Person FP and FN are re-measured, and box tightness is re-measured, on the same frames with the matching rule at the top (current tightness baseline: 0.857 in range against a bar of 0.900, source: `DECISION-A4-merge.md` gaps table; that number is a recorded result, not a target claimed here).

## P6. Find-all adds boxes late and without a trail

### 1. Problem

Find-all added 33 boxes from 4087 candidates: 3978 below minimum score, 56 duplicates, 20 capped, 33 added, 0 invalid, 0 errors (source: `predictions.jsonl` `stages.find_all` in the merge run). The concept (the words searched for) and crop for each candidate are not recorded: 0/4087 candidates carry them (source: Phase 0 verification item 5). The 33 added boxes are identifiable only through their `sources` tag (source: `predictions.jsonl` box `sources` fields; Phase 0 verification item 5).

### 2. Alternatives

Keep the current global find-all early in the chain. Move to region-wise SAM3 find-all, last: run find-all per region after the other stages.

### 3. What the owner first suggested

Region-wise SAM3 find-all, last.

### 4. What was chosen

Decision 8: region-wise SAM3 find-all, last, after verify and merge are pinned.

### 5. How it will improve

Expected, to be proved: find-all runs after verify and merge decisions are pinned, per region, so its additions are judged in context. Expected, to be proved: each candidate carries its concept, crop, and disposition in the ledger, instead of only a count.

### 6. How we will prove it

Needs first (Phase 0): a per-candidate find-all ledger with box id, concept, box, score, disposition, and the final box id it was added as (if added). Proof artifact: per-candidate ledger rows on a fresh run, and the additions re-counted with a TP/FP split on the same 20 frames (current baseline: 33 added, split by correctness not recorded per added box in the sealed artifacts; source: Phase 0 verification item 5).

## Order of work

P0 first, because without the ledger and pinned verify, no later gain can be proved per box. P1 next, because verify must be stable and cached before any later change is judged through it; otherwise every later comparison mixes model noise with the change being tested. P2 and P4 together next, because the `classes_raw` ledger answers both: P4 keeps the candidates, and P2 checks whether the missed telehandlers were already there under a wrong label. P3 after that, because the tiling decision needs the ledger recovery count, and needs P2/P4 settled so recovered boxes are not lost to labelling. P5 after that, because merge rules can only be judged once box ids and `parent_ids` exist and the candidate set is settled. P6 last, because find-all additions should be judged after verify and merge are pinned, per region and in context.

## What is not being done

No new ensemble members (decision 1). No prompt or model tuning before verify is pinned (decisions 2 and 3). No deployment: the sealed A4+merge arm fails every gating bar, so the outcome stays no-deployment (source: `DECISION-A4-merge.md`).

Side note (dashboard only, one line): final-result viewing already works for 20/20 frames in the dashboard, and the sealed page needs regeneration for 20/20; detail lives in `reports/experiments/phase0-dashboard-verification.md`.

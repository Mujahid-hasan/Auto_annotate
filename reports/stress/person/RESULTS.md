# Stress test: can the VLM find every person in a crowded frame?

**Run:** 2026-11-17 · **Server:** 2× RTX 4000 Ada, TP=2, `qwen3-vl-verification`, idle (0 requests, 0% KV)
**Dataset:** `person_rawp23_all_20261113_210759` (1,000 frames, 16,763 boxes)
**Reference:** the 6,616 boxes a human drew and marked `good` (`drawn=true, status=good`)
**Frames:** the **20 densest** — 576 human-boxed people, 27–32 per frame
**Harness:** `scripts/stress/person_sweep.py` (new, standalone; touches no hash-locked config)

---

## 1. Why this test

The design doc records a published failure mode: a VLM handed more than ~10 objects in
one image starts rambling and returns garbage (635 of 720 replies unparseable). Every
machine test so far had one to five machines per tile, so that tripwire had never been
touched. A crowd of people is the hardest version of it — many, small, clustered.

This test asks three things at once:

1. Can it **see** people at all at the resolution we actually use?
2. Does the **garbage-reply failure** fire when a tile is crowded?
3. What does the accuracy **cost in seconds**?

---

## 2. Headline result — 20 frames, 576 people

| metric | result |
|---|---|
| **RECALL @ IoU 0.5** (boxed tightly enough) | **494/576 = 85.8%** |
| **RECALL @ IoU 0.1** (saw it, box may be loose) | **550/576 = 95.5%** |
| **PRECISION @ IoU 0.5** | **487/879 = 55.4%** |
| boxes drawn | 879 (≈44 per frame) |
| **garbage replies / truncated replies** | **0 / 0, out of 800 tiles** |
| wall clock | **16.8 min** = 50 s per frame = 1.26 s per tile |

Read it as three separate sentences:

- **It sees 95.5% of people.** Only 26 of 576 were never boxed at all.
- **It boxes 85.8% tightly.** Another 56 were found but drawn loosely.
- **It also draws about 392 boxes on things that are not in the reference.** That is the
  weak number, and §5 explains why it is probably pessimistic.

---

## 3. Resolution study — same frame, three zoom levels

One frame (32 people, 40 tiles), server idle, same script:

| upscale | image sent | visual tokens | recall @0.5 | recall @0.1 | precision | time |
|---|---|---|---|---|---|---|
| **1×** | 1024² | ~1,024 | 78.1% (25/32) | 96.9% | 59.1% | **0.3 min** |
| **2×** | 2048² | ~4,096 | **84.4%** (27/32) | 96.9% | **65.9%** | 0.9 min |
| **3×** | 3072² | ~9,216 | 81.2% (26/32) | 96.9% | 63.4% | 2.2 min |

Two findings worth keeping:

1. **Recall @0.1 is flat at 96.9% at every zoom.** The model *sees* the people regardless
   of resolution; zoom only helps it draw the box tighter. The one person it never sees is
   the same one at every zoom — this is not a resolution problem.
2. **3× is worse than 2×, and 7× slower.** Over-zooming loses true positives. This
   independently reproduces the earlier finding that 4× zoom costs true positives and does
   not reduce false accepts.

**2× is the right operating point** — which is what the production config already uses.

---

## 4. Speed, measured on a quiet server

One 40-tile frame at 2× takes **54 s** (0.9–1.35 s per tile). That reproduces the 1.3 s/tile
figure in the handover notes — and confirms it was **not** an artefact.

| job | at 2× (measured rate) | at 1× |
|---|---|---|
| 680 frames | ~9.5 h | ~3.4 h |
| 1,000 frames | ~14 h | ~5 h |

So the 13–17 h estimate for 680 frames is **sound**. It is also **3× reducible** at 1× zoom,
for about 6 points of tight-box recall. Whether that trade is acceptable for *machines* is
untested — machines need to show forks and boom tips; people only need a silhouette.

---

## 5. The big caveat — precision is understated, not proven

392 boxes matched no human box. **Some of those are almost certainly real people nobody
ever drew.** This is exactly the "category C — nobody ever looked there" problem from the
telehandler work: a box on an unlabelled object is **unexamined**, not wrong.

So the honest claim today is:

> **Recall: 85.8% tight / 95.5% seen. Precision: unknown, ≥ 55.4%.**

Until ~40 of those 392 boxes are adjudicated by eye we cannot say more. This is cheap and is
step 1 below.

Secondary caveat: tiled inference can double-box an object that straddles a tile seam. NMS
at IoU 0.5 removes most but not all; a few of the 392 will be this.

---

## 6. What this does NOT show

- **Not a fair fight against the detector.** The same dataset already holds **9,395 person
  boxes a YOLO detector proposed** (`drawn=false`). The VLM has not been scored against it
  on these frames. Until it is, "the VLM can find people" is not an argument for using it.
- **Not a site-wide rate.** These are the 20 densest frames, not a random sample.
- **Not about machines.** People are extended blobs; telehandlers need structural detail.
  A good person result does not transfer.

---

## 7. The tripwire did not fire — and that is a finding

800 tiles, several holding 10+ people, **zero unparseable and zero truncated replies**. The
published rambling failure (635 of 720 unparseable) did not appear.

The likely reason is the one already in the research note: that benchmark packed 10+ objects
into *one whole image*. Here a 1024 px tile covers a fraction of the frame, so the model
never faces 40 objects at once. **Tiling is what protects us** — and this is now measured,
not assumed, for a crowded class.

The tripwire still lives: shrink the tiles, or stop tiling, and it comes back.

---

## 8. Next, in resumable chunks

Each row is small enough to finish in one sitting and leaves a file behind.

| # | Task | Output | Size |
|---|---|---|---|
| 1 | Adjudicate ~40 unmatched boxes from `top20_u2.jsonl` by eye | `reports/stress/person/adjudicated.json` | ~30 min |
| 2 | Score the **detector's** 9,395 person boxes on the same 20 frames | `reports/stress/person/detector_vs_vlm.md` | ~20 min |
| 3 | Resolution A/B on one **telehandler** frame (1× vs 2×) | append to this file | ~20 min |
| 4 | Only if 1–3 justify it: widen to 100 random person frames | `top100_u2.jsonl` | ~1.5 h |

Task 2 is the decisive one for strategy: if YOLO already beats the VLM on people, the VLM's
job stays "audit and bootstrap", never "detect".

---

## 9. Reproduce

```bash
python scripts/stress/person_sweep.py --frames 20 --size 1024 --upscale 2 \
  --out reports/stress/person/top20_u2.jsonl

# resolution study on one frame
python scripts/stress/person_sweep.py --frames 1 --size 1024 --upscale 1 --out .../clean_u1.jsonl
python scripts/stress/person_sweep.py --frames 1 --size 1024 --upscale 3 --out .../clean_u3.jsonl
```

Resumable by frame: a re-run skips images already present in `--out`.

---

## 10. Incident during this run — fixed

The 680-frame production run (`annotate_full`) was found **crawling**: 203 frames done,
36 established sockets to port 9013, CPU frozen, no frame for 50 minutes.

Cause: `--workers 12` in `.scratch/run_full.cmd`, and `propose.py` runs `workers // 4` frames
concurrently — **36 requests in flight against a server started with `--max-num-seqs 32`**.
The four that could never be admitted sat on the 900 s socket timeout.

Fix applied: `--workers 8` (8 × 2 = **16 in flight**), run resumed from frame 203.
The watchdog `gpu_release_when_done` was disabled for the test window and re-enabled after.

# HANDOFF — VLM Whole-Frame Annotation (thread 2)

**Written:** 2026-11-13 · **Thread:** VLM annotation / SAHI grounding
**Companion:** `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` (authoritative design)
**Separate thread, still open:** the mixer confirmation (`HANDOFF.md`, ticket 15). Nothing here changes it.

---

## 1. Read these first, in this order

1. `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` — the design. Every
   number in this handoff is also there with its evidence.
2. `reports/annotation/mixer/RESULTS.md` — mixer measurements, generated from the raw files.
3. `reports/annotation/telehandler/RESULTS.md` — the 20-frame telehandler test.
4. `docs/verification/CONFIRMATION-PLAN.md` §11 — the **pre-existing** owner decision that SAHI is
   the answer to detail loss on the 85 MP panoramas. This thread did not invent it; it measured it.

## 2. The ambition

The existing programme is an **auditor**: the detector proposes crops, Qwen3-VL grades them,
humans see only `uncertain`. Its own brief says *"It does not make the detector better… recall is
untouched. No model was trained."*

This thread adds the **second job**: use the VLM to *produce* the label set for a frame from
scratch — given only the image and a class definition — and feed it back until the detector
stands on its own. Two jobs, one model, two visual scales:

| | Proposal (annotate) | Verification (audit) |
|---|---|---|
| Input | whole frame, or a native-resolution slice | tight crop at native resolution |
| Question | *where is every instance of X?* | *is this instance of X?* |
| Failure that matters | misses (recall) | false accept (poisons training) |

**No detector input reaches the proposal stage** — same rule as D1 (*"no detector claim, no
detector confidence in the default path"*).

## 3. What has been measured (all on this machine, this data, the model already in production)

### 3.1 The capability exists (mixer, all 218 frames, image only, no detector input)

- recall over human-good boxes **127/140 = 90.7%**
- detector-missed boxes recovered **88/101 = 87.1%**
- 239 proposals (1.10/frame), IoU 0.57–0.95 on matches
- **unmatched proposal rate 46.9%** — the raw annotation error rate

### 3.2 The decisive result: whole-frame grounding is a trap

20 telehandler frames (the ones with the most human-good boxes; 47 good boxes), three configs,
same frames, same prompt, same model:

| config | requests/frame | tokens/frame | **recall** | **det-miss recovery** | proposals/frame |
|---|---|---|---|---|---|
| whole frame, downscaled | 1 | 16,406 | **0/47 = 0.0%** | 0/39 = 0.0% | 4.3 |
| **SAHI 2048 px native** | 10 | 28,776 | **26/47 = 55.3%** | 23/39 = 59.0% | 5.8 |
| SAHI 1024 px native @2× | 40 | 122,797 | **38/47 = 80.9%** | 32/39 = 82.1% | 17.4 |

The mixer looked fine whole-frame because its median box is 184 px = **5.8 visual tokens**. The
telehandler median is 74 px, and after the 0.917× downscale 77–131 px = **2.4–4.1 tokens**.

> **The cliff is between 4 and 6 tokens. A config validated on one class would have shipped a
> silent total failure on the next.** Bar **B6** (whole-frame recall as a regression guard)
> exists for exactly this.

### 3.3 Resampler: NEAREST wins, and the artifact concern is real

Same 20 frames, same 1024-tile-at-2× config, only the resampler changed:

| resampler | recall | det-miss recovery | proposals | unmatched |
|---|---|---|---|---|
| LANCZOS | 38/47 = 80.9% | 32/39 = 82.1% | 347 | 89.0% |
| BICUBIC | 41/47 = 87.2% | 33/39 = 84.6% | 324 | 87.3% |
| **NEAREST** | **43/47 = 91.5%** | **36/39 = 92.3%** | 358 | 88.0% |

**Upscaling does add artifacts, and avoiding them is worth more than any other tuning here.**
LANCZOS/BICUBIC *invent* edge information the source pixels do not have; the model reads that
softness as structure. NEAREST interpolates nothing. Rule: **when upscaling for a vision model,
interpolate as little as possible.**

### 3.4 Verification: forced choice works for the mixer, does NOT generalise

Mixer, same 239 proposals, same model, same definitions, only the question differs:

| truth | n | open question | forced choice (10 labels) |
|---|---|---|---|
| real mixer truck | 127 | accepts 127 (100%) | accepts **127 (100%)** |
| real object, wrong class | 34 | **accepts 8 (23.5%)** | **accepts 0 (0.0%)** |

All 8 open-question failures are concrete pump trucks whose folded boom the model read as a
mixing drum. Forced choice catches every one and loses no true positives.

**But on the telehandler, forced choice is far worse** (its own 10 confusables, its own
written definition, 12 labels):

| config | proposals | accepted | precision | false accept | retention |
|---|---|---|---|---|---|
| s2048 | 115 | 55 | 43.6% | **56.4%** | 24/25 = 96.0% |
| s1024u2 | 360 | 132 | 31.1% | **68.9%** | 41/44 = 93.2% |

Two measurements say why:
1. **The reasons are the discriminator text parroted back.** Every false accept reads *"has a
   long telescopic boom pivoted low at the rear of a wheeled chassis"* — my own sentence.
2. **The false accepts are the small crops.** Aspect ratio is identical to true telehandlers
   (p50 1.42 vs 1.41), so they are not bare-boom boxes, but the crop the verifier saw was
   p50 **82 px** vs **126 px** for true ones. At 80 px a telehandler, a skid steer, an excavator
   and a boom lift are all "a small machine with an arm".

**And the real weakness is upstream:** the telehandler proposal stage has **12% precision**
(44 true in 360 proposals) against the mixer's 53%. The model boxed every arm-shaped machine —
skid steers (41), excavators (11), boom lifts (20), `other` (144).

> **Design rule: the discrimination must happen where the object is biggest.** For the mixer
> that is the verification crop. For the telehandler it is the proposal tile. Verification is a
> cheap second pass, not the place to settle a hard class question.

### 3.5 Taxonomy gap found in the mixer's class definition

`configs/classes.yaml` → `classes.concrete_mixer_truck.confusable` omits
**`cement_mixer_truck`** — a vehicle with a rotating drum on a chassis, i.e. exactly what
`must_have` asks for, so the verifier has no basis to reject it. Five of the sixteen
mixer proposals the forced choice still accepted are cement mixers
(`reports/annotation/mixer/inspect/fc_accepted_16.jpg`).

**The telehandler's `confusable` list already includes it** (10 entries vs the mixer's 7) and
its reject list names the overlap explicitly. That, plus the mixer's open confirmation thread
and possibly-bad source data, is why **owner pivoted focus to the telehandler on 2026-11-13.**

## 4. Where the state is

| item | state |
|---|---|
| design doc | `docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md` — committed, updated with every measurement above |
| mixer results | `reports/annotation/mixer/RESULTS.md` (generated from raw) |
| telehandler results | `reports/annotation/telehandler/RESULTS.md` (generated from raw) |
| raw evidence | `reports/annotation/*/raw_*.jsonl` — **gitignored** (`reports/**/raw*.jsonl`), kept on disk |
| site imagery | `reports/annotation/*/inspect/` — **gitignored** (`reports/**/inspect/`) |
| probe scripts | `.scratch/*.py` — committed, re-runnable and resumable |
| commits | `ceb2a73` design · `dd8c390` telehandler measurement · (this handoff) |

**Scripts, all in `.scratch/`:**

| script | what it does |
|---|---|
| `full_annotate_measure.py` | whole-frame proposal over a dataset; resumable JSONL |
| `sahi_probe.py` | sliced proposal, mixer pilot; `--slice 2048` or `--slice 0` (minimal grid) |
| `class_test20.py` | the 20-frame 3-config test; `--slice/--upscale/--resample/--only/--tag`; saves proposal boxes |
| `proposal_choice20.py` | **proposal-stage forced choice** (the §3.4 fix) — 12-label menu at proposal time |
| `verify_candidates.py` / `forced_choice.py` | mixer verification A/B (open question vs forced choice) |
| `verify_telehandler.py` | telehandler verification, 12-label menu from its own definition |
| `gen_results.py`, `gen_results_th.py` | regenerate RESULTS.md from the raw files |
| `agg_class_test.py`, `cmp_resample.py`, `diag_telehandler_shapes.py`, `agg_telehandler_verify.py` | aggregators |

## 5. Running right now / next

**The proposal-stage forced-choice run is COMPLETE** (20/20 frames, 941 proposals, 15 min).
Result — the rule holds in the direction that matters:

| | recall | det-miss recovery | candidates for the target class | precision |
|---|---|---|---|---|
| plain "find every telehandler" | 43/47 = 91.5% | 36/39 = 92.3% | 17.9 per frame | 12% |
| **12-label choice at proposal time** | 40/47 = 85.1% | 33/39 = 84.6% | **5.0 per frame** | **40.4%** |

Recall costs 6.4 points; the number of boxes that must be verified falls **3.6×** and their
precision rises **3.4×**. Not one of the 99 telehandler labels lands on a human-`bad` box — the
12-label pass *names* the skid steer a skid steer rather than mislabelling it.

**The by-product is the real prize:** the same pass produced **422 labelled objects of other
classes** in those 20 frames (utility_vehicle 161, excavator 59, skid_steer 57, boom_lift 30,
mobile_crane 6, cement_mixer_truck 5, wheel_loader 3, water_truck 2) for zero human effort.
That is the owner's original "21 classes at once" idea, and it works.

**Next, in order:**

1. **Verify the other-class labels.** The 20 frames contain only 3 human-`bad` boxes, so their
   correctness cannot be scored from this set. `front_end_loader_all_all_20261110_193645`
   (4,525 frames) is the obvious scoring set — run the same 12-label proposal pass over its
   frames and check the labels against its human boxes. This decides whether one pass produces
   a *multi-class* dataset, which is the whole economic case.
2. **Measure the telehandler verification stage on the 5.0/frame candidates**
   (`verify_telehandler.py` consumes `raw_proposal.jsonl` / `raw_choice_proposal.jsonl`).
   Whether it can now separate true telehandlers from the 59 unlabelled objects is the
   remaining unknown for this class.
3. **Bar B2 (false accept ≤ 2%) is still red** — mixer 11.2%, telehandler 56–69% under the old
   single-class proposal. Re-measure B2 on the choice-pass candidates before assuming it is
   still 56–69%.
4. **Phase 1 in the design**: full 680-frame telehandler run, then the frame-complete ground
   truth — which, per §3.5, may be cheaper as *adjudicate the model's proposals* than as *draw
   every box from scratch*, and the adjudicated boxes are boxes the detector missed, which is
   what the detector needs.
5. **Then the `person` class** (`Datasets/person_rawp23_all_20261113_210759`): median box 26 px,
   **67.6% under one visual token even at native**, crop files median 50 px and **never
   upscaled**. It needs the 2×-NEAREST config and probably an upscaled verification crop.

## 6. Cost, measured

Production load: **1,440 frames/day** (30 s timelapse × 12 h × 5 days, one site). Measured
throughput 1,600–3,300 prompt tokens/s on 2 GPUs.

| variant | tokens/frame | proposal | verification | total/day |
|---|---|---|---|---|
| whole frame | 16.4k | 2.6 h | 0.6 h | ≈ 3.2 h — **and scores 0% on small classes** |
| **SAHI-2048** | 28.8k–115k | 4.6–18 h | 3.0 h | ≈ 7.6–21 h |
| SAHI-1024 @2× | 122.8k–491k | 19.6–80 h | 9.0 h | ≈ 29–89 h |

**SAHI-2048 fits production; the 2× config does not at full scale** — it is affordable as a
sampled escalation (~10% of frames ≈ 3 h/day) and that sample doubles as the audit measuring
what the baseline misses.

**Temporal redundancy is the other lever, and it is free** because the camera is static:
- frame level — consecutive `api` frames differ by dHash Hamming **5 of 256 bits**;
- object level — key by (group, class, quantised box centre, size band). Same-object centre gap
  p50 = **6 px**. Measured collapse: **47.9% of mixer** and **79.9% of telehandler** boxes are
  stationary repeats → **1.9× / 5.0× fewer verifications**.

**Crop-image hashing does NOT work** for object identity (nearest-neighbour Hamming p50 = 403 of
992 bits). Position keying does. Use position.

## 7. Environment

| item | value |
|---|---|
| endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| model | `qwen3-vl-verification` = QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ, tp=2 on GPUs 1,2 |
| server launch | `GPUS=1,2 PORT=9013 MAXLEN=65536 bash ~/auto-annotate/launch_vl_only.sh` |
| **server state at handoff** | **RUNNING** (GPUs 1,2). A proposal-stage forced-choice run was in flight. Release it with the command in §8. |
| `max_model_len` | 65536 (launched). Verified ceiling 131,072; 262,144 fails on KV memory — `docs/verification/CONTEXT-WINDOW-FINDINGS.md` |
| image cap | 16,777,216 px = **16,384 tokens**, 32×32 px per token |
| local Python | 3.14, Pillow 12.2.0 |
| SSH | port-22 rate limiter — **one SSH connection per operation, never poll it** |
| PowerShell | Windows PowerShell 5.1 — `&&` does not work; use separate calls |

**Shell gotcha that cost time twice:** piping a here-string to `ssh "bash -s"` appends a `\r`
to the last line, so the last command breaks with *"No such file or directory"*. Strip **all**
`\r`, not just `\r\n`, and keep the payload's last line from being the one that matters.

## 8. Releasing the GPU

Per the owner's standing instruction. **Never** `pkill -f 'vllm serve'` — it matches the SSH
wrapper's own command line and kills the session. Kill by port:

```powershell
$c = @'
pkill -f "port 9013" 2>/dev/null || true
tmux kill-window -t auto-annotate:verification 2>/dev/null || true
sleep 6
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
'@ -replace "`r",""
$c | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 muja@192.168.55.23 "bash -s"
```

Expected: GPUs 0–4 at 4 MiB, **GPU 5 is miraz's** (not ours, leave it), port 9013 refused.

## 9. Open decisions for the owner

- **O1** — D8 amendment: full frames go to the GPU box. Copy to the server's dataset dir first,
  or send in the request? (crops and labels never leave either way)
- **O2** — the real 21-class taxonomy. Only mixer and telehandler have written definitions.
  `front_end_loader_all_all_20261110_193645` has 4,525 frames but only 0.03 objects/frame.
- **O3** — tile size / overlap / upscale / resampler are pilot parameters measured on 20 telehandler
  and 12 mixer frames. A full sweep has not been run.
- **O4** — the frame-complete ground truth: who draws it, and does the person class get upscaled
  crops before verification?
- **O6** — escalation policy: at what fraction of frames do we pay for the 2× config? Fixed
  sample (audit) vs a rule based on what the 2048 baseline found.

## 10. Anti-patterns found the hard way

| pattern | consequence | prevention |
|---|---|---|
| Validating a config on one class | mixer passed, telehandler scored 0% | always measure ≥2 classes; B6 is the guard |
| Treating a truncated reply as "no objects" | 4/13 frames silently returned zero boxes | parser sets `parse_status: "truncated"`; it is **never** a zero |
| Nearest-guess label snapping | `"truck"` became the nearest class | snap to taxonomy; unmapped → `other_vehicle` |
| Forgetting NMS | dense overlapping boxes, 10× the verification load | NMS at IoU 0.5 across all tiles before verification |
| Assuming the mixer's forced-choice result generalises | telehandler false accept 56–69% vs 11.2% | measure per class; the discriminators must come from that class's own definition |
| Crop-image hashing for object identity | Hamming p50 403/992 — never matches | key by box position; the camera is static |
| Sending a here-string to `ssh bash -s` | `\r` on the last line breaks it | strip all `\r` |
| `pkill -f 'vllm serve'` | kills the SSH session | kill by `--port 9013` |

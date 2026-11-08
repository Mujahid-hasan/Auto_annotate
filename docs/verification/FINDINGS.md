# Findings — crop verification, measured 2026-11-07

Everything here was measured on this machine or read from the server on 2026-11-07.
Nothing is estimated unless it says "estimate". Where a number comes from an older
document, it is marked as such.

**Status of the work:** the full 419-crop verification, any new pipeline script, any
upload and any training are **deferred by the user** as of 2026-11-07. No model was run
for the new design. The servers are stopped.

---

## 1. Dataset audit

| | concrete_mixer_truck | telehandler |
|---|---|---|
| Dataset folder | `concrete_mixer_truck_all_all_20261103_172908` | `telehandler_all_all_20261107_122637` |
| Images | 218 | 680 |
| Boxes | 419 | 1160 |
| Box labels | good **140** / bad **279** | good **855** / bad **295** / unjudged **10** |
| Crop files | 418 | 1151 |
| Crop disk size | 18.7 MB | 13.0 MB |
| Sources (images) | inf 155 / dump 63 | inf 453 / dump 227 |
| Crop naming | `<image-stem>__<box-index>.jpg` | same |
| Path check | 419/419 boxes resolve | 1160/1160 boxes resolve |
| classes.txt | `concrete_mixer_truck` | `telehandler` |
| Box fields | class, label, status, drawn, box_xyxy, box_yolo, score, key | identical |

Notes:

- **419 boxes vs 418 crop files** (mixer): `20260907_011241__3391834.jpg` exists
  byte-identically in `dump/api/p46_…` and `inf/cv2`, both `good`. One file serves two
  boxes. Harmless, but it means "file count" and "box count" differ by one.
- **`unjudged` is a real status**, already present in the telehandler export. The mixer
  export has none, but the pipeline must support it.
- **No field records what a `bad` crop actually is.** Box keys are only
  `class, label, status, drawn, box_xyxy, box_yolo, score`. So "confusion by vehicle
  type" (pump truck / roller / crane) cannot come from the labels — only from the
  model's own `seen_class` field, or from a new human pass. Treat that breakdown as
  approximate until a `bad_type` field exists.
- `label` has two spellings in the mixer set: `concrete_mixer_truck` (294) and
  `Concrete Mixer Truck` (125). Cosmetic; `class` is consistent.

---

## 2. Crop dimensions — the 1024 cap is not free

Measured with PIL over every crop file:

| Dataset | min | p50 | p90 | p99 | max | >1024 px | >2048 px | >4096 px |
|---|---|---|---|---|---|---|---|---|
| concrete_mixer_truck | 18 | **349** | 727 | 1927 | **2467** | 18 of 418 | 2 of 418 | 0 |
| telehandler | 52 | **201** | 337 | 668 | **1335** | 1 of 1151 | 0 | 0 |

Largest crop areas: 2.29 MP (mixer), 0.89 MP (telehandler).

Area buckets used by the proposed score breakdown (`<10k / 10k–50k / 50k–200k / >200k`
px²), measured over crop files:

| Dataset | <10k | 10k–50k | 50k–200k | >200k | p50 area |
|---|---|---|---|---|---|
| concrete_mixer_truck | 5 (1%) | 169 (40%) | 182 (44%) | 62 (15%) | 61,766 px² |
| telehandler | 141 (12%) | 829 (72%) | 166 (14%) | 15 (1%) | 26,133 px² |

`p50 max side` (349 px) is not `p50 area` — these crops are not square, so the median
area (0.062 MP) is about half a square built on the median side. Use area, not side,
when reasoning about tokens.

Conclusion: crops are mostly small, but **not** 20×20. `scripts/verify_crops.py` has
`MAX_SIDE = 1024` and re-encodes JPEG at quality 92. That silently alters 18 mixer
crops (4.3% of the set), including two above 2048 px. Decision: **send the original
bytes, no decode, no re-encode** — `base64.b64encode(path.read_bytes())`.

---

## 3. Token budget (estimate — measure before trusting)

Qwen-VL family: 28-px patches with 2×2 merge ⇒ roughly `pixels / 784` visual tokens.
Areas below are **measured**; the token column is the estimate.

| Crop | Measured area | Estimated visual tokens |
|---|---|---|
| p50 mixer | 61,766 px² | ~79 |
| p90 mixer | 301,476 px² | ~385 |
| largest mixer | 2,289,376 px² | **~2,920** |

Caveat: the VL processor is also configured with `min_pixels` / `max_pixels`, so a very
small crop can be padded **up** and a very large one clamped down. Do not treat
`area/784` as exact — `usage.prompt_tokens` from a real response is the number to trust.

`max_model_len` is 4096. So one image + prompt + 512 output tokens fits for all but
the top two or three crops. Policy:

- never bulk-resize;
- if a single request would exceed the context, shrink **that one** to the largest
  size that fits and record `resized: true` + original size in the output row;
- log `usage.prompt_tokens` on every request so the real number replaces this estimate.

**The prompt is not free either.** Rendered from `configs/classes.yaml` with the mixer
checklist (4 items, one line each, plus a JSON skeleton), the instruction text is about
**2,310 characters ≈ 580 tokens** (chars/4 estimate; ±30 depending on how the renderer
formats the checklist). Budget: 4096 − 580 − 512 = **3,004 tokens for the image**, i.e. an
area of roughly 2.35 MP at `pixels/784`. The largest mixer crop is 2.29 MP → estimated
~2,920 visual tokens → about **4,010 of 4,096**. That is an 86-token margin built on
three chained estimates, so the largest crops may still truncate.

Consequences:

- the worst-case crops are the first thing to measure, not the median;
- if they overrun, **raise `max_model_len`** (e.g. 6144) at launch rather than shrink;
- the reject list can be trimmed if prompt tokens matter more than wording: the mixer
  prompt spends ~120 tokens enumerating vehicle types that the checklist already covers.

Raising `max_model_len` at launch is preferred over shrinking, if GPU memory allows.
It is an env var, not an edit: `MAXLEN=6144 bash ~/auto-annotate/launch_vl_only.sh`
(default 4096 in `launch_vl_only.sh`, passed through as `--max-model-len`).

---

## 4. The "95.00% accuracy" is weak evidence

Source: `verifications_test.json`, a 20-crop run from before this session.

| Fact | Value |
|---|---|
| Sample size | 20 |
| Composition | **17 good, 3 bad** |
| Correct | 19 / 20 = 95.00% |
| The single error | `20260907_010940__3391798__0.jpg`, human `good`, model `bad` |

Two things follow:

1. The sample barely tests `bad` crops (3 of 20). The dangerous error — a non-mixer
   accepted as `good` — was almost not exercised at all.
2. The one error was in the **safe** direction (`good` rejected). A false reject loses
   one crop; a false accept poisons training data.

So 95% is **not** evidence that the verifier is safe for auto-accepting. The full run
is the first real test of the dangerous direction.

### Crops already contaminated by prompt development

These were used to compare prompts or to produce the 95% number, so they must not be
counted in an honest test score:

- 20 from the `verifications_test.json` run (17 good, 3 bad)
- 12 from the 6-good + 6-bad prompt comparison (`test_one_crop.py --auto` / `probe_batch.py`
  take the first 6 sorted files per label)
- overlap between the two groups: **0**

Union = **32 crops**. Clean labeled set = **386 of 418 files**:

| Clean set | Count |
|---|---|
| Total | 386 |
| good | 116 |
| bad | 270 |
| source inf | 293 |
| source dump | 93 |

Exact list: `docs/verification/contaminated-crops.txt`.

### Crop-level vs frame-level exclusion

Those 32 crops come from **26 distinct source frames** (out of 217 labeled mixer frames).
Several frames contributed more than one box, and a sibling box of an already-seen frame
is a near-duplicate (same truck, seconds apart), so excluding crops alone still leaves 6
sibling crops behind:

| Exclusion | Files | good | bad |
|---|---|---|---|
| none | 418 | 139 | 279 |
| crop-level (the 32) | **386** | 116 | 270 |
| frame-level (26 frames) | **380** | 115 | 265 |

The six siblings: `2025-12-11T03-28-55Z_1641911__1` (bad), `03-36-25Z_1641956__0` (bad),
`03-46-26Z_1642016__1` (bad), `03-48-56Z_1642031__0` (bad), and
`20260211_044032__2105796__2` (good) + `__3` (bad).

This is what a group split costs here: **6 crops**, computed automatically, not manual
work. Recommendation: report 386 as the headline (it matches "exclude the crops we
already looked at") and note 380 as the strictly-held-out number. A real split is only
needed once the prompt is tuned against part of the data or few-shot exemplars are added.

Recommendation (updated): the 419-run was **deferred by the user on 2026-11-07** — no
run has been executed for the new design. When it runs, report the all-419 number, the
**386-crop clean** number as the headline, and the 380 frame-clean number as a footnote.

---

## 5. What the current code gets wrong for the next dataset

`scripts/verify_crops.py`:

1. **Prompt is mixer-specific.** "the vehicle with a large rotating mixing drum on its
   back" is meaningless for telehandler. The prompt must be generated per class.
2. **`unjudged` is mishandled.** `crop_path()` maps anything not `good`/`bad` to
   `bad/`, so the 10 telehandler `unjudged` crops would be reported as missing; and
   `evaluate_accuracy()` would score them against the string `unjudged` and count
   every one as wrong.
3. **Forced downscale** (§2).
4. **Detector claim in the prompt.** "The detector's only class is … (confidence …)"
   anchors the answer. Drop the claim and the detector score from the default path;
   keep a second mode that includes them for comparison.
5. **`--classes` defaults to `concrete_mixer_truck`**, so pointing it at another
   dataset silently verifies the wrong class.
6. **Metrics are too coarse.** Validity accuracy only. Missing: false-accept rate,
   flag rate, per-source, per-box-size, calibration, confident-wrong count.

---

## 6. Server state at handoff

| Item | State |
|---|---|
| `:9013` (Qwen3-VL-30B-A3B, `qwen3-vl-verification`) | **stopped**, connection refused |
| `:9412` (Qwen2.5-Coder-32B, `qwen2.5-coder`) | **stopped**, connection refused |
| GPU 0 | 356 MiB — PID 1863204, `/home/miraz/ai-research/.venv/bin/python` (not ours) |
| GPU 1 | 4 MiB — free |
| GPU 2 | 4 MiB — free (was coder) |
| GPU 3 | 4 MiB — free (was coder) |
| GPU 4 | 4 MiB — free |
| GPU 5 | 7,224 MiB — same `miraz` process (not ours) |
| Disk `/` | 522 GB free |
| venv | `~/auto-annotate/venv`, Python 3.12, `openai` + `Pillow` installed |
| Server dataset copy | `~/auto-annotate/dataset/concrete_mixer_truck_all_all_20261103_172908/` = **749 MB**, includes `annotations.json` and `crops/good|bad` (i.e. **labels**) |

### Launcher path bug

`bash scripts/launch_vl_only.sh` fails from `~/auto-annotate` because the launchers are
at the **root** of that directory, not inside `scripts/`:

```bash
bash ~/auto-annotate/launch_vl_only.sh
bash ~/auto-annotate/launch_coder_only.sh
```

`~/auto-annotate/scripts/` does exist (28 KB) but does not contain the launchers.
`FINAL_STATUS.md` already documents the root path; `QUICKSTART.md` does not.

---

## 7. Open questions

1. **Server dataset copy** — delete `~/auto-annotate/dataset/...` (749 MB, contains
   labels) outright, or replace it with a label-free staging area? (Recommendation:
   delete; see `RUNBOOK.md` §6. Not performed. Needs an explicit go-ahead.)
2. **Headline number** — all 419, the 386-crop clean set, or the 380 frame-clean set?
   (Recommendation: report all three, 386 as the headline.)
3. **`bad_type` field** — the production export has nowhere to record what a `bad` crop
   actually is, so confusion-by-vehicle-type is the model's self-report, not data.
   (Recommendation: add the field, eventually.)
4. **`flag` rules** — the agreed rule covers low-confidence `bad`; a low-confidence
   `good` is the more expensive error. Proposed rules are listed in
   `configs/classes.yaml` → `flag_rules`, each marked proposed or agreed, and each
   testable against the labeled set.

# Phase 0 — VLM Verification Plan (Telehandler)

**Status:** draft for approval. No code, no server action, no dataset writes until approved.
**Supersedes:** the parts of `docs/verification/DESIGN.md` that describe training-style tuning,
multi-class cross-validation, or label propagation.
**Date:** 2026-11-08

---

## 1. The question

Can Qwen3-VL sort telehandler crops into `good` / `bad` / `uncertain` well enough that a human
reviewing only the `uncertain` ones is a large net saving — with false accepts rare enough to be
safe?

That is the whole experiment. Everything below exists to answer it in a way that cannot be
argued with afterwards.

## 2. What this is not

- **Not training.** Human labels are the answer key, never an input to the model.
- **Not Phase 2.** Nothing is applied to unlabelled inference data. That happens only if this
  passes.
- **Not multi-class.** Telehandler only. No cross-class pooling, ever, in any reported number.
- **Not label propagation.** Experiment 01's grouping tiers are out of scope here; they may be
  revisited after this pipeline exists.

## 3. Data

Dataset: `telehandler_all_all_20261107_122637`

> Relocation note (2026-11-10, after Phase 0 closed): the dataset folders now live
> under `Datasets/` in the repo root. The pre-registered text below is unchanged;
> read any dataset path in this document as `Datasets/<folder>`.

| | count |
|---|---|
| images | 680 (453 `inf`, 227 `dump`) |
| boxes | 1,160 |
| human `good` | 855 |
| human `bad` | 295 |
| `unjudged` | 10 |
| crop files on disk | 1,151 |

`unjudged` is a human-side state, not a verdict. All 10 sit in one contiguous window
(2026-09-07, 01:02–01:24, group `api/p46_c37_…`) and are the second box on 10 frames whose first
box is `good`. They are **excluded from every scored rate** and reported only as a count. There
is no meaningful unjudged population to demonstrate on yet.

### 3.1 Integrity exclusions (measured, not assumed)

**Nine basename collisions.** Nine source images exist under both `images/dump/api/p46_c37_…/`
and `images/inf/cv2/` with the same basename. Because crop filenames are built from the basename,
each pair produces the *same* crop path. Measured: 1,160 boxes → 1,151 distinct paths; 9 paths
are claimed by 2 boxes each, so **18 boxes are involved and one box in each pair silently reads
the other image's crop.**

| rule | value |
|---|---|
| boxes excluded for basename collision | 18 (all `good`) |
| boxes excluded as `unjudged` | 10 |
| boxes spent on the design set (§4) | 35 (5 good / 30 bad) |
| **boxes available for scoring** | **1,097** (832 good / 265 bad) |

Crop identity is always **(image path, positional index in `boxes`)** — never the filename,
never `key`'s `#N` suffix, which is `#0` for all 1,160 boxes and would collapse the set onto a
fraction of the files.

**Label source is `annotations.json` only.** Never infer `status` from which folder a file sits
in: `crops/good/telehandler/20260907_010440__3391738__1.jpg` (6,499 B) and
`crops/unjudged/telehandler/20260907_010440__3391738__1.jpg` (9,458 B) are different images
wearing the same name.

## 4. The design set — 35 crops, spent once

Thirty-five crops are looked at before the run, and from that moment they are excluded from
scoring. They serve three purposes:

1. **Build a reject list that isn't a guess.** Thirty `bad` crops, spread across the four groups
   and across time, so the definition names the confusions that actually occur instead of the
   ones I assume.
2. **Sanity-check the class definition.** The definition is drafted from general knowledge, not
   from your data; these crops show whether the wording matches what the detector produces.
3. **Prompt examples.** Ten of the thirty-five — five `good`, five `bad` — become the images shown
   in arm B. The other twenty-five are only read, never shown.

Composition: **5 `good`, 30 `bad`**. The asymmetry is deliberate — the false-accept direction is
where a missing rejection category costs money, and it is measured on `bad` crops.

### 4.1 What this costs

With zero false accepts, the 95% ceiling on the false-accept rate is roughly 3 ÷ (bad crops
scored):

| bad crops scored | best claimable false accept |
|---|---|
| 295 (no design set) | 1.02% |
| **265 (this plan)** | **1.13%** |
| 235 | 1.28% |

So thirty crops cost about **0.11 percentage points** on a bound that §11.1 already says cannot be
certified at this data size. That is the right price for not flying blind on the rejection list.

### 4.2 Iteration is allowed — on the working set

The definition does not have to be right the first time. If the discovery pass (§7.1) shows false
accepts clustering into a category the definition does not name, the definition is amended and the
measurement re-run **on the working set**. This is not tuning on the test set: the sealed quarter
has never been seen and is opened once, at the end, with the final definition.

Cost of an iteration: one more working-set run. Nothing else moves.

If a crop from a design-set image also has siblings, only the shown crop is spent; the rest of the
image's crops remain scorable, and the strict-split column in §6 accounts for that.

## 5. Split — 75% working, 25% sealed

Split by **image**, never by crop. An image goes entirely to one side.

- The 9 colliding basenames are grouped so both copies stay on the same side.
- The sealed box is **opened once**, after the dial is fixed. No second look, no re-tuning
  and re-checking. Re-tuning after opening means the box is no longer a check.

Expected sizes after exclusions and the design set: **~823 working / ~274 sealed**.

## 6. Two arms

Run the same crops through two prompts:

| arm | prompt | purpose |
|---|---|---|
| **A — definition only** | class definition, no examples | the baseline |
| **B — definition + 10 examples** | same, plus 10 of the 35 design-set crops as images | what you proposed |

Arm B is the one that carries into Phase 2. Arm A answers *"do the examples actually help, or do
they just cost tokens?"* — a question worth one extra run because it is currently a guess.

Both arms run on the working set only. The sealed box is opened on arm B.

Two report columns throughout:

| column | meaning |
|---|---|
| **twins allowed** | test crops may share an image with the examples. Matches Phase 2, where the 100 verified crops and the 900 targets come from the same site. |
| **no shared images** | any image that supplied an example is dropped from scoring. Strict, pessimistic. |

The gap between them is the answer to *"how much is the model remembering rather than judging?"*

## 7. The run

One crop per request. Model from `configs/classes.yaml`:

| | value |
|---|---|
| model | `qwen3-vl-verification` (Qwen3-VL-30B-A3B-Instruct-AWQ) |
| temperature | 0.0 |
| `max_model_len` | 4096 |
| `max_output_tokens` | 512 |
| workers | 4 (server `--max-num-seqs 32`) |
| GPUs | **1,2** — the proven `tensor-parallel-size 2` layout |
| image | original bytes, **native size** |

Native size is safe here: crop max side is p50 **201 px**, p99 **668 px**, max **1,335 px**, and
only **1 file** exceeds 1,024 px. No resize, no token cliff. The mixer's larger crops were the
reason for caution; they do not apply to this class.

Prompt is `templates.verification_prompt` from `classes.yaml`, with the telehandler fields
filled in. The rendered text is hashed and stored with the run (`prompt_sha256`), so editing the
definition visibly invalidates every earlier result.

Before the full run: a **dry run of 20 crops** (10 largest, 10 median) to measure real
`usage.prompt_tokens` for both arms. If either arm exceeds the window, stop and report — do not
silently truncate.

### 7.1 Two passes, not one

| pass | purpose | output |
|---|---|---|
| **discovery** | find out which rejection categories the definition is missing | false-accept contact sheets, clustered by what the model says it sees |
| **measurement** | the numbers in the report | `raw.jsonl`, the curve, the rates |

The discovery pass runs on the working set with the current definition. Its only job is error
analysis: every false accept is rendered, and its `seen_class` self-report is clustered into
categories. If a category is missing from the definition, it is amended (§4.2) and the
measurement pass re-runs.

The discovery pass produces **no reported number**. Only the measurement pass does. If no cluster
appears, discovery and measurement are the same run and nothing is repeated.

## 8. Outputs

Everything is written outside both dataset folders.

| file | contents |
|---|---|
| `reports/phase0/telehandler/raw.jsonl` | one line per request: crop id, arm, verdict, confidence, checklist, `seen_class`, `reason`, prompt hash, usage |
| `reports/phase0/telehandler/scores.json` | all rates, per arm, per split, per source |
| `reports/phase0/telehandler/curve.csv` | dial sweep: threshold, coverage, false accept, false reject, touches |
| `reports/phase0/telehandler/review_queue.csv` | the crops a human would have had to touch |
| `reports/phase0/telehandler/inspect/` | contact sheets: every false accept, plus a sample of `uncertain` |
| `reports/phase0/telehandler/false_accepts_by_category.csv` | false-accept clusters keyed on `seen_class`, with counts |
| `reports/phase0/telehandler/REPORT.md` | the one-page verdict |

Raw JSONL is kept so every number can be recomputed from scratch.

## 9. Scoring

### 9.1 Verdicts

`uncertain` is a **deferral, not a third class**. It is never counted as wrong.

| human | model | counted as |
|---|---|---|
| bad | good | **false accept** — the dangerous one |
| good | bad | **false reject** — throws a crop away |
| either | uncertain | human touch |
| any | correct | correct |

Three-class accuracy is not reported. It would reward a model for being unsure.

`uncertain` is split by cause: **unusable crop** (blurry, half-cut) vs **class ambiguity**
(possibly the wrong vehicle). Different causes, different human actions.

### 9.2 Rates — every one with a denominator and a Wilson 95% interval

| metric | definition |
|---|---|
| false accept | bad crops called `good` ÷ all bad crops |
| false reject | good crops called `bad` ÷ all good crops |
| flag rate | `uncertain` ÷ all crops |
| coverage | 1 − flag rate |
| touches | flag rate + (wrong auto-accepts ÷ all crops) |

`touches` is the point of the whole exercise: human decisions needed per crop, against a baseline
of 1.0 (no model). A model that answers `uncertain` to everything scores **1.0** — identical to
doing nothing. It cannot win by abstaining.

### 9.3 The trivial baselines appear as rows

`always good`, `always bad`, `always uncertain`. If the model does not beat them visibly, there
is nothing to report.

## 10. The dial

The model returns a confidence. That confidence is **miscalibrated** — the old lenient prompt
produced 0.85-confidence false positives. So it is measured, not trusted.

Procedure:

1. Sort working-set crops by confidence, descending.
2. At each threshold, compute cumulative false accept, false reject, flag rate.
3. Plot the whole curve. Do not look at a single point.

The dial position is **found from the data** and recorded with the run. It is not chosen in
advance, and it is not copied to another class — a different class will need its own.

## 11. The bar — pre-registered, before any result exists

Two different things, often confused:

- the **dial** is found from the data;
- the **bar** is decided now, by you, because it is a business judgement.

| verdict | condition, at some single dial setting |
|---|---|
| **PASS** | false accept ≤ 1% **and** touches ≤ 30% of crops |
| **MARGINAL** | false accept ≤ 1% only at touches 30–50% |
| **FAIL** | nothing under 50% touches at ≤ 1% false accept |

`PASS` means: handle 70%+ of crops with no human, and leak at most 1 in 100 bad crops.

The curve is also reported at 2% and 3% false accept, so the trade is visible. Those are **not**
decision lines — 1% is.

### 11.1 The sealed box

The dial is set on the working set. The sealed box is then opened once at that dial setting.

| sealed result | reading |
|---|---|
| close to the working numbers | the dial is real → the verdict stands |
| false accept above 2× the working figure **and** above 2% | overfit → verdict downgraded one level |
| flag rate more than 10 points above the working figure | overfit → verdict downgraded one level |

Honest limit, stated up front: **~274 crops cannot certify 1%.** They can detect gross
overfitting and nothing finer. The number quoted in the report is the working-set number,
labelled *provisional*; the sealed box is the sanity check on it.

When a second class is run later and the same definition shape works, that is the confirmation.
Not before.

## 12. The report

`REPORT.md`, one page, in this order:

1. **Verdict** — PASS / MARGINAL / FAIL, and the numbers behind it.
2. **The curve** — the table, all rows, no cherry-picking.
3. **Arm A vs arm B** — did the examples earn their tokens?
4. **Twins vs strict** — how much was memory rather than judgement?
5. **Baselines** — always-good, always-bad, always-uncertain.
6. **False accepts by category** — counts, not just a rate: *"17 of 23 were forklifts."* This is
   the section that changes the definition.
7. **What this could not conclude** — the sample-size limit, the single scene, the single site.
8. **Integrity** — every exclusion, every dropped box, with counts.

No claim without pasted console output behind it.

## 13. Rules that hold throughout

- One class per run. No pooling, no averaging across classes.
- Human labels never appear in a prompt, a filename, a directory name, or a server log line.
- Nothing is written inside either dataset folder.
- No upload of images anywhere except the declared inference server.
- Every reported rate carries numerator, denominator, and a 95% interval.
- `unjudged` is never counted as disagreement or as agreement.
- The sealed box opens once.

## 14. Out of scope

- Grouping, dedup, and label propagation (Experiment 01).
- Phase 2 execution against unlabelled inference data.
- The mixer class.
- Any training or fine-tuning.
- Lean-first review and group review — those are Phase 1 workload features, and they spend the
  curve this plan produces; they do not change it.

## 15. Open items before implementation

| # | item | owner |
|---|---|---|
| 1 | Approve the telehandler class definition once drafted (§4) | you |
| 2 | Confirm the bar in §11 — 30% / 50% thresholds | you |
| 3 | Server go-ahead: vLLM on **GPUs 1,2** (tp=2), port 9013 | you (given in principle) |
| 4 | Fix `CONTEXT.md` (`flag` → `uncertain`) and the `classes.yaml` vocabulary block | me, on approval |
| 5 | Add the telehandler entry to `classes.yaml` | me, after §4 |

No code is written until 1–3 are settled.

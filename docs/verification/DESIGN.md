# Design — crop verification pipeline (draft for review)

Status: **proposal, not implemented.** No pipeline script has been written or run, and no
inference or training was started. `configs/classes.yaml` exists as a reviewable draft;
everything else here is a plan. Review it with `FINDINGS.md` and `RUNBOOK.md`, edit, then
implement.

---

## 1. Where the verifier sits in the real workflow

1. Humans annotate a few images per class → training / val / test for the **custom detector**.
2. The custom detector auto-annotates the rest of the day's frames → crops + a class claim
   per box.
3. **Qwen3-VL verifies each claim** → `good` / `bad` / `flag`.
4. Humans review only the `flag` set.
5. Accepted `good` / `bad` crops flow back into the dataset.

So the verifier is an **auditor of the detector's claims**, not a classifier. Its output
decides what enters the dataset without a human looking.

The metric that matters is therefore **false-accept rate** (bad crop accepted as `good`),
not headline accuracy. A false reject costs one discarded crop; a false accept teaches
the detector the wrong thing.

---

## 2. Decisions (as agreed in conversation)

| # | Decision | Status |
|---|---|---|
| D1 | Prompt asks "does this crop clearly show a `<class>`?" — **no detector claim, no detector confidence** in the default path | agreed |
| D2 | Keep a second "production mode" that includes the claim + score, for a one-time comparison (needed later at 21 classes) | proposed |
| D3 | Three-way verdict: `good` / `bad` / `flag` (+ a `lean` field when flagged) | agreed |
| D4 | Never bulk-resize. Send original bytes. Resize only a single image that would exceed context, and log it | agreed |
| D5 | `unjudged` is a valid label state: verdicts produced, **not scored** | agreed |
| D6 | Per-class definition file; prompt generated from it. Mixer only for now | agreed |
| D7 | Upload to server is a **separate, user-triggered step** that prints the file list and waits | agreed (my recommendation) |
| D8 | Only crops are uploaded. `annotations.json`, `labels/`, `images/` never leave the local machine | agreed — **AMENDED 2026-11-15**, see §2.1 |
| D9 | The server-side job has no labels and no key file | agreed |
| D10 | Report both the all-419 number and the 386-crop clean number | proposed |
| D11 | Server copy of the dataset (with labels) should be removed | proposed — needs confirmation |
| D12 | No group split for a single frozen-prompt run; revisit when prompt tuning or few-shot starts | proposed |

### 2.1 D8 — amended 2026-11-15 (owner)

The **audit** job (this document) still uploads only crops. The **annotation** job —
the VLM producing the label set for a frame from the image alone
(`docs/superpowers/specs/2026-11-13-vlm-whole-frame-annotation-design.md`) — cannot
work on crops, because it has to *find* the objects. It therefore sends whole
frames, or frame tiles, to the inference box.

**Amended D8:**

> The **audit** job uploads only crops. The **annotation** job may upload whole
> frames or frame tiles **to the on-premises inference box only**
> (`192.168.55.23`, GPUs 1–2) and to nowhere else. `annotations.json`, `labels/`,
> and every verdict, score and label **never leave the local machine** — replies
> come back, and the label join happens locally, after the replies exist.
> **D9 is unchanged and absolute: the server never has the answer key.**

Two consequences recorded on 2026-11-15:

- **The owner's concern was the labels, not the pixels.** D9 already covers that,
  and the two were conflated in the original wording. The split is now explicit:
  the *key* never leaves; the *pixels* may go to our own box.
- **Copies are pixels only.** If frames are ever copied to the server instead of
  sent in the request, what is copied is the image files — never `annotations.json`
  and never `labels/`. The join still happens on the local machine.

---

## 3. Architecture

```
LOCAL                                             SERVER  ~/verify_jobs/<run_id>/
──────────────────────────────────────────        ────────────────────────────────
annotations.json ─┐
crops/            ├─ stage.py ──► staging/<id>.jpg      staging/<id>.jpg
configs/classes.yaml             key.sealed.json        staged_verify.py
                                 (never uploaded)       predictions.jsonl
                                        │                      │
                                        └──── score.py ◄───────┘ (scp back)
                                                  │
                                            scores.json + console
```

Properties:

- The model only ever sees image bytes + the class question.
- The server never has the answer key.
- `staged_verify.py` never imports the key.
- Every row records `prompt_sha` and `model_id`, so a prompt edit visibly invalidates a run.
- `predictions.jsonl` is append-only and resumable (skip ids already present).

---

## 4. Components to build

### 4.1 `configs/classes.yaml`

**Written** (draft for review) — see `configs/classes.yaml`. It holds the per-class spec,
the prompt template, the flag rules, the placeholder thresholds and the measured crop
profile, so adding a class is adding one entry. Shape:

```yaml
classes:
  concrete_mixer_truck:
    display_name: Concrete Mixer Truck
    must_have: a large rotating mixing drum mounted on the chassis   # prose, may wrap
    accept: [drum visible from any angle, rear opening counts, ...]
    reject: [pump boom, flat/tipping body, crane, non-vehicle, ...]
    confusable: [concrete_pump_truck, dump_truck, road_roller, mobile_crane]
    checklist: [...]            # becomes prompt lines + JSON keys
    checklist_aliases: {...}    # maps class keys onto the generic flag-rule keys
    label_counts: {...}         # human labels, for manifest sanity checks only
```

Supporting top-level blocks in the same file: `templates.verification_prompt` (the exact
text the model sees), `templates.claim_prefix` (mode B only), `flag_rules` (each marked
`proposed: true|false`), `thresholds` (explicitly uncalibrated placeholders),
`box_area_buckets_px2`, and `runtime` (endpoint, model, token limits, workers).

Because the prompt is rendered from this file and then hashed, any edit here changes
`prompt_sha256` and visibly invalidates earlier results.

### 4.2 `scripts/stage.py` (local)

Input: dataset dir, class, optional status filter, optional `--honest` flag.
Output: `runs/<run_id>/staging/<12-hex>.jpg` + `runs/<run_id>/key.sealed.json`.

Rules:

- flat staging dir, opaque IDs, seeded shuffle;
- **copy original bytes** (no PIL decode, no re-encode);
- sha256 per file;
- key row: `id, crop_path, status, source, group, sha256, box_xyxy, box_area_px`;
- `unjudged` is kept as `unjudged`;
- `--honest` excludes the 32 contaminated crops (list in `contaminated-crops.txt`);
- prints a manifest summary (count, MB, label mix, source mix) before writing anything.

### 4.3 `scripts/send_staged.ps1` (local, manual step)

- tars `staging/` + `staged_verify.py` into one archive;
- prints: file count, archive size, server target dir, the exact `scp` command;
- **waits for Enter**;
- one `scp`, one SSH to untar and start the job under `nohup`;
- prints how to poll progress (a log file, not SSH polling).

### 4.4 `scripts/staged_verify.py` (server-side, stdlib only)

- `urllib`, `base64`, `json`, `hashlib`, `pathlib` — no third-party imports;
- posts to `http://127.0.0.1:9013/v1/chat/completions`;
- one row per image: `id, verdict, lean, confidence, seen_class, checklist, reason,
  prompt_tokens, completion_tokens, latency_s, resized, error`;
- resumes by skipping ids already in `predictions.jsonl`;
- `--workers 1..4` (server `--max-num-seqs 32`);
- never opens a key file (none exists on the server).

### 4.5 `scripts/score.py` (local)

Joins `predictions.jsonl` + `key.sealed.json`; prints aggregates only.

---

## 5. Prompt v2 (draft, mixer)

Generated from `classes.yaml`. No detector claim, no detector score.

```
You are auditing one crop from an automatic construction-site detector.
The target class is: {display_name}.
Definition: {must_have}.
Accept: {accept}.
Reject: {reject}.
Common confusions: {confusable}.

Answer the checklist first, then the verdict.

Checklist (answer each exactly yes / no / unsure):
  drum_visible      - is a large rotating mixing drum visible on the vehicle?
  boom_present      - is there a pump/boom arm?
  tipping_body      - is there a dump/tipper body?
  flat_bed          - is it a flat bed or chassis only?
  crop_quality      - clear / partial / unrecognizable

Verdict:
  "good"  - clearly and unambiguously a {display_name}
  "bad"   - clearly not a {display_name} (other vehicle type, non-vehicle,
            unrecognizable fragment, main object cut off)
  "flag"  - you cannot decide from this crop

Respond as JSON only:
{
  "checklist": {"drum_visible": "...", "boom_present": "...",
                "tipping_body": "...", "flat_bed": "...",
                "crop_quality": "..."},
  "verdict": "good" | "bad" | "flag",
  "lean": "good" | "bad",          // required when verdict is "flag"
  "seen_class": "what you actually see, or null",
  "confidence": 0.0-1.0,
  "reason": "one sentence"
}
```

Why the checklist: it makes the answer auditable ("no drum visible" + `good` is a
contradiction you can catch), and it gives the flag rule something concrete to fire on
instead of trusting self-reported confidence, which is known to be miscalibrated here
(0.85-confidence false positives were observed under the old lenient prompt).

Mode A (comparison only) prepends:
`The detector claimed this crop is a {class} with confidence {score}.`
Run it once on a subset to measure the anchor's cost, not as the default.

---

## 6. Scoring definitions

Let `P` = prediction, `T` = human truth, `flag` = deferred.

| Metric | Definition |
|---|---|
| Validity accuracy | `P == T` over non-flag rows |
| **False-accept rate** | `P(good \| T=bad)` — the dangerous one |
| False-reject rate | `P(bad \| T=good)` |
| Precision of good | `P(T=good \| P=good)` |
| Coverage | `1 − flag_rate` |
| Flag rate | share of rows deferred to a human |
| Errors caught by flag | errors among flagged ÷ all errors |
| Confident-wrong | wrong with confidence ≥ 0.8 (and ≥ 0.9) |
| Calibration | reliability bins + ECE over confidence |
| Breakdowns | per source (dump/inf), per box-area bucket, per seen_class |
| Unjudged | verdict distribution only; not scored |

Box-area buckets (px²): `<10k`, `10k–50k`, `50k–200k`, `>200k`.

Report all-419 **and** the clean subset (386) side by side.

---

## 7. File/run layout

```
runs/<run_id>/
  staging/<id>.jpg
  key.sealed.json          # local only
  predictions.jsonl        # comes back from the server
  scores.json
  run.json                 # prompt_sha, model_id, params, timestamps, seed
```

Suggested `run_id`: `mixer_<yyyymmdd>_<seed>`.

---

## 8. Explicitly out of scope for now

- `ask.py` / `ask.bat` free-form Q&A (deferred by the user until tuning is done)
- few-shot exemplars (revisit only after the checklist prompt plateaus)
- fine-tuning
- other classes (schema supports them; only mixer is configured)
- any actual inference run or training run
- **SAHI / sliced inference** — that is a *detector-side* technique for finding small
  objects in huge frames. The verifier already receives the detector's crops, so there is
  nothing to slice. Revisit only if the custom detector misses small mixers in the 15k-px
  frames, as a separate detector experiment.

---

## 9. Open questions for review

**Already answered in conversation (2026-11-07) — do not re-ask:**

- Only `concrete_mixer_truck` is in scope; other classes come later as `classes.yaml`
  entries.
- The 10 `unjudged` crops **are** included as "model opinion, not scored".
- No group split for a single frozen-prompt run (cost measured: 6 extra crops, i.e.
  frame-level clean set is 380 instead of 386 — see `FINDINGS.md` §4).
- Upload is a **separate step the user triggers**; the script prints the file list and
  waits.
- Never bulk-resize. Original bytes only; a single oversized crop may be shrunk only if
  it would overrun the context, and it must be logged.
- No few-shot exemplars for now; a structured checklist comes first.

**Still open:**

1. **Delete the server dataset copy?** `~/auto-annotate/dataset/…` = 749 MB and contains
   labels. Proposed, not performed. Needs an explicit go-ahead (`RUNBOOK.md` §6).
2. **Headline number** — 386 clean crops as the headline, all 419 as context, 380
   frame-clean as a footnote? (This is my recommendation.)
3. **`lean` field** — keep it, or is `flag` alone enough? It costs ~5 output tokens and
   makes the review queue sortable, so I would keep it.
4. **Mode A comparison** (detector claim in the prompt) — run it once on the 20-crop
   subset to quantify the anchoring, or skip it entirely until a second class exists?
5. **Box-area buckets** — the proposed `<10k / 10k–50k / 50k–200k / >200k` px² split is
   reasonable for the mixer set (5 / 169 / 182 / 62 crops = 1% / 40% / 44% / 15%) but puts
   72% of telehandler crops in a single bucket (141 / 829 / 166 / 15). Revisit before the
   second class, or bucket per class from that class's own quantiles.
6. **Retry rows** — should `predictions.jsonl` write one row per request or one per
   retry (append-on-success only)? Append-on-success makes resume trivial; a separate
   `attempts.jsonl` preserves failure counts.

# Experiment plan — person crop verification (path 1)

**Scope:** crop verification only. The VLM is given one person crop and decides whether it is `good` or `bad`. Whole-frame annotation (drawing boxes) and model comparison (running the same test on other models) are **separate paths** and are not part of this plan.

## Where we actually are

- The 17 November person work was a **full-frame stress test** (path 2): 20 frames, 576 people, recall 85.8% tight / 95.5% seen. It did not verify crops and has no bearing on this plan.
- **No person crop verification run has ever happened.** The person dataset has 604 human-verified `bad` crops, 10,238 `good`, and 5,921 `unjudged`.
- `scripts/verify_crops.py` works end-to-end but its default prompt is **hard-coded to concrete mixer trucks** (it asks for a rotating drum). It needs a person prompt before any run.

## Decisions carried into this plan

| Decision | Settled answer |
|---|---|
| States | `good` / `bad` / `unjudged` only; each entry annotated and verified by one person |
| Test set | 300 `bad` + 100 `good` person crops, fresh, with a documented exclusion list |
| Questionnaire | Does not gate the plan; its answers feed the class definition |
| Feature question | A/B against the current prompt on the same test set |
| Calibration | Reliability curve and Wilson intervals; two ledgers (development vs field) |
| Classifier / model swap | Separate paths — explicitly out of scope here |

## Steps, in order

**0. Define the person class.** Draft a short written definition (what counts as a person in a crop, what counts as a fragment, how to treat occlusion) in `configs/classes.yaml`, get owner approval, hash-lock it. Add a `--prompt-file` option to `scripts/verify_crops.py` so the prompt is class-specific instead of mixer-specific. Nothing is sent before this is done.

**1. Build the test set.** Select 300 `bad` and 100 `good` crops from the person dataset. Exclude every frame used in the stress test (listed in `reports/stress/person/top20_u2.jsonl`) and any crop used in prompt development — write the exclusion list to disk, as with `docs/verification/contaminated-crops.txt`. Freeze the manifest and seed before the first send; labels stay local and are joined only after replies exist.

**2. Baseline run.** Start the server with `scripts/launch_gpu.ps1` (GPUS 1,2, crop window 8192), then run the strict person prompt over the frozen manifest. Send original crop bytes — no decode, no re-encode. Record raw replies, confidence, and token counts. Report false accept, false reject, and Wilson intervals; do not claim "under 1%" from a smaller sample.

**3. Feature-question A/B.** On the same crops, replace "is this a person?" with a short checklist of things the model can see, and compute the class from the answers. Score both arms against the same key. Adopt the feature question only if it meets the false-accept bar **and** does not lose recall.

**4. Calibration.** Plot a reliability curve on the held-out results and check whether the confidence dial actually concentrates errors into the human queue. Keep two ledgers: a development score for refining the prompt, and the fresh-set score for any decision.

## Failure handling (non-negotiable)

- If the server is unreachable, the run aborts and writes nothing for that crop; resume from the last completed crop.
- Release the GPU with `scripts/release_gpu.ps1`; never `pkill -f 'vllm serve'` — kill by port 9013.
- One SSH connection per operation; no polling (port-22 limiter).
- No re-tuning, no prompt edits, and no re-use of the test set after step 1 is frozen.

## Explicitly later

The web dashboard, recipe versioning, whole-frame work, the classifier benchmark, and running the person test on other models are all outside this plan. Each gets its own chat or its own document.

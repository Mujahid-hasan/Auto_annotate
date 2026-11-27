# Plan — Ticket #18: Real excavator run and decision report

**Status: PLAN ONLY. NOT EXECUTED. NOT AUTHORISED.**
Date: 2026-11-26 · Issue: [#18](https://github.com/Mujahid-hasan/Auto_annotate/issues/18) ("Ticket 7 - Real excavator run and decision report", OPEN, blocked by #12, #15, #17)
Parent spec: #11 · ADR: `docs/adr/0003-primary-and-secondary-result-tables.md`

This document answers four planning questions only: the exact dataset path/convention, the
owner go-ahead and advance announcement needed, how the safety gate is invoked, and what the
decision report must contain. It does **not** launch a GPU, contact a remote host, edit the
dashboard, or amend the spec. No preference is recorded as a spec edit.

## 0. Binding spec lines (quoted before acting)

From issue #11 (verbatim):

> "Execution is on muja's account on the GPU box only, using GPUs 1-4; GPUs 0 and 5 belong to
> another operator. Writes stay in a dedicated scratch area under that account. Every launch
> requires an explicit go-ahead from the owner, announced in advance. miraz's account, the web
> app on port 8090, and the production repositories are strictly read-only."

> "Testing uses one seam: the command-line tool with a dry-run mode against a committed
> synthetic fixture, exercised as a subprocess."

## 1. Verified live state (not taken from a handoff)

- `gh issue view 18` → OPEN, no comments, blocked by #12/#15/#17.
- `gh issue view 17` → OPEN. Implementation is already committed at HEAD `bd75470`
  ("gate GPU-box execution with announced owner go-ahead (#17)"). Open ticket ≠ unfinished code.
- `git status --short` → extensive **pre-existing, unrelated** uncommitted work across the tree.
  This plan created exactly one new file and touched none of it.
- `python -m pytest -q` → **546 passed, 1 warning** (baseline re-measured live, not quoted from a
  handoff).
- **Correction to the handoff:** the real excavator dataset **is present locally**. Found at
  `G:\Project\Insite\Auto_annotate\Datasets\excavator_all_all_20261125_163855` by read-only
  inspection: 14,874 entries / 31,032 boxes — 17,706 `good`, 4,719 `bad`, 8,607 `unjudged`, all
  class `excavator`, across 10 site/camera groups; crop files 15,802 / 4,061 / 8,607. A real run is
  still impossible: no owner go-ahead, no announced plan, and the on-disk layout does not match the
  builder convention (§2); per §8.01 no latency/VRAM ceiling or checkpoint weights are needed.
- Frozen fixtures under `tests/fixtures/model_comparison/frozen/` are byte-pinned (`text: unset`,
  last changed by `45a329c` for #12) and were not modified.

## 2. Exact dataset path and convention

**The spec does not name an absolute dataset path.** #11 says only: "The owner will download the
excavator dataset into the conventional per-class folder before any real run." The owner identified
`G:\Project\Insite\Auto_annotate\Datasets\excavator_all_all_20261125_163855\crops`; live inspection
shows the dataset **root** is its parent,
`G:\Project\Insite\Auto_annotate\Datasets\excavator_all_all_20261125_163855`, containing `classes.txt`,
`annotations.json`, `images/`, `labels/` and `crops/{good,bad,unjudged}/excavator/`.

Convention, fixed by `scripts/model_comparison/build_dataset.py` and the committed fixture
(`tests/fixtures/model_comparison/README.md`):

```
<DATASET_ROOT>/
  excavator/                       # target class folder; folder name is authoritative
    classes.txt                    # first non-empty line must be exactly "excavator"
    annotations.json               # list of {image, source, group, boxes:[...]}
                                   # each box: {key, class, status, box_xyxy}
                                   # status ∈ {good, bad, unjudged}
    crops/good/<name>.jpg          # human-verified positives
    crops/bad/<name>.jpg           # human-verified negatives
    crops/unjudged/<name>.jpg      # present but EXCLUDED from identity and split
  <sibling class folders>          # needed as the other-class negative pool
```

**Verified on-disk layout differs from that convention.** The real export is single-class and one
level flatter:

```
<EXPORT>/classes.txt               # "excavator"
<EXPORT>/annotations.json          # 31,032 boxes, all class "excavator"
<EXPORT>/images/..., labels/...
<EXPORT>/crops/good/excavator/*.jpg, crops/bad/excavator/*.jpg, crops/unjudged/excavator/*.jpg
```

So `build_dataset.py` cannot read this export as-is: it looks for
`<ROOT>/excavator/annotations.json` and `<ROOT>/excavator/classes.txt`, and it needs **sibling
class folders** to supply the other-class negative pool (other-class `good` at 1.5× positives plus
target `bad`). A normalisation step — a new dataset root with class subfolders, crop bytes copied
unchanged, plus sibling class exports from
`Datasets/{concrete_mixer_truck,front_end_loader,telehandler,person}_*/` — is a **blocked prerequisite
to implement and review**, not a licence to change the spec. Extra annotation fields (`label`,
`drawn`, `box_yolo`, `score`) are ignored by the builder; all required fields are present.

Rules that must hold: `good`/`bad` are human verdicts only; `unjudged` is counted in the audit
trail and excluded everywhere else; whole site/camera `group`s never cross train/val/test; the
negative set is the plain model-independent rule (other-class `good` at 1.5× positives + all
target-class `bad`, seed 1337), built once and then frozen; structured mixed negatives are a
separate labelled secondary ablation only.

Build step for the real data (planned, not run — PowerShell 5.1 uses `;`, not `&&`):

```
python scripts/model_comparison/build_dataset.py --class excavator --dataset-root <DATASET_ROOT> --out-dir <FRESH_FROZEN_DIR> --dry-run
```

`<FRESH_FROZEN_DIR>` must be a **new** directory (e.g. under the designated scratch area or a
new versioned local reports folder). The committed synthetic frozen artifacts are golden files
for the test seam and must never be rewritten; `build_dataset.py` already canonicalises CRLF to
LF before hashing, so the split id stays identical across checkouts.

`docs/verification/FINDINGS.md` also records a remote per-class export at
`~/auto-annotate/dataset/concrete_mixer_truck_all_all_20261103_172908/`. That account/repo is
declared read-only in #11 and in `safe_execution.py`; it is not a licence to write there. The local
excavation export above is the one the owner named; **no remote host was contacted** to check it.

## 3. Owner go-ahead and advance announcement

The safety gate is `scripts/model_comparison/safe_execution.py` (ticket #17). It is the single
authorisation entry point. **It never launches anything** — it announces, validates and records.
A chat "yes" is not the artefact the gate requires.

1. **Announce in advance (local only).** Operator runs, before any launch plan is fixed:

   ```
   python scripts/model_comparison/safe_execution.py --out-dir <LOCAL_DECISION_DIR> announce --class excavator --gpu 2 --scratch-root /home/muja/model_comparison_scratch
   ```

   Writes `go_ahead_request.json` containing `announcement_id` (sha256 of the canonical request),
   `announced_at`, `class`, `gpu_ids`, `scratch_root` and the read-only target list, and prints the
   announcement to the operator. GPU 2 is shown only as an example; GPUs 1–4 are all selectable.

2. **Owner supplies a matching go-ahead JSON file** (kept outside git), with exactly:
   `schema_version: 1`, `approved_by: "owner"`, `approved_at` **later than** `announced_at`,
   and the same `announcement_id`, `class`, `gpu_ids` and `scratch_root` as the announcement.
   Any mismatch, missing announcement, out-of-range GPU (0/5 or otherwise), or scratch path
   outside `/home/muja/model_comparison_scratch` fails closed.

3. **Check/authorise (local only).**

   ```
   python scripts/model_comparison/safe_execution.py --out-dir <LOCAL_DECISION_DIR> check --class excavator --gpu 2 --scratch-root /home/muja/model_comparison_scratch --owner-go-ahead <GO_AHEAD_JSON> --dry-run
   ```

   Writes `launch_decision.json` with `authorised: true`, `launched: false`,
   `execution_mode: "dry-run"`, `remote_contacts: []`, `remote_commands: []`, `writes: [<scratch>]`
   and the read-only list. The `sitecustomize` tripwire in
   `tests/test_model_comparison_safe_execution.py` proves no remote contact from outside the tool.

**Disclosed limit (do not imply otherwise):** `go_ahead_provenance` states owner identity is
**not cryptographically verified** — the go-ahead is a locally supplied JSON matched to an
announcement, a procedural control, not proof of identity. Cryptographic approval is new scope →
separate blocked ticket, not a spec edit.

**The `--dry-run` decision is not permission to launch.** It only records that the process was
followed. A real launch also needs the dataset path, fresh frozen artifacts, and a fresh explicit
owner go-ahead announced against the exact final plan; per §8.01 no weights root is needed (clean
linear probe from seeded random initialisation).

**Owner response in this planning turn:** "i think only gpu 1 is free on the bigbeast". This is an
execution preference / belief, **not an explicit go-ahead and not a verified GPU reading** — no
remote host was contacted. It does not amend "GPUs 1–4 selectable" (GPU 1 is inside that range);
an earlier note ("gpu 1 is underload so you might need to use the gpu 2 for now") is recorded in
`docs/handoffs/2026-11-26-gpu-selection-eventual-run.md`. Both are preferences recorded as a
blocked ticket draft in §6, not spec edits. No advance announcement was authorised, so none was
made; hold until the owner gives an explicit go-ahead against a named plan.

## 4. Real run — planned shape, not executed

`scripts/model_comparison/run_benchmark.py` currently **refuses** the real backend: for
`--backend real` without `--dry-run` it requires an existing `--checkpoint-root` and then raises
`BenchmarkError("real backbone execution is gated on the authorised run ticket; ticket #14 is
dry-run only")` (lines 740–745). Per §8.01 that requirement is superseded for this experiment:
`--checkpoint-root` must be optional/absent (clean linear probe from seeded random
initialisation). Implementing that gated real path — relaxing the checkpoint requirement while
preserving the subprocess seam, atomic writes and honest measurement disclosure — is work
**inside #18** and may start only after the owner's explicit go-ahead.

Planned invocation (illustrative; not run):

```
python scripts/model_comparison/run_benchmark.py --class excavator --frozen-dir <FRESH_FROZEN_DIR> --out-dir reports/model_comparison --dataset-root <DATASET_ROOT> --shortlist <SHORTLIST_JSON> --backend real --dry-run
```

`--checkpoint-root` is intentionally absent per §8.01: this is a clean linear probe from seeded
random initialisation, not fine-tuning from pretrained weights.

Frozen protocol to preserve: seeds 1337/1338/1339; 8 epochs; batch 64; AdamW 1e-4; weighted CE;
224 px letterbox; rotation 6°, hflip 0.5, colour jitter 0.45, blur 0.35, sharpness 0.30;
validation fraction 0.15; grouped validation fits temperature and threshold, test selects
nothing. Outputs land atomically at
`reports/model_comparison/excavator/{results.json,progress.json}` (progress labelled
"in-flight - not a scored result"). No dashboard code is edited; another chat owns the reader.

Latency/VRAM must be **measured**, never fabricated: CUDA events with synchronize after warmup
(10 warmup / 50 timed, batch 1), throughput at batch 64, `reset_peak_memory_stats` +
`max_memory_allocated` and `max_memory_reserved` as separate columns. Dry-run keeps `null` plus
`status: not_measured` and the written protocol declaration.

## 5. What the decision report must contain

Proposed artifact: `reports/model_comparison/excavator/decision.md` (path not fixed by #11; confirm
with owner before creating). It must:

- Name the winner **from the primary table only** (ADR 0003); latency and VRAM are reported
  comparatively with **no budget ceiling** (§8.01), so no winner is filtered by a threshold.
  Use split-conditional wording — "on this frozen site/camera-grouped split, with this frozen
  recipe, at these seeds" — never a universal claim.
- Carry full provenance: split id, group ids, dataset fingerprint, harness commit SHA, exact
  command, library versions, CUDA/cuDNN versions, per-row seed and initialisation (no checkpoint
  SHA-256; §8.01), estimator info, test prevalence, and the negative-set rule/seed.
- Keep primary and secondary tables **separate and separately labelled**; secondary = illustrative
  ceiling only, never merged into the ranking. Baseline row labelled "current baseline: ResNet-18"
  (not ResNet-50), with paired AP deltas against it per seed.
- Report all 21 metric columns as mean ± std over three seeds; keep thresholds and early-stop
  epochs per seed; no p-values or "significant" claims at n = 3.
- Show pinned step-AP next to prevalence (chance level), ROC-AUC as secondary, and
  precision/recall/specificity/F1/balanced accuracy/MCC at the validation-fixed threshold; pooled
  and per-site TP/FP/FN/TN; Brier and ECE with stated bin count (ECE is a diagnostic, not a
  ranking criterion).
- State latency p50/p90/p99 with warmup/flags and the throughput regime, and allocated vs reserved
  VRAM separately, and state plainly that **no latency/VRAM ceiling exists** (§8.01), so there is
  no budget-compliance threshold to report.
- Record that `unjudged` was excluded, negatives were model-independent at seed 1337, and any
  structured mixed negatives were a labelled secondary ablation. A change to the primary recipe
  is a new experiment, not an edit to this one.

## 6. Blocked items (record, do not action)

- Dataset normalisation into the builder's class-folder convention with a usable sibling-class
  negative pool — blocked prerequisite; no files were created or copied.
- Explicit owner go-ahead, announced in advance and matched by JSON — owner to supply; none given.
- Numeric latency/VRAM budget and the weights root for `--checkpoint-root` — resolved by §8.01:
  no latency/VRAM ceiling exists and no checkpoint weights are needed (clean linear probe from
  seeded random initialisation, `--checkpoint-root` optional/absent); neither is a blocker now.
- Ready-to-open ticket: "Execution preference — use GPU 1 for the first authorised excavator run
  if it is free" (blocked by #17, #18), superseding the earlier un-opened GPU-2 draft in
  `docs/handoffs/2026-11-26-gpu-selection-eventual-run.md`. Recorded here only; **no tracker ticket
  was opened**, which is a separate explicitly authorised step. GPUs 0/5 remain refused and the
  announcement must name the exact GPU actually chosen.
- Cryptographic owner approval, if required — new scope, separate blocked ticket, not a spec edit.
- scikit-learn is not installed; keep the pinned step-AP equivalent and honest disclosure in
  `metric_estimators` unless a real dependency is explicitly authorised.

## 7. Evidence for this plan-only turn

- New tests: **0** (no implementation; planning only).
- Full suite re-measured live: **546 passed, 1 warning**.
- Dataset verified read-only: 14,874 entries / 31,032 boxes / 10 groups; no remote contact.
- Commit SHA: **none** — no commit; the working tree carries unrelated work that must not be swept.
- Two-axis code review (standards + spec): **not applicable** — no code diff owned by this ticket;
  the review gate runs before a commit and there is no commit. No findings can be reported.
- No GPU launched, no remote host contacted, no dashboard edit, no spec amendment.

## 8. Addendum — 2026-11-26 continuation turn (live re-verification)

### 8.01 Owner clarifications that resolve the former blockers (same turn)

Four explicit owner corrections, recorded as decisions for this experiment only
(no edit to issue #11):

1. **No latency/VRAM ceiling exists or is wanted.** The run compares backbones;
   restricting them to a budget would defeat the purpose. Latency and VRAM are
   measured per model and reported comparatively. The decision report's
   "within budget" clause is therefore **not applicable** — state that plainly
   instead of inventing a threshold. Winner still comes from the primary table
   only, with split-conditional wording.
2. **No checkpoint weights are required.** This is a clean test: linear probing
   from seeded random initialisation, not fine-tuning from a pretrained
   checkpoint. `--checkpoint-root` must be optional/absent for this experiment;
   per-row provenance records the seed and initialisation instead of a
   checkpoint SHA. A fine-tuning arm, if ever wanted, is new scope.
3. **Target: miraz server GPU 0**, already verified idle by read-only SSH.
   Stop re-asking about this; the earlier muja/GPUs 1-4 preference is recorded
   history, not the target for this run.
4. **Cleanup is scoped to the dedicated project subfolder only.** Permitted
   path: `~/muja/<project folder>` on the miraz server — for this ticket,
   `~/muja/comparison`. Delete **that folder's contents** after the whole
   project is finished. The parent `~/muja` directory and everything else in
   it are never deleted. "Don't overload the parent" means one dedicated
   subfolder, not files scattered across `~/muja`.

### 8.02 Advance announcement made (gate extended, local only)

`safe_execution.py` was extended test-first with an explicit `--profile`
(`muja-gpus1-4` default preserved, `miraz-gpu0` added: GPU 0 only, scratch
`/home/miraz/muja/comparison`, parent `/home/miraz/muja` declared read-only).
New subprocess tests: 2, both RED→GREEN; gate suite 29 passed including the
#17 tests. Advance announcement written locally to
`.scratch/ticket-18/decision/go_ahead_request.json`: announced_at
`2026-11-26T13:40:33Z`, announcement_id
`7dcae2faf6e9fd6e7d8b208c7737cd67f4da38884d5c2ff17e7e842591a3683c`,
class excavator, profile miraz-gpu0, gpu_ids [0], scratch
`/home/miraz/muja/comparison`. **No launch.** The matching owner go-ahead JSON
is now the only authorisation artefact outstanding before a `check --dry-run`.

### 8.0 Owner scope change (same turn, explicit)

The owner subsequently wrote: *"you can use miraz gpu as well as the muja
folder in the miraz server with appropiate folder and delete after the whole
experiment finish"*. This is recorded as an **explicit owner authorisation**
that widens the resource boundary for this experiment: the `miraz@192.168.55.22`
(bigbeast) GPU and the muja working folder there may be used, in a dedicated
project subfolder (never the parent), with everything deleted when the
experiment finishes. It supersedes "miraz's account is strictly read-only"
**for this experiment only**; it does not edit issue #11 and it does not touch
the other operator's GPUs 0/5 on `megabeast` (192.168.55.23).

**Read-only availability check under this change** (one SSH, no writes/launch):
`ssh -o BatchMode=yes miraz@192.168.55.22 nvidia-smi` at 2026-11-27T00:27:16Z
returned driver 595.91.07 / CUDA 13.2, two RTX A5000 (24564 MiB each). GPU 0
is idle — 1 MiB used, 0% util, 47C, P8 — so the owner's miraz-GPU-0 target is
available. GPU 1 is held by a vLLM EngineCore (22446 MiB, 100%) and was not
touched. This is availability evidence only, not a budget, not a go-ahead.

The budget and weights sentences below were superseded by §8.01: the owner
then clarified that there is no ceiling and no checkpoint weights (clean test).
Every launch still needs an advance announcement plus a matching owner go-ahead
JSON. The gate implementation itself currently accepts only muja/GPUs 1-4 and
`/home/muja/model_comparison_scratch`; extending it to a miraz/GPU-0 profile
with a `~/muja/comparison` scratch root is local #18 work and must be done
before any announcement that names that target. No launch or remote write
occurred under this change.


Re-verified before acting; this section supersedes stale numbers above, not the
binding rules. `gh issue view 18` → still OPEN, no comments, blocked by #12
(CLOSED/COMPLETED), #15 (OPEN), #17 (OPEN). HEAD is now `74aee3c`
("feat(dashboard): add shared Editorial Grid shell and single SSE owner"), two
commits past the `bd75470` named in the earlier plan. `python -m pytest -q` run
live **before any edit** → **559 passed, 1 warning**; the earlier 546 is a stale
handoff number, not a baseline for this turn. The working tree still carries
extensive unrelated uncommitted work; only new ticket-owned files were added.

**New owner instruction (this turn, verbatim intent):** permission is now
granted to use the muja folder, on three conditions — (1) create an appropriate
**dedicated project folder**, (2) do **not overload the parent folder**, (3)
**delete everything after the whole thing is over**. This is recorded here as a
binding constraint for any future remote work; it is **not** a GPU launch
authorisation, not a weights-download authorisation, and not a numeric latency/
VRAM budget. No advance announcement was made and no remote host was contacted
in this turn, so no cleanup was required yet. When an authorised run eventually
happens, the announcement's `scratch_root` must point at the dedicated project
folder (not the parent), and its teardown must delete that folder's contents.

**Blockers re-confirmed, not resolved:** no numeric latency/VRAM budget has
owner sign-off, so the budget row stays blocked; no checkpoint weights exist and
no locally cached weights were identified, so `--checkpoint-root` has no valid
value and downloading weights remains a separate authorisation. Per the work
order the session stops at this gate: no GPU availability read, no announcement,
no `check`, no real-backend implementation, no reports/decision, no commit, and
no ticket closure.

**Read-only GPU evidence gathered (one SSH, no writes, no launch):** plain
`ssh muja@192.168.55.23 nvidia-smi` at 2026-11-27T00:16:25Z returned driver
595.91.07 / CUDA 13.2, six RTX 4000 Ada cards at 20475 MiB each. GPUs 0 and 5
are the other operator's and are refused regardless of state. On the selectable
GPUs: 1 = 15574 MiB used / 8% util, 2 = 15762 MiB / 47%, 3 = 15760 MiB / 100%,
4 = 9031 MiB / 100%. No GPU is idle, so the owner's "GPU 1 if free" preference
is **not** satisfied by this reading and no GPU has been chosen or announced.
This is availability evidence only — not a latency/VRAM budget and not a
go-ahead. `scripts/gpu_status.ps1`'s `--format=csv,noheader` query returned
"Format modifier is not recognized" on this driver; the plain `nvidia-smi`
invocation above supplied the evidence instead. No dashboard state was written.

**Local-only groundwork actually completed (no remote contact):** the five
flat exports were normalised by the new `normalise_export.py` CLI into the
dedicated scratch project folder `.scratch/ticket-18/dataset/`. Every
`annotations.json` and all crop bytes are byte-identical to the source exports
(verified file-by-file: excavator 15802/4061/8607 good/bad/unjudged, plus the
four siblings). `build_dataset.py --dry-run` wrote fresh artifacts into
`.scratch/ticket-18/frozen/`: split id
`8c545820d0e0270288c00a076c2515aa0180b2e6fb48386e5c0bf5751e9c7723`,
fingerprint `134ea7693cd634e05e863dfab75acc7cc357d71ced22f83f830e1aac7386c97e`,
17706 positives, 4719 bad, 19862 unjudged excluded, 11 whole site/camera groups
assigned disjointly (7 train / 2 val / 2 test). The committed synthetic frozen
fixtures were not touched. Two new subprocess-seam tests cover unjudged
exclusion and disjoint-group/negative-pool behaviour on the synthetic flat
fixture; full-suite result and unrelated failures are reported in the handoff,
not claimed here.

**Newly disclosed data limitation (not a spec edit):** the plain negative rule
requests 1.5 × 17706 = 26559 other-class good boxes, but the four sibling
exports contain only 11365 judged-good candidates, so the builder selected all
11365 and fell 15194 short of the nominal rule. Any future decision report must
state this explicitly rather than implying a full 1.5× pool. This is a property
of the data available locally, not a reason to change the frozen recipe.


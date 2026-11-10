# 07 — Staging + 75/25 image-level split

**What to build:** opaque, label-free working and held-back sets for the mixer:
75% working / 25% sealed by image, spent crops excluded, collisions kept on one
side, eligibility hash locked. The held-back side stays label-free and UNREAD
by every tuning ticket until ticket 14 opens it.

**Blocked by:** 04, 06

**Status:** in-progress (implemented; all criteria proven below; awaiting owner commit)

- [x] TDD: failing tests first for split arithmetic — image-level assignment,
      75/25 ratio within rounding (documented), colliding basenames on the same
      side, spent-set exclusion, deterministic seed. Then implement until green.
      Paste test summary.
- [x] Split sizes computed from ticket 04's pool; arithmetic pasted. Seed recorded.
- [x] Staged filenames and both manifests contain ZERO label tokens — automated
      scan, output pasted. Labels join locally only after replies exist.
- [x] Eligible box-id set sha256 recorded in `split.json` (Phase 0 pattern).
- [x] Verify mode re-proves every invariant from the committed artifacts alone
      (no dataset reads needed beyond source-crop existence); paste its output.
- [x] Held-back manifest carries no labels and no verdicts. From this ticket
      until ticket 14, no ticket may read held-back label information — index.md
      rule R5.
- [x] Nothing written inside the dataset folder.
- [x] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `07:`.

## Implementation

`scripts/stage_split.py` (new). Consumes the COMMITTED ticket-04/05 artifacts
(`preflight.json`, `spent_set.json` + sha256 lock) — never re-derives
eligibility from annotations. Split math is IMPORTED from `scripts/stage.py`
(`split_units`, `split_by_image`, `assert_split`, `allocate_crop_ids`,
`assert_label_free`, `stage_file`) — no duplicated math. Both sides staged
opaque: `staged/` + `staged_held/` (gitignored), `manifest_working.jsonl` +
`manifest_held.jsonl` (identical label-free schema: crop_id, file, sha256,
bytes, width, height), `mapping_working.json` (LOCAL join, working side only).
NO held-back mapping exists — ticket 14 re-derives identity from the recorded
seed + algorithm and joins labels locally after replies (Phase 0 pattern,
plan §6 structural hygiene). Re-staging is refused once `split.json` exists.
Hash locks are over canonical LF bytes (CRLF-normalized = git blob), so the
check is checkout-independent. Orchestrator: `STAGES["staging-split"]` wired,
produces `(split.json, manifest_working.jsonl, manifest_held.jsonl)`,
no server management.

## Spent-set lock correction (owner-approved 2026-11-10, before staging)

The `spent_set.sha256` recorded in ticket 05 (`ba300622...`) never matched the
committed file: it is the hash of the 63-id draft list (compact JSON, all
screened crops). The committed `spent_set.json` holds the 58 eligible ids in a
`{"crops": [...]}` wrapper; git proves the blob unchanged since `abb5cd2`
(`1dad02b3...` then and now). The 5-id difference is exactly the contaminated
tiles 1, 2, 4, 10, 14 (already excluded by preflight; see the definition doc's
screening record note). Owner chose "re-record correct hash": `spent_set.sha256`
now holds `1dad02b3f891a48258c32bfc93aa4db229b4557693fa281fefdb6b80156080ce`,
and `stage_split.py` verifies it fail-closed on every run and in verify mode.

## Evidence

### 1. TDD — red then green

Tests written first (`tests/test_stage_split.py`, 12 tests): collection error
while `stage_split` did not exist (red), then:

```
$ python -m pytest tests/test_stage_split.py -q
............                                                             [100%]
12 passed in 0.99s

$ python -m pytest tests/ -q
........................................................................ [ 59%]
.................................................                        [100%]
121 passed in 10.61s
```

Coverage: spent exclusion + sha lock fail-closed, spent-outside-eligible
refusal, eligibility sha order-independence, image-level assignment, 75/25
within whole-unit rounding, deterministic seed (same seed identical, different
seed differs), colliding basenames same side across 5 seeds, label-scan leak
detection, end-to-end stage+verify round trip, verify without the dataset
(committed artifacts alone), tampered-byte detection, split-drift detection,
re-stage refusal, orchestrator wiring contract.

### 2. Split arithmetic (independent fallback command, real data)

Seed `20261110` pre-registered as the script default before the first run.

```
$ python scripts/stage_split.py --class concrete_mixer_truck
=== Staging + split: concrete_mixer_truck ===
preflight eligible    :   386 boxes
spent (ticket 05)     :    58 boxes  (sha256 1dad02b3f891a482... verified)
split pool            : 386 - 58 = 328 boxes / 171 images
seed                  : 20261110
target held back      : round(328 x 0.25) = 82 boxes
working               :   246 boxes / 124 images
held back             :    82 boxes / 47 images (deviation +0)
held-back share       : 0.2500
basename units        : 171 (0 multi-image units live in the pool)
eligible box-id sha256: 33c1f418396aeb0ff9c6723b33f4775b32276b7afb0680d6b9b92dfe8a7c9be4
label tokens          : 0 in 328 staged names and 328 manifest records
wrote                 : G:\Project\Insite\Auto_annotate\reports\confirmation\concrete_mixer_truck
```

Exactly 75/25 by box count (246/82), split by IMAGE (124/47 images). The
dataset's one basename collision was a crop-path collision already excluded by
ticket 04, so no multi-image stem unit survives into the pool; the same-side
rule is nonetheless enforced and unit-tested.

### 3. Verify mode — 22 checks from committed artifacts

```
$ python scripts/stage_split.py --class concrete_mixer_truck --verify
=== Verify staging + split: concrete_mixer_truck ===
OK  spent set hash lock holds - 1dad02b3f891a48258c32bfc93aa4db229b4557693fa281fefdb6b80156080ce
OK  preflight hash lock holds
OK  input counts match the record - 386 eligible - 58 spent
OK  pool size and eligibility sha256 match split.json - 328 boxes
OK  recorded seed reproduces the split - 246 working / 82 held back
OK  whole-image units, colliding basenames on one side - assert_split passed
OK  75/25 within whole-image rounding - target 82, achieved 82, largest unit 7 boxes
OK  manifest_working.jsonl uses the label-free schema - 246 records
OK  manifest_held.jsonl uses the label-free schema - 82 records
OK  manifest ids partition the pool exactly - 246 + 82 = 328
OK  manifest sizes match split.json
OK  staged names and both manifests carry no label - 328 names scanned
OK  split.json itself carries no label token
OK  staged filenames match the manifest
OK  staged bytes, hashes and sizes match the manifest - 246 files
OK  staged_held filenames match the manifest
OK  staged_held bytes, hashes and sizes match the manifest - 82 files
OK  working mapping covers the working set exactly once
OK  working mapping identity reconciles with the preflight
OK  working mapping images are exactly the split's working images
OK  no held-back mapping or label file exists
OK  source crops resolve on disk (only permitted dataset read) - 328 paths

VERIFY OK: 22 checks, all real output above.
```

The end-to-end test additionally proves verify passes with the dataset folder
deleted (`verify(out, dataset_dir=None)`) — committed artifacts alone suffice;
source-crop existence is the only permitted dataset read and is skipped when
the dataset is absent.

### 4. Held-back hygiene (R5)

`manifest_held.jsonl` carries the bytes-metadata schema only — no status, no
verdict, no box identity. No `mapping_held*` file exists (verify checks). No
held-back crop id appears in the working manifest or mapping (tested). The
held-back staged bytes sit in gitignored `staged_held/`; no tuning ticket reads
them. Labels join only via ticket 14's opening script, locally, after replies.

### 5. Nothing written inside the dataset folder

`assert_outside_dataset` guards every run; all outputs landed under
`reports/confirmation/concrete_mixer_truck/`. `git check-ignore` confirms
`staged/` and `staged_held/` are ignored; manifests, mapping and split.json
are tracked.

### 6. Orchestrator plug-in — dry exercise (fresh dir mixer-dry07)

```
$ python scripts/orchestrator.py run --class concrete_mixer_truck --dry --out-dir reports/confirmation/mixer-dry07
Orchestrator start: class=concrete_mixer_truck dry=True frozen_setup=False
DRY: stage preflight simulated (ticket 04; no sends)
DRY: stage design-screening simulated (ticket 05; no sends)
PAUSED at gate 01-design-screening (ticket 05): ... exit=3

(hand-filled answers.txt: "yes, every screened crop is recorded as spent (dry exercise)" / "none")

$ python scripts/orchestrator.py resume --class concrete_mixer_truck --dry --out-dir reports/confirmation/mixer-dry07
Gate 01-design-screening: answers ingested verbatim.
DRY: stage definition simulated (ticket 06; no sends)
PAUSED at gate 02-definition (ticket 06): ... exit=3

(hand-filled answers.txt: "approved (dry exercise)" / "none")

$ python scripts/orchestrator.py resume --class concrete_mixer_truck --dry --out-dir reports/confirmation/mixer-dry07
Gate 02-definition: answers ingested verbatim.
DRY: stage staging-split simulated (ticket 07; no sends)
DRY: stage dry-run simulated (ticket 08; no sends)
DRY: stage discovery simulated (ticket 09; no sends)
DRY: stage measurement simulated (ticket 10; no sends)
DRY: stage score simulated (ticket 11; no sends)
PAUSED at gate 03-round-1 (ticket 12): ... exit=3

$ python scripts/orchestrator.py status --class concrete_mixer_truck --out-dir reports/confirmation/mixer-dry07
status=blocked-on-owner step=10/18
  ...
  staging-split        simulated
  ...
```

The state machine walks through the wired ticket-07 stage and pauses only at
the next human gate. Dry never invokes stages (ticket-03 invariant), so no
sends and no server. The independent fallback command above resolves every
criterion on the real data without the orchestrator.

### 7. Re-stage refusal (split is locked)

```
$ python scripts/stage_split.py --class concrete_mixer_truck
STAGE FAILURE: already staged: split.json exists. The split is locked; use --verify. Nothing was overwritten.
refusal exit=1
```

No server was started in this ticket; no GPU proof required (R6 applies to
tickets that start the server). No sends of any kind.
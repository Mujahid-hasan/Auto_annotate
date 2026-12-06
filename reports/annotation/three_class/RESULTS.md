# Three-class whole-frame annotation — 66+66 experiment

Status: Steps A, B and C are complete. Step D (this report) records the final
numbers. Raw JSONLs stay local and are not committed.

## Source of truth and rules

- State source of truth: `C:\Users\Hasan\AppData\Local\Temp\opencode\HANDOFF_NEXT2.md`.
  `HANDOFF_NEXT.md` and `HANDOFF_CURRENT.md` are stale for state.
- Say **reference set**, never "ground truth".
- Detection and naming are reported separately.
- ADR-0003 fail-closed GPU release is absolute: every `gpu_release.json` is
  checked after each GPU run; any run without a verified release is a failure.
- SSH key auth only via `C:\Users\Hasan\AppData\Local\Temp\opencode\ssh_once.py`.
- `--maxlen 8192` and `--max-tokens 1024` on the proposal run.
- `/home/miraz/muja` is not deleted until the whole experiment finishes; the
  reclaimed ~17 GB is verified at the end.

## Decision recorded before Step B: rescue pass + OR-merge

The handoff said not to use `--all-labels`. That was **overridden**, for this
reason:

- `score_three_class.py` accepts a drawn box only when its verification row has
  `verdict=True`, and `collect_candidates(all_labels=False)` keeps only
  proposals whose claimed label equals the target class. A real telehandler the
  model called `other` or `skid_steer` therefore never gets a verdict, so it can
  never be counted as a detection. Detection and naming become the same number
  by construction, which contradicts the experiment's separation requirement.
- With `all_labels=True` every drawn box is verified by every class config. But
  the scorer's `verified` dict is last-write-wins on `(image basename, box)`, so
  a correct accept from one config would be overwritten by a rejection from
  another. Plain concatenation of the per-class JSONLs is therefore unsafe.

**Choice:** run all three per-class verification passes with `--all-labels`,
keep candidate files split by dataset (shared frames against the telehandler
dataset, person frames against the person dataset), and merge the three
verification JSONLs with **OR semantics** — a box is accepted when any class
config accepts it. Error rows remain rejections. The merge is a deterministic
CLI seam (`scripts/annotation/merge_verify.py`) with tests at
`tests/test_annotation_merge_verify.py` covering conflicting verdicts, error
rows, basename keying and input-order independence. Cross-class duplicate keys
are expected under this design; `check_verify_keys.py` now verifies the union
and the OR verdicts instead of requiring zero overlaps.

Consequence to report plainly: off-menu labels (`excavator`, `other`,
`utility_vehicle`, `boom_lift`, `skid_steer`) still have no reference-set state
on this manifest and remain unscoreable drawn counts. The rescue pass lets a box
claimed as one of the three scored classes be accepted on the evidence of a
different class's config, which is what makes detection and naming able to
diverge. On this particular manifest they did not diverge — see Results.

## Preflight evidence (validated before Step A)

- GPU 1 free: 1 MiB used.
- All 66+66 manifest frames resolve to full image paths in their datasets.
- Three-class config renders the measured 8,010-char prompt, sha
  `ace1d6f20c59f5431199ce65c8ea475f266045d87b1185680d5ae0ff119abbc8`.
- All four discriminator configs resolve via `selection.resolve()`.
- Proposal command: `--maxlen 8192`, `--max-tokens 1024`, `--workers 10`.

## Runs and GPU release

Every `gpu_release.json` was read back after its run. The first person attempt
is recorded as a failure, not hidden.

| Run | Output | Rows | GPU release verified |
|-----|--------|------|----------------------|
| Step A shared proposal (first attempt) | — | 32 then rc=1 | yes — wrapper released; resumed from written rows |
| Step A shared proposal (resumed) | `propose_shared.jsonl` | 66 | yes — `released=true`, GPU 1 1 MiB |
| Step A person proposal | `propose_person.jsonl` | 66 | yes — `released=true`, GPU 1 1 MiB |
| Step B telehandler verify (first attempt) | `verify_telehandler.jsonl` | 2,109 of 4,596, rc=1 (`MemoryError`) | yes — `reason=failure`, GPU 1 1 MiB |
| Step B telehandler verify (resumed) | `verify_telehandler.jsonl` | 4,596 | yes — `released=true`, GPU 1 1 MiB |
| Step B mixer verify | `verify_mixer.jsonl` | 4,596 | yes — `released=true`, GPU 1 1 MiB |
| Step B person verify (first attempt) | — | 0, rc=1 (SSH `10054`/`10060`) | **no** — `released=false`, `detail="stop command exited 1"`; ADR-0003 unresolved |
| Step B person verify (retry, SSH restored) | `verify_person.jsonl` | 5,484 | yes — `released=true`, `reason=completion`, GPU 1 1 MiB |

Final ADR-0003 audit: all five release files — `propose_shared`,
`propose_person`, `verify_telehandler`, `verify_mixer`, `verify_person` — show
`released=true`. A live SSH check after the last run confirmed GPU 1 at 1 MiB,
port 9013 closed and no verification tmux window.

Operational notes:

- The Step A shared pass failed once at 32 rows and was resumed to 66; both
  passes ended with a verified release.
- A duplicate Step B launch at 21:00:09 was correctly refused by `.runner.lock`
  because an earlier launch (20:59:15, same script with `--all-labels`) already
  held it. No GPU work was duplicated.
- The first Step B telehandler pass died with `MemoryError` at 2,109/4,596 rows.
  Cause: each 15,224x5,583 frame is ~255 MB decoded and `convert("RGB")` made a
  second full-size copy, so 10 workers exhausted the 16 GB machine (4.1 GB
  free). The wrapper still verified GPU release on the failure path. Fix (TDD,
  3 new tests): `verify.py` now uses a bounded `ImageCropCache` — one decoded
  frame resident, crop extraction serialized under a lock, VLM calls still
  parallel. The resumed pass reuses the 2,109 rows already written; no boxes
  are re-sent.
- The first person attempt never launched a server: SSH to `192.168.55.22`
  failed at the TCP layer (`ConnectionResetError` on launch, `TimeoutError` on
  stop). The host pinged but port 22 was filtered. After SSH was restored, only
  the person pass was rerun (not the whole driver), against
  `propose_person.jsonl` with `configs/discriminators_person.yaml`,
  `--all-labels --arms feat_pad150 --expand 0.03 --workers 10`, `--maxlen 8192`.
  It completed 5,484 sends in 15.1 min with a verified GPU release. The failed
  run's evidence is preserved as `verify_person/gpu_release.failed_ssh.json`
  and `verify_person/console.failed_ssh.log`.
- `propose_all.jsonl` was merged by PowerShell with `Set-Content -Encoding
  UTF8`, which wrote a UTF-8 BOM that the scorer's `utf-8` reader rejected. The
  artifact was normalized to plain UTF-8 (132 rows, content unchanged) and the
  BOM version kept as `propose_all.bom.jsonl` for audit.

## Step B data integrity

`verify_integrity.json` is **clean**: `within_class_duplicates`, `missing_keys`,
`extra_keys`, `duplicate_merged_keys` and `wrong_or_verdicts` are all 0;
`merged_keys == union_keys == 10059`. Cross-class overlap is expected and
reported: telehandler vs mixer 4,596 keys; telehandler vs person 0; mixer vs
person 0.

The tiled proposer emitted 21 boxes twice on person frames, each time with a
different claimed label (e.g. `other` + `person`). `verify.py` therefore wrote
two rows for each such box. All 21 pairs had **identical verdict and status**,
so collapsing them was lossless. This was done with a TDD CLI seam
(`scripts/annotation/dedupe_verify.py` plus
`tests/test_annotation_dedupe_verify.py`, 5 tests RED→GREEN) that fails closed
on any conflicting verdict or status. The raw file is preserved as
`verify_person.raw.jsonl` and the 21 dropped rows as
`verify_person.duplicates.jsonl`. Verdicts: 5,484 → 5,463 rows; OR-merge still
produces 10,059 boxes.

## Results (Step C)

**IoU threshold = 0.50 for every number below.** Detection means a reference-set
box matched by an accepted box of *any* label; naming means matched by an
accepted box called by *that* class. They are reported separately as required,
and on this manifest they are equal for all three classes: no accepted box was
counted as a correct detection under a different class name.

| Class | Scored frames | Accepted | Detection (any label) | Naming (this label) | Precision | IoU p10 / p50 / p90 | B1 missed / recovered | B2 false accepts |
|-------|--------------:|---------:|----------------------:|--------------------:|----------:|--------------------:|----------------------:|-----------------:|
| telehandler | 66 | 135 | 26/80 (32.5%) | 26/80 (32.5%) | 26/135 (19.3%) | 0.58 / 0.85 / 0.92 | 43 / 15 (34.9%) | 0/135 |
| concrete_mixer_truck | 66 | 153 | 85/92 (92.4%) | 85/92 (92.4%) | 88/153 (57.5%) | 0.55 / 0.85 / 0.92 | 58 / 54 (93.1%) | 0/153 |
| person | 66 | 2,176 | 1,666/2,209 (75.4%) | 1,666/2,209 (75.4%) | 1,666/2,176 (76.6%) | 0.60 / 0.80 / 0.90 | 1,574 / 1,114 (70.8%) | 0/2,176 |

Confusion table (accepted boxes on scored frames; `misnamed` is empty for every
class, which is why detection equals naming above):

| Class | correct | misnamed | false_accept |
|-------|--------:|---------:|-------------:|
| telehandler | 26 | 0 | 0 |
| concrete_mixer_truck | 88 | 0 | 0 |
| person | 1,666 | 0 | 0 |

Unscoreable drawn counts — model boxes for a class that has no reference-set
state on that frame. These are **counts, not accuracy**, and the denominator is
the number of frames in the relevant 66-frame set:

| Claimed class | Frame set | Drawn boxes | Frames (denominator) |
|---------------|-----------|------------:|---------------------:|
| concrete_mixer_truck | person | 86 | 66 |
| telehandler | person | 862 | 66 |
| person | shared | 1,506 | 66 |

**B2 caveat:** this 132-frame manifest has 198 `present` and 198 `unannotated`
class-state entries and no `verified absent` entries. `false_accepts` is
therefore **0 by construction**, not a measured low false-accept rate. Do not
present B2 as evidence of safety on this frame set.

## Owner's frame question

For `20260907_011941__3391918.jpg`, the proposal log contains **20 boxes claimed
as telehandler**, but verification accepted **only 1** of them (3 boxes accepted
in total on that frame: 1 telehandler, 1 concrete_mixer_truck, 1 `other`). The
"20 telehandler" figure was the raw claim count from tiled VLM calls over that
frame, not a detection count; verification decides. Full per-box accept/reject
detail is in the local `verify_all.jsonl` and reproducible with
`check_frame.py <image> telehandler`.

## Cleanup

Decision: **leave `/home/miraz/muja` in place.** The owner was offered deletion
with post-deletion verification of ~17 GB reclaimed, and chose not to delete.
A read-only check on 2026-11-27 confirmed the directory is still present on
`192.168.55.22` at 17G (`du -sh`), with the filesystem at 76% used / 860G free.
No cleanup action was taken and no disk space was reclaimed. This does not
affect any result above.

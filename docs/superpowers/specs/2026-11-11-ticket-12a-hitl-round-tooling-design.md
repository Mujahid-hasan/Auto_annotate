# Ticket 12a HITL Round Tooling Design

**Status:** Proposed for owner approval  
**Date:** 2026-11-11  
**Scope:** Build tooling only. No owner election, inference sends, card change, or freeze decision occurs in Ticket 12a.

## Intent

The mixer confirmation run stopped at Ticket 11 because the selected arm's confidence-separation gate failed. Ticket 12a must provide the complete, reusable machinery for up to two owner-directed human-in-the-loop (HITL) rounds without exposing the held-back side, overwriting baseline evidence, or reimplementing Ticket 10 measurement and Ticket 11 scoring.

The immediate owner experience is the already-selected CSV workflow: review the nine arm-A discovery false accepts in `hitl_round1_queue.csv`, run one crop-viewer command with a `crop_id`, write a `label_directive` for each row, and update a draft reference card. Later tickets use the same tooling to preserve the owner's words, version the card and prompts, rerun only the working set, rescore, and freeze.

## Goals

1. Build `hitl_round1_queue.csv` from Ticket 11 evidence with all nine arm-A false accepts and an empty `label_directive` column.
2. Resolve and open the correct working crop from a `crop_id` without copying it or making the owner locate a file.
3. Make held-back/sealed access structurally unavailable through the round interface.
4. Preserve owner directives verbatim and preserve every prior card and prompt hash in a verified immutable chain.
5. Render raw prompt bytes from each new card, hash those bytes, and record an exact card diff.
6. Refuse round mutations after freeze and refuse any third round.
7. Reuse one parameterized Ticket 10 matrix runner and one parameterized Ticket 11 scorer.
8. Store every rerun and score in a versioned round directory; never overwrite baseline or prior-round evidence.
9. Produce a deterministic round log that Ticket 15 can reproduce from committed artifacts.
10. Wire prepare and run stages into the orchestrator while preserving `--dry` as zero-invocation and zero-send.

## Non-goals

- Ticket 12a does not ask the owner whether to run a round.
- Ticket 12a does not fill directives, alter the approved card, start the server, send a crop, select new wording, or freeze the run.
- The tooling does not infer card wording from owner directives. An owner or supervising agent edits the fixed draft; the tooling validates and records it.
- The tooling does not read, label, score, copy, or enumerate held-back artifacts.
- The tooling does not change the model or run settings.
- The tooling does not create a round 3.

## Anti-goals

The implementation is a failure if it:

- accepts arbitrary manifest, mapping, score, crop, card, or prompt paths;
- reads `manifest_held.jsonl`, `staged_held/`, or any sealed artifact during a round;
- overwrites `measurement.jsonl`, `measurement_run.json`, `scores.json`, `curve.csv`, `prompts.json`, or any earlier round;
- seeds arm A from discovery after the card changes instead of rerunning all three arms;
- copies Ticket 11 rate, dial, selection, or gate formulas into the HITL module;
- strips or rewrites an owner's `label_directive` value;
- treats a scorer gate refusal as a valid carry-forward;
- permits a card edit after `freeze.json` exists or permits `round=3`.

## Domain model

- **Reference card:** The complete class-specific prompt fields that an owner may clarify: display name, must-have definition, accepted cases, rejected cases, common confusions, and checklist. It is stored as raw UTF-8 JSON bytes. It does not include examples, labels, run results, or held-back data.
- **Card version:** An immutable directory containing one reference card, all three prompt files rendered from it, a prompt manifest, and a hash-chained record. Version `v00` is a snapshot of the currently approved baseline and must reproduce the existing prompt bytes exactly. Round 1 may create `v01`; round 2 may create `v02`.
- **Current card:** The highest consecutive card version whose full record chain, card hash, prompt hashes, and files verify. There is no mutable current-pointer file.
- **Prompt bundle:** The three raw prompt files plus their raw-byte SHA-256 hashes and the unchanged example-slot hashes. Prompt text changes with the card; example bytes and slots remain fixed.
- **Confusion queue:** The review CSV for one round. Round 1 is specifically the nine arm-A raw false accepts in Ticket 11's twins-allowed column. Each row identifies one working crop and contains the model's account plus the owner's verbatim `label_directive` slot.
- **Round:** One completed sequence after an earlier scored run: prepare queue and draft, record owner election and answers, create a new card version, rerun all three arms on every working crop, reapply Ticket 11 scoring/gates, and record the result. At most two rounds exist.
- **Freeze record:** The terminal, immutable record of the current card/prompt hashes and final carry-forward state. A refused carry-forward is represented explicitly as refused; the candidate arm/dial is evidence, never mislabeled as eligible.
- **Working scope:** A closed set of exact input artifacts rooted at one run output directory. Callers request a semantic input (working manifest, prior score, current card, or a manifest-listed crop); they do not provide arbitrary filesystem paths.

## Approaches considered

### 1. Versioned round module — selected

Add one deep `hitl_round` module/CLI that owns scope enforcement, queue preparation, card history, freeze enforcement, round orchestration, and logging. Extract narrow reusable seams from Ticket 10 and Ticket 11 so baseline CLIs retain their existing behavior while round callers supply versioned paths and all-three-arm execution.

**Benefits:** baseline evidence remains untouched; path policy is centralized; future tickets need no new code; history and freeze behavior have one authority.  
**Cost:** requires careful parameterization of the existing runner and scorer.

### 2. Extend baseline scripts directly — rejected

Add round flags and mutable output names throughout `run_measurement.py` and `score_measurement.py`.

**Benefit:** fewer new files.  
**Why rejected:** baseline behavior is discovery-seeded and fixed-name by design. Mixing modes there makes overwrite and arm-A seeding mistakes more likely and enlarges two already-important interfaces.

### 3. Build a copied wrapper workspace — rejected

Copy or link baseline manifests, mappings, prompts, and examples into each round directory, then invoke the old CLIs unchanged.

**Benefit:** minimal edits to baseline scripts.  
**Why rejected:** duplicates lock files, weakens provenance, creates brittle path indirection on Windows, and makes the round directory look self-contained while silently depending on copied working data.

## Module boundaries

### `scripts/hitl_round.py`

This is the public round interface. Its implementation owns:

- `WorkingScope`: exact input resolution and manifest-listed crop resolution;
- queue construction and contact-sheet rendering;
- card bootstrap, chain verification, draft application, prompt rendering, and diffing;
- verbatim answer archival;
- freeze creation and mutation refusal;
- round preflight/run/final log assembly;
- CLI commands.

It delegates:

- prompt formatting to `stage.render_prompt`;
- request construction, resume safety, invalid-JSON quarantine, window checks, and matrix completeness to the extracted Ticket 10 runner seam;
- every rate, curve, dial, arm selection, C-arm rule, separation check, false-reject check, and carry-forward decision to the extracted Ticket 11 scorer seam.

### `scripts/view_crop.py`

A tiny adapter for the owner:

```text
python scripts/view_crop.py --class concrete_mixer_truck c0030
```

It asks `WorkingScope` for the manifest-listed crop, verifies the file hash, and opens that exact path with the platform opener. It accepts no crop path. Tests inject the opener.

### Ticket 10 reusable seam

Refactor the current send loop behind a parameterized matrix-runner interface. The baseline wrapper continues to pass the discovery rows as an immutable arm-A seed and sends B/C. A HITL round passes no seed and sends A/B/C under the new prompt bundle. Both modes retain the same resume, deduplication, request, quarantine, token-window, row schema, and completion code.

The baseline command and artifacts remain byte-compatible in behavior. A round uses its own log and metadata paths.

### Ticket 11 reusable seam

Refactor scoring behind an interface that receives:

- the measurement directory;
- the fixed working-source directory (manifest, local mapping, and example mapping);
- the prompt manifest used by that measurement;
- the score output directory and ticket metadata.

The existing Ticket 11 CLI calls this interface with the baseline directory. HITL calls the same interface with a round directory. The HITL module only copies scorer-produced structures into its log; it performs no metric arithmetic.

## Structural input scope

`WorkingScope` is constructed from the configured run output directory. It has no generic `open(path)` method. Its accepted inputs are fixed:

- `manifest_working.jsonl`;
- `mapping_working.json` and `mapping_examples.json` for the scorer only;
- baseline `scores.json` for round 1, or the immediately preceding round's `scores.json` for round 2;
- the verified current card version;
- prompt/example lock artifacts already associated with the working run;
- crop files whose exact relative path and SHA-256 occur in `manifest_working.jsonl`.

A low-level guard used by tests and adapters compares resolved paths to this allowlist before any read. A path is rejected when it is outside the run root, is not the exact artifact for its semantic role, or is not the exact manifest-listed crop. Thus `manifest_held.jsonl`, `staged_held/*`, names containing `sealed`, a sibling run, and path traversal all fail before file I/O. Deny-list wording is only a diagnostic; the allowlist is the protection.

The public CLI exposes `--class`, `--experiment`, `--out-dir`, and `--round`; it exposes no manifest, mapping, score-source, crop-path, prompt-path, or card-source override.

## Artifact layout

The baseline artifacts remain untouched. New files live under the same run output:

```text
reports/confirmation/concrete_mixer_truck/
├── hitl_round1_queue.csv
├── hitl_round2_queue.csv                    # created only if round 2 is prepared
└── hitl/
    ├── cards/
    │   ├── v00/
    │   │   ├── card.json
    │   │   ├── prompts.json
    │   │   ├── prompts/
    │   │   │   ├── arm-a-definition-only.txt
    │   │   │   ├── arm-b-definition-plus-examples.txt
    │   │   │   └── arm-c-definition-plus-more-examples.txt
    │   │   └── record.json
    │   ├── v01/                             # round 1 card update
    │   │   ├── card.json
    │   │   ├── prompts.json
    │   │   ├── prompts/*.txt
    │   │   ├── owner-answers.csv            # byte-for-byte queue archive
    │   │   ├── owner-answers.json           # logical values, no trimming
    │   │   ├── card.diff
    │   │   └── record.json
    │   └── v02/                             # optional final round
    ├── round-01/
    │   ├── card-draft.json
    │   ├── confusions-sheet-01.jpg
    │   ├── measurement.jsonl
    │   ├── measurement-invalid.jsonl         # only on invalid reply
    │   ├── measurement_run.json
    │   ├── scores.json
    │   ├── curve.csv
    │   ├── carry_forward.json                # only when every gate passes
    │   └── round.json
    ├── round-02/                             # same contract, conditional
    └── freeze.json                           # terminal, conditional
```

Round 1's queue must remain named exactly `hitl_round1_queue.csv`. Its columns are deterministic:

```text
round,crop_id,view_command,source_arm,confidence,seen_class,reason,
target_part,competing_structure,crop_quality,target_fully_in_frame,
selected_arm_gate_violation,label_directive
```

The source IDs are Ticket 11's `arms.arm-a.twins-allowed.raw_false_accepts`, cross-checked against the working manifest and the arm-A measurement rows. `selected_arm_gate_violation` marks `c0107` from Ticket 11's selected-arm separation evidence without narrowing the queue to that one case. Queue order is ascending `crop_id`. `label_directive` starts empty.

Round 2, if elected, uses the immediately preceding score's mechanically selected arm and its raw false accepts.

## Card bootstrap and update

### Bootstrap (`v00`)

Ticket 12a serializes the currently approved class prompt fields from configuration into deterministic UTF-8/LF JSON. It renders all three arms using `stage.render_prompt` and the already locked example slots. Bootstrap succeeds only if all rendered raw bytes hash to the existing `prompts.json` values. This proves `v00` is a representation of the current approved card rather than a silent prompt change.

### Draft

`prepare --round N` copies the verified current `card.json` bytes to the fixed `hitl/round-NN/card-draft.json`. The owner or supervising agent edits that file. No other card input path is accepted.

### Apply

`apply-card --round N` requires:

- no freeze record;
- `N` is 1 or 2 and follows the current card version exactly;
- the corresponding owner-election gate is answered yes;
- every expected queue row is present exactly once and has a non-empty `label_directive`;
- the draft is valid UTF-8 JSON with exactly the allowed card fields;
- the draft differs from the current card and changes at least one rendered prompt hash;
- the complete existing card chain verifies.

The command preserves the queue bytes as `owner-answers.csv`, parses `label_directive` values without stripping or normalization into `owner-answers.json`, computes a unified raw-text card diff, renders all three prompts with LF endings, and hashes each raw file. It builds the next version in a temporary sibling directory and renames that directory to `vNN` only after every artifact and hash verifies. Existing version directories are never replaced.

`record.json` contains the round number, previous record SHA-256, previous/new card hashes, previous/new prompt hashes, queue and answer hashes, diff hash, unchanged example hashes, and owner-election gate answer/hash. The chain validator rehashes every referenced file on every mutating command. Any prior mutation is fatal.

## Measurement and scoring flow

### Preflight

```text
python scripts/hitl_round.py preflight --round 1 --class concrete_mixer_truck
```

This is read-only and zero-send. It proves:

- owner election is yes;
- `v01` exists and its full chain verifies;
- no freeze exists;
- working manifest and staged crop hashes match;
- example locks and run settings match Ticket 8;
- the target matrix is exactly 246 working crops × 3 arms = 738 pairs;
- all three prompt hashes are the new card's hashes;
- output paths do not collide with baseline or another round.

### Run

```text
python scripts/hitl_round.py run --round 1 --class concrete_mixer_truck
```

The command invokes the shared Ticket 10 matrix runner with all three arms and versioned output paths. A resume sends only missing pairs. It then invokes the shared Ticket 11 scorer and writes scorer outputs into the same round directory.

A completed score whose hard gates refuse carry-forward is still a mechanically completed round: evidence and `round.json` are written, `carry_forward.json` is absent, and the round log marks `final_carry_forward.status = "refused"`. This permits the owner to elect the second and final improvement round without misrepresenting the failed gate as success. Transport failures, invalid JSON, overflow, incomplete matrix, hash drift, or malformed scoring inputs remain fatal and resumable as applicable.

Round 2 uses the same path and always creates a cap freeze after completed scoring. No round 3 interface exists.

## Freeze behavior

```text
python scripts/hitl_round.py freeze --round 1 --reason owner-freeze --class concrete_mixer_truck
```

The freeze writer derives all values; it accepts no arm, dial, card path, or prompt hash from the caller. It records:

- class, reason, and last completed/elected round;
- final card version, file, and raw-byte hash;
- all final prompt files and raw-byte hashes;
- card-chain head hash;
- source score file/hash;
- `final_carry_forward` as either:
  - `eligible` with the scorer-produced arm and dial, or
  - `refused` with null arm/dial, scorer refusals, and the candidate selection retained separately as evidence.

The file is created once and never overwritten. After it exists, `prepare`, `apply-card`, and `run` refuse before writing. Read-only `verify`, `view-crop`, and report reproduction remain available. A different experiment requires a different output directory; freeze cannot be bypassed with a flag.

A declined round election calls the same freeze writer with `owner-skip`. Declining round 1 freezes the baseline card; declining round 2 freezes the round-1 card. Completion of round 2 freezes with `round-cap`.

## Round log

`round.json` is a deterministic projection of immutable source artifacts, not a second scoring implementation. It includes:

```text
schema, class, round, status
queue: path, hash, count, crop_ids
owner_election: gate, answers verbatim, answer-file hash
owner_answers: archive path/hash and [{crop_id, label_directive}]
card_update: from/to versions, diff path/hash, previous/new card hashes,
             previous/new prompt hashes, version-record hash
measurement: log/metadata paths and hashes, matrix counts, fixed settings
scores: scores/curve paths and hashes, scorer-produced per-arm raw and dial rates,
        selection, C-arm rule, separation gate, false-reject gate
final_carry_forward: eligible or refused, copied from scorer evidence
next_decision: pending, round-2, or freeze when that immutable decision exists
source_hashes
```

Rate objects are copied whole from `scores.json`, including numerator, denominator, rate, and interval. The HITL module does not recompute them. A verification command rebuilds the projection in memory and requires byte equality with the stored canonical JSON.

## Orchestrator integration

The state machine gains these wired stages:

```text
score
round-1-prepare     -> hitl_round.py prepare --round 1
04-round-1 gate
round-1             -> hitl_round.py run --round 1 (server managed)
round-2-prepare     -> hitl_round.py prepare --round 2
05-round-2 gate
round-2             -> hitl_round.py run --round 2 (server managed)
```

The prepare stages produce the exact queue, draft, and contact-sheet artifacts required by their following gate. Gate sheet globs are narrowed to the corresponding round directory.

The run stage requires the card version to have been applied in the owner-session ticket. This preserves the 12b/12c and 13a/13b commit boundaries: owner-session tickets run `apply-card` and commit without sends; rerun tickets resume the orchestrator and send.

When a round gate is declined, the orchestrator calls the HITL module's freeze interface, records the freeze artifact, and skips the dependent stages. It does not construct freeze data itself. After round 1, the round-2 gate decision is archived through the same module so `round.json` can record `round-2` or `freeze`. Round 2 writes the cap freeze.

Existing `--dry` behavior remains authoritative: every named stage is marked `simulated`, no stage command or stage runner is invoked, and therefore no send can occur. Tests exercise the expanded flow with temporary auto-filled gate files; Ticket 12a does not ask the real owner election.

## Errors and recovery

- Queue/card preparation is idempotent only when existing bytes match the deterministic result; drift is refused rather than overwritten.
- Card version publication is an atomic sibling-directory rename. A complete existing version is immutable; a stale temporary directory may be removed only after proving it is not referenced.
- Measurement resumes through Ticket 10's pair validation; completed pairs are never resent.
- Invalid JSON remains quarantined and incomplete.
- Score gate refusal preserves scores/curve and removes or omits stale carry-forward data.
- Missing or mutated history, mismatched hashes, unexpected queue IDs, duplicate rows, blank directives, card schema drift, or a path outside the working allowlist fail before sends.
- Direct filesystem tampering cannot be prevented by Python, but it is detected by the chain before every subsequent mutation or run.

## Test strategy

TDD proceeds in observable red/green slices.

1. **Working scope:** exact working files/crops accepted; `manifest_held.jsonl`, `staged_held`, sealed-named paths, sibling roots, traversal, and unlisted crops rejected before a read.
2. **Queue:** exactly nine sorted arm-A rows from Ticket 11; `c0107` gate marker; exact `label_directive` heading; deterministic bytes; source/hash drift refused.
3. **Viewer:** `crop_id` resolves to the manifest path, verifies SHA-256, and calls an injected opener; unknown/held crop cannot resolve.
4. **Bootstrap:** `v00` renders byte-identical baseline prompts and verifies all existing hashes.
5. **Verbatim answers:** commas, quotes, Unicode, embedded newlines, and leading/trailing spaces survive into the archive/logical record; missing/duplicate/blank directives refuse.
6. **Diff/hash:** known card bytes yield the expected unified diff and SHA-256; prompt hashes are over raw bytes; prior hashes occur in the new immutable record.
7. **History:** new version is atomic and consecutive; overwrite, gap, prior-card mutation, prior-prompt mutation, and chain mutation refuse.
8. **Freeze:** eligible and refused score states serialize honestly; freeze is create-once; post-freeze prepare/apply/run and round 3 refuse without writes.
9. **Runner reuse:** a fake client proves a round sends A/B/C exactly once, resumes only missing pairs, retains Ticket 10 invalid/overflow behavior, and writes only under the round directory; baseline tests remain green.
10. **Scorer reuse:** round scoring invokes the shared scorer, reproduces Ticket 11 gates/rates, writes no stale carry-forward, and the HITL module contains no score math.
11. **Round log:** schema and source hashes are complete; rates equal scorer structures; deterministic rebuild is byte-identical.
12. **Orchestrator:** named prepare/run stages build the expected commands and artifact contracts; declined elections call the freeze seam; `--dry` marks all stages simulated and never calls the stage runner.
13. **Real-directory dry proof:** prepare round 1 and run preflight/verify against `reports/confirmation/concrete_mixer_truck`; assert nine rows, all crop hashes valid, card `v00` reproduces current prompts, 738 planned pairs, zero sends, and no held artifact read.
14. **Regression:** focused tests, then the complete suite. Re-run Ticket 11 scoring with a fixed date in an isolated fixture to prove the refactor preserves baseline outputs.

## Commit sequencing

The existing dirty Ticket 11 implementation and generated `scores.json`/`curve.csv` must be verified and committed first in its own `11:` commit. Ticket 12a then lands as one commit whose message starts `12a:` and includes the approved design, tests, implementation, generated round-1 queue/card-v00 artifacts, orchestrator wiring, and pasted test summary in the ticket record. No `.env`, credential, held crop byte, or staged crop byte is committed.

## Builder choices left open

The implementer may choose internal dataclasses, helper names, canonical JSON helper placement, and contact-sheet typography. These choices must not widen the public CLI, artifact schema, scope allowlist, or version/freeze invariants above.

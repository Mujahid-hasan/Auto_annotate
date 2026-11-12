# 12a — HITL round tooling build (no sends, no owner session yet)

**What to build:** the round tooling tickets 12b/12c (and 13a/13b) will use:
confusion queue, verbatim answer recording, card update + re-hash, freeze
record + post-freeze edit refusal, re-run/re-score plumbing, round log.
Working-set inputs only. Built and dry-proven here; ZERO sends.

**Blocked by:** 11

**Status:** built + verified 2026-11-11 — awaiting the owner's commit word

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build, this file), 12b (owner session), 12c (re-run + re-score).
Criteria unchanged, only distributed.

Design (owner-approved 2026-11-11):
`docs/superpowers/specs/2026-11-11-ticket-12a-hitl-round-tooling-design.md`;
implementation plan:
`docs/superpowers/plans/2026-11-11-ticket-12a-hitl-round-tooling.md`.

## Acceptance criteria

- [x] TDD at the deterministic seams: input scoping (held-back/sealed paths
      REJECTED by the tooling itself — board rule R5, no attestation logs),
      card-diff/hash math, freeze-refusal logic. Failing tests first; paste the
      test summary. **Green: 262 passed (full suite, pasted below).** New:
      `tests/test_hitl_round.py` 29 tests, `tests/test_view_crop.py` 3 tests;
      extended: `tests/test_measurement.py` 27, `tests/test_score_measurement.py`
      36, `tests/test_orchestrator.py` 29, `tests/test_score_seam.py` 2.
- [x] Input scoping: the round tooling accepts ONLY working-set artifacts and
      the current card as inputs. `WorkingScope` allowlist — live rejections
      pasted below (held manifest, staged_held, sealed-named, traversal,
      unknown crop all refused before file I/O).
- [x] Confusion queue built from ticket 11's committed outputs; answer
      recording verbatim; card diff + new prompt hash (raw bytes) committed
      together; old prompt hash stays in history — nothing overwritten.
      Queue = exactly the 9 sorted arm-A raw false accepts from committed
      `scores.json`, `c0107` marked, all `label_directive` empty (cross-check
      pasted below). Verbatim archive / unified diff / hash-chained immutable
      versions built + tested (commas, quotes, Unicode, newlines, spaces
      survive; missing/duplicate/blank directives refuse). The actual card
      edit + diff happens in 12b — no card change in this ticket.
- [x] Freeze machinery: freeze-record writer (final card hash, final prompt
      hashes, final carry-forward arm + dial) and code refusal of any card
      edit after freeze until the run closes. `freeze_round` derives every
      value (no caller-supplied arm/dial/hash), create-once; `prepare`,
      `apply-card`, `run` refuse after freeze; round 3 impossible
      (`ROUND_LIMIT = 2`, CLI choices 1–2). Eligible vs refused carry-forward
      serialized honestly (`refused` keeps null arm/dial + candidate as
      evidence). Covered by tests; NOT exercised on the real dir (freeze is
      terminal — creating one here would end the run).
- [x] Re-run + re-score path reuses ticket 10's mechanics and re-applies all
      ticket 11 gates; carry-forward record updated; no duplicated math.
      `run_round` → extracted `run_measurement.run_matrix` (all three arms,
      NO discovery seed after a card change) → extracted
      `score_measurement.score_run`; the HITL module copies scorer structures
      into `round.json`, never recomputes a rate. Gate refusal = completed
      round with `final_carry_forward.status = "refused"`, no
      `carry_forward.json`.
- [x] Round log format: round number, answers, card diff, hashes, new rates —
      the log ticket 15 reproduces. `round.json` projection + `verify`
      command rebuilds it in memory and requires byte equality (tested).
- [x] ORCHESTRATOR PLUG-IN: named stage(s) wired into ticket 03's state machine
      invoking this ticket's committed script(s) (no duplicated math); `--dry`
      exercise covers them; the independent fallback commands still work.
      `round-1-prepare`/`round-1`/`round-2-prepare`/`round-2` wired to
      `scripts/hitl_round.py` (prepare/run, `--round N`; run stages
      `manage_server=True`); gate sheet globs narrowed to
      `hitl/round-0N/*sheet*.jpg`; declined round elections delegate to
      `hitl_round.freeze_round` (owner-skip), never construct freeze data in
      the orchestrator. Dry coverage:
      `test_hitl_prepare_and_run_stages_have_exact_commands_and_artifacts`,
      `test_hitl_flow_prepares_before_each_narrow_round_gate`,
      `test_declined_round_election_delegates_owner_skip_freeze`,
      `test_dry_declined_round_never_calls_freezer_or_stage_runner`,
      `test_dry_mode_never_calls_the_stage_runner`, the round-election dry
      flow test. Fallback exercised live against the real dir (below).
- [x] NO SENDS, and the owner election is NOT asked yet (that is 12b); the
      server stays stopped. Gates dir holds only `03-server-go`,
      `03b-discovery-go`, `03c-discovery-decision`; port 9013 refused
      (pasted below); every real-dir command below is read-only or
      fail-closed-refused.
- [ ] One commit, message starts `12a:`. **Awaiting the owner's word.**

**12b inherits:** the owner election, confusion-queue session, answers, card
diff + hash. **12c inherits:** the re-run, re-score, round log, GPU release,
round-2-or-freeze decision.

## What was built

- `scripts/hitl_round.py` (new, ~1840 lines): `WorkingScope` (semantic inputs
  only, allowlist guard before any read, manifest-listed crop resolution with
  SHA-256 verify), queue builder (deterministic CSV, exact columns, ascending
  crop_id, `c0107` selected-arm marker), contact-sheet renderer, card
  bootstrap (`v00` reproduces the approved baseline prompt bytes exactly),
  hash-chained immutable card versions (atomic sibling-dir rename),
  verbatim answer archival, unified card diff, freeze writer + post-freeze
  refusal, round preflight/run/verify, deterministic `round.json` projection.
  CLI: `prepare`, `preflight`, `apply-card`, `run`, `verify`, `freeze`
  (`--class/--experiment/--out-dir/--round`; no path overrides).
- `scripts/view_crop.py` (new): `python scripts/view_crop.py --class
  concrete_mixer_truck <crop_id>` — resolves via `WorkingScope`, verifies the
  file hash, opens the exact manifest-listed path; accepts no crop path;
  opener injectable (tests never open a window).
- `scripts/run_measurement.py`: extracted `MatrixRunContext` + `run_matrix`
  seam (parameterized send arms, seed rows, source/output dirs); baseline
  `measurement_pass` wrapper unchanged in behavior (discovery arm-A seed
  verbatim, send B/C). Same resume/dedupe/quarantine/window/completion code.
- `scripts/score_measurement.py`: `score_run(measurement_dir,
  working_source_dir, prompt_manifest, output_dir, ticket_metadata)` seam;
  prompt-manifest hash cross-check against run metadata added; CLI `main()`
  now passes the real run dir. The committed ticket-11 `main()` passed the
  repo root as `working_source_dir` and crashed (verified by running the
  committed file: `FileNotFoundError: G:\Project\Insite\Auto_annotate\
  manifest_working.jsonl`); the refactor repairs the CLI path and the new
  regression test pins it byte-identical to the committed artifacts.
- `scripts/orchestrator.py`: four round stages wired (above), FROZEN_SKIP /
  ROUND_SKIPS extended, `freeze_declined_round` delegates to the HITL module.
- `tests/test_score_seam.py`: the placeholder baseline test is now a real
  byte-identity regression (Phase 0 pattern): re-score the committed mixer
  baseline in an isolated dir with a fixed date via the CLI; require
  byte-identical `scores.json`/`curve.csv`, exit 1 (separation refusal), no
  `carry_forward.json`.
- `.gitignore`: `reports/**/hitl/**/*sheet*.jpg` — contact sheets are derived
  staged-crop imagery, regenerable byte-for-byte by `prepare`; disk-only like
  the gate sheets. Queue CSV, card versions, drafts, round logs stay
  committable.
- `.gitattributes`: `reports/**/hitl/**` and `reports/**/hitl_round*_queue.csv`
  marked `-text` (rule 18) — the card/round artifacts are hash-chained over
  raw bytes, so `core.autocrlf` must never newline-convert them on checkout
  (same protection as the preserved `configs/verification` prompt bundle).
  Verified: index/working LF, attr `-text`, chain still verifies.

## Green (full suite, 2026-11-11)

```
$ python -m pytest tests/ -q
........................................................................ [ 27%]
........................................................................ [ 54%]
........................................................................ [ 82%]
..............................................                           [100%]
262 passed in 37.77s
```

Focused (the six touched files): `126 passed in 21.26s`.

## Baseline preservation (byte-identical re-score, isolated dir)

```
$ python scripts/score_measurement.py --class concrete_mixer_truck \
    --out-dir <temp copy of the 6 committed inputs> --date 2026-11-11
Selection (plan §5): arm-c eligible=['arm-a', 'arm-b', 'arm-c']
Separation gate (plan §7): FAIL — 5 raw false accept(s), 1 at/above dial 0.9
False rejects at dial (plan §9): PASS — 0/85 against the 10% ceiling
C-arm rule (plan §4): template default arm-b
FATAL: carry-forward refused — separation: 1 raw false accept(s) at/above the dial 0.9
REPORT TO OWNER: no sealed opening; no carry-forward record was written.
Wrote scores.json, curve.csv (evidence preserved)
rc=1
scores.json BYTE-IDENTICAL
curve.csv BYTE-IDENTICAL
```

(No `carry_forward.json` in the temp dir — fail-closed preserved. The same
proof now runs as `tests/test_score_seam.py::test_score_run_on_baseline_data`.)

## Real-directory proofs (zero sends, no election asked)

`prepare --round 1` re-run against the real dir — idempotent, existing bytes
match the deterministic result (drift would refuse):

```
$ python scripts/hitl_round.py prepare --round 1 --class concrete_mixer_truck
{
  "queue": ".../hitl_round1_queue.csv",
  "card": ".../hitl/cards/v00/card.json",
  "draft": ".../hitl/round-01/card-draft.json",
  "contact_sheet": ".../hitl/round-01/confusions-sheet-01.jpg"
}
```

`preflight --round 1` — read-only; proves the matrix plan and the fail-closed
blockers (election not asked, no v01):

```
$ python scripts/hitl_round.py preflight --round 1 --class concrete_mixer_truck
{
  "class": "concrete_mixer_truck",
  "round": 1,
  "zero_send": true,
  "working_crops": 246,
  "arms": ["arm-a", "arm-b", "arm-c"],
  "planned_pairs": 738,
  "crop_hashes_valid": 246,
  "baseline_card_verified": "v00",
  "current_card_verified": "v00",
  "prompt_manifest": "hitl/cards/v00/prompts.json",
  "prompt_sha256": {
    "arm-a": "a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af",
    "arm-b": "6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a",
    "arm-c": "2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca"
  },
  "settings": {"temperature": 0.1, "max_tokens": 512, "max_model_len": 8192,
               "image_policy": {"max_side": 0, "native": true}},
  "owner_election_verified": false,
  "ready_to_run": false,
  "run_blockers": [
    "owner election 04-round-1 is not answered yes",
    "card v01 is not the verified current card"
  ]
}
```

Queue ↔ ticket-11 evidence cross-check and v00 ↔ baseline hash check:

```
scores arm-A raw FA ids: ['c0030', 'c0049', 'c0080', 'c0107', 'c0123', 'c0127', 'c0237', 'c0243', 'c0253']
queue ids (order):       ['c0030', 'c0049', 'c0080', 'c0107', 'c0123', 'c0127', 'c0237', 'c0243', 'c0253']
queue == sorted scores FA set: True | rows: 9
all label_directive empty: True
c0107 marked: ['c0107']
arm-a: baseline==v00 manifest: True | v00 file rehash: True
arm-b: baseline==v00 manifest: True | v00 file rehash: True
arm-c: baseline==v00 manifest: True | v00 file rehash: True
```

WorkingScope live rejections (before file I/O) and crop resolution:

```
manifest_held.jsonl: REJECTED — path is not in the working allowlist: ...\manifest_held.jsonl
staged_held crop:    REJECTED — path is not in the working allowlist: ...\staged_held\x.jpg
sealed-named path:   REJECTED — path is not in the working allowlist: ...\sealed_scores.json
traversal:           REJECTED — path traversal is forbidden by the working allowlist: ...\..\..\etc
unknown crop id:     REJECTED — unknown working crop: c9999
c0107 resolves to: staged\c0107.jpg
```

Fail-closed refusals on the real dir (no writes, no sends):

```
$ python scripts/hitl_round.py apply-card --round 1 --class concrete_mixer_truck
FATAL: missing owner-election gate files for 04-round-1            (rc=1)
$ python scripts/hitl_round.py run --round 1 --class concrete_mixer_truck
FATAL: round 1 requires verified card v01; current card is v00     (rc=1)
$ python scripts/hitl_round.py verify --round 1 --class concrete_mixer_truck
FATAL: missing completed round log: ...\hitl\round-01\round.json   (rc=1)
```

After the refusals: `hitl/cards/` holds only `v00`; `hitl/round-01/` holds
only `card-draft.json` + `confusions-sheet-01.jpg`. Nothing was created.

No election asked, server stopped:

```
$ ls reports/confirmation/concrete_mixer_truck/gates/
03-server-go  03b-discovery-go  03c-discovery-decision
$ python -c "<one-shot socket connect to 192.168.55.23:9013>"
port 9013: refused — ConnectionRefusedError [WinError 10061]
```

## Commit boundary (on the owner's word)

One `12a:` commit: design + plan docs, `scripts/hitl_round.py`,
`scripts/view_crop.py`, the two seam refactors + orchestrator wiring, all
touched tests, `.gitignore` + `.gitattributes` lines, generated
`hitl_round1_queue.csv` + `hitl/cards/v00/*` + `hitl/round-01/card-draft.json`,
this ticket record, board, SESSION_LOG. NOT committed: `.opencode/`,
`.planning/`, `ssh.json` (gitignored, verified via `git status --ignored`),
the contact-sheet JPG (gitignored, regenerable), any staged/held crop byte,
any gate folder. Ticket 11 was committed separately first (`bc5167b`,
`462be5e`) per the approved design's commit sequencing.
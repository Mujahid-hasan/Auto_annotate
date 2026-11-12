# 14a — Sealed opening BUILD: mixer runner + scorer + plug-in (no sends)

Split from 14 (owner-authorized 2026-11-12, R9): this chat BUILDS, ticket 14b
RUNS. No acceptance criterion changed — criteria were only distributed.

**Owner override (verbatim, given 2026-11-12 in the ticket-14 kickoff):**
"the owner authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, not a
certification — they have abundant unannotated data and will validate the next
card on fresh data, so the 82 are expendable. This consciously overrides plan
§7 ('no sealed opening on separation failure'). The verdict stays REFUSED; the
sealed number is informational. Score the refused CANDIDATE arm-a @ dial 0.0
(kept as evidence in hitl/freeze.json); there is no carry_forward.json."

**What to build:** the mixer held-back runner + local scorer on the
`run_measurement.run_matrix` seam, plus the orchestrator `sealed-open`
plug-in. `scripts/run_sealed.py` is Phase 0-only and stays untouched. The
mixer held side is `manifest_held.jsonl`, label-free, NO mapping file —
identity is re-derived from split seed 20261110 (ticket 07) and labels join
LOCALLY after replies exist.

**Blocked by:** 11, 13b (both resolved)

**Status:** resolved

- [x] Runner on the `run_matrix` seam: arm-a ONLY, fixed dial 0.0 taken from
      `hitl/freeze.json` `final_carry_forward.candidate_selection` (never
      re-tuned), temperature 0.1, native bytes `max_side=0`, MAXLEN 8192.
      Held manifest `manifest_held.jsonl`; log `sealed.jsonl` (committed —
      `raw*.jsonl` is gitignored); resume-safe, zero duplicate sends.
- [x] Preconditions checked BY CODE before any send (owner override replaces
      the separation-gate precondition): freeze exists (round-cap, refused,
      candidate arm+dial present); gate `06-sealed-go` answered with the owner
      words + answer-file hash verified; card v02 + all three prompt hashes
      match the freeze; no `box_opened.json` marker; held manifest count/hash
      vs `split.json`; fixed-policy proof (native bytes, window 8192). Any
      failure → FATAL, zero sends.
- [x] Identity re-derivation: deterministic split re-run from seed 20261110;
      PROOF = re-derived working mapping byte-equal to committed
      `mapping_working.json`; held labels joined from preflight status only in
      the local score phase, per-crop sha256 verified against staged bytes;
      held box_ids ∩ example box_ids = ∅ (FATAL). Labels never in prompts,
      filenames, directory names, or server logs.
- [x] Scoring: downgrade rules verbatim (sealed FA > 2× working AND > 2%;
      sealed flag rate > working + 10 points; each trigger downgrades one
      level), twins-allowed AND strict columns, Wilson 95% on every rate,
      uncertain split by cause, FR at dial vs ≤10% ceiling (informational).
      Working comparison = round-02 scores arm-a twins-allowed decision_1pct,
      hash-pinned via `freeze.source_scores`. Verdict framing: carry-forward
      REFUSED unchanged; sealed number informational; headline stays the
      working-set number, provisional.
- [x] `box_opened.json` create-once AFTER the 82/82 send completes (crash
      recovery: marker present + scores absent → finish scoring, never
      re-send); marker + scores present → re-open refusal FATAL, zero sends
      (deterministic test here; live refusal test in 14b).
- [x] ORCHESTRATOR PLUG-IN: `sealed-open` stage wired (script, subcommand,
      `manage_server=True`, produces contract); `--dry` exercise covers the
      stage; independent fallback command documented for 14b.
- [x] TDD at every deterministic seam; full suite green; Phase 0 re-score
      stays byte-identical; ZERO sends in this ticket.
- [x] One commit, message starts `14a:`.

---

## Evidence (pasted, 2026-11-12)

**ZERO sends in this ticket.** No server contact: the real-dir invocation below
is the read-only `preflight` subcommand; every send in the test suite goes
through a fake client. `git status` shows no new run artifacts (no
`sealed.jsonl`, `box_opened.json`, `sealed_run.json`, `sealed_scores.json`).

**Full suite green — 296 passed** (274 pre-existing + 22 new sealed tests):

```
$ python -m pytest -q
........................................................................ [ 24%]
........................................................................ [ 48%]
........................................................................ [ 72%]
........................................................................ [ 97%]
........                                                                 [100%]
296 passed in 51.81s
```

**New sealed runner/scorer tests — 22 passed** (`tests/test_sealed_confirmation.py`):
matrix generalization; read-only preflight (dir set unchanged); refuses
unanswered gate / answer-hash drift / missing freeze / card-hash drift /
already-opened; run opens once arm-a only (marker owner_decision verbatim,
meta held_back_boxes, scores verdict REFUSED); resume never resends; live-style
re-open refusal rc 1 ("once" + "REFUSED", log bytes unchanged); marker-only
recovery with a NoSend client; marker + incomplete log FATAL; score requires
marker; identity byte-equality + tamper FATAL; send phase never reads labels
(preflight.json renamed away, run_matrix still succeeds); tampered staged crop
FATAL "bytes drift"; held/example box overlap FATAL; downgrade math boundaries;
forced FAs → 1 downgrade MARGINAL, verdict REFUSED; strict column dropped ids;
orchestrator wiring + `--dry` simulation.

```
$ python -m pytest tests/test_sealed_confirmation.py -q
......................                                                   [100%]
22 passed in 11.10s
```

**Phase 0 re-score stays byte-identical — PASSED, not skipped:**

```
$ python -m pytest "tests/test_pipeline_params.py::test_rescore_phase0_is_byte_identical" -v
tests/test_pipeline_params.py::test_rescore_phase0_is_byte_identical PASSED [100%]
============================== 1 passed in 0.70s ==============================
```

**`run_matrix` seam generalization is behavior-preserving** — the pre-existing
measurement / scoring / dry-run tests are unchanged and green (85):

```
$ python -m pytest tests/test_measurement.py tests/test_score_measurement.py tests/test_dry_run.py -q
........................................................................ [ 84%]
.............                                                            [100%]
85 passed in 13.48s
```

**Sealed + orchestrator wiring (53):**

```
$ python -m pytest tests/test_sealed_confirmation.py tests/test_orchestrator.py -q
.....................................................                    [100%]
53 passed in 13.12s
```

**Real-dir read-only preflight — fail-closed at the unanswered owner gate,
exit 1, zero writes.** The freeze (round-cap, refused, candidate arm-a @ 0.0)
and the real v02 card + all three prompt hashes are verified BY CODE *before*
the gate check, so reaching the gate FATAL proves those preconditions passed
against the committed artifacts:

```
$ python scripts/run_sealed_confirmation.py preflight --class concrete_mixer_truck
FATAL: missing G:\Project\Insite\Auto_annotate\reports\confirmation\concrete_mixer_truck\gates\06-sealed-go\gate.json; the owner's sealed-go override (gate 06-sealed-go) is a precondition for opening
exit=1
```

The only missing precondition is the owner's `06-sealed-go` gate, which ticket
14b records verbatim before the live opening. `scripts/run_sealed.py` (Phase 0)
was not touched.

**Independent fallback command for 14b** (the real dir has no orchestrator
state; both paths invoke the same committed script — see 14b ticket):

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck \
  --manage-server -- python scripts/run_sealed_confirmation.py run --class concrete_mixer_truck
```
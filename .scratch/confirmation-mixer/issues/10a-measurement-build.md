# 10a — Measurement build: runner + orchestrator plug-in (no sends)

**What to build:** the measurement runner that will send the complete crop×arm
matrix (working set, arms A/B/C) in ticket 10b — built and dry-proven here with
ZERO sends. Reuses the discovery/dry-run machinery; no duplicated math.

**Blocked by:** 09

**Status:** resolved (2026-11-11)

Split record: ticket 10 was split 2026-11-11 (owner-approved, R9) into 10a
(build, this file) and 10b (live run). Criteria unchanged, only distributed.

## Acceptance criteria

- [x] TDD at the deterministic seams: complete-matrix arithmetic (crop×arm
      completeness; retries/failed/invalid counted, never skipped), arm-A seed
      hash-equality check, resume/dedup logic. Failing tests first; paste the
      test summary. 24 new tests in `tests/test_measurement.py`, red first
      (pasted below), then green; matrix report counts duplicate rows and
      pairs outside the matrix instead of skipping them.
- [x] Definition approval + prompt hash precondition checked BY CODE before the
      first send (ticket 06 gate). Hash over raw bytes, recorded in run
      metadata. `build_plan` (before any send): gate `03-server-go` read
      directly from `gate.json` (must be `answered` + `elected: true`),
      discovery decision `proceed`, `rd.locked_arm_a_prompt(ctx)` — the
      ticket-06 definition lock — `rd.verify_fixed_policy`, arm-B/C hashes from
      `prompts.json`; every hash over raw bytes. All three recorded in
      `measurement_run.json:prompt_sha256` + the gate answers in
      `owner_decisions`. Proven live in the real-dir preflight (pasted).
- [x] Every working crop × arms A/B/C sent exactly once by construction;
      retries/failed pairs/invalid JSON halt fail-closed; resume-safe under the
      ticket-02 lock. `expected_pairs` is manifest × all three arms; the send
      loop covers only manifest × B/C and skips `(crop, arm)` pairs already in
      the log; invalid JSON → quarantined to `measurement_invalid.jsonl` +
      FATAL (never logged complete); request failure → FATAL rc 1, resumable;
      window overflow → row logged + FATAL; `_validate_log` refuses
      duplicates/unknown arms/mixed policy/tampered seed rows/prompt drift;
      `run_safety.py` wrapper owns the lock (10b command in the ticket below).
      All pinned by tests.
- [x] Arm-A seeding path: discovery found no missing rejection category (owner
      chose proceed at 03c), arm A is seeded VERBATIM from discovery records
      (hash equality proven), not re-sent. `validate_seed`: discovery's
      `manifest_sha256` == sha256 of the current manifest bytes, `prompt_sha256`
      == the locked arm-A hash, record count == `discovery_run.json:records`,
      crop set == working set, every row arm A under the locked prompt +
      ticket-08 policy + temp 0.1 + window 8192 + valid + fits + raw present.
      Seeding is a single `"w"` write of the exact discovery dicts (json
      round-trip, no added fields) — `test_seeds_arm_a_verbatim_and_sends_b_c_
      exactly_once` asserts `by_arm["arm-a"] == disc_rows` (exact list equality)
      and a resume invocation sends zero requests.
- [x] Temperature 0.1, max_model_len 8192, ticket-08 downscale policy
      (`max_side=0`, native bytes, fail-closed overflow) — recorded per row and
      in run metadata; owner decisions block included. Per row:
      `temperature`/`max_model_len`/`image_max_side`/`fits_context`; metadata:
      `temperature: 0.1`, `max_model_len: 8192`, `image_policy` (max_side 0,
      native, fixed_by ticket 08), `owner_decisions` (server_go, discovery_go,
      discovery_decision). Pinned by tests + printed in the real-dir preflight.
- [x] Labels never in prompts, filenames, or server logs; label join happens
      later, locally, in scoring only. The runner reads only
      `manifest_working.jsonl` + staged crops + prompts.json; artifacts carry
      opaque crop ids, arms and token counts only —
      `test_...assert '"status"' not in measurement_run.json` (the label field
      from the gate file is never copied wholesale). The join is ticket 11's
      `score_phase0.py`, run locally.
- [x] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine as a
      named stage invoking this ticket's committed script (no duplicated math);
      `--dry` exercise covers the stage; the independent fallback command still
      works. `STAGES["measurement"]` → StageSpec("measurement", "10a",
      "scripts/run_measurement.py", subcommand="measurement", manage_server=True,
      produces=("measurement_run.json",), wired=True); `--dry` covers it
      (`test_measurement_stage_is_wired_to_committed_script`,
      `test_dry_mode_never_calls_the_stage_runner`, the round-election dry test
      now asserts the measurement step is simulated); the independent fallback
      was exercised live against the real dir (preflight, pasted below) and the
      10b fallback command is documented in this ticket.
- [x] REAL-DIR LAUNCH DECISION recorded: gates 01/02 were settled in tickets
      05/06 before the orchestrator existed, and `--frozen-setup` skips the
      round elections the mixer plan keeps — decide here whether 10b launches
      through the orchestrator or the independent fallback, and record the
      choice with its reason. **Decision: the independent fallback command**
      (`run_safety.py run --manage-server -- python scripts/run_measurement.py
      measurement --class concrete_mixer_truck`). Reason: the real dir has no
      orchestrator state (`reports/confirmation/concrete_mixer_truck/
      orchestrator/` does not exist — tickets 04–09 all ran via fallback), so a
      fresh `orchestrator run` would start from scratch and replay gates
      01/02/03/03b/03c (re-pausing on already-settled owner decisions), and
      `--frozen-setup` would skip the round elections the mixer plan keeps
      (R6/R7 — elections are load-bearing here). The orchestrator path stays
      available for future classes from a clean start; both paths invoke the
      same committed script, so the run is identical either way.
- [x] NO SENDS in this ticket; the server stays stopped (nothing started, so
      no GPU-release proof is required here). Only the read-only `preflight`
      subcommand touched the real dir; real-dir listing after it shows no
      `measurement.jsonl`, no `measurement_run.json`, no new gates (pasted).
- [x] One commit, message starts `10a:`.

**10b inherits:** the live run, complete-matrix proof, arm-A seed proof,
automatic GPU release, `10b:` commit.

## Ticket log

### 2026-11-11 — build (TDD, red → green)

**Red first** (tests written before the runner existed):

```
$ python -m pytest tests/test_measurement.py -q
ERROR tests/test_measurement.py - ModuleNotFoundError: No module named 'run_measurement'
1 error in 4.43s

$ python -m pytest tests/test_orchestrator.py -q
FAILED tests/test_orchestrator.py::test_stage_command_goes_through_run_safety_and_committed_script
FAILED tests/test_orchestrator.py::test_measurement_stage_is_wired_to_committed_script
2 failed, 23 passed in 2.06s
```

**Built:**

- `scripts/run_measurement.py` (new): `measurement` (seed arm A verbatim, send
  B/C, prove the complete matrix) + `preflight` (strictly read-only zero-send
  precondition check). Complete-matrix arithmetic (`expected_pairs`,
  `matrix_report`: seeded/to-send/logged/remaining/missing/duplicate/outside/
  complete — retries counted, never skipped). `validate_seed` proves the
  discovery log against the manifest hash, the locked arm-A prompt hash and
  the ticket-08 policy, then `measurement_pass` appends the exact discovery
  dicts FIRST (single `"w"` write, no added fields) before any request. Invalid
  JSON → `measurement_invalid.jsonl` + FATAL; request failure → FATAL rc 1
  (resumable, completed pairs skipped); overflow → row logged + FATAL; mixed
  policy / tampered seed rows / hash drift on resume → refuse. Metadata
  `measurement_run.json` written only on a complete matrix; `ticket:
  "10b-measurement"` (the live run belongs to 10b). Reuses `dry_run`
  (TEMPERATURE, MAX_TOKENS, DEFAULT_WINDOW, ARMS, ARM_KEYS, encode_image,
  build_content, fits_window, run_inference, _real_client,
  load_prompt_texts, load_locked_examples), `run_discovery`
  (locked_arm_a_prompt, verify_fixed_policy, load_working), `run_safety`
  (read_log, completed_pairs), `orchestrator.gate_dir_for`, `stage.write_json`,
  `pipeline.context_from_args` — no duplicated math. No rates anywhere.
- `scripts/dry_run.py`: extracted `load_prompt_texts`/`load_locked_examples`
  (behavior-preserving refactor; ticket-08 tests unchanged and green).
- `scripts/orchestrator.py`: `STAGES["measurement"]` rewired from the Phase 0
  placeholder (`run_phase0.py`) to this ticket's committed script; ticket
  `10a`, `produces=("measurement_run.json",)`, `wired=True`. FLOW unchanged.
  `run_phase0.py` itself untouched (still used by `run_sealed.py` — telehandler
  machinery).
- Tests: `tests/test_measurement.py` (new, 24 tests) + `test_orchestrator.py`
  updated (3 assertions; `run_measurement.py` replaces `run_phase0.py` in the
  wrapped-command test, new wiring test).

**Green:**

```
$ python -m pytest tests/test_measurement.py tests/test_orchestrator.py -q
49 passed in 12.57s

$ python -m pytest -q
185 passed in 43.59s
```

(was 160 at ticket-09 checkpoint; +24 measurement +1 orchestrator wiring test.)

### 2026-11-11 — real-dir zero-send proof (preflight, read-only)

```
$ python scripts/run_measurement.py preflight --class concrete_mixer_truck
=== MEASUREMENT PREFLIGHT (ticket 10a build; read-only, zero sends) ===
Gate 03-server-go: answered, elected=True (answers: {'Q1': 'yes'})
Discovery decision: proceed at gate 03c-discovery-decision (arm A seeds verbatim, never re-sent)
Prompt arm-a: sha256 a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af (hash over raw bytes, locked by ticket 08)
Prompt arm-b: sha256 6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a (hash over raw bytes, locked by ticket 08)
Prompt arm-c: sha256 2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca (hash over raw bytes, locked by ticket 08)
Image policy: max_side=0, native bytes (ticket 08 dry_run_summary.json, binding)
Settings: temperature 0.1, max_model_len 8192, max_tokens 512
Working crops: 246
Complete matrix: 738 pairs (246 crops x 3 arms)
Arm A: 246 rows seeded VERBATIM from discovery.jsonl (hash equality proven; never re-sent)
To send (arms B/C): 492 requests (246 crops x 2 arms)
Logged so far: 0 pairs; remaining: 738 requests
ZERO SENDS in this ticket; the server stays stopped.
```

Arm-A hash `a7072c81…bf6af` matches `discovery_run.json:prompt_sha256`
exactly (the seed is the same locked prompt discovery ran). Read-only proof:
real-dir listing after preflight shows no `measurement.jsonl`, no
`measurement_run.json`, no new gates — same 20 files + `gates/03-server-go`,
`03b-discovery-go`, `03c-discovery-decision` as before. The test suite pins
the same property (`test_preflight_is_read_only_and_reports_the_matrix`
asserts byte-for-byte dir equality across preflight).

### 2026-11-11 — 10b launch decision (recorded)

**Independent fallback**, not the orchestrator:

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/run_measurement.py measurement --class concrete_mixer_truck
```

Reason: no orchestrator state exists for the real dir (tickets 04–09 all ran
via fallback), so `orchestrator run` would replay the already-settled gates
01/02/03/03b/03c, and `--frozen-setup` would skip the round elections the
mixer plan keeps (R6/R7 — elections are load-bearing). The orchestrator stays
the clean-start path for future classes; both paths invoke the same committed
script, so the run itself is identical.

**Artifacts (committed in 10b, not here — preflight writes nothing):**
`measurement.jsonl` (738 rows expected: 246 arm-A seed + 492 sent),
`measurement_run.json` (metadata above), `measurement_invalid.jsonl` only if
a reply was ever invalid (fail-closed halt).

**Next:** ticket 10b — the live run under the ticket-02 wrapper
(automatic GPU release on every exit path), then ticket 11 reports numbers.

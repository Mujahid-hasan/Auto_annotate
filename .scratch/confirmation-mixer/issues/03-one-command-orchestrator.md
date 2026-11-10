# 03 — One-command orchestrator (conductor first — option B)

**What to build:** the single entry point — "point at a folder, name the class" —
built NOW as a resumable state machine, before the stages exist. Each later ticket
(04–15) plugs its proven step in as a stage. The mixer run itself is the first
end-to-end orchestrated run, pausing only at the human gates. The agent supervises;
the owner decides at gates; the code does the mechanical work.

**Blocked by:** 01, 02

**Status:** ready-for-agent

- [x] One command takes class + dataset folder. Stage logic will invoke the
      committed class-agnostic scripts — no reimplementation of math, no parallel
      code path that could drift. Missing stages fail with a clear message naming
      the ticket that provides them.
- [x] Resumable state machine: every pause, failure, or interrupt writes state;
      restart continues from the recorded step and never re-sends completed crops
      (ticket 02 lock/resume reused).
- [x] Human gates are explicit pauses with recorded owner responses: design
      screening, definition approval, optional confusion rounds, sealed go-ahead,
      verdict read. No gate is silently auto-approved. Gate UX: contact sheet +
      plain-language answers recorded verbatim — never per-crop CLI interrogation.
- [x] AGENT-FREE OPERATION (owner question 2026-11-10): every gate is answerable
      with no AI agent present — the orchestrator writes a contact sheet + answer
      sheet to disk, the owner fills the sheet in plain language, and `--resume`
      ingests it verbatim. Agent supervision records chat answers into the SAME
      sheet format; both modes produce identical artifacts. No gate may depend on
      a chat session existing. Proof: a `--dry` gate pause/resume cycle driven
      purely from disk files, output pasted.
- [x] GATE NAMING (fixed convention): `reports/confirmation/<class>/gates/<NN>-<name>/`
      with NN in run order — `01-design-screening`, `02-definition`,
      `03-round-1`, `04-round-2` (only if elected), `05-sealed-go`, `06-verdict`.
      Each folder holds `answers.txt` (pre-created slots, owner fills in Notepad
      or the agent records chat answers verbatim); `contact_sheet.jpg` (split
      `contact_sheet_01.jpg`, `_02`, … if large) wherever pictures are needed;
      and `gate.json` (state, timestamps, answer-file hash). `--resume` reads
      only these files. Nothing is written inside dataset folders.
- [x] All fail-closed gates (separation, FR ceiling, window overflow, sealed
      preconditions) halt the orchestrator exactly as they halt individual tickets.
- [x] Automatic GPU release on every exit path — completion, failure, interrupt
      (ticket 02 wrapper); pasted nvidia-smi proof required.
- [x] FALLBACK: every stage stays independently runnable by its own command, so a
      driver failure never blocks the experiment — the stage runs directly under
      the same strict criteria.
- [x] `--dry` mode exercises the state machine and mechanical stages without
      sends. End-to-end proof with real sends is the mixer run itself; the sealed
      box is never re-sent by any test, ever.
- [x] Frozen-setup mode designed in from the start: for a class with approved
      definition + examples + dial (e.g., a new-site transfer run), gates 1–3 are
      absent — folder in → verdict out.
- [x] One commit, message starts `03:` (owner approved 2026-11-10 — R1).

---

## Result (2026-11-10) — implementation + disk proof, awaiting the owner's commit word

Built: `scripts/orchestrator.py` (state machine, gate files, `--dry`,
`--frozen-setup`, `answer`), tests `tests/test_orchestrator.py` (19).
Full suite: `109 passed in 27.16s`.

Two owner-safety guards the review added: `answer` refuses to overwrite words
already written into `answers.txt` (only a pristine template may be replaced),
and a declined election needs one word (`--text no`) — the detail slot is
padded as "round declined". `.gitignore` now ignores `reports/**/gates/` and
`reports/**/orchestrator/` so `git add -A` cannot sweep the owner's answers.

**Bar 1 — a `--dry` pause/resume cycle driven only by files on disk.** Scratch
out-dir so the dry state can never poison the real mixer run:

```
> python scripts\orchestrator.py run --class concrete_mixer_truck --dry --out-dir reports\confirmation\mixer-dry03
Orchestrator start: class=concrete_mixer_truck dry=True frozen_setup=False
Dataset: ...\Datasets\concrete_mixer_truck_all_all_20261103_172908
DRY: stage preflight simulated (ticket 04; no sends)
DRY: stage design-screening simulated (ticket 05; no sends)

PAUSED at gate 01-design-screening (ticket 05): answers.txt is unchanged - fill every Answer: line, save, then resume
  Fill in: reports\confirmation\mixer-dry03\gates\01-design-screening\answers.txt
  Then:    python scripts/orchestrator.py resume --class concrete_mixer_truck --dry --out-dir "reports\confirmation\mixer-dry03"
  No gate is auto-approved; nothing advances until the file changes.
EXIT=3
```

`answers.txt` was then edited by hand (two slots filled), and:

```
> python scripts\orchestrator.py resume --class concrete_mixer_truck --dry --out-dir reports\confirmation\mixer-dry03
Gate 01-design-screening: answers ingested verbatim.
DRY: stage definition simulated (ticket 06; no sends)

PAUSED at gate 02-definition (ticket 06): answers.txt is unchanged - fill every Answer: line, save, then resume
  Fill in: reports\confirmation\mixer-dry03\gates\02-definition\answers.txt
  Then:    python scripts/orchestrator.py resume --class concrete_mixer_truck --dry --out-dir "reports\confirmation\mixer-dry03"
  No gate is auto-approved; nothing advances until the file changes.
EXIT=3
```

`gates/01-design-screening/gate.json` after ingest:

```
"status": "answered",
"answers": {"Q1": "yes, every screened crop is recorded as spent",
            "Q2": "none"},
"template_sha256": "21bfc9305f061607...",
"answer_file_sha256": "aed917285058b046...",
"answer_channel": "disk",
"answered": "2026-11-10T13:43:11+00:00"
```

State after the resume: `"status": "blocked-on-owner", "step_index": 4,
"gate": {"id": "02-definition"}`.

**Bar 2 — a missing stage fails and names its ticket.**

```
> python scripts/orchestrator.py run --class concrete_mixer_truck --out-dir reports\confirmation\mixer-real03
FATAL: stage preflight is not wired yet - ticket 04 provides it (scripts/preflight.py). Nothing was run; state is recorded at reports\confirmation\mixer-real03\orchestrator\state.json.
EXIT=2
```

State: `"status": "blocked-on-missing-stage", "step_index": 0`.

**No reimplementation.** `build_wrapped_command` produces exactly
`python scripts/run_safety.py run --out-dir <out> [--manage-server] -- python
scripts/<stage>.py ... --class <class> --experiment <experiment>`; the test
asserts the argv. Stages are deliberately unwired (conductor first): tickets
04–15 flip their registry entry after proving the step. Each stage keeps its
independent command.

**GPU proof.** No stage in this ticket started the server (all simulated; no
wired stage executed). After the runs:

```
lock: free at ...\.runner.lock (no owner record)
0, 314      <- miraz, untouched
1, 4        <- released/idle baseline
2, 4
3, 4
4, 4
5, 3936     <- miraz, untouched
port 9013 listening sockets: 0
```

**Bug the proof caught:** `write_text` translated `\n` to `\r\n` on Windows, so
an *untouched* answer sheet hashed as edited. Fixed by writing bytes; the test
now asserts the gate is `waiting`, not merely that the run paused.

Pause, stage failure, missing artifact/OSError and Ctrl-C all write state before
exiting; resume retries the same step (dedupe of completed crops stays in the
ticket-02 wrapper, not here).

Scratch artifacts (`reports/confirmation/mixer-dry03/`) are untracked and are
not the mixer run; the real run writes `reports/confirmation/mixer/`.
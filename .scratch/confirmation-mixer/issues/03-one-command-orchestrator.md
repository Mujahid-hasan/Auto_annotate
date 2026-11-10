# 03 — One-command orchestrator (conductor first — option B)

**What to build:** the single entry point — "point at a folder, name the class" —
built NOW as a resumable state machine, before the stages exist. Each later ticket
(04–15) plugs its proven step in as a stage. The mixer run itself is the first
end-to-end orchestrated run, pausing only at the human gates. The agent supervises;
the owner decides at gates; the code does the mechanical work.

**Blocked by:** 01, 02

**Status:** ready-for-agent

- [ ] One command takes class + dataset folder. Stage logic will invoke the
      committed class-agnostic scripts — no reimplementation of math, no parallel
      code path that could drift. Missing stages fail with a clear message naming
      the ticket that provides them.
- [ ] Resumable state machine: every pause, failure, or interrupt writes state;
      restart continues from the recorded step and never re-sends completed crops
      (ticket 02 lock/resume reused).
- [ ] Human gates are explicit pauses with recorded owner responses: design
      screening, definition approval, optional confusion rounds, sealed go-ahead,
      verdict read. No gate is silently auto-approved. Gate UX: contact sheet +
      plain-language answers recorded verbatim — never per-crop CLI interrogation.
- [ ] AGENT-FREE OPERATION (owner question 2026-11-10): every gate is answerable
      with no AI agent present — the orchestrator writes a contact sheet + answer
      sheet to disk, the owner fills the sheet in plain language, and `--resume`
      ingests it verbatim. Agent supervision records chat answers into the SAME
      sheet format; both modes produce identical artifacts. No gate may depend on
      a chat session existing. Proof: a `--dry` gate pause/resume cycle driven
      purely from disk files, output pasted.
- [ ] GATE NAMING (fixed convention): `reports/confirmation/<class>/gates/<NN>-<name>/`
      with NN in run order — `01-design-screening`, `02-definition`,
      `03-round-1`, `04-round-2` (only if elected), `05-sealed-go`, `06-verdict`.
      Each folder holds `answers.txt` (pre-created slots, owner fills in Notepad
      or the agent records chat answers verbatim); `contact_sheet.jpg` (split
      `contact_sheet_01.jpg`, `_02`, … if large) wherever pictures are needed;
      and `gate.json` (state, timestamps, answer-file hash). `--resume` reads
      only these files. Nothing is written inside dataset folders.
- [ ] All fail-closed gates (separation, FR ceiling, window overflow, sealed
      preconditions) halt the orchestrator exactly as they halt individual tickets.
- [ ] Automatic GPU release on every exit path — completion, failure, interrupt
      (ticket 02 wrapper); pasted nvidia-smi proof required.
- [ ] FALLBACK: every stage stays independently runnable by its own command, so a
      driver failure never blocks the experiment — the stage runs directly under
      the same strict criteria.
- [ ] `--dry` mode exercises the state machine and mechanical stages without
      sends. End-to-end proof with real sends is the mixer run itself; the sealed
      box is never re-sent by any test, ever.
- [ ] Frozen-setup mode designed in from the start: for a class with approved
      definition + examples + dial (e.g., a new-site transfer run), gates 1–3 are
      absent — folder in → verdict out.
- [ ] One commit, message starts `03:`.
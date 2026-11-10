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
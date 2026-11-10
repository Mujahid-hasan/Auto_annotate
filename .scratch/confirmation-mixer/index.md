# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (APPROVED 2026-11-10, FR ceiling ≤ 10%).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: OPEN — the owner approved the plan as drafted on 2026-11-10
(FR ceiling ≤ 10%). Ticket 02 is resolved; ticket 03 may start. In-run human
gates remain: definition approval (ticket 06) and server go-ahead before the
first send (ticket 08).**

**Order: option B (owner-approved 2026-11-10) — conductor first.** The
orchestrator (03) is built right after the prefactor and safety wrapper; every
later stage plugs into it; the mixer run is the first end-to-end automated run
with human pauses. Every stage stays independently runnable as the fallback.

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Class-agnostic pipeline (prefactor) | resolved | — |
| 02 | Runner safety: lock, resume, auto GPU release | resolved | 01 |
| 03 | One-command orchestrator (conductor first) | in-progress (implemented; dry proof passed; awaiting owner commit) | 01, 02 |
| 04 | Mixer integrity preflight | in-progress (awaiting owner commit) | 01, 03 |
| 05 | Design-set screening + owner session | ready-for-agent | 04 |
| 06 | Mixer definition, approved + hash-locked | ready-for-agent | 05 |
| 07 | Staging + 75/25 image-level split | ready-for-agent | 04, 06 |
| 08 | Dry run + token measurement, 3 arms | ready-for-agent | 02, 03, 07 |
| 09 | Discovery pass (arm A) | ready-for-agent | 08 |
| 10 | Measurement: all 3 arms, working set | ready-for-agent | 09 |
| 11 | Score, curves, arm selection — hard gates | ready-for-agent | 10 |
| 12 | HITL round 1 (owner-gated, working-set inputs only) | ready-for-agent | 11 |
| 13 | HITL round 2 (conditional) — then freeze | ready-for-agent | 12 |
| 14 | Open the sealed box, once | ready-for-agent | 11, 13 |
| 15 | Report + owner review | ready-for-agent | 14 |

Roles: the orchestrator does the mechanical work; the agent supervises (launch,
monitor, present gates, record answers, verify outputs, handle halts); the owner
decides at the five human gates and nowhere else.

## Frontier right now

**Ticket 03 — one-command orchestrator (conductor first).** Status 2026-11-10:
implemented in `scripts/orchestrator.py` (19 tests, 109 total); the disk-driven
`--dry` gate pause/resume cycle, the missing-stage failure naming ticket 04, and
the idle-GPU proof are pasted in the ticket file. Owner answers already in
answers.txt are never overwritten, a declined election takes one word, and
gate/orchestrator state is gitignored. Awaiting the owner's commit
word (R1). No server was started. Ticket 02 is resolved (2026-11-10): `scripts/run_safety.py` holds a machine-wide OS byte lock
(second runner FATAL, even into a different out-dir), resumes from the log with
zero duplicate sends (at most the one in-flight pair) and earliest-reply dedupe,
and stops the server + proves GPU 1,2 release and a closed port 9013 on
completion, failure and Ctrl-C (28 new tests, 90 total; evidence in the ticket
file). The chain continues 03 → 04 → … → 15: every stage ticket (04–15) plugs
its step into the orchestrator as it lands (ORCHESTRATOR PLUG-IN criterion) and
keeps its independent fallback command. Each ticket runs in its own fresh chat
(R9).

## Status vocabulary

`ready-for-agent` (all blockers resolved, may start) · `in-progress` ·
`blocked-on-owner` (a HUMAN GATE inside the ticket is waiting) · `resolved`
(all acceptance criteria checked, output pasted, committed) · `skipped-with-record`
(only ticket 13, if the owner freezes after round 1).

## Rules for every ticket

- **R1 — One ticket per run, one commit per ticket**, number at the start of the
  message. Check `git status --ignored` before committing; never add `ssh.json`.
- **R2 — No claim without pasted output.** Acceptance criteria are fail-closed:
  a violation halts the ticket, never warns-and-continues.
- **R3 — TDD at every deterministic seam** (exclusion arithmetic, split math,
  scoring math, dial/selection rules, gates). Never unit-test model behaviour.
- **R4 — Nothing written inside dataset folders.** Outputs go to
  `reports/confirmation/mixer/`. Labels join locally only, after replies exist;
  labels never in prompts, filenames, directory names, or server logs.
- **R5 — Sealed hygiene (structural, no ceremony).** Held-back side stays
  label-free until ticket 14; labels join only via the opening script. Round
  tooling (12–13) accepts working-set inputs only — sealed paths rejected by the
  tooling itself. Ticket 14 runs in its own fresh session (inherent: one ticket
  per session) and makes no tuning decisions. No read-list attestations.
- **R6 — Automatic GPU release.** Every ticket that starts the server ends with
  the server stopped and `nvidia-smi` proving GPUs 1,2 at idle baseline — on
  completion AND on failure (ticket 02 wrapper). No pasted release output, no
  resolution. GPUs 0 and 5 are miraz's — never touch. Do not poll SSH (port-22
  limiter); httpx uses `trust_env=False`.
- **R7 — Owner property:** temperature, definition, bar, round elections, FR
  ceiling. Never silently "correct" an owner decision; ask.
- **R8 — Prompt hashes over raw bytes.** One runner instance at a time (lock).
  `seen_class` is the model's claim, never ground truth. Never pool classes.
- **R9 — Keep each ticket short (owner rule 2026-11-10).** One ticket = one
  fresh chat, and the work must fit comfortably inside that chat's context
  window. Read only what the ticket needs; if a ticket starts to balloon,
  stop and split it on the board before continuing — never limp to the end
  of an exhausted context. (This is about the chat window, not the vLLM
  server's `MAXLEN`.)
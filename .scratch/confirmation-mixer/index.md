# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (DRAFT — see global gate).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: no ticket starts until the owner approves the confirmation plan
(open items 1–3 in plan §13). No experiment runs before that.**

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Class-agnostic pipeline (prefactor) | ready-for-agent | — (global gate) |
| 02 | Runner safety: lock, resume, auto GPU release | ready-for-agent | 01 |
| 03 | Mixer integrity preflight | ready-for-agent | 01 |
| 04 | Design-set screening + owner session | ready-for-agent | 03 |
| 05 | Mixer definition, approved + hash-locked | ready-for-agent | 04 |
| 06 | Staging + 75/25 image-level split | ready-for-agent | 03, 05 |
| 07 | Dry run + token measurement, 3 arms | ready-for-agent | 02, 06 |
| 08 | Discovery pass (arm A) | ready-for-agent | 07 |
| 09 | Measurement: all 3 arms, working set | ready-for-agent | 08 |
| 10 | Score, curves, arm selection — hard gates | ready-for-agent | 09 |
| 11 | HITL round 1 (owner-gated, working-set inputs only) | ready-for-agent | 10 |
| 12 | HITL round 2 (conditional) — then freeze | ready-for-agent | 11 |
| 13 | Open the sealed box, once | ready-for-agent | 10, 12 |
| 14 | Report + owner review | ready-for-agent | 13 |

## Frontier right now

**Nothing.** The global gate is closed: the owner has approved the ticket
breakdown (2026-11-10) but not yet the plan itself (FR ceiling, percentages,
round cap, C-arm rule). When the plan is approved, the frontier is **01**;
after 01 resolves, **02 and 03** can proceed in parallel.

## Status vocabulary

`ready-for-agent` (all blockers resolved, may start) · `in-progress` ·
`blocked-on-owner` (a HUMAN GATE inside the ticket is waiting) · `resolved`
(all acceptance criteria checked, output pasted, committed) · `skipped-with-record`
(only ticket 12, if the owner freezes after round 1).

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
  label-free until ticket 13; labels join only via the opening script. Round
  tooling (11–12) accepts working-set inputs only — sealed paths rejected by the
  tooling itself. Ticket 13 runs in its own fresh session (inherent: one ticket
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
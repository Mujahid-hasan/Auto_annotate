# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (APPROVED 2026-11-10, FR ceiling ≤ 10%).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: OPEN — the owner approved the plan as drafted on 2026-11-10
(FR ceiling ≤ 10%). Tickets 01–10b are resolved; the mixer definition is
approved and hash-locked (06, arm A `a7072c81…`). The server go-ahead for the
first send was given 2026-11-11 (ticket 08, gate `03-server-go`); the
discovery gates were answered 2026-11-11 (ticket 09: `03b` yes, `03c`
proceed). Remaining in-run human gates: round elections (tickets 12b–13b)
and the owner review (ticket 15).**

**Order: option B (owner-approved 2026-11-10) — conductor first.** The
orchestrator (03) is built right after the prefactor and safety wrapper; every
later stage plugs into it; the mixer run is the first end-to-end automated run
with human pauses. Every stage stays independently runnable as the fallback.

**Split record (owner-approved 2026-11-11, R9):** the heavy tickets are split
so a chat either BUILDS code or RUNS the machine — never both. 10 → 10a/10b,
12 → 12a/12b/12c, 13 → 13a/13b. Tickets 09, 11, 14, 15 stay whole (owner chose
"split only the heavy tickets"). No acceptance criterion changed — criteria
were only distributed across the lettered tickets. Each lettered ticket is one
fresh chat and one commit (`10a:`, `10b:`, …). Build tickets never send; run
tickets write no new code.

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Class-agnostic pipeline (prefactor) | resolved | — |
| 02 | Runner safety: lock, resume, auto GPU release | resolved | 01 |
| 03 | One-command orchestrator (conductor first) | resolved (610ba08) | 01, 02 |
| 04 | Mixer integrity preflight | resolved (64f54be) | 01, 03 |
| 05 | Design-set screening + owner session | resolved | 04 |
| 06 | Mixer definition, approved + hash-locked | resolved | 05 |
| 07 | Staging + 75/25 image-level split | resolved (2b3d168) | 04, 06 |
| 08 | Dry run + token measurement, 3 arms | resolved (20d63d2) | 02, 03, 07 |
| 09 | Discovery pass (arm A) — live run + decision | resolved | 08 |
| 10a | Measurement build: runner + plug-in, no sends | resolved | 09 |
| 10b | Measurement live run: all 3 arms, working set | resolved | 10a |
| 11 | Score, curves, arm selection — hard gates | failed (separation) | 10b |
| 12a | Round-1 tooling build (no sends, no election yet) | ready-for-agent | 11 |
| 12b | Round-1 owner session: election, answers, card | ready-for-agent | 12a |
| 12c | Round-1 re-run + re-score | ready-for-agent | 12b |
| 13a | Round-2 prep: answers + card (conditional) | ready-for-agent | 12c |
| 13b | Round-2 re-run + freeze record (conditional) | ready-for-agent | 13a |
| 14 | Open the sealed box, once | ready-for-agent | 11, 13b (or 13 skipped-with-record) |
| 15 | Report + owner review | ready-for-agent | 14 |

Roles: the orchestrator does the mechanical work; the agent supervises (launch,
monitor, present gates, record answers, verify outputs, handle halts); the owner
decides at the five human gates and nowhere else.

## Frontier right now

**Ticket 11 — score, curves, arm selection (the hard gates), READY.** Ticket
10b is resolved (2026-11-11): the complete crop×arm matrix exists on disk —
`reports/confirmation/concrete_mixer_truck/measurement.jsonl`, 738 rows =
246 working crops × arms A/B/C, each pair exactly once (246 arm-A rows
seeded VERBATIM from the discovery records, 492 requests sent, invalid JSON
0, downscaled 0, all_fit, duplicate_rows 0, complete 738/738); metadata in
`measurement_run.json` (ticket `10b-measurement`); GPUs 1,2 released and
port 9013 refused (pasted in the ticket). No rates reported anywhere —
counts only until this ticket. Ticket 11 joins labels LOCALLY (labels never
in prompts/logs; join via annotations/staged mapping only, hash-verified),
builds the full curve with Wilson 95% intervals, the mechanical dial per
arm, the pre-registered arm winner, and the two fail-closed gates that
decide whether the sealed box may ever open: SEPARATION (100% of raw false
accepts below the chosen dial's confidence, any FA at/above → FATAL, no
sealed opening) and FR at the dial vs the owner's ceiling (≤ 10% of good
crops, plan §9). Winner arm + dial + prompt hashes go to the carry-forward
record — the ONLY configuration ticket 14 may send. No sends, no server.
TDD first (`tests/test_scoring.py` pattern from Phase 0 ticket 08; arm
selection, separation, FR-at-dial rules are deterministic seams).

**Sequence after 11:** 12a (build) → 12b (owner session) → 12c (run) →
[13a → 13b, only if round 2 elected] → 14 → 15.

## Status vocabulary

`ready-for-agent` (all blockers resolved, may start) · `in-progress` ·
`blocked-on-owner` (a HUMAN GATE inside the ticket is waiting) · `resolved`
(all acceptance criteria checked, output pasted, committed) · `skipped-with-record`
(12c if the owner skips round 1 at 12b; 13a/13b if the owner skips round 1 or
freezes after round 1 — the freeze record is written by the ticket that records
the skip/freeze: 12b, 12c, or 13b).

## Rules for every ticket

- **R1 — One ticket per run, one commit per ticket**, number at the start of the
  message. Lettered tickets (10a/10b, …) each count as one ticket: one fresh
  chat, one commit. Check `git status --ignored` before committing; never add
  `ssh.json`.
- **R2 — No claim without pasted output.** Acceptance criteria are fail-closed:
  a violation halts the ticket, never warns-and-continues.
- **R3 — TDD at every deterministic seam** (exclusion arithmetic, split math,
  scoring math, dial/selection rules, gates). Never unit-test model behaviour.
- **R4 — Nothing written inside dataset folders.** Outputs go to
  `reports/confirmation/mixer/`. Labels join locally only, after replies exist;
  labels never in prompts, filenames, directory names, or server logs.
- **R5 — Sealed hygiene (structural, no ceremony).** Held-back side stays
  label-free until ticket 14; labels join only via the opening script. Round
  tooling (12a–13b) accepts working-set inputs only — sealed paths rejected by the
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
  server's `MAXLEN`.) The 2026-11-11 split of 10/12/13 is this rule applied
  ahead of time: build chats never send, run chats write no new code.
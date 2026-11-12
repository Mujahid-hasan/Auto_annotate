# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (APPROVED 2026-11-10, FR ceiling ≤ 10%).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: OPEN — the owner approved the plan as drafted on 2026-11-10
(FR ceiling ≤ 10%). Tickets 01–12c are resolved; the mixer definition is
approved and hash-locked (06, arm A `a7072c81…`). The server go-ahead for the
first send was given 2026-11-11 (ticket 08, gate `03-server-go`); the
discovery gates were answered 2026-11-11 (ticket 09: `03b` yes, `03c`
proceed); the round-1 election was answered 2026-11-11 (ticket 12b: `04-round-1`
yes, card v01 published); the round-1 re-run was scored 2026-11-12 (ticket 12c:
separation STILL fails on c0107, carry-forward refused) and the owner elected
**round 2** ("Round 2 (target c0107)"). Remaining in-run human gates: the
round-2 election + confusions (ticket 13a, gate `05-round-2`), the round-2-or-
freeze decision after the re-run (ticket 13b), and the owner review (ticket 15).**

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
| 11 | Score, curves, arm selection — hard gates | resolved — separation FAIL (c0107 at dial); carry-forward refused | 10b |
| 12a | Round-1 tooling build (no sends, no election yet) | resolved (39e3171) | 11 |
| 12b | Round-1 owner session: election, answers, card | resolved (election yes, card v01) | 12a |
| 12c | Round-1 re-run + re-score | resolved — separation FAIL (c0107 at dial); owner elected round 2 | 12b |
| 13a | Round-2 prep: answers + card (conditional) | ready-for-agent | 12c |
| 13b | Round-2 re-run + freeze record (conditional) | ready-for-agent | 13a |
| 14 | Open the sealed box, once | ready-for-agent | 11, 13b (or 13 skipped-with-record) |
| 15 | Report + owner review | ready-for-agent | 14 |

Roles: the orchestrator does the mechanical work; the agent supervises (launch,
monitor, present gates, record answers, verify outputs, handle halts); the owner
decides at the five human gates and nowhere else.

## Frontier right now

**Ticket 12c — round-1 RE-RUN + RE-SCORE: RESOLVED 2026-11-12.** All three arms
re-sent on the 246 working crops under card v01 (738/738 pairs, NO discovery
seed), re-scored via the ticket-11 seam. Mechanical selection changed
**arm-c → arm-b**, dial **0.9**: touches 14/246 = 5.69% (PASS), FA 1/161 = 0.62%
(≤1%), FR 0/85 = 0% (≤10%). But the **SEPARATION GATE STILL FAILS** — c0107
sits at conf 0.9 = the dial in arm-b (and 0.95 = the dial in arm-c). Card v01
fixed 5 of the 9 round-1 arm-a confusions (arm-a raw FAs 9 → 4, c0107 cleared
in arm-a), but **c0107 persists in arm-b and arm-c exactly at each arm's dial**
— the entire blocker is now one crop. Carry-forward REFUSED again
(`carry_forward.json` absent, `carry_forward: null`); the sealed box stays shut.
GPU release VERIFIED (completion, GPUs 1,2 at 4 MiB, port 9013 refused);
`round.json` rebuilds byte-identical (verify, sha256 `aa1b36fb…`). Two incidents
recorded for ticket 15: (A) the owner's PC restart orphaned the remote server —
stopped via the wrapper's own mechanism; (B) a NULL crash-tail merged on resume —
repaired data-only (737 valid rows preserved byte-for-byte, the one missing pair
re-sent), no rate or reply hand-edited. **Owner elected round 2** verbatim:
"Round 2 (target c0107)". Evidence pasted in the ticket file.

**History:** 12a (`39e3171`) built the round machinery (262 tests, zero sends);
12b (`47dfb65`) ran the owner session — election `04-round-1` yes, 9 verbatim
directives, immutable card v01 published (`944b8c47…`→`f7061f6a…`, chain head
v01 verified). 11 (`bc5167b`+`462be5e`) first refused carry-forward on c0107.

**Next chat starts ticket 13a — round-2 PREP: owner answers + card v02** (build-
style owner session, NO sends, NO new code — 12a tooling). Precondition verified
from 12c's log: the owner elected round 2. 13a creates and answers gate
`05-round-2` (election + the confusions to fix in this last round + the round-2
contact sheet), records the owner's answers verbatim, and publishes immutable
card **v02** via `apply-card --round 2` (diff + new raw-byte prompt hashes
committed together; v01 stays in history). The server stays stopped. 13a/13b are
NOT skipped (round 2 was elected). `round.json.next_decision` stays `"pending"`
until 13a formalizes gate `05-round-2`.

**Sequence after 13a:** 13b (round-2 re-run + freeze record, GPU release) →
14 (sealed opening, only if carry-forward becomes eligible) → 15 (report).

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
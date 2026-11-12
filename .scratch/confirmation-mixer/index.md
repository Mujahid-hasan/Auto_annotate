# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (APPROVED 2026-11-10, FR ceiling ≤ 10%).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: OPEN — the owner approved the plan as drafted on 2026-11-10
(FR ceiling ≤ 10%). Tickets 01–10b are resolved; the mixer definition is
approved and hash-locked (06, arm A `a7072c81…`). The server go-ahead for the
first send was given 2026-11-11 (ticket 08, gate `03-server-go`); the
discovery gates were answered 2026-11-11 (ticket 09: `03b` yes, `03c`
proceed); the round-1 election was answered 2026-11-11 (ticket 12b: `04-round-1`
yes, card v01 published). Remaining in-run human gates: the round-2-or-freeze
decision (tickets 12c–13b) and the owner review (ticket 15).**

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
| 12c | Round-1 re-run + re-score | ready-for-agent | 12b |
| 13a | Round-2 prep: answers + card (conditional) | ready-for-agent | 12c |
| 13b | Round-2 re-run + freeze record (conditional) | ready-for-agent | 13a |
| 14 | Open the sealed box, once | ready-for-agent | 11, 13b (or 13 skipped-with-record) |
| 15 | Report + owner review | ready-for-agent | 14 |

Roles: the orchestrator does the mechanical work; the agent supervises (launch,
monitor, present gates, record answers, verify outputs, handle halts); the owner
decides at the five human gates and nowhere else.

## Frontier right now

**Ticket 12a — HITL round tooling build: RESOLVED 2026-11-11 (`39e3171`).**
Ticket 11 is resolved (`bc5167b`, `462be5e`): arm-c selected at dial 0.9
(touches 13/246 = 5.28%, FA 1/161 = 0.62%, FR 0/85 = 0%), but the SEPARATION
GATE FAILED — c0107 sits at the dial (conf 0.9) — so carry-forward is refused
and the sealed box may NOT open until a HITL round fixes it. 12a built the
full round machinery (`scripts/hitl_round.py` + `view_crop.py`, runner/scorer
seams, orchestrator round stages, freeze delegation): 262 tests green,
baseline re-score byte-identical, real-dir prepare/preflight proven (9-row
queue = ticket-11 arm-A raw FAs, c0107 marked; v00 reproduces the locked
prompt hashes; 738 planned pairs; 246/246 crop hashes valid),
apply-card/run/verify refuse fail-closed before the election, zero sends,
server stopped (port 9013 refused). Evidence pasted in the ticket file.

**Ticket 12b — round-1 OWNER SESSION: RESOLVED 2026-11-11.** Election at gate
`04-round-1` answered **yes** (verbatim, `elected=true`, answer hash
`f9ff7cb4…`); the owner reviewed all 9 confusions from the contact sheet
(owner-approved sheet-first tweak) and wrote a verbatim `label_directive` per
row; the owner asked the agent to improve the card wording for the model and
approved the draft. `apply-card --round 1` published immutable **v01**
(card `944b8c47…`→`f7061f6a…`; all three prompt hashes changed, arm-a
`a7072c81…`→`6794d98d…`; 19 example slots unchanged; chain head v01 VERIFIED;
diff + raw-byte hashes recorded). ZERO sends, NO new code, server stayed
stopped (port 9013 refused); 262 tests green. Evidence in the ticket file.

**Next chat starts ticket 12c — the round-1 RE-RUN + RE-SCORE** (run ticket, no
new code): `hitl_round.py run --round 1` reruns ALL three arms on the 246
working crops under the v01 prompts (738 pairs, no discovery seed), re-scores
via the ticket-11 seam, writes `hitl/round-01/round.json`, and releases the
GPUs. The owner then decides round-2-or-freeze. If every hard gate passes,
`carry_forward.json` is written and the sealed box may open at ticket 14.

**Sequence after 12c:** [13a → 13b, only if round 2 elected] → 14 → 15.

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
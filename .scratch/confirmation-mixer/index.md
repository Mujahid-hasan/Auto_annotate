# Ticket board — mixer confirmation

Plan: `docs/verification/CONFIRMATION-PLAN.md` (APPROVED 2026-11-10, FR ceiling ≤ 10%).
One line per ticket. Update the ticket's own file first, then this board.

**GLOBAL GATE: OPEN — the owner approved the plan as drafted on 2026-11-10
(FR ceiling ≤ 10%). Tickets 01–14b are resolved; the mixer definition is
approved and hash-locked (06, arm A `a7072c81…`). The server go-ahead for the
first send was given 2026-11-11 (ticket 08, gate `03-server-go`); the
discovery gates were answered 2026-11-11 (ticket 09: `03b` yes, `03c`
proceed); the round-1 election was answered 2026-11-11 (ticket 12b: `04-round-1`
yes, card v01 published); the round-1 re-run was scored 2026-11-12 (ticket 12c:
separation STILL fails on c0107, carry-forward refused) and the owner elected
**round 2** ("Round 2 (target c0107)"); the round-2 election + confusions were
answered 2026-11-12 (ticket 13a: `05-round-2` yes, 4 verbatim directives, card
v02 published); the round-2 re-run was scored 2026-11-12 (ticket 13b: 738/738
under v02, selection arm-b → arm-a at dial 0.0, separation FAILS on c0127 —
carry-forward REFUSED at the round cap, card frozen at v02, GPU release
VERIFIED) and the owner APPROVED the re-score + freeze the same day
("Approve — commit 13b"). The owner then authorized a ONE-TIME DIAGNOSTIC
sealed opening (2026-11-12, ticket 14: conscious plan-§7 override, verdict
stays REFUSED, the 82 are expendable — next card validates on fresh data).
The sealed gate `06-sealed-go` was recorded verbatim and the box opened ONCE
under the ticket-02 wrapper (14b: 82/82, 0 invalid JSON, re-open FATAL verified,
GPU release VERIFIED; verdict stays REFUSED). Remaining human gate: the owner
review (15).**

**Order: option B (owner-approved 2026-11-10) — conductor first.** The
orchestrator (03) is built right after the prefactor and safety wrapper; every
later stage plugs into it; the mixer run is the first end-to-end automated run
with human pauses. Every stage stays independently runnable as the fallback.

**Split record (owner-approved 2026-11-11, R9):** the heavy tickets are split
so a chat either BUILDS code or RUNS the machine — never both. 10 → 10a/10b,
12 → 12a/12b/12c, 13 → 13a/13b, 14 → 14a/14b (owner-authorized 2026-11-12 in
the ticket-14 kickoff). Tickets 09, 11, 15 stay whole (owner chose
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
| 13a | Round-2 prep: answers + card (conditional) | resolved (election yes, card v02) | 12c |
| 13b | Round-2 re-run + freeze record (conditional) | resolved — separation FAIL (c0127 at dial 0.0); carry-forward refused; freeze written (round-cap); owner approved | 13a |
| 14a | Sealed opening BUILD: mixer runner + scorer + plug-in, no sends | resolved — zero sends; 296 tests; Phase 0 re-score byte-identical; owner §7 override | 11, 13b |
| 14b | Sealed opening RUN: gate verbatim, 82 × arm-a once, diagnostic score | resolved — gate answered verbatim; 82/82, 0 invalid JSON, 0 downscaled, all_fit; sealed FA 1/57 = 1.75%, touches 2/82 = 2.44%; verdict REFUSED; live re-open FATAL (zero sends); GPU release VERIFIED | 14a |
| 15 | Report + owner review | ready-for-agent — report drafted on the refused working outcome; sealed diagnostic section + owner-review addendum to add | 14b |

Roles: the orchestrator does the mechanical work; the agent supervises (launch,
monitor, present gates, record answers, verify outputs, handle halts); the owner
decides at the five human gates and nowhere else.

## Frontier right now

**Ticket 14b — SEALED OPENING RUN (owner override, 2026-11-12) — RESOLVED.**
The owner authorized opening the sealed 82 ONCE as a DIAGNOSTIC, not a
certification — they have abundant unannotated data and will validate the next
card on fresh data, so the 82 are expendable. This consciously overrides plan §7
("no sealed opening on separation failure"). The verdict stays REFUSED; the
sealed number is informational. Gate `06-sealed-go` was recorded verbatim
(`answers.txt` sha256 `d4e634a9…`, both answer slots filled from the owner words,
no paraphrase) and the committed 14a script ran under the ticket-02 wrapper:
**82/82 pairs, arm-a only, exactly once, 0 invalid JSON, 0 downscaled, all_fit**,
temp 0.1, native bytes, MAXLEN 8192. Labels joined LOCALLY, identity re-derived
from seed 20261110 (246 working / 82 held byte-equal), `box_opened.json` written
after 82/82. Diagnostic at the frozen dial: sealed **FA 1/57 = 1.75%**, FR 1/25 =
4.00%, flag 1/82, coverage 81/82, **touches 2/82 = 2.44%** (twins-allowed);
strict: FA 1/51, FR 0/20, touches 2/71 (11 example-image crops dropped). Neither
downgrade rule triggered; verdict **REFUSED**. The live re-open attempt exited
FATAL rc 1 with zero sends and `sealed.jsonl` bytes unchanged; automatic GPU
release VERIFIED on both paths (GPUs 1,2 at 4 MiB, port 9013 refused). No new
code. Evidence pasted in the ticket file.

**Ticket 15 — REPORT + OWNER REVIEW on the refused outcome — the frontier.**
Ticket 13b is
resolved (2026-11-12, owner approved: "Approve — commit 13b"): all three arms
re-sent on the 246 working crops under card v02 (738/738 pairs, NO discovery
seed, one invocation, 0 invalid JSON, 0 downscaled, all_fit; prompt max 5737
avg 2359.3, latency avg 1.38 s). Re-score via the ticket-11 seam: selection
**arm-b → arm-a**, dial **0.9 → 0.0** — touches 3/246 = 1.22% (PASS), FA
1/161 = 0.62% (PASS), FR 1/85 = 1.18% (≤10%, PASS; c0023 new). **SEPARATION
FAILS**: arm-a's one raw FA c0127@0.85 sits at/above the dial 0.0 (the dial
collapsed to 0.0 because raw FA is already ≤1% at threshold 0 — fixed
plan-§8 mechanics). **c0107 (the round-2 target) is CLEARED in arm-a**
(verdict bad, seen_class concrete_pump_truck) but persists in arm-b @0.95
and arm-c @0.9 = each dial. c0243/c0318 cleared everywhere; c0237 persists
in b/c @0.85 (below dials). Carry-forward REFUSED (`carry_forward.json`
absent); terminal **freeze.json written (round-cap)** — final card v02
`cb41fb7b…`, final prompts v02, refused carry-forward with the candidate
arm-a @ 0.0 kept as evidence. Post-freeze mutation refusal proven
(apply-card FATAL, preflight blocked, round 3 rejected by the CLI);
`verify --round 2` byte-identical (sha256 `f12ddcd4…`, re-verified in the
review chat). GPU release VERIFIED (completion, GPUs 1,2 at 4 MiB, port
9013 refused); 262 tests pass. NO new code. Evidence pasted in the ticket
file.

**Ticket 14 ran as a DIAGNOSTIC by owner override** — the default plan-§7
consequence (no sealed opening on separation failure) was consciously
overridden by the owner on 2026-11-12; the REFUSED verdict and the frozen card
are unchanged, and the sealed number can never promote the verdict. The
override was recorded verbatim at gate `06-sealed-go` and in `box_opened.json`;
the box is now OPEN and never re-opens (a second attempt is FATAL, zero sends).

**History:** 14b (2026-11-12) opened the sealed 82 ONCE as the owner-authorized
diagnostic: gate `06-sealed-go` verbatim, 82/82 arm-a, 0 invalid JSON, sealed FA
1/57 = 1.75% and touches 2/82 = 2.44% (strict FA 1/51, touches 2/71), verdict
REFUSED, live re-open FATAL with `sealed.jsonl` byte-unchanged, GPU release
VERIFIED (both completion and failure paths). No new code. 14a (`981f49e`,
2026-11-12) BUILT the mixer sealed runner + local scorer on
the `run_matrix` seam (arm-a only, temp 0.1, native bytes, MAXLEN 8192; identity
re-derived from split seed 20261110, labels joined locally hash-verified,
downgrade rules verbatim, twins-allowed AND strict) + orchestrator `sealed-open`
plug-in; ZERO sends; 296 tests pass (22 new); Phase 0 re-score byte-identical;
real-dir preflight fail-closed at the unanswered `06-sealed-go` gate (exit 1).
13a (`dbb7684`, 2026-11-12) ran the round-2 owner session
(election yes, 4 directives, card v02). 12c (2026-11-12) re-ran round 1 under
v01 (738/738), selection arm-c → arm-b at dial 0.9, separation STILL failed on
c0107 → carry-forward refused, owner elected round 2. 12b (`47dfb65`) ran the
round-1 owner session (election yes, 9 directives, card v01). 12a (`39e3171`)
built the round machinery (262 tests, zero sends). 11 (`bc5167b`+`462be5e`)
first refused carry-forward on c0107.

**Sequence after 14b:** ticket 15 finalizes (sealed diagnostic section +
owner-review addendum + HANDOFF). Any further improvement is a NEW experiment
decision for the owner on fresh data, never a round 3.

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
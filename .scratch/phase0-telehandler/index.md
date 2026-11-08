# Ticket board — Phase 0 telehandler

One line per ticket. Update the ticket's own file first, then this board.

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Fix the decision bar | ready-for-agent | — |
| 02 | One crop, end to end | ready-for-agent | — |
| 03 | Integrity preflight | resolved | — |
| 04 | Telehandler definition, checked against 35 crops | resolved | — |
| 05 | Staged set, split and label-free manifests | resolved | 03, 04 (both resolved) |
| 06 | Dry run and token measurement | ready-for-agent | 02, 05 |
| 07 | Discovery pass, then full run, both arms | blocked | 01, 06 |
| 08 | Score and curve | blocked | 07 |
| 09 | Open the sealed box, once | blocked | 08 |
| 10 | Report | blocked | 09 |

## Frontier right now

Unblocked and unclaimed: **01, 02, 05**.

- **01** is yours — it needs a decision, not code.
- **02** is agent-doable, but waits for server go-ahead.
- **04** resolved on 2026-11-08. The definition is approved and lives at
  `docs/verification/telehandler-definition.md`.
- **05** unblocked when 04 resolved. It is the next agent-doable ticket and needs no server.

Still waiting on you, separately from the tickets: approval of the bar for 01
(false accept ≤ 1%, touches ≤ 30% = pass, 30–50% = marginal), and server go-ahead before 02.

## Status vocabulary

| status | meaning |
|---|---|
| `ready-for-agent` | open, all blockers resolved, nobody working on it |
| `claimed` | someone is working on it — set this before starting |
| `awaiting-approval` | work is done; a human decision is the only thing left |
| `resolved` | done, criteria met |
| `blocked` | waiting on a listed blocker |

## Dependency shape

```
01 ─────────────────────────┐
                            ├──> 07 ──> 08 ──> 09 ──> 10
02 ──┐                      │
     ├──> 06 ───────────────┘
03 ──┴──> 05 ──┘
04 ──────> 05
```

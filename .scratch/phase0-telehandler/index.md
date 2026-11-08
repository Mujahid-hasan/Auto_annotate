# Ticket board — Phase 0 telehandler

One line per ticket. Update the ticket's own file first, then this board.

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Fix the decision bar | ready-for-agent | — |
| 02 | One crop, end to end | ready-for-agent | — |
| 03 | Integrity preflight | resolved | — |
| 04 | Telehandler definition, checked against 35 crops | claimed | — |
| 05 | Staged set, split and label-free manifests | blocked | 03, 04 |
| 06 | Dry run and token measurement | blocked | 02, 05 |
| 07 | Discovery pass, then full run, both arms | blocked | 01, 06 |
| 08 | Score and curve | blocked | 07 |
| 09 | Open the sealed box, once | blocked | 08 |
| 10 | Report | blocked | 09 |

## Frontier right now

Unblocked and unclaimed: **01, 02**. **04** is claimed but still needs your approval.

- **01** is yours — it needs a decision, not code.
- **02** is agent-doable, but waits for server go-ahead.
- **04** is in progress; it needs your approval of the drafted definition before it resolves.

## Status vocabulary

| status | meaning |
|---|---|
| `ready-for-agent` | open, all blockers resolved, nobody working on it |
| `claimed` | someone is working on it — set this before starting |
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

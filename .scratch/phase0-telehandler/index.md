# Ticket board — Phase 0 telehandler

One line per ticket. Update the ticket's own file first, then this board.

| # | Ticket | Status | Blocked by |
|---|---|---|---|
| 01 | Fix the decision bar | resolved | — |
| 02 | One crop, end to end | resolved | — |
| 03 | Integrity preflight | resolved | — |
| 04 | Telehandler definition, checked against 35 crops | resolved | — |
| 05 | Staged set, split and label-free manifests | resolved | 03, 04 (both resolved) |
| 06 | Dry run and token measurement | resolved | 02, 05 (both resolved) |
| 07 | Discovery pass, then full run, both arms | resolved | 01, 06 (both resolved) |
| 08 | Score and curve | ready-for-agent | 07 (resolved) |
| 09 | Open the sealed box, once | blocked | 08 |
| 10 | Report | blocked | 09 |

## Frontier right now

Unblocked and unclaimed: **08**.

- **07** resolved on 2026-11-08. Discovery (arm A, 823 crops) found 3 false accepts in a
  single cluster (`telehandler` self-report on partial crops) — no missing rejection
  category, definition not amended. Measurement: 1646/1646 records in `raw.jsonl`
  (arm A seeded verbatim from discovery, arm B sent), 0 retries, 0 failures, temperature
  0.1 and the dated decision bar recorded in both run metadata files.
- **06** resolved on 2026-11-08. Both arms fit the 4096 context (worst case 3006 incl.
  completion budget); arm B is the larger prompt. Full run estimated ~40 min for 1646
  requests. Details in `reports/phase0/telehandler/dry_run_summary.json`.
- **08** is next: score `raw.jsonl`, sweep the dial, twins-allowed and strict columns.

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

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
| 08 | Score and curve | resolved | 07 (resolved) |
| 09 | Open the sealed box, once | resolved | 08 (resolved) |
| 10 | Report | resolved | 09 (resolved) |

## Frontier right now

**Phase 0 complete — no open tickets.** The owner's report review is done
(2026-11-09, addendum `58606b5` in `REPORT.md`). Next action is the owner's: a second
class with the same definition shape is the confirmation (plan §11.1), or Phase 2 /
Experiment 01 planning; neither is scheduled.

- **10** resolved on 2026-11-08. `reports/phase0/telehandler/REPORT.md` in plan §12
  order: MARGINAL (provisional) verdict first, all 36 curve rows, arms compared,
  twins-vs-strict interpreted, baselines beaten on the joint bar, FA category =
  one misidentification cluster (15/15, 3/3, 8/8), limits stated (1% not
  certifiable), integrity itemized incl. both ticket-09 incidents. Every number
  backed by committed output. Details in the ticket 10 file. Owner review addendum
  appended 2026-11-09 (`58606b5`): §6 counts re-derived read-only from the raw logs,
  evidence boundary stated (visual confirmation covers the 17 working crops only);
  verdict unchanged.

- **09** resolved on 2026-11-08, human present. Box opened once at 16:58:04 UTC
  (`box_opened.json`); 274/274 arm-B records at the unchanged prompt, temp 0.1.
  Incident: two concurrent runner instances double-sent ~138 crops; duplicates
  quarantined (`raw_sealed_duplicates.jsonl`), one kept row per crop, no effect
  on rates or verdict (details in ticket 09 / `sealed_run.json`). At the fixed
  dial t=0.9: sealed FA 0/64, touches 120/274 = 43.8% vs working 47.3% — neither
  §11.1 downgrade rule triggered. Final: **MARGINAL (provisional)**, headline
  stays the working-set number. Details and console output in the ticket 09
  file and `sealed_scores.json`. The box is never opened again; both scripts
  refuse re-runs.

- **08** resolved on 2026-11-08. Mechanical dial sweep lands on t=0.9 in all four
  arm×column cells. Arm B: FA 0/201, touches 47.3% → MARGINAL (provisional); arm A
  FAIL. All 15 arm-B false accepts are telehandler self-reports on partial crops at
  conf ≤0.85 — the dial defers every one. Carry-forward dial for 09: arm B,
  twins-allowed, t=0.9. Details and console output in the ticket 08 file.

- **07** resolved on 2026-11-08. Discovery (arm A, 823 crops) found 3 false accepts in a
  single cluster (`telehandler` self-report on partial crops) — no missing rejection
  category, definition not amended. Measurement: 1646/1646 records in `raw.jsonl`
  (arm A seeded verbatim from discovery, arm B sent), 0 retries, 0 failures, temperature
  0.1 and the dated decision bar recorded in both run metadata files.
- **06** resolved on 2026-11-08. Both arms fit the 4096 context (worst case 3006 incl.
  completion budget); arm B is the larger prompt. Full run estimated ~40 min for 1646
  requests. Details in `reports/phase0/telehandler/dry_run_summary.json`.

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

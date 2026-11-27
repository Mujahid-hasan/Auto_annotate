# Handoff — Ticket #18 gated backend implemented, launch still gated

**Written:** 2026-11-26 (UTC). **Issue:** #18 OPEN, `ready-for-agent`, linked to this session.
**Live HEAD at handoff:** `9b06256` (the earlier `74aee3c` in the previous handoff was stale).
**No GPU was used. No training or real inference was run. No remote host was contacted.**

## Verified live state (do not trust this doc over `git status` / `gh issue view 18`)

- Issue #18: OPEN, label `ready-for-agent`; `blockedBy` is empty in the live tracker.
- Working tree: extensive unrelated uncommitted work from other threads. Ticket-owned files only:
  `scripts/model_comparison/{run_benchmark.py,real_backend.py,normalise_export.py,safe_execution.py}`,
  `tests/test_model_comparison_{real_backend,gate_miraz_profile,normalise_export}.py`,
  `tests/fixtures/model_comparison/flat_exports/`, and the two ticket docs under
  `docs/handoffs/` and `docs/superpowers/plans/`. New files were `git add -N`'d for review; nothing committed.
- Baseline full suite before edits: **580 passed, 5 failed (all `tests/test_dashboard_ui_contract.py`,
  another thread's work), 1 warning**. After edits: **586 passed, same 5 failed, 1 warning**.
- Model-comparison suites: **82 passed** (last run after all edits).

## Owner decisions already resolved — DO NOT RE-ASK

1. No latency/VRAM ceiling: report "none defined"; winner from PRIMARY table only.
2. No checkpoint weights: clean linear probe from seeded random init; `--checkpoint-root` optional/absent;
   per-row provenance records seed + init.
3. Target `miraz@192.168.55.22` GPU 0 (verified idle read-only in the earlier session).
4. Cleanup deletes ONLY `/home/miraz/muja/comparison`, never `~/muja`.

## What is actually done

- `run_benchmark.py`: `--launch-decision`; fail-closed gate that checks authorised / not launched /
  class / profile / GPU / scratch / remote effects, cross-checks the decision against
  `go_ahead_request.json` and `owner_go_ahead.json` (announcement id, `approved_by=owner`,
  `approved_at > announced_at`, matching plan fields), and refuses `execution_mode: dry-run`.
  `--checkpoint-root` is now optional/unused; `execution_mode` records the backend; per-row
  `init_seed` + `init_source`.
- `real_backend.py` (new): CUDA events + `synchronize()`, 10 warmup / 50 timed at batch 1,
  throughput over 50 iterations at batch 64, `reset_peak_memory_stats` +
  `max_memory_allocated` / `max_memory_reserved` as separate columns, lazy import, fails closed
  without CUDA. It has never been executed.
- Dry-run keeps `null` + `status: not_measured`; no fabricated numbers.
- Atomic `results.json` / `progress.json`, 3 seeds, two separately labelled tables, full provenance
  were already implemented and are covered by existing tests.

## What is NOT done (and must not be claimed as done)

- **No real accuracy run.** AP/ROC/threshold still come from `stub_scores`. Real-path results are
  explicitly labelled `scores_origin: NOT from a real dataset run`. No winner can be picked from them.
- **No decision report.** `reports/model_comparison/excavator/decision.md` does not exist.
- **No remote execution.** The benchmark's real path selects local `torch.device("cuda", 0)`; nothing
  copies data to `/home/miraz/muja/comparison`, runs remotely, fetches results back, or cleans up.
- **No fresh go-ahead.** Existing `.scratch/ticket-18/decision/*` has `execution_mode: dry-run`, which
  the gate refuses for a real launch. A re-announcement + matching owner go-ahead is required.
- Nothing committed; #18 not closed.

## Required next steps (in order)

1. Re-verify live state, then finish the missing real scoring seam (real crops → features → seeded
   linear probe → val-fixed decisions) and the remote launch/teardown restricted to
   `/home/miraz/muja/comparison`. Test-first, subprocess seam, files/JSON/exit status only.
2. Fix the two-axis review findings not yet addressed: plan §5 still says "within budget" / checkpoint
   SHA / budget compliance (superseded by §8.01); `cmd_check` still defaults a missing go-ahead
   `profile` from the announcement; `launched` is not written back after a real launch.
3. Re-announce locally (`safe_execution.py announce --class excavator --profile miraz-gpu0 --gpu 0`),
   obtain a FRESH matching owner go-ahead JSON, then `check` without `--dry-run`. Never treat a
   chat reply or the old artifacts as permission.
4. Only then launch the 3-seed run, write atomic results/progress and `decision.md`
   (primary-only winner, 21 columns mean±std, no significance claims at n=3, baseline labelled
   "current baseline: ResNet-18", disclose 11,365/26,559 negative-pool shortfall, no budget section
   beyond "none defined").
5. Full suite, re-run two-axis review on the final diff, atomic commit of ticket-owned files only,
   then cleanup. Do NOT close #18 unless explicitly asked.

## Hard constraints still in force

No dashboard edits, no spec amendment, no tracker ticket opening, no remote writes outside
`/home/miraz/muja/comparison`, no implicit downloads, no fabricated measurements, no significance
claims at n=3, no sweeping other threads' uncommitted work into a commit, no GPU launch without a
fresh matching go-ahead.

# Handoff — Ticket #18 checkpoint (2026-11-26, end of session)

**Issue #18** is OPEN / `ready-for-agent`, linked to this session.
**HEAD:** `9b06256`. **No commit made. No GPU used. No remote host contacted.**

## Verified live state

- Full suite: **618 passed, 5 failed, 1 warning**. All 5 failures are
  `tests/test_dashboard_ui_contract.py` (another thread's dashboard shell rewrite) —
  pre-existing and out of scope.
- Model-comparison suite: **97 passed**.
- `git add -N` was applied only to new ticket-owned files; nothing committed.
  `.env` is gitignored; no secrets in the ticket diff.

## Owner decisions resolved — DO NOT RE-ASK

1. No latency/VRAM ceiling: report **"none defined"**; winner from **PRIMARY only**.
2. No checkpoint weights: clean linear probe from seeded random init;
   `--checkpoint-root` optional/unused.
3. Target `miraz@192.168.55.22` GPU 0.
4. Cleanup deletes ONLY `/home/miraz/muja/comparison`, never `~/muja`.
5. Owner authorised preparing a **fresh** go-ahead this session; owner chose
   **"investigate first"** on the crop shortfall — see the open decision below.

## Done and verified

- `scripts/model_comparison/score_real.py` (new): crops -> features -> seeded linear
  probe -> val-fixed decisions -> test scores; fail-closed `scores_audit.json` on any
  missing crop; CPU `fixture` extractor is test-only (requires `--dry-run`) and labelled
  **"NOT a real model run"**.
- `run_benchmark.py`: consumes `--scores-file`, verifies class/split/fingerprint and
  **refuses** missing or wrong-sized (model, seed) pairs instead of falling back to
  stub scores; provenance records `scores_source`, `scores_origin`, per-row seed/init.
- `remote_run.py` (new): only path that can contact the host. Fixed host, GPU 0 and
  scratch `/home/miraz/muja/comparison`; class name allow-listed (remote shell
  injection fixed); teardown deletes only scratch contents; writes `launched: true`
  only after success. Dry-run executed live: 14 commands, all inside scratch, zero
  remote calls. Zero remote calls in any test (fake ssh/scp).
- `safe_execution.py`: no profile fallback in `cmd_check`; plan §5 budget/checkpoint
  language updated to §8.01.
- Two-axis review found two hard violations (class-name injection, stub-score
  fail-open); **both fixed** with RED→GREEN tests, plus fixture dry-run guard,
  real-path feature hash and honest cuDNN/GPU provenance. Reviewers' FAIL verdicts
  were issued *before* these fixes; the current suites are green.

## Fresh gate artifacts (prepared, not consumed)

`.scratch/ticket-18/decision/`: `go_ahead_request.json` (announced_at
`2026-11-26T15:37:01Z`, id `bc421b22b8531467e25974ff8f67d18719c6be6ffbee4e94055e8b4c0b8ec7b2`),
`owner_go_ahead.json` (written by the agent at the owner's explicit instruction;
locally supplied JSON, identity not cryptographically verified), and
`launch_decision.json` with `authorised: true`, `launched: false`,
`execution_mode: "not executed"`. **No launch occurred.**

## OPEN owner decision — crop shortfall (asked, unanswered)

`.scratch/ticket-18/crop-shortfall-investigation.md`: **2,572** frozen boxes have no
resolvable crop — train **2,383**, val **189**, test **0**. Root cause: flattened export
keys crops by image **basename only**; different source folders hold same-basename images
with different boxes, so one crop set overwrote another. The earlier 668/16,084 figure
used a naive key-suffix mapping and is superseded. Options offered:
1. score available crops and disclose the train/val shortfall (needs a documented
   amendment to the frozen partition);
2. re-export with collision-safe names (new dataset work, out of #18 scope);
3. stop — keep the gate closed.

## NOT done — do not claim as done

- No real accuracy run, no decision.md, no remote execution/teardown in reality.
- No ticket closure.

## Next steps

1. Get the owner's crop-route decision. If (1), document the partition amendment before
   scoring; if (2), stop #18 pending new dataset work; if (3), stop.
2. Only with a resolved route: run 3 seeds, write `reports/model_comparison/excavator/decision.md`
   — primary-only winner, 21 columns mean±std, no significance claims at n=3,
   baseline "current baseline: ResNet-18", disclose 11,365/26,559 negative-pool
   shortfall plus the crop shortfall, "none defined" instead of a budget section.
3. Re-run full suite and both review axes on the final diff, then **atomically commit
   ticket-owned files only**:
   `scripts/model_comparison/{run_benchmark,real_backend,normalise_export,safe_execution,score_real,remote_run}.py`,
   `tests/test_model_comparison_{real_backend,gate_miraz_profile,normalise_export,real_scoring,remote_run,safe_execution}.py`,
   `tests/fixtures/model_comparison/flat_exports/`,
   `docs/handoffs/2026-11-26-ticket-18-{gated-backend-handoff,gated-run-ready,checkpoint-handoff}.md`,
   `docs/superpowers/plans/2026-11-26-ticket-18-real-excavator-run-plan.md`.
   **Never sweep other threads' uncommitted dashboard/spec work into the commit.**
4. Do not close #18 unless explicitly asked.

## Hard constraints still in force

No dashboard edits, no spec amendment, no tracker ticket opening, no remote writes
outside `/home/miraz/muja/comparison`, no fabricated measurements, no significance
claims at n=3, no GPU launch without the fresh matching go-ahead (already prepared),
no commit of another thread's files.

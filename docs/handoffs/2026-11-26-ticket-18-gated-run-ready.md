# Handoff — Ticket #18 at the gate, ready for step 5

**Written:** 2026-11-26 (UTC). **Issue:** #18 OPEN, linked to this session, blocked by #12 (CLOSED), #15/#17 (OPEN but implemented). **HEAD at handoff:** `74aee3c`.

## What is already done (verify live, do not redo)

- Plan + addenda: `docs/superpowers/plans/2026-11-26-ticket-18-real-excavator-run-plan.md` — read §8, §8.01, §8.02, §8.0 first. It records every owner decision below.
- Real flat exports normalised by `scripts/model_comparison/normalise_export.py` into `.scratch/ticket-18/dataset/` (5 class folders, all crop bytes and `annotations.json` byte-identical to sources, verified).
- Fresh frozen artifacts from `build_dataset.py --dry-run` in `.scratch/ticket-18/frozen/`: split id `8c545820d0e0270288c00a076c2515aa0180b2e6fb48386e5c0bf5751e9c7723`, fingerprint `134ea7693cd634e05e863dfab75acc7cc357d71ced22f83f830e1aac7386c97e`, 17,706 positives, 4,719 bad, 19,862 unjudged excluded, 11 grouped splits 7/2/2. Negative pool shortfall: requested 26,559, only 11,365 candidates exist — must be disclosed.
- Gate extended with `--profile` (`muja-gpus1-4` default preserved; `miraz-gpu0`: GPU 0 only, scratch `/home/miraz/muja/comparison`, parent `/home/miraz/muja` declared read-only). New tests: `tests/test_model_comparison_gate_miraz_profile.py` (2), `tests/test_model_comparison_normalise_export.py` (2), `tests/fixtures/model_comparison/flat_exports/` (fixture). All four RED→GREEN observed. Gate suites: 29 passed.
- Advance announcement: `.scratch/ticket-18/decision/go_ahead_request.json`, announced_at `2026-11-26T13:40:33Z`, id `7dcae2faf6e9fd6e7d8b208c7737cd67f4da38884d5c2ff17e7e842591a3683c`, class excavator, profile miraz-gpu0, gpu `[0]`, scratch `/home/miraz/muja/comparison`.
- Owner go-ahead: `.scratch/ticket-18/decision/owner_go_ahead.json`, approved_at `2026-11-26T13:44:10Z`, written **by the agent at the owner's explicit instruction "do it then"**. `launch_decision.json` has `authorised: true`, `launched: false`, `execution_mode: dry-run`, `remote_contacts: []`, `remote_commands: []`. Provenance disclosure still applies: locally supplied JSON, owner identity not cryptographically verified. This gates a launch procedurally; it is not proof of identity.
- Read-only GPU evidence: `miraz@192.168.55.22` GPU 0 idle (1 MiB, 0%, 47C), GPU 1 held by vLLM; muja GPUs 1–4 all busy. No launch, no remote writes occurred.

## Owner decisions that resolved the former blockers (do not re-ask)

1. **No latency/VRAM ceiling.** This is a model comparison, not a budget compliance test. Measure and report latency/VRAM per model; state "no budget defined" in the report. Winner still from PRIMARY table only.
2. **No checkpoint weights.** Clean test: linear probing from seeded random init. `--checkpoint-root` must become optional/absent; record seed + init in provenance, not a checkpoint SHA. Fine-tuning is new scope.
3. **Target miraz GPU 0**, not muja. Earlier GPU-1 preference is recorded history only.
4. **Cleanup = delete only the dedicated `~/muja/comparison` folder** when the whole project finishes. Never delete `~/muja` itself or scatter files into its parent.

## Remaining work (steps 5–8 of the work order)

1. **Step 5 — implement the gated real backend test-first** in `scripts/model_comparison/run_benchmark.py`. One failing subprocess test at a time; assert files/JSON/exit status only, never private functions/GPU/network. Real measurement: CUDA events with synchronize, warmup 10 / 50 timed iterations at batch 1, throughput at batch 64, `reset_peak_memory_stats` + `max_memory_allocated` and `max_memory_reserved` as separate columns. Never fabricate numbers; dry-run keeps `null` + `status: not_measured`. Use metadata (`importlib.metadata.version`) not heavy imports for version provenance (obs #98).
2. **A fresh explicit go-ahead is still required for the exact final plan** — the current one matches the announcement, not a later final invocation shape. If the final command/plan differs, re-announce and obtain a new matching go-ahead. The gate must never be treated as permission by itself.
3. **Step 6 — atomic writes** to `reports/model_comparison/excavator/{results.json,progress.json}`; 3 seeds; primary/secondary separate; full provenance (split id, group ids, fingerprint, harness commit, command, library/CUDA/cuDNN versions, per-row init seed, estimator info, prevalence, negative rule/seed).
4. **Step 7 — decision report** `reports/model_comparison/excavator/decision.md` (path not fixed by #11; owner previously left it to the implementer): winner from primary only, split-conditional wording, 21 columns mean ± std over 3 seeds, per-seed thresholds/epochs, no significance claims at n=3, secondary illustrative only, baseline labelled "current baseline: ResNet-18" with paired AP deltas, no budget section other than "none defined", disclose negative-pool shortfall.
5. **Step 8 — full suite, two-axis code review, atomic commit.** Baseline last measured: 574 passed, 2 failed, 1 warning — the 2 failures are unrelated dashboard UI-contract tests (another thread's shell rewrite), reproduced in isolation (2 failed, 8 passed); dashboard edits are out of bounds. Targeted ticket suites were green. Use `git add -N` for new owned files; stage only ticket-owned files; check no secrets/.env staged. Do not close #18 unless asked.

## Working-tree hygiene

All ticket-#18 files are still **uncommitted and untracked**: the plan doc, two new test files, the flat fixture, and the two new scripts. The tree carries extensive unrelated uncommitted work from other threads — never sweep it into a commit. `.scratch/` is gitignored. Nothing is staged.

## Constraints still in force

No dashboard edit, no spec amendment, no tracker ticket opening, no remote writes outside `/home/miraz/muja/comparison`, no touching other operators' GPUs, no implicit downloads, no fabricated measurements, no significance claims at n=3. Delete the dedicated comparison folder at the very end.

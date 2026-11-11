# 09 — Discovery pass (arm A), error analysis only

**What to build:** the working set through arm A to find which rejection categories
the mixer definition misses — contact sheets and `seen_class` clusters, no reported
numbers. Ends with a recorded decision: amend (back to 06) or proceed.

**Blocked by:** 08

**Status:** in-progress (build checkpoint 2026-11-11; live run not started)

## Build checkpoint — 2026-11-11 (owner asked to stop here; next chat resumes)

Built and green, **uncommitted** (the `09:` commit waits for the owner's word
after the live run):
- `scripts/run_discovery.py` (new): gate `03b-discovery-go` check, arm-A hash
  lock verified against both `prompts.json` and the approved definition doc,
  ticket-08 policy check (`max_side=0`, native, 8192 window), manifest +
  staged-bytes integrity, send-exactly-once via the ticket-02 log, invalid
  JSON quarantined to `discovery_invalid.jsonl` + FATAL halt (never skipped),
  overflow FATAL, `discovery_run.json` with the owner decision verbatim and
  `discovery_decision: null` until gate `03c-discovery-decision`;
  `record-decision` subcommand writes the amend/proceed decision into the run
  metadata. Reuses `dry_run.py` machinery — no duplicated math. No rates.
- `scripts/discovery_analysis.py`: fail-closed halt on any unparseable reply;
  contact sheets + `seen_class` clusters unchanged (class-agnostic, Phase 0).
- `scripts/orchestrator.py`: stages `discovery` / `discovery-analysis` wired to
  the committed scripts; gates `03b-discovery-go` (election, decline halts)
  and `03c-discovery-decision` (choice proceed/amend; amend → status
  `amend-required`, run refuses to continue until ticket 06 re-opens);
  zero-false-accepts sheet exemption is fail-closed.
- Tests: `tests/test_discovery.py` (new, 12 tests) + 3 new orchestrator tests;
  **160 passed** (was 145).

`--dry` proof (fresh scratch dir, real out-dir untouched):

> python scripts/orchestrator.py run --class concrete_mixer_truck --dry --out-dir reports/confirmation/mixer-dry09
> ... (gates 01/02/03 answered via `answer` subcommand, resume between each)
> DRY: stage dry-run simulated (ticket 08; no sends)
> PAUSED at gate 03b-discovery-go (ticket 09)
> (answer yes) → DRY: stage discovery simulated (ticket 09; no sends)
> DRY: stage discovery-analysis simulated (ticket 09; no sends)
> PAUSED at gate 03c-discovery-decision (ticket 09)
> (answer "proceed (dry exercise)" / "none") → gate.json choice: proceed
> ... full cycle to completion: status=complete step=23/23

Remaining (next chat): owner gate 03b → live run under
`run_safety.py --manage-server` → analysis + counts → owner gate 03c →
pasted GPU release → `09:` commit on the owner's word. Independent fallback:

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/run_discovery.py discovery --class concrete_mixer_truck
python scripts/discovery_analysis.py --class concrete_mixer_truck
python scripts/run_discovery.py record-decision --class concrete_mixer_truck
```

## Acceptance criteria

- [ ] Owner decision recorded before sending: discovery arm A only (Phase 0
      pattern); temperature 0.1. Any change requires the owner's explicit word.
- [ ] Every working crop sent exactly once (lock held, ticket 02); complete-record
      count pasted; zero invalid JSON tolerated — any parse failure halts and is
      reported, never skipped.
- [ ] Every false accept rendered to a contact sheet and clustered by `seen_class`;
      cluster counts pasted. `seen_class` is the model's claim, never ground truth.
- [ ] Decision recorded in run metadata: amend definition (ticket 06 re-opens,
      re-approves, re-hashes; measurement re-runs) or proceed with arm A records
      seeding measurement verbatim.
- [ ] Discovery produces NO reported rate. Only ticket 11 may report numbers.
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `09:`.
# Ticket 12a HITL Round Tooling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the reusable HITL machinery (queues, verbatim answers, card versioning, freeze enforcement, re-run/score wiring) without baseline overwrite, and wire the orchestrator.

**Architecture:** A deep `scripts/hitl_round.py` module manages round-specific scope and orchestration, calling extracted seams from Ticket 10's runner and Ticket 11's scorer.

**Tech Stack:** Python 3, JSON, CSV, SHA-256 for integrity verification.

**Spec:** `docs/superpowers/specs/2026-11-11-ticket-12a-hitl-round-tooling-design.md`

## Global Constraints
- No owner election, inference sends, card change, or held-back access in Ticket 12a.
- All artifact access is through `WorkingScope` with path allowlisting; arbitrary paths REJECTED.
- No overwriting: `measurement.jsonl`, `scores.json`, baseline prompts, or existing versions.
- Card/prompt hashing over raw bytes; verbatim answer archival.
- Scorer gate refusal = completed round; `final_carry_forward.status = "refused"`.
- Freeze is create-once, blocks prepare/apply/run; no round 3.
- PowerShell 5.1-compatible; no `&&`.

## Review Focus
- **Input Scope:** manifest-listed crop lookup vs. arbitrary path; `WorkingScope` rejection of sealed/held-back paths.
- **Card Hashing:** raw bytes hashing, prompt rendering consistency, `v00` baseline reproduction.
- **Gate Refusal:** Scorer gate refusal semantics (`refused` carry-forward status vs incomplete run).
- **Orchestrator Integration:** `prepare`/`run` stage wiring into ticket 03 state machine.
- **Commit Boundary:** separate Ticket 11 verification (`11:`) vs Ticket 12a tooling (`12a:`).

---

## Task 1: Scorer Seam Extraction

**Files:**
- Modify: `scripts/score_measurement.py`
- Test: `tests/test_score_measurement.py`

**Interfaces:**
- Produces: `score_run(measurement_dir, working_source_dir, prompt_manifest, output_dir, ticket_metadata) -> ScoreResult`

- [ ] **Step 1: Write failing test that calls `score_run` on baseline data**
- [ ] **Step 2: Implement `score_run` seam in `scripts/score_measurement.py` by refactoring `main` logic**
- [ ] **Step 3: Run tests to verify they pass and match baseline output**
- [ ] **Step 4: Commit**

## Task 2: Runner Seam Extraction

**Files:**
- Modify: `scripts/run_measurement.py`
- Test: `tests/test_measurement.py`

**Interfaces:**
- Consumes: `Ticket 10` Runner parameters.
- Produces: `run_matrix(run_context, send_arms, seed_rows, ...) -> RunResult`

- [ ] **Step 1: Write failing test that calls `run_matrix`**
- [ ] **Step 2: Implement `run_matrix` in `scripts/run_measurement.py`**
- [ ] **Step 3: Run tests to verify they pass**
- [ ] **Step 4: Commit**

## Task 3: `hitl_round.py` Working Scope & Queue

**Files:**
- Create: `scripts/hitl_round.py`
- Test: `tests/test_hitl_round.py`

**Interfaces:**
- Produces: `WorkingScope` class, `build_queue(scope, round)`.

- [ ] **Step 1: Write tests for `WorkingScope` (allowlisting, crop resolution)**
- [ ] **Step 2: Write tests for `build_queue` (queue structure, `c0107` marker)**
- [ ] **Step 3: Implement scope/queue logic in `scripts/hitl_round.py`**
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

## Task 4: `hitl_round.py` Card Bootstrap & Draft/Apply

**Files:**
- Modify: `scripts/hitl_round.py`
- Test: `tests/test_hitl_round.py`

**Interfaces:**
- Consumes: `WorkingScope`
- Produces: `bootstrap_card(scope)`, `apply_card(draft_file)`.

- [ ] **Step 1: Write tests for card bootstrap (`v00` hash reproduction)**
- [ ] **Step 2: Write tests for `apply_card` (versioning, diffing, re-hashing)**
- [ ] **Step 3: Implement card bootstrap/apply in `scripts/hitl_round.py`**
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

## Task 5: `hitl_round.py` Orchestration (Run & Freeze)

**Files:**
- Modify: `scripts/hitl_round.py`
- Test: `tests/test_hitl_round.py`

**Interfaces:**
- Produces: `run_round(round), freeze_round(round, reason)`.

- [ ] **Step 1: Write tests for `run_round` (runner reuse, artifact versioning)**
- [ ] **Step 2: Write tests for `freeze_round` (create-once, edit refusal)**
- [ ] **Step 3: Implement run/freeze orchestration in `scripts/hitl_round.py`**
- [ ] **Step 4: Run tests to verify pass**
- [ ] **Step 5: Commit**

## Task 6: `view_crop.py` Adapter

**Files:**
- Create: `scripts/view_crop.py`
- Test: `tests/test_view_crop.py`

- [ ] **Step 1: Write test for `view_crop` adapter**
- [ ] **Step 2: Implement `scripts/view_crop.py`**
- [ ] **Step 3: Run tests to verify pass**
- [ ] **Step 4: Commit**

## Task 7: Integration, Dry Run, and Final Commit

**Files:**
- Modify: `scripts/orchestrator.py`
- Verify: `reports/confirmation/concrete_mixer_truck/`

- [ ] **Step 1: Wire `hitl_round.py` stages into `scripts/orchestrator.py`**
- [ ] **Step 2: Run preflight dry run and verify zero sends**
- [ ] **Step 3: Verify and commit Ticket 11 work (`11:` commit)**
- [ ] **Step 4: Commit Ticket 12a work (`12a:` commit)**

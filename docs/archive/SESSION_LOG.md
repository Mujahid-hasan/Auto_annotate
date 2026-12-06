# Session Log

## [2026-11-25] Model-comparison ticket #12 landed: frozen grouped split and negatives

Implemented and committed ticket #12 (45a329c): a class-agnostic dry-run CLI that builds one site/camera-grouped split, excludes all unjudged boxes, and freezes the plain 1.5× negative set at seed 1337, with a committed synthetic fixture and byte-pinned golden artifacts. Two-axis review findings fixed; 13 new tests and the full 422-test suite green. Issue #12 closed; #13 is next.

**Main artifact**: scripts/model_comparison/build_dataset.py; pinned artifacts in tests/fixtures/model_comparison/frozen/

## [2026-11-11] Ticket 12a HITL round tooling built and verified (awaiting commit word)

Completed the approved 12a design: `hitl_round.py` (working-scope allowlist, 9-row confusion queue, v00 card bootstrap reproducing the locked prompt hashes, hash-chained card versions, verbatim answers, freeze machinery, round log) + `view_crop.py`, runner/scorer seam extraction, orchestrator round stages with owner-skip freeze delegation. Ticket 11's committed result: arm-c at dial 0.9, touches 5.28%, FA 0.62%, FR 0% — but separation FAILED (c0107 at the dial), carry-forward refused, no sealed opening. Verified: 262 tests green; baseline re-score byte-identical (new regression test replaces the stub; also repairs the ticket-11 CLI main); real-dir prepare/preflight prove 738 planned pairs, 246/246 crop hashes, fail-closed blockers; apply-card/run/verify refuse before the election; zero sends, port 9013 refused. One `12a:` commit pending the owner's word; then 12b (owner session).

**Main artifact**: scripts/hitl_round.py; evidence in .scratch/confirmation-mixer/issues/12a-round-1-build.md

## [2026-11-11] Ticket 12a HITL round-tooling design approved

Investigated the full Ticket 12a–13b workflow, discarded an incomplete queue prototype, and defined the approved versioned-round architecture with working-only scope, immutable card/prompt history, Ticket 10/11 reuse, round logs, and terminal freeze enforcement. Implementation is intentionally deferred to the next chat, starting with a detailed TDD plan.

**Main artifact**: docs/superpowers/specs/2026-11-11-ticket-12a-hitl-round-tooling-design.md

## [2026-11-10] Context-window ceiling verified and recorded; winning prompt bundle preserved

Tested the vLLM context-window limit on GPUs 1,2 with real oversized requests: 6,144 →
131,072 tokens all passed; 262,144 fails on KV-cache memory (estimated max 139,408).
Recorded the evidence in project docs, updated HANDOFF/QUICKSTART, and preserved the
winning arm-B prompt + 10 reference images with verified hashes. Server stopped, GPUs
released. Phase 0 verdict unchanged; sealed box untouched.

**Main artifact**: docs/verification/CONTEXT-WINDOW-FINDINGS.md
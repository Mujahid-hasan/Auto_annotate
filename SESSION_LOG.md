# Session Log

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
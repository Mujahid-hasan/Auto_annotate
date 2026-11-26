# Decision record — GPU selection for the eventual authorised model-comparison run

**Date:** 2026-11-26
**Status:** Recorded, not actioned. Blocked by #17 (safety gate) and #18 (real run).
**Source:** Owner note carried in the #17 continuation handoff: *"gpu 1 is underload so
you might need to use the gpu 2 for now."*

## Decision

This is an **execution preference for the eventual authorised run**, not an amendment
to the benchmark specification. Parent #11 stays binding and unchanged: GPUs **1–4**
are selectable, GPUs **0 and 5** are refused because they belong to another operator.

Nothing here authorises a launch. No GPU has been started and no remote host has been
written to. The safety gate (`scripts/model_comparison/safe_execution.py`) still
requires a fresh, matching owner go-ahead announced in advance for any launch.

**Known limitation, stated openly:** the gate enforces the *process* — an advance
announcement plus an explicit, matching go-ahead artifact — but a locally supplied
JSON file cannot prove who wrote it. Owner identity is **not cryptographically
verified**; approval remains a procedural control outside the tool. The gate records
this limitation in `launch_decision.json` as `go_ahead_provenance` and prints it at
authorisation time rather than implying an identity check exists. Cryptographic
owner approval, if required, is new scope needing its own ticket.

## Why it is recorded separately

The spec's implementation decisions already settle the selectable GPU range. A new
operator preference is new scope, not a spec edit; recording it as a blocked decision
keeps #11 authoritative and makes the ordering constraint auditable. Opening a new
tracker ticket is a separate explicitly authorised step and has **not** been done.

## Ready-to-open ticket (do not open without authorisation)

**Title:** Execution preference — prefer GPU 2 for the first authorised excavator run
**Blocked by:** #17, #18

**Acceptance criteria**

- The first authorised run uses GPU 2 when it is available and idle.
- If GPU 2 is unavailable, the operator announces the chosen alternative from GPUs
  1, 3 or 4 before launch; GPUs 0 and 5 remain refused.
- The go-ahead announcement names the exact GPU selected, and the owner approves that
  exact plan.
- No production repository, miraz account or port 8090 is written to.

**Out of scope:** changing the "GPUs 1–4 selectable" rule; starting a GPU before the
owner's explicit go-ahead; treating this preference as permission to run now.

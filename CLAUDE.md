## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues (uses the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical triage roles use their default label strings (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout with `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Reporting rules (every report, table, sentence)

Owner's rule: no half-baked reporting. Every claim must be complete or explicitly bounded.

- Every number names its source artifact and the rule that produced it.
- Every table has a title, column definitions, a denominator for each count, and a total row.
- Matching-based numbers state the matching rule and what "matched"/"unmatched" mean. Unmatched is never written as "rejected" or "wrong" without saying which.
- Decision (kept/dropped) and correctness (matched a gold object or not) are separate columns. Never one column for both.
- Never present an inference as a measurement. If an artifact was not recorded, write "not recorded" and stop - never reconstruct it silently.
- When a number disagrees with an earlier report, reconcile it or state the discrepancy and its cause.
- Every stage report names the stage number, input count, output count, removed count, and splits removals into duplicate/overlap, wrong object, and unclassifiable - saying for each split whether it is measurable from saved data.
- Gold definitions with variants (e.g. human-drawn vs all "good" boxes) state which one is used and why.
- Lead with the answer. No filler, no restating the question, no "high/low" without the bar it is compared to.

## GPU box SSH budget (megabeast 192.168.55.23)

Port 22 silently rate-limits (about 7 connections, then minutes of timeouts; every
retry refreshes the block). This applies to every session in this project:

- At most ONE SSH connection per operation; batch all remote reads into that one command.
- Never retry in a loop, never poll, never run a burst tester (`scripts/Test-PortRateLimit.ps1`
  only with the owner's explicit go-ahead).
- Prefer HTTP for GPU status: `scripts/gpu_agent.py` on the box (`:9014`) serves `GET /status`;
  the dashboard samples it over HTTP and gates SSH behind a persisted cooldown
  (`docs/dashboard-gpu-telemetry-slice6b.md`).
- HTTP ports (`:9013`, `:9412`, `:80`, `:9014`) are not affected by the limiter; use them for status.
- Long jobs go under tmux/nohup so a dropped SSH does not kill them.
- Details: `docs/REMOTE_SERVERS.md` §3 and `docs/verification/RUNBOOK.md` §1.
- Connection reuse: prefer one multiplexed OpenSSH master connection (`ControlMaster`/`ControlPersist`) so many operations share a single TCP connection instead of opening one each.
- When several sessions work at once, serialize SSH operations (a shared lock) rather than opening connections simultaneously; retries and polling stay forbidden.
- GPU discipline: start only the service a task needs, and stop it (release the GPU) as soon as the task finishes.

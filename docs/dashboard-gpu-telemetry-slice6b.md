# Slice 6b - GPU telemetry without SSH: read the GPUs over HTTP, gate SSH

Appended to the redesign brief `docs/dashboard-ux-review.md` §11 order after slice 6.
It does **not** renumber the brief: slice 6 (Forms) keeps its number and scope, and
this slice is coordinated with it, not folded into it. Slice 6 is forms-only; this
slice changes how telemetry is sampled, so it is its own PR-sized unit.

## Why this slice exists

SSH to the GPU box (`muja@192.168.55.23`, `megabeast`) is unreliable by
infrastructure, not by code: port 22 has a **per-connection rate limit** (roughly 7
connections, then every attempt silently times out until the port idles for
minutes; each retry refreshes the block). Measured 2026-12-10: ICMP to the host
works over the `Muja_Sydney` WireGuard tunnel (~150 ms), while TCP 22 times out and
the vLLM HTTP ports (9013/9412/80) were down. `docs/verification/RUNBOOK.md` §1 and
`docs/REMOTE_SERVERS.md` §3 document the limiter from earlier incidents.

The dashboard is not an automatic offender today (nothing polls SSH; one manual
"Sample now" click is one fresh SSH connection), but every click spends the same
fragile budget that the operator needs for real work. The goal: **normal dashboard
use costs zero SSH connections**, and the SSH fallback can never stack.

## The user question

"Which GPU is free right now - without risking the box's SSH port?"

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Read-only HTTP GPU agent on the box (`GET /status`) | add | (server-side) Can GPU state be read without SSH? | - |
| B | Dashboard samples HTTP first | change | Which GPU is free? | SSH per sample |
| C | SSH fallback with persisted cooldown + exponential backoff | change | Why can't I sample, and when can I retry? | Unbounded manual retry |
| D | 60 s HTTP-only refresh while Compute is visible | add | Is my view current? | Stale-until-clicked |
| E | Manual button disabled while the fallback is cooling down, showing the retry time | change | When is the next safe attempt? | Silent repeat clicks |

## Design

### A. The agent - `scripts/gpu_agent.py` (new)

- Python stdlib only (`http.server`, `subprocess`, `json`); no third-party runtime on the box.
- `GET /status` runs exactly one
  `nvidia-smi --query-gpu=index,name,memory.total,memory.used,utilization.gpu,utilization.memory,power.draw,temperature.gpu --format=csv,noheader,nounits`
  and returns:

  ```json
  {"ts": "<utc iso>", "hostname": "megabeast", "gpus": [
    {"index": 0, "name": "...", "memory_total_mib": 24564, "memory_used_mib": 1,
     "util_gpu_pct": 0, "util_mem_pct": 0, "power_w": 20.48, "temp_c": 36}]}
  ```

- Read-only by construction: GET only, no request parameters, no writes, the only
  subprocess is `nvidia-smi`. Binds `0.0.0.0:9014` (default; `--port`/`--bind` override).
  9014 is free on the box: 9013/9412 vLLM, 80 nginx, 8090 miraz app, 8091 sam3, 11434 ollama.
- Runs once in tmux session `gpu-agent`.
- A failed `nvidia-smi` returns HTTP 503 with `{"error": "..."}` - the dashboard then
  treats it exactly like an unreachable agent (honest failure, never invented values).

### B. Deployment - `scripts/deploy_gpu_agent.ps1` (new)

- Default mode: **exactly one** SSH connection that writes the agent to
  `~/tools/gpu_agent.py`, (re)starts the tmux session, and curls `/status` to prove it is up.
- `-Status` mode: HTTP only, no SSH at all.

### C. Dashboard sampling - HTTP first, SSH gated

- `dashboard/config.py`:
  `GPU_AGENT_PORT = 9014`, `GPU_AGENT_TIMEOUT_S = 3`,
  `SSH_SAMPLE_COOLDOWN_S = 600`, `SSH_SAMPLE_BACKOFF_MAX_S = 7200`.
- `dashboard/operators.py` (pure logic, fully testable):
  - The existing `operator_state.json` shape gains
    `"ssh_fallback": {"megabeast": {"last_attempt_ts": "<utc>", "failures": 0}}`.
    `_load_state` migrates a legacy file without rewriting it (same rule as today).
  - `ssh_sample_allowed(host, now_ts=None)` → `(allowed, retry_at)`.
    Window = `SSH_SAMPLE_COOLDOWN_S * 2 ** failures`, capped at
    `SSH_SAMPLE_BACKOFF_MAX_S`; no prior attempt → allowed.
  - `record_ssh_attempt(host, success)` → failure increments and stamps; success resets
    `failures` to 0.
- `dashboard/app.py` `_sample_host`:
  1. Try the agent over HTTP (3 s timeout, no retry). Success → the same sample
     schema/history as today. HTTP outcomes never touch the SSH fallback state.
  2. Only if HTTP failed **and** the payload asked for SSH (`allow_ssh: true`, sent
     only by the explicit click) **and** `ssh_sample_allowed` → one `gpu_status.ps1`
     connection, then `record_ssh_attempt` with its outcome.
  3. Otherwise → an honest error sample: "agent unreachable; SSH retry at HH:MM"
     with no connection made.
- The browser never chooses a host, port or command: the agent URL is built
  server-side from the host registry, exactly like the SSH allowlist today.

### D/E. Compute page - `dashboard/static/js/pages/compute.js`

- While the page is visible, the existing 60 s tick first POSTs
  `/api/operator/gpu/sample` with `{"host": <connected host>, "allow_ssh": false}`
  then reloads the view. The automatic tick can never run SSH (server-enforced).
- The manual button sends `allow_ssh: true`; while the fallback is cooling down it is
  disabled and labelled with the retry time from the server's last error sample.
- The global strip keeps its current contract: last stored sample + age, no new polling.

## What this slice does NOT change

- No SSH from the browser; the `dashboard/actions.py` allowlist is untouched.
- Launch/release GPU actions keep their single-connection design.
- No change to GPUs ownership rules or the sample history format.

## Coordination with slice 6 (Forms), same checkout `G:\Project\Insite\Auto_annotate`

- Slice 6 is being written in parallel by another session (HEAD `4109a2e` at handoff).
- **Held until slice 6 commits** (its session says): `dashboard/app.py`,
  `dashboard/static/css/shell.css`, `tests/test_dashboard_app.py`,
  `tests/test_dashboard_shell_contract.py`, `tests/dashboard_browser_check.py`,
  the three form pages and their JS.
- **Free now**: `dashboard/operators.py`, `dashboard/config.py`,
  `dashboard/static/js/pages/compute.js`, `scripts/`, `tests/test_dashboard_operators.py`.
- Do not restart or stop the uvicorn on port 8123 while slice 6 uses it for browser
  evidence; coordinate first.
- Commits use named paths only, so neither slice sweeps the other's files.

## Delivery order

1. **Phase 1 (can start now):** agent + deploy script + cooldown logic in
   `operators.py` + config constants + their unit tests. No caller yet, so runtime
   behaviour is unchanged and no browser evidence is needed.
2. **Phase 2 (after slice 6 commits):** `app.py` wiring, `compute.js`, API/UI contract
   tests, browser walkthrough of the Compute page with the agent up and down.

## Tests

- `tests/test_gpu_agent.py` (new): CSV → JSON mapping with a mocked `nvidia-smi`,
  malformed rows, non-zero exit → 503, no request parameters honoured.
- `tests/test_dashboard_operators.py`: cooldown window fresh / inside / exponential
  growth / cap / reset on success; persistence round-trip; legacy state file without
  `ssh_fallback` loads and is not rewritten by reads.
- `tests/test_dashboard_app.py` (phase 2): HTTP-first (agent reachable → no
  subprocess), SSH fallback only when allowed and `allow_ssh` is true, never
  otherwise (assert the action runner is not called), error sample carries
  `retry_at`.
- UI contract (phase 2): disabled button + retry text; 60 s tick sends
  `allow_ssh: false`.
- Browser (phase 2): Compute page with the agent up (fresh sample, zero SSH) and down
  (honest error, cooldown visible).

## Acceptance checklist

- [ ] `GET /status` on the box returns nvidia-smi JSON over HTTP; no SSH needed to read GPU state.
- [ ] With the agent up, dashboard sampling makes zero SSH connections.
- [ ] SSH fallback: at most one connection per cooldown window; exponential, capped at 2 h; persisted; reset on success.
- [ ] No automatic path can ever run SSH (asserted in tests).
- [ ] Deploy script uses exactly one SSH connection (asserted in tests).
- [ ] Dashboard suite green; Compute page walked in a real browser with both agent states.

## Evidence method

Follows §11's definition of done: rationale (this file), files touched, pytest
output, browser walkthrough with before/after screenshots at desktop and narrow
widths, overflow and contrast checks, and the before/after measurement that proves
the improvement (SSH connections per sampling session: 1 → 0).

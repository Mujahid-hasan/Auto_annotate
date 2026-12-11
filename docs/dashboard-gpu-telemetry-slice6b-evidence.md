# Slice 6b - GPU telemetry without SSH: rationale and evidence

Plan: `docs/dashboard-gpu-telemetry-slice6b.md`. Branch `feat/whole-frame-auto-annotation`.
Scope: the GPU telemetry path only - the HTTP agent sample, the gated SSH
fallback, the Compute page refresh and the global GPU strip. The shell, the
other pages and `scripts/annotation/` are untouched.

The user question: **"Which GPU is free right now - without risking the box's
SSH port?"**

## The design rule

Port 22 on the GPU box silently rate-limits after roughly seven connections;
each retry refreshes the block. Normal dashboard use must therefore cost
**zero** SSH connections, and the one fallback that can still spend one must
never stack: it is explicit, persisted, exponentially backed off and capped.

Three rules carried from the accepted slices:

1. **A missing fact is a sentence, not a blank.** An unreachable agent is an
   honest note with the retry time, and the last real measurement is kept with
   its age - never erased, never printed as `null`.
2. **Server formats, the renderer maps.** The agent URL, the HTTP probe, the
   cooldown decision, the retry label and every display string live in
   `dashboard/gpu_telemetry.py`, `dashboard/operators.py` and
   `dashboard/compute.py`; the JS only POSTs a boolean flag and prints what it
   was sent.
3. **No automatic path may ever run SSH.** The server default is
   `allow_ssh: false`; only the explicit manual click sends `true`, and even
   then only after HTTP failed and the persisted cooldown allows it.

## Element ledger

| # | Element | Add / change / remove | User question | Why this element | Replaces / removes |
|---|---|---|---|---|---|
| A | HTTP-first sampling: `GET /status` from the agent, one bounded probe | add | Which GPU is free? | The agent is read-only and answers over an HTTP port that the SSH limiter does not touch. 3 s timeout, no retry: a slow agent becomes an honest failure, never a hang. | An SSH connection per sample |
| B | `dashboard/gpu_telemetry.py`: agent URL, bounded fetch, retry label, fallback wording | add | all | Pure formatting/decision helpers with an injected opener, so the HTTP path, the timeout and the no-retry rule are unit-tested without a network. | Ad-hoc URL building inside the route |
| C | SSH fallback stays, but only when `allow_ssh: true` **and** the persisted cooldown allows it | change | Why can't I sample, and when can I retry? | One connection per window at most; exponential backoff capped at 2 h; persisted across restarts; reset on success. HTTP outcomes never touch this state. | Unbounded manual retry |
| D | 60 s visible-page tick sends `{host, allow_ssh: false}` before reloading | change | Is my view current? | The automatic refresh must be HTTP-only by construction, not by convention. | Stale-until-clicked |
| E | Manual button disabled during the cooldown, labelled with the retry time | change | When is the next safe attempt? | A disabled button with the time answers it; a silent repeat click spends the budget again. | Silent repeat clicks |
| F | Last real measurement retained; probe state, age and stale state shown honestly | change | Is this reading current? | A failed probe must not erase the GPU rows or print a placeholder. The host card keeps the last measured rows, their age, and one note: *Agent unreachable - SSH retry at HH:MM UTC*. | Latest row wins even when it is an error |
| G | Error sample carries `retry_at` | change | When can SSH retry? | The API and the page can both explain the cooldown from the stored sample, not from a guess. | An error row with no next step |
| H | Unit / API / UI-contract tests | add | all | HTTP-first, cooldown persistence/backoff/reset, no-automatic-SSH, retention, deploy-script one connection. | Untested wiring |
| I | Deploy script verified over HTTP first; one SSH connection only if the agent is absent | no change | (server-side) | `-Status` is HTTP only; the deploy is exactly one connection. Already asserted in `tests/test_gpu_agent.py`. | - |

## Decisions against the data (reported, not silently dropped)

- **The agent was unreachable over HTTP at the start of this slice**
  (`GET http://192.168.55.23:9014/status` -> connection refused; the deploy
  script's HTTP-only `-Status` mode agreed). One deploy attempt was made, once,
  after the code and tests were done (see below); it succeeded.
- **The shared operator state had no `ssh_fallback` key** (legacy shape):
  reads migrate it without rewriting the file; the first explicit fallback
  attempt is the first writer.
- **The shared GPU history ended in error rows** from earlier failed SSH
  probes. The retention change is exactly what makes those rows stop hiding
  the last real measurement: the live page now shows both hosts as
  `unreachable · last GPU0 free ...`.

## Files touched

| File | Change |
|---|---|
| `dashboard/gpu_telemetry.py` | new: agent URL, one bounded no-retry HTTP probe, retry label, fallback wording |
| `dashboard/app.py` | `_sample_host` is HTTP first; `_ssh_sample` is the explicit, persisted fallback; `allow_ssh` is honoured for one named host only |
| `dashboard/operators.py` | `latest_measurement`, probe facts (`probe_error`, `probe_age_s`, `ssh_allowed`, `ssh_retry_at`) in `hosts_snapshot`, `retry_at` on failure samples |
| `dashboard/compute.py` | host card keeps the last measurement; probe note and disabled-button label; selection note reads the last measurement |
| `dashboard/gpu_strip.py` | strip keeps the last measurement as `last ...` when the probe failed |
| `dashboard/static/js/pages/compute.js` | 60 s tick POSTs `allow_ssh: false`; manual click sends `allow_ssh: true`; disabled retry button |
| `dashboard/static/css/shell.css` | one rule for the amber probe note |
| `tests/dashboard/test_gpu_telemetry.py` | new: HTTP probe, timeout, no retry, non-object JSON, labels |
| `tests/dashboard/test_compute.py` | retention, probe note, no cooldown note, reachable host |
| `tests/dashboard/test_gpu_strip.py` | `last ...` retention and banned strings |
| `tests/test_dashboard_app.py` | HTTP-first makes no SSH; automatic/multi-host never SSH; explicit fallback once; cooldown refusal; HTTP never touches fallback state; API probe facts |
| `tests/test_dashboard_operators.py` | retention with age, reachable probe keeps the budget, `retry_at` |
| `tests/test_dashboard_shell_contract.py` | the two `allow_ssh` flags; no SSH command/target in the browser |
| `tests/test_dashboard_config.py` | the slice-6b constants |
| `tests/dashboard_gpu_telemetry_check.py` | new: Playwright evidence for both agent states, the tick, the click and the route sweep |
| `docs/dashboard-gpu-telemetry-slice6b-evidence.md` | this document |
| `reports/figures/dashboard-gpu-telemetry/` | before/after screenshots and measurements |

## Live agent state

At the start, HTTP only, no SSH:

```
GET http://192.168.55.23:9014/status  ->  AGENT UNREACHABLE: Unable to connect to the remote server
powershell -NoProfile -File scripts/deploy_gpu_agent.ps1 -Status
  === GPU agent status (HTTP only): http://192.168.55.23:9014/status ===
  WARNING: the agent is not answering: http://192.168.55.23:9014/status
```

One deploy attempt (the existing script's single SSH connection), then no retry:

```
=== deploying the GPU agent: one remote connection ===
head: invalid number of bytes: '300\r'
WARNING: ssh returned 1 - the agent may not be running.
```

The remote write and tmux start had actually succeeded; only the final
`curl ... | head -c 300` check failed because Windows PowerShell terminates the
piped script with CRLF, so bash saw `head -c 300\r`. The next HTTP check
(no SSH) proved the agent is up:

```
GET http://192.168.55.23:9014/status  (200)
{"ts": "2026-12-11T05:59:42.091943+00:00", "hostname": "megabeast", "gpus": [
 {"index": 0, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 340, "util_pct": 0, "util_mem_pct": 0, "temp_c": 41, "power_w": 12.77, "mib": 340},
 {"index": 1, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 4, "util_pct": 0, "util_mem_pct": 0, "temp_c": 39, "power_w": 7.08, "mib": 4},
 {"index": 2, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 5, "util_pct": 0, "util_mem_pct": 0, "temp_c": 40, "power_w": 11.73, "mib": 5},
 {"index": 3, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 4, "util_pct": 0, "util_mem_pct": 0, "temp_c": 39, "power_w": 12.94, "mib": 4},
 {"index": 4, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 3930, "util_pct": 0, "util_mem_pct": 0, "temp_c": 50, "power_w": 11.89, "mib": 3930},
 {"index": 5, "name": "NVIDIA RTX 4000 Ada Generation", "total_mib": 20475, "used_mib": 280, "util_pct": 0, "util_mem_pct": 0, "temp_c": 51, "power_w": 15.36, "mib": 280}]}
```

One live dashboard sample over HTTP (`POST /api/operator/gpu/sample`
`{"host": "megabeast", "allow_ssh": false}` on :8124) stored 6 cards
(`ts=2026-12-11T06:00:00.445731+00:00`, GPU 0 `340/20475 MiB`, 41°C) and the
SHA-256 of `dashboard/operator_state.json` was unchanged before and after - the
fallback state was never touched, so **zero SSH connections** were made.

## Test evidence (verbatim summaries)

```
python -m pytest tests -k dashboard -q
937 passed, 1 skipped, 1189 deselected, 1 warning in 10.32s

python -m pytest tests/dashboard -q
501 passed, 1 skipped, 1 warning in 4.95s

python -m pytest tests/test_gpu_agent.py -q
5 passed in 2.51s
```

The gates were green before the slice (916 passed / 490 passed) and grew by the
21 new tests. `tests/test_gpu_agent.py::test_deploy_script_plans_exactly_one_connection`
asserts the deploy's `-DryRun` output contains exactly one `ssh ` and that
`-Status` contains none.

## Browser evidence

```
python tests/dashboard_gpu_telemetry_check.py --label after
[after/desktop] real overflow=False strip=[{'name': 'megabeast', 'state': 'reachable', 'detail': '· GPU1 free 20.0/20.0 GiB · GPU3 free 20.0/20.0 GiB · +4 more · 49°C'}, {'name': 'bigbeast', 'state': 'unreachable', 'detail': '· last GPU0 free 24.0/24.0 GiB · GPU1 free 24.0/24.0 GiB · 37°C'}]
[after/narrow] real overflow=False strip=[...same...]
[after/desktop] agent up OK: strip reachable, 2 GPU rows, sample enabled
[after/narrow] agent up OK: strip reachable, 2 GPU rows, sample enabled
[after/desktop] agent down OK: {'name': 'megabeast', 'state': 'unreachable', 'detail': '· last GPU0 free 24.0/24.0 GiB · GPU1 free 2.1/24.0 GiB · 71°C'}, ['Agent unreachable · SSH retry at 06:10 UTC'], [{'text': 'SSH retry 06:10 UTC', 'disabled': True}]
[after/narrow] agent down OK: ...same...
[after] auto tick OK: [{'host': 'megabeast', 'allow_ssh': False}, {'host': 'megabeast', 'allow_ssh': False}]
[after] manual click OK: {'host': 'megabeast', 'allow_ssh': True}
[after] route sweep OK: 12 routes, no page error, no overflow
wrote reports/figures/dashboard-gpu-telemetry/after/after-measurements.json
```

Screenshots (1905x945 and 760x900):

- `reports/figures/dashboard-gpu-telemetry/before/before-desktop.png`, `before-narrow.png`
- `reports/figures/dashboard-gpu-telemetry/after/after-real-desktop.png`, `after-real-narrow.png`
  (live: megabeast reachable over HTTP, bigbeast unreachable with its last data)
- `reports/figures/dashboard-gpu-telemetry/after/after-agent-up-desktop.png`, `after-agent-up-narrow.png`
- `reports/figures/dashboard-gpu-telemetry/after/after-agent-down-desktop.png`, `after-agent-down-narrow.png`

Measured in the same run (`after-measurements.json`):

| state | viewport | overflow | scroll/client width | GPU rows | probe notes | lowest contrast |
|---|---|---|---|---|---|---|
| real | 1905x945 | no | 1905 / 1905 | 8 | 1 | 4.59 (`.host-probe`) |
| real | 760x900 | no | 760 / 760 | 8 | 1 | 4.59 (`.host-probe`) |
| agent up | 1905x945 | no | 1905 / 1905 | 2 | 0 | 5.02 (`.host-state`) |
| agent up | 760x900 | no | 760 / 760 | 2 | 0 | 5.02 (`.host-state`) |
| agent down | 1905x945 | no | 1905 / 1905 | 2 | 1 | 4.59 (`.host-probe`) |
| agent down | 760x900 | no | 760 / 760 | 2 | 1 | 4.59 (`.host-probe`) |

No state contains `null`, `not_measured`, `NaN`, `undefined` or `MiB`.

## Before / after

| Fact | Before | After |
|---|---|---|
| Strip after a failed probe | `megabeast ● unreachable` - the error sample erased the GPU line | `megabeast ● unreachable · last GPU0 free ... · 39°C` |
| Host card after a failed probe | GPU rows gone, "The last probe returned no GPU rows." | last measured rows kept, `last sample N min ago`, `Agent unreachable · SSH retry at HH:MM UTC` |
| Manual Sample button | always enabled, each click one SSH connection | disabled with the retry time while the cooldown runs |
| 60 s refresh | re-read the stored view only | samples every connected host over HTTP (`allow_ssh: false`), then reloads |
| SSH connections per sampling session | 1 | 0 (HTTP; the fallback is explicit and gated) |

## Acceptance checklist (mapped to the plan)

- [x] `GET /status` on the box returns nvidia-smi JSON over HTTP; no SSH needed
  to read GPU state. - Live output above; `tests/test_gpu_agent.py` and
  `tests/dashboard/test_gpu_telemetry.py`.
- [x] With the agent up, dashboard sampling makes zero SSH connections. -
  `test_operator_sample_http_agent_makes_no_ssh_connection` (even with
  `allow_ssh: true`), plus the live sample with an unchanged operator state.
- [x] SSH fallback: at most one connection per cooldown window; exponential,
  capped at 2 h; persisted; reset on success. -
  `test_ssh_cooldown_starts_at_double_the_base_and_names_the_retry`,
  `test_ssh_backoff_doubles_and_caps_at_two_hours`,
  `test_ssh_success_resets_the_backoff`, `test_connect_preserves_the_ssh_fallback_state`,
  `test_operator_sample_explicit_fallback_runs_exactly_one_ssh`.
- [x] No automatic path can ever run SSH (asserted in tests). -
  `test_operator_sample_automatic_path_never_runs_ssh`,
  `test_operator_sample_multi_host_forces_the_http_only_path`, and the UI
  contract's `allow_ssh: false` tick.
- [x] Deploy script uses exactly one SSH connection (asserted in tests). -
  `tests/test_gpu_agent.py::test_deploy_script_plans_exactly_one_connection`;
  `-Status` uses none.
- [x] Dashboard suite green; Compute page walked in a real browser with both
  agent states. - Gates above; the browser run prints `agent up OK`,
  `agent down OK`, `auto tick OK`, `manual click OK` and the 12-route sweep.

## Open questions

- The deploy script's trailing `head -c 300\r` check makes a successful deploy
  exit 1 on Windows PowerShell. It was not retried (SSH budget) and not changed
  here; the next deploy should either end the remote script with a comment line
  or drop the trailing check.
- The agent is deployed on `megabeast` only. `bigbeast` stays HTTP-first, then
  the explicit fallback; its strip honestly shows the last known data.

# GPU idle-release watchdog

`scripts/gpu_idle_release.py` is a small stdlib-only Python daemon for the GPU
box (`megabeast`, `192.168.55.23`). It watches the services we own and stops a
service once it has been idle for a configurable number of minutes, so a
finished task never keeps a card allocated while nobody is watching.

## Safety model

Ownership is decided only from `/proc/<pid>/cwd` and `/proc/<pid>/cmdline`
against an allowlist of home directories (`allow_roots`, default
`/home/muja/`). A process of another account -- for example miraz's
`/home/miraz/ai-research` on GPU 4 -- is never a candidate, whatever GPU it sits
on. The GPU index is used only to ask "is this card busy", never "whose process
is this".

Just before a stop, ownership is re-read from `/proc`; if a pid moved outside
the allowlist or outside the service directory, the stop is blocked and logged
as `stop_blocked`.

`/proc/<pid>/cwd` is unreadable for another user's process, which is fine: such
a process has no readable cwd, and its cmdline does not point into
`/home/muja/`, so it is simply not owned.

## How idleness is decided

Every `check_interval_s` (default 60 s) the daemon reads
`nvidia-smi --query-compute-apps=pid,gpu_uuid,used_memory` and
`nvidia-smi --query-gpu=index,uuid,utilization.gpu`.

A service with at least one owned process is **active** when either:

- GPU utilisation is above 0 on a GPU one of its processes is using, or
- its log file changed (size or mtime) since the previous check.

The log-growth signal is the cheap proxy for "an HTTP request arrived". It
keeps a ~35 minute annotation run safe even between inferences, when the GPU is
idle but requests still flow. Configure `log` for every service that serves
requests.

When `log_pattern` (a regex) is set, growth alone is not enough: the daemon
reads only the appended bytes, keeps an incomplete trailing line for the next
check, and counts activity only when a complete new line matches the pattern.
That is how health-check polling (`GET /health`) stops keeping a service
alive. Use a pattern that matches real work, for example `"POST /"` for vLLM
(inference requests are POSTs; health and model listing are GETs) or
`"POST /detect"` for the detector (preview GETs are not run activity).

After `idle_minutes` (default 15) of consecutive inactivity the service is
stopped with its configured action, and the idle timer starts over.

A service whose processes cannot be attributed (no owned pid matches) is never
stopped -- it is logged as `service_down`. That is the safe failure: configure
`workdir`, `match`, `pid_file` or `pid_command` until the pid shows up.

## Configuration

`scripts/gpu_idle_release.example.json` is a working example. Global keys:

| key | default | meaning |
|---|---|---|
| `check_interval_s` | `60` | seconds between checks |
| `idle_minutes` | `15` | consecutive idle minutes before a stop |
| `allow_roots` | `["/home/muja/"]` | ownership allowlist; a process outside every root is never touched |

Per service:

| key | meaning |
|---|---|
| `name` | unique label used in log lines |
| `workdir` | directory a process must live in (cwd prefix or cmdline token) to belong to the service |
| `match` | extra cmdline substrings that identify the service, e.g. `["9013"]` |
| `pid_file` | file with the service pid (detector writes `detector.pid`) |
| `pid_command` | argv whose stdout is pids, e.g. `["pgrep", "-f", "vllm serve"]`; the pids are still ownership-checked |
| `log` | HTTP-activity log; omit and only GPU utilisation counts |
| `log_pattern` | regex; when set, only appended log lines matching it count as HTTP activity (e.g. `"POST /"`); an incomplete trailing line is matched once completed |
| `port` | recorded in log lines only |
| `gpus` | fallback cards to check when a pid cannot be mapped to a GPU |
| `idle_minutes` | per-service override |
| `allow_roots` | per-service ownership override |
| `stop` | `{"kind": "script", "command": ["/path/stop.sh"], "cwd": "..."}` or `{"kind": "tmux", "session": "vllm-9013"}` |

Two fields in the example must be confirmed on the box before trusting them:

- `sam3-ours`: the real stop script name (the example says `stop.sh`) and its
  log path.
- `vllm-vlm`: the tmux session name (the example says `vllm-9013`) and a
  `match` token present in the GPU-holding processes' cmdline. Check with
  `ps -eo pid,ppid,args | grep -i vllm` on the box. If the workers do not carry
  `9013`, add a token they do carry, or a `pid_command`.

## Deploy (one SSH connection)

From the repo root on Windows:

```powershell
.\scripts\deploy_gpu_idle_release.ps1 -DryRun      # show the ssh command
.\scripts\deploy_gpu_idle_release.ps1              # copy script+config, start tmux, tail the log
.\scripts\deploy_gpu_idle_release.ps1 -ConfigPath .\my_config.json
.\scripts\deploy_gpu_idle_release.ps1 -Status      # one read-only connection
```

The deploy writes `~/tools/gpu_idle_release.py` and
`~/tools/gpu_idle_release.json`, (re)creates the tmux session
`gpu-idle-release`, and starts the daemon with
`--log-file ~/tools/gpu_idle_release.log`. The tmux session survives SSH
disconnects.

To keep it across reboots instead, a user unit (no sudo needed to create it):

```ini
# ~/.config/systemd/user/gpu-idle-release.service
[Unit]
Description=GPU idle-release watchdog
After=network.target

[Service]
ExecStart=/usr/bin/python3 %h/tools/gpu_idle_release.py --config %h/tools/gpu_idle_release.json --log-file %h/tools/gpu_idle_release.log
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now gpu-idle-release.service
```

## Operating it

```bash
# what it would do right now, without stopping anything
python3 ~/tools/gpu_idle_release.py --config ~/tools/gpu_idle_release.json --once --dry-run

# one-shot check that acts on currently idle services (idle_minutes 0)
python3 ~/tools/gpu_idle_release.py --config ~/tools/gpu_idle_release.json --once --idle-minutes 0

# follow the structured log
tail -f ~/tools/gpu_idle_release.log
```

Structured lines look like:

```
2026-12-10T16:40:56+00:00 level=INFO event=idle_start service=detector-ours pids=1234 threshold_s=900
2026-12-10T16:55:56+00:00 level=INFO event=stopping service=detector-ours pids=1234 idle_s=900 port=8092
2026-12-10T16:55:57+00:00 level=INFO event=stopped service=detector-ours pids=1234
```

`--once` starts with a clean state, so it never has 15 minutes of history; use
`--idle-minutes 0` with `--dry-run` to preview stops in one shot.

## Tests

```powershell
python -m pytest tests/test_gpu_idle_release.py -q
```

Every OS seam is faked: nvidia-smi output, `/proc` cwd+cmdline, the clock, log
growth and the stop action.

## Failure modes

- **Log proxy is only as good as the log.** Without `log_pattern`, a service
  that writes heartbeats or keep-alives never looks idle (GPUs are not
  released). With `log_pattern`, health-check polling no longer keeps a
  service alive, but the pattern must cover all real work: a service whose
  real requests are GET-only must not set a POST pattern, or it looks idle
  while a request is in flight (could be stopped mid-run). A service that
  buffers its log, or runs with request logging disabled, looks idle while a
  request is in flight either way. Keep `idle_minutes` conservative and leave
  request logging on.
- **GPU utilisation is sampled.** A long kernel can read 0 % between samples,
  and a card shared with another account can read busy for our process. The
  log signal and the ownership filter respectively cover the two directions.
- **Unattributable processes are never stopped.** If vLLM workers do not match
  `workdir`/`match`, the service stays up forever -- by design.
- **nvidia-smi failure skips the tick.** No idle time accrues while the driver
  query fails (`gpu_query_failed`).
- **Stop failure is logged and retried** after a grace period
  (`stop_failed`), e.g. when `stop.sh` refuses because the pid's cwd moved.
- **Pid reuse** is caught by the pre-stop re-read: a reused pid with a
  different cwd blocks the stop.

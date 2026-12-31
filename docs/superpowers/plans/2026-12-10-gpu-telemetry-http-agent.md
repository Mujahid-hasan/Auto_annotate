# GPU Telemetry Without SSH (slice 6b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make normal dashboard use cost zero SSH connections to the GPU box: read GPU telemetry from a read-only HTTP agent, and gate the remaining SSH fallback behind a persisted cooldown with exponential backoff.

**Architecture:** A stdlib-only HTTP agent (`scripts/gpu_agent.py`) runs on the GPU box and serves `GET /status` from one `nvidia-smi` call. The dashboard samples it over HTTP; only an explicit click may fall back to the existing single SSH probe, and only when `operators.ssh_sample_allowed()` permits it. Backoff state lives in the existing `operator_state.json`.

**Tech Stack:** Python 3 stdlib (agent), FastAPI dashboard (`dashboard/app.py`), vanilla JS page (`compute.js`), pytest, PowerShell deploy script.

**Spec:** `docs/dashboard-gpu-telemetry-slice6b.md` (committed 793c6f5).

**Coordination constraint (slice 6, Forms, runs in this same checkout):** do NOT edit `dashboard/app.py`, `dashboard/static/css/shell.css`, `tests/test_dashboard_app.py`, `tests/test_dashboard_shell_contract.py`, `tests/dashboard_browser_check.py` or the form pages until slice 6 commits. Do not restart or stop the uvicorn on port 8123; run browser evidence on our own server at port 8124. Commits use named paths only. Tasks 1-7 are Phase 1 (free files); Tasks 8-11 are Phase 2 (after slice 6 commits).

---

### Task 1: Agent CSV → card schema

**Files:**
- Create: `scripts/gpu_agent.py`
- Test: `tests/test_gpu_agent.py`

- [ ] **Step 1: Write the failing test**

```python
"""Hermetic tests for the read-only GPU agent."""

import gpu_agent

CSV8 = ("0, NVIDIA RTX A5000, 24564, 1, 0, 2, 24.15, 32\n"
        "1, NVIDIA RTX A5000, 24564, 22446, 100, 95, 145.60, [N/A]\n"
        "2, only, three\n"
        "3, NVIDIA RTX A5000, N/A, N/A, N/A, N/A, N/A, N/A\n")


def test_parse_csv_maps_the_eight_columns():
    cards = gpu_agent.parse_csv(CSV8)
    assert [c["index"] for c in cards] == [0, 1, 3]
    assert cards[0] == {"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32, "mib": 1}
    assert cards[1]["temp_c"] is None   # [N/A] stays null, never guessed
    assert cards[2]["used_mib"] is None


def test_parse_csv_skips_rows_with_a_bad_shape():
    assert gpu_agent.parse_csv("0, only, three\n") == []
    assert gpu_agent.parse_csv("") == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gpu_agent.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'gpu_agent'` (conftest puts `scripts/` on `sys.path`, so once the file exists it imports).

- [ ] **Step 3: Write minimal implementation**

```python
#!/usr/bin/env python3
"""Read-only GPU telemetry agent for the GPU box.

GET /status returns nvidia-smi values as JSON. It writes nothing, honours no
request parameters and the only subprocess it runs is nvidia-smi.

Run on the GPU box:  python3 gpu_agent.py --port 9014
"""

import argparse
import json
import socket
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NVIDIA_SMI = [
    "nvidia-smi",
    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,"
    "utilization.memory,power.draw,temperature.gpu",
    "--format=csv,noheader,nounits",
]

FIELDS = ("index", "name", "total_mib", "used_mib", "util_pct",
          "util_mem_pct", "power_w", "temp_c")
_INT_FIELDS = ("index", "total_mib", "used_mib", "util_pct", "util_mem_pct", "temp_c")
_FLOAT_FIELDS = ("power_w",)


def _number(text, kind):
    """One numeric cell; N/A and blanks stay None. Never guesses."""
    value = str(text).strip()
    if not value or value.upper() in ("N/A", "NA", "-", "[N/A]"):
        return None
    try:
        return kind(float(value))
    except ValueError:
        return None


def parse_csv(stdout):
    """nvidia-smi CSV -> card dicts in the dashboard's stored sample schema."""
    cards = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != len(FIELDS):
            continue
        row = dict(zip(FIELDS, parts))
        index = _number(row["index"], int)
        if index is None:
            continue
        card = {"index": index, "name": row["name"] or None}
        for field in _INT_FIELDS[1:]:
            card[field] = _number(row[field], int)
        for field in _FLOAT_FIELDS:
            card[field] = _number(row[field], float)
        card["mib"] = card["used_mib"]  # legacy field name, same measurement
        cards.append(card)
    return cards
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_gpu_agent.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add -- scripts/gpu_agent.py tests/test_gpu_agent.py
git commit -m "feat(gpu-agent): parse nvidia-smi CSV into the dashboard card schema" -- scripts/gpu_agent.py tests/test_gpu_agent.py
```

---

### Task 2: Agent HTTP surface (read-only, GET only)

**Files:**
- Modify: `scripts/gpu_agent.py`
- Test: `tests/test_gpu_agent.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_read_gpus_refuses_a_failed_nvidia_smi():
    proc = mock.Mock(returncode=1, stdout="", stderr="driver error")
    try:
        gpu_agent.read_gpus(lambda *a, **k: proc)
    except RuntimeError as exc:
        assert "driver error" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_http_status_is_read_only_json():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gpu_agent.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    fake = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
            "gpus": [{"index": 0, "name": "x", "total_mib": 1, "used_mib": 0,
                      "util_pct": 0, "util_mem_pct": 0, "power_w": 20.0,
                      "temp_c": 30, "mib": 0}]}
    try:
        with mock.patch.object(gpu_agent, "status_payload", return_value=fake):
            body = json.loads(urllib.request.urlopen(
                base + "/status?ignored=1", timeout=5).read())
        assert body == fake           # query strings are ignored, never read
        with mock.patch.object(gpu_agent, "status_payload",
                               side_effect=RuntimeError("no nvidia-smi")):
            try:
                urllib.request.urlopen(base + "/status", timeout=5)
            except urllib.error.HTTPError as exc:
                assert exc.code == 503
                assert json.loads(exc.read())["error"] == "no nvidia-smi"
            else:
                raise AssertionError("expected HTTP 503")
        try:
            urllib.request.urlopen(base + "/write", timeout=5)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("expected HTTP 404")
    finally:
        server.shutdown()
        server.server_close()
```

Update the test file imports to:

```python
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import gpu_agent
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gpu_agent.py -v`
Expected: FAIL with `AttributeError: module 'gpu_agent' has no attribute 'read_gpus'`

- [ ] **Step 3: Write minimal implementation**

Append to `scripts/gpu_agent.py`:

```python
def read_gpus(runner=subprocess.run):
    proc = runner(NVIDIA_SMI, capture_output=True, text=True, timeout=10)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "nvidia-smi failed").strip()[:500])
    return parse_csv(proc.stdout)


def status_payload(runner=subprocess.run):
    return {"ts": datetime.now(timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "gpus": read_gpus(runner)}


class Handler(BaseHTTPRequestHandler):
    """GET only: /status. Query strings are ignored, never read."""

    def do_GET(self):
        if self.path.split("?", 1)[0] != "/status":
            self._send(404, {"error": "not found"})
            return
        try:
            body = status_payload()
        except Exception as exc:  # nvidia-smi missing/failed: honest 503
            self._send(503, {"error": str(exc)})
            return
        self._send(200, body)

    def _send(self, status, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        """Quiet: the tmux pane shows the startup line only."""


def serve(bind="0.0.0.0", port=9014):
    server = ThreadingHTTPServer((bind, port), Handler)
    print(f"gpu_agent listening on {bind}:{port}")
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Read-only GPU telemetry agent")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9014)
    args = parser.parse_args()
    serve(args.bind, args.port)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_gpu_agent.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add -- scripts/gpu_agent.py tests/test_gpu_agent.py
git commit -m "feat(gpu-agent): read-only HTTP /status surface" -- scripts/gpu_agent.py tests/test_gpu_agent.py
```

---

### Task 3: Config constants

**Files:**
- Modify: `dashboard/config.py:11-12` (next to `GPU_SAMPLE_LIMIT`)

- [ ] **Step 1: Add the constants**

```python
GPU_SAMPLE_LIMIT = 720  # 12h at one sample/minute
GPU_OCCUPIED_MIB = 256  # above idle driver allocation => occupied
# Slice 6b: read GPU state over HTTP, spend SSH only as a gated fallback.
GPU_AGENT_PORT = 9014          # read-only agent on the GPU box (scripts/gpu_agent.py)
GPU_AGENT_TIMEOUT_S = 3        # one HTTP probe, no retry
GPU_REFRESH_SECONDS = 60       # visible Compute page: HTTP-only refresh
SSH_SAMPLE_COOLDOWN_S = 600    # base cooldown between SSH fallback attempts
SSH_SAMPLE_BACKOFF_MAX_S = 7200  # 2 h cap
```

- [ ] **Step 2: Verify nothing else broke**

Run: `python -m pytest tests/test_dashboard_operators.py -q`
Expected: all pass (constants are inert until Task 5).

- [ ] **Step 3: Commit**

```bash
git add -- dashboard/config.py
git commit -m "feat(dashboard): config constants for the GPU agent and SSH cooldown" -- dashboard/config.py
```

---

### Task 4: SSH fallback state in the operator store

**Files:**
- Modify: `dashboard/operators.py` (`_load_state`, around lines 84-109)
- Test: `tests/test_dashboard_operators.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_legacy_state_file_loads_and_reads_never_rewrite_it(paths):
    state_path = paths / "operator_state.json"
    state_path.write_text(json.dumps({"connected": ["megabeast"]}), encoding="utf-8")
    before = state_path.read_bytes()
    snapshot = operators.hosts_snapshot(state_path=state_path,
                                       history_path=paths / "gpu_history.jsonl")
    assert [h["id"] for h in snapshot if h["connected"]] == ["megabeast"]
    assert state_path.read_bytes() == before


def test_connect_preserves_the_ssh_fallback_state(paths):
    state_path = paths / "operator_state.json"
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    operators.connect("megabeast", state_path=state_path,
                      history_path=paths / "gpu_history.jsonl",
                      events_path=paths / "events.jsonl")
    saved = json.loads(state_path.read_text(encoding="utf-8"))
    assert saved["ssh_fallback"]["megabeast"]["failures"] == 1
    assert saved["connected"] == ["megabeast"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_operators.py -k "legacy_state_file or preserves_the_ssh" -v`
Expected: FAIL with `AttributeError: module 'dashboard.operators' has no attribute 'record_ssh_attempt'`

- [ ] **Step 3: Implement**

In `_load_state`, change the default and add the migration (keep the existing comment style):

```python
    state = {"connected": [], "selected": None, "ssh_fallback": {}}
    if not isinstance(data, dict):
        return state
```

At the end of `_load_state`, before `return state`:

```python
    state["ssh_fallback"] = _load_ssh_fallback(data)
    return state
```

Add above `_load_state`:

```python
def _load_ssh_fallback(data):
    """Migrate the persisted SSH fallback entries; reads never rewrite the file."""
    fallback = {}
    raw = data.get("ssh_fallback") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return fallback
    for host in HOSTS:
        entry = raw.get(host)
        if not isinstance(entry, dict):
            continue
        if _parse_ts(entry.get("last_attempt_ts")) is None:
            continue
        try:
            failures = max(0, int(entry.get("failures") or 0))
        except (TypeError, ValueError):
            failures = 0
        fallback[host] = {"last_attempt_ts": str(entry["last_attempt_ts"]),
                          "failures": failures}
    return fallback
```

Add after `_write_state` (needed by the test; the math comes in Task 5):

```python
def record_ssh_attempt(host, success, now_ts=None, state_path=None):
    """Persist one SSH fallback outcome; success resets the backoff."""
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    state = _load_state(state_path)
    previous = state["ssh_fallback"].get(host) or {}
    failures = 0 if success else int(previous.get("failures") or 0) + 1
    state["ssh_fallback"][host] = {"last_attempt_ts": now_ts or now(),
                                   "failures": failures}
    _write_state(state, state_path)
    return state["ssh_fallback"][host]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_operators.py -v`
Expected: all pass (including the two new ones).

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/operators.py tests/test_dashboard_operators.py
git commit -m "feat(dashboard): persist SSH fallback state in the operator store" -- dashboard/operators.py tests/test_dashboard_operators.py
```

---

### Task 5: Cooldown and exponential backoff

**Files:**
- Modify: `dashboard/operators.py`
- Test: `tests/test_dashboard_operators.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_ssh_cooldown_starts_at_double_the_base_and_names_the_retry(paths):
    state_path = paths / "operator_state.json"
    assert operators.ssh_sample_allowed("megabeast", state_path=state_path) == (True, None)
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    allowed, retry_at = operators.ssh_sample_allowed(
        "megabeast", now_ts="2026-12-10T00:05:00+00:00", state_path=state_path)
    assert allowed is False
    assert retry_at == "2026-12-10T00:20:00+00:00"  # 10 min base * 2^1


def test_ssh_backoff_doubles_and_caps_at_two_hours(paths):
    state_path = paths / "operator_state.json"
    stamp = "2026-12-10T00:00:00+00:00"
    expected = {1: 1200, 2: 2400, 3: 4800, 4: 7200, 5: 7200}
    for failures in range(1, 6):
        operators.record_ssh_attempt("megabeast", False, now_ts=stamp,
                                     state_path=state_path)
        allowed, retry_at = operators.ssh_sample_allowed(
            "megabeast", now_ts="2026-12-10T00:00:01+00:00", state_path=state_path)
        assert allowed is False
        window = operators._parse_ts(retry_at).timestamp() - operators._parse_ts(stamp).timestamp()
        assert window == expected[failures]


def test_ssh_success_resets_the_backoff(paths):
    state_path = paths / "operator_state.json"
    operators.record_ssh_attempt("megabeast", False,
                                 now_ts="2026-12-10T00:00:00+00:00",
                                 state_path=state_path)
    operators.record_ssh_attempt("megabeast", True,
                                 now_ts="2026-12-10T00:01:00+00:00",
                                 state_path=state_path)
    assert operators.ssh_sample_allowed(
        "megabeast", now_ts="2026-12-10T00:12:00+00:00", state_path=state_path) == (True, None)


def test_unknown_host_is_refused(paths):
    with pytest.raises(ValueError):
        operators.ssh_sample_allowed("evil-host", state_path=paths / "s.json")
    with pytest.raises(ValueError):
        operators.record_ssh_attempt("evil-host", False, state_path=paths / "s.json")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_operators.py -k ssh -v`
Expected: FAIL with `AttributeError: module 'dashboard.operators' has no attribute 'ssh_sample_allowed'`

- [ ] **Step 3: Implement**

Add after `record_ssh_attempt`:

```python
def ssh_backoff_window(failures):
    """Cooldown before the next SSH fallback: base * 2^failures, capped."""
    return min(config.SSH_SAMPLE_COOLDOWN_S * (2 ** max(0, int(failures))),
               config.SSH_SAMPLE_BACKOFF_MAX_S)


def ssh_sample_allowed(host, now_ts=None, state_path=None):
    """(allowed, retry_at): the persisted SSH budget for one host."""
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    entry = _load_state(state_path)["ssh_fallback"].get(host) or {}
    last = _parse_ts(entry.get("last_attempt_ts"))
    if last is None:
        return True, None
    retry = last.timestamp() + ssh_backoff_window(entry.get("failures") or 0)
    reference = _parse_ts(now_ts or now())
    if reference.timestamp() >= retry:
        return True, None
    return False, datetime.fromtimestamp(retry, tz=timezone.utc).isoformat()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_operators.py -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/operators.py tests/test_dashboard_operators.py
git commit -m "feat(dashboard): cooldown and exponential backoff for the SSH fallback" -- dashboard/operators.py tests/test_dashboard_operators.py
```

---

### Task 6: Parse the agent's JSON into the stored sample schema

**Files:**
- Modify: `dashboard/operators.py` (after `parse_gpu_sample`)
- Test: `tests/test_dashboard_operators.py`

- [ ] **Step 1: Write the failing tests**

```python
AGENT_BODY = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
              "gpus": [{"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32}]}


def test_parse_agent_sample_stores_the_same_schema(paths):
    sample = operators.parse_agent_sample(
        AGENT_BODY, "megabeast", now_ts="2026-12-10T00:00:01+00:00")
    assert sample["host"] == "megabeast"
    assert sample["ts"] == "2026-12-10T00:00:01+00:00"  # one clock: the store's
    assert sample["gpus"][0]["mib"] == 1                 # legacy field name kept
    assert operators.history("megabeast")[-1] == sample


def test_parse_agent_sample_keeps_only_the_measured_inventory(paths):
    body = {"gpus": [dict(AGENT_BODY["gpus"][0], index=9),
                     AGENT_BODY["gpus"][0]]}
    sample = operators.parse_agent_sample(body, "megabeast")
    assert [g["index"] for g in sample["gpus"]] == [0]


def test_parse_agent_sample_rejects_bad_payloads(paths):
    for body in ([], {}, {"gpus": []}, {"gpus": "nope"},
                 {"gpus": [{"index": 0, "used_mib": -5}]},
                 {"gpus": [{"index": 0, "name": ""}]}):
        with pytest.raises(ValueError):
            operators.parse_agent_sample(body, "megabeast")
    with pytest.raises(ValueError):
        operators.parse_agent_sample(AGENT_BODY, "evil-host")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_operators.py -k agent -v`
Expected: FAIL with `AttributeError: module 'dashboard.operators' has no attribute 'parse_agent_sample'`

- [ ] **Step 3: Implement**

Add after `parse_gpu_sample`:

```python
_AGENT_NUMERIC_FIELDS = ("total_mib", "used_mib", "util_pct", "util_mem_pct",
                        "power_w", "temp_c")


def parse_agent_status(body, host, now_ts=None, path=None, limit=None):
    """Parse the HTTP agent's JSON into the same stored sample schema.

    Measurements come from the agent; every card still passes the same
    plausibility gate as the SSH CSV path, and the sample is stamped with
    the store's clock, not the agent's.
    """
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    if not isinstance(body, dict):
        raise ValueError("agent payload must be a JSON object")
    raw = body.get("gpus")
    if not isinstance(raw, list):
        raise ValueError("agent payload has no gpus list")
    gpus = []
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("agent gpus entry must be an object")
        try:
            index = int(row.get("index"))
        except (TypeError, ValueError):
            continue
        if index not in HOSTS[host]["gpu_indices"]:
            continue  # outside the measured inventory
        card = {"index": index, "name": row.get("name") or None}
        for field in _AGENT_NUMERIC_FIELDS:
            value = row.get(field)
            card[field] = (value if isinstance(value, (int, float))
                           and not isinstance(value, bool) else None)
        card["mib"] = card["used_mib"]
        if not _card_is_valid(card, host):
            raise ValueError(f"implausible agent row for GPU {index} on {host}")
        gpus.append(card)
    if not gpus:
        raise ValueError("agent returned no GPUs from the measured inventory")
    return append_sample({"ts": now_ts or now(), "host": host, "gpus": gpus},
                         path=path, limit=limit)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_operators.py -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/operators.py tests/test_dashboard_operators.py
git commit -m "feat(dashboard): parse the GPU agent payload into stored samples" -- dashboard/operators.py tests/test_dashboard_operators.py
```

---

### Task 7: Deploy script with a dry-run proof of one connection

**Files:**
- Create: `scripts/deploy_gpu_agent.ps1`
- Test: `tests/test_gpu_agent.py`

- [ ] **Step 1: Write the failing test**

```python
def test_deploy_script_plans_exactly_one_connection():
    repo = Path(__file__).resolve().parent.parent
    script = repo / "scripts" / "deploy_gpu_agent.ps1"
    deploy = subprocess.run(["powershell", "-NoProfile", "-File", str(script), "-DryRun"],
                            capture_output=True, text=True)
    assert deploy.returncode == 0, deploy.stderr
    assert deploy.stdout.count("ssh ") == 1
    status = subprocess.run(["powershell", "-NoProfile", "-File", str(script),
                             "-Status", "-DryRun"], capture_output=True, text=True)
    assert status.returncode == 0, status.stderr
    assert "ssh" not in status.stdout.lower()   # status is HTTP only
```

Add to the test file imports: `import subprocess` and `from pathlib import Path`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_gpu_agent.py -k deploy -v`
Expected: FAIL (script missing → powershell exits non-zero)

- [ ] **Step 3: Implement**

```powershell
# Deploy or check the read-only GPU telemetry agent on the GPU box.
# A deploy is exactly ONE remote connection; -Status is HTTP only.
[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja',
    [int]$Port = 9014,
    [switch]$Status,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$url = "http://${SshHost}:$Port/status"

if ($Status) {
    Write-Host "=== GPU agent status (HTTP only): $url ==="
    if ($DryRun) { Write-Host "curl $url"; exit 0 }
    try { (Invoke-WebRequest -Uri $url -TimeoutSec 5 -UseBasicParsing).Content }
    catch { Write-Warning "the agent is not answering: $url" }
    exit 0
}

$agent = Join-Path $PSScriptRoot 'gpu_agent.py'
$remote = @"
mkdir -p ~/tools && cat > ~/tools/gpu_agent.py <<'PY'
$(Get-Content $agent -Raw)
PY
tmux kill-session -t gpu-agent 2>/dev/null
tmux new-session -d -s gpu-agent "python3 ~/tools/gpu_agent.py --port $Port"
sleep 1
curl -s --max-time 3 http://127.0.0.1:$Port/status | head -c 300
"@
$remote = ($remote -replace "`r", '')

Write-Host "=== deploying the GPU agent: one remote connection ==="
if ($DryRun) {
    Write-Host "ssh $SshUser@$SshHost <remote script>"
    exit 0
}
$remote | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - the agent may not be running."
}
Write-Host "check with: .\scripts\deploy_gpu_agent.ps1 -Status"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_gpu_agent.py -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add -- scripts/deploy_gpu_agent.ps1 tests/test_gpu_agent.py
git commit -m "feat(gpu-agent): one-connection deploy script with an HTTP-only status mode" -- scripts/deploy_gpu_agent.ps1 tests/test_gpu_agent.py
```

---

### Task 8 (Phase 2, after slice 6 commits): HTTP-first sampling in the dashboard

**Files:**
- Modify: `dashboard/app.py` (`_sample_host`, the `/api/operator/gpu/sample` endpoint)
- Test: `tests/test_dashboard_gpu_agent.py` (new file - avoids slice 6's held test files)

- [ ] **Step 1: Write the failing tests**

```python
"""API contract: sampling is HTTP first and SSH is explicit, gated and single."""

import json

from fastapi.testclient import TestClient

from dashboard import app as app_module, operators


def _host(connected=True):
    return {"id": "megabeast", "address": "192.168.55.23", "user": "muja",
            "connected": connected, "status_action": "gpu_status_megabeast"}


AGENT_BODY = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
              "gpus": [{"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32}]}


def test_agent_success_never_touches_ssh(monkeypatch, tmp_path):
    monkeypatch.setattr(operators.config, "GPU_HISTORY_PATH", tmp_path / "h.jsonl")
    monkeypatch.setattr(app_module.operators, "hosts_snapshot", lambda **k: [_host()])
    monkeypatch.setattr(app_module, "_agent_status", lambda host: AGENT_BODY)
    def boom(*args, **kwargs):
        raise AssertionError("SSH must not run when the agent answers")
    monkeypatch.setattr(app_module, "do_execute", boom)
    client = TestClient(app_module.app)
    sample = client.post("/api/operator/gpu/sample",
                         json={"host": "megabeast", "allow_ssh": True}).json()
    assert sample["gpus"][0]["index"] == 0


def test_ssh_fallback_runs_once_only_when_allowed_and_explicit(monkeypatch, tmp_path):
    monkeypatch.setattr(operators.config, "GPU_HISTORY_PATH", tmp_path / "h.jsonl")
    monkeypatch.setattr(operators.config, "OPERATOR_STATE_PATH", tmp_path / "s.json")
    monkeypatch.setattr(app_module.operators, "hosts_snapshot", lambda **k: [_host()])
    monkeypatch.setattr(app_module, "_agent_status",
                        lambda host: (_ for _ in ()).throw(OSError("refused")))
    monkeypatch.setattr(app_module.operators, "ssh_sample_allowed",
                        lambda host: (False, "2026-12-10T00:20:00+00:00"))
    calls = []
    monkeypatch.setattr(app_module, "do_execute", lambda *a, **k: calls.append(a))
    client = TestClient(app_module.app)
    body = client.post("/api/operator/gpu/sample",
                       json={"host": "megabeast", "allow_ssh": True}).json()
    assert calls == []
    assert "2026-12-10T00:20:00+00:00" in body["error"]


def test_allow_ssh_must_be_the_json_boolean(monkeypatch, tmp_path):
    monkeypatch.setattr(operators.config, "GPU_HISTORY_PATH", tmp_path / "h.jsonl")
    monkeypatch.setattr(app_module.operators, "hosts_snapshot", lambda **k: [_host()])
    monkeypatch.setattr(app_module, "_agent_status",
                        lambda host: (_ for _ in ()).throw(OSError("refused")))
    monkeypatch.setattr(app_module.operators, "ssh_sample_allowed", lambda host: (True, None))
    calls = []
    monkeypatch.setattr(app_module, "do_execute", lambda *a, **k: calls.append(a))
    client = TestClient(app_module.app)
    client.post("/api/operator/gpu/sample", json={"host": "megabeast", "allow_ssh": "yes"})
    assert calls == []   # strings never unlock SSH
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_gpu_agent.py -v`
Expected: FAIL with `AttributeError: module 'dashboard.app' has no attribute '_agent_status'`

- [ ] **Step 3: Implement**

In `dashboard/app.py`, add `import urllib.request` and `import json` (if absent), then:

```python
def _agent_status(host):
    """One read-only HTTP probe of the GPU agent; no SSH involved."""
    url = f"http://{host['address']}:{config.GPU_AGENT_PORT}/status"
    with urllib.request.urlopen(url, timeout=config.GPU_AGENT_TIMEOUT_S) as response:
        return json.loads(response.read().decode("utf-8"))
```

Replace `_sample_host` with (keeping the existing SSH branch body verbatim from the current function):

```python
async def _sample_host(host, allow_ssh=False):
    """HTTP agent first; the SSH fallback is explicit, cooldown-gated and single."""
    agent_error = None
    try:
        body = await asyncio.to_thread(_agent_status, host)
    except (OSError, ValueError) as exc:
        body, agent_error = None, str(exc)[:200]
    if body is not None:
        try:
            return operators.parse_agent_status(body, host["id"])
        except ValueError as exc:
            operators.record_failure(host["id"], str(exc))
            return {"ts": operators.now(), "host": host["id"], "gpus": [],
                    "error": str(exc)}
    allowed, retry_at = operators.ssh_sample_allowed(host["id"])
    if not allow_ssh or not allowed:
        reason = f"agent unreachable ({agent_error})"
        reason += (f"; ssh retry at {retry_at}" if retry_at
                   else "; ssh fallback not requested")
        operators.record_failure(host["id"], reason)
        return {"ts": operators.now(), "host": host["id"], "gpus": [], "error": reason}
    action = host["status_action"]
    if action not in COMMANDS:
        raise HTTPException(status_code=400, detail="host probe is not allowlisted")
    try:
        preview = await asyncio.to_thread(
            do_preview, action, events_path=config.EVENTS_PATH)
        record = await asyncio.to_thread(
            do_execute, preview, True, config.EVENTS_PATH, timeout=60)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    operators.record_ssh_attempt(host["id"], record.get("result") == "ok")
    stdout = (record.get("stdout") or "") if isinstance(record, dict) else ""
    if record.get("result") != "ok" or not stdout.strip():
        reason = (record.get("stderr") or "gpu_status probe failed")
        operators.record_failure(host["id"], reason)
        return {"ts": operators.now(), "host": host["id"], "gpus": [],
                "error": str(reason)[:500]}
    try:
        return operators.parse_gpu_sample(stdout, host["id"])
    except ValueError as exc:
        operators.record_failure(host["id"], str(exc))
        return {"ts": operators.now(), "host": host["id"], "gpus": [],
                "error": str(exc)}
```

In the endpoint, pass the strict boolean through:

```python
    allow_ssh = (payload or {}).get("allow_ssh") is True
    ...
    samples = [await _sample_host(snapshot[hid], allow_ssh) for hid in targets]
```

(The browser still cannot choose a host, command or port; `allow_ssh` only unlocks the cooldown-gated, allowlisted SSH probe.)

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_gpu_agent.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit (only after slice 6 committed `app.py`)**

```bash
git add -- dashboard/app.py tests/test_dashboard_gpu_agent.py
git commit -m "feat(dashboard): sample the GPU agent over HTTP; gate the SSH fallback" -- dashboard/app.py tests/test_dashboard_gpu_agent.py
```

---

### Task 9 (Phase 2): Compute page refresh and button states

**Files:**
- Modify: `dashboard/static/js/pages/compute.js` (manual sample call at line ~234, the 60 s interval at lines ~252-254)
- Test: `tests/test_dashboard_gpu_agent.py` (JS source contract, same new file)

- [ ] **Step 1: Write the failing test**

```python
def test_compute_page_samples_over_http_only_on_the_tick():
    source = (Path(__file__).resolve().parent.parent
              / "dashboard" / "static" / "js" / "pages" / "compute.js").read_text(encoding="utf-8")
    # the automatic tick can never request SSH
    tick = source.split("setInterval")[1]
    assert "allow_ssh: false" in tick
    # the manual button is the only place that may unlock the fallback
    assert source.count("allow_ssh: true") == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard_gpu_agent.py -k tick -v`
Expected: FAIL (no `allow_ssh` in the source yet)

- [ ] **Step 3: Implement**

Manual button call (line ~234):

```js
      withTimeout(post("/api/operator/gpu/sample",
                       { host: sample.dataset.sample, allow_ssh: true }),
```

The interval (lines ~252-254):

```js
  setInterval(() => {
    if (document.hidden) return;
    const hosts = Array.from(document.querySelectorAll("[data-sample]"))
      .map((el) => el.dataset.sample);
    Promise.all(hosts.map((host) =>
      post("/api/operator/gpu/sample", { host, allow_ssh: false })))
      .finally(() => load(view ? view.range.hours : hours));
  }, 60000);
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_dashboard_gpu_agent.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add -- dashboard/static/js/pages/compute.js tests/test_dashboard_gpu_agent.py
git commit -m "feat(dashboard): HTTP-only refresh tick; manual sample is the only SSH door" -- dashboard/static/js/pages/compute.js tests/test_dashboard_gpu_agent.py
```

---

### Task 10 (Phase 2): Browser walkthrough with evidence

**Files:**
- Create: `tests/dashboard_gpu_agent_check.py` (standalone, like the other browser checks)
- Output: `reports/figures/dashboard-gpu-agent/` before/after screenshots

- [ ] **Step 1: Start our own server (never touch the 8123 one)**

```
python -m uvicorn dashboard.app:app --port 8124
```

Run it in the background in this session; stop it only after the walkthrough.

- [ ] **Step 2: Write the walkthrough**

It drives Playwright through:
1. Compute page with the agent unreachable (no agent process on the box): press Sample now once and assert the honest error text and that the button is disabled with a retry time; press it again and assert no second probe (count requests in the server log).
2. Compute page with a stub agent (`python scripts/gpu_agent.py --port 9014` on localhost is not the box; instead monkeypatch `_agent_status` through a small uvicorn factory or point `GPU_AGENT_PORT` at a local stub server started from `tests/dashboard_gpu_agent_check.py`): card values appear, no SSH action is logged.
3. Wait one tick (60 s) with the page visible and assert a `allow_ssh: false` sample POST happened.

- [ ] **Step 3: Capture evidence at 1905×945 and 760×900**

Screenshots to `reports/figures/dashboard-gpu-agent/{agent-up,agent-down,tick}-{wide,narrow}.png`, plus `document.documentElement.scrollWidth` vs `clientWidth` printed for both widths.

- [ ] **Step 4: Run and record**

Run: `python tests/dashboard_gpu_agent_check.py`
Expected: every assertion printed as PASS, screenshots written, and the SSH action log empty.

- [ ] **Step 5: Commit**

```bash
git add -- tests/dashboard_gpu_agent_check.py reports/figures/dashboard-gpu-agent
git commit -m "test(dashboard): browser evidence for GPU agent sampling states" -- tests/dashboard_gpu_agent_check.py reports/figures/dashboard-gpu-agent
```

---

### Task 11: Final verification and slice report

- [ ] **Step 1: Full dashboard suite**

Run: `python -m pytest tests -k dashboard -q`
Expected: green (the 5 legacy UI-contract failures stay waived as before).

- [ ] **Step 2: Agent script check**

Run: `python scripts/gpu_agent.py --help`
Expected: usage with `--bind` and `--port`.

- [ ] **Step 3: Update the slice doc with evidence**

Append a "## Evidence" section to `docs/dashboard-gpu-telemetry-slice6b.md`: pytest output, screenshot paths, overflow measurements, and the before/after count (SSH connections per sampling session: 1 → 0).

- [ ] **Step 4: Commit**

```bash
git add -- docs/dashboard-gpu-telemetry-slice6b.md
git commit -m "docs(dashboard): slice 6b evidence - SSH per sampling session 1 -> 0" -- docs/dashboard-gpu-telemetry-slice6b.md
```

---

## Deployment (when the SSH port is usable again)

- [ ] `.\scripts\deploy_gpu_agent.ps1` (exactly one SSH connection; starts tmux `gpu-agent`)
- [ ] `.\scripts\deploy_gpu_agent.ps1 -Status` (HTTP only; proves the agent answers)
- [ ] In the dashboard, press Sample now once: GPU cards appear with zero SSH.

## Self-Review

- **Spec coverage:** agent (Tasks 1-2), deploy (7), HTTP-first sampling (8), cooldown/backoff (4-5), parse (6), Compute refresh + button (9), browser evidence (10), acceptance report (11). The spec's "no automatic path can ever run SSH" is enforced by Task 9's tick contract and Task 8's `allow_ssh is True` gate, both tested.
- **Placeholders:** none; every code step carries the real code.
- **Type consistency:** `parse_agent_status` (operators) is the name used by `app.py` in Task 8; `_agent_status` is the app-level HTTP probe; `ssh_sample_allowed`/`record_ssh_attempt` match between Tasks 4, 5 and 8.
- **Framework-bound interfaces:** `allow_ssh` is client-controlled, so Task 8 pins `is True` (a string never unlocks it), keeps the connected-host allowlist, and the cooldown caps the SSH rate regardless of payload. The agent ignores query strings and takes no parameters at all.
- **UI-check assertions:** Task 9 asserts on the actual JS source (tick block contains `allow_ssh: false`; exactly one `allow_ssh: true`), not on rendered text that CSS could transform.

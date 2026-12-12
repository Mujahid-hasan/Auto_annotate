#!/usr/bin/env python3
"""Managed GPU-service lifecycle around one pipeline run.

The GPU services the pipeline talks to (SAM3 :8091, detector :8092, VLM :9013
on 192.168.55.23) are started before a run and stopped after it, with the GPUs
verified released afterwards. Everything the lifecycle reads is either HTTP
(the read-only GPU agent on :9014, the services' own readiness routes) or one
batched SSH command per phase - never one SSH connection per service.

Rules this module enforces:

* GPUs 1-3 are ours; 0, 4 and 5 are never touched. A start proceeds only when
  GPUs 1-3 are free on :9014/status (``gpu_guard``). A few hundred MiB of
  leftover process memory is idle; thousands means busy.
* Services already answering before the run are reused and never stopped.
  Only what this run started is stopped, in a ``finally`` path, and the
  release is then verified over :9014.
* A failed start rolls back: whatever was started is stopped again and the
  failure is recorded.
* SSH is rate-limited on the GPU box, so one start command and one stop
  command are sent as single ``ssh ... bash -s`` scripts (CR stripped).

``run_managed`` writes ``lifecycle.json`` next to the run's other outputs.
Schema (``SCHEMA_VERSION``)::

    {"schema": 1, "generated_at": "<ISO-8601 UTC>", "managed": true,
     "out_dir": "<run directory>",
     "gpu": {"agent": "<:9014/status>", "ours": [1, 2, 3],
             "idle_max_mib": 1024,
             "before": <gpu state> | null, "after": <gpu state> | null},
     "services": [{"name": "sam3", "label": "SAM3",
                   "start": "started" | "reused" | "skipped",
                   "ready_s": <number> | null,
                   "stop": "stopped" | "skipped" | "failed" | null,
                   "stop_s": <number> | null}, ...],
     "ssh_connections": <int>,
     "timings": {"guard_s", "start_s", "pipeline_s", "stop_s",
                 "release_s", "total_s": <number>, ...},
     "pipeline": {"status": "ok" | "failed" | "not_run",
                  "exit_code": <int> | null, "error": <string> | null},
     "release": {"verified": true | false | null, "detail": <string> | null,
                 "checked_at": <string> | null, "expected_busy": [...]},
     "sam3_generation": null | {"focus", "version", "opened", "open_status",
                                "n_images", "current", "names", "image_name",
                                "holds_image"},
     "rollback": <bool>,
     "error": null | {"kind": <string>, "message": <string>}}

A gpu state is ``{"checked_at", "hostname", "gpus": [{"index", "name",
"used_mib", "total_mib"}], "free", "busy": [...], "missing": [...],
"detail"}`` - ``detail`` is the short line for GPUs 1-3 only.

Exit codes of a managed CLI: 0 the pipeline succeeded and the GPUs were
released; the pipeline's own 1/2 otherwise; 3 the GPU guard refused; 4 a
service failed to start; 5 the pipeline succeeded but the release was not
verified.
"""
from __future__ import annotations

import http.client
import json
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# --- Fixed facts about the GPU box ------------------------------------------

# The read-only agent (scripts/gpu_agent.py): GPU memory over HTTP, no SSH.
GPU_AGENT_URL = "http://192.168.55.23:9014/status"
SSH_HOST = "muja@192.168.55.23"

# GPUs 0 and 5 belong to another account, GPU 4 is not ours either.
OUR_GPUS = (1, 2, 3)
# Idle driver allocation is a few MiB and a leftover process can hold a few
# hundred; a loaded model holds thousands. One GiB cleanly separates them.
IDLE_MAX_MIB = 1024

# The SAM3 identity and generation the experiment's client works under
# (experiment/services/sam3.py DEFAULT_ANNOTATOR is the same name).
SAM3_ANNOTATOR = "autoannot-experiment"
SAM3_GENERATION = {"focus": "bobcat", "version": "ours_v1"}

# In start order. ``base`` + ``probe`` is the readiness route; ``headers`` is
# the identity SAM3 requires. The start command runs inside one batched SSH
# script, backgrounded with its output in ``log`` so a foreground server can
# never hang the connection; readiness is watched over HTTP.
SERVICES = (
    {"name": "sam3", "label": "SAM3",
     "base": "http://192.168.55.23:8091", "probe": "/api/models",
     "headers": {"X-Annotator": SAM3_ANNOTATOR},
     "start_cmd": "cd ~/sam3-ours && CUDA_VISIBLE_DEVICES=1,2,3 ./start.sh",
     "stop_cmd": "~/sam3-ours/stop.sh",
     "log": "/tmp/autoannot_sam3_start.log"},
    {"name": "detector", "label": "Detector",
     "base": "http://192.168.55.23:8092", "probe": "/health",
     "headers": {},
     "start_cmd": "~/detector-ours/start.sh",
     "stop_cmd": "~/detector-ours/stop.sh",
     "log": "/tmp/autoannot_detector_start.log"},
    {"name": "vlm", "label": "VLM",
     "base": "http://192.168.55.23:9013", "probe": "/v1/models",
     "headers": {},
     # Invoked directly from the SSH shell - never inside the tmux window it
     # creates, or the launch would kill its own session.
     "start_cmd": "GPUS=2,3 PORT=9013 MAXLEN=65536 "
                  "bash ~/auto-annotate/launch_vl_only.sh",
     "stop_cmd": "tmux kill-window -t auto-annotate:verification",
     "log": "/tmp/autoannot_vlm_start.log"},
)

SCHEMA_VERSION = 1
START_ACTIONS = ("started", "reused", "skipped")
STOP_ACTIONS = ("stopped", "skipped", "failed")
PIPELINE_STATUSES = ("ok", "failed", "not_run")


# --- Errors -----------------------------------------------------------------

class LifecycleError(RuntimeError):
    """A managed-run step failed; ``kind`` and ``exit_code`` are reported."""

    kind = "lifecycle"
    exit_code = 4

    def __init__(self, message: str, *, kind: str | None = None):
        super().__init__(message)
        if kind is not None:
            self.kind = kind


class GpuBusy(LifecycleError):
    """GPUs 1-3 are not free; nothing was started."""

    kind = "gpu_busy"
    exit_code = 3


class GpuUnreadable(LifecycleError):
    """The :9014 agent did not answer with a usable GPU state."""

    kind = "gpu_unreadable"
    exit_code = 3


class StartFailed(LifecycleError):
    """The start SSH command failed."""

    kind = "start_failed"
    exit_code = 4


class ServiceStartTimeout(LifecycleError):
    """A started service never answered its readiness route."""

    kind = "start_timeout"
    exit_code = 4


class GenerationOpenFailed(LifecycleError):
    """SAM3 refused the open-generation call or the frames listing."""

    kind = "generation_open_failed"
    exit_code = 4


class StopFailed(LifecycleError):
    """The stop SSH command failed (the release check still runs)."""

    kind = "stop_failed"
    exit_code = 5


# --- Configuration ----------------------------------------------------------

@dataclass
class LifecycleConfig:
    """Every external fact the lifecycle uses, overridable for tests/CLI."""

    gpu_agent_url: str = GPU_AGENT_URL
    ssh_host: str = SSH_HOST
    our_gpus: tuple[int, ...] = OUR_GPUS
    idle_max_mib: int = IDLE_MAX_MIB
    annotator: str = SAM3_ANNOTATOR
    generation: dict = field(default_factory=lambda: dict(SAM3_GENERATION))
    services: tuple[dict, ...] = SERVICES
    # Per-service readiness budget: SAM3 loads its model, the VLM loads 30B
    # weights. Bounded, never "wait forever".
    service_timeouts: dict = field(default_factory=lambda: {
        "sam3": 240.0, "detector": 240.0, "vlm": 900.0})
    default_timeout_s: float = 240.0
    readiness_interval_s: float = 5.0
    release_timeout_s: float = 180.0
    release_interval_s: float = 5.0
    ssh_timeout_s: float = 120.0
    http_timeout_s: float = 5.0

    def service(self, name: str) -> dict:
        for service in self.services:
            if service["name"] == name:
                return service
        raise LifecycleError(f"unknown service {name!r}")  # pragma: no cover

    def timeout_for(self, name: str) -> float:
        return float(self.service_timeouts.get(name, self.default_timeout_s))


# --- HTTP (the only network seam; tests replace these functions) ------------

def http_request(url: str, headers: dict | None = None,
                 data: bytes | None = None, timeout: float = 10.0
                 ) -> tuple[int, str]:
    """One HTTP call -> (status, body text). An error status is still a reply.

    Connection failures raise (URLError/OSError); the callers decide whether
    that means "down" or "fatal".
    """
    request = urllib.request.Request(
        url, data=data, headers=dict(headers or {}),
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", None)
                         or response.getcode())
            return status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        exc.close()
        return int(exc.code), body


def http_post_json(url: str, headers: dict | None, data: bytes,
                   timeout: float = 30.0) -> tuple[int, str]:
    merged = {"Content-Type": "application/json", **dict(headers or {})}
    return http_request(url, headers=merged, data=data, timeout=timeout)


# --- Small helpers ----------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _short(value: object, limit: int = 300) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _json(text: str):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _mib(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "?"
    return f"{int(value):,} MiB"


# --- GPU state and the guard ------------------------------------------------

def read_gpu_state(config: LifecycleConfig, http_get=None) -> dict:
    """Read :9014/status into the recorded state, or raise GpuUnreadable.

    The agent is read-only and unauthenticated; only GPUs 1-3 are judged.
    A GPU the agent does not report is not "free" - it is unproven, so the
    guard fails closed.
    """
    get = http_get or http_request
    try:
        status, text = get(config.gpu_agent_url, None,
                           timeout=config.http_timeout_s)
    except (urllib.error.URLError, TimeoutError, OSError,
            http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        raise GpuUnreadable(
            f"the GPU agent {config.gpu_agent_url} did not answer: "
            f"{_short(reason)}") from exc
    if status != 200:
        raise GpuUnreadable(
            f"the GPU agent {config.gpu_agent_url} answered HTTP {status}: "
            f"{_short(text)}")
    payload = _json(text)
    if not isinstance(payload, dict):
        raise GpuUnreadable(
            f"the GPU agent {config.gpu_agent_url} returned no JSON object")
    gpus = []
    for row in payload.get("gpus") or []:
        if not isinstance(row, dict) or not isinstance(row.get("index"), int):
            continue
        used = row.get("used_mib", row.get("mib"))
        gpus.append({
            "index": row["index"],
            "name": row.get("name"),
            "used_mib": used if isinstance(used, int) else None,
            "total_mib": (row.get("total_mib")
                          if isinstance(row.get("total_mib"), int) else None),
        })
    state = {"checked_at": payload.get("ts"),
             "hostname": payload.get("hostname"), "gpus": gpus}
    _judge(state, config)
    return state


def _judge(state: dict, config: LifecycleConfig) -> None:
    by_index = {card["index"]: card for card in state["gpus"]}
    busy, missing, free = [], [], []
    for index in config.our_gpus:
        card = by_index.get(index)
        if card is None or card.get("used_mib") is None:
            missing.append(index)
        elif card["used_mib"] > config.idle_max_mib:
            busy.append(index)
        else:
            free.append(index)
    state["busy"] = busy
    state["missing"] = missing
    state["free_gpus"] = free
    state["free"] = not busy and not missing
    parts = []
    for index in config.our_gpus:
        card = by_index.get(index)
        parts.append(f"GPU {index}: "
                     + ("not reported" if card is None
                        else _mib(card.get("used_mib"))))
    state["detail"] = " · ".join(parts)


def gpu_guard(state: dict, config: LifecycleConfig | None = None) -> dict:
    """Proceed only when GPUs 1-3 are free; raise GpuBusy naming what is used."""
    config = config or LifecycleConfig()
    if state.get("free"):
        return state
    parts = []
    by_index = {card["index"]: card for card in state.get("gpus") or []}
    for index in state.get("busy") or []:
        parts.append(f"GPU {index} uses {_mib(by_index[index].get('used_mib'))}")
    for index in state.get("missing") or []:
        parts.append(f"GPU {index} is not reported by the agent")
    raise GpuBusy(
        f"GPUs {', '.join(str(index) for index in config.our_gpus)} are not "
        f"free (idle ceiling {config.idle_max_mib} MiB): "
        + "; ".join(parts)
        + ". Stop the GPU services (SAM3 :8091, detector :8092, VLM :9013) "
          "or other workloads on the GPU box first.")


# --- Service probes --------------------------------------------------------

def probe_service(service: dict, http_get=None, timeout: float = 5.0) -> dict:
    """One readiness GET; an entry, never an exception."""
    get = http_get or http_request
    url = str(service["base"]).rstrip("/") + str(service["probe"])
    entry = {"name": service["name"], "label": service["label"],
             "url": str(service["base"]).rstrip("/"), "probe_url": url,
             "state": "down", "latency_ms": None, "error": None}
    started = time.perf_counter()
    try:
        status, _body = get(url, service.get("headers") or {},
                            timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError,
            http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        entry["error"] = (_short(reason, 200)
                          or type(exc).__name__)
        return entry
    entry["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
    if status >= 400:
        entry["error"] = f"HTTP {status}"
        return entry
    entry["state"] = "up"
    return entry


def probe_services(config: LifecycleConfig, http_get=None) -> list[dict]:
    return [probe_service(service, http_get, config.http_timeout_s)
            for service in config.services]


def wait_ready(services: list[dict], config: LifecycleConfig, http_get=None, *,
               clock=time.monotonic, sleep=time.sleep, log=None) -> dict:
    """Poll each started service's readiness route until all answer.

    Returns ``{name: ready_s}``. Each service has its own bounded budget
    (``config.service_timeouts``); the first one that expires raises
    ServiceStartTimeout naming the service, its last error and its log.
    """
    if not services:
        return {}
    started = clock()
    deadlines = {service["name"]: started + config.timeout_for(service["name"])
                 for service in services}
    pending = {service["name"]: service for service in services}
    last_error: dict[str, str] = {}
    ready: dict[str, float] = {}
    if log:
        log("waiting for " + ", ".join(service["label"]
                                      for service in services) + " ...")
    while pending:
        for name in list(pending):
            entry = probe_service(pending[name], http_get,
                                  config.http_timeout_s)
            if entry["state"] == "up":
                ready[name] = round(clock() - started, 1)
                if log:
                    log(f"{entry['label']} is ready ({ready[name]:g} s)")
                del pending[name]
            else:
                last_error[name] = entry["error"] or "no answer"
                if clock() >= deadlines[name]:
                    service = pending[name]
                    raise ServiceStartTimeout(
                        f"{service['label']} did not become ready within "
                        f"{config.timeout_for(name):g} s "
                        f"({last_error[name]}); see {service['log']} on the "
                        f"GPU box")
        if pending:
            sleep(config.readiness_interval_s)
    return ready


# --- SSH: one batched script per phase --------------------------------------

def _quote(command: str) -> str:
    """One shell-safe single-quoted argument (the command keeps its text)."""
    return "'" + command.replace("'", "'\\''") + "'"


def start_script(config: LifecycleConfig, services: list[dict]) -> str:
    """The remote script that launches services, in the given order.

    Each launcher runs in the background under ``nohup`` with its output in
    its log file, so a foreground server can never hold the SSH channel open;
    readiness is the HTTP wait, not the launcher's exit.
    """
    lines = ["set -u", "cd \"$HOME\" || true"]
    for service in services:
        lines.append(
            f"nohup bash -c {_quote(service['start_cmd'])} "
            f"> {service['log']} 2>&1 &")
        lines.append(f"echo 'STARTED {service['name']} pid='$!")
        lines.append("sleep 1")
    lines.append("echo START_ISSUED")
    return "\n".join(lines) + "\n"


def stop_script(config: LifecycleConfig, services: list[dict]) -> str:
    """The remote script that stops only the services this run started."""
    lines = ["set -u"]
    for service in services:
        lines.append(f"{service['stop_cmd']} 2>/dev/null || true")
        lines.append(f"echo 'STOPPED {service['name']}'")
        lines.append("sleep 1")
    lines.append("echo STOP_ISSUED")
    return "\n".join(lines) + "\n"


def ssh_bash(script: str, config: LifecycleConfig | None = None,
             runner=None) -> subprocess.CompletedProcess:
    """One SSH connection: the script on stdin, ``bash -s`` on the far side.

    CR is stripped before sending (a Windows here-string carries CRLF, which
    bash would read as part of every command word). ``runner`` is the test
    seam; the real one is ``subprocess.run``.
    """
    config = config or LifecycleConfig()
    argv = ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
            config.ssh_host, "bash -s"]
    proc = (runner or subprocess.run)(
        argv, input=script.replace("\r", "").encode("utf-8"),
        capture_output=True, timeout=config.ssh_timeout_s)
    return subprocess.CompletedProcess(
        argv, proc.returncode,
        (proc.stdout or b"").decode("utf-8", "replace")
        if isinstance(proc.stdout, bytes) else (proc.stdout or ""),
        (proc.stderr or b"").decode("utf-8", "replace")
        if isinstance(proc.stderr, bytes) else (proc.stderr or ""))


def _start_services(services: list[dict], config: LifecycleConfig, ssh) -> dict:
    script = start_script(config, services)
    proc = ssh(script)
    outcome = {"returncode": getattr(proc, "returncode", None),
               "stdout": _short(getattr(proc, "stdout", "") or "", 2000),
               "stderr": _short(getattr(proc, "stderr", "") or "", 2000)}
    if outcome["returncode"] != 0:
        raise StartFailed(
            f"the start command over SSH exited {outcome['returncode']}: "
            f"{outcome['stderr'] or outcome['stdout'] or 'no output'}")
    return outcome


def _stop_services(services: list[dict], config: LifecycleConfig, ssh) -> dict:
    script = stop_script(config, services)
    proc = ssh(script)
    outcome = {"returncode": getattr(proc, "returncode", None),
               "stdout": _short(getattr(proc, "stdout", "") or "", 2000),
               "stderr": _short(getattr(proc, "stderr", "") or "", 2000)}
    if outcome["returncode"] != 0:
        raise StopFailed(
            f"the stop command over SSH exited {outcome['returncode']}: "
            f"{outcome['stderr'] or outcome['stdout'] or 'no output'}")
    return outcome


# --- SAM3 generation --------------------------------------------------------

def open_sam3_generation(config: LifecycleConfig, http_get=None,
                         http_post=None, image_name: str | None = None) -> dict:
    """Open the experiment's generation for this annotator and read frames.

    The generation is per ``X-Annotator`` identity, so it is opened for the
    same name the pipeline's SAM3 client sends. ``GET /api/frames`` is the
    confirmation; ``holds_image`` says whether the run's frame is one of the
    generation's frames (find_all can only address a frame it holds).
    """
    get = http_get or http_request
    post = http_post or http_post_json
    service = next(item for item in config.services
                   if item["name"] == "sam3")
    base = str(service["base"]).rstrip("/")
    headers = dict(service.get("headers") or {})
    body = json.dumps(config.generation).encode("utf-8")
    status, text = post(base + "/api/open", headers, data=body, timeout=30.0)
    if status >= 400:
        raise GenerationOpenFailed(
            f"SAM3 /api/open answered HTTP {status}: {_short(text)}")
    status, frames_text = get(base + "/api/frames", headers, timeout=15.0)
    if status >= 400:
        raise GenerationOpenFailed(
            f"SAM3 /api/frames answered HTTP {status}: {_short(frames_text)}")
    frames = _json(frames_text)
    if not isinstance(frames, dict):
        raise GenerationOpenFailed("SAM3 /api/frames returned no JSON object")
    rows = [row for row in frames.get("rows") or [] if isinstance(row, dict)]
    names = [str(row.get("name")) for row in rows if row.get("name")]
    return {
        "focus": config.generation.get("focus"),
        "version": config.generation.get("version"),
        "opened": True,
        "open_status": status,
        "n_images": (frames.get("n_images")
                     if isinstance(frames.get("n_images"), int) else None),
        "current": frames.get("current"),
        "names": names[:50],
        "image_name": image_name,
        "holds_image": (image_name in names) if image_name else None,
    }


# --- Release verification ---------------------------------------------------

def verify_release(config: LifecycleConfig, http_get=None, *,
                   clock=time.monotonic, sleep=time.sleep) -> dict:
    """Poll :9014 until GPUs 1-3 are free again, bounded by a timeout."""
    deadline = clock() + config.release_timeout_s
    state = read_gpu_state(config, http_get)
    while not state["free"] and clock() < deadline:
        sleep(config.release_interval_s)
        state = read_gpu_state(config, http_get)
    return {"verified": bool(state["free"]),
            "detail": state["detail"],
            "checked_at": state.get("checked_at"),
            "expected_busy": []}


# --- The record -------------------------------------------------------------

LIFECYCLE_FIELDS = (
    "schema", "generated_at", "managed", "out_dir", "gpu", "services",
    "ssh_connections", "timings", "pipeline", "release", "sam3_generation",
    "rollback", "error")


def _object(where: str, value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    return value


def _number_or_none(where: str, value: object) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number or null, got {value!r}")


def validate_lifecycle(payload: dict) -> dict:
    """Validate one lifecycle.json payload against the documented contract."""
    _object("lifecycle.json", payload)
    for name in LIFECYCLE_FIELDS:
        if name not in payload:
            raise ValueError(
                f"lifecycle.json: missing required field {name!r}")
    if (isinstance(payload["schema"], bool)
            or not isinstance(payload["schema"], int)
            or payload["schema"] < 1):
        raise ValueError("lifecycle.json.schema: expected an integer >= 1")
    if not isinstance(payload["generated_at"], str):
        raise ValueError("lifecycle.json.generated_at: expected a string")
    if payload["managed"] is not True:
        raise ValueError("lifecycle.json.managed: expected true")
    if not isinstance(payload["out_dir"], str):
        raise ValueError("lifecycle.json.out_dir: expected a string")

    gpu = _object("lifecycle.json.gpu", payload["gpu"])
    for name in ("agent", "ours", "idle_max_mib", "before", "after"):
        if name not in gpu:
            raise ValueError(f"lifecycle.json.gpu: missing {name!r}")
    for name in ("before", "after"):
        state = gpu[name]
        if state is None:
            continue
        _object(f"lifecycle.json.gpu.{name}", state)
        for card in state.get("gpus") or []:
            _object(f"lifecycle.json.gpu.{name}.gpus[]", card)
        if not isinstance(state.get("detail", ""), str):
            raise ValueError(
                f"lifecycle.json.gpu.{name}.detail: expected a string")

    for index, entry in enumerate(payload["services"]):
        entry = _object(f"lifecycle.json.services[{index}]", entry)
        for name in ("name", "label", "start", "ready_s", "stop", "stop_s"):
            if name not in entry:
                raise ValueError(
                    f"lifecycle.json.services[{index}]: missing {name!r}")
        if entry["start"] not in START_ACTIONS:
            raise ValueError(
                f"lifecycle.json.services[{index}].start: expected one of "
                f"{', '.join(START_ACTIONS)}, got {entry['start']!r}")
        if entry["stop"] is not None and entry["stop"] not in STOP_ACTIONS:
            raise ValueError(
                f"lifecycle.json.services[{index}].stop: expected one of "
                f"{', '.join(STOP_ACTIONS)} or null, got {entry['stop']!r}")
        _number_or_none(f"lifecycle.json.services[{index}].ready_s",
                        entry["ready_s"])
        _number_or_none(f"lifecycle.json.services[{index}].stop_s",
                        entry["stop_s"])

    if (isinstance(payload["ssh_connections"], bool)
            or not isinstance(payload["ssh_connections"], int)
            or payload["ssh_connections"] < 0):
        raise ValueError(
            "lifecycle.json.ssh_connections: expected an integer >= 0")
    timings = _object("lifecycle.json.timings", payload["timings"])
    for name, value in timings.items():
        _number_or_none(f"lifecycle.json.timings.{name}", value)

    pipeline = _object("lifecycle.json.pipeline", payload["pipeline"])
    if pipeline.get("status") not in PIPELINE_STATUSES:
        raise ValueError(
            "lifecycle.json.pipeline.status: expected one of "
            f"{', '.join(PIPELINE_STATUSES)}, got {pipeline.get('status')!r}")
    _number_or_none("lifecycle.json.pipeline.exit_code",
                    pipeline.get("exit_code"))
    if pipeline.get("error") is not None and not isinstance(
            pipeline.get("error"), str):
        raise ValueError("lifecycle.json.pipeline.error: expected a string")

    release = _object("lifecycle.json.release", payload["release"])
    if release.get("verified") not in (True, False, None):
        raise ValueError(
            "lifecycle.json.release.verified: expected true, false or null")
    if release.get("detail") is not None and not isinstance(
            release.get("detail"), str):
        raise ValueError("lifecycle.json.release.detail: expected a string")

    generation = payload["sam3_generation"]
    if generation is not None:
        _object("lifecycle.json.sam3_generation", generation)

    if not isinstance(payload["rollback"], bool):
        raise ValueError("lifecycle.json.rollback: expected a boolean")
    error = payload["error"]
    if error is not None:
        error = _object("lifecycle.json.error", error)
        for name in ("kind", "message"):
            if not isinstance(error.get(name), str):
                raise ValueError(
                    f"lifecycle.json.error.{name}: expected a string")
    return payload


# --- The orchestrator -------------------------------------------------------

@dataclass
class ManagedResult:
    """What one managed run recorded and the exit code to return."""

    lifecycle_path: Path
    record: dict
    exit_code: int


def _blank_entries(config: LifecycleConfig) -> dict:
    return {service["name"]: {
        "name": service["name"], "label": service["label"],
        "start": "skipped", "ready_s": None,
        "stop": "skipped", "stop_s": None,
    } for service in config.services}


def _write_record(out_dir: Path, record: dict, log) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "lifecycle.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if log:
        log(f"lifecycle recorded: {path}")


def run_managed(pipeline, *, out_dir, config: LifecycleConfig | None = None,
                http_get=None, http_post=None, ssh=None,
                clock=time.monotonic, sleep=time.sleep, log=None,
                image_name: str | None = None) -> ManagedResult:
    """Guard, start, run the pipeline, stop in a finally, verify the release.

    ``pipeline`` is any callable returning an object with ``status`` and
    ``exit_code`` attributes (``run_single.SingleResult`` does). Every
    external effect is injectable: ``http_get``/``http_post`` (the HTTP
    probes), ``ssh`` (one batched script -> a CompletedProcess-like object),
    ``clock``/``sleep`` (the readiness and release waits).
    """
    config = config or LifecycleConfig()
    get = http_get or http_request
    post = http_post or http_post_json
    ssh = ssh or (lambda script: ssh_bash(script, config))
    log = log or (lambda message: print(message, flush=True))

    out_dir = Path(out_dir)
    out_existed = out_dir.exists()
    started_at = clock()
    entries = _blank_entries(config)
    record = {
        "schema": SCHEMA_VERSION,
        "generated_at": None,
        "managed": True,
        "out_dir": str(out_dir),
        "gpu": {"agent": config.gpu_agent_url,
                "ours": list(config.our_gpus),
                "idle_max_mib": config.idle_max_mib,
                "before": None, "after": None},
        "services": [],
        "ssh_connections": 0,
        "timings": {},
        "pipeline": {"status": "not_run", "exit_code": None, "error": None},
        "release": {"verified": None, "detail": None, "checked_at": None,
                    "expected_busy": []},
        "sam3_generation": None,
        "rollback": False,
        "error": None,
    }

    started_names: list[str] = []
    reused_names: list[str] = []
    exit_code = 0

    try:
        # 1. GPU state, then what is already up. The strict guard applies
        #    whenever something must be started; a fully-up set is the
        #    reuse case and is left alone.
        guard_started = clock()
        before = read_gpu_state(config, get)
        record["gpu"]["before"] = before
        probes = probe_services(config, get)
        up = [entry["name"] for entry in probes if entry["state"] == "up"]
        down = [entry["name"] for entry in probes if entry["state"] != "up"]
        for name in up:
            entries[name]["start"] = "reused"
        reused_names = list(up)
        if down:
            gpu_guard(before, config)
        record["timings"]["guard_s"] = round(clock() - guard_started, 3)
        if log:
            log("services already up: "
                + (", ".join(entries[name]["label"] for name in up) or "none")
                + "; starting: "
                + (", ".join(entries[name]["label"] for name in down)
                   or "none"))

        # 2. Start what is down: one SSH connection, then an HTTP wait.
        if down:
            phase = clock()
            to_start = [service for service in config.services
                        if service["name"] in down]
            for service in to_start:
                entries[service["name"]]["start"] = "started"
            started_names = [service["name"] for service in to_start]
            record["ssh_connections"] += 1
            _start_services(to_start, config, ssh)
            ready = wait_ready(to_start, config, get, clock=clock,
                               sleep=sleep, log=log)
            for name, seconds in ready.items():
                entries[name]["ready_s"] = seconds
            record["timings"]["start_s"] = round(clock() - phase, 3)

        # 3. The generation is per annotator identity: open it for the same
        #    name the pipeline's SAM3 client uses, and confirm the frames.
        sam3 = entries.get("sam3")
        if sam3 is not None and sam3["start"] in ("started", "reused"):
            record["sam3_generation"] = open_sam3_generation(
                config, get, post, image_name=image_name)
            if log:
                generation = record["sam3_generation"]
                log(f"SAM3 generation {generation['focus']}/"
                    f"{generation['version']} open "
                    f"({generation['n_images']} frames)"
                    + ("" if generation["holds_image"] is None else
                       ("; the run's frame is held" if generation["holds_image"]
                        else "; the run's frame is NOT in the generation")))

        # 4. The pipeline itself.
        phase = clock()
        try:
            result = pipeline()
        except Exception as exc:  # noqa: BLE001 - recorded, then rolled back
            record["pipeline"] = {
                "status": "failed", "exit_code": 2,
                "error": f"{type(exc).__name__}: {exc}"}
            exit_code = 2
            if log:
                log(f"run_single: managed: the pipeline raised: {exc}")
        else:
            status = getattr(result, "status", "ok")
            code = getattr(result, "exit_code", 0)
            code = code if isinstance(code, int) else 0
            error = getattr(result, "error", None)
            record["pipeline"] = {
                "status": status if status in PIPELINE_STATUSES else "failed",
                "exit_code": code,
                "error": None if not error else _short(json.dumps(error))}
            exit_code = code
        record["timings"]["pipeline_s"] = round(clock() - phase, 3)

    except GpuBusy as exc:
        record["error"] = {"kind": exc.kind, "message": str(exc)}
        exit_code = exc.exit_code
        log(f"run_single: managed: {exc}")
    except LifecycleError as exc:
        record["error"] = {"kind": exc.kind, "message": str(exc)}
        exit_code = exc.exit_code
        record["rollback"] = bool(started_names)
        log(f"run_single: managed: {exc}")
    finally:
        # 5. Stop only what this run started, then verify the release.
        if started_names:
            stop_order = [service for service in reversed(config.services)
                          if service["name"] in started_names]
            phase = clock()
            record["ssh_connections"] += 1
            try:
                _stop_services(stop_order, config, ssh)
                for name in started_names:
                    entries[name]["stop"] = "stopped"
            except StopFailed as exc:
                for name in started_names:
                    entries[name]["stop"] = "failed"
                record["stop_error"] = str(exc)
                log(f"run_single: managed: {exc}")
            except Exception as exc:  # noqa: BLE001 - the record must still be written
                for name in started_names:
                    entries[name]["stop"] = "failed"
                record["stop_error"] = f"{type(exc).__name__}: {exc}"
                log(f"run_single: managed: the stop failed: {exc}")
            stop_seconds = round(clock() - phase, 3)
            record["timings"]["stop_s"] = stop_seconds
            for name in started_names:
                if entries[name]["stop"] == "stopped":
                    entries[name]["stop_s"] = stop_seconds

            phase = clock()
            try:
                release = verify_release(config, get, clock=clock, sleep=sleep)
            except Exception as exc:  # noqa: BLE001 - the record must still be written
                release = {"verified": False,
                           "detail": f"{type(exc).__name__}: {exc}",
                           "checked_at": None, "expected_busy": []}
            release["expected_busy"] = list(reused_names)
            record["release"] = release
            record["timings"]["release_s"] = round(clock() - phase, 3)
            if release["verified"]:
                log(f"GPUs released: {release['detail']}")
            else:
                log(f"run_single: managed: GPU release NOT verified: "
                    f"{release['detail']}")
                if not reused_names and exit_code == 0:
                    exit_code = 5
        else:
            for name in reused_names:
                entries[name]["stop"] = "skipped"
            record["release"] = {
                "verified": None,
                "detail": "nothing was started, so nothing was stopped",
                "checked_at": None, "expected_busy": list(reused_names)}

        # 6. The final GPU state and the record itself, always written.
        try:
            record["gpu"]["after"] = read_gpu_state(config, get)
        except Exception as exc:  # noqa: BLE001 - the record must still be written
            record["gpu"]["after_error"] = f"{type(exc).__name__}: {exc}"
        record["services"] = [entries[service["name"]]
                              for service in config.services]
        record["timings"]["total_s"] = round(clock() - started_at, 3)
        record["generated_at"] = _now_iso()
        validate_lifecycle(record)
        if out_existed and not (out_dir / "lifecycle.json").is_file():
            # Never drop a lifecycle file into someone else's existing run.
            log(f"lifecycle not written: {out_dir} existed before this run")
        else:
            _write_record(out_dir, record, log)

    return ManagedResult(out_dir / "lifecycle.json", record, exit_code)

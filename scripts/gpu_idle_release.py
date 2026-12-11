#!/usr/bin/env python3
"""GPU idle-release watchdog for the megabeast GPU box.

Releases the GPUs a service holds when the service has been idle for N
consecutive minutes, so a finished task never keeps a card allocated while
nobody is watching.

Ownership is decided only from ``/proc/<pid>/cwd`` and ``/proc/<pid>/cmdline``
against an allowlist of home directories (default ``/home/muja``): a process
of another account on the same box -- for example miraz's
``/home/miraz/ai-research`` on GPU 4 -- is never a candidate, whatever GPU it
sits on. The allowlist is the safety boundary; GPU index is used only to ask
"is this card busy", never "whose process is this".

A service is *active* in a window when either

* GPU utilisation is above zero on a GPU one of its processes is using, or
* its log file changed (size or mtime) since the previous check -- the cheap
  proxy for "an HTTP request arrived". With ``log_pattern`` set, only appended
  lines matching that regex count, so health-check polling cannot keep a
  service alive. This keeps a ~35 minute annotation run safe even between
  inferences, when the GPU is idle but requests still flow.

After ``idle_minutes`` of consecutive inactivity the service is stopped with
its configured action (its own stop script, or ``tmux kill-session``), and
ownership is re-verified from /proc immediately before acting.

Run on the box (python3 stdlib only)::

    python3 gpu_idle_release.py --config gpu_idle_release.json
    python3 gpu_idle_release.py --config gpu_idle_release.json --once --dry-run

The ``nvidia-smi`` compute query adds ``gpu_uuid`` to the pid/memory columns
because a pid cannot be mapped to its card otherwise; the parser still accepts
the plain ``pid, used_memory`` form.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

DEFAULT_ALLOW_ROOTS = ("/home/muja",)
DEFAULT_IDLE_MINUTES = 15.0
DEFAULT_INTERVAL_S = 60.0

COMPUTE_APPS_ARGS = [
    "nvidia-smi",
    "--query-compute-apps=pid,gpu_uuid,used_memory",
    "--format=csv,noheader",
]
GPU_UTIL_ARGS = [
    "nvidia-smi",
    "--query-gpu=index,uuid,utilization.gpu",
    "--format=csv,noheader,nounits",
]

DELETED_SUFFIX = " (deleted)"


# --------------------------------------------------------------------------
# Parsing and /proc helpers
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ComputeApp:
    """One row of nvidia-smi --query-compute-apps."""

    pid: int
    gpu_uuid: str = ""
    used_memory: str = ""


@dataclass(frozen=True)
class Gpu:
    """One row of nvidia-smi --query-gpu."""

    index: int
    uuid: str
    util_pct: int | None


@dataclass(frozen=True)
class ProcInfo:
    """What /proc/<pid> tells us. cwd is None when unreadable (other user)."""

    cwd: str | None = None
    cmdline: tuple[str, ...] = ()


def _int_or_none(text):
    try:
        return int(float(str(text).strip()))
    except (TypeError, ValueError):
        return None


def parse_compute_apps(stdout):
    """nvidia-smi compute-apps CSV -> ComputeApp list.

    Accepts both ``pid, used_memory`` and ``pid, gpu_uuid, used_memory``;
    header/noise lines without a numeric pid are skipped.
    """
    apps = []
    for line in (stdout or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2:
            continue
        pid = _int_or_none(parts[0])
        if pid is None or pid <= 0:
            continue
        if len(parts) >= 3:
            uuid = parts[1]
            if uuid.upper() in ("N/A", "[N/A]"):
                uuid = ""
            apps.append(ComputeApp(pid, uuid, ",".join(parts[2:])))
        else:
            apps.append(ComputeApp(pid, "", parts[1]))
    return apps


def parse_gpu_util(stdout):
    """nvidia-smi --query-gpu CSV -> {index: Gpu}. N/A stays None."""
    gpus = {}
    for line in (stdout or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 3:
            continue
        index = _int_or_none(parts[0])
        if index is None:
            continue
        gpus[index] = Gpu(index, parts[1], _int_or_none(parts[2]))
    return gpus


def read_proc(pid, proc_root="/proc"):
    """Read cwd and cmdline for one pid; None when the process is gone.

    Unreadable fields degrade to None/() -- that is expected for another
    user's processes, and such a process is simply not owned.
    """
    base = os.path.join(proc_root, str(pid))
    cwd = None
    try:
        cwd = os.readlink(os.path.join(base, "cwd"))
    except OSError:
        pass
    if cwd and cwd.endswith(DELETED_SUFFIX):
        cwd = cwd[: -len(DELETED_SUFFIX)]
    cmdline = ()
    try:
        with open(os.path.join(base, "cmdline"), "rb") as handle:
            raw = handle.read()
        cmdline = tuple(
            part.decode("utf-8", "replace") for part in raw.split(b"\0") if part
        )
    except OSError:
        pass
    if cwd is None and not cmdline:
        return None
    return ProcInfo(cwd, cmdline)


def under_any(path, roots):
    """Pure prefix test: /home/muja2 is NOT under /home/muja."""
    if not path:
        return False
    for root in roots:
        root = root.rstrip("/")
        if not root:
            continue
        if path == root or path.startswith(root + "/"):
            return True
    return False


def is_owned(info, roots):
    """True when cwd or a cmdline argument points into an allowlisted root."""
    if info is None:
        return False
    if under_any(info.cwd, roots):
        return True
    return any(under_any(arg, roots) for arg in info.cmdline)


def service_matches(info, service):
    """True when this process belongs to the service (identity, not ownership)."""
    if info is None:
        return False
    workdir = (service.workdir or "").rstrip("/")
    if workdir:
        if info.cwd and (info.cwd == workdir or info.cwd.startswith(workdir + "/")):
            return True
        if any(workdir in arg for arg in info.cmdline):
            return True
    return any(
        token and any(token in arg for arg in info.cmdline)
        for token in service.match
    )


def read_pid_file(path):
    """Pid file -> tuple of pids. Missing file is not an error."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return ()
    pids = []
    for token in text.replace(",", " ").split():
        try:
            pid = int(token)
        except ValueError:
            continue
        if pid > 0:
            pids.append(pid)
    return tuple(pids)


def log_stamp(path):
    """(size, mtime_ns) of a log file, or None when it does not exist."""
    if not path:
        return None
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return (stat.st_size, stat.st_mtime_ns)


# --------------------------------------------------------------------------
# Structured logging
# --------------------------------------------------------------------------

def _field(value):
    if isinstance(value, (list, tuple, set)):
        value = ",".join(str(item) for item in value)
    text = str(value)
    if not text or any(char in text for char in ' \t"='):
        return json.dumps(text)
    return text


class Logger:
    """logfmt lines: ``<iso timestamp> level=INFO event=... key=value``."""

    def __init__(self, sink=None, verbose=False):
        self.lines = []
        self.sink = sink
        self.verbose = verbose

    def __call__(self, event, level="INFO", **fields):
        if level == "DEBUG" and not self.verbose:
            return
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        parts = [stamp, f"level={level}", f"event={event}"]
        for key in sorted(fields):
            if fields[key] is None:
                continue
            parts.append(f"{key}={_field(fields[key])}")
        line = " ".join(parts)
        self.lines.append(line)
        if self.sink is not None:
            self.sink(line)


# --------------------------------------------------------------------------
# Service configuration
# --------------------------------------------------------------------------

@dataclass
class Service:
    """One supervised service. Only the fields an operator configured."""

    name: str
    stop: dict
    workdir: str | None = None
    match: tuple[str, ...] = ()
    pid_file: str | None = None
    pid_command: tuple[str, ...] = ()
    log: str | None = None
    log_pattern: str | None = None
    port: int | None = None
    gpus: tuple[int, ...] = ()
    idle_minutes: float | None = None
    roots: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data, index=0):
        if not isinstance(data, dict):
            raise ValueError(f"service #{index} is not an object")
        name = data.get("name")
        if not name:
            raise ValueError(f"service #{index} has no name")
        stop = data.get("stop")
        if not isinstance(stop, dict):
            raise ValueError(f"service {name}: 'stop' is required")
        kind = stop.get("kind")
        if kind == "script":
            command = stop.get("command")
            if not command or isinstance(command, str):
                raise ValueError(
                    f"service {name}: script stop needs a 'command' argv list"
                )
        elif kind == "tmux":
            if not stop.get("session"):
                raise ValueError(f"service {name}: tmux stop needs a 'session'")
        else:
            raise ValueError(f"service {name}: unknown stop kind {kind!r}")
        workdir = data.get("workdir")
        match = tuple(data.get("match") or ())
        pid_file = data.get("pid_file")
        pid_command = tuple(data.get("pid_command") or ())
        if not workdir and not match and not pid_file and not pid_command:
            raise ValueError(
                f"service {name}: needs workdir, match, pid_file or pid_command "
                "to identify its processes"
            )
        log_pattern = data.get("log_pattern")
        if log_pattern is not None:
            if not isinstance(log_pattern, str) or not log_pattern:
                raise ValueError(
                    f"service {name}: log_pattern must be a non-empty string"
                )
            try:
                re.compile(log_pattern)
            except re.error as exc:
                raise ValueError(
                    f"service {name}: log_pattern {log_pattern!r} is not a "
                    f"valid regex: {exc}"
                ) from exc
        idle = data.get("idle_minutes")
        return cls(
            name=str(name),
            stop=stop,
            workdir=workdir,
            match=match,
            pid_file=pid_file,
            pid_command=pid_command,
            log=data.get("log"),
            log_pattern=log_pattern,
            port=_int_or_none(data.get("port")),
            gpus=tuple(int(g) for g in data.get("gpus") or ()),
            idle_minutes=float(idle) if idle is not None else None,
            roots=tuple(data.get("allow_roots") or ()),
        )


def load_config(path):
    """JSON config -> dict with services and global defaults."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("config must be a JSON object")
    services = [Service.from_dict(item, i)
                for i, item in enumerate(data.get("services") or [], 1)]
    if not services:
        raise ValueError("config has no services")
    names = [service.name for service in services]
    if len(names) != len(set(names)):
        raise ValueError("service names must be unique")
    return {
        "services": services,
        "allow_roots": tuple(data.get("allow_roots") or DEFAULT_ALLOW_ROOTS),
        "idle_minutes": float(data.get("idle_minutes", DEFAULT_IDLE_MINUTES)),
        "interval_s": float(data.get("check_interval_s", DEFAULT_INTERVAL_S)),
    }


# --------------------------------------------------------------------------
# Default OS seams (injected in tests)
# --------------------------------------------------------------------------

def _default_runner(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=15)


def _default_stop_runner(command, cwd=None):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                          timeout=120)


@dataclass
class ServiceState:
    idle_since: float | None = None
    last_log: tuple | None = None
    log_pos: int | None = None
    log_tail: bytes = b""
    running: bool | None = None
    last_stop: float | None = None


# --------------------------------------------------------------------------
# The watchdog
# --------------------------------------------------------------------------

class Watchdog:
    """One tick = read nvidia-smi, judge each service, stop the idle ones."""

    def __init__(self, services, *, allow_roots=DEFAULT_ALLOW_ROOTS,
                 idle_minutes=DEFAULT_IDLE_MINUTES, interval_s=DEFAULT_INTERVAL_S,
                 dry_run=False, clock=time.monotonic, proc_reader=read_proc,
                 runner=_default_runner, stop_runner=_default_stop_runner,
                 logger=None):
        self.services = list(services)
        self.allow_roots = tuple(allow_roots)
        self.idle_minutes = float(idle_minutes)
        self.interval_s = float(interval_s)
        self.dry_run = bool(dry_run)
        self.clock = clock
        self.proc_reader = proc_reader
        self.runner = runner
        self.stop_runner = stop_runner
        self.logger = logger or Logger()
        self.states = {service.name: ServiceState() for service in self.services}
        self.log_patterns = {
            service.name: re.compile(service.log_pattern)
            for service in self.services if service.log_pattern
        }
        # Give a stopped service time to die before judging it again.
        self.stop_grace_s = max(2 * self.interval_s, 120.0)

    # -- logging ---------------------------------------------------------
    def log(self, event, level="INFO", **fields):
        self.logger(event, level=level, **fields)

    def _idle_seconds(self, service):
        return (service.idle_minutes if service.idle_minutes is not None
                else self.idle_minutes) * 60.0

    def _roots(self, service):
        return service.roots or self.allow_roots

    def _log_activity(self, service, state):
        """Did the log show activity since the previous check?

        Without ``log_pattern`` any growth counts (size or mtime), as before.
        With it, only complete lines matching the regex count; a trailing
        partial line is kept and matched once it is completed.
        """
        stamp = log_stamp(service.log)
        if service.log_pattern is None:
            active = (stamp is not None and state.last_log is not None
                      and stamp != state.last_log)
            state.last_log = stamp
            return active
        state.last_log = stamp
        if stamp is None:
            state.log_pos = None
            state.log_tail = b""
            return False
        size = stamp[0]
        if state.log_pos is None:
            # First sight (or after a restart): old content is not news.
            state.log_pos = size
            state.log_tail = b""
            return False
        if size < state.log_pos:      # truncated or rotated
            state.log_pos = 0
            state.log_tail = b""
        if size == state.log_pos:
            return False
        try:
            with open(service.log, "rb") as handle:
                handle.seek(state.log_pos)
                chunk = handle.read(size - state.log_pos)
        except OSError:
            return False
        state.log_pos += len(chunk)
        parts = (state.log_tail + chunk).split(b"\n")
        lines, state.log_tail = parts[:-1], parts[-1]
        pattern = self.log_patterns[service.name]
        return any(pattern.search(line.decode("utf-8", "replace"))
                   for line in lines)

    # -- discovery -------------------------------------------------------
    def gpu_state(self):
        apps_proc = self.runner(list(COMPUTE_APPS_ARGS))
        if getattr(apps_proc, "returncode", 1) != 0:
            raise RuntimeError(
                (getattr(apps_proc, "stderr", "") or "nvidia-smi failed").strip()[:300]
            )
        gpu_proc = self.runner(list(GPU_UTIL_ARGS))
        if getattr(gpu_proc, "returncode", 1) != 0:
            raise RuntimeError(
                (getattr(gpu_proc, "stderr", "") or "nvidia-smi failed").strip()[:300]
            )
        return (parse_compute_apps(apps_proc.stdout),
                parse_gpu_util(gpu_proc.stdout))

    def _configured_pids(self, service):
        pids = set()
        if service.pid_file:
            pids.update(read_pid_file(service.pid_file))
        if service.pid_command:
            try:
                proc = self.runner(list(service.pid_command))
            except Exception as exc:  # noqa: BLE001 - a bad pid command must not kill the tick
                self.log("pid_command_failed", level="ERROR",
                         service=service.name, error=repr(exc))
            else:
                if getattr(proc, "returncode", 1) == 0:
                    for token in (proc.stdout or "").split():
                        if token.isdigit() and int(token) > 0:
                            pids.add(int(token))
                else:
                    error = (getattr(proc, "stderr", "") or "").strip()
                    if error:  # rc=1 with no stderr is normal (pgrep: no match)
                        self.log("pid_command_failed", level="ERROR",
                                 service=service.name, error=error[:300])
        return pids

    def resolve_pids(self, service, apps):
        """Owned pids that belong to this service. The only candidate source."""
        roots = self._roots(service)
        pids = set()
        for pid in self._configured_pids(service):
            info = self.proc_reader(pid)
            if info is None:
                continue
            if not is_owned(info, roots):
                self.log("pid_ignored", service=service.name, pid=pid,
                         reason="not-owned", cwd=info.cwd or "-")
                continue
            if service.workdir and not service_matches(info, service):
                self.log("pid_ignored", service=service.name, pid=pid,
                         reason="outside-service-dir", cwd=info.cwd or "-")
                continue
            pids.add(pid)
        for app in apps:
            if app.pid in pids:
                continue
            info = self.proc_reader(app.pid)
            if not is_owned(info, roots):
                continue
            if service_matches(info, service):
                pids.add(app.pid)
        return pids

    @staticmethod
    def gpu_busy(service, pids, apps, gpus):
        """Utilisation > 0 on a GPU this service is using."""
        by_uuid = {gpu.uuid: gpu for gpu in gpus.values() if gpu.uuid}
        service_uuids = {app.gpu_uuid for app in apps
                         if app.pid in pids and app.gpu_uuid}
        if service_uuids:
            for uuid in service_uuids:
                gpu = by_uuid.get(uuid)
                if gpu is not None and gpu.util_pct is not None and gpu.util_pct > 0:
                    return True
            return False
        if service.gpus:
            for index in service.gpus:
                gpu = gpus.get(index)
                if gpu is not None and gpu.util_pct is not None and gpu.util_pct > 0:
                    return True
            return False
        # No pid -> GPU map and no configured cards: be conservative.
        return any(gpu.util_pct is not None and gpu.util_pct > 0
                   for gpu in gpus.values())

    # -- stopping --------------------------------------------------------
    def _verify_before_stop(self, service, pids):
        """Re-read /proc right before acting. Any change blocks the stop."""
        roots = self._roots(service)
        live = 0
        for pid in sorted(pids):
            info = self.proc_reader(pid)
            if info is None:
                continue
            live += 1
            if not is_owned(info, roots):
                self.log("stop_blocked", service=service.name, pid=pid,
                         reason="not-owned", cwd=info.cwd or "-")
                return False
            if service.workdir and not service_matches(info, service):
                self.log("stop_blocked", service=service.name, pid=pid,
                         reason="left-service-dir", cwd=info.cwd or "-")
                return False
        if live == 0:
            self.log("stop_skipped", service=service.name, reason="no-live-pid")
            return False
        return True

    def run_stop(self, service):
        action = service.stop
        if action["kind"] == "tmux":
            command = ["tmux", "kill-session", "-t", str(action["session"])]
            return self.stop_runner(command, cwd=None)
        command = list(action["command"])
        cwd = action.get("cwd") or service.workdir
        return self.stop_runner(command, cwd=cwd)

    def _request_stop(self, service, pids, idle_s):
        if not self._verify_before_stop(service, pids):
            return
        if self.dry_run:
            self.log("would_stop", service=service.name, pids=sorted(pids),
                     idle_s=int(idle_s), port=service.port)
            return
        self.log("stopping", service=service.name, pids=sorted(pids),
                 idle_s=int(idle_s), port=service.port)
        try:
            proc = self.run_stop(service)
            returncode = getattr(proc, "returncode", 0)
            stderr = (getattr(proc, "stderr", "") or "").strip()[:300]
        except Exception as exc:  # noqa: BLE001 - report, never crash the daemon
            returncode, stderr = -1, repr(exc)
        if returncode == 0:
            self.log("stopped", service=service.name, pids=sorted(pids))
        else:
            self.log("stop_failed", level="ERROR", service=service.name,
                     returncode=returncode, error=stderr or None)
        state = self.states[service.name]
        state.idle_since = None
        state.last_log = None
        state.log_pos = None
        state.log_tail = b""
        state.last_stop = self.clock()

    # -- one check -------------------------------------------------------
    def tick(self):
        try:
            apps, gpus = self.gpu_state()
        except Exception as exc:  # noqa: BLE001 - fail closed: no idle time accrues
            self.log("gpu_query_failed", level="ERROR", error=str(exc))
            return
        for service in self.services:
            state = self.states[service.name]
            pids = self.resolve_pids(service, apps)
            if not pids:
                if state.running is not False:
                    self.log("service_down", service=service.name)
                state.running = False
                state.idle_since = None
                state.last_log = None
                state.log_pos = None
                state.log_tail = b""
                state.last_stop = None
                continue
            state.running = True
            now = self.clock()
            if state.last_stop is not None and now - state.last_stop < self.stop_grace_s:
                continue
            log_active = self._log_activity(service, state)
            busy_gpu = self.gpu_busy(service, pids, apps, gpus)
            if busy_gpu or log_active:
                if state.idle_since is not None:
                    self.log("activity", service=service.name,
                             gpu=busy_gpu, log=log_active)
                state.idle_since = None
                continue
            if state.idle_since is None:
                state.idle_since = now
                self.log("idle_start", service=service.name, pids=sorted(pids),
                         threshold_s=int(self._idle_seconds(service)))
                if self._idle_seconds(service) > 0:
                    continue
            idle_s = now - state.idle_since
            if idle_s < self._idle_seconds(service):
                self.log("idle", level="DEBUG", service=service.name,
                         idle_s=int(idle_s),
                         threshold_s=int(self._idle_seconds(service)))
                continue
            self._request_stop(service, pids, idle_s)

    # -- daemon loop -----------------------------------------------------
    def run(self):
        self.log("start", interval_s=int(self.interval_s),
                 idle_minutes=self.idle_minutes, dry_run=self.dry_run,
                 services=[service.name for service in self.services],
                 allow_roots=list(self.allow_roots))
        try:
            while True:
                try:
                    self.tick()
                except Exception as exc:  # noqa: BLE001 - the daemon stays up
                    self.log("tick_failed", level="ERROR", error=repr(exc))
                time.sleep(self.interval_s)
        except KeyboardInterrupt:
            self.log("interrupted")
        return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Release GPUs held by idle services we own.")
    parser.add_argument("--config", required=True,
                        help="JSON service configuration")
    parser.add_argument("--once", action="store_true",
                        help="run a single check instead of the daemon loop")
    parser.add_argument("--dry-run", action="store_true",
                        help="never stop anything; log what would be stopped")
    parser.add_argument("--idle-minutes", type=float, default=None,
                        help="override the config idle threshold")
    parser.add_argument("--interval", type=float, default=None,
                        help="override check_interval_s")
    parser.add_argument("--log-file", default=None,
                        help="also append structured lines to this file")
    parser.add_argument("--verbose", action="store_true",
                        help="include per-tick idle lines")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    idle_minutes = (args.idle_minutes if args.idle_minutes is not None
                    else config["idle_minutes"])
    interval_s = args.interval if args.interval is not None else config["interval_s"]

    file_handle = open(args.log_file, "a", encoding="utf-8") if args.log_file else None

    def sink(line):
        print(line, flush=True)
        if file_handle is not None:
            file_handle.write(line + "\n")
            file_handle.flush()

    logger = Logger(sink=sink, verbose=args.verbose)
    watchdog = Watchdog(
        config["services"],
        allow_roots=config["allow_roots"],
        idle_minutes=idle_minutes,
        interval_s=interval_s,
        dry_run=args.dry_run,
        logger=logger,
    )
    try:
        if args.once:
            watchdog.tick()
            return 0
        return watchdog.run()
    finally:
        if file_handle is not None:
            file_handle.close()


if __name__ == "__main__":
    sys.exit(main())

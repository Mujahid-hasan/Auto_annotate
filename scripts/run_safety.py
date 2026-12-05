#!/usr/bin/env python3
"""Runner safety wrapper (confirmation ticket 02).

What it guarantees:

- one runner at a time, machine-wide: an OS-held byte lock on
  <repo>/.runner.lock (override with --lock-path). The kernel drops it when the
  process dies, so a crash never wedges the next run and a stale file never
  grants access. A second instance exits FATAL;
- resume bookkeeping: completed (crop_id, arm) pairs come from the jsonl log;
  if duplicates ever appear, the earliest reply per pair wins (Phase 0 rule)
  and later copies are quarantined (`dedupe` subcommand). An interruption can
  re-send at most the pair that was in flight - never a completed one;
- automatic GPU release: with --manage-server the wrapper starts the vLLM
  server (GPUs 1,2 only), runs the inner command, and in a finally-style path
  stops it (QUICKSTART section 5: tmux C-c, kill-window) and verifies via
  nvidia-smi that GPUs 1,2 are back at idle baseline AND that port 9013 stopped
  answering - on completion, failure AND Ctrl-C. The proof is printed and
  saved to <out_dir>/gpu_release.json. Release failure makes the wrapper exit
  non-zero even if the inner command succeeded.

The wrapper never sends crops itself; the inner command does the work.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent
SSH_HOST = "muja@192.168.55.23"
SERVER_URL = "http://192.168.55.23:9013"
RELEASE_GPUS = (1, 2)  # GPUs 0 and 5 are miraz's - never touched, never required idle
IDLE_MAX_MIB = 32      # measured idle baseline is 4 MiB; fail-closed ceiling
DEFAULT_LOCK = REPO / ".runner.lock"


@dataclass(frozen=True)
class Profile:
    """One GPU host: server URL, released GPUs, auth and stop strategy."""

    name: str
    host: str
    user: str
    url: str
    gpu_ids: tuple[int, ...]
    gpus_env: str
    port: int
    auth: str
    stop_mode: str
    launch: str


LAUNCH_MEGABEAST = (
    "GPUS={gpus} PORT={port} MAXLEN={maxlen} "
    "bash ~/auto-annotate/launch_vl_only.sh"
)
LAUNCH_BIGBEAST_SINGLE = (
    "cd /home/miraz && "
    "CUDA13=/home/miraz/vllm-env/lib/python3.12/site-packages/nvidia/cu13 && "
    "export PATH=$CUDA13/bin:$PATH CUDA_HOME=$CUDA13 "
    "CUDA_VISIBLE_DEVICES={gpus} VLLM_USE_FLASHINFER_SAMPLER=0 && "
    "mkdir -p /home/miraz/muja/logs && "
    "nohup ./vllm-env/bin/vllm serve "
    "/home/miraz/muja/models/qwen3vl-awq "
    "--served-model-name qwen3-vl-verification "
    "--port {port} --tensor-parallel-size 1 --max-model-len {maxlen} "
    "--gpu-memory-utilization 0.95 --quantization awq_marlin "
    "--limit-mm-per-prompt '{{\"image\":1}}' "
    "< /dev/null > /home/miraz/muja/logs/vllm.log 2>&1 &"
)

PROFILES = {
    "megabeast": Profile(
        name="megabeast", host="192.168.55.23", user="muja",
        url=SERVER_URL, gpu_ids=(1, 2), gpus_env="1,2", port=9013,
        auth="key", stop_mode="tmux", launch=LAUNCH_MEGABEAST),
    "bigbeast-single": Profile(
        name="bigbeast-single", host="192.168.55.22", user="miraz",
        url="http://192.168.55.22:9013", gpu_ids=(0,), gpus_env="0", port=9013,
        auth="password", stop_mode="port", launch=LAUNCH_BIGBEAST_SINGLE),
    "bigbeast-single-gpu1": Profile(
        name="bigbeast-single-gpu1", host="192.168.55.22", user="miraz",
        url="http://192.168.55.22:9013", gpu_ids=(1,), gpus_env="1", port=9013,
        auth="password", stop_mode="port", launch=LAUNCH_BIGBEAST_SINGLE),
}


def resolve_profile(name: str | None = None) -> Profile:
    name = name or "megabeast"
    if name not in PROFILES:
        sys.exit("unknown server profile: %s" % name)
    return PROFILES[name]


# 0xC000013A (Ctrl-C / close) as signed and unsigned, in case the child dies from
# the console event before the wrapper does.
INTERRUPT_CODES = {-1073741510, 3221225786}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def enable_ctrl_c_handling():
    """Make sure a real Ctrl-C reaches this runner.

    CREATE_NEW_PROCESS_GROUP (how an orchestrator isolates a child process)
    disables CTRL+C for the whole new group. Re-enabling here means the
    interrupt path - stop the inner command, then release the GPUs - always runs.
    """
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)


def pid_alive(pid):
    """Liveness for diagnostics only - the OS lock decides ownership.

    Windows: os.kill(pid, 0) only proves the process *object* exists (a terminated
    process whose handle is still open looks alive), so ask for its exit code and
    treat STILL_ACTIVE as alive. Access denied means "probably a live, protected
    process" - fail closed.
    """
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        ERROR_ACCESS_DENIED = 5
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE,
                                                ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True  # cannot tell -> fail closed
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


# --------------------------------------------------------------------- lock


def _try_lock_fd(fd):
    """Non-blocking exclusive lock on byte 0 of an open fd."""
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock_fd(fd):
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


class RunLock:
    """Machine-wide exclusive lock, held by the OS for the process lifetime.

    The lock file itself is never deleted (deleting an open locked file is the
    classic double-holder race); ownership is the kernel's byte lock, not the
    file's existence. Owner pid/started live in <lock>.owner.json for messages.
    """

    def __init__(self, path=DEFAULT_LOCK):
        self.path = Path(path)
        self.owner_path = self.path.with_name(self.path.name + ".owner.json")
        self.held = False
        self._fd = None

    def owner_info(self):
        try:
            info = json.loads(self.owner_path.read_text(encoding="utf-8"))
            int(info["pid"])
            return info
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _holder_message(self):
        info = self.owner_info()
        if info:
            return (f"another runner holds the lock {self.path} "
                    f"(pid {info['pid']}, started {info.get('started', '?')})")
        return f"another runner holds the lock {self.path} (owner details unavailable)"

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")  # lock one real byte; harmless if raced
        if not _try_lock_fd(fd):
            os.close(fd)
            sys.exit("FATAL: " + self._holder_message()
                     + ". One runner instance at a time - wait for it to finish.")
        self._fd = fd
        self.held = True
        tmp = self.owner_path.with_name(self.owner_path.name + f".{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps({"pid": os.getpid(), "started": now()}),
                           encoding="utf-8")
            os.replace(tmp, self.owner_path)
        except OSError:
            pass  # diagnostics only; the OS lock is the guarantee
        return self

    def release(self):
        if not self.held:
            return
        info = self.owner_info()
        if info and info.get("pid") == os.getpid():
            try:
                self.owner_path.unlink()
            except OSError:
                pass
        _unlock_fd(self._fd)
        os.close(self._fd)
        self._fd = None
        self.held = False

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


def lock_state(path=DEFAULT_LOCK):
    """('free'|'held', owner_info) - asks the kernel, never trusts the file."""
    path = Path(path)
    owner = RunLock(path).owner_info()
    if not path.exists():
        return "free", owner
    fd = os.open(path, os.O_RDWR)
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        if _try_lock_fd(fd):
            return "free", owner
        return "held", owner
    finally:
        os.close(fd)


# ------------------------------------------------------------- log / resume


def read_log(path):
    rows = []
    path = Path(path)
    if not path.exists():
        return rows
    text = path.read_text(encoding="utf-8-sig")
    if text and not text.endswith("\n"):
        # A trailing line without its newline was never fully written (crash or
        # kill mid-write). Drop it: it cannot be a completed record.
        print(f"WARNING: dropping unterminated trailing line in {path}", file=sys.stderr)
        text = text[:text.rfind("\n") + 1]
    for line in text.splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def completed_pairs(rows):
    """Resume set plus the Phase 0 earliest-reply-per-pair rule.

    Returns (done, earliest_rows, duplicates): done is the set of logged
    (crop_id, arm) pairs; earliest_rows keeps the first-seen row per pair
    (logs are append-ordered, so first-seen is earliest); duplicates are the
    later copies, in log order, for quarantine.
    """
    done = set()
    earliest = {}
    duplicates = []
    for r in rows:
        key = (r["crop_id"], r["arm"])
        if key in done:
            duplicates.append(r)
        else:
            done.add(key)
            earliest[key] = r
    return done, [earliest[k] for k in earliest], duplicates


def dedupe_log(path, lock_path=DEFAULT_LOCK):
    """Rewrite a log keeping the earliest reply per pair; quarantine the rest.

    Runs under the runner lock and rewrites atomically (temp + os.replace), so a
    crash mid-rewrite cannot destroy the only record of completed work.
    Returns (kept, quarantined). No-op rewrite when there are no duplicates.
    """
    path = Path(path)
    with RunLock(lock_path):
        rows = read_log(path)
        _, earliest, duplicates = completed_pairs(rows)
        if duplicates:
            qpath = path.with_name(path.name + ".duplicates.jsonl")
            with open(qpath, "a", encoding="utf-8") as f:
                for r in duplicates:
                    f.write(json.dumps(r) + "\n")
            tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                for r in earliest:
                    f.write(json.dumps(r) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
    return len(earliest), len(duplicates)


# --------------------------------------------------------------- nvidia-smi


def parse_gpu_csv(text):
    gpus = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        try:
            gpus[int(parts[0])] = int(parts[1].split()[0])
        except (ValueError, IndexError):
            continue  # "[N/A]" / "Not Supported": counts as missing -> fail-closed
    return gpus


def gpus_released(csv_text, gpu_ids=RELEASE_GPUS, max_mib=IDLE_MAX_MIB):
    gpus = parse_gpu_csv(csv_text)
    missing = [g for g in gpu_ids if g not in gpus]
    if missing:
        return False, f"nvidia-smi output missing GPU(s) {missing}"
    busy = {g: gpus[g] for g in gpu_ids if gpus[g] > max_mib}
    if busy:
        return False, f"GPU memory still allocated: {busy} (idle ceiling {max_mib} MiB)"
    return True, ", ".join(f"GPU {g}: {gpus[g]} MiB" for g in gpu_ids)


def extract_gpu_csv(stop_output):
    """Strip the poll marker from the SSH output, keeping nvidia-smi's CSV."""
    idx = stop_output.find("index,")
    return stop_output[idx:] if idx >= 0 else ""


def release_verdict(stop_output, port_still_open, gpu_ids=RELEASE_GPUS,
                    max_mib=IDLE_MAX_MIB, port=9013):
    ok, detail = gpus_released(extract_gpu_csv(stop_output), gpu_ids, max_mib)
    if ok and port_still_open:
        return False, detail + f"; port {port} still answering"
    return ok, detail


def remote_stop_command(session="auto-annotate", window="verification",
                        gpu_ids=RELEASE_GPUS, max_mib=IDLE_MAX_MIB,
                        port=9013, stop_mode="tmux"):
    """Stop the server by tmux window or by the port it owns, then poll release.

    Pattern-based kills are never used: `pkill -f 'vllm serve'` matches the SSH
    wrapper and kills the session. A port kill only touches the process that
    owns our port.
    """
    ids = " ".join(str(g) for g in gpu_ids)
    if stop_mode == "port":
        # Killing the port owner (the API server) orphans its EngineCore child,
        # which keeps the GPU allocated. Reap that exact PID by process name;
        # no pattern kill (a `pkill -f 'vllm serve'` would match the SSH wrapper).
        stop = (
            f'fuser -k {port}/tcp 2>/dev/null; '
            'for p in $(pgrep -u "$(id -u)" -f "^VLLM::EngineCore$" 2>/dev/null); '
            'do kill -TERM "$p" 2>/dev/null; done; sleep 8; '
        )
    elif stop_mode == "tmux":
        stop = (f'tmux send-keys -t {session}:{window} C-c 2>/dev/null; '
                'sleep 8; '
                f'tmux kill-window -t {session}:{window} 2>/dev/null; ')
    else:
        sys.exit("unknown server stop mode: %s" % stop_mode)
    return (
        stop +
        'for i in $(seq 1 24); do '
        f'OUT=$(nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits); '
        f'OK=1; for g in {ids}; do '
        f'U=$(echo "$OUT" | awk -F\', \' -v g="$g" \'$1==g {{print $2}}\'); '
        f'if [ -z "$U" ] || [ "$U" -gt {max_mib} ]; then OK=0; fi; done; '
        'if [ "$OK" = "1" ]; then break; fi; sleep 5; done; '
        'echo "GPU_RELEASE_POLL iterations=$i ok=$OK"; '
        'nvidia-smi --query-gpu=index,memory.used --format=csv'
    )


class ServerControl:
    """Start/stop the vLLM server over SSH; health watched over HTTP only.

    launch_issued flips only after the "already running" refusal has passed.
    The wrapper releases GPUs only when it issued a launch: a server it did not
    start is never stopped (fail-closed refusal, not an invitation to kill).
    """

    def __init__(self, profile="megabeast", ssh_helper=None, maxlen=8192,
                 host=None, url=None, gpus=None, port=None):
        p = resolve_profile(profile)
        self.profile = p
        self.host = host or p.host
        self.user = p.user
        self.url = (url or p.url).rstrip("/")
        self.gpus = gpus or p.gpus_env
        self.gpu_ids = p.gpu_ids
        self.port = port or p.port
        self.maxlen = maxlen
        if self.gpus != p.gpus_env:
            sys.exit("FATAL: profile %s may only use GPUs %s"
                     % (p.name, p.gpus_env))
        if p.auth == "key":
            self.ssh_cmd = ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
                            f"{self.user}@{self.host}"]
        else:
            if not ssh_helper:
                sys.exit("FATAL: password profile %s requires --ssh-helper"
                         % p.name)
            self.ssh_cmd = [sys.executable, str(ssh_helper), self.host, self.user]
        self.launch_issued = False

    def ssh(self, remote_cmd, timeout=240):
        return subprocess.run(
            [*self.ssh_cmd, remote_cmd],
            capture_output=True, text=True, timeout=timeout)

    def healthy(self):
        try:
            # trust_env=False: a bare "::1" in NO_PROXY breaks this httpx version
            r = httpx.get(f"{self.url}/health", timeout=5, trust_env=False)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    def port_open(self, timeout=3):
        try:
            with socket.create_connection((self.host, self.port), timeout=timeout):
                return True
        except OSError:
            return False

    def already_running(self):
        """Any sign of a server - including one still loading (health down)."""
        if self.port_open():
            return f"port {self.port} is already accepting connections"
        if self.profile.stop_mode != "tmux":
            return None
        try:
            p = self.ssh("tmux list-windows -t auto-annotate -F '#{window_name}' "
                        "2>/dev/null | grep -qx verification && echo TMUX_YES || true",
                        timeout=30)
        except (subprocess.TimeoutExpired, OSError):
            return None  # cannot inspect; start will fail loudly if it cannot SSH
        if "TMUX_YES" in p.stdout:
            return "tmux window auto-annotate:verification exists (server starting or running)"
        return None

    def start(self, startup_timeout=600):
        why = self.already_running()
        if why:
            sys.exit(f"FATAL: the inference server is already there ({why}); this "
                     "wrapper owns the whole lifecycle - stop it first "
                     "(QUICKSTART section 5)")
        cmd = self.profile.launch.format(gpus=self.gpus, port=self.port,
                                         maxlen=self.maxlen)
        self.launch_issued = True
        p = self.ssh(cmd)
        if p.returncode != 0:
            sys.exit(f"FATAL: server launch failed over SSH:\n{p.stdout}\n{p.stderr}")
        print(f"Server launch issued (profile={self.profile.name} GPUs={self.gpus} "
              f"port={self.port} MAXLEN={self.maxlen}); waiting for /health over HTTP")
        t0 = time.monotonic()
        while time.monotonic() - t0 < startup_timeout:
            if self.healthy():
                print(f"Server healthy after {time.monotonic() - t0:.0f}s")
                return
            time.sleep(10)
        diag = self.ssh("tail -8 /home/miraz/muja/logs/vllm.log 2>/dev/null || "
                        "tmux list-panes -t auto-annotate:verification -F "
                        "'#{pane_dead}' 2>/dev/null")
        sys.exit(f"FATAL: server not healthy within {startup_timeout}s\n{diag.stdout}")

    def stop_and_verify(self):
        try:
            p = self.ssh(remote_stop_command(
                gpu_ids=self.gpu_ids, port=self.port,
                stop_mode=self.profile.stop_mode), timeout=300)
            out, err = p.stdout, p.stderr
        except (subprocess.TimeoutExpired, OSError) as exc:
            return False, f"stop command failed: {exc}", "", ""
        if p.returncode != 0:
            return False, f"stop command exited {p.returncode}", out, err
        ok, detail = release_verdict(out, self.healthy(), gpu_ids=self.gpu_ids,
                                     port=self.port)
        return ok, detail, out, err


def wait_inner(proc):
    """Wait for the inner command; on Ctrl-C stop it, then re-raise."""
    try:
        return proc.wait()
    except KeyboardInterrupt:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        raise


def run_wrapped(cmd, out_dir, manage_server=False, server=None, startup_timeout=600,
                lock_path=DEFAULT_LOCK, profile="megabeast", ssh_helper=None,
                maxlen=8192):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lock = RunLock(lock_path)
    lock.acquire()
    print(f"Lock acquired: {lock.path} (pid {os.getpid()})")
    rc = 1
    reason = "failure"
    try:
        if manage_server:
            server = server or ServerControl(profile=profile, ssh_helper=ssh_helper,
                                             maxlen=maxlen)
            server.start(startup_timeout)
        try:
            proc = subprocess.Popen(cmd)
        except OSError as exc:
            print(f"FATAL: cannot start inner command: {exc}", file=sys.stderr)
            return 1
        rc = wait_inner(proc)
        if rc in INTERRUPT_CODES:
            reason = "interrupt"
            rc = 130
        else:
            reason = "completion" if rc == 0 else "failure"
        print(f"Inner command exited: reason={reason} rc={rc}")
    except KeyboardInterrupt:
        # Ctrl-C outside the inner wait (server start, or a race with the child).
        reason = "interrupt"
        rc = 130
        print("\nCtrl-C received - releasing the GPUs", file=sys.stderr)
    finally:
        try:
            if manage_server and server is not None and server.launch_issued:
                print("Stopping server (QUICKSTART section 5: tmux C-c, kill-window) "
                      "and verifying GPU release")
                try:
                    ok, detail, out, err = server.stop_and_verify()
                except Exception as exc:  # noqa: BLE001 - the proof must always be written
                    ok, detail, out, err = False, f"stop failed: {exc}", "", ""
                print(out)
                if err.strip():
                    print(err, file=sys.stderr)
                (out_dir / "gpu_release.json").write_text(
                    json.dumps({"ts": now(), "reason": reason, "inner_rc": rc,
                                "released": ok, "detail": detail,
                                "nvidia_smi": out}, indent=2) + "\n",
                    encoding="utf-8")
                if ok:
                    print(f"GPU RELEASE VERIFIED ({reason}): {detail}")
                else:
                    print(f"FATAL: GPU release NOT verified ({reason}): {detail}",
                          file=sys.stderr)
                    rc = 1
        finally:
            lock.release()
            print(f"Lock released: {lock.path}")
    return rc


def main(argv=None):
    enable_ctrl_c_handling()
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="run an inner command under lock + GPU lifecycle")
    p_run.add_argument("--out-dir", type=Path, required=True)
    p_run.add_argument("--manage-server", action="store_true",
                       help="start the vLLM server before, stop + verify release after")
    p_run.add_argument("--startup-timeout", type=int, default=600)
    p_run.add_argument("--maxlen", type=int, default=8192,
                       help="server max model context length (default 8192)")
    p_run.add_argument("--lock-path", type=Path, default=DEFAULT_LOCK)
    p_run.add_argument("--profile", default="megabeast",
                       help="GPU host profile (megabeast default, bigbeast-single)")
    p_run.add_argument("--ssh-helper", type=Path, default=None,
                       help="local single-attempt SSH helper for password profiles")
    p_run.add_argument("inner", nargs=argparse.REMAINDER,
                       help="the inner command (after --)")

    p_dedupe = sub.add_parser("dedupe", help="earliest-reply-per-pair dedupe of a jsonl log")
    p_dedupe.add_argument("log", type=Path)
    p_dedupe.add_argument("--lock-path", type=Path, default=DEFAULT_LOCK)

    p_status = sub.add_parser("status", help="show lock state and completed pairs")
    p_status.add_argument("--out-dir", type=Path, default=None)
    p_status.add_argument("--log", type=Path, default=None)
    p_status.add_argument("--lock-path", type=Path, default=DEFAULT_LOCK)

    args = ap.parse_args(argv)
    if args.cmd == "run":
        cmd = args.inner[1:] if args.inner and args.inner[0] == "--" else args.inner
        if not cmd:
            ap.error("run requires an inner command after --")
        return run_wrapped(cmd, args.out_dir, args.manage_server,
                           startup_timeout=args.startup_timeout,
                           lock_path=args.lock_path,
                           profile=args.profile, ssh_helper=args.ssh_helper,
                           maxlen=args.maxlen)
    if args.cmd == "dedupe":
        kept, quarantined = dedupe_log(args.log, args.lock_path)
        print(f"kept={kept} quarantined={quarantined} (earliest reply per pair wins)")
        return 0
    if args.cmd == "status":
        state, info = lock_state(args.lock_path)
        if info and info.get("pid") is not None:
            alive = pid_alive(int(info["pid"]))
            print(f"lock: {state} at {args.lock_path} "
                  f"(owner pid={info['pid']} alive={alive} started={info.get('started', '?')})")
        else:
            print(f"lock: {state} at {args.lock_path} (no owner record)")
        if args.log:
            done, _, duplicates = completed_pairs(read_log(args.log))
            print(f"completed pairs: {len(done)}; duplicates in log: {len(duplicates)}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

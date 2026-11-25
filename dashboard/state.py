import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config


def now():
    return datetime.now(timezone.utc).isoformat()


def _os_lock_free(path: Path) -> bool:
    """Ask the kernel whether the byte lock on <path> is free."""
    fd = os.open(path, os.O_RDWR)
    try:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.lockf(fd, fcntl.LOCK_UN)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def lock_snapshot(lock=config.RUNNER_LOCK, owner_path=config.RUNNER_LOCK_OWNER, probe=None):
    lock = Path(lock)
    probe = probe or _os_lock_free
    owner = None
    try:
        owner = json.loads(Path(owner_path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        pass
    return {"state": "free" if not lock.exists() or probe(lock) else "held", "owner": owner}


def parse_gpu_csv(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        mib = "".join(c for c in parts[1] if c.isdigit())
        index = int(parts[0])
        rows.append({
            "index": index,
            "mib": int(mib) if mib else None,
            "ours": str(index) in config.ALLOWED_GPUS,
            "forbidden": str(index) in config.FORBIDDEN_GPUS,
        })
    return rows


def gpu_snapshot(state_path=config.STATE_PATH):
    """Last verified nvidia-smi output captured by an action, never a live SSH poll."""
    try:
        data = json.loads(Path(state_path).read_text(encoding="utf-8"))
        gpu = data.get("gpu", {})
        return {"ts": gpu.get("ts"), "gpus": parse_gpu_csv(gpu.get("nvidia_smi", "")),
                "age_s": gpu.get("age_s")}
    except (OSError, ValueError, TypeError):
        return {"ts": None, "gpus": [], "age_s": None}


def server_snapshot(probe=None, url=config.SERVER_URL):
    probe = probe or _http_ok
    return {"url": url, "healthy": bool(probe(url)), "port": config.SERVER_PORT}


def _http_ok(url):
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=3) as response:
            return response.status == 200
    except Exception:
        return False


def task_snapshot(query=None, tasks=config.TASKS):
    query = query or _query_task
    return {name: {"state": query(name)} for name in tasks}


def _query_task(name):
    try:
        result = subprocess.run(["schtasks", "/query", "/tn", name],
                                capture_output=True, text=True, timeout=10)
        return "Ready" if result.returncode == 0 else "Absent"
    except (OSError, subprocess.SubprocessError):
        return "Unknown"


def read_jsonl(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_bytes().decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def progress_snapshot(rows, planned, now_ts=None, stall_seconds=config.STALL_SECONDS):
    now_ts = now_ts or now()
    tokens = sum(int(r.get("prompt_tokens") or 0) for r in rows)
    complete_tiles = sum(sum((r.get("tile_status") or {}).values()) for r in rows)
    last = rows[-1].get("ts") if rows else None
    stalled = False
    if last:
        try:
            delta = (datetime.fromisoformat(now_ts) - datetime.fromisoformat(last)).total_seconds()
            stalled = delta > stall_seconds
        except ValueError:
            stalled = True
    return {"done": len(rows), "planned": planned, "tokens": tokens,
            "complete_tiles": complete_tiles, "last_write": last, "stalled": stalled}

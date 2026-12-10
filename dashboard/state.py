import json
import os
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config, format as fmt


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
        if not isinstance(data, dict):
            return {"ts": None, "gpus": [], "age_s": None}
        gpu = data.get("gpu", {})
        if not isinstance(gpu, dict):
            gpu = {}
        ts = gpu.get("ts")
        age = None
        if ts:
            try:
                age = round((datetime.now(timezone.utc) -
                             datetime.fromisoformat(ts)).total_seconds(), 1)
            except (ValueError, TypeError):
                pass
        return {"ts": ts, "gpus": parse_gpu_csv(gpu.get("nvidia_smi", "")),
                "age_s": age}
    except (OSError, ValueError, TypeError):
        return {"ts": None, "gpus": [], "age_s": None}


def extract_gpu_csv(stdout):
    """Keep only nvidia-smi CSV rows (with or without the MiB header)."""
    lines = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit() and "MiB" in parts[1]:
            lines.append(f"{parts[0]}, {parts[1]}")
    return "\n".join(lines)


def write_gpu_snapshot(stdout, state_path=config.STATE_PATH, now_ts=None):
    csv_text = extract_gpu_csv(stdout)
    if not csv_text:
        raise ValueError("no nvidia-smi rows found in gpu_status stdout")
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError, TypeError):
        pass
    data["gpu"] = {"ts": now_ts or now(), "nvidia_smi": csv_text,
                   "source": "gpu_status action"}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return data["gpu"]


def server_snapshot(probe=None, url=config.SERVER_URL, cache=None, now_ts=None):
    """The vLLM server status: cached, aged and never a blocking network wait.

    ``probe`` is injectable for tests and runs once, synchronously, exactly like
    the old adapter. Without it the shared ``SERVER_PROBE`` cache answers from
    its last check and refreshes in the background (see ``ServerProbe``).
    """
    if probe is not None:
        return {"url": url, "port": config.SERVER_PORT, "healthy": bool(probe(url)),
                "checked_at": now_ts or now(), "age_s": 0.0, "stale": False}
    cache = SERVER_PROBE if cache is None else cache
    return {"url": url, "port": config.SERVER_PORT, **cache.check(url, now_ts=now_ts)}


# One check per TTL, shared by every reader, refreshed off the request thread.
PROBE_TTL_S = 15.0
PROBE_TIMEOUT_S = 0.25


def _spawn_daemon(fn):
    threading.Thread(target=fn, daemon=True, name="server-probe").start()


class ServerProbe:
    """One cached, background-refreshed ``/health`` answer per URL.

    ``/api/state`` and the SSE loop ask for the server status every 2 s. A fresh
    HTTP probe with a multi-second timeout made a down server cost that timeout
    on every request. This cache serves the last answer immediately, starts at
    most one bounded probe on a daemon thread when the answer is older than
    ``ttl``, and reports ``checked_at`` / ``age_s`` / ``stale`` so an old answer
    is labelled instead of pretending to be current. Before the first answer
    ``healthy`` is ``None`` - a state that was never measured is never guessed.
    """

    def __init__(self, probe=None, ttl=PROBE_TTL_S, spawn=None, now=now):
        self._probe = probe or _http_ok
        self._ttl = ttl
        self._spawn = spawn or _spawn_daemon
        self._now = now
        self._lock = threading.Lock()
        self._answers = {}   # url -> {"healthy": bool, "checked_at": iso}
        self._in_flight = set()

    def check(self, url, now_ts=None):
        """The last answer (with its age) and, when stale, one background refresh."""
        now_ts = now_ts or self._now()
        with self._lock:
            answer = self._answers.get(url)
            age = _age_s(answer, now_ts) if answer else None
            stale = answer is None or age is None or age > self._ttl
            start = stale and url not in self._in_flight
            if start:
                self._in_flight.add(url)
            if answer is None:
                result = {"healthy": None, "checked_at": None, "age_s": None,
                          "stale": True}
            else:
                result = {"healthy": answer["healthy"],
                          "checked_at": answer["checked_at"], "age_s": age,
                          "stale": stale}
        if start:
            # Outside the lock: a synchronous spawn (tests) must not deadlock.
            try:
                self._spawn(lambda target=url: self._refresh(target))
            except Exception:  # no thread means no refresh; never wedge the URL
                with self._lock:
                    self._in_flight.discard(url)
        return result

    def _refresh(self, url):
        healthy = None
        try:
            healthy = bool(self._probe(url))
        except Exception:  # a broken probe is no answer, never an invented "down"
            healthy = None
        finally:
            with self._lock:
                if healthy is not None:
                    self._answers[url] = {"healthy": healthy,
                                          "checked_at": self._now()}
                self._in_flight.discard(url)


def _age_s(answer, now_ts):
    """Whole tenths of seconds between the check and ``now_ts``, or None."""
    checked = fmt.parse_ts(answer.get("checked_at"))
    reference = fmt.parse_ts(now_ts)
    if not checked or not reference:
        return None
    return round(max((reference - checked).total_seconds(), 0.0), 1)


def _http_ok(url, timeout=PROBE_TIMEOUT_S):
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


SERVER_PROBE = ServerProbe()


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


def _percentile(values, q):
    nums = sorted(float(v) for v in values
                  if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not nums:
        return None
    if len(nums) == 1:
        return round(nums[0], 4)
    pos = (len(nums) - 1) * q
    low = int(pos)
    high = min(low + 1, len(nums) - 1)
    return round(nums[low] + (nums[high] - nums[low]) * (pos - low), 4)


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def progress_snapshot(rows, planned, now_ts=None,
                      stall_seconds=config.STALL_SECONDS, last_write_ts=None):
    now_ts = now_ts or now()
    tokens = sum(_as_int(r.get("prompt_tokens")) + _as_int(r.get("completion_tokens"))
                 for r in rows)
    complete_tiles = 0
    tiles_ok = 0
    for r in rows:
        status = r.get("tile_status")
        if isinstance(status, dict):
            complete_tiles += sum(_as_int(v) for v in status.values())
            tiles_ok += _as_int(status.get("ok"))
    expected_tiles = sum(_as_int(r.get("n_slices")) for r in rows)
    latencies = []
    for r in rows:
        seconds = _as_float(r.get("latency_s"))
        if seconds is None:
            seconds = _as_float(r.get("seconds"))
        if seconds is not None:
            latencies.append(seconds)
    errors = sum(_as_int(r.get("n_bad_status")) for r in rows)
    errors += sum(1 for r in rows
                  if (r.get("error") or r.get("status") == "error")
                  and not r.get("n_bad_status"))
    quarantine = sum(len(r["bad_replies"]) if isinstance(r.get("bad_replies"), list) else 0
                     for r in rows)

    last = (rows[-1].get("ts") if rows and rows[-1].get("ts") else None) or last_write_ts
    now_parsed = fmt.parse_ts(now_ts)
    last_parsed = fmt.parse_ts(last)
    stalled = False
    if last:
        stalled = (not now_parsed or not last_parsed
                   or (now_parsed - last_parsed).total_seconds() > stall_seconds)

    tokens_per_s = None
    eta_s = None
    stamps = [r.get("ts") for r in rows if r.get("ts")]
    if len(stamps) >= 2:
        try:
            first = fmt.parse_ts(stamps[0])
            final = fmt.parse_ts(stamps[-1])
            if first and final:
                span = (final - first).total_seconds()
                if span > 0:
                    tokens_per_s = round(tokens / span, 2)
                    eta_s = round(max(planned - len(rows), 0) * span / len(rows), 1)
        except (ValueError, TypeError):
            pass

    last_frame = rows[-1].get("image") if rows else None
    return {
        "done": len(rows), "planned": planned, "tokens": tokens,
        "complete_tiles": complete_tiles,
        "tiles_ok": tiles_ok, "tiles_expected": expected_tiles,
        "tiles_balanced": expected_tiles > 0 and complete_tiles == expected_tiles,
        "errors": errors, "quarantine": quarantine,
        "latency_p50": _percentile(latencies, 0.50),
        "latency_p95": _percentile(latencies, 0.95),
        "latency_max": _percentile(latencies, 1.0),
        "tokens_per_s": tokens_per_s, "eta_s": eta_s,
        "last_write": last, "last_frame": last_frame,
        "stalled": stalled,
    }


def active_job(lock=None, tasks=None, progress=None, now_ts=None,
               stall_seconds=config.STALL_SECONDS):
    """Derive the answer to 'is a job running?' from lock + progress freshness.

    Scheduled-task existence (Ready/Absent) only says a task is registered; it is
    never proof that a job is running. A held runner lock or a recent, unstalled
    progress write is. All progress fields stay null when unmeasured.
    """
    lock = lock if lock is not None else lock_snapshot()
    progress = progress if progress is not None else progress_from_file()
    now_ts = now_ts or now()
    held = str((lock or {}).get("state")) == "held"
    last = (progress or {}).get("last_write")
    parsed_last = fmt.parse_ts(last)
    parsed_now = fmt.parse_ts(now_ts)
    age = None
    if parsed_last and parsed_now:
        age = round((parsed_now - parsed_last).total_seconds(), 1)
    fresh = bool(last and not (progress or {}).get("stalled")
                 and age is not None and age <= stall_seconds)
    if not (held or fresh):
        return {"state": "idle", "text": "Idle — no job running", "stats": None,
                "source": "runner lock + progress freshness"}
    p = progress or {}
    return {
        "state": "running", "text": "RUNNING", "stalled": bool(p.get("stalled")),
        "stats": {
            "frames_done": p.get("done"), "frames_planned": p.get("planned"),
            "tokens_per_s": p.get("tokens_per_s"), "eta_s": p.get("eta_s"),
            "latency_p50": p.get("latency_p50"), "latency_p95": p.get("latency_p95"),
            "tiles_ok": p.get("tiles_ok"), "tiles_expected": p.get("tiles_expected"),
            "errors": p.get("errors"), "last_update": last,
        },
        "source": "runner lock + progress freshness",
    }


def progress_from_file(path=config.LIVE_PROGRESS_PATH, planned=config.PLANNED_FRAMES,
                       now_ts=None, stall_seconds=config.STALL_SECONDS, view_builder=None):
    """Normalise the configured live JSONL; never recompute a scored metric.

    ``view_builder`` is an optional pure formatter (dashboard.progress
    .build_progress_view) that receives the rows and this snapshot and returns
    the page view. Injecting it keeps this data module free of presentation
    imports while the SSE snapshot carries the formatted view with no second
    read of the log.
    """
    path = Path(path)
    rows = read_jsonl(path)
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except (OSError, ValueError):
        mtime = None
    snap = progress_snapshot(rows, planned, now_ts=now_ts,
                             stall_seconds=stall_seconds, last_write_ts=mtime)
    snap["source"] = str(path)
    snap["rate_basis"] = ("row timestamps" if any(r.get("ts") for r in rows)
                          else "file mtime only - rate unavailable")
    if view_builder is not None:
        snap["view"] = view_builder(rows, snap, now_ts=now_ts)
    return snap

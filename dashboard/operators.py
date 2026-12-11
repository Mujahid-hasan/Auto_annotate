"""Operator console host registry, local connection state and GPU sample history.

Design rule: the browser never touches SSH or a foreign origin. Host connection is
local intent; GPU telemetry arrives only through the server-side allowlist in
``dashboard.actions``. Every stored sample carries its own UTC timestamp.
"""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config
from dashboard.events import append_event

# Measured inventory. Ownership (miraz vs muja) is informational only: any GPU
# may be selected when free. GPU 0 and GPU 5 are NOT forbidden.
HOSTS = {
    "megabeast": {
        "name": "megabeast",
        "address": "192.168.55.23",
        "user": "muja",
        "gpu_indices": (0, 1, 2, 3, 4, 5),
        "inventory_source": (
            "measured nvidia-smi CSV rows via gpu_status; see HANDOFF-ANNOTATION.md. "
            "Ownership is informational; availability decides."
        ),
        "status_action": "gpu_status_megabeast",
    },
    "bigbeast": {
        "name": "bigbeast",
        "address": "192.168.55.22",
        "user": "miraz",
        "gpu_indices": (0, 1),
        "inventory_source": (
            "read-only nvidia-smi 2026-11-27T00:27:16Z: 2x RTX A5000 24564 MiB, "
            "GPU 0 idle 1 MiB / 0%, GPU 1 vLLM 22446 MiB / 100% "
            "(ticket-18 plan 8.0). Owner names this host bigbeast."
        ),
        "status_action": "gpu_status_bigbeast",
    },
}


class OccupiedGpuError(ValueError):
    """Selecting an occupied GPU needs an explicit operator confirm."""


def now():
    return datetime.now(timezone.utc).isoformat()


def _parse_ts(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def age_s(ts, now_ts=None):
    """Honest sample age in seconds, or None when the timestamp is unusable."""
    parsed = _parse_ts(ts)
    reference = _parse_ts(now_ts or now())
    if not parsed or not reference:
        return None
    return round((reference - parsed).total_seconds(), 1)


def _path(value, default):
    """Resolve injected paths at call time so tests can redirect all state."""
    return Path(value or default)


def _events(value=None):
    return _path(value, config.EVENTS_PATH)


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


def _load_state(path=None):
    try:
        data = json.loads(_path(path, config.OPERATOR_STATE_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = None
    # Current shape: {"connected": [host, ...], "selected": {...}}. Migrate the
    # legacy single-host shape without rewriting the file: connect/disconnect
    # are the only writers, so an untouched operator file is never modified by
    # a read. Host order is always the registry order, never file order.
    state = {"connected": [], "selected": None, "ssh_fallback": {}}
    if not isinstance(data, dict):
        return state
    raw = data.get("connected")
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, (list, tuple, set)):
        state["connected"] = [h for h in HOSTS if h in raw]
    selected = data.get("selected")
    if isinstance(selected, dict) and selected.get("host") in HOSTS:
        try:
            index = int(selected.get("index"))
        except (TypeError, ValueError):
            index = None
        if index in HOSTS[selected["host"]]["gpu_indices"]:
            state["selected"] = {"host": selected["host"], "index": index}
    state["ssh_fallback"] = _load_ssh_fallback(data)
    return state


def _write_state(state, path=None):
    path = _path(path, config.OPERATOR_STATE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(state, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return state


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


def _read_rows(path=None):
    """Every stored row, including legacy malformed ones. Never rewrites the file."""
    path = _path(path, config.GPU_HISTORY_PATH)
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
        if isinstance(value, dict) and value.get("host") in HOSTS and value.get("ts"):
            rows.append(value)
    return rows


_NUMERIC_FIELDS = ("total_mib", "used_mib", "mib", "util_pct",
                   "util_mem_pct", "power_w", "temp_c")


def _card_is_valid(card, host):
    """Reject impossible telemetry instead of displaying it as real."""
    if not isinstance(card, dict):
        return False
    index = card.get("index")
    if (isinstance(index, bool) or not isinstance(index, int)
            or index not in HOSTS[host]["gpu_indices"]):
        return False
    name = card.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        return False
    for field in _NUMERIC_FIELDS:
        value = card.get(field)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return False
    for field in ("util_pct", "util_mem_pct"):
        value = card.get(field)
        if value is not None and value > 100:
            return False
    used, total = card.get("used_mib"), card.get("total_mib")
    if used is not None and total is not None and used > total:
        return False
    # The 8-column shape always names the GPU. A named numeric slot with no
    # name is the old parser's 4000/20475 misalignment and must not be shown.
    if total is not None and not name:
        return False
    return True


def _sample_is_valid(row):
    if not isinstance(row, dict) or row.get("host") not in HOSTS:
        return False
    if _parse_ts(row.get("ts")) is None:
        return False
    cards = row.get("gpus")
    if not isinstance(cards, list):
        return False
    if not cards:
        return bool(row.get("error"))  # honest failed probe
    seen = set()
    for card in cards:
        if not _card_is_valid(card, row["host"]):
            return False
        if card["index"] in seen:
            return False
        seen.add(card["index"])
    return True


def read_samples(path=None):
    """Only well-formed samples are exposed to the UI; bad old lines are ignored.

    The file itself is never rewritten or pruned here, so the owner's evidence
    history stays byte-identical until an explicit sample appends to it.
    """
    return [row for row in _read_rows(path) if _sample_is_valid(row)]


def append_sample(sample, path=None, limit=None):
    """Append one timestamped sample and prune. Never called from the browser."""
    path = _path(path, config.GPU_HISTORY_PATH)
    limit = config.GPU_SAMPLE_LIMIT if limit is None else limit
    path.parent.mkdir(parents=True, exist_ok=True)
    # Preserve every stored line, including legacy bad ones; only the read
    # path applies the validity gate. The owner's file is never silently fixed.
    rows = _read_rows(path)
    rows.append(sample)
    rows = rows[-max(1, int(limit)):]
    tmp = Path(str(path) + ".tmp")
    tmp.write_text("".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n"
                           for row in rows), encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return sample


_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def _csv_number(text):
    """One numeric value from a CSV cell; N/A and blanks stay null.

    A non-numeric value in a numeric slot is a shape mismatch (for example a
    GPU name arriving where memory total belongs). It is refused, not coerced.
    """
    if text is None:
        return None
    value = str(text).strip()
    if not value or value.upper() in ("N/A", "NA", "-"):
        return None
    cleaned = value
    for unit in ("MiB", "%", "W", "C"):
        cleaned = cleaned.replace(unit, "")
    cleaned = cleaned.strip()
    match = _NUMBER.fullmatch(cleaned)
    if not match:
        raise ValueError(f"non-numeric value in numeric nvidia-smi slot: {value!r}")
    raw = match.group(0)
    return float(raw) if "." in raw else int(raw)


def parse_gpu_sample(stdout, host, now_ts=None, path=None, limit=None):
    """Parse read-only nvidia-smi CSV into a timestamped hardware sample.

    The 8-column query supplies name, total/used MiB, GPU/VRAM utilisation,
    power and temperature. Legacy 2/3-column rows are still accepted. Every
    measured cell is parsed independently: N/A becomes null and is never
    replaced by a guessed value. Rows outside the measured inventory are ignored.
    """
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    gpus = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0].isdigit():
            continue
        index = int(parts[0])
        if index not in HOSTS[host]["gpu_indices"]:
            continue
        card = {"index": index, "name": None, "total_mib": None,
                "used_mib": None, "mib": None, "util_pct": None,
                "util_mem_pct": None, "power_w": None, "temp_c": None}
        if len(parts) >= 8:
            card["name"] = parts[1] or None
            card["total_mib"] = _csv_number(parts[2])
            card["used_mib"] = _csv_number(parts[3])
            card["util_pct"] = _csv_number(parts[4])
            card["util_mem_pct"] = _csv_number(parts[5])
            card["power_w"] = _csv_number(parts[6])
            card["temp_c"] = _csv_number(parts[7])
        else:
            card["used_mib"] = _csv_number(parts[1])
            if len(parts) >= 3:
                card["util_pct"] = _csv_number(parts[2])
        card["mib"] = card["used_mib"]  # legacy field name, same measurement
        if not _card_is_valid(card, host):
            raise ValueError(f"implausible nvidia-smi row for GPU {index} on {host}")
        gpus.append(card)
    if not gpus:
        raise ValueError("no nvidia-smi rows found in gpu_status stdout")
    return append_sample({"ts": now_ts or now(), "host": host, "gpus": gpus},
                         path=path, limit=limit)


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


def record_failure(host, reason, path=None, retry_at=None):
    """A failed probe is recorded honestly: timestamped, zero rows, with error.

    ``retry_at`` (when known) is the next moment the SSH fallback may run, so
    the API and the page can explain the cooldown from the stored sample.
    """
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    sample = {"ts": now(), "host": host, "gpus": [],
              "error": str(reason)[:500]}
    if retry_at:
        sample["retry_at"] = str(retry_at)
    return append_sample(sample, path=path)


def history(host=None, limit=60, path=None):
    limit = max(1, min(int(limit), config.GPU_SAMPLE_LIMIT))
    rows = read_samples(path)
    if host is not None:
        if host not in HOSTS:
            raise ValueError(f"unknown host {host!r}")
        rows = [row for row in rows if row.get("host") == host]
    return rows[-limit:]


def latest_sample(host, path=None):
    rows = history(host, 1, path)
    return rows[0] if rows else None


def latest_measurement(host, path=None):
    """The newest stored sample that actually measured GPUs, or None.

    A failed probe is stored as a zero-row error sample. It must never hide
    the last real measurement: the page keeps showing those rows with their
    age and says the probe failed.
    """
    rows = history(host, config.GPU_SAMPLE_LIMIT, path)
    return next((row for row in reversed(rows) if row.get("gpus")), None)


def is_occupied(card):
    """Occupancy from measured memory and both utilisation channels only."""
    if not card:
        return False
    used = card.get("used_mib")
    if used is None:
        used = card.get("mib")
    if used is not None and used > config.GPU_OCCUPIED_MIB:
        return True
    for key in ("util_pct", "util_mem_pct"):
        value = card.get(key)
        if value is not None and value >= 5:
            return True
    return False


def hosts_snapshot(state_path=None, history_path=None, now_ts=None):
    current = _load_state(state_path)
    out = []
    for host_id, meta in HOSTS.items():
        last = latest_sample(host_id, history_path)
        measured = latest_measurement(host_id, history_path)
        # The age belongs to the measurement that is shown, never to a later
        # error row: a failed probe does not make the GPUs younger.
        age = age_s(measured["ts"], now_ts) if measured else None
        probe_age = age_s(last["ts"], now_ts) if last else None
        # A stored sample with no GPU rows is a failed probe. Its error is a
        # probe fact, never a GPU measurement.
        probe_error = last.get("error") if last and not last.get("gpus") else None
        ssh_allowed, ssh_retry_at = ssh_sample_allowed(
            host_id, now_ts=now_ts, state_path=state_path)
        selected = current["selected"]
        out.append({
            "id": host_id,
            **{k: v for k, v in meta.items()},
            "connected": host_id in current["connected"],
            "selected": (dict(selected) if selected and selected["host"] == host_id
                         else None),
            "latest": last,
            "last_measurement": measured,
            "sample_age_s": age,
            "probe_age_s": probe_age,
            "probe_error": probe_error,
            "probe_failed": probe_error is not None,
            "ssh_allowed": ssh_allowed,
            "ssh_retry_at": ssh_retry_at if probe_error is not None else None,
            "stale": age is None or age > config.STALL_SECONDS,
        })
    return out


def connect(host, state_path=None, history_path=None, events_path=None):
    """Add one host to the connected set; already-connected hosts stay connected."""
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    state = _load_state(state_path)
    if host not in state["connected"]:
        state["connected"] = [h for h in HOSTS
                              if h in state["connected"] or h == host]
        _write_state(state, state_path)
        append_event(_events(events_path), {"action": "host_connect", "target": host,
                                            "result": "ok"})
    return hosts_snapshot(state_path, history_path)


def disconnect(host=None, state_path=None, history_path=None, events_path=None):
    """Disconnect one named host, or every host when no host is given."""
    state = _load_state(state_path)
    if host is None:
        previous = list(state["connected"])
        state["connected"] = []
    else:
        if host not in HOSTS:
            raise ValueError(f"unknown host {host!r}")
        previous = host if host in state["connected"] else None
        state["connected"] = [h for h in state["connected"] if h != host]
    if previous:
        _write_state(state, state_path)
        append_event(_events(events_path), {"action": "host_disconnect",
                                            "target": previous, "result": "ok"})
    return hosts_snapshot(state_path, history_path)


def select_gpu(host, index, confirm=False, state_path=None,
               history_path=None, events_path=None):
    if host not in HOSTS:
        raise ValueError(f"unknown host {host!r}")
    try:
        index = int(index)
    except (TypeError, ValueError):
        raise ValueError("GPU index must be an integer")
    if index not in HOSTS[host]["gpu_indices"]:
        raise ValueError(f"GPU {index} is not in {host}'s measured inventory")
    sample = latest_sample(host, history_path)
    card = next((g for g in ((sample or {}).get("gpus") or [])
                 if g.get("index") == index), None)
    occupied = is_occupied(card)
    if occupied and confirm is not True:
        raise OccupiedGpuError(
            f"GPU {index} on {host} is occupied "
            f"({card.get('mib')} MiB, {card.get('util_pct')}% util). "
            "Confirm required before selection.")
    state = _load_state(state_path)
    state["selected"] = {"host": host, "index": index}
    _write_state(state, state_path)
    append_event(_events(events_path), {"action": "gpu_select",
                                        "target": f"{host}:{index}",
                                        "result": "ok", "occupied": occupied})
    return {"host": host, "index": index, "occupied": occupied}


RUN_ACTIONS = ("start_annotate", "stop_annotate", "launch_gpu", "release_gpu",
               "resume_last_frame", "cancel")


def recent_runs(events_path=None, limit=3):
    """At most three timestamped run links for the Overview arrival order.

    The action gateway records one ``execute`` event whose ``target`` is the
    run action; older event files recorded the action name directly. Both
    shapes are accepted, so the arrival page is not permanently empty on the
    real audit trail.
    """
    from dashboard.events import read_events

    rows = []
    for event in read_events(_events(events_path), 100):
        action = event.get("action")
        if action == "execute":
            action = event.get("target")
        if action not in RUN_ACTIONS:
            continue
        rows.append({"ts": event.get("ts"), "action": action,
                     "result": event.get("result"), "href": "/controls"})
    return rows[-limit:]


def attention_line(job, hosts, now_ts=None):
    """One sentence + one action, only when something actually needs attention."""
    if job and job.get("state") == "running" and job.get("stalled"):
        return {"text": "Job is stalled — the progress file has not advanced.",
                "label": "Inspect progress", "action": "/progress"}
    connected = [h for h in hosts if h.get("connected")]
    if not connected:
        return {"text": "No host connected — connect one to see live GPUs.",
                "label": "Open Compute", "action": "/compute"}
    # Every connected host gets an attention check: a stale second host must
    # not be hidden behind a fresh first one.
    for host in connected:
        if host.get("stale"):
            return {"text": f"{host['name']} GPU telemetry is stale — refresh it.",
                    "label": "Refresh telemetry", "action": "/controls"}
    for host in connected:
        selected = host.get("selected")
        if not selected:
            continue
        sample = host.get("last_measurement") or host.get("latest") or {}
        card = next((g for g in (sample.get("gpus") or [])
                     if g.get("index") == selected["index"]), None)
        if is_occupied(card):
            return {"text": f"Selected GPU {selected['index']} on "
                             f"{host['name']} is occupied.",
                    "label": "Review selection", "action": "/compute"}
    return None

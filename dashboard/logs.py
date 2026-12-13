"""Read-only view over finished JSONL/console artifacts. Never writes a file."""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dashboard import config
from dashboard.state import read_jsonl

# Time ranges the tail endpoint can filter by. Console lines carry no
# timestamp, so they are only shown for "all" (the page states this).
RANGES = {"all": None, "1h": 3600, "24h": 86400, "7d": 604800}

RUN_FILES = (
    "phase0/telehandler/discovery.jsonl",
    "phase0/telehandler/dry_run.jsonl",
    "phase0/telehandler/raw.jsonl",
    "phase0/telehandler/raw_sealed.jsonl",
    "confirmation/concrete_mixer_truck/discovery.jsonl",
    "confirmation/concrete_mixer_truck/measurement.jsonl",
    "confirmation/concrete_mixer_truck/sealed.jsonl",
)
CONSOLE_GLOB = "phase0/telehandler/*_console.log"
ORCHESTRATOR_GLOB = "confirmation/*/orchestrator/events.jsonl"
PROGRESS_RE = re.compile(
    r"(?P<n>\d+)/(?P<total>\d+)\s+(?P<crop>\S+)\s+(?P<arm>\S+):\s+"
    r"prompt=(?P<prompt>\d+)\s+completion=(?P<completion>\d+)\s+"
    r"latency=(?P<latency>[\d.]+)s\s+json_ok=(?P<ok>\S+)")


def source_paths():
    paths = [config.REPORTS / rel for rel in RUN_FILES]
    paths += sorted(config.REPORTS.glob(CONSOLE_GLOB))
    paths += sorted(config.REPORTS.glob(ORCHESTRATOR_GLOB))
    return [p for p in paths if p.is_file()]


def _row(ts, source, crop=None, arm=None, verdict=None, severity="info", detail=""):
    return {"ts": ts, "source": str(source), "crop": crop, "arm": arm,
            "verdict": verdict, "severity": severity, "detail": detail}


def _since(range_name, now=None):
    """The earliest timestamp a range keeps, or None for "all"."""
    seconds = RANGES.get(range_name)
    if seconds is None:
        return None
    now = now or datetime.now(timezone.utc)
    return now - timedelta(seconds=seconds)


def _within(ts, since):
    """True when a row's timestamp is inside the range.

    A row without a parseable timestamp cannot be placed in time; a time range
    therefore hides it (the page reports how many), while "all" keeps it.
    """
    if since is None:
        return True
    if not ts:
        return False
    try:
        parsed = datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed >= since


def _moment(ts):
    """A row timestamp as an aware datetime, or None when it has none."""
    if not ts:
        return None
    try:
        parsed = datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _newest_first(rows):
    """Newest event first; rows without a timestamp keep their order at the end."""
    floor = datetime.min.replace(tzinfo=timezone.utc)

    def key(row):
        moment = _moment(row.get("ts"))
        return (moment is not None, moment or floor)

    return sorted(rows, key=key, reverse=True)


def read_source(path, tail=50):
    path = Path(path)
    if not path.is_file():
        return []
    rows = []
    if path.suffix == ".jsonl":
        for raw in read_jsonl(path):
            verdict = None
            severity = "info"
            if isinstance(raw.get("raw"), str):
                try:
                    parsed = json.loads(raw["raw"])
                    if isinstance(parsed, dict):
                        verdict = parsed.get("verdict") or parsed.get("label")
                except (ValueError, TypeError):
                    pass
            if raw.get("error") or raw.get("status") == "error" or raw.get("reply_json_ok") is False:
                severity = "error"
            elif verdict == "uncertain" or raw.get("event") == "gate-waiting":
                severity = "warning"
            rows.append(_row(raw.get("ts"), path.name,
                             crop=raw.get("crop_id") or raw.get("image"),
                             arm=raw.get("arm"), verdict=verdict, severity=severity,
                             detail=raw.get("event") or raw.get("gate") or
                                    f"prompt={raw.get('prompt_tokens')} latency={raw.get('latency_s')}"))
    else:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-tail:]:
            match = PROGRESS_RE.search(line)
            if match:
                rows.append(_row(None, path.name, crop=match.group("crop"),
                                 arm=match.group("arm"), severity="info",
                                 detail=f"{match.group('n')}/{match.group('total')} "
                                        f"latency={match.group('latency')}s "
                                        f"json_ok={match.group('ok')}"))
            else:
                rows.append(_row(None, path.name, severity="info", detail=line.strip()))
    return rows[-tail:]


def run_history():
    out = []
    for path in source_paths():
        try:
            raw = path.read_bytes()
            rows = read_jsonl(path) if path.suffix == ".jsonl" else []
            out.append({
                "path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw), "rows": len(rows),
                "last_ts": rows[-1].get("ts") if rows else None,
            })
        except OSError:
            continue
    return out


def logs_payload(tail=50, range_name="all", include_history=True, now=None):
    """The tail view. ``include_history=False`` skips hashing every artifact.

    The history table re-reads and hashes every source file, which is the slow
    part of this call; the live tail polls without it and fetches the sources
    once through the separate endpoint. ``undated`` counts the rows a time
    range hides because they carry no timestamp (console lines), so the page
    can say how many instead of silently dropping them.
    """
    since = _since(range_name, now)
    collected = []
    for path in source_paths():
        collected.extend(read_source(path, tail))
    undated = sum(1 for row in collected if not row.get("ts"))
    if since is not None:
        collected = [row for row in collected if _within(row.get("ts"), since)]
    payload = {"logs": _newest_first(collected[-tail:]), "undated": undated}
    if include_history:
        payload["history"] = run_history()[:tail]
    else:
        payload["history"] = []
    return payload

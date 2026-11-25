"""Read-only view over finished JSONL/console artifacts. Never writes a file."""

import hashlib
import json
import re
from pathlib import Path

from dashboard import config
from dashboard.state import read_jsonl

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


def logs_payload(tail=50):
    collected = []
    for path in source_paths():
        collected.extend(read_source(path, tail))
    return {"logs": collected[-tail:], "history": run_history()[:tail]}

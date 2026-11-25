import hashlib
import json
from pathlib import Path

from dashboard import config

STATUS = ("running", "complete", "failed")

PROVENANCE_ALIASES = {
    "checkpoint_sha256": ("checkpoint_sha256", "checkpoint_hash", "ckpt_sha256"),
    "library_versions": ("library_versions", "libs", "versions"),
    "split_id": ("split_id", "split"),
    "source_path": ("source_path", "source_json"),
    "source_sha256": ("source_sha256", "source_json_sha256"),
}


def provenance_for_row(row, result=None):
    """Normalise per-row provenance; missing values are labelled, never invented.

    `result` is accepted for call-site compatibility. File-level metadata is
    deliberately not borrowed: a row without its own provenance must display
    "not recorded" rather than inherit values that describe the whole file.
    """
    source = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
    view = {}
    for field, aliases in PROVENANCE_ALIASES.items():
        value = next((source[a] for a in aliases if source.get(a) not in (None, "")), None)
        view[field] = value if value not in (None, "") else "not recorded"
    return view


def _failed(path, raw):
    """Fail-closed result with the same shape regardless of the failure mode."""
    return {"status": "failed", "source_path": str(path), "rows": [],
            "reason": "malformed results file",
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "split_id": "not recorded",
            "primary": [], "secondary": []}


def _label_rows(rows, baseline_model):
    cleaned = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("model") == baseline_model:
            row["label"] = "current baseline"
        elif not row.get("label"):
            row["label"] = "candidate"
        cleaned.append(row)
    return cleaned


def load_results(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """Read a local results.json. No network, no writes, no recomputation."""
    root = Path(root)
    if not root.exists():
        return None
    candidates = ([root / class_name / "results.json"] if class_name
                  else sorted(root.glob("*/results.json")))
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None
    raw = b""
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError):
        return _failed(path, raw)
    if not isinstance(data, dict):
        return _failed(path, raw)
    if data.get("status") not in STATUS:
        data["status"] = "failed"
    baseline = data.get("baseline", {})
    baseline_model = (baseline.get("model", "resnet18")
                      if isinstance(baseline, dict) else "resnet18")
    rows = data.get("rows", [])
    data["rows"] = _label_rows(rows if isinstance(rows, list) else [], baseline_model)
    for row in data["rows"]:
        row["provenance_view"] = provenance_for_row(row, data)
    data.setdefault("split_id", data.get("split_id") or "not recorded")
    data["source_path"] = str(path)
    data["source_sha256"] = hashlib.sha256(raw).hexdigest()
    # Scored tables are a view of scorable rows only. A running/failed file or
    # an in-flight row is never presented as a scored result, even if the
    # source file already carried explicit primary/secondary lists.
    scorable = data["rows"] if data.get("status") == "complete" else []
    data["primary"] = [r for r in scorable
                       if not r.get("in_flight") and r.get("table") == "primary"]
    data["secondary"] = [r for r in scorable
                         if not r.get("in_flight") and r.get("table") == "secondary"]
    return data


def split_rows(result):
    """Only complete results with in_flight false may be used as scored data."""
    if not result:
        return [], []
    rows = result.get("rows", [])
    in_flight = [r for r in rows if r.get("in_flight")]
    if result.get("status") != "complete":
        return [], in_flight
    scored = [r for r in rows if not r.get("in_flight")]
    return scored, in_flight


def availability_message(result):
    if not result:
        return "results not yet available"
    if result.get("status") == "running":
        return "in flight - not yet scored"
    if result.get("status") == "failed":
        return "failed - no scored results"
    return "complete"

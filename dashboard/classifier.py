import hashlib
import json
import math
import statistics
from pathlib import Path

from dashboard import config

STATUS = ("running", "complete", "failed")


def any_progress_running(root=config.CLASSIFIER_RESULTS_ROOT):
    """True when ANY class folder's progress.json explicitly says 'running'.

    Unlike load_progress(), which deliberately reads only the first sorted
    file, the GPU owner guard must see every class: a completed class sorting
    first must not hide a harness running in another class. This reader is
    defensive and never raises. Missing, unreadable and malformed files are
    failed statuses, never running ones, so only an explicit "running" blocks.
    """
    try:
        root = Path(root)
        if not root.is_dir():
            return False
        for path in sorted(root.glob("*/progress.json")):
            try:
                data = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue  # failed status: never mistaken for a running harness
            if isinstance(data, dict) and data.get("status") == "running":
                return True
    except Exception:
        # An unusable root cannot prove a run is in progress. The guard fails
        # closed separately if this reader is unavailable or raises.
        return False
    return False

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


DISPLAY_METRICS = (
    "model_id", "pretrain_source", "adaptation", "seed", "split_id",
    "pos_prevalence", "AP_PR_AUC", "AP", "ROC_AUC", "threshold",
    "precision", "recall", "specificity", "F1", "balanced_accuracy", "MCC",
    "confusion_matrix", "Brier", "ECE", "latency_p50_ms", "latency_p90_ms",
    "latency_p99_ms", "throughput_img_s", "peak_VRAM_alloc_MiB",
    "peak_VRAM_reserved_MiB", "config_snapshot", "AP_delta_vs_baseline",
)
FORBIDDEN_METRICS = ("AP_delta_vs_ResNet50",)
NON_AGGREGATABLE = ("threshold", "seed", "split_id")
PROGRESS_LABEL = "in-flight - not a scored result"


def _strip_forbidden_progress_metrics(data):
    """Remove forbidden metrics from a progress view; leave all other fields alone."""
    metrics = data.get("current_metrics")
    if isinstance(metrics, dict):
        data["current_metrics"] = {
            key: value for key, value in metrics.items()
            if key not in FORBIDDEN_METRICS
        }
    return data


def load_progress(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """Read progress.json only. Never scored; malformed file is an error, never a zero."""
    root = Path(root)
    if not root.exists():
        return None
    candidates = ([root / class_name / "progress.json"] if class_name
                  else sorted(root.glob("*/progress.json")))
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        return None
    raw = b""
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError):
        return _strip_forbidden_progress_metrics({
            "status": "failed", "source_path": str(path),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "errors": ["malformed progress file"], "provisional": True,
            "label": PROGRESS_LABEL})
    if not isinstance(data, dict):
        data = {"status": "failed", "errors": ["malformed progress file"]}
    if data.get("status") not in STATUS:
        data["status"] = "failed"
    data["source_path"] = str(path)
    data["source_sha256"] = hashlib.sha256(raw).hexdigest()
    data["provisional"] = True
    data["label"] = PROGRESS_LABEL
    return _strip_forbidden_progress_metrics(data)


def all_progress(root=config.CLASSIFIER_RESULTS_ROOT):
    """Every class folder's progress.json - more than one run can exist at once.

    ``any_progress_running`` already iterates all classes because concurrent
    harness runs are possible; the run selector needs the same full list, not
    just the first sorted file ``load_progress`` returns. Each entry keeps its
    own ``class`` so two runs are never merged.
    """
    root = Path(root)
    if not root.is_dir():
        return []
    entries = []
    for path in sorted(root.glob("*/progress.json")):
        data = load_progress(root, class_name=path.parent.name)
        if data is None:
            continue
        if not data.get("class"):
            data["class"] = path.parent.name
        entries.append(data)
    return entries


def chart_key(row):
    """Charts are keyed by model + table + seed, never by rank."""
    return f"{row.get('model', '?')}|{row.get('table', '?')}|{row.get('seed', '?')}"


CHART_FIELDS = ("pr_curves", "confusion_matrices", "latency", "vram")


def _strip_forbidden_chart_metrics(value):
    """Copy chart payloads, dropping forbidden metric names at any depth.

    Never mutates the parsed results file; the only values removed are the
    superseded research-doc metrics that must not reach the UI at all.
    """
    if isinstance(value, dict):
        return {key: _strip_forbidden_chart_metrics(item)
                for key, item in value.items() if key not in FORBIDDEN_METRICS}
    if isinstance(value, list):
        return [_strip_forbidden_chart_metrics(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_strip_forbidden_chart_metrics(item) for item in value)
    return value


def normalise_chart_data(data):
    """Return ``[{"key": chart_key, "payload": ...}]`` from results.json data.

    Accepts either a dict keyed by ``model|table|seed`` or a list of row dicts
    carrying model/table/seed. Payloads pass through verbatim (except forbidden
    metrics); malformed entries are dropped. Nothing is read from progress.json
    and scored rows are never edited or borrowed from.
    """
    if isinstance(data, dict):
        pairs = [(key, value) for key, value in data.items()
                 if isinstance(key, str) and key]
    elif isinstance(data, list):
        pairs = []
        for row in data:
            if not isinstance(row, dict):
                continue
            if any(row.get(part) in (None, "") for part in ("model", "table", "seed")):
                continue
            pairs.append((chart_key(row), row))
    else:
        return []
    return [{"key": key, "payload": _strip_forbidden_chart_metrics(payload)}
            for key, payload in pairs]


PR_CURVE_POINT_CAP = 200


def _compact_curve_payload(payload):
    """Bound pr_curves points without changing already-canonical payloads.

    Real results.json files carry a bare list of {precision, recall} points;
    the dashboard view expects {"points": [[precision, recall], ...]}. Small
    fixture-shaped dicts are preserved verbatim. Oversized point lists are
    sampled deterministically, always keeping the first and last point.
    """
    if isinstance(payload, dict):
        points = payload.get("points")
        if not isinstance(points, list):
            return payload
        if len(points) <= PR_CURVE_POINT_CAP:
            return payload
        n = len(points)
        indices = [round(i * (n - 1) / (PR_CURVE_POINT_CAP - 1))
                   for i in range(PR_CURVE_POINT_CAP)]
        return dict(payload, points=[points[i] for i in indices])
    if not isinstance(payload, list):
        return payload
    points = []
    for item in payload:
        if isinstance(item, dict):
            pair = (item.get("precision"), item.get("recall"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            pair = (item[0], item[1])
        else:
            continue
        try:
            finite = all(isinstance(v, (int, float)) and not isinstance(v, bool)
                         and math.isfinite(v) for v in pair)
        except (TypeError, OverflowError):
            # math.isfinite converts ints to float; json can parse huge ints.
            finite = False
        if not finite:
            continue
        points.append([pair[0], pair[1]])
    if len(points) > PR_CURVE_POINT_CAP:
        n = len(points)
        points = [points[round(i * (n - 1) / (PR_CURVE_POINT_CAP - 1))]
                  for i in range(PR_CURVE_POINT_CAP)]
    return {"points": points}


def aggregate_seeds(rows, baseline_model="resnet18"):
    """Mean +/- std per numeric metric; thresholds, seeds and split ids are value lists only.

    Per-seed thresholds and early-stop epochs are never averaged (spec 4.6), so
    NON_AGGREGATABLE names carry ``values`` without ``mean``/``std``.
    """
    groups = {}
    for row in rows:
        groups.setdefault((row.get("model", "?"), row.get("table", "?")), []).append(row)
    out = []
    for (model, table), group in groups.items():
        metrics = {}
        for name in DISPLAY_METRICS:
            values = []
            for row in group:
                value = (row.get("metrics") or {}).get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    values.append(float(value))
            if not values:
                continue
            if name in NON_AGGREGATABLE:
                metrics[name] = {"values": values}
                continue
            metrics[name] = {
                "values": values,
                "mean": round(statistics.mean(values), 6),
                "std": round(statistics.stdev(values), 6) if len(values) > 1 else 0.0,
            }
        out.append({
            "model": model, "table": table,
            "label": ("current baseline" if model == baseline_model
                      else group[0].get("label") or "candidate"),
            "seeds": [row.get("seed") for row in group],
            "metrics": metrics,
            "chart_keys": [chart_key(row) for row in group],
        })
    return out


def classifier_payload(root=config.CLASSIFIER_RESULTS_ROOT, class_name=None):
    """One response for the classifier panel: scored results plus provisional progress."""
    result = load_results(root, class_name)
    progress = load_progress(root, class_name)
    empty = {
        "status": "unavailable", "message": "results not yet available",
        "primary": [], "secondary": [], "scored": [], "in_flight": [],
        "primary_aggregate": [], "secondary_aggregate": [], "metric_columns": DISPLAY_METRICS,
        "split_id": "not recorded", "baseline": {}, "ap_estimator": "not recorded",
        "n_seeds": 3, "wording": "for this grouped split",
        "progress": progress, "progress_label": PROGRESS_LABEL,
        "source_path": None, "source_sha256": None,
        **{field: [] for field in CHART_FIELDS},
    }
    if result is None:
        return empty
    scored, in_flight = split_rows(result)
    primary = [r for r in scored if r.get("table") == "primary"]
    secondary = [r for r in scored if r.get("table") == "secondary"]
    for row in scored + in_flight:
        metrics = dict(row.get("metrics") or {})
        for forbidden in FORBIDDEN_METRICS:
            metrics.pop(forbidden, None)
        metrics.setdefault("AP_delta_vs_baseline", "not recorded")
        row["metrics"] = metrics
    baseline_model = (result.get("baseline") or {}).get("model", "resnet18")
    estimators = result.get("metric_estimators") or {}
    charts = {field: normalise_chart_data(result.get(field)) for field in CHART_FIELDS}
    charts["pr_curves"] = [
        dict(entry, payload=_compact_curve_payload(entry.get("payload")))
        for entry in charts["pr_curves"]
    ]
    return {
        "status": result["status"], "message": availability_message(result),
        "wording": "for this grouped split",
        "primary": primary, "secondary": secondary,
        "primary_aggregate": aggregate_seeds(primary, baseline_model),
        "secondary_aggregate": aggregate_seeds(secondary, baseline_model),
        "scored": scored, "in_flight": in_flight,
        "progress": progress, "progress_label": PROGRESS_LABEL,
        "split_id": result.get("split_id") or "not recorded",
        "baseline": result.get("baseline") or {},
        "ap_estimator": estimators.get("AP", "not recorded"),
        "n_seeds": result.get("n_seeds", 3),
        "metric_columns": DISPLAY_METRICS,
        "source_path": result.get("source_path"),
        "source_sha256": result.get("source_sha256"),
        # Chart data comes from results.json only; progress.json values and
        # scored rows are never pulled into these fields.
        **charts,
    }

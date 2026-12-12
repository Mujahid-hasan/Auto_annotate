import hashlib
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config

STATUS = ("running", "complete", "failed")
RUN_FILE_NAMES = ("progress.json", "hardware.jsonl", "sampler.pid", "release_proof.json")
# Only the newest samples matter for the summary; a 5 s sampler writes ~720/h.
HARDWARE_SAMPLE_KEEP = 60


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


def all_progress(root=None):
    """Every comparison run's progress payload - more than one run can exist.

    Compatibility wrapper over :func:`run_attempts`: a class folder's flat
    ``progress.json`` and any nested run out-dir's copy are both read, one
    payload per run (a run copied to two places is merged by ``run_id``).
    ``root`` narrows the read to one tree; None means the configured roots.
    """
    payloads = []
    for attempt in run_attempts([root] if root is not None else None):
        data = attempt.get("progress")
        if not isinstance(data, dict):
            continue
        data = dict(data)
        data.setdefault("class", attempt.get("class"))
        data["attempt"] = _attempt_summary(attempt)
        payloads.append(data)
    return payloads


# --- run discovery: any layout below any configured root --------------------
#
# The comparison harness writes one out-dir per attempt:
#   <root>/<class>/progress.json                      (flat, older runs)
#   <root>/<class>/real-run/<class>/progress.json     (the fetched latest copy)
#   <root>/<class>/real-run/<class>/runs/<run-id>/... (the per-run archive)
# and the same for hardware.jsonl, sampler.pid and release_proof.json. The
# active run usually lives in another checkout (a worktree), so the roots are
# configured (config.classifier_results_roots) and discovery walks every one.

def _first(card, keys):
    """The first key that really carries a value (0 is a value, None is not)."""
    for key in keys:
        value = card.get(key)
        if value is not None:
            return value
    return None


def _iso_ts(value):
    """Epoch seconds (hardware.jsonl) or an ISO string -> ISO string, or None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _read_json(path):
    """(object, error) for one JSON file: never raises, malformed is an error."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        return None, f"unreadable ({exc.__class__.__name__})"
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "malformed or still being written"
    if not isinstance(data, dict):
        return None, "not a JSON object"
    return data, None


def _read_progress(path):
    """One nested progress.json, shaped like load_progress()'s result."""
    path = Path(path)
    raw = b""
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
    except (OSError, ValueError):
        return {"status": "failed", "source_path": str(path),
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "errors": ["malformed or still being written"],
                "provisional": True, "label": PROGRESS_LABEL,
                "malformed": True}
    if not isinstance(data, dict):
        data = {"status": "failed", "errors": ["malformed progress file"],
                "malformed": True}
    if data.get("status") not in STATUS:
        data["status"] = "failed"
    data["source_path"] = str(path)
    data["source_sha256"] = hashlib.sha256(raw).hexdigest()
    data["provisional"] = True
    data["label"] = PROGRESS_LABEL
    return _strip_forbidden_progress_metrics(data)


def normalise_hardware_sample(row):
    """One hardware.jsonl row -> the dashboard's sample shape, or None.

    The comparison sampler writes ``mem_used_mib`` / ``mem_total_mib`` and
    ``ram_used_mib`` / ``ram_total_mib`` with an epoch timestamp; the dashboard's
    own log writes ``used_mib`` / ``total_mib`` and ISO timestamps. Both are
    accepted, nothing is invented, and a sample without a usable timestamp or a
    single GPU row is still kept so its RAM can be read.
    """
    if not isinstance(row, dict):
        return None
    ts = _iso_ts(row.get("ts"))
    if ts is None:
        return None
    cards = []
    for card in row.get("gpus") or []:
        if not isinstance(card, dict):
            continue
        cards.append({
            "index": card.get("index"),
            "name": card.get("name"),
            "used_mib": _first(card, ("used_mib", "mem_used_mib", "mib")),
            "total_mib": _first(card, ("total_mib", "mem_total_mib")),
            "util_pct": card.get("util_pct"),
            "util_mem_pct": card.get("util_mem_pct"),
            "temp_c": card.get("temp_c"),
            "power_w": card.get("power_w"),
        })
    return {"ts": ts, "host": row.get("host") or "run host", "gpus": cards,
            "ram_used_mb": _first(row, ("ram_used_mib", "ram_used_mb")),
            "ram_total_mb": _first(row, ("ram_total_mib", "ram_total_mb"))}


def hardware_samples(path, keep=HARDWARE_SAMPLE_KEEP):
    """The last ``keep`` usable samples of a hardware.jsonl; bad lines skipped."""
    try:
        lines = Path(path).read_bytes().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    samples = []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        sample = normalise_hardware_sample(row)
        if sample is not None:
            samples.append(sample)
    return samples[-keep:]


def _run_files_by_dir(roots):
    """{directory: {file name: path}} for every run file under every root."""
    found = {}
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        try:
            for path in root.rglob("*"):
                if path.name in RUN_FILE_NAMES and path.is_file():
                    found.setdefault(path.parent, {})[path.name] = path
        except OSError:
            # One unreadable tree is skipped; every other root is still read.
            continue
    return found


def _root_of(directory, roots):
    """The configured root a run directory belongs to (longest match first)."""
    for root in sorted((Path(r) for r in roots), key=lambda p: len(str(p)), reverse=True):
        try:
            if Path(directory).is_relative_to(root):
                return root
        except (OSError, ValueError):
            continue
    return None


def _mtime(path):
    try:
        return Path(path).stat().st_mtime
    except OSError:
        return 0.0


def _attempt_from_dir(directory, files, root):
    """One directory's recorded run files -> a raw attempt (merged later)."""
    progress = _read_progress(files["progress.json"]) if "progress.json" in files else None
    class_name = None
    if isinstance(progress, dict):
        class_name = str(progress.get("class") or "").strip() or None
        run_id = progress.get("run_id")
    else:
        run_id = None
    if class_name is None and root is not None:
        try:
            parts = Path(directory).relative_to(root).parts
            class_name = parts[0] if parts else None
        except ValueError:
            class_name = None
    if run_id is None and Path(directory).parent.name == "runs":
        # The harness names the archive directory after the run it belongs to,
        # so an attempt whose artifacts are not fetched yet still has an id.
        run_id = Path(directory).name
    sampler, _ = (_read_json(files["sampler.pid"]) if "sampler.pid" in files else (None, None))
    release, _ = (_read_json(files["release_proof.json"])
                  if "release_proof.json" in files else (None, None))
    mtimes = [_mtime(path) for path in files.values()]
    return {
        "directory": str(directory),
        "root": str(root) if root else None,
        "class": class_name,
        "run_id": str(run_id) if run_id else None,
        # Copies of one snapshot merge by their exact bytes; the harness can
        # reuse a run_id across attempts (r7 and r8 share one here), so a run_id
        # alone would wrongly merge two different runs into one entry.
        "key": (f"snapshot:{progress['source_sha256']}"
                if isinstance(progress, dict) and progress.get("source_sha256")
                else f"dir:{class_name or 'class'}:{Path(directory).name}"),
        "flat": bool(root is not None and Path(directory) == Path(root) / str(class_name)),
        "mtime": max(mtimes) if mtimes else 0.0,
        "progress": progress,
        "hardware": hardware_samples(files["hardware.jsonl"])
        if "hardware.jsonl" in files else [],
        "sampler": sampler,
        "release": release,
        "files": {name: str(path) for name, path in sorted(files.items())},
        "sources": [str(directory)],
    }


def _merge_attempt_group(group):
    """Merge copies of one run (same run_id) without dropping any evidence."""
    group = sorted(group, key=lambda a: a["mtime"], reverse=True)
    primary = dict(group[0])
    primary["sources"] = sorted({source for item in group for source in item["sources"]})
    files = {}
    for item in group:
        files.update(item["files"])
    primary["files"] = dict(sorted(files.items()))
    primary["flat"] = any(item["flat"] for item in group)
    if not primary.get("hardware"):
        source = next((item for item in group if item.get("hardware")), None)
        primary["hardware"] = source["hardware"] if source else []
    if not primary.get("sampler"):
        source = next((item for item in group if item.get("sampler")), None)
        primary["sampler"] = source["sampler"] if source else None
    if not primary.get("release"):
        source = next((item for item in group if item.get("release")), None)
        primary["release"] = source["release"] if source else None
    return primary


def run_attempts(roots=None):
    """Every recorded run attempt under the configured roots, newest first.

    One entry per real run: a progress copy archived in ``runs/<id>/`` and the
    same snapshot fetched to the out-dir merge when their bytes are identical
    (a reused ``run_id`` across two attempts never merges them). A directory
    holding only ``sampler.pid`` is a real attempt too - the active one, whose
    artifacts are not fetched yet - and is kept rather than hidden.
    """
    roots = ([Path(root) for root in roots] if roots is not None
             else config.classifier_results_roots())
    attempts = []
    for directory, files in _run_files_by_dir(roots).items():
        attempts.append(_attempt_from_dir(directory, files, _root_of(directory, roots)))
    groups = {}
    for attempt in attempts:
        groups.setdefault(attempt["key"], []).append(attempt)
    merged = [_merge_attempt_group(group) for group in groups.values()]
    # In-flight attempts first (the one running now), then newest recorded.
    merged.sort(key=lambda a: (0 if a.get("sampler") and not a.get("release") else 1,
                               -a["mtime"]))
    return merged


def _attempt_summary(attempt):
    """The small attempt record the Progress view keeps next to a payload."""
    return {
        "directory": attempt.get("directory"),
        "root": attempt.get("root"),
        "run_id": attempt.get("run_id"),
        "mtime": attempt.get("mtime"),
        "sampler": attempt.get("sampler"),
        "release": attempt.get("release"),
        "hardware": attempt.get("hardware") or [],
        "flat": bool(attempt.get("flat")),
        "sources": attempt.get("sources") or [],
        "files": attempt.get("files") or {},
    }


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

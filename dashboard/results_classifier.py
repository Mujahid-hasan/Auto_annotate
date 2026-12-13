"""Formatted views for the Classifier Results and Analysis pages.

Split out of dashboard/results.py in slice S0: the ranked comparison
(mean AP and spread over seeds, delta vs the baseline, chart geometry),
the comparison-settings labels, one consolidated view per model and the
classifier settings loader live here.
"""

from datetime import datetime, timezone
from pathlib import Path

from dashboard import format as fmt
from dashboard.results_shared import (delta_view, formatted, mean,
                                      number, percent, score, spread,
                                      spread_text, _age)


# --- Classifier Results ------------------------------------------------------

AP_SENTENCE = (
    "AP (average precision) is the area under the precision-recall curve: 1 is "
    "a perfect ranking, and a random ranking scores about the share of "
    "positive images. Higher is better."
)
# The header states the subject and the direction only; the definition above is
# one click away in a help details, so the header carries no metric definition.
AP_HELP_SUMMARY = "AP definition"
RESULTS_SUBLINE = "Mean AP over seeds · higher is better"
PRIMARY_TITLE = "Primary ranking"

RESULT_TABLE_NOTE = ("Primary ranking is the production recipe; the tuned-head "
                     "ablations are listed separately and are not ranked "
                     "against it.")


def _seed_ap(row):
    metrics = row.get("metrics") if isinstance(row, dict) else None
    return number((metrics or {}).get("AP_PR_AUC"))


def _seed_values(rows):
    return [(row.get("seed"), _seed_ap(row)) for row in rows
            if _seed_ap(row) is not None]


def _summary(rows, is_baseline):
    values = [ap for _, ap in _seed_values(rows)]
    centre = mean(values)
    low, high = spread(values)
    return {
        "ap_mean": centre,
        "ap_min": low,
        "ap_max": high,
        "seed_count": len(values),
        "seeds": [seed for seed, _ in _seed_values(rows)],
        "seed_rows": [{"seed": str(seed), "ap": score(ap), "ap_value": ap}
                      for seed, ap in sorted(_seed_values(rows),
                                             key=lambda item: str(item[0]))],
        "seed_rows_text": " · ".join(
            f"{seed}: {score(ap)}" for seed, ap in sorted(
                _seed_values(rows), key=lambda item: str(item[0]))),
        "metrics": model_metrics(rows),
        "is_baseline": is_baseline,
    }


# Every extra metric the results rows really record, in reading order.
# (id, short label, long label, help, unit) - a metric no seed recorded is
# omitted from the row, never printed as zero.
EXTRA_METRICS = (
    ("F1", "F1", "F1 score",
     "Harmonic mean of precision and recall.", "rate"),
    ("balanced_accuracy", "Bal. acc.", "Balanced accuracy",
     "The mean of recall and specificity - fair when the classes are uneven.", "rate"),
    ("ROC_AUC", "ROC AUC", "ROC AUC",
     "How well the scores separate good crops from bad (0.5 is chance).", "rate"),
    ("precision", "Precision", "Precision",
     "Of the crops called good, how many really were.", "rate"),
    ("recall", "Recall", "Recall",
     "Of the good crops, how many were found.", "rate"),
    ("specificity", "Specificity", "Specificity",
     "Of the bad crops, how many were rejected.", "rate"),
    ("accuracy", "Accuracy", "Accuracy",
     "Share of calls that were right, computed from the confusion counts.", "rate"),
    ("Brier", "Brier", "Brier score",
     "Calibration error - lower is better.", "score"),
    ("ECE", "ECE", "Expected calibration error",
     "How far the confidences are from the real rates - lower is better.", "score"),
    ("MCC", "MCC", "Matthews correlation",
     "One number over all four confusion cells (-1 to 1, 0 is chance).", "score"),
    ("latency_p50_ms", "Latency p50", "Median latency",
     "Median time per image.", "ms"),
    ("throughput_img_s", "Throughput", "Throughput",
     "Images per second.", "img/s"),
    ("peak_VRAM_alloc_MiB", "Peak VRAM", "Peak allocated VRAM",
     "Highest GPU memory used.", "mib"),
)


def _confusion_counts(row):
    """TP/FP/FN/TN summed from the row's pooled matrix (or its sites)."""
    matrix = ((row.get("metrics") or {}).get("confusion_matrix")
              if isinstance(row, dict) else None)
    if not isinstance(matrix, dict):
        return None
    blocks = []
    pooled = matrix.get("pooled")
    if isinstance(pooled, dict):
        blocks = [pooled]
    elif isinstance(matrix.get("per_site"), dict):
        blocks = [counts for counts in matrix["per_site"].values()
                  if isinstance(counts, dict)]
    if not blocks:
        return None
    total = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    for counts in blocks:
        for key in total:
            value = number(counts.get(key))
            if value is not None:
                total[key] += int(value)
    return total if sum(total.values()) else None


def _accuracy(row):
    counts = _confusion_counts(row)
    if not counts:
        return None
    total = sum(counts.values())
    return (counts["TP"] + counts["TN"]) / total if total else None


def _metric_value(row, key):
    if key == "accuracy":
        return _accuracy(row)
    return number((row.get("metrics") or {}).get(key))


def _format_metric(value, unit):
    if value is None:
        return None
    if unit == "ms":
        return f"{value:.1f} ms"
    if unit == "img/s":
        return f"{value:.0f} img/s"
    if unit == "mib":
        return f"{value:,.0f} MiB"
    return f"{value:.3f}"


def model_metrics(rows):
    """Mean over seeds of every extra metric the rows record, formatted."""
    out = []
    for key, short, label, help_text, unit in EXTRA_METRICS:
        values = [value for value in (_metric_value(row, key) for row in rows)
                  if value is not None]
        centre = mean(values)
        text = _format_metric(centre, unit)
        if text is None:
            continue
        out.append({"id": key, "short": short, "label": label,
                    "help": help_text, "text": text, "value": centre})
    return out


def metrics_table(ranking_rows):
    """One row per ranked model, one column per metric that any model records."""
    columns = [{"id": key, "label": short, "help": help_text}
               for key, short, _label, help_text, _unit in EXTRA_METRICS
               if any(any(metric["id"] == key for metric in row.get("metrics") or [])
                      for row in ranking_rows or [])]
    rows = []
    for row in ranking_rows or []:
        by_id = {metric["id"]: metric["text"] for metric in row.get("metrics") or []}
        rows.append({
            "model": row["model"], "label": row["label"],
            "is_baseline": row["is_baseline"],
            "values": {column["id"]: by_id[column["id"]]
                       for column in columns if column["id"] in by_id},
        })
    return {"title": "Every metric per model", "columns": columns, "rows": rows,
            "note": ("Mean over the seeds each model ran; a metric no seed "
                     "recorded is left out, never shown as zero. Lower is better "
                     "for Brier and ECE.")}


def gate_failures(row):
    """The gate's own failure strings for a failed row, or None when it passed.

    Schema v2 of the results file gives every row a ``gate`` verdict
    (``{passed, failures, version}``). A row that failed is kept visible but
    never ranked - the harness's rule - and its reasons are shown verbatim.
    """
    gate = row.get("gate") if isinstance(row, dict) else None
    if not isinstance(gate, dict) or gate.get("passed") is not False:
        return None
    reasons = [str(item).strip() for item in gate.get("failures") or []
               if str(item).strip()]
    if not reasons and str(gate.get("reason") or "").strip():
        reasons = [str(gate["reason"]).strip()]
    return reasons or ["The gate failed without a recorded reason."]


def failed_models(rows, baseline_model=None):
    """Gate-failed models, kept visible with their reasons, grouped by model."""
    grouped = {}
    order = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        reasons = gate_failures(row)
        if reasons is None:
            continue
        model = str(row.get("model") or "model")
        table = str(row.get("table") or "primary")
        key = (model, table)
        if key not in grouped:
            grouped[key] = {"model": model, "table": table, "reasons": [],
                            "seeds": []}
            order.append(key)
        entry = grouped[key]
        for reason in reasons:
            if reason not in entry["reasons"]:
                entry["reasons"].append(reason)
        if row.get("seed") is not None:
            entry["seeds"].append(str(row["seed"]))
    out = []
    for key in order:
        entry = grouped[key]
        count = len(entry["seeds"])
        out.append({
            "model": entry["model"], "table": entry["table"],
            "tag": "Failed", "tone": "error",
            "label": _plain_label(entry, entry["model"] == baseline_model),
            "reasons": entry["reasons"],
            "seed_count": count,
            "seeds_text": (None if not count else
                           "1 seed" if count == 1 else f"{count} seeds"),
        })
    return sorted(out, key=lambda item: (item["table"] != "primary", item["model"]))


def _plain_label(row, is_baseline):
    if is_baseline:
        return "Baseline"
    label = str(row.get("label") or "").strip()
    if label.startswith("secondary:"):
        label = label[len("secondary:"):].strip()
    if not label or label == "candidate":
        return "Candidate"
    return label[:1].upper() + label[1:]


def rank_models(rows, baseline_model=None):
    """One entry per (model, table), mean AP over its seeds, best first.

    Rows without a numeric AP are skipped (a model with no score is never
    ranked as zero). The baseline flag comes from the model name the results
    file names, exactly like ``classifier.load_results`` labels its rows.
    """
    groups = {}
    order = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if gate_failures(row) is not None:
            continue  # a gate-failed row is never ranked
        ap = _seed_ap(row)
        if ap is None:
            continue
        key = (str(row.get("model") or "model"), str(row.get("table") or "primary"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)
    out = []
    for model, table in order:
        group = groups[(model, table)]
        is_baseline = (model == baseline_model and
                       any(str(r.get("label") or "").startswith("current baseline")
                           or model == baseline_model for r in group))
        summary = _summary(group, is_baseline and table == "primary")
        summary.update({
            "model": model,
            "table": table,
            "label": _plain_label(group[0], is_baseline),
            "tone": "baseline" if is_baseline else "",
        })
        out.append(summary)
    out.sort(key=lambda item: (-(item["ap_mean"] or 0.0),
                               item["table"] != "primary", item["model"]))
    return out


def _ranking_row(entry, baseline_ap):
    ap = entry["ap_mean"]
    delta = None if entry["is_baseline"] or baseline_ap is None else ap - baseline_ap
    delta = delta_view(delta)
    return {
        "model": entry["model"],
        "label": entry["label"],
        "is_baseline": entry["is_baseline"],
        "tone": entry["tone"],
        "ap_text": score(ap),
        "spread_text": spread_text(ap, entry["ap_min"], entry["ap_max"]),
        "seed_count": entry["seed_count"],
        "seeds_text": ("1 seed" if entry["seed_count"] == 1
                       else f"{entry['seed_count']} seeds"),
        "seed_rows": entry["seed_rows"],
        "seed_rows_text": entry["seed_rows_text"],
        "delta": delta,
        "delta_text": delta["text"] if delta else None,
        "delta_word": delta["word"] if delta else ("reference" if entry["is_baseline"] else None),
        "delta_tone": delta["tone"] if delta else "neutral",
        "sort": {
            "model": entry["model"].lower(),
            "ap": None if ap is None else round(ap, 6),
            "delta": None if delta is None else round(
                (ap - baseline_ap) if baseline_ap is not None else 0.0, 6),
        },
        "metrics": entry["metrics"],
        "bar_pct": percent(ap),
        "seed_dots": [{"left_pct": percent(row["ap_value"]), "label": row["ap"]}
                      for row in entry["seed_rows"]],
    }


def ap_scale():
    """The fixed 0-1 AP domain with its tick labels (the metric's real range)."""
    return {
        "min": 0.0, "max": 1.0,
        "ticks": [{"value": tick, "left_pct": round(tick * 100, 1),
                   "label": f"{tick:.2f}"} for tick in (0.0, 0.25, 0.5, 0.75, 1.0)],
    }


def ranking_chart(rows, cap=15):
    """The dot/bar chart: baseline pinned first, then the best ``cap`` models."""
    baseline = next((row for row in rows if row["is_baseline"]), None)
    rest = [row for row in rows if not row["is_baseline"]]
    shown_rest = rest[:cap]
    chart_rows = []
    if baseline is not None:
        chart_rows.append(dict(baseline, rank_label="baseline"))
    for index, row in enumerate(shown_rest, start=1):
        chart_rows.append(dict(row, rank_label=fmt.fmt_count(index)))
    return {
        "rows": chart_rows,
        "cap": cap,
        "hidden": len(rest) - len(shown_rest),
        "show_more_label": (f"Show all {len(rows)} models"
                            if len(rest) > len(shown_rest) else None),
        "question": "Average precision per model (higher is better)",
        "baseline_note": ("The baseline is pinned first and highlighted. The "
                          "dots are the individual seeds behind each mean."),
    }


def metric_columns(settings):
    """The comparison-settings checkboxes, labelled and explained."""
    help_text = {
        "AP_PR_AUC": "The ranking score (area under the precision-recall curve).",
        "AP_delta_vs_baseline": "The change in AP against the baseline.",
    }
    columns = []
    for name in (settings or {}).get("metric_columns") or list(help_text):
        columns.append({
            "id": name, "label": help_text.get(name, name.replace("_", " ")),
            "short": {"AP_PR_AUC": "AP (PR-AUC)",
                      "AP_delta_vs_baseline": "Delta AP vs baseline"}.get(name, name),
            "help": help_text.get(name, "Extra metric recorded by the results file."),
            "checked": True,
        })
    return columns


def _baseline_entry(ranked_primary, baseline_model):
    return next((entry for entry in ranked_primary
                 if entry["is_baseline"]), None) or next(
        (entry for entry in ranked_primary if entry["model"] == baseline_model), None)


@formatted
def results_page(result, settings=None, progress=None, now=None):
    """The whole Classifier Results view from the loaded results file."""
    now = now or datetime.now(timezone.utc).isoformat()
    if not result or not result.get("rows") or result.get("status") == "failed":
        return {
            "state": "empty",
            "title": "No scored model results yet",
            "empty": {
                "title": "No scored model results yet",
                "what": ("This page ranks the models the comparison harness "
                         "scored against the baseline, so you can see which "
                         "one is best."),
                "why": ("No results file with scored rows was found in the "
                        "classifier results folder."),
                "actions": [{"label": "See the Progress page",
                             "href": "/progress"}],
            },
            "metric_sentence": AP_SENTENCE,
            "settings": {},
        }
    baseline_model = (result.get("baseline") or {}).get("model")
    ranked = rank_models(result.get("rows") or [], baseline_model)
    primary = [entry for entry in ranked if entry["table"] == "primary"]
    secondary = [entry for entry in ranked if entry["table"] != "primary"]
    baseline = _baseline_entry(primary, baseline_model)
    baseline_ap = baseline["ap_mean"] if baseline else None
    primary_rows = [_ranking_row(entry, baseline_ap) for entry in primary]
    secondary_rows = [_ranking_row(entry, baseline_ap) for entry in secondary]
    chart = ranking_chart(primary_rows)
    model_count = len(primary)
    failed = failed_models(result.get("rows") or [], baseline_model)
    metric_table = metrics_table(primary_rows)
    in_flight = [{"model": str(row.get("model") or "run"),
                  "state": "in flight - not yet scored"}
                 for row in (result.get("rows") or [])
                 if isinstance(row, dict) and row.get("in_flight")]
    running = result.get("status") == "running"
    generated = _generated_at(result)
    source_path = result.get("source_path")
    split = str(result.get("split_id") or "")
    if model_count:
        headline = f"{model_count} models ranked by AP"
    elif failed:
        headline = "No model passed the adequacy gate"
    else:
        headline = "No model has a numeric AP yet"
    view = {
        "state": "running" if running else "data",
        "headline": headline,
        "subline": RESULTS_SUBLINE,
        "metric_sentence": AP_SENTENCE,
        "help_summary": AP_HELP_SUMMARY,
        "primary_title": PRIMARY_TITLE,
        "baseline": ({
            "model": baseline["model"],
            "ap_text": score(baseline["ap_mean"]),
            "label": "Baseline",
        } if baseline else None),
        "ranking": primary_rows,
        "secondary": secondary_rows,
        "secondary_title": "Tuned-head ablations",
        "secondary_note": RESULT_TABLE_NOTE,
        "chart": chart,
        "scale": ap_scale(),
        "metrics_table": metric_table,
        "failed": failed,
        "failed_title": "Failed the adequacy gate",
        "failed_note": ("Kept visible, not ranked: the comparison harness "
                        "excludes a row that fails the gate. The reasons are the "
                        "gate's own record."),
        "filter": {"label": "Find a model",
                   "placeholder": "model name",
                   "count_template": "{shown} of {total} models"},
        "columns": metric_columns(settings),
        "columns_title": "Metric columns",
        "settings_title": "Comparison settings",
        "in_flight": in_flight,
        "in_flight_label": "In flight - not yet scored",
        "progress": _progress_line(progress),
        "provenance": {
            "results_file": Path(source_path).name if source_path else None,
            "generated": _age(generated, now),
            "split": (f"grouped split {split[:8]}" if split else None),
            "estimator": _estimator_text(result.get("metric_estimators")),
            "source_label": "Results file",
        },
        "sources": {
            "score_files": [Path(p).name for p in
                            ((settings or {}).get("score_files") or [])],
            "curve_files": [Path(p).name for p in
                            ((settings or {}).get("curve_files") or [])],
            "baseline_label": (settings or {}).get("baseline_label"),
        },
        "note": ("Delta AP compares each model's mean AP with the baseline's "
                 "mean AP. A model without a numeric AP is omitted, never "
                 "shown as zero; a model that fails the adequacy gate is listed "
                 "separately with its reasons and never ranked."),
    }
    if running:
        view["running_note"] = ("The comparison is still running; scored rows "
                                "may still arrive.")
    return view


def _generated_at(result):
    """When the results file was generated: its own field, else the mtime."""
    result = result or {}
    generated = result.get("generated_at")
    source_path = result.get("source_path")
    if not generated and source_path:
        try:
            generated = datetime.fromtimestamp(
                Path(source_path).stat().st_mtime, timezone.utc).isoformat()
        except OSError:
            generated = None
    return generated


def _estimator_text(estimators):
    """The AP estimator's own name, in one line, from the results file."""
    if not isinstance(estimators, dict):
        return None
    for key in ("AP", "AP_PR_AUC"):
        entry = estimators.get(key)
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        equivalent = entry.get("sklearn_equivalent")
        if name:
            return (f"{name} · equivalent to {equivalent}"
                    if equivalent else str(name))
    return None


def _progress_line(progress):
    if not isinstance(progress, dict):
        return None
    status = progress.get("status")
    if status not in ("running", "complete", "failed"):
        return None
    words = {"running": "The comparison is running",
             "complete": "The comparison finished",
             "failed": "The comparison failed"}
    return {"status": status, "text": words[status]}


# --- Classifier Analysis -----------------------------------------------------

SERIES_TONES = ("accent", "violet", "emerald", "amber", "rose")


def analysis_models(rows, baseline_model=None):
    """One entry per model name, primary rows preferred, best mean AP first."""
    grouped = {}
    for row in rows or []:
        if not isinstance(row, dict) or _seed_ap(row) is None:
            continue
        if gate_failures(row) is not None:
            continue  # a gate-failed row is never explained as a valid result
        model = str(row.get("model") or "")
        if not model:
            continue
        grouped.setdefault(model, []).append(row)
    entries = []
    for model, group in grouped.items():
        primary = [row for row in group if row.get("table") == "primary"]
        chosen = primary or group
        values = [ap for ap in (_seed_ap(row) for row in chosen) if ap is not None]
        centre = mean(values)
        low, high = spread(values)
        entries.append({
            "model": model,
            "table": "primary" if primary else str(group[0].get("table") or ""),
            "label": model,
            "ap_mean": centre,
            "ap_text": score(centre),
            "spread_text": spread_text(centre, low, high),
            "seed_count": len(values),
            "seeds_text": ("1 seed" if len(values) == 1 else f"{len(values)} seeds"),
            "is_baseline": model == baseline_model,
        })
    # The ranked comparison is the primary table; tuned-head ablations stay
    # selectable but are listed after it and never claim a rank.
    entries.sort(key=lambda item: (item["table"] != "primary",
                                   -(item["ap_mean"] or 0.0), item["model"]))
    primary = [entry for entry in entries if entry["table"] == "primary"]
    for index, entry in enumerate(primary, start=1):
        entry["rank"] = index
        entry["rank_text"] = f"Rank {index} of {len(primary)} by mean AP"
        entry["label"] = entry["model"]
    for entry in entries[len(primary):]:
        entry["rank"] = None
        entry["rank_text"] = "Tuned ablation - not ranked"
        entry["label"] = f"{entry['model']} (tuned ablation)"
    return entries


def curve_points(payload, cap=200):
    """PR points as ``[[recall, precision], ...]``; malformed points are skipped.

    A dict item is read by name; a list item is ``[recall, precision]`` (the
    order the existing analysis renderer uses for arrays). Oversized curves are
    sampled deterministically, keeping the first and last point.
    """
    raw = payload.get("points") if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        return []
    points = []
    for item in raw:
        if isinstance(item, dict):
            pair = (item.get("recall"), item.get("precision"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            pair = (item[0], item[1])
        else:
            continue
        x, y = number(pair[0]), number(pair[1])
        if x is None or y is None:
            continue
        points.append([max(0.0, min(1.0, x)), max(0.0, min(1.0, y))])
    if len(points) > cap:
        n = len(points)
        points = [points[round(i * (n - 1) / (cap - 1))] for i in range(cap)]
    return points


def _model_entries(data, model):
    """``[(compound_key, payload)]`` for one model in any chart-data shape."""
    entries = []
    if isinstance(data, dict):
        for key, payload in data.items():
            if isinstance(key, str) and key.split("|")[0] == model:
                entries.append((key, payload))
    elif isinstance(data, list):
        for row in data:
            if isinstance(row, dict) and row.get("model") == model:
                entries.append((f"{row.get('model')}|{row.get('table')}|"
                                f"{row.get('seed')}", row))
    entries.sort(key=lambda item: item[0])
    return entries


def _matrix_counts(payload):
    """``[(name, {TP, FP, FN, TN})]`` for pooled then every recorded site."""
    if not isinstance(payload, dict):
        return []
    out = []
    pooled = payload.get("pooled")
    if isinstance(pooled, dict):
        out.append(("pooled", pooled))
    per_site = payload.get("per_site")
    if isinstance(per_site, dict):
        for site, counts in per_site.items():
            if isinstance(counts, dict):
                out.append((str(site), counts))
    return out


def _zero_matrix():
    return {"TP": 0, "FP": 0, "FN": 0, "TN": 0}


def _add_matrix(target, counts):
    for key in ("TP", "FP", "FN", "TN"):
        value = number(counts.get(key))
        if value is not None:
            target[key] += int(value)


def _matrix_view(name, counts):
    total = sum(counts.values())
    cells = []
    for key in ("TP", "FP", "FN", "TN"):
        share = (counts[key] / total * 100) if total else None
        cells.append({
            "key": key,
            "count": fmt.fmt_count(counts[key]),
            "share": None if share is None else f"{share:.1f}%",
        })
    return {"name": name, "cells": cells, "total": fmt.fmt_count(total),
            "total_label": "calls" if total else None}


def confusion_summary(entries):
    """Pooled and per-site matrices summed over seeds, plus the raw per seed."""
    pooled = _zero_matrix()
    sites = {}
    per_seed = []
    seen_seeds = set()
    for key, payload in entries:
        seed = str(key.split("|")[2]) if key.count("|") >= 2 else None
        groups = _matrix_counts(payload)
        if not groups:
            continue
        if seed is not None:
            seen_seeds.add(seed)
        for name, counts in groups:
            target = pooled if name == "pooled" else sites.setdefault(name, _zero_matrix())
            _add_matrix(target, counts)
        pooled_seed = next((dict(c) for n, c in groups if n == "pooled"), None)
        if seed is not None and pooled_seed is not None:
            per_seed.append({
                "seed": seed,
                "pooled": _matrix_view("Pooled", {k: int(number(pooled_seed.get(k)) or 0)
                                                  for k in pooled}),
            })
    blocks = [_matrix_view("Pooled over seeds", pooled)] if pooled != _zero_matrix() else []
    for site in sorted(sites):
        if sites[site] != _zero_matrix():
            blocks.append(_matrix_view(site, sites[site]))
    return {"blocks": blocks, "per_seed": per_seed,
            "seed_count": len(seen_seeds)}


def _metric_summary(entries, keys):
    """Mean/min/max of each named payload field over the given chart entries."""
    out = []
    for name, key, label, unit in keys:
        values = [number(payload.get(key)) for _, payload in entries
                  if isinstance(payload, dict)]
        values = [value for value in values if value is not None]
        centre = mean(values)
        low, high = spread(values)
        if centre is None:
            continue
        text = spread_text(centre, low, high, digits=2)
        out.append({"id": name, "label": label,
                    "value_text": f"{text} {unit}" if unit else text,
                    "mean": centre, "min": low, "max": high})
    return out


LATENCY_KEYS = (
    ("p50", "p50_ms", "p50 latency", "ms"),
    ("p90", "p90_ms", "p90 latency", "ms"),
    ("p99", "p99_ms", "p99 latency", "ms"),
    ("throughput", "throughput_img_s", "Throughput", "img/s"),
)
VRAM_KEYS = (
    ("alloc", "peak_allocated_MiB", "Peak allocated VRAM", "MiB"),
    ("reserved", "peak_reserved_MiB", "Peak reserved VRAM", "MiB"),
)


def _axis(label):
    return {"label": label, "min": 0.0, "max": 1.0,
            "ticks": [{"value": tick, "label": f"{tick:.1f}"}
                      for tick in (0.0, 0.25, 0.5, 0.75, 1.0)]}


def _vram_bar(entries):
    allocated = [number(payload.get("peak_allocated_MiB"))
                 for _, payload in entries if isinstance(payload, dict)]
    reserved = [number(payload.get("peak_reserved_MiB"))
                for _, payload in entries if isinstance(payload, dict)]
    allocated = [value for value in allocated if value is not None]
    reserved = [value for value in reserved if value is not None]
    if not allocated and not reserved:
        return None
    top = max((reserved or [0]) + (allocated or [0]) + [1])
    alloc_mean = mean(allocated)
    reserved_mean = mean(reserved)
    return {
        "alloc_pct": percent(alloc_mean or 0, 0, top),
        "reserved_pct": percent(reserved_mean or 0, 0, top),
        "alloc_text": (f"alloc {alloc_mean:.0f} MiB" if alloc_mean is not None else None),
        "reserved_text": (f"reserved {reserved_mean:.0f} MiB"
                          if reserved_mean is not None else None),
        "total_text": f"scale {top:.0f} MiB",
    }


@formatted
def analysis_page(result, model=None, now=None):
    """The whole Classifier Analysis view for one model, consolidated."""
    now = now or datetime.now(timezone.utc).isoformat()
    rows = (result or {}).get("rows") or []
    baseline_model = ((result or {}).get("baseline") or {}).get("model")
    models = analysis_models(rows, baseline_model)
    if not models:
        return {
            "state": "empty",
            "empty": {
                "title": "No chart data recorded yet",
                "what": ("This page explains one model: its precision-recall "
                         "curve, confusion counts, latency and memory, "
                         "averaged over the seeds it ran."),
                "why": "The results file has no scored rows with chart data.",
                "actions": [{"label": "See the results ranking",
                             "href": "/classifier/results"}],
            },
        }
    names = [entry["model"] for entry in models]
    selected = model if model in names else models[0]["model"]
    entry = next(item for item in models if item["model"] == selected)
    entries = {field: _model_entries((result or {}).get(field), selected)
               for field in ("pr_curves", "confusion_matrices", "latency", "vram")}

    pr_series = []
    for index, (key, payload) in enumerate(entries["pr_curves"]):
        seed = key.split("|")[2] if key.count("|") >= 2 else str(index + 1)
        points = curve_points(payload)
        if not points:
            continue
        pr_series.append({"label": f"Seed {seed}", "seed": seed,
                          "tone": SERIES_TONES[index % len(SERIES_TONES)],
                          "points": points, "count_label": f"{len(points)} points"})
    latency = _metric_summary(entries["latency"], LATENCY_KEYS)
    vram = _metric_summary(entries["vram"], VRAM_KEYS)
    confusion = confusion_summary(entries["confusion_matrices"])

    per_seed = []
    for row in sorted(confusion["per_seed"], key=lambda item: item["seed"]):
        seed = row["seed"]
        seed_latency = next((p for k, p in entries["latency"]
                             if k.endswith("|" + seed) and isinstance(p, dict)), {})
        seed_vram = next((p for k, p in entries["vram"]
                          if k.endswith("|" + seed) and isinstance(p, dict)), {})
        seed_ap = next((_seed_ap(r) for r in rows
                        if r.get("model") == selected and str(r.get("seed")) == seed), None)
        per_seed.append({
            "seed": seed,
            "ap_text": score(seed_ap),
            "matrix": row["pooled"],
            "latency_text": _seed_line(seed_latency, ("p50_ms", "p90_ms", "p99_ms"), "ms"),
            "vram_text": _seed_line(seed_vram, ("peak_allocated_MiB",), "MiB"),
        })

    baseline = next((item for item in models if item["is_baseline"]), None)
    why = None
    if entry["ap_mean"] is not None:
        why = f"Mean AP {score(entry['ap_mean'])}"
        if baseline and baseline["ap_mean"] is not None and not entry["is_baseline"]:
            delta = entry["ap_mean"] - baseline["ap_mean"]
            word = ("above" if delta > 0 else "below" if delta < 0 else "equal to")
            why += (f" - {abs(delta):.3f} {word} the baseline "
                    f"({score(baseline['ap_mean'])})")
        elif entry["is_baseline"]:
            why += " - this is the baseline every other model is compared with"
        why += "."

    return {
        "state": "data",
        "model_select": {"label": "Model", "value": selected,
                         "options": [{"value": item["model"],
                                      "label": item["label"],
                                      "selected": item["model"] == selected,
                                      "suffix": (f" - AP {item['ap_text']}"
                                                 if item["ap_text"] else "")}
                                     for item in models]},
        "header": {
            "model": selected,
            "title": selected,
            "rank_text": entry["rank_text"],
            "seeds_text": f"{entry['seeds_text']} · {entry['table']} table",
            "ap_text": entry["ap_text"],
            "spread_text": entry["spread_text"],
            "generated": _age(_generated_at(result), now),
            "baseline_text": ("This is the baseline"
                              if entry["is_baseline"] else
                              (f"Baseline {baseline['model']} · AP {baseline['ap_text']}"
                               if baseline and baseline["ap_text"] else None)),
        },
        "why": why,
        "pr": {
            "title": "Precision vs recall",
            "question": "How does precision fall as recall rises?",
            "x": _axis("Recall"),
            "y": _axis("Precision"),
            "series": pr_series,
            "legend": [{"label": series["label"], "tone": series["tone"]}
                       for series in pr_series],
            "placeholder": (None if pr_series else
                            "No PR curve was recorded for this model."),
            "note": ("One line per seed, shared axes; a higher line encloses "
                     "more area."),
        },
        "confusion": {
            "title": "Confusion counts",
            "question": "How many calls were right or wrong?",
            "blocks": confusion["blocks"],
            "seed_count": confusion["seed_count"],
            "note": ("Counts summed over the seeds; each cell also shows its "
                     "share of that block's calls."),
            "placeholder": (None if confusion["blocks"] else
                            "No confusion matrix was recorded for this model."),
        },
        "latency": {
            "title": "Latency and throughput",
            "question": "How fast is one image?",
            "rows": latency,
            "note": "Mean over the seeds, with the min-max range when seeds differ.",
            "placeholder": (None if latency else
                            "No latency was recorded for this model."),
        },
        "vram": {
            "title": "Peak memory",
            "question": "How much GPU memory does it need?",
            "rows": vram,
            "bar": _vram_bar(entries["vram"]),
            "note": ("Allocator footprint, not the fit criterion; mean over "
                     "the seeds."),
            "placeholder": (None if vram else
                            "No memory measurement was recorded for this model."),
        },
        "per_seed": {
            "title": "Per-seed detail",
            "summary": f"Show each of the {len(per_seed)} seeds separately",
            "rows": per_seed,
            "note": ("The default view above aggregates these; nothing is "
                     "hidden, it is one click away."),
        },
    }


def _seed_line(payload, keys, unit):
    parts = []
    for key in keys:
        value = number((payload or {}).get(key))
        if value is not None:
            parts.append(f"{value:.2f} {unit}")
    return " · ".join(parts) if parts else None


# --- the read-only loaders the endpoints call --------------------------------

def classifier_settings():
    from dashboard import settings
    return settings.get_settings("classifier")

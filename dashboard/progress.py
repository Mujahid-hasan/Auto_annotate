"""The Progress page view: five charts first, every other dial on demand.

Progress tells one story in five beats, in this order:

1. *How far along is the run?*      -> overall progress bar (state)
2. *How often are bad crops accepted?* -> false-accept rate per arm (quality)
3. *How often are good crops rejected?* -> false-reject rate per arm (quality)
4. *Are errors piling up?*          -> cumulative errors / quarantined (health)
5. *Is it slowing down?*            -> cumulative latency p50/p95 (health)

Everything that used to be drawn unconditionally (every metric x arm x column)
is built here as a drill-down catalog and only rendered when the user asks for
it. This module is pure formatting and aggregation over the existing snapshots
(``state.progress_from_file`` rows, ``metrics.load_curve`` rows,
``metrics.load_scores`` points): no I/O. Unknown values are **omitted**, never
rendered as ``null`` / ``NaN`` / ``not_measured``; a chart with fewer than two
points becomes a plain placeholder instead of a one-point dial.
"""

from __future__ import annotations

import math
import re

from dashboard import format as fmt
from dashboard.charts import progress_segments

# The column the report carries forward (twins-allowed matches Phase 2;
# strict is documented as the pessimistic check). Other columns stay in the
# drill-down.
PRIMARY_COLUMN = "twins-allowed"

# metric -> (short label, question in plain words)
METRICS = (
    ("false_accept", "False accept", "How often are bad crops accepted?"),
    ("false_reject", "False reject", "How often are good crops rejected?"),
    ("touches", "Touches", "How often is a crop flagged for review?"),
)
METRIC_LABELS = {key: label for key, label, _ in METRICS}
METRIC_QUESTIONS = {key: question for key, _, question in METRICS}

# Series tones are token names; the renderer binds them to var(--<tone>).
TONES = ("accent", "violet", "emerald", "amber", "rose", "dim")

DRILLDOWN_CAP = 12


# --- small numeric helpers --------------------------------------------------

def _num(value):
    """A finite float, or None (never a bool, never a string)."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _row_count(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def row_errors(row):
    """Tile errors in one annotation row (same rule as state.progress_snapshot)."""
    count = _row_count(row.get("n_bad_status"))
    if (row.get("error") or row.get("status") == "error") and not count:
        count += 1
    return count


def row_quarantine(row):
    """Quarantined replies in one annotation row."""
    replies = row.get("bad_replies")
    return len(replies) if isinstance(replies, list) else 0


def row_latency(row):
    """Per-frame latency in seconds from either recorded field, or None."""
    for key in ("latency_s", "seconds"):
        value = _num(row.get(key))
        if value is not None:
            return value
    return None


def percentile(values, fraction):
    """Linear-interpolated percentile, the same rule state.progress_snapshot uses."""
    numbers = sorted(_num(v) for v in values if _num(v) is not None)
    if not numbers:
        return None
    if len(numbers) == 1:
        return round(numbers[0], 4)
    position = (len(numbers) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(numbers) - 1)
    return round(numbers[low] + (numbers[high] - numbers[low]) * (position - low), 4)


# --- labels ----------------------------------------------------------------

def arm_label(arm):
    """``arm-a`` -> ``Arm A``; ``baseline-always-good`` -> ``Baseline: always good``."""
    text = str(arm or "").strip()
    if not text:
        return "Unknown arm"
    match = re.fullmatch(r"arm-([a-z0-9]+)", text)
    if match:
        return f"Arm {match.group(1).upper()}"
    if text.startswith("baseline-"):
        return "Baseline: " + text[len("baseline-"):].replace("-", " ")
    return text.replace("-", " ").replace("_", " ").capitalize()


def column_label(column):
    text = str(column or "").strip()
    if not text:
        return "Unknown column"
    return text.replace("-", " ").replace("_", " ").capitalize()


def source_label(key):
    """``crop-verification/telehandler`` -> ``Telehandler`` (plain words, no path)."""
    tail = str(key or "").rstrip("/").split("/")[-1]
    words = tail.replace("_", " ").replace("-", " ").strip()
    return words[:1].upper() + words[1:] if words else "Source"


def _pct(fraction):
    """Axis/tooltip percentage without a trailing .0: 0.02 -> ``2%``, 0.025 -> ``2.5%``."""
    text = f"{fraction * 100:.1f}"
    if text.endswith(".0"):
        text = text[:-2]
    return f"{text}%"


def _seconds(value):
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{text} s"


def _rate(value):
    """Tokens per second in plain words, or None when not measured."""
    number = _num(value)
    if number is None or number < 0:
        return None
    text = f"{number:.1f}".rstrip("0").rstrip(".")
    return f"{text} tok/s"


def _nice_ticks(high, target=4):
    """Round tick values from 0 to at least ``high`` (1/2/2.5/5 x 10^k steps)."""
    high = _num(high) or 0
    if high <= 0:
        return [0.0]
    raw = high / target
    magnitude = 10 ** math.floor(math.log10(raw))
    step = None
    for multiple in (1, 2, 2.5, 5, 10):
        if multiple * magnitude >= raw:
            step = multiple * magnitude
            break
    top = math.ceil(high / step) * step
    ticks, value = [], 0.0
    while value <= top + step / 2:
        ticks.append(round(value, 10))
        value += step
    return ticks


def _threshold_ticks(high):
    ticks = [0.0, 0.25, 0.5, 0.75, 1.0]
    return [t for t in ticks if t <= high + 1e-9] or [0.0]


# --- chart builders --------------------------------------------------------

def _line_chart(chart_id, order, question, caption, x_label, x_min, x_max,
                x_ticks, x_formatter, y_label, y_ticks, y_formatter, series,
                refs=(), note=None):
    chart = {
        "id": chart_id, "order": order, "kind": "line",
        "question": question, "caption": caption,
        "x": {"label": x_label, "min": x_min, "max": x_max,
              "ticks": [{"value": v, "label": x_formatter(v)}
                        for v in x_ticks if x_min <= v <= x_max + 1e-9]},
        "y": {"label": y_label, "min": 0,
              "max": y_ticks[-1] if y_ticks else 0,
              "ticks": [{"value": v, "label": y_formatter(v)} for v in y_ticks]},
        "series": series,
        "refs": list(refs),
        "legend": [{"label": s["label"], "tone": s["tone"]} for s in series],
    }
    if note:
        chart["note"] = note
    return chart


def _placeholder(chart_id, order, question, note, caption=None):
    view = {"id": chart_id, "order": order, "question": question,
            "placeholder": "Not enough data yet", "note": note}
    if caption:
        view["caption"] = caption
    return view


def _assign_tones(series):
    for index, item in enumerate(series):
        item.setdefault("tone", TONES[index % len(TONES)])
    return series


def _dedupe_series_points(points):
    """Keep one point per x, sorted, dropping non-finite entries."""
    seen, out = set(), []
    for point in sorted(points, key=lambda p: p["x"]):
        if point["x"] in seen:
            continue
        seen.add(point["x"])
        out.append(point)
    return out


# --- question 1: overall progress ------------------------------------------

def overall_chart(progress):
    """One bar: done / in flight (when reported) / remaining, with ETA and rate."""
    progress = progress or {}
    done = _num(progress.get("done"))
    planned = _num(progress.get("planned"))
    if done is None or planned is None or planned <= 0:
        return _placeholder("overall", 1, "How far along is the run?",
                            "No planned frame count is configured, so there is nothing to measure against.")
    in_flight = _num(progress.get("in_flight")) or 0.0
    segments = progress_segments(done, planned, in_flight)
    labels = {"done": "Done", "in_flight": "In flight", "remaining": "Remaining"}
    tips = {"done": f"{fmt.fmt_count(done)} frames done",
            "in_flight": f"{fmt.fmt_count(in_flight)} frames in flight",
            "remaining": f"{fmt.fmt_count(max(planned - done - in_flight, 0))} frames remaining"}
    tones = {"done": "accent", "in_flight": "amber", "remaining": "edge"}
    shown = []
    for segment in segments:
        if segment["value"] <= 0:
            continue
        shown.append({"kind": segment["kind"], "label": labels[segment["kind"]],
                      "value": segment["value"],
                      "percent": round(100 * segment["value"] / planned, 1),
                      "tone": tones[segment["kind"]],
                      "tip": tips[segment["kind"]]})
    pct = round(100 * done / planned)
    caption = (f"{fmt.fmt_count(done)} of {fmt.fmt_count(planned)} frames done "
               f"({pct}%)")
    eta = fmt.fmt_eta(progress.get("eta_s"))
    rate = _rate(progress.get("tokens_per_s"))
    if eta:
        caption += f" · ETA {eta}"
    if rate:
        caption += f" · {rate}"
    return {
        "id": "overall", "order": 1, "kind": "bar",
        "question": "How far along is the run?",
        "caption": caption,
        "total_label": f"{fmt.fmt_count(done)} / {fmt.fmt_count(planned)} frames",
        "segments": shown,
        "legend": [{"label": s["label"], "tone": s["tone"]} for s in shown],
    }


# --- question 4: errors over frames ---------------------------------------

def error_chart(rows):
    """Cumulative tile errors and quarantined replies by frame (counts).

    The annotation log records no per-row timestamps, so the x axis is the
    frame sequence - the honest axis for the data that exists. When the two
    cumulative series are identical they are drawn once with a shared label.
    """
    rows = [row for row in (rows or []) if isinstance(row, dict)]
    if len(rows) < 2:
        return _placeholder("errors", 4, "Are errors piling up?",
                            "Fewer than two processed frames are recorded.")
    errors, quarantined = [], []
    total_errors = total_quarantined = 0
    for index, row in enumerate(rows, start=1):
        total_errors += row_errors(row)
        total_quarantined += row_quarantine(row)
        errors.append({"x": index, "y": total_errors,
                       "tip": f"Frame {fmt.fmt_count(index)} · {fmt.fmt_count(total_errors)} errors"})
        quarantined.append({"x": index, "y": total_quarantined,
                            "tip": f"Frame {fmt.fmt_count(index)} · {fmt.fmt_count(total_quarantined)} quarantined"})

    identical = ([p["y"] for p in errors] == [p["y"] for p in quarantined])
    if identical:
        series = [{"label": "Errors / quarantined", "tone": "rose",
                   "points": [{"x": p["x"], "y": p["y"],
                               "tip": f"Frame {fmt.fmt_count(p['x'])} · {fmt.fmt_count(p['y'])} errors / quarantined"}
                              for p in errors]}]
    else:
        series = _assign_tones([
            {"label": "Errors", "points": errors},
            {"label": "Quarantined", "points": quarantined}])
    top = max(max(p["y"] for p in s["points"]) for s in series) or 1
    ticks = _nice_ticks(top)
    return _line_chart(
        "errors", 4, "Are errors piling up?",
        "Cumulative count by processed frame", "Frame", 0, len(rows),
        _nice_ticks(len(rows)), fmt.fmt_count, "Count", ticks,
        lambda v: fmt.fmt_count(v), series)


# --- question 5: latency over frames -------------------------------------

def latency_chart(rows):
    """Cumulative p50/p95 of the per-frame latencies, or an honest placeholder."""
    rows = [row for row in (rows or []) if isinstance(row, dict)]
    samples = [(index, row_latency(row))
               for index, row in enumerate(rows, start=1)]
    samples = [(index, value) for index, value in samples if value is not None]
    if len(samples) < 2:
        return _placeholder("latency", 5, "Is it slowing down?",
                            "Latency p50 / p95 are not recorded in the annotation log yet.")
    values, p50, p95 = [], [], []
    for index, value in samples:
        values.append(value)
        median = percentile(values, 0.5)
        high = percentile(values, 0.95)
        p50.append({"x": index, "y": median,
                    "tip": f"Frame {fmt.fmt_count(index)} · p50 {fmt.fmt_latency(median)}"})
        p95.append({"x": index, "y": high,
                    "tip": f"Frame {fmt.fmt_count(index)} · p95 {fmt.fmt_latency(high)}"})
    identical = [p["y"] for p in p50] == [p["y"] for p in p95]
    if identical:
        series = [{"label": "p50 / p95", "tone": "accent",
                   "points": [{"x": p["x"], "y": p["y"],
                               "tip": f"Frame {fmt.fmt_count(p['x'])} · p50/p95 {fmt.fmt_latency(p['y'])}"}
                              for p in p50]}]
    else:
        series = _assign_tones([
            {"label": "p50", "points": p50},
            {"label": "p95", "points": p95}])
    top = max(max(p["y"] for p in s["points"]) for s in series) or 1
    ticks = _nice_ticks(top)
    return _line_chart(
        "latency", 5, "Is it slowing down?",
        "Cumulative p50 / p95 by processed frame", "Frame", 0, len(rows),
        _nice_ticks(len(rows)), fmt.fmt_count, "Latency", ticks,
        lambda v: _seconds(v), series)


# --- summary strip and provenance -----------------------------------------

def summary_items(progress):
    """The fact row: formatted, known values only (never a null placeholder)."""
    progress = progress or {}
    items = []
    done, planned = _num(progress.get("done")), _num(progress.get("planned"))
    if done is not None and planned is not None:
        items.append({"key": "Frames", "value": f"{fmt.fmt_count(done)} / {fmt.fmt_count(planned)}"})
    elif done is not None:
        items.append({"key": "Frames", "value": fmt.fmt_count(done)})
    tokens = fmt.fmt_compact(progress.get("tokens"))
    if tokens is not None:
        items.append({"key": "Tokens", "value": tokens})
    for key, label in (("latency_p50", "Latency p50"), ("latency_p95", "Latency p95")):
        value = fmt.fmt_latency(progress.get(key))
        if value is not None:
            items.append({"key": label, "value": value})
    for key, label in (("errors", "Errors"), ("quarantine", "Quarantined")):
        value = fmt.fmt_count(progress.get(key))
        if value is not None:
            items.append({"key": label, "value": value})
    tiles_ok, tiles_expected = _num(progress.get("tiles_ok")), _num(progress.get("tiles_expected"))
    if tiles_expected is not None and tiles_expected > 0 and tiles_ok is not None:
        items.append({"key": "Tiles", "value":
                      f"{fmt.fmt_count(tiles_ok)} / {fmt.fmt_count(tiles_expected)}"})
    eta = fmt.fmt_eta(progress.get("eta_s"))
    if eta is not None:
        items.append({"key": "ETA", "value": eta})
    return items


def provenance_line(progress, now_ts=None):
    """Plain words about freshness and what the log can and cannot measure."""
    progress = progress or {}
    done = _num(progress.get("done"))
    if not done:
        return "No frames read yet - waiting for the annotation log to record its first frame."
    parts = []
    age = fmt.fmt_age(progress.get("last_write"), now_ts)
    if age:
        parts.append(f"Updated {age}")
    parts.append(f"{fmt.fmt_count(done)} frames read")
    frame = progress.get("last_frame")
    if frame:
        parts.append(f"Latest frame {str(frame).replace(chr(92), '/').rsplit('/', 1)[-1]}")
    rate = _rate(progress.get("tokens_per_s"))
    if rate:
        parts.append(f"Throughput {rate}")
    else:
        parts.append("No per-frame timestamps, so throughput and ETA are unavailable")
    return " · ".join(parts)


def build_progress_view(rows, progress, now_ts=None):
    """Everything the page renders from the live annotation log."""
    charts = [overall_chart(progress), error_chart(rows), latency_chart(rows)]
    return {"summary": summary_items(progress),
            "provenance": provenance_line(progress, now_ts),
            "charts": [chart for chart in charts if chart]}


# --- questions 2-3 and the drill-down -------------------------------------

def decision_lines(score_points):
    """Reference lines the backend actually names (decision_<n>pct dials).

    The decision bar is a 1% false-accept limit; the dial path carries the
    number, so nothing is hardcoded beyond the path grammar. No false-reject
    limit exists in the data, so none is invented.
    """
    for point in score_points or []:
        path = str(point.get("path") or "")
        match = re.search(r"/dial/decision_(\d+(?:\.\d+)?)pct/false_accept$", path)
        if match:
            percent = float(match.group(1))
            return [{"value": percent / 100, "label": f"{_pct(percent / 100)} false-accept limit"}]
    return []


def _quality_series(curves_by_source, metric, column):
    series = []
    for source in sorted(curves_by_source):
        groups = {}
        for row in curves_by_source[source] or []:
            if not isinstance(row, dict):
                continue
            arm = str(row.get("arm") or "").strip()
            if not arm or arm.startswith("baseline"):
                continue
            if str(row.get("column") or "").strip() != column:
                continue
            groups.setdefault(arm, []).append(row)
        for arm in sorted(groups, key=_arm_sort_key):
            points, band = [], []
            for row in groups[arm]:
                x = _num(row.get("threshold"))
                y = _num(row.get(f"{metric}_rate"))
                if x is None or y is None:
                    continue
                lo = _num(row.get(f"{metric}_wilson_lo"))
                hi = _num(row.get(f"{metric}_wilson_hi"))
                numerator = _num(row.get(f"{metric}_num"))
                denominator = _num(row.get(f"{metric}_den"))
                tip = f"Threshold {_pct(x)} · {_pct(y)}"
                if lo is not None and hi is not None:
                    tip += f" ({_pct(lo)}–{_pct(hi)})"
                if numerator is not None and denominator is not None:
                    tip += f" · {fmt.fmt_count(numerator)} of {fmt.fmt_count(denominator)}"
                point = {"x": x, "y": y, "tip": tip}
                if lo is not None and hi is not None:
                    point["lo"], point["hi"] = lo, hi
                    band.append({"x": x, "lo": lo, "hi": hi})
                points.append(point)
            points = _dedupe_series_points(points)
            if len(points) < 2:
                continue
            series.append({"label": f"{arm_label(arm)} · {source_label(source)}",
                           "points": points, "band": band})
    return _assign_tones(series)


def _arm_sort_key(arm):
    match = re.fullmatch(r"arm-([a-z0-9]+)", arm or "")
    if match:
        return (0, match.group(1))
    return (1, str(arm))


def quality_chart(chart_id, order, metric, curves_by_source, refs=()):
    """One rate chart for one metric: a series per arm, Wilson band included."""
    series = _quality_series(curves_by_source, metric, PRIMARY_COLUMN)
    question = METRIC_QUESTIONS[metric]
    if not series:
        return _placeholder(chart_id, order, question,
                            f"No {METRIC_LABELS[metric].lower()} curve with two or more "
                            f"points is recorded for the {PRIMARY_COLUMN.replace('-', ' ')} column.")
    high = max(max(p["y"] for p in s["points"]) for s in series)
    if refs:
        high = max(high, max(r["value"] for r in refs))
    ticks = _nice_ticks(high)
    highest_x = max(max(p["x"] for p in s["points"]) for s in series)
    return _line_chart(
        chart_id, order, question,
        f"{METRIC_LABELS[metric]} rate per arm · {column_label(PRIMARY_COLUMN)} · Wilson 95% band",
        "Score threshold", 0, max(highest_x, 1.0), _threshold_ticks(highest_x),
        _pct, f"{METRIC_LABELS[metric]} rate", ticks, _pct, series, refs=refs)


def _drilldown_chart(metric, arm, column, source, rows):
    """One full chart for a single metric x arm x column x source."""
    groups = [row for row in rows or []
              if isinstance(row, dict)
              and str(row.get("arm") or "").strip() == arm
              and str(row.get("column") or "").strip() == column]
    series = _quality_series({source: groups}, metric, column)
    context = f"{arm_label(arm)} · {column_label(column)} · {source_label(source)}"
    question = METRIC_QUESTIONS[metric]
    if not series:
        return _placeholder(f"{source}|{metric}|{arm}|{column}", 0, question,
                            f"{context} · fewer than two recorded points")
    high = max(max(p["y"] for p in s["points"]) for s in series)
    ticks = _nice_ticks(high)
    highest_x = max(max(p["x"] for p in s["points"]) for s in series)
    chart = _line_chart(f"{source}|{metric}|{arm}|{column}", 0, question, context,
                        "Score threshold", 0, max(highest_x, 1.0),
                        _threshold_ticks(highest_x), _pct,
                        f"{METRIC_LABELS[metric]} rate", ticks, _pct, series)
    return chart


def chart_signature(chart):
    """Identical plotted data (line and band) -> identical signature."""
    if not chart or chart.get("placeholder"):
        return None
    parts = []
    for series in chart.get("series", []):
        for point in series.get("points", []):
            parts.append((round(point["x"], 6), round(point["y"], 6),
                          round(point.get("lo", -1), 6), round(point.get("hi", -1), 6)))
    return tuple(parts)


def drilldown_entries(curves_by_source):
    """Every metric x arm x column x source, deduped, real charts before placeholders."""
    entries = []
    for source in sorted(curves_by_source):
        rows = curves_by_source[source] or []
        combos = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            arm = str(row.get("arm") or "").strip()
            column = str(row.get("column") or "").strip()
            if arm and column:
                combos.add((arm, column))
        for metric, label, _ in METRICS:
            for arm, column in sorted(combos, key=lambda pair: (_arm_sort_key(pair[0]), pair[1])):
                chart = _drilldown_chart(metric, arm, column, source, rows)
                entries.append({
                    "id": f"{source}|{metric}|{arm}|{column}",
                    "metric": metric, "arm": arm, "column": column, "source": source,
                    "label": f"{label} · {arm_label(arm)} · {column_label(column)} · {source_label(source)}",
                    "chart": chart,
                })
    return dedupe_entries(entries)


def dedupe_entries(entries):
    """Drop later entries whose plotted data repeats an earlier one.

    The surviving chart's caption names the arms it stands for, so deduping
    never hides which arm a curve belongs to.
    """
    seen, out = {}, []
    for entry in entries:
        signature = chart_signature(entry.get("chart"))
        if signature is not None:
            if signature in seen:
                kept = seen[signature]
                kept["chart"]["caption"] += f" · same curve as {arm_label(entry['arm'])}"
                continue
            seen[signature] = entry
        out.append(entry)
    return sorted(out, key=lambda entry: (
        0 if not entry["chart"].get("placeholder") else 1,
        [key for key, _, _ in METRICS].index(entry["metric"]),
        _arm_sort_key(entry["arm"]), entry["column"], entry["source"]))


def drilldown_filters(entries):
    """Filter options that exist in the catalog, in a stable human order."""
    metrics, arms, columns = [], [], []
    for entry in entries:
        if entry["metric"] not in metrics:
            metrics.append(entry["metric"])
        if entry["arm"] not in arms:
            arms.append(entry["arm"])
        if entry["column"] not in columns:
            columns.append(entry["column"])
    metrics.sort(key=lambda key: [m for m, _, _ in METRICS].index(key))
    arms.sort(key=_arm_sort_key)
    columns.sort(key=lambda c: (c != PRIMARY_COLUMN, c))
    return {
        "metric": [{"value": key, "label": METRIC_LABELS[key]} for key in metrics],
        "arm": [{"value": arm, "label": arm_label(arm)} for arm in arms],
        "column": [{"value": column, "label": column_label(column)} for column in columns],
    }


def build_curve_view(curves_by_source, score_points=()):
    """The two quality charts plus the on-demand drill-down catalog."""
    refs = decision_lines(score_points)
    curves = curves_by_source or {}
    entries = drilldown_entries(curves)
    return {
        "charts": [
            quality_chart("false-accept", 2, "false_accept", curves, refs),
            quality_chart("false-reject", 3, "false_reject", curves),
        ],
        "drilldown": {
            "filters": drilldown_filters(entries),
            "entries": entries,
            "cap": DRILLDOWN_CAP,
        },
    }

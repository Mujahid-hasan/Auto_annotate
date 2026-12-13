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
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dashboard import config, format as fmt, gpu_strip, operators, runs
from dashboard.charts import progress_segments

# The owner's clock: Bangladesh, UTC+6, no DST. Every absolute time this page
# prints is converted to it and labelled with the zone; stored/log times stay
# UTC and relative ages ("25 d ago") are zone-free.
LOCAL_UTC_OFFSET_HOURS = 6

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
    rate = fmt.fmt_tokens_per_s(_num(progress.get("tokens_per_s")))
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
        return None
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
        lambda v: fmt.fmt_seconds(v), series)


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
    """Plain words about what was read; freshness is the banner's job."""
    progress = progress or {}
    done = _num(progress.get("done"))
    if not done:
        return "No frames read yet - waiting for the annotation log to record its first frame."
    parts = []
    parts.append(f"{fmt.fmt_count(done)} frames read")
    frame = progress.get("last_frame")
    if frame:
        parts.append(f"Latest frame {str(frame).replace(chr(92), '/').rsplit('/', 1)[-1]}")
    rate = fmt.fmt_tokens_per_s(_num(progress.get("tokens_per_s")))
    if rate:
        parts.append(f"Throughput {rate}")
    return " · ".join(parts)


def build_progress_view(rows, progress, now_ts=None):
    """What the main surface renders from the annotation log.

    The errors chart is diagnosis of one run and lives in that run's detail
    (``build_runs_view``); the latency panel is a single text line until
    latencies are recorded - an empty chart frame is not a chart.
    """
    latency = latency_chart(rows)
    charts = [overall_chart(progress)]
    if latency:
        charts.append(latency)
    view = {"summary": summary_items(progress),
            "freshness": freshness_view(progress, now_ts),
            "provenance": provenance_line(progress, now_ts),
            "charts": charts}
    if not latency:
        view["latency_note"] = ("Latency p50 / p95: not recorded - the "
                                "annotation log has no per-frame timestamps yet.")
    return view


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
            return [{"value": percent / 100, "label": f"{fmt.fmt_pct_short(percent / 100)} false-accept limit"}]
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
                tip = f"Threshold {fmt.fmt_pct_short(x)} · {fmt.fmt_pct_short(y)}"
                if lo is not None and hi is not None:
                    tip += f" ({fmt.fmt_pct_short(lo)}–{fmt.fmt_pct_short(hi)})"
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
        fmt.fmt_pct_short, f"{METRIC_LABELS[metric]} rate", ticks, fmt.fmt_pct_short, series, refs=refs)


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
                        _threshold_ticks(highest_x), fmt.fmt_pct_short,
                        f"{METRIC_LABELS[metric]} rate", ticks, fmt.fmt_pct_short, series)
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


def reference_sources(recorded, now_ts=None):
    """Named sources of the reference curves, with their recorded time and age.

    ``recorded`` maps a curve source key to the file's recorded write time (the
    file is the only timestamp this data has); nothing is assumed when a
    source has none.
    """
    sources = []
    for key in sorted(recorded or {}):
        moment = fmt.parse_ts(recorded[key])
        if moment is None:
            continue
        stamp = moment.isoformat()
        sources.append({"key": key, "label": source_label(key),
                        "recorded": stamp,
                        "date_text": run_date_text(moment),
                        "age_text": fmt.fmt_age(stamp, now_ts)})
    sources.sort(key=lambda item: item["recorded"])
    return sources


def reference_view(sources, now_ts=None):
    """The reference section's heading: which runs, recorded when, how old."""
    if not sources:
        return None
    newest = max(sources, key=lambda item: item["recorded"])
    age_s = _age_seconds(newest["recorded"], now_ts)
    stale = age_s is None or age_s > config.STALL_SECONDS
    text = " · ".join(
        f"{item['label']} recorded {item['date_text']}"
        + (f" ({item['age_text']})" if item.get("age_text") else "")
        for item in sources)
    return {"title": "Crop verification curves",
            "badge": "REFERENCE",
            "stale": stale,
            "age_text": newest.get("age_text"),
            "text": (text + " - reference data from completed runs, "
                     "not live progress.")}


def _reference_scope(reference):
    """The short line under one reference chart: badge text + age + not live."""
    age = reference.get("age_text")
    if reference.get("stale"):
        text = f"{age} · not live progress" if age else "age not recorded · not live progress"
    else:
        text = f"recorded {age}" if age else "recorded just now"
    return {"badge": reference.get("badge") or "REFERENCE",
            "stale": bool(reference.get("stale")), "text": text}


def build_curve_view(curves_by_source, score_points=(), now_ts=None, recorded=None):
    """The two reference quality charts, their provenance, and the drill-down.

    ``recorded`` names when each curve source was written; each chart then
    states how old its data is, so an old curve can never read as live.
    """
    refs = decision_lines(score_points)
    curves = curves_by_source or {}
    entries = drilldown_entries(curves)
    reference = reference_view(reference_sources(recorded, now_ts), now_ts)
    charts = [
        quality_chart("false-accept", 2, "false_accept", curves, refs),
        quality_chart("false-reject", 3, "false_reject", curves),
    ]
    if reference:
        for chart in charts:
            chart["reference"] = _reference_scope(reference)
    view = {
        "charts": charts,
        "drilldown": {
            "filters": drilldown_filters(entries),
            "entries": entries,
            "cap": DRILLDOWN_CAP,
        },
    }
    if reference:
        view["reference"] = reference
    return view


# --- freshness: is this page live or is it old? ----------------------------
#
# The owner could not tell live progress from 23-day-old data: freshness is a
# state of the whole page, so it is a banner (badge word + age headline +
# absolute time + what the reader should conclude), never one muted sentence.
# The threshold is the backend's own stall rule (config.STALL_SECONDS), the
# same one state.active_job uses, so the page and the job state cannot disagree.

def _age_seconds(timestamp, now_ts=None):
    parsed = fmt.parse_ts(timestamp)
    reference = fmt.parse_ts(now_ts) if now_ts else None
    if parsed is None or reference is None:
        return None
    return round((reference - parsed).total_seconds(), 1)


def utc_label(timestamp):
    """``2026-11-17T18:56:21+00:00`` -> ``2026-11-17 18:56 UTC`` (one absolute time)."""
    parsed = fmt.parse_ts(timestamp)
    return parsed.strftime("%Y-%m-%d %H:%M UTC") if parsed else None


def _log_subject(progress):
    """The dataset folder the annotation log lives in (``annotation/<name>/``)."""
    source = str((progress or {}).get("source") or "").replace("\\", "/")
    parts = [part for part in source.split("/") if part]
    for index, part in enumerate(parts[:-1]):
        if part.lower() == "annotation" and index + 1 < len(parts) - 1:
            return parts[index + 1]
    return None


def annotation_run_label(progress):
    """``Annotation run · Telehandler`` - the run the annotation block belongs to."""
    subject = _log_subject(progress)
    return "Annotation run" + (f" · {source_label(subject)}" if subject else "")


def freshness_view(progress, now_ts=None, stall_seconds=None):
    """The stale/live banner for the annotation progress snapshot.

    ``stale`` when the backend already flagged the snapshot stalled or the last
    write is older than the stall threshold, ``live`` when it is inside it, and
    ``unknown`` when no timestamp was recorded - never "live" without proof.
    The headline names the run it describes: a banner without a run is read as
    the state of the whole page, including the live classifier block.
    """
    progress = progress or {}
    threshold = config.STALL_SECONDS if stall_seconds is None else stall_seconds
    last = progress.get("last_write")
    age_s = _age_seconds(last, now_ts)
    age = fmt.fmt_age(last, now_ts)
    when = utc_label(last)
    label = annotation_run_label(progress)
    if last and (progress.get("stalled") is True
                 or (age_s is not None and age_s > threshold)):
        banner = {"state": "stale", "badge": "STALE",
                  "headline": (f"STALE - {label} · last data "
                               f"{age or 'at an unknown time'}"),
                  "detail": ("Nothing has arrived since. The annotation numbers "
                             "below are the last recorded values, not live progress.")}
    elif last and age_s is not None and age_s <= threshold:
        banner = {"state": "live", "badge": "LIVE",
                  "headline": f"Live - {label} · updated {age}",
                  "detail": ("The log is advancing; the annotation numbers below "
                             "update as frames arrive.")}
    else:
        banner = {"state": "unknown", "badge": "NO TIMESTAMP",
                  "headline": (f"Freshness unknown - {label} · "
                               "no timestamp was recorded"),
                  "detail": ("The log records no last-write time, so these "
                             "annotation numbers cannot be called live.")}
    banner["run"] = {"label": label}
    local_when = local_label(last)
    if when:
        banner["when"] = (f"Last write {local_when} ({when})" if local_when
                          else f"Last write {when}")
    return banner


# --- operational facts: a value, or the reason it is missing ---------------
#
# Every fact the owner asked for is one row: either a real value or an explicit
# "not recorded" with the source that lacks it. A reason is a sentence, never a
# blank and never a zero standing in for an unknown.

def _fact(key, value=None, reason=None, tone=None):
    row = {"key": key}
    if value is not None:
        row["value"] = value
    else:
        row["reason"] = reason or "not recorded"
    if tone:
        row["tone"] = tone
    return row


def _mib_text(mib):
    """MiB -> ``512 MiB`` below one GiB, ``24.0 GiB`` above (never ``0.0 GiB``)."""
    mib = _num(mib)
    if mib is None or mib < 0:
        return None
    if mib < 1024:
        return f"{mib:,.0f} MiB"
    return f"{gpu_strip.gib(mib)} GiB"


def hardware_summary(samples, now_ts=None):
    """Latest stored hardware state from the GPU sample rows, or None.

    ``samples`` are ``operators.history`` rows (``{ts, host, gpus, error}``).
    The newest sample sets the sample age; the newest sample **with GPU rows**
    provides the cards, so a failed probe never erases the last real
    measurement - it is labelled with its own age instead. Occupancy is
    ``operators.is_occupied``, the rule the GPU selection guard uses.
    """
    rows = []
    for sample in samples or []:
        if not isinstance(sample, dict):
            continue
        ts = fmt.parse_ts(sample.get("ts"))
        if ts is None:
            continue
        rows.append((ts, sample))
    if not rows:
        return None
    rows.sort(key=lambda item: item[0])
    newest_ts, _newest = rows[-1]
    latest_by_host, latest_gpu_by_host = {}, {}
    for ts, sample in rows:
        host = str(sample.get("host") or "host")
        latest_by_host[host] = (ts, sample)
        cards = sample.get("gpus")
        if isinstance(cards, list) and cards:
            latest_gpu_by_host[host] = (ts, sample)
    summary = {"sample_age": fmt.fmt_age(newest_ts.isoformat(), now_ts),
               "state": "unavailable"}
    ram_used, ram_total, ram_hosts = [], [], []
    for host, (ts, sample) in sorted(latest_by_host.items()):
        used = _num(sample.get("ram_used_mb"))
        total = _num(sample.get("ram_total_mb"))
        if used is not None and total is not None and total > 0:
            ram_used.append(used)
            ram_total.append(total)
            ram_hosts.append(host)
    if ram_used:
        summary.update({
            "ram_used_text": fmt.fmt_bytes(sum(ram_used) * 1024 * 1024),
            "ram_total_text": fmt.fmt_bytes(sum(ram_total) * 1024 * 1024),
            "ram_hosts": ram_hosts,
        })
        summary["ram_text"] = (f"{summary['ram_used_text']} of "
                               f"{summary['ram_total_text']} used")
    if not latest_gpu_by_host:
        summary["note"] = "No stored hardware sample recorded GPU rows."
        return summary
    # The newest sample with GPU rows is the only one whose age can be stated
    # for the cards; older hosts are on the Compute page, never mixed in here.
    gpu_host, (gpu_ts, gpu_sample) = max(latest_gpu_by_host.items(),
                                        key=lambda item: item[1][0])
    gpu_age = fmt.fmt_age(gpu_ts.isoformat(), now_ts)
    cards = [card for card in gpu_sample.get("gpus") or []
             if isinstance(card, dict)]
    used = [_num(c.get("used_mib", c.get("mib"))) for c in cards]
    total = [_num(c.get("total_mib")) for c in cards]
    utils = [_num(c.get("util_pct")) for c in cards]
    temps = [_num(c.get("temp_c")) for c in cards]
    used_sum = sum(v for v in used if v is not None)
    total_sum = sum(v for v in total if v is not None)
    known_used = any(v is not None for v in used)
    known_total = any(v is not None for v in total)
    summary.update({
        "state": "measured",
        "hosts_text": gpu_host,
        "gpu_host": gpu_host,
        "gpu_age": gpu_age,
        "gpu_count": len(cards),
        "in_use": sum(1 for card in cards if operators.is_occupied(card)),
    })
    if known_used and known_total and total_sum > 0:
        summary["vram_used_mib"] = used_sum
        summary["vram_total_mib"] = total_sum
        summary["vram_text"] = (f"{_mib_text(used_sum)} of "
                                f"{gpu_strip.gib(total_sum)} GiB used")
    util = max((v for v in utils if v is not None), default=None)
    if util is not None:
        summary["util_text"] = f"{util:.0f}%"
    temp = max((v for v in temps if v is not None), default=None)
    if temp is not None:
        summary["temp_text"] = f"{round(temp)}°C"
    if newest_ts > gpu_ts:
        summary["note"] = ("The newest hardware sample recorded no GPU rows; "
                           "the last sample with GPUs is shown.")
    return summary


def _gpu_fact_rows(hardware):
    """The three hardware fact rows: GPUs in use, VRAM used, RAM used."""
    hardware = hardware or {}
    age = hardware.get("gpu_age")
    host = hardware.get("gpu_host")
    where = f"{host} · " if host else ""
    tone = "warning" if hardware.get("state") == "unavailable" else None
    gpu_value = None
    if hardware.get("gpu_count"):
        gpu_value = (f"{where}{hardware.get('in_use', 0)} of "
                     f"{hardware['gpu_count']} cards in use" +
                     (f" · sampled {age}" if age else ""))
    vram_value = None
    if hardware.get("vram_text"):
        vram_value = (f"{where}{hardware['vram_text']}" +
                      (f" · sampled {age}" if age else ""))
    return [
        _fact("GPUs in use", gpu_value,
              reason="No stored hardware sample recorded GPU rows.", tone=tone),
        _fact("VRAM used", vram_value,
              reason="No stored hardware sample recorded GPU memory.", tone=tone),
        _fact("RAM used", hardware.get("ram_text"),
              reason=("The stored hardware samples record GPU memory only; "
                      "no RAM sample exists for this run.")),
    ]


def annotation_facts(progress, hardware=None, now_ts=None):
    """The owner's fact list for the annotation run: value or explicit reason."""
    progress = progress or {}
    facts = []
    elapsed = _num(progress.get("elapsed_s"))
    facts.append(_fact(
        "Elapsed runtime",
        (runs.duration_label(elapsed) if elapsed is not None else None),
        reason=("The annotation log records no start time or per-frame "
                "timestamps.")))
    eta = fmt.fmt_eta(progress.get("eta_s"))
    facts.append(_fact(
        "Estimated finish", (f"in {eta}" if eta else None),
        reason="ETA needs per-frame timestamps; the log records none."))
    rate = fmt.fmt_tokens_per_s(_num(progress.get("tokens_per_s")))
    facts.append(_fact(
        "Throughput", rate,
        reason=("Throughput needs per-frame timestamps; the log records "
                "none.")))
    facts.append(_fact(
        "Epoch",
        reason=("Not applicable - annotation is not epoch-based; the "
                "classifier comparison run below records epochs.")))
    facts.append(_fact(
        "Last update", fmt.fmt_age(progress.get("last_write"), now_ts),
        reason="The annotation log records no timestamp."))
    facts.extend(_gpu_fact_rows(hardware))
    return facts


def _span_seconds(start, end):
    first, last = fmt.parse_ts(start), fmt.parse_ts(end)
    if first is None or last is None or last < first:
        return None
    return round((last - first).total_seconds(), 1)


def classifier_facts(entry_progress, now_ts=None, hardware=None, elapsed=None):
    """The same fact list for one classifier comparison run.

    ``hardware`` is the run's own hardware summary (from its hardware.jsonl)
    when one was recorded; ``elapsed`` lets an active run report time since its
    start instead of only the recorded start-update span. With no progress file
    at all (an in-flight attempt before its first fetch) each missing fact says
    exactly that instead of implying a file that recorded nothing.
    """
    data = entry_progress or {}
    unpublished = ("No progress file is published yet."
                   if not data else None)
    started = data.get("started_at")
    updated = data.get("updated_at") or data.get("last_update_at")
    if elapsed is None:
        elapsed = _span_seconds(started, updated)
    facts = [_fact("Elapsed runtime",
                   runs.duration_label(elapsed) if elapsed is not None else None,
                   reason="The progress file records no start or update time.")]
    eta = classifier_eta(data, now_ts=now_ts)
    eta_text = fmt.fmt_eta(eta.get("seconds")) if eta.get("seconds") is not None else None
    eta_value = None
    if eta_text:
        eta_value = (f"in {eta_text}" + (" (estimate from the average rate)"
                                         if eta.get("estimated") else ""))
    facts.append(_fact(
        "Estimated finish", eta_value,
        reason=("The progress file records no numeric ETA."
                if eta.get("reason") is None else
                f"No ETA - {eta['reason']}.")))
    metrics = data.get("current_metrics") if isinstance(data.get("current_metrics"), dict) else {}
    rate_text = classifier_throughput(data, elapsed)
    facts.append(_fact("Throughput", rate_text,
                       reason="No recorded work count to derive a rate."))
    epoch, epochs = _num(data.get("current_epoch")), _num(data.get("epochs_total"))
    facts.append(_fact(
        "Epoch",
        (f"{fmt.fmt_count(epoch)} of {fmt.fmt_count(epochs)}"
         if epoch is not None and epochs is not None else None),
        reason=unpublished or "The progress file records no epoch."))
    per_step = classifier_time_per_step(data, elapsed)
    facts.append(_fact(
        "Time per epoch",
        (f"about {runs.duration_label(per_step)} per epoch step"
         if per_step is not None else None),
        reason=unpublished or "No recorded epoch steps and elapsed time to average."))
    facts.append(_fact(
        "Last update", fmt.fmt_age(updated, now_ts),
        reason=unpublished or "The progress file records no update time."))
    device = data.get("cuda_cudnn_versions")
    device_text = None
    if isinstance(device, dict):
        name = device.get("gpu")
        index = device.get("device_index")
        if name:
            device_text = (f"not recorded - the file names the device it ran "
                           f"on: {name}" +
                           (f" (device {index})" if index is not None else ""))
    hardware = hardware or {}
    gpu_value = None
    if hardware.get("gpu_count"):
        where = f"{hardware['gpu_host']} · " if hardware.get("gpu_host") else ""
        gpu_value = (f"{where}{hardware.get('in_use', 0)} of "
                     f"{hardware['gpu_count']} cards in use" +
                     (f" · sampled {hardware['gpu_age']}"
                      if hardware.get("gpu_age") else ""))
    elif device_text:
        gpu_value = None
    facts.append(_fact("GPUs in use", gpu_value,
                       reason=device_text or "not recorded"))
    vram = hardware.get("vram_text")
    if vram:
        vram_text = (f"{hardware['gpu_host']} · {vram}" if hardware.get("gpu_host")
                     else vram) + (f" · sampled {hardware['gpu_age']}"
                                   if hardware.get("gpu_age") else "")
    else:
        peak = _mib_text(_num(metrics.get("peak_VRAM_alloc_MiB")))
        vram_text = f"{peak} peak allocated (current model)" if peak else None
    facts.append(_fact(
        "VRAM used", vram_text,
        reason=unpublished or "The progress file records no VRAM for the current model."))
    facts.append(_fact(
        "RAM used", hardware.get("ram_text"),
        reason=unpublished or "The progress file records no RAM sample."))
    return facts


# --- live progress: one run's state, bar, elapsed, ETA and throughput ------
#
# The owner could not see a progress bar or the current job's status. Every
# rule below reads only fields a run really records (progress.json counters and
# timestamps, the attempt's sampler/release files, hardware.jsonl) and either
# produces a number or an explicit reason. Nothing is estimated from a wall
# clock when the data is stale, and a half-written file never becomes 0%.

CLASSIFIER_STAGE_LABELS = {
    "train": "training", "training": "training", "fit": "training",
    "latency": "latency measurement", "score": "scoring", "scoring": "scoring",
    "eval": "evaluation", "evaluate": "evaluation", "gate": "gate check",
}


def classifier_stage_label(stage):
    """``latency`` -> ``latency measurement``; an unknown stage is shown as-is."""
    text = str(stage or "").strip()
    if not text:
        return None
    return CLASSIFIER_STAGE_LABELS.get(text.lower(), text.replace("_", " "))


def classifier_steps(data):
    """``(done, total)`` epoch steps from seeds x epochs, or ``(None, None)``.

    One epoch step is one epoch of one seed. The harness records
    ``seeds_completed`` / ``seeds_total`` and ``current_epoch`` /
    ``epochs_total``, so the fraction is arithmetic on recorded fields. A
    complete run is exactly total/total even when the last counters lag.
    """
    data = data or {}
    epochs = _num(data.get("epochs_total"))
    seeds = _num(data.get("seeds_total"))
    epoch = _num(data.get("current_epoch"))
    seed = _num(data.get("seeds_completed"))
    complete = str(data.get("status") or "") == "complete"
    if epochs and seeds and epochs > 0 and seeds > 0:
        total = epochs * seeds
        done = total if complete else (seed or 0) * epochs + (epoch or 0)
        return int(max(0, min(done, total))), int(total)
    if seeds and seed is not None and seeds > 0:
        done = seeds if complete else seed
        return int(max(0, min(done, seeds))), int(seeds)
    return None, None


def classifier_time_per_step(data, elapsed_s=None):
    """Average seconds per epoch step, or None when it cannot be averaged.

    Elapsed time divided by completed epoch steps: a measured average, not a
    per-epoch timestamp (the progress file records none).
    """
    done, _total = classifier_steps(data)
    elapsed = _num(elapsed_s)
    if not done or elapsed is None or elapsed <= 0:
        return None
    return round(elapsed / done, 1)


def _span(start, end):
    first, last = fmt.parse_ts(start), fmt.parse_ts(end)
    if first is None or last is None or last < first:
        return None
    return round((last - first).total_seconds(), 1)


def _epoch_iso(seconds):
    """Epoch seconds -> ISO UTC (the shape every other timestamp has)."""
    value = _num(seconds)
    if value is None or value <= 0:
        return None
    from datetime import datetime, timezone
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def classifier_elapsed(data, active=False, now_ts=None, started_fallback=None):
    """Seconds the run has lasted, and how it was measured, or ``(None, reason)``.

    An active run is measured to *now* (it is still going); a finished one keeps
    its recorded start-to-update span. ``started_fallback`` is the attempt's
    sampler time, used only when the progress file records no start - and named
    as such, because a sampler start is not the harness's own start time.
    """
    data = data or {}
    own_start = data.get("started_at")
    started = own_start or started_fallback
    updated = data.get("updated_at") or data.get("last_update_at")
    if started is None:
        return None, "no start time is recorded"
    if active:
        span = _span(started, now_ts or updated)
        if span is None:
            return None, "no usable start time"
        return span, ("since start" if own_start else "since the sampler started")
    span = _span(started, updated)
    return (span, "recorded span") if span is not None else (
        None, "no recorded update time to end the span")


def classifier_eta(data, now_ts=None, stall_seconds=None, started_fallback=None):
    """``{"seconds": n}`` or ``{"reason": sentence}`` - never a guessed number.

    A recorded numeric ETA wins; otherwise the measured rate (done / elapsed)
    projects the remaining epoch steps and the result is marked
    ``estimated``. Nothing is projected from stale data: a last update older
    than the stall threshold is named as the reason instead.
    """
    data = data or {}
    status = str(data.get("status") or "")
    if status in ("complete", "failed"):
        return {"reason": "the run is finished"}
    updated = data.get("updated_at") or data.get("last_update_at")
    threshold = config.STALL_SECONDS if stall_seconds is None else stall_seconds
    if updated:
        age_s = _age_seconds(updated, now_ts)
        if age_s is not None and age_s > threshold:
            return {"reason": f"the progress data is stale ({fmt.fmt_age(updated, now_ts)})"}
    recorded = _num(data.get("eta_s"))
    if recorded is None:
        recorded = _num(data.get("eta"))
    if recorded is not None and recorded >= 0:
        return {"seconds": recorded}
    done, total = classifier_steps(data)
    if done is None or not total:
        return {"reason": "no recorded work counters yet"}
    if total <= done:
        return {"reason": "the recorded counters show no remaining work to time"}
    started = data.get("started_at") or started_fallback
    span = _span(started, updated)
    if not span or span <= 0 or not done:
        return {"reason": "no recorded start and update time to measure a rate"}
    return {"seconds": round(span * (total - done) / done, 1), "estimated": True}


def classifier_throughput(data, elapsed_s=None):
    """A rate the run really recorded, or one derived from done / elapsed."""
    data = data or {}
    metrics = data.get("current_metrics") if isinstance(data.get("current_metrics"), dict) else {}
    images = _num(metrics.get("throughput_img_s"))
    if images is not None and images >= 0:
        return f"{fmt.fmt_count(round(images))} img/s (recorded)"
    seeds = _num(data.get("seeds_completed"))
    if elapsed_s and elapsed_s > 0 and seeds:
        per_hour = seeds / (elapsed_s / 3600)
        return (f"{fmt.fmt_count(seeds)} seeds in {runs.duration_label(elapsed_s)} "
                f"(about {fmt.fmt_count(round(per_hour))} seeds/h)")
    done, _ = classifier_steps(data)
    if elapsed_s and elapsed_s > 0 and done:
        per_hour = done / (elapsed_s / 3600)
        return (f"about {fmt.fmt_count(round(per_hour))} epoch steps/h "
                f"({runs.duration_label(elapsed_s)})")
    return None


def progress_bar(done, total, text=None, detail=None, tone="accent"):
    """A determinate bar payload, or None when done/total is not a real pair."""
    done, total = _num(done), _num(total)
    if done is None or total is None or total <= 0:
        return None
    bar = {"percent": max(0, min(100, round(100 * done / total))),
           "indeterminate": False, "tone": tone}
    if text:
        bar["text"] = text
    if detail:
        bar["detail"] = detail
    return bar


def indeterminate_bar(text, tone="amber"):
    """A bar for a run that is in flight but has published no percentage."""
    return {"indeterminate": True, "text": text, "tone": tone}


def _attempt_of(item):
    """Accept a discovered attempt or a bare progress payload."""
    item = item if isinstance(item, dict) else {}
    if isinstance(item.get("progress"), dict) or "sampler" in item or "files" in item:
        return item
    return {"progress": item, "hardware": [], "class": item.get("class")}


def attempt_state(attempt, now_ts=None, stall_seconds=None):
    """The state word of one run attempt, from recorded files only.

    ``active`` means "running or in flight now", the only thing the page may
    count as a current run. A sampler without a release proof is in flight even
    when its progress file has not been fetched yet (that is the harness's real
    write order); a progress file that has stopped advancing is *Stalled*, not
    live, however its last status reads. ``short`` is the one-line evidence for
    the state (or absent when the state needs none).
    """
    attempt = attempt or {}
    state = _attempt_state(attempt, now_ts, stall_seconds)
    data = attempt.get("progress") if isinstance(attempt.get("progress"), dict) else {}
    short = _state_short(state, attempt, data)
    if short:
        state["short"] = short
    return state


def _state_short(state, attempt, data):
    """One evidence line for a state word, or None when the word says it all."""
    word = state.get("word")
    if word == "Running":
        if state.get("data_state") == "unpublished":
            return "in flight - no release proof"
        if state.get("data_state") == "stale":
            return "in flight - progress not advancing"
        return None
    if word == "Released":
        release = attempt.get("release") if isinstance(attempt.get("release"), dict) else {}
        reason = release.get("exit_reason")
        return ("ended without a progress file"
                + (f" (exit reason {reason})" if reason else ""))
    if word == "Unverified":
        return "no verified release proof"
    if word == "Stalled":
        return "progress not advancing"
    if word == "Unknown":
        return "progress file unreadable" if data.get("malformed") else "no state recorded"
    return None


def _attempt_state(attempt, now_ts=None, stall_seconds=None):
    """The recorded state of one attempt (see attempt_state)."""
    attempt = attempt or {}
    data = attempt.get("progress") if isinstance(attempt.get("progress"), dict) else {}
    status = str(data.get("status") or "")
    updated = data.get("updated_at") or data.get("last_update_at")
    age_s = _age_seconds(updated, now_ts) if updated else None
    threshold = config.STALL_SECONDS if stall_seconds is None else stall_seconds
    stale = age_s is not None and age_s > threshold
    in_flight = bool(attempt.get("sampler")) and not attempt.get("release")
    age_text = fmt.fmt_age(updated, now_ts) if updated else fmt.fmt_age(
        _epoch_iso(attempt.get("mtime")), now_ts)
    malformed = bool(data.get("malformed"))
    if in_flight:
        if not data or malformed:
            return {"word": "Running", "tone": "live", "active": True,
                    "data_state": "unpublished", "age_text": age_text,
                    "detail": ("The sampler is recorded and no release proof exists; "
                               "the harness publishes progress when it fetches artifacts.")}
        if stale:
            return {"word": "Running", "tone": "live", "active": True,
                    "data_state": "stale", "age_text": age_text,
                    "detail": ("The attempt is in flight but its progress file has "
                               f"not advanced for {age_text or 'an unknown time'}.")}
        return {"word": "Running", "tone": "live", "active": True,
                "data_state": "live", "age_text": age_text, "detail": ""}
    if malformed:
        # A half-written file is not a failed run: nothing can be read from it.
        return {"word": "Unknown", "tone": "neutral", "active": False,
                "data_state": "unknown", "age_text": age_text,
                "detail": ("The progress file is malformed or still being written; "
                           "no run state can be read from it.")}
    if status == "running":
        if stale:
            return {"word": "Stalled", "tone": "warning", "active": False,
                    "data_state": "stale", "age_text": age_text,
                    "detail": (f"The file says running, but it has not advanced for "
                               f"{age_text or 'an unknown time'}.")}
        return {"word": "Running", "tone": "live", "active": True,
                "data_state": "live" if updated else "unknown",
                "age_text": age_text, "detail": ""}
    if status == "complete":
        return {"word": "Complete", "tone": "ok", "active": False,
                "data_state": "stale" if stale else "live",
                "age_text": age_text, "detail": ""}
    if status == "failed":
        return {"word": "Failed", "tone": "error", "active": False,
                "data_state": "stale" if stale else "live",
                "age_text": age_text, "detail": ""}
    release = attempt.get("release") if isinstance(attempt.get("release"), dict) else None
    if release and release.get("sampler_stopped") is False:
        # The release file exists but says the sampler was not confirmed gone:
        # claiming "stopped" would be a claim the evidence does not support.
        return {"word": "Unverified", "tone": "warning", "active": False,
                "data_state": "unknown", "age_text": age_text,
                "detail": ("A release proof was written, but the remote sampler "
                           "was not confirmed gone - the attempt may still be "
                           "running.")}
    if attempt.get("release"):
        reason = release.get("exit_reason") if release else None
        detail = "A release proof exists but no progress file was recorded."
        if reason:
            detail += f" Recorded exit reason: {reason}."
        return {"word": "Released", "tone": "neutral", "active": False,
                "data_state": "unknown", "age_text": age_text,
                "detail": detail}
    return {"word": "Unknown", "tone": "neutral", "active": False,
            "data_state": "unknown", "age_text": age_text,
            "detail": "No status is recorded."}


# --- run selector: every run the dashboard can identify --------------------
#
# The owner asked whether several runs at once can be handled. The backend
# tracks ONE annotation job (runner lock + one progress log); classifier
# comparison runs are separate writers, one per run out-dir, possibly in
# another checkout. The selector lists what really exists, each entry with its
# own state, bar, metrics and facts, and states the concurrency it can prove.

STATUS_LEGEND = (
    "Running: an attempt is in flight (sampler recorded, no release proof) or "
    "its progress is fresh · Stalled: the last update is past the stall "
    "threshold · Complete / Failed: the progress file's own status · Released: "
    "the attempt ended without a progress file · Succeeded / Cancelled / "
    "Stale: the audit-log run status")


def _progress_block(done, planned, unit="frames"):
    done = _num(done)
    planned = _num(planned)
    if done is None and planned is None:
        return None
    if done is not None and planned is not None and planned > 0:
        return {"done": int(done), "planned": int(planned),
                "pct": max(0, min(100, round(100 * done / planned))),
                "text": (f"{fmt.fmt_count(done)} of {fmt.fmt_count(planned)} "
                         f"{unit}")}
    if done is not None:
        return {"done": int(done), "text": f"{fmt.fmt_count(done)} {unit}"}
    return None


def annotation_run_entry(progress, hardware=None, now_ts=None, rows=None):
    """The live annotation run: one entry with its own progress, facts, charts.

    ``rows`` are the annotation log rows; when given, the errors chart (which
    no longer earns a place on the main surface) is carried as this run's
    detail chart.
    """
    progress = progress or {}
    freshness = freshness_view(progress, now_ts)
    status = {"stale": {"word": "Stalled", "tone": "warning"},
              "live": {"word": "Running", "tone": "live"},
              "unknown": {"word": "Unknown", "tone": "neutral"}}[freshness["state"]]
    block = _progress_block(progress.get("done"), progress.get("planned"))
    elapsed = _num(progress.get("elapsed_s"))
    eta = fmt.fmt_eta(progress.get("eta_s"))
    subject = _log_subject(progress)
    entry = {
        "id": "annotation",
        "name": runs.run_name_for("Annotation",
                                  last=local_moment(progress.get("last_write"))),
        "source": "Live annotation log",
        "source_tone": "accent",
        "family": {"id": f"annotation:{subject or 'log'}",
                   "kind": "Annotation",
                   "subject": source_label(subject) if subject else None},
        "attempt_label": "annotation log",
        "status": status,
        "active": freshness["state"] == "live",
        "data_state": freshness["state"],
        "data_ts": progress.get("last_write"),
        "age_text": fmt.fmt_age(progress.get("last_write"), now_ts),
        "task_text": "Whole-frame annotation",
        "model_text": "Model not recorded in the annotation log",
        "window": ({"end": progress.get("last_write")}
                   if progress.get("last_write") else None),
        "window_text": (f"Last data {fmt.fmt_age(progress.get('last_write'), now_ts)}"
                        if fmt.parse_ts(progress.get("last_write"))
                        else "No timestamp recorded"),
        "progress": block,
        "counters_text": block["text"] if block else None,
        "bar": (progress_bar(progress.get("done"), progress.get("planned"),
                             block["text"], tone="accent")
                if block and block.get("pct") is not None else None),
        "elapsed_text": (f"Elapsed {runs.duration_label(elapsed)}" if elapsed is not None
                         else "Elapsed not recorded - the annotation log records no start time"),
        "eta_text": (f"ETA {eta}" if eta else
                     "ETA not computable - the annotation log records no per-frame timestamps"),
        "started_text": "Start not recorded",
        "duration_text": duration_text(
            elapsed, active=freshness["state"] == "live", finished=False),
        "facts": annotation_facts(progress, hardware, now_ts),
        "facts_label": "Recorded for this run",
    }
    if rows is not None:
        errors = error_chart(rows)
        if errors and not errors.get("placeholder"):
            entry["charts"] = [errors]
    return entry


CLASSIFIER_METRICS = (
    ("AP", "AP"), ("F1", "F1"), ("ROC_AUC", "ROC AUC"),
    ("balanced_accuracy", "Bal. acc."), ("precision", "Precision"),
    ("recall", "Recall"), ("specificity", "Specificity"),
    ("Brier", "Brier"), ("ECE", "ECE"),
)


def _classifier_subject(progress):
    name = str(progress.get("class") or "").strip()
    if name:
        return name
    source = progress.get("source_path")
    return source and source.replace("\\", "/").rstrip("/").split("/")[-2] or None


def _attempt_label(attempt):
    """A short unique label for one attempt, or None when nothing is recorded.

    The harness can reuse a ``run_id`` across attempts, so a run id alone is not
    an identity. A ``runs/<name>`` archive directory is the readable identity;
    a snapshot with no such directory keeps its run id plus a hash prefix.
    """
    for source in attempt.get("sources") or []:
        parts = Path(str(source)).parts
        if "runs" in parts:
            # The last "runs" component is the archive directory
            # (a root may itself be called .../runs).
            index = len(parts) - 1 - parts[::-1].index("runs")
            if index + 1 < len(parts):
                return parts[index + 1]
    run_id = attempt.get("run_id")
    sha = ((attempt.get("progress") or {}).get("source_sha256") or "")
    if run_id and sha:
        return f"{run_id[:8]}-{sha[:6]}"
    return run_id


def _sampler_ts(attempt):
    """The sampler file's write time as an ISO timestamp (a recorded start)."""
    mtime = _num(attempt.get("mtime"))
    if mtime is None or mtime <= 0:
        return None
    from datetime import datetime, timezone
    return datetime.fromtimestamp(mtime, timezone.utc).isoformat()


def classifier_run_entry(item, now_ts=None):
    """One classifier comparison run attempt: state, bar, times, facts.

    ``item`` is a discovered attempt (classifier.run_attempts) or a bare
    progress payload (the older shape, still accepted). Two runs of the same
    class stay two entries with their own id, state and bar.
    """
    attempt = _attempt_of(item)
    data = attempt.get("progress") if isinstance(attempt.get("progress"), dict) else {}
    subject = attempt.get("class") or _classifier_subject(data)
    run_id = attempt.get("run_id")
    state = attempt_state(attempt, now_ts)
    sampler_ts = _sampler_ts(attempt) if attempt.get("sampler") else None
    own_start = fmt.parse_ts(data.get("started_at"))
    started = own_start or fmt.parse_ts(sampler_ts)
    started_basis = "progress" if own_start else ("sampler" if started else None)
    version = data.get("version") or data.get("run_version")
    metrics = data.get("current_metrics") if isinstance(data.get("current_metrics"), dict) else {}
    metric_rows = []
    for key, label in CLASSIFIER_METRICS:
        value = _num(metrics.get(key))
        if value is None:
            continue
        digits = 3 if abs(value) < 10 else 1
        metric_rows.append({"key": label, "value": f"{value:.{digits}f}"})
    hardware = hardware_summary(attempt.get("hardware") or [], now_ts)
    elapsed, elapsed_basis = classifier_elapsed(
        data, state["active"], now_ts, started_fallback=sampler_ts)
    eta = classifier_eta(data, now_ts, started_fallback=sampler_ts)
    done, total = classifier_steps(data)
    epoch, epochs = _num(data.get("current_epoch")), _num(data.get("epochs_total"))
    seed, seeds = _num(data.get("seeds_completed")), _num(data.get("seeds_total"))
    detail_parts = []
    if seed is not None and seeds is not None:
        detail_parts.append(f"seed {fmt.fmt_count(seed)} of {fmt.fmt_count(seeds)}")
    if epoch is not None and epochs is not None:
        detail_parts.append(f"epoch {fmt.fmt_count(epoch)} of {fmt.fmt_count(epochs)}")
    epoch_block = _progress_block(data.get("current_epoch"), data.get("epochs_total"),
                                  "epochs")
    seeds_text = (f"{fmt.fmt_count(data.get('seeds_completed'))} of "
                  f"{fmt.fmt_count(data.get('seeds_total'))} seeds"
                  if _num(data.get("seeds_completed")) is not None
                  and _num(data.get("seeds_total")) is not None else None)
    # The row's compact counters: what the run has finished so far.
    counters_text = " · ".join(
        text for text in ((epoch_block or {}).get("text"), seeds_text) if text) or None
    bar = None
    if done is not None and total:
        bar = progress_bar(done, total, f"{fmt.fmt_count(done)} of "
                                       f"{fmt.fmt_count(total)} epoch steps",
                           " · ".join(detail_parts) or None,
                           tone="accent" if state["word"] != "Stalled" else "amber")
    elif state["active"]:
        bar = indeterminate_bar(
            "Progress not published yet" if state["data_state"] == "unpublished"
            else "No progress percentage recorded")
    model_parts = []
    if data.get("current_model"):
        model_parts.append(f"Model {data['current_model']}")
    if data.get("current_seed") is not None:
        model_parts.append(f"seed {data['current_seed']}")
    stage = classifier_stage_label(data.get("stage"))
    if stage:
        model_parts.append(f"stage {stage}")
    updated_age = fmt.fmt_age(data.get("updated_at") or data.get("last_update_at"), now_ts)
    window_parts = []
    if started:
        window_parts.append(f"Started {run_date_text(started)}")
    if updated_age:
        window_parts.append(f"updated {updated_age}")
    data_ts = (data.get("updated_at") or data.get("last_update_at")
               or sampler_ts or _epoch_iso(attempt.get("mtime")))
    entry_id = f"classifier:{subject or 'run'}"
    label = _attempt_label(attempt)
    if label:
        entry_id += f":{label}"
    return {
        "id": entry_id,
        "run_id": run_id,
        "name": runs.run_name_for("Classifier comparison",
                                  started=local_moment(started),
                                  version=version, subject=subject),
        "source": ("Classifier progress file"
                   + (f" · {run_id}" if run_id else "")),
        "source_tone": "violet",
        "family": {"id": f"classifier:{subject or 'run'}",
                   "kind": "Classifier comparison",
                   "subject": source_label(subject) if subject else None},
        "attempt_label": label,
        "status": {"word": state["word"], "tone": state["tone"]},
        "active": state["active"],
        "data_state": state["data_state"],
        "data_ts": data_ts,
        "age_text": state["age_text"],
        "state_detail": state["detail"],
        "state_short": state.get("short"),
        "started_text": started_text(started, started_basis),
        "duration_text": duration_text(elapsed, active=state["active"],
                                       finished=state["word"] == "Complete"),
        "counters_text": counters_text,
        "task_text": (f"{source_label(subject)} crop classifier comparison"
                      if subject else "Crop classifier comparison"),
        "model_text": " · ".join(model_parts) or "Model not recorded yet",
        "model_recorded": bool(model_parts),
        "bar": bar,
        "done_text": (bar.get("text") if bar else "No progress recorded"),
        "elapsed_text": (f"Elapsed {runs.duration_label(elapsed)}"
                         + (f" {elapsed_basis}" if elapsed_basis.startswith("since") else "")
                         if elapsed is not None else
                         "Elapsed not recorded - no start time"),
        "eta_text": (f"ETA {fmt.fmt_eta(eta['seconds'])}"
                     + (" (estimate)" if eta.get("estimated") else "")
                     if eta.get("seconds") is not None
                     else f"ETA not computable - {eta.get('reason') or 'no recorded rate'}"),
        "window": ({"start": data.get("started_at") or sampler_ts,
                    "end": data.get("updated_at") or data.get("last_update_at") or sampler_ts}
                   if (data.get("started_at") or sampler_ts)
                   and (data.get("updated_at") or data.get("last_update_at") or sampler_ts)
                   else None),
        "window_text": " · ".join(window_parts) or "No timestamp recorded",
        "progress": epoch_block,
        "seeds_text": seeds_text,
        "metrics": metric_rows,
        "facts": classifier_facts(data, now_ts, hardware=hardware, elapsed=elapsed),
        "facts_label": "Recorded for this run",
    }


def local_zone(offset_hours=None):
    """The owner's display zone (UTC+6 by default) as a fixed offset."""
    hours = LOCAL_UTC_OFFSET_HOURS if offset_hours is None else offset_hours
    return timezone(timedelta(hours=hours))


def local_zone_label(offset_hours=None):
    """``UTC+6`` - printed wherever an absolute local time is."""
    hours = LOCAL_UTC_OFFSET_HOURS if offset_hours is None else offset_hours
    sign = "+" if hours >= 0 else "-"
    value = abs(hours)
    text = f"{value:g}"
    return f"UTC{sign}{text}"


def local_moment(moment, offset_hours=None):
    """A datetime (or stored timestamp) in the owner's zone, or None."""
    if moment is None:
        return None
    if not isinstance(moment, datetime):
        moment = fmt.parse_ts(moment)
        if moment is None:
            return None
    return moment.astimezone(local_zone(offset_hours))


def local_label(timestamp, offset_hours=None):
    """``2026-11-18 00:56 UTC+6`` - the local absolute time of a stored stamp."""
    moment = local_moment(timestamp, offset_hours)
    if moment is None:
        return None
    return f"{moment:%Y-%m-%d %H:%M} {local_zone_label(offset_hours)}"


def run_date_text(moment):
    """A datetime -> ``13 Dec 2026`` in the owner's local time (no locale)."""
    moment = local_moment(moment)
    if moment is None:
        return "an unknown date"
    return f"{moment.day} {runs.MONTHS[moment.month - 1]} {moment.year}"


def run_datetime_text(moment):
    """A datetime -> ``13 Dec 2026 00:26 UTC+6`` (deterministic, no locale)."""
    moment = local_moment(moment)
    if moment is None:
        return None
    return (f"{moment.day} {runs.MONTHS[moment.month - 1]} {moment.year} "
            f"{moment:%H:%M} {local_zone_label()}")


def started_text(moment, basis=None):
    """``Started ...``, naming the sampler when that is the recorded fallback."""
    if moment is None:
        return "Start not recorded"
    text = f"Started {run_datetime_text(moment)}"
    if basis == "sampler":
        text += " · from the sampler"
    return text


def duration_text(seconds, active=False, finished=False):
    """A recorded span as running / took / elapsed, or a named absence."""
    label = runs.duration_label(seconds) if _num(seconds) is not None else None
    if label is None:
        return "Duration not recorded"
    if active:
        return f"Running {label}"
    if finished:
        return f"Took {label}"
    return f"Elapsed {label}"


def attempt_short_label(label, unique=False):
    """``excavator-...-r11`` -> ``r11``; a gate attempt keeps its batch name.

    ``unique`` (used when two attempts in one group would both read ``rN``)
    strips the class/date prefix instead, so the colliding rows stay apart.
    """
    text = str(label or "").strip()
    if not text:
        return "attempt"
    match = re.search(r"-r(\d+)$", text)
    if match and not unique:
        return f"r{match.group(1)}"
    match = re.fullmatch(r"[a-z0-9_]+-\d{8}-(.+)", text)
    if match:
        return match.group(1)
    return text


def attempt_row(entry):
    """One attempt row: id, state, start, duration, and the bar only if active."""
    entry = entry or {}
    status = entry.get("status") or {}
    row = {
        "id": entry.get("id"),
        "short": attempt_short_label(entry.get("attempt_label")),
        "state": {"word": status.get("word"), "tone": status.get("tone")},
        "active": bool(entry.get("active")),
        "selected": bool(entry.get("selected")),
        "started_text": entry.get("started_text") or "Start not recorded",
        "duration_text": entry.get("duration_text") or "Duration not recorded",
    }
    if entry.get("age_text"):
        row["age_text"] = entry["age_text"]
    if entry.get("state_short"):
        row["evidence_text"] = entry["state_short"]
    if entry.get("counters_text"):
        row["counters_text"] = entry["counters_text"]
    if row["active"] and entry.get("bar"):
        row["bar"] = entry["bar"]
    return row


def _entry_ts(entry):
    return fmt.parse_ts((entry or {}).get("data_ts"))


def _attempt_sort_key(entry):
    moment = _entry_ts(entry)
    return ((0, -moment.timestamp()) if moment else (1, 0.0),
            attempt_short_label((entry or {}).get("attempt_label")))


def _group_sort_key(group):
    moment = _entry_ts(group)
    return (0 if group.get("active") else 1,
            -(moment.timestamp() if moment else 0.0), group["id"])


def build_run_groups(entries):
    """One group per experiment family, attempts nested newest first.

    Only entries that really exist become attempts - a future attempt is never
    drawn unless a real launch plan lists it (none does). The group holding the
    active or the selected attempt is open by default; the browser keeps the
    user's own open/closed choice across refreshes.
    """
    groups, order = {}, []
    for entry in entries or []:
        family = entry.get("family") or {}
        group_id = family.get("id") or "run"
        if group_id not in groups:
            groups[group_id] = {"id": group_id,
                                "kind": family.get("kind") or "Run",
                                "subject": family.get("subject"),
                                "attempts": []}
            order.append(group_id)
        groups[group_id]["attempts"].append(entry)
    out = []
    for group_id in order:
        group = groups[group_id]
        attempts = sorted(group["attempts"], key=_attempt_sort_key)
        rows = [attempt_row(attempt) for attempt in attempts]
        # Two attempts can share "rN" across gate batches; the colliding rows
        # then keep their batch name so no two rows read the same id.
        counts = {}
        for row in rows:
            counts[row["short"]] = counts.get(row["short"], 0) + 1
        repeats = {short for short, count in counts.items() if count > 1}
        for row, attempt in zip(rows, attempts):
            if row["short"] in repeats:
                row["short"] = attempt_short_label(attempt.get("attempt_label"),
                                                   unique=True)
        active = sum(1 for row in rows if row["active"])
        newest = _entry_ts(attempts[0]) if attempts else None
        title = [group["kind"]]
        if group.get("subject"):
            title.append(group["subject"])
        if newest is not None:
            title.append(run_date_text(newest))
        attempt_count = f"{len(rows)} attempt" + ("" if len(rows) == 1 else "s")
        out.append({
            "id": group_id,
            "title": " · ".join(title),
            "summary_text": (f"{active} running now · {attempt_count}"
                             if active else
                             f"no attempt running · {attempt_count}"),
            "active": active > 0,
            "open": any(row["active"] or row["selected"] for row in rows),
            "attempts": rows,
            **({"data_ts": newest.isoformat()} if newest is not None else {}),
        })
    out.sort(key=_group_sort_key)
    return out


def _run_window(run, now):
    start = runs.parse_ts(run.get("started"))
    if start is None:
        return None
    end = runs.parse_ts(run.get("ended")) or now
    return start, end


def _runs_overlap(a, b, now):
    window_a, window_b = _run_window(a, now), _run_window(b, now)
    if window_a is None or window_b is None:
        return False
    return window_a[0] < window_b[1] and window_b[0] < window_a[1]


def concurrent_audit_runs(audit_runs, now_ts=None, cap=5):
    """Audit runs that are running or overlap another run, and the total kept.

    A finished run that shares no time with any other run is history, not a
    concurrent run - it stays on the Runs page. Today the audit log has no run
    events, so this is empty; the rule is unit-tested with seeded events.
    """
    now = runs.parse_ts(now_ts) or datetime_now()
    kept = []
    for run in audit_runs or []:
        if run.get("status") == "running" or any(
                _runs_overlap(run, other, now)
                for other in audit_runs or [] if other is not run):
            kept.append(run)
    return kept[:cap], len(kept)


def datetime_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


def audit_run_entry(run, now_ts=None):
    """One overlapping audit-log run as a selector entry."""
    now = runs.parse_ts(now_ts) or datetime_now()
    row = runs.run_row(run, now)
    return {
        "id": f"audit:{run['id']}",
        "name": runs.run_name(run),
        "source": "Audit log",
        "source_tone": "amber",
        "family": {"id": f"audit:{run['workflow']}",
                   "kind": runs.WORKFLOW_LABELS[run["workflow"]]},
        "attempt_label": run["id"],
        "status": {"word": run["status_label"], "tone": run["status_tone"]},
        "active": run["status"] == "running",
        "window": {"start": run["started"].isoformat(),
                   "end": (run["ended"] or now).isoformat()},
        "window_text": row["started_label"] or "",
        "started_text": started_text(run["started"]),
        "duration_text": (f"Took {row['duration_label']}"
                          if row.get("duration_label") else "Duration not recorded"),
        "progress": None,
        "metrics": runs.run_numbers(run),
        "facts": [_fact("Workflow", value=runs.WORKFLOW_LABELS[run["workflow"]]),
                  _fact("Status", value=run["status_label"]),
                  _fact("Duration", value=row["duration_label"])],
        "facts_label": "Recorded for this run",
        "href": "/runs?run=" + runs.quote(run["id"]),
    }


def select_run(entries, requested=None):
    """Mark exactly one entry selected: the requested id, else the first."""
    entries = [dict(entry) for entry in entries or []]
    if not entries:
        return []
    wanted = str(requested or "").strip()
    chosen = next((entry for entry in entries if entry["id"] == wanted), entries[0])
    for entry in entries:
        entry["selected"] = entry is chosen
    return entries


def concurrency_summary(entries):
    """How many runs exist, how many are active, and what really overlaps."""
    entries = entries or []
    active = [entry for entry in entries if entry.get("active")]
    windows = [entry for entry in entries
               if entry.get("window") and entry["window"].get("start")]
    overlaps = 0
    for index, first in enumerate(windows):
        for second in windows[index + 1:]:
            if _windows_overlap(first["window"], second["window"]):
                overlaps += 1
    if len(active) > 1:
        text = f"{len(active)} runs are active at the same time"
    elif len(active) == 1:
        text = "1 run is active now"
    else:
        text = "No run is active now"
    note = ("The dashboard tracks one annotation job at a time (the runner "
            "lock and its progress log); there is no run queue. Classifier "
            "comparison runs are read from their own out-dirs (one progress "
            "file per run attempt, possibly in another checkout), so several "
            "can be listed and one can be active while the annotation job is "
            "not.")
    if overlaps:
        note += (f" {overlaps} pair" + ("s" if overlaps != 1 else "") +
                 " of recorded runs overlap in time.")
    elif windows:
        note += " No recorded runs overlap in time."
    return {"text": text, "active_count": len(active),
            "identified_count": len(entries),
            "overlap_count": overlaps, "note": note}


def _windows_overlap(a, b):
    start_a, end_a = fmt.parse_ts(a.get("start")), fmt.parse_ts(a.get("end"))
    start_b, end_b = fmt.parse_ts(b.get("start")), fmt.parse_ts(b.get("end"))
    if None in (start_a, end_a, start_b, end_b):
        return False
    return start_a < end_b and start_b < end_a


def _hero_card(entry):
    """One Now-running card: only fields that change a decision right now.

    The run name repeats the group title, the done text repeats the bar text,
    and an unrecorded model is a reason, not a status - it stays in the facts
    panel. Everything kept here is the live answer: state, bar, elapsed, ETA,
    age and why.
    """
    card = {
        "entry_id": entry.get("id"),
        "source": entry.get("source"),
        "task_text": entry.get("task_text"),
        "status": entry.get("status"),
        "active": bool(entry.get("active")),
        "data_state": entry.get("data_state"),
        "bar": entry.get("bar"),
        "elapsed_text": entry.get("elapsed_text"),
        "eta_text": entry.get("eta_text"),
        "age_text": entry.get("age_text"),
        "state_detail": entry.get("state_detail"),
    }
    if entry.get("model_recorded"):
        card["model_text"] = entry.get("model_text")
    return card


def live_now(entries, now_ts=None):
    """The Now-running block: every active run, else the newest recorded one.

    "Running now" is never inferred from a wall clock: it is the entries whose
    state is active (in flight, or a fresh running file). When nothing is
    active the newest recorded run is shown with its own status, so the page
    still answers "what happened last" without pretending it is live.
    """
    entries = entries or []
    active = [entry for entry in entries if entry.get("active")]
    if active:
        return {"state": "active",
                "headline": ("1 run is running now" if len(active) == 1
                             else f"{len(active)} runs are running now"),
                "question": "What is running right now, and how far along is it?",
                "cards": [_hero_card(entry) for entry in active]}
    dated = [entry for entry in entries if fmt.parse_ts(entry.get("data_ts"))]
    latest = max(dated, key=lambda entry: fmt.parse_ts(entry["data_ts"])) if dated else None
    if latest is not None:
        return {"state": "last",
                "headline": "No run is running now - the last recorded run is shown",
                "question": "What ran last, and how far did it get?",
                "cards": [_hero_card(latest)]}
    return {"state": "empty", "headline": "No run is running now",
            "question": "What is running right now, and how far along is it?",
            "cards": []}


RUN_ENTRY_CAP = 20


def _cap_entries(entries, cap=RUN_ENTRY_CAP):
    """Keep every active entry plus the newest history, and count the rest."""
    if len(entries) <= cap:
        return entries, 0
    active = [entry for entry in entries if entry.get("active")]
    keep = max(cap, len(active))
    return entries[:keep], len(entries) - keep


def build_runs_view(progress, classifier_runs=(), audit_runs=(), hardware_samples=(),
                    now_ts=None, requested=None, annotation_rows=None):
    """The Now-running block, the grouped run list and the selected run's facts.

    ``groups`` is the one-dropdown-per-experiment list (attempts nested newest
    first); ``entries`` stays the flat selection list the facts panel reads.
    """
    entries = []
    if progress:
        entries.append(annotation_run_entry(progress, hardware_summary(
            hardware_samples, now_ts), now_ts, rows=annotation_rows))
    for item in classifier_runs or []:
        entries.append(classifier_run_entry(item, now_ts))
    kept, kept_total = concurrent_audit_runs(audit_runs, now_ts)
    for run in kept:
        entries.append(audit_run_entry(run, now_ts))
    # The run that is active now comes first; everything else keeps its order.
    entries.sort(key=lambda entry: 0 if entry.get("active") else 1)
    # Window metadata for the overlap sentence (the annotation run has no
    # recorded start, so it can never claim an overlap).
    for entry in entries:
        window = entry.get("window")
        entry["window_known"] = bool(window and window.get("start"))
    now_view = live_now(entries, now_ts)
    entries, hidden_entries = _cap_entries(entries)
    entries = select_run(entries, requested)
    view = {
        "title": "Runs this dashboard can see",
        "legend": STATUS_LEGEND,
        "legend_title": "Status words",
        "now": now_view,
        "summary": concurrency_summary(entries),
        "entries": entries,
        "groups": build_run_groups(entries),
        "empty": (None if entries else {
            "title": "No run is recorded yet",
            "what": ("A run is one execution of a workflow; this selector lists "
                     "the runs the dashboard can identify."),
            "why": "Neither the annotation log nor a classifier progress file has data.",
        }),
    }
    hidden_notes = []
    if kept_total > len(kept):
        hidden_notes.append(f"{kept_total - len(kept)} more overlapping audit "
                            "runs are on the Runs page.")
    if hidden_entries:
        hidden_notes.append(f"{hidden_entries} older run attempts are hidden here; "
                            "every active run and the newest ones are shown.")
    if hidden_notes:
        view["hidden_note"] = " ".join(hidden_notes)
    return _prune(view)


def _prune(value):
    """Drop unknown values: a None entry disappears, so no renderer sees one."""
    if isinstance(value, dict):
        return {key: _prune(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_prune(item) for item in value]
    return value

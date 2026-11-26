"""Pure, deterministic data builders for SVG charts.

These functions perform no I/O and hold no state; the client turns the
returned structures into SVG. Coordinates are plain numbers so callers can
render them with any scaling they choose.
"""


def sparkline(values, width=200, height=60):
    """Map a series into points spanning a ``0 0 width height`` viewBox."""
    values = list(values)
    if not values:
        return {"viewBox": f"0 0 {width} {height}", "points": []}
    low, high = min(values), max(values)
    span = high - low or 1
    points = [(round(i * width / max(len(values) - 1, 1), 2),
               round(height - (v - low) / span * height, 2))
              for i, v in enumerate(values)]
    return {"viewBox": f"0 0 {width} {height}", "points": points}


def progress_segments(done, planned, in_flight=0):
    """Split planned work into non-overlapping, non-colour-coded segments."""
    remaining = max(planned - done - in_flight, 0)
    return [{"kind": "done", "value": float(done)},
            {"kind": "in_flight", "value": float(in_flight)},
            {"kind": "remaining", "value": float(remaining)}]


def wilson_band(intervals, height=60, width=200, thresholds=None):
    """Build a Wilson confidence band from ``(lower, upper)`` pairs in 0..1.

    ``thresholds`` are the x positions of the intervals. When supplied, the
    band uses the SAME value-based x scale as the client's rate polyline;
    without them it falls back to even index spacing (legacy callers).

    Returns a 4-element list::

        ["polygon", upper_points, lower_points, points_string]

    ``upper_points`` runs left-to-right along the upper bound and
    ``lower_points`` runs right-to-left along the lower bound so the two
    together trace a closed band. ``points_string`` is the ready-to-use
    value for an SVG ``<polygon points="...">`` attribute. Every y stays in
    ``0..height`` for inputs in 0..1, and output is deterministic.
    """
    xs = list(thresholds) if thresholds is not None else list(range(len(intervals)))
    low_x, high_x = (min(xs), max(xs)) if xs else (0, 1)
    span_x = (high_x - low_x) or 1

    def x_pos(value):
        return round((value - low_x) / span_x * width, 2)

    upper = [(x_pos(x), round(height - u * height, 2))
             for x, (_, u) in zip(xs, intervals)]
    lower = [(x_pos(x), round(height - lo * height, 2))
             for x, (lo, _) in zip(xs, intervals)]
    lower.reverse()  # trace the lower bound right-to-left to close the band
    points_string = " ".join(f"{x},{y}" for x, y in upper + lower)
    return ["polygon", upper, lower, points_string]


def small_multiples(series, per_row=3):
    """Lay out titled ``(title, values)`` tiles in rows of at most ``per_row``."""
    return [{"title": title, "values": list(values), "row": i // per_row}
            for i, (title, values) in enumerate(series)]


DIAL_METRICS = ("false_accept", "false_reject", "touches")


def dial_curves(rows, metrics=DIAL_METRICS, height=60, width=200):
    """Build one labelled curve + Wilson band per metric x (arm, column)."""
    curves = []
    groups = {}
    for row in rows:
        groups.setdefault((row.get("arm", "?"), row.get("column", "?")), []).append(row)
    for metric in metrics:
        rate_key = f"{metric}_rate"
        lo_key = f"{metric}_wilson_lo"
        hi_key = f"{metric}_wilson_hi"
        for (arm, column), group in groups.items():
            parsed = []
            for row in group:
                try:
                    thr = float(row.get("threshold"))
                except (TypeError, ValueError):
                    continue
                parsed.append((thr, row))
            points = []
            intervals = []
            for threshold, row in sorted(parsed, key=lambda pair: pair[0]):
                try:
                    rate = float(row[rate_key])
                    lo = float(row[lo_key])
                    hi = float(row[hi_key])
                except (KeyError, TypeError, ValueError):
                    continue
                points.append({"threshold": threshold, "rate": round(rate, 6)})
                intervals.append((lo, hi))
            if not points:
                continue
            curves.append({
                "metric": metric, "arm": arm, "column": column,
                "title": f"{metric} - {arm} / {column}",
                "viewBox": f"0 0 {width} {height}",
                "points": points,
                "intervals": [{"lo": round(lo, 6), "hi": round(hi, 6)}
                              for lo, hi in intervals],
                "band": wilson_band(intervals, height=height, width=width,
                                    thresholds=[p["threshold"] for p in points]),
            })
    return curves


def chart_payload(curves_by_key):
    """Assemble dial curves for the charts panel; no fake placeholder series."""
    dials = []
    for key, rows in curves_by_key.items():
        for curve in dial_curves(rows):
            curve["source"] = key
            dials.append(curve)
    tiles = small_multiples([(f"{c['title']} | {c['source']}", c["points"]) for c in dials])
    return {"dials": dials, "multiples": tiles}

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


def wilson_band(intervals, height=60, width=200):
    """Build a Wilson confidence band from ``(lower, upper)`` pairs in 0..1.

    Returns a 4-element list::

        ["polygon", upper_points, lower_points, points_string]

    ``upper_points`` runs left-to-right along the upper bound and
    ``lower_points`` runs right-to-left along the lower bound so the two
    together trace a closed band. ``points_string`` is the ready-to-use
    value for an SVG ``<polygon points="...">`` attribute. Every y stays in
    ``0..height`` for inputs in 0..1, and output is deterministic.
    """
    upper = [(round(i * width / max(len(intervals) - 1, 1), 2),
              round(height - u * height, 2))
             for i, (_, u) in enumerate(intervals)]
    lower = [(round(i * width / max(len(intervals) - 1, 1), 2),
              round(height - lo * height, 2))
             for i, (lo, _) in enumerate(intervals)]
    lower.reverse()  # trace the lower bound right-to-left to close the band
    points_string = " ".join(f"{x},{y}" for x, y in upper + lower)
    return ["polygon", upper, lower, points_string]


def small_multiples(series, per_row=3):
    """Lay out titled ``(title, values)`` tiles in rows of at most ``per_row``."""
    return [{"title": title, "values": list(values), "row": i // per_row}
            for i, (title, values) in enumerate(series)]

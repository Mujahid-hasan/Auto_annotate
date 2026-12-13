"""Shared helpers for the Results and System page views.

Split out of dashboard/results.py in slice S0 so the four page
modules (classifier, export, logs, controls) format values the same
way: unknown values are pruned, never printed as a placeholder.
"""

import functools
import math

from dashboard import format as fmt

# --- shared helpers ----------------------------------------------------------


def number(value):
    """A finite real number, or None (bool is not a number here)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def score(value, digits=3):
    """``0.274161`` -> ``"0.274"`` (three decimals, the AP display width)."""
    value = number(value)
    return None if value is None else f"{value:.{digits}f}"


def signed(value, digits=3):
    """``-0.0251`` -> ``"-0.025"``; a zero delta prints without a sign."""
    value = number(value)
    if value is None:
        return None
    if abs(value) < 0.5 * 10 ** -digits:
        return f"{0:.{digits}f}"
    return ("+" if value > 0 else "-") + f"{abs(value):.{digits}f}"


def mean(values):
    clean = [value for value in values if value is not None]
    return sum(clean) / len(clean) if clean else None


def spread(values):
    clean = [value for value in values if value is not None]
    return (min(clean), max(clean)) if clean else (None, None)


def spread_text(centre, low, high, digits=3):
    """``"0.601 (0.478-0.758)"``; a single value prints alone, never a fake range."""
    if centre is None:
        return None
    if low is None or high is None or low == high:
        return f"{centre:.{digits}f}"
    return f"{centre:.{digits}f} ({low:.{digits}f}-{high:.{digits}f})"


def percent(value, low=0.0, high=1.0):
    """A value mapped onto a fixed domain as a 0-100 track width (1 decimal)."""
    value = number(value)
    if value is None or not (high > low):
        return None
    return round(max(0.0, min(1.0, (value - low) / (high - low))) * 100, 1)


def delta_view(delta, higher_is_better=True):
    """The better/worse signal for a delta: text, word and status tone."""
    value = number(delta)
    if value is None:
        return None
    text = signed(value)
    if abs(value) < 0.0005:
        return {"text": text, "word": "same", "tone": "neutral"}
    better = value > 0 if higher_is_better else value < 0
    return {"text": text, "word": "better" if better else "worse",
            "tone": "ok" if better else "error"}


def prune(value):
    """Drop unknown values: a dict entry whose value is None disappears.

    The renderers then never have to test for a placeholder - a missing key is
    the only way an unknown value is represented, so no ``null`` can be printed.
    """
    if isinstance(value, dict):
        return {key: prune(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [prune(item) for item in value if item is not None]
    return value


def formatted(fn):
    """Every public view returns pruned data: no None reaches the payload."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        return prune(fn(*args, **kwargs))
    return wrapper


def _unique(values):
    out = []
    for value in values:
        if value not in (None, "") and value not in out:
            out.append(value)
    return out


def _clock(timestamp):
    """ISO timestamp -> ``"13:43:27"`` (UTC, the zone the logs store)."""
    parsed = fmt.parse_ts(timestamp)
    return None if parsed is None else parsed.strftime("%H:%M:%S")


def _age(timestamp, now):
    return fmt.fmt_age(timestamp, now) if timestamp else None

"""Number formatting for the experiment dashboard (Task 6.2).

The single source of truth for display strings (plan 7.4): the API preformats
every number with these functions and the UI prints the strings unchanged, so
a value can never look different on two pages. Pure functions, no I/O.

Sizes (``fmt_bytes``): a 1024-based ladder B, KB, MB, GB, TB, PB with the
conventional labels - "GB" means GiB, matching the plan's examples
(``1536*1024**2 -> "1.5 GB"``). The unit is the largest one whose factor is at
most the raw magnitude, re-selected after rounding so a value just under a
boundary prints ``1.0 MB`` rather than ``1024.0 KB``; the scaled value is
printed with one decimal. Rounding is Python's decimal formatting of the
binary float (round-half-even). Non-finite sizes are invalid and raise
``ValueError``, as do negative ones.

Durations (``fmt_duration``): ``HH:MM:SS``; the seconds are truncated toward
zero (59.9 s is ``00:00:59``) and the hour field is not wrapped at a day, so it
simply widens: 100 h is ``100:00:00``. Negative durations raise ``ValueError``.

Temperatures (``fmt_temp``) are rounded to the nearest integer degree Celsius,
half away from zero (0.5 -> 1, 2.5 -> 3, -2.5 -> -3) so the display never
depends on the parity of the integer part.

Percentages come on two scales, both explicit in the name: ``fmt_pct`` takes a
*fraction* (0.456 -> ``45.6%``) while ``fmt_pct100`` takes the 0-100 scale
already used by the probe and the stats rows (87 -> ``87.0%``). Rates
(``fmt_rate``) are dollars per 1000 frames with two decimals, the unit being
carried by the UI's column header; ``fmt_tokens_per_s`` is the model
throughput rate in tokens per second.

Counters and progress figures (``fmt_count``) use thousands separators;
``fmt_compact`` shortens large counters with an SI suffix (``147578179`` ->
``147.6M``). Latencies (``fmt_latency``) keep two decimals in seconds and switch
to whole milliseconds below one second. ``fmt_eta`` prints the shortest honest
duration and ``fmt_age`` a relative age; both return ``None`` for an unknown or
invalid value so a caller can omit it instead of printing a placeholder.

Chart-axis helpers (``fmt_pct_short``, ``fmt_seconds``) trim trailing zeros so a
tick reads ``2%`` / ``1.5 s`` instead of ``2.0%`` / ``1.50 s``; they expect an
already numeric value. ``parse_ts`` is the one timestamp parser every module
shares (naive timestamps are UTC, like the logs store them).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

# Size ladder: (factor in bytes, label). Labels are the conventional binary
# names even though every factor is 1024-based.
_BYTE_UNITS = (
    (1, "B"),
    (1024, "KB"),
    (1024**2, "MB"),
    (1024**3, "GB"),
    (1024**4, "TB"),
    (1024**5, "PB"),
)


def fmt_bytes(size: float) -> str:
    """Bytes -> ``"1.5 GB"`` (1024-based ladder, one decimal)."""
    size = float(size)
    if not math.isfinite(size):
        raise ValueError("size must be finite")
    if size < 0:
        raise ValueError("size must be non-negative")
    exponent = 0
    while (exponent < len(_BYTE_UNITS) - 1
           and size >= _BYTE_UNITS[exponent + 1][0]):
        exponent += 1
    # Rounding can land exactly on the next unit's boundary ("1024.0 KB"),
    # so promote while the formatted value no longer fits the current unit.
    while exponent < len(_BYTE_UNITS) - 1:
        if float(f"{size / _BYTE_UNITS[exponent][0]:.1f}") < 1024:
            break
        exponent += 1
    factor, label = _BYTE_UNITS[exponent]
    return f"{size / factor:.1f} {label}"


def fmt_duration(seconds: float) -> str:
    """Seconds -> ``"01:02:05"`` (``HH:MM:SS``, hours widen past 99)."""
    if seconds < 0:
        raise ValueError("duration must be non-negative")
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def fmt_temp(celsius: float) -> str:
    """Degrees Celsius -> ``"71 °C"`` (nearest integer, halves away from 0)."""
    rounded = int(math.copysign(math.floor(abs(celsius) + 0.5), celsius))
    return f"{rounded} °C"


def fmt_pct(fraction: float) -> str:
    """Fraction 0-1 -> ``"45.6%"`` (multiplied by 100, one decimal)."""
    return f"{fraction * 100:.1f}%"


def fmt_pct100(percent: float) -> str:
    """Percent 0-100 -> ``"87.0%"`` (the probe and stats row scale)."""
    return f"{percent:.1f}%"


def fmt_pct_short(fraction: float) -> str:
    """Axis/tooltip percent without a trailing .0: 0.02 -> ``2%``, 0.025 -> ``2.5%``."""
    text = f"{fraction * 100:.1f}"
    if text.endswith(".0"):
        text = text[:-2]
    return f"{text}%"


def fmt_rate(dollars_per_1k_frames: float) -> str:
    """Dollars per 1000 frames -> ``"$0.42"`` (two decimals)."""
    return f"${dollars_per_1k_frames:.2f}"


def fmt_tokens_per_s(value) -> str | None:
    """``123.4`` -> ``"123.4 tok/s"``; trailing zeros trimmed, unknowns omitted."""
    if not _finite_number(value) or value < 0:
        return None
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return f"{text} tok/s"


def _finite_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def fmt_count(value) -> str | None:
    """``1234`` -> ``"1,234"``; None for anything that is not a finite number."""
    if not _finite_number(value):
        return None
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,.1f}"


def fmt_compact(value) -> str | None:
    """``147578179`` -> ``"147.6M"`` (SI suffix, one decimal, no trailing .0)."""
    if not _finite_number(value):
        return None
    number = float(value)
    for factor, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(number) >= factor:
            text = f"{number / factor:.1f}".rstrip("0").rstrip(".")
            return f"{text}{suffix}"
    return fmt_count(number)


def fmt_latency(seconds) -> str | None:
    """Seconds -> ``"1.25 s"``, or ``"350 ms"`` below one second."""
    if not _finite_number(seconds) or seconds < 0:
        return None
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.2f} s"


def fmt_seconds(value) -> str:
    """Axis seconds with trailing zeros trimmed: 2 -> ``"2 s"``, 1.5 -> ``"1.5 s"``."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{text} s"


def parse_ts(value):
    """ISO timestamp -> aware datetime (naive means UTC), or None."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def fmt_eta(seconds) -> str | None:
    """Seconds -> the shortest honest duration (``< 1 min`` / ``24 min`` / ``1 h 5 min``)."""
    if not _finite_number(seconds) or seconds < 0:
        return None
    minutes = round(seconds / 60)
    if minutes < 1:
        return "< 1 min"
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h" if rest == 0 else f"{hours} h {rest} min"


def fmt_age(timestamp, now=None) -> str | None:
    """ISO timestamp -> ``just now`` / ``5 min ago`` / ``2 h ago`` / ``3 d ago``."""
    parsed = parse_ts(timestamp)
    reference = parse_ts(now) if now else datetime.now(timezone.utc)
    if not parsed or not reference:
        return None
    seconds = (reference - parsed).total_seconds()
    minutes = round(seconds / 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = round(seconds / 3600)
    if hours < 24:
        return f"{hours} h ago"
    return f"{round(seconds / 86400)} d ago"

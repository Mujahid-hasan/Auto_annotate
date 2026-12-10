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
carried by the UI's column header.
"""
from __future__ import annotations

import math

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


def fmt_rate(dollars_per_1k_frames: float) -> str:
    """Dollars per 1000 frames -> ``"$0.42"`` (two decimals)."""
    return f"${dollars_per_1k_frames:.2f}"

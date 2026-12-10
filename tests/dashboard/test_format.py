"""Number formatters: the dashboard's single source of number strings (Task 6.2).

Exact strings come from plan 7.4 / the Task 6.2 checklist. The edge cases pin
the documented rules: a 1024-based unit ladder for sizes, truncating
``HH:MM:SS`` durations whose hour field widens past 99, nearest-integer
temperatures and one-decimal percentages of a fraction.
"""

import pytest

from dashboard import format as fmt


def test_fmt_bytes_plan_example():
    assert fmt.fmt_bytes(1536 * 1024**2) == "1.5 GB"


@pytest.mark.parametrize("value,expected", [
    (0, "0.0 B"),
    (512, "512.0 B"),
    (1024, "1.0 KB"),
    (1024**2, "1.0 MB"),
    (1024**3, "1.0 GB"),
    (2 * 1024**4, "2.0 TB"),
    (1024**5, "1.0 PB"),
])
def test_fmt_bytes_binary_ladder(value, expected):
    assert fmt.fmt_bytes(value) == expected


def test_fmt_bytes_rejects_negative():
    with pytest.raises(ValueError):
        fmt.fmt_bytes(-1)


def test_fmt_duration_plan_example():
    assert fmt.fmt_duration(3725) == "01:02:05"


def test_fmt_duration_truncates_fractional_seconds():
    assert fmt.fmt_duration(59.9) == "00:00:59"


def test_fmt_duration_hours_widen_past_99():
    assert fmt.fmt_duration(100 * 3600 + 61) == "100:01:01"


def test_fmt_duration_rejects_negative():
    with pytest.raises(ValueError):
        fmt.fmt_duration(-1)


def test_fmt_temp_plan_example():
    assert fmt.fmt_temp(71.4) == "71 °C"


def test_fmt_temp_rounds_to_nearest_integer():
    assert fmt.fmt_temp(71.6) == "72 °C"


def test_fmt_temp_keeps_negative_temperatures():
    assert fmt.fmt_temp(-5.2) == "-5 °C"


def test_fmt_pct_plan_example():
    assert fmt.fmt_pct(0.456) == "45.6%"


def test_fmt_pct_full_scale():
    assert fmt.fmt_pct(1.0) == "100.0%"


def test_fmt_rate_two_decimals():
    assert fmt.fmt_rate(0.4242) == "$0.42"
    assert fmt.fmt_rate(2) == "$2.00"

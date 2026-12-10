"""Number formatters: the dashboard's single source of number strings (Task 6.2).

Exact strings come from plan 7.4 / the Task 6.2 checklist. The edge cases pin
the documented rules: a 1024-based unit ladder for sizes (re-selected after
rounding, finite values only), truncating ``HH:MM:SS`` durations whose hour
field widens past 99, half-away-from-zero temperatures, one-decimal
percentages - and the two percent scales: ``fmt_pct`` takes a fraction while
``fmt_pct100`` takes the 0-100 scale the probe and stats rows emit.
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


@pytest.mark.parametrize("value,expected", [
    (1024**2 - 1, "1.0 MB"),   # rounds to 1024.0 KB -> promoted, not "1024.0 KB"
    (1024**3 - 1, "1.0 GB"),
])
def test_fmt_bytes_reselects_the_unit_after_rounding(value, expected):
    assert fmt.fmt_bytes(value) == expected


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_fmt_bytes_rejects_non_finite(value):
    with pytest.raises(ValueError):
        fmt.fmt_bytes(value)


def test_fmt_bytes_rejects_negative():
    with pytest.raises(ValueError):
        fmt.fmt_bytes(-1)


def test_fmt_duration_plan_example():
    assert fmt.fmt_duration(3725) == "01:02:05"


def test_fmt_duration_zero():
    assert fmt.fmt_duration(0) == "00:00:00"


def test_fmt_duration_truncates_fractional_seconds():
    assert fmt.fmt_duration(59.9) == "00:00:59"


def test_fmt_duration_hours_widen_past_99():
    assert fmt.fmt_duration(100 * 3600 + 61) == "100:01:01"


def test_fmt_duration_rejects_negative():
    with pytest.raises(ValueError):
        fmt.fmt_duration(-1)


def test_fmt_temp_plan_example():
    assert fmt.fmt_temp(71.4) == "71 °C"


@pytest.mark.parametrize("value,expected", [
    (0.5, "1 °C"),       # half away from zero, not banker's (round(0.5) == 0)
    (2.5, "3 °C"),       # banker's would give 2
    (-2.5, "-3 °C"),
    (71.6, "72 °C"),
    (-5.2, "-5 °C"),
])
def test_fmt_temp_rounds_half_away_from_zero(value, expected):
    assert fmt.fmt_temp(value) == expected


def test_fmt_pct_plan_example():
    assert fmt.fmt_pct(0.456) == "45.6%"


def test_fmt_pct_full_scale():
    assert fmt.fmt_pct(1.0) == "100.0%"


def test_fmt_pct100_takes_the_percent_scale():
    assert fmt.fmt_pct100(87) == "87.0%"
    assert fmt.fmt_pct100(45.6) == "45.6%"


def test_fmt_rate_two_decimals():
    assert fmt.fmt_rate(0.4242) == "$0.42"
    assert fmt.fmt_rate(2) == "$2.00"


def test_fmt_tokens_per_s_trims_and_omits_unknowns():
    # Slice 8: the one tok/s formatter, shared by Overview and Progress. The
    # expected strings are the ones the two module-local copies produced.
    assert fmt.fmt_tokens_per_s(123.4) == "123.4 tok/s"
    assert fmt.fmt_tokens_per_s(123.0) == "123 tok/s"
    assert fmt.fmt_tokens_per_s(5.5) == "5.5 tok/s"
    assert fmt.fmt_tokens_per_s(0) == "0 tok/s"
    for bad in (None, -1, "12", True, float("nan"), float("inf")):
        assert fmt.fmt_tokens_per_s(bad) is None


def test_fmt_pct_short_trims_a_trailing_zero():
    # Moved verbatim from progress._pct: the chart axis strings are unchanged.
    assert fmt.fmt_pct_short(0.02) == "2%"
    assert fmt.fmt_pct_short(0.025) == "2.5%"
    assert fmt.fmt_pct_short(0) == "0%"
    assert fmt.fmt_pct_short(1) == "100%"
    assert fmt.fmt_pct_short(0.456) == "45.6%"


def test_fmt_seconds_trims_a_trailing_zero():
    # Moved verbatim from progress._seconds.
    assert fmt.fmt_seconds(2) == "2 s"
    assert fmt.fmt_seconds(1.5) == "1.5 s"
    assert fmt.fmt_seconds(0.25) == "0.25 s"


def test_parse_ts_is_the_shared_parser():
    parsed = fmt.parse_ts("2026-12-10T08:00:00")
    assert parsed is not None and parsed.tzinfo is not None  # naive means UTC
    assert fmt.parse_ts("2026-12-10T08:00:00+02:00").utcoffset().total_seconds() == 7200
    assert fmt.parse_ts(None) is None
    assert fmt.parse_ts("not a date") is None


def test_one_formatting_layer_has_no_module_local_copies():
    # Slice 8: the duplicates are gone and must not come back. overview's
    # format_* helpers, progress's _rate/_pct/_seconds and every _parse_ts
    # copy were removed in favour of dashboard/format.py.
    from dashboard import overview, progress, results, state

    retired = ("format_count", "format_rate", "format_eta", "format_age",
               "_rate", "_pct", "_seconds", "_parse_ts")
    for module in (overview, progress, results, state):
        for name in retired:
            assert not hasattr(module, name), (module.__name__, name)


def test_fmt_count_separators_and_unknowns():
    assert fmt.fmt_count(1234) == "1,234"
    assert fmt.fmt_count(0) == "0"
    assert fmt.fmt_count(5.5) == "5.5"
    for bad in (None, True, "12", float("nan"), float("inf")):
        assert fmt.fmt_count(bad) is None


def test_fmt_compact_si_suffixes():
    assert fmt.fmt_compact(147578179) == "147.6M"
    assert fmt.fmt_compact(1000) == "1K"
    assert fmt.fmt_compact(999) == "999"
    assert fmt.fmt_compact(1_500_000_000) == "1.5B"
    for bad in (None, True, "12", float("nan")):
        assert fmt.fmt_compact(bad) is None


def test_fmt_latency_seconds_and_milliseconds():
    assert fmt.fmt_latency(1.25) == "1.25 s"
    assert fmt.fmt_latency(2) == "2.00 s"
    assert fmt.fmt_latency(0.35) == "350 ms"
    for bad in (None, -1, "2", True, float("nan")):
        assert fmt.fmt_latency(bad) is None


def test_fmt_eta_shortest_honest_duration():
    assert fmt.fmt_eta(30) == "< 1 min"
    assert fmt.fmt_eta(60) == "1 min"
    assert fmt.fmt_eta(1440) == "24 min"
    assert fmt.fmt_eta(3600) == "1 h"
    assert fmt.fmt_eta(3900) == "1 h 5 min"
    for bad in (None, -5, "60", True, float("nan")):
        assert fmt.fmt_eta(bad) is None


def test_fmt_age_relative_and_invalid():
    now = "2026-12-10T08:00:00+00:00"
    assert fmt.fmt_age("2026-12-10T07:59:40+00:00", now) == "just now"
    assert fmt.fmt_age("2026-12-10T07:55:00+00:00", now) == "5 min ago"
    assert fmt.fmt_age("2026-12-10T05:00:00+00:00", now) == "3 h ago"
    assert fmt.fmt_age("2026-12-07T08:00:00+00:00", now) == "3 d ago"
    # 59.98 minutes must round up to an hour, never print "60 min ago".
    assert fmt.fmt_age("2026-12-10T07:00:01+00:00", now) == "1 h ago"
    assert fmt.fmt_age(None, now) is None
    assert fmt.fmt_age("not a date", now) is None

"""Unit tests for the Compute page view (dashboard/compute.py).

Every formatter and every state is exercised with plain dicts: no host, no
sample, a failed probe, partial card fields, multi-GPU, thin and full history,
job events in both recorded shapes. A final guard walks every string in the
composed payload and fails on the review's banned words.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from dashboard import compute

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
NOW_TS = NOW.isoformat()


def card(index=0, name="NVIDIA RTX A5000", total=24564, used=1,
         util=0, mem_util=0, power=20.47, temp=38, **extra):
    row = {"index": index, "name": name, "total_mib": total,
           "used_mib": used, "mib": used, "util_pct": util,
           "util_mem_pct": mem_util, "power_w": power, "temp_c": temp}
    row.update(extra)
    return row


def sample(minutes_ago, gpus, host="bigbeast", error=None):
    row = {"ts": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
           "host": host, "gpus": gpus}
    if error:
        row["error"] = error
    return row


def host(host_id="bigbeast", connected=True, latest=None, age=60.0,
         selected=None):
    return {"id": host_id, "name": host_id,
            "address": "192.168.55.22" if host_id == "bigbeast" else "192.168.55.23",
            "user": "miraz" if host_id == "bigbeast" else "muja",
            "connected": connected, "latest": latest, "sample_age_s": age,
            "selected": selected, "stale": False}


# --- small formatters -------------------------------------------------------

def test_age_words_is_plain_and_omits_unknown():
    assert compute.age_words(0) == "just now"
    assert compute.age_words(9) == "just now"
    assert compute.age_words(36) == "36 s ago"
    assert compute.age_words(59) == "59 s ago"
    assert compute.age_words(60) == "1 min ago"
    assert compute.age_words(150) == "2 min ago"
    assert compute.age_words(3600) == "1 h ago"
    assert compute.age_words(7200) == "2 h ago"
    assert compute.age_words(86400) == "1 d ago"
    assert compute.age_words(-5) == "just now"  # future timestamp: fresh, not negative
    assert compute.age_words(None) is None
    assert compute.age_words(float("nan")) is None
    assert compute.age_words(True) is None


def test_range_label_singular_and_plural():
    assert compute.range_label(1) == "the last hour"
    assert compute.range_label(6) == "the last 6 hours"
    assert compute.range_label(24) == "the last 24 hours"


def test_vram_view_is_gib_used_total_and_free():
    view = compute.vram_view(card(total=24564, used=22446))
    assert view["total_gib"] == "24.0"
    assert view["used_gib"] == "21.9"
    assert view["free_gib"] == "2.1"
    # One visible number: free / total. used / total is the bar's name only.
    assert view["free_total_label"] == "2.1 / 24.0 GiB"
    assert view["used_total_label"] == "21.9 / 24.0 GiB"
    assert view["aria_label"] == "VRAM 21.9 of 24.0 GiB used"
    assert "used_label" not in view and "free_label" not in view
    assert view["used_pct"] == pytest.approx(91.4, abs=0.1)


def test_vram_view_falls_back_to_legacy_mib_and_omits_missing_total():
    assert compute.vram_view({"mib": 2048, "total_mib": 24564})["used_gib"] == "2.0"
    assert compute.vram_view({"used_mib": 4}) is None
    assert compute.vram_view({"used_mib": 4, "total_mib": 0}) is None
    assert compute.vram_view({}) is None


def test_vram_view_clamps_used_above_total():
    view = compute.vram_view(card(total=1000, used=2000))
    assert view["used_pct"] == 100.0
    assert view["free_total_label"] == "0.0 / 1.0 GiB"


def test_gpu_title_strips_the_vendor_and_omits_unknown_name():
    assert compute.short_gpu_name("NVIDIA RTX A5000") == "RTX A5000"
    assert compute.short_gpu_name("RTX A5000") == "RTX A5000"
    assert compute.short_gpu_name(None) is None
    assert compute.short_gpu_name("  ") is None
    assert compute.gpu_title(card(index=3)) == "GPU 3 · RTX A5000"
    assert compute.gpu_title({"index": 3, "name": None}) == "GPU 3"


def test_util_and_temp_lines_omit_unknown_parts():
    assert compute.util_text(card(util=97)) == "97%"
    assert compute.util_text({}) is None
    assert compute.temp_text(card(temp=36.6)) == "37°C"
    assert compute.temp_text(card(temp=None)) is None
    assert compute.temp_text({}) is None


def test_badge_is_a_word_and_never_invents_free():
    assert compute.badge_view(card(used=300), False) == {"word": "BUSY", "tone": "busy"}
    assert compute.badge_view(card(used=4, util=0, mem_util=0), False) == {
        "word": "FREE", "tone": "free"}
    assert compute.badge_view(card(used=4, util=0, mem_util=95), False)["word"] == "BUSY"
    assert compute.badge_view(card(used=300), True) == {
        "word": "SELECTED", "tone": "selected"}
    assert compute.badge_view({"index": 0}, False) is None


def test_sparkline_needs_two_points_and_labels_gib():
    assert compute.sparkline([]) is None
    assert compute.sparkline([1024]) is None
    flat = compute.sparkline([1024, 1024, 1024])
    assert flat["min_label"] == flat["max_label"] == flat["latest_label"] == "1.0 GiB"
    assert flat["values_label"] == "min 1.0 · max 1.0 · now 1.0 GiB"
    assert len(flat["points"].split()) == 3
    assert flat["view_box"] == "0 0 120 28"
    rising = compute.sparkline([0, 1024, 2048])
    ys = [float(pair.split(",")[1]) for pair in rising["points"].split()]
    # Larger VRAM draws higher (smaller y).
    assert ys[0] > ys[1] > ys[2]
    assert compute.sparkline([None, float("nan")]) is None


# --- history ----------------------------------------------------------------

def test_card_series_filters_host_index_and_invalid_rows():
    rows = [sample(10, [card(index=0, used=100)]),
            sample(10, [card(index=1, used=200)]),
            sample(20, [card(index=0, used=300)], host="megabeast"),
            {"ts": "not-a-time", "host": "bigbeast", "gpus": [card()]},
            sample(5, [card(index=0, used=400)])]
    series = compute._card_series(rows, "bigbeast", 0)
    assert [item["used"] for item in series] == [100.0, 400.0]
    assert compute._card_series(rows, "bigbeast", 9) == []


def test_run_annotations_reads_both_event_shapes_and_the_window():
    events = [
        {"ts": (NOW - timedelta(minutes=30)).isoformat(), "action": "execute",
         "target": "start_annotate"},
        {"ts": (NOW - timedelta(minutes=20)).isoformat(),
         "action": "stop_annotate"},
        {"ts": (NOW - timedelta(hours=3)).isoformat(), "action": "execute",
         "target": "launch_gpu"},
        {"ts": "bad", "action": "start_annotate"},
        {"ts": NOW.isoformat(), "action": "gpu_select", "target": "bigbeast:0"},
    ]
    marks = compute.run_annotations(events, NOW - timedelta(hours=1), NOW)
    assert [mark["label"] for mark in marks] == ["Annotation started",
                                                 "Annotation stopped"]
    assert [mark["kind"] for mark in marks] == ["start", "stop"]
    # The same event twice is one mark; the out-of-window and non-run events stay out.
    assert compute.run_annotations(events + events[:1],
                                   NOW - timedelta(hours=1), NOW) == marks
    assert compute.run_annotations(events, NOW - timedelta(hours=24), NOW)[-1][
        "label"] == "Annotation stopped"
    assert [mark["label"] for mark in compute.run_annotations(
        events, NOW - timedelta(hours=24), NOW)] == [
        "GPU launched", "Annotation started", "Annotation stopped"]


# --- per-GPU chart ----------------------------------------------------------

def test_gpu_chart_placeholder_when_too_thin():
    empty = compute.gpu_chart("bigbeast", 0, [], 1, NOW, [])
    assert empty["placeholder"] == "Not enough data yet"
    assert empty["reason"] == "No samples in this range."
    one = compute.gpu_chart("bigbeast", 0,
                            [sample(10, [card()])], 1, NOW, [])
    assert one["placeholder"] == "Not enough data yet"
    assert one["reason"] == "Only one sample in this range."


def test_gpu_chart_builds_time_proportional_points_and_axes():
    rows = [sample(40, [card(used=1024, util=10)]),
            sample(20, [card(used=2048, util=None)]),
            sample(10, [card(used=3072, util=50)])]
    chart = compute.gpu_chart("bigbeast", 0, rows, 1, NOW, [])
    assert chart["placeholder"] is None
    assert chart["full"] is True
    # The label is the GPU, never a repeated question.
    assert chart["label"] == "GPU 0 · RTX A5000"
    assert "?" not in chart["label"]
    assert "question" not in chart and "legend" not in chart
    xs = [float(pair.split(",")[0]) for pair in chart["vram_points"].split()]
    # Time-proportional x: 40 min, 20 min, 10 min ago -> gaps 2:1, not 1:1.
    assert xs[0] == chart["plot"]["left"]
    assert xs[2] == chart["plot"]["right"]
    assert abs((xs[1] - xs[0]) - 2 * (xs[2] - xs[1])) < 0.2
    # The missing util value is skipped, never plotted as zero.
    assert len(chart["util_points"].split()) == 2
    assert chart["left_axis"][0]["label"] == "24.0 GiB"
    assert chart["right_axis"][0]["label"] == "100%"
    assert [tick["anchor"] for tick in chart["x_labels"]] == ["start", "end"]


def test_gpu_chart_small_multiple_has_no_axes_or_context():
    rows = [sample(40, [card(used=1024, util=10)]),
            sample(10, [card(used=3072, util=50)])]
    chart = compute.gpu_chart("bigbeast", 0, rows, 1, NOW, [], full=False,
                              host_count=2)
    assert chart["full"] is False
    assert chart["label"] == "GPU 0 · bigbeast"  # the host only when it is ambiguous
    assert chart["context"] is None
    assert chart["view_box"] == "0 0 320 64"
    assert chart["vram_points"] and chart["util_points"]
    assert "plot" not in chart and "left_axis" not in chart
    single = compute.gpu_chart("bigbeast", 0, rows, 1, NOW, [], full=False)
    assert single["label"] == "GPU 0"


def test_gpu_chart_places_job_annotations_on_the_same_x_scale():
    rows = [sample(50, [card()]), sample(5, [card()])]
    marks = [{"ts": (NOW - timedelta(minutes=30)).isoformat(),
              "label": "Annotation started", "kind": "start"},
             {"ts": (NOW - timedelta(minutes=10)).isoformat(),
              "label": "Annotation stopped", "kind": "stop"},
             {"ts": (NOW - timedelta(hours=2)).isoformat(),
              "label": "GPU launched", "kind": "gpu"}]
    chart = compute.gpu_chart("bigbeast", 0, rows, 1, NOW, marks)
    assert [mark["label"] for mark in chart["annotations"]] == [
        "Annotation started", "Annotation stopped"]
    assert [mark["lane"] for mark in chart["annotations"]] == [0, 1]
    left, right = chart["plot"]["left"], chart["plot"]["right"]
    assert all(left <= mark["x"] <= right for mark in chart["annotations"])


def test_gpu_chart_states_the_real_history_coverage():
    short = [sample(70, [card()]), sample(5, [card()])]  # ~1.2 h of history
    chart = compute.gpu_chart("bigbeast", 0, short, 24, NOW, [])
    assert "history covers" in chart["context"]
    assert "of the last 24 h" in chart["context"]
    full = compute.gpu_chart("bigbeast", 0,
                             [sample(120, [card()]), sample(30, [card()]),
                              sample(5, [card()])], 1, NOW, [])
    assert "history covers" not in full["context"]
    assert full["context"] == "bigbeast · 2 samples"


# --- host card --------------------------------------------------------------

def test_host_card_without_sample_teaches():
    view = compute.host_card(host(latest=None, age=None), [], NOW)
    assert view["state_word"] == "Connected"
    assert view["age_label"] == "No sample yet"
    assert view["gpus"] == []
    assert view["empty_text"] == "No GPU sample yet."
    assert view["meta"] == "192.168.55.22 · user miraz"


def test_host_card_failed_probe_is_honest_not_raw_stderr():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [],
              "error": "ssh_dispatch_run_fatal: Connection timed out"}
    view = compute.host_card(dict(host(latest=latest, age=120),
                                  probe_error=latest["error"],
                                  ssh_retry_at="2026-12-10T12:20:00+00:00"), [], NOW)
    assert view["empty_text"] == "The last probe returned no GPU rows."
    text = json.dumps(view)
    assert "ssh_dispatch_run_fatal" not in text and "Connection timed out" not in text
    assert view["probe_note"] == "Agent unreachable · SSH retry at 12:20 UTC"
    assert view["ssh_retry_label"] == "SSH retry 12:20 UTC"
    assert view["age_label"] == "last sample 2 min ago"


def test_host_card_failed_probe_without_cooldown_offers_the_fallback():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [], "error": "offline"}
    view = compute.host_card(dict(host(latest=latest, age=0),
                                  probe_error="offline"), [], NOW)
    assert view["probe_note"] == "Agent unreachable · SSH fallback available"
    assert view["ssh_retry_label"] is None


def test_host_card_keeps_the_last_measurement_when_the_probe_failed():
    failed = {"ts": NOW_TS, "host": "bigbeast", "gpus": [], "error": "offline"}
    measured = {"ts": NOW_TS, "host": "bigbeast",
                "gpus": [card(index=0, used=2048), card(index=1, used=4)]}
    view = compute.host_card(dict(host(latest=failed, age=5),
                                  last_measurement=measured,
                                  probe_error="offline"), [], NOW)
    assert [row["title"] for row in view["gpus"]] == [
        "GPU 0 · RTX A5000", "GPU 1 · RTX A5000"]
    assert view["gpus"][0]["vram"]["free_total_label"] == "22.0 / 24.0 GiB"
    assert view["empty_text"] is None


def test_host_card_reachable_probe_has_no_retry_note():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [card()]}
    view = compute.host_card(host(latest=latest, age=5), [], NOW)
    assert view["probe_note"] is None and view["ssh_retry_label"] is None


def test_host_card_rows_carry_bar_badge_temp_and_spark():
    rows = [sample(30, [card(used=1024)]), sample(5, [card(used=2048)])]
    latest = {"ts": NOW_TS, "host": "bigbeast",
              "gpus": [card(index=0, used=2048), card(index=1, used=4)]}
    view = compute.host_card(host(latest=latest, age=5), rows, NOW)
    first, second = view["gpus"]
    assert first["title"] == "GPU 0 · RTX A5000"
    assert first["vram"]["free_total_label"] == "22.0 / 24.0 GiB"
    # 2 GiB in use is above the idle threshold: BUSY, with the plain note.
    assert first["badge"]["word"] == "BUSY"
    assert "occupied" in first["occupied_note"]
    assert second["badge"]["word"] == "FREE"
    assert first["temp"] == "38°C"
    assert first["spark"] and first["spark"]["count"] == 2
    assert first["aria_label"] == "Select GPU 0"
    assert first["select_label"] == "Select"
    # The host states its own count, so the table header needs no per-row tally.
    assert view["summary"] == "2 GPUs · 1 free"


def test_host_card_selected_gpu_gets_selected_badge():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [card(index=1)]}
    view = compute.host_card(host(latest=latest, selected={"host": "bigbeast",
                                                          "index": 1}), [], NOW)
    assert view["gpus"][0]["badge"]["word"] == "SELECTED"
    assert view["gpus"][0]["aria_label"] == "GPU 1 is selected"
    assert view["gpus"][0]["select_label"] == "Selected"


def test_host_card_disconnected_hosts_show_the_word_not_a_shape():
    view = compute.host_card(host(connected=False, age=None), [], NOW)
    assert view["state_word"] == "Not connected"
    assert view["connect_label"] == "Connect"
    assert view["state_tone"] == "disconnected"


# --- selection note ---------------------------------------------------------

def test_selection_note_without_selection_is_not_shown():
    note = compute.selection_view([host()])
    assert note["selected"] is False
    assert note["text"] == "No GPU selected for the next launch."
    assert note["note"] is None and note["confirm_label"] is None


def test_selection_note_names_the_gpu_and_the_next_action():
    note = compute.selection_view([host(selected={"host": "bigbeast", "index": 1})])
    assert note["selected"] is True
    assert note["text"] == ("GPU 1 on bigbeast is selected. "
                            "Launch a job from Controls.")
    assert "?" not in note["text"]
    assert note["tone"] == "ok"
    assert note["note"] is None and note["confirm_label"] is None


def test_selection_note_warns_when_the_selected_gpu_is_occupied():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [card(index=1, used=22446)]}
    note = compute.selection_view([host(latest=latest,
                                        selected={"host": "bigbeast", "index": 1})])
    assert note["occupied"] is True
    assert note["tone"] == "warning"
    assert note["note"] == "GPU 1 is occupied (21.9 / 24.0 GiB in use)."
    assert note["confirm_label"] == "Confirm occupied GPU 1"


# --- composed payload -------------------------------------------------------

def test_compute_view_range_options_and_active_state():
    view = compute.compute_view([host()], [], [], hours=6, now_ts=NOW_TS)
    assert [option["hours"] for option in view["range"]["options"]] == [1, 6, 24]
    assert [option["active"] for option in view["range"]["options"]] == [
        False, True, False]
    assert view["range"]["label"] == "the last 6 hours"
    with pytest.raises(ValueError, match="hours"):
        compute.compute_view([host()], [], [], hours=2)


def test_compute_view_builds_one_chart_per_sampled_gpu():
    latest = {"ts": NOW_TS, "host": "bigbeast",
              "gpus": [card(index=0), card(index=1)]}
    rows = [sample(30, [card(index=0), card(index=1)]),
            sample(5, [card(index=0), card(index=1)])]
    view = compute.compute_view([host(latest=latest)], rows, [], now_ts=NOW_TS)
    charts = view["history"]["charts"]
    assert [chart["key"] for chart in charts] == ["bigbeast:0", "bigbeast:1"]
    assert view["history"]["empty_text"] is None
    # Exactly one full chart; the rest are small multiples.
    assert [chart["full"] for chart in charts] == [True, False]
    assert view["history"]["subtitle"] == "the last hour · no job events"


def test_compute_view_puts_the_selected_gpu_chart_first_and_full():
    latest = {"ts": NOW_TS, "host": "bigbeast",
              "gpus": [card(index=0), card(index=1)]}
    rows = [sample(30, [card(index=0), card(index=1)]),
            sample(5, [card(index=0), card(index=1)])]
    view = compute.compute_view(
        [host(latest=latest, selected={"host": "bigbeast", "index": 1})],
        rows, [], now_ts=NOW_TS)
    charts = view["history"]["charts"]
    assert charts[0]["key"] == "bigbeast:1" and charts[0]["full"] is True
    assert charts[1]["key"] == "bigbeast:0" and charts[1]["full"] is False
    assert not any("?" in chart["label"] for chart in charts)


def test_compute_view_status_line_counts_hosts_gpus_and_free():
    latest = {"ts": NOW_TS, "host": "bigbeast",
              "gpus": [card(index=0, used=4), card(index=1, used=22446)]}
    view = compute.compute_view([host(latest=latest),
                                 host("megabeast", connected=False)],
                                [], [], now_ts=NOW_TS)
    assert view["status"]["text"] == "2 hosts · 2 GPUs · 1 free"
    # A selected card that is not occupied still counts as free.
    chosen = compute.compute_view(
        [host(latest={"ts": NOW_TS, "host": "bigbeast", "gpus": [card(index=0)]},
              selected={"host": "bigbeast", "index": 0})],
        [], [], now_ts=NOW_TS)
    assert chosen["status"]["text"] == "1 host · 1 GPU · 1 free"
    one = compute.compute_view([host()], [], [], now_ts=NOW_TS)
    assert one["status"]["text"] == "1 host · 0 GPUs"


def test_compute_view_teaches_when_no_gpu_history_exists():
    view = compute.compute_view([host()], [], [], now_ts=NOW_TS)
    assert view["history"]["charts"] == []
    assert "No GPU history yet" in view["history"]["empty_text"]


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def test_compute_view_strings_never_contain_a_banned_word():
    latest = {"ts": NOW_TS, "host": "bigbeast", "gpus": [card(index=0)]}
    rows = [sample(30, [card(index=0, used=1024)]),
            sample(5, [card(index=0, used=2048)])]
    events = [{"ts": (NOW - timedelta(minutes=10)).isoformat(),
               "action": "execute", "target": "start_annotate"}]
    view = compute.compute_view([host(latest=latest)], rows, events, now_ts=NOW_TS)
    for text in _strings(view):
        for banned in ("null", "not_measured", "NaN", "undefined", "MiB"):
            assert banned not in text, (banned, text)

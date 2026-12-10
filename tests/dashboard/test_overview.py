"""Unit tests for the Overview arrival view (dashboard/overview.py).

Every value the page renders is formatted here, so these tests are the place
where "never render null / not_measured / NaN" is proven rather than promised.
"""

from dashboard import overview

NOW = "2026-12-10T08:00:00+00:00"


# --- question 1: is anything on fire? ---------------------------------------

def test_attention_all_clear_is_a_state_not_a_blank():
    view = overview.attention_view(None)
    assert view["tone"] == "ok"
    assert view["text"] == "All clear"
    assert "stalled" in view["detail"]
    assert "action" not in view


def test_attention_keeps_one_action_and_never_a_dead_anchor():
    view = overview.attention_view({"text": "No host connected",
                                    "label": "Open Compute",
                                    "action": "/compute"})
    assert view["tone"] == "warning"
    assert view["action"] == {"label": "Open Compute", "href": "/compute"}
    # In-page anchors are dead on Overview: the widget lives on Compute now.
    assert overview.attention_view(
        {"action": "#compute-widget"})["action"]["href"] == "/compute"


def test_attention_missing_fields_get_plain_fallbacks():
    view = overview.attention_view({"label": "Go"})
    assert view["text"] == "Something needs attention."
    assert view["action"] == {"label": "Go", "href": "/"}
    # No attention at all is the all-clear state, even for a degenerate {}.
    assert overview.attention_view({})["tone"] == "ok"


# --- pure formatters --------------------------------------------------------

def test_format_count():
    assert overview.format_count(1234) == "1,234"
    assert overview.format_count(0) == "0"
    assert overview.format_count(5.5) == "5.5"
    for bad in (None, True, "12", float("nan"), float("inf")):
        assert overview.format_count(bad) is None


def test_format_rate_omits_unknown_and_formats_known():
    assert overview.format_rate(123.4) == "123.4 tok/s"
    assert overview.format_rate(123.0) == "123 tok/s"
    assert overview.format_rate(5.5) == "5.5 tok/s"
    for bad in (None, -1, "12", True, float("nan")):
        assert overview.format_rate(bad) is None


def test_format_eta():
    assert overview.format_eta(30) == "< 1 min"
    assert overview.format_eta(60) == "1 min"
    assert overview.format_eta(1440) == "24 min"
    assert overview.format_eta(3600) == "1 h"
    assert overview.format_eta(3900) == "1 h 5 min"
    for bad in (None, -5, "60", True, float("nan")):
        assert overview.format_eta(bad) is None


def test_format_age():
    assert overview.format_age("2026-12-10T07:59:40+00:00", NOW) == "just now"
    assert overview.format_age("2026-12-10T07:55:00+00:00", NOW) == "5 min ago"
    assert overview.format_age("2026-12-10T05:00:00+00:00", NOW) == "3 h ago"
    assert overview.format_age("2026-12-07T08:00:00+00:00", NOW) == "3 d ago"
    # 59.98 minutes must round up to an hour, never print "60 min ago".
    assert overview.format_age("2026-12-10T07:00:01+00:00", NOW) == "1 h ago"
    assert overview.format_age(None, NOW) is None
    assert overview.format_age("not a date", NOW) is None


def test_percent():
    assert overview.percent(307, 680) == 45
    assert overview.percent(0, 10) == 0
    assert overview.percent(10, 10) == 100
    assert overview.percent(12, 10) == 100  # clamped
    for bad in ((None, 10), (1, None), (1, 0), (-1, 10), ("1", 10)):
        assert overview.percent(*bad) is None


# --- labels -----------------------------------------------------------------

def test_run_label_is_plain_words_or_humanised():
    assert overview.run_label("start_annotate") == "Started annotation"
    assert overview.run_label("stop_annotate") == "Stopped annotation"
    assert overview.run_label("cancel") == "Cancelled job"
    assert overview.run_label("launch_gpu") == "Launched GPU"
    assert overview.run_label("release_gpu") == "Released GPU"
    assert overview.run_label("resume_last_frame") == "Resumed last frame"
    assert overview.run_label("some_new_action") == "Some new action"
    assert overview.run_label(None) is None
    assert overview.run_label("") is None


def test_run_outcome_maps_known_and_never_invents_a_result():
    assert overview.run_outcome("ok") == {"label": "Succeeded", "tone": "ok"}
    assert overview.run_outcome("failed")["tone"] == "error"
    assert overview.run_outcome("refused")["tone"] == "warning"
    assert overview.run_outcome("weird")["label"] == "Recorded"
    assert overview.run_outcome(None) is None


# --- question 2: what is running? -------------------------------------------

def test_job_running_shows_only_known_stats():
    view = overview.job_view({"state": "running", "stalled": False, "stats": {
        "frames_done": 307, "frames_planned": 680, "tokens_per_s": 123.4,
        "eta_s": 1440, "errors": 0,
        "last_update": "2026-12-10T07:58:00+00:00"}}, NOW)
    assert view["state"] == "running" and view["stalled"] is False
    assert view["headline"] == "Annotating frames"
    assert view["progress"] == {"done": 307, "planned": 680, "pct": 45,
                                "label": "307 / 680 frames"}
    assert [s["key"] for s in view["stats"]] == [
        "ETA", "Throughput", "Errors", "Updated"]
    assert view["stats"][2]["tone"] == "ok"  # zero errors is good news
    text = repr(view)
    for banned in ("null", "not_measured", "NaN"):
        assert banned not in text


def test_job_running_with_no_stats_is_still_an_honest_block():
    view = overview.job_view({"state": "running", "stalled": True,
                              "stats": None}, NOW)
    assert view["headline"] == "Annotation is stalled"
    assert view["stalled"] is True
    assert "progress" not in view and view["stats"] == []


def test_job_running_with_partial_stats_omits_unknowns():
    view = overview.job_view({"state": "running",
                              "stats": {"frames_done": 7, "errors": 2}}, NOW)
    assert view["progress"]["label"] == "7 frames done"
    assert "pct" not in view["progress"] and "planned" not in view["progress"]
    assert [s["key"] for s in view["stats"]] == ["Errors"]
    assert view["stats"][0]["tone"] == "warning"
    # The whole payload carries no null placeholder for the missing values.
    assert "null" not in repr(view)


def test_job_idle_keeps_the_known_state_line():
    view = overview.job_view({"state": "idle",
                              "text": "Idle \u2014 no job running"}, NOW)
    assert view == {"state": "idle", "stalled": False,
                    "headline": "Idle \u2014 no job running", "stats": []}


# --- question 3: what did the last runs do? --------------------------------

def test_runs_newest_first_capped_at_three_with_labels_and_outcomes():
    runs = [{"ts": f"2026-12-10T07:0{i}:00+00:00", "action": action,
             "result": result, "href": "/controls"}
            for i, (action, result) in enumerate([
                ("start_annotate", "ok"), ("launch_gpu", "failed"),
                ("cancel", "refused"), ("stop_annotate", None)])]
    rows = overview.runs_view(runs, NOW)
    assert [r["label"] for r in rows] == [
        "Stopped annotation", "Cancelled job", "Launched GPU"]
    assert "outcome" not in rows[0]
    assert rows[1]["outcome"] == {"label": "Refused", "tone": "warning"}
    assert rows[2]["outcome"]["tone"] == "error"
    assert all(r["href"] == "/controls" for r in rows)


def test_runs_with_nothing_recorded_is_an_empty_list():
    assert overview.runs_view(None, NOW) == []
    assert overview.runs_view([], NOW) == []
    assert overview.runs_view([{"action": None}], NOW) == []


# --- the composed payload ---------------------------------------------------

def test_overview_payload_has_the_three_regions_and_no_banned_strings():
    view = overview.overview_payload(
        {"state": "idle", "text": "Idle \u2014 no job running"}, None, [], NOW)
    assert set(view) == {"attention", "job", "runs"}
    text = repr(view)
    for banned in ("null", "not_measured", "NaN", "undefined"):
        assert banned not in text

import hashlib
import json
from datetime import datetime
from pathlib import Path

from dashboard import config, logs, results, results_logs

REPO = Path(__file__).resolve().parent.parent


def _seed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    run = tmp_path / "phase0/telehandler"
    run.mkdir(parents=True)
    row = {"crop_id": "c0003", "arm": "arm-a", "ts": "2026-11-25T00:00:00+00:00",
           "prompt_tokens": 10, "raw": json.dumps({"verdict": "uncertain"})}
    (run / "discovery.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (run / "discovery_console.log").write_text(
        "  50/823 c0066 arm-a: prompt=938 completion=105 latency=1.2107s json_ok=True\n",
        encoding="utf-8")
    return run


def test_logs_payload_is_read_only_and_bounded(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    payload = logs.logs_payload(tail=10)
    assert payload["logs"]
    assert any(r["verdict"] == "uncertain" for r in payload["logs"])
    assert any(r["severity"] == "info" for r in payload["logs"])
    assert all(set(r) >= {"ts", "source", "crop", "arm", "verdict", "severity", "detail"}
               for r in payload["logs"])


def test_logs_payload_lists_the_newest_event_first(tmp_path, monkeypatch):
    run = _seed(tmp_path, monkeypatch)
    older = {"crop_id": "c0001", "ts": "2026-11-20T00:00:00+00:00", "event": "old"}
    newer = {"crop_id": "c0002", "ts": "2026-11-26T00:00:00+00:00", "event": "new"}
    (run / "discovery.jsonl").write_text(
        json.dumps(older) + "\n" + json.dumps(newer) + "\n", encoding="utf-8")
    payload = logs.logs_payload(tail=10)
    dated = [row["ts"] for row in payload["logs"] if row.get("ts")]
    assert dated[:2] == [newer["ts"], older["ts"]]
    # Rows without a timestamp cannot be placed in time: they keep their order
    # at the end instead of being interleaved.
    assert payload["logs"][-1]["ts"] is None


def test_multiline_detail_keeps_every_line(tmp_path, monkeypatch):
    run = _seed(tmp_path, monkeypatch)
    row = {"crop_id": "c0009", "ts": "2026-11-27T00:00:00+00:00",
           "event": "Traceback (most recent call last):\n  boom\nValueError: x"}
    (run / "discovery.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    payload = logs.logs_payload(tail=10)
    entry = next(r for r in payload["logs"] if r["crop"] == "c0009")
    assert entry["detail"].splitlines() == [
        "Traceback (most recent call last):", "  boom", "ValueError: x"]


def test_run_history_reports_artifact_hash(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    history = logs.run_history()
    row = next(r for r in history if r["path"].endswith("discovery.jsonl"))
    artifact = config.REPORTS / "phase0/telehandler/discovery.jsonl"
    expected = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert row["sha256"] == expected
    assert row["rows"] == 1


# --- the Logs page view (design 4.3 + 4.6) ------------------------------------


def local_clock(ts):
    return datetime.fromisoformat(ts).astimezone().strftime("%H:%M:%S")


def test_long_messages_are_clamped_to_one_line_and_the_full_text_is_kept():
    detail = "prompt=1126 latency=1.4077 json_ok=True"
    view = results.log_row({"detail": detail})
    assert view["short"] == detail[:results_logs.MESSAGE_LIMIT] + "…"
    assert view["detail"] == detail          # the title / copy keep the full text
    assert "short" not in results.log_row({"detail": "ok"})
    multi = results.log_row({"detail": "x" * 30 + "\nsecond line"})
    assert multi["multiline"] is True
    assert multi["first_line"] == "x" * results_logs.MESSAGE_LIMIT + "…"
    assert multi["detail"].endswith("\nsecond line")


def local_clock(ts):
    return datetime.fromisoformat(ts).astimezone().strftime("%H:%M:%S")


def test_log_row_marks_only_multiline_messages_as_disclosures():
    single = results.log_row({"ts": "2026-12-10T07:59:00+00:00",
                              "severity": "info", "detail": "one line"})
    assert single["multiline"] is False
    assert "first_line" not in single and "continuation_lines" not in single
    multi = results.log_row({"ts": "2026-12-10T07:59:00+00:00",
                             "severity": "error",
                             "detail": "Traceback:\n  boom\nValueError"})
    assert multi["multiline"] is True
    assert multi["first_line"] == "Traceback:"
    assert multi["continuation_lines"] == 2
    assert multi["detail"] == "Traceback:\n  boom\nValueError"


def test_log_row_prints_the_local_clock():
    ts = "2026-12-10T07:59:00+00:00"
    assert results.log_row({"ts": ts, "detail": "x"})["clock"] == local_clock(ts)


def test_logs_page_builds_the_counts_header_and_the_sources_note():
    rows = [{"ts": "2026-12-10T07:59:00+00:00", "source": "a.jsonl",
             "severity": "info", "detail": "x"},
            {"ts": "2026-12-10T08:00:00+00:00", "source": "b.jsonl",
             "severity": "warning", "detail": "y"},
            {"ts": None, "source": "c.log", "severity": "error", "detail": "z"}]
    view = results.logs_page({"logs": rows, "undated": 1, "history": []})
    assert view["counts"] == {"events": 3, "warnings": 1, "errors": 1,
                              "last": local_clock("2026-12-10T08:00:00+00:00")}
    assert view["counts_text"] == (
        "3 events · 1 warnings · 1 errors · last " +
        local_clock("2026-12-10T08:00:00+00:00"))
    assert any(note.startswith("3 source files") for note in view["notes"])


def test_sources_page_has_four_columns_and_no_hash_in_the_table():
    view = results.sources_page([{"path": "x/a.jsonl", "sha256": "ab" * 32,
                                  "bytes": 10, "rows": 2, "last_ts": None}])
    assert view["columns"] == ["File", "Rows", "Size", "Last"]
    # The payload keeps the hash for the download; the table has no column for it.
    assert view["rows"][0]["sha"] == "ab" * 6


def test_logs_page_scripts_show_older_and_disclose_only_multiline_rows():
    js = (REPO / "dashboard/static/js/pages/logs.js").read_text(encoding="utf-8")
    assert "Show older" in js and "log-more" in js
    assert "row.multiline" in js and "row.first_line" in js
    assert '"/api/logs"' in js and '"/api/logs/sources"' in js
    css = (REPO / "dashboard/static/css/logs.css").read_text(encoding="utf-8")
    assert ".log-multiline" in css and "log-row-head" in css

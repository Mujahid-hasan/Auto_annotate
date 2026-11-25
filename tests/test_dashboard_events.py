import json
from dashboard.events import append_event, read_events


def test_append_and_read_events(tmp_path):
    path = tmp_path / "events.jsonl"
    first = append_event(path, {"action": "preview", "target": "start"})
    second = append_event(path, {"action": "execute", "target": "start", "result": "ok"})
    rows = read_events(path)
    assert [r["action"] for r in rows] == ["preview", "execute"]
    assert rows[0]["ts"] == first["ts"]
    assert rows[1]["result"] == "ok"
    assert all(set(json.loads(line)) >= {"ts", "action"} for line in path.read_text().splitlines())


def test_read_events_missing_file(tmp_path):
    assert read_events(tmp_path / "missing.jsonl") == []

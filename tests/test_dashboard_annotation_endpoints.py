import json

import pytest
from fastapi.testclient import TestClient

from dashboard import annotation_progress as ap
from dashboard import config
from dashboard.app import app

GOOD = {
    "schema": 1,
    "saved_at": "2026-11-27T10:00:00Z",
    "frames": {
        "a.jpg": {
            "boxes": [{"class": "telehandler", "box_xyxy": [10, 20, 30, 40]}],
            "none": {"telehandler": False, "mixer": True, "person": False},
            "done": False,
        }
    },
}


@pytest.fixture
def harness(tmp_path, monkeypatch):
    store = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    events = tmp_path / "events.jsonl"
    monkeypatch.setattr(ap, "STORE_PATH", store)
    monkeypatch.setattr(ap, "BACKUP_DIR", backups)
    monkeypatch.setattr(config, "EVENTS_PATH", events)
    return TestClient(app), store, events


def test_get_returns_not_found_when_no_store(harness):
    client, store, events = harness
    response = client.get("/api/annotation/gold/progress")
    assert response.status_code == 200
    assert response.json() == {"status": "not_found"}
    assert not store.exists()


def test_post_persists_and_get_reads(harness):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=GOOD)
    assert response.status_code == 200
    assert response.json() == GOOD
    assert client.get("/api/annotation/gold/progress").json() == GOOD
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["action"] == "gold_progress_save"
    assert rows[-1]["result"] == "ok"
    assert rows[-1]["saved_at"] == GOOD["saved_at"]


@pytest.mark.parametrize("bad", [
    {**GOOD, "schema": 9},
    {**GOOD, "destination": "/tmp/override.json"},
    {**GOOD, "filename": "../app.py"},
    {**GOOD, "frames": {"../app.py": {"boxes": [], "none": {}, "done": False}}},
])
def test_post_refuses_bad_payloads_400_without_file_or_save_event(harness, bad):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=bad)
    assert response.status_code == 400
    assert not store.exists()
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    assert rows and rows[-1]["action"] == "gold_progress_refused"


def test_post_refuses_non_object_body(harness):
    client, store, events = harness
    response = client.post("/api/annotation/gold/progress", json=[])
    assert response.status_code == 400
    assert not store.exists()

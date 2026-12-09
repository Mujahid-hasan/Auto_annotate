"""Status-only experiment progress: preview page + read-only JSON seed.

Deliberately no charts, metrics, run tables or GPU data: this page exists so the
owner can watch plan progress while the long implementation runs elsewhere.

Behaviour tests run against a synthetic seed fixture, so updating the real seed
(a status change) never breaks them; a separate test checks the real seed loads.
"""

import json
import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from dashboard import config, experiment_progress, state
from dashboard.app import app

client = TestClient(app)

JSON_PATH = "/api/experiment/progress"
PAGE_PATH = "/experiment/progress"
TASK_ID = re.compile(r"^\d+\.\d+$")

SEED = {
    "updated_at": "2026-12-09T00:00:00+00:00",
    "headline": "Synthetic progress for tests",
    "phases": [
        {"id": str(i), "title": f"Phase {i}", "status":
         "done" if i == 0 else ("current" if i == 1 else "todo"), "note": f"note {i}"}
        for i in range(8)
    ],
    "gates": [
        {"id": f"G{i}", "status": "done" if i == 0 else "todo", "note": f"gate {i}"}
        for i in range(5)
    ],
    "tasks": [
        {"id": "0.1", "title": "Task zero one", "status": "done", "note": "done"},
        {"id": "1.1", "title": "Task one one", "status": "current", "note": "running"},
        {"id": "1.2", "title": "Task one two", "status": "todo", "note": "next"},
    ],
}


@pytest.fixture
def seeded(monkeypatch, tmp_path):
    (tmp_path / "experiment_progress.json").write_text(json.dumps(SEED), encoding="utf-8")
    monkeypatch.setattr(config, "DASHBOARD_DIR", tmp_path)
    return tmp_path


def test_progress_page_is_status_only(seeded):
    r = client.get(PAGE_PATH)
    assert r.status_code == 200, r.text
    html = r.text
    assert "Experiment progress" in html
    assert SEED["headline"] in html
    assert "Last updated" in html
    for i in range(8):
        assert f"Phase {i}" in html, i
    for i in range(5):
        assert f"G{i}" in html, i
    for task in SEED["tasks"]:
        assert task["id"] in html, task["id"]
    # The preview must stay a status view, not a second experiment dashboard.
    for forbidden in ("<canvas", "<table", "/api/metrics", "/api/charts",
                      "eta_s", "GPU", "nvidia-smi"):
        assert forbidden not in html, forbidden


def test_progress_api_returns_the_seed_state(seeded):
    r = client.get(JSON_PATH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data) == {"updated_at", "headline", "phases", "gates", "tasks"}
    assert data["headline"] == SEED["headline"]
    datetime.fromisoformat(data["updated_at"].replace("Z", "+00:00"))

    assert [p["id"] for p in data["phases"]] == [str(i) for i in range(8)]
    for phase in data["phases"]:
        assert set(phase) == {"id", "title", "status", "note"}
        assert phase["status"] in {"done", "current", "todo"}
        assert phase["note"].strip()

    assert [g["id"] for g in data["gates"]] == [f"G{i}" for i in range(5)]
    for gate in data["gates"]:
        assert set(gate) == {"id", "status", "note"}
        assert gate["status"] in {"done", "current", "todo"}

    assert [t["id"] for t in data["tasks"]] == ["0.1", "1.1", "1.2"]
    for task in data["tasks"]:
        assert set(task) == {"id", "title", "status", "note"}
        assert task["status"] in {"done", "current", "todo"}
        assert TASK_ID.match(task["id"])


def test_real_seed_is_valid_and_tracks_every_plan_task():
    """The committed seed must validate and cover the plan's task ids."""
    data = experiment_progress.load()
    assert data["headline"] != experiment_progress.PLACEHOLDER_HEADLINE
    assert [p["id"] for p in data["phases"]] == [str(i) for i in range(8)]
    assert [g["id"] for g in data["gates"]] == [f"G{i}" for i in range(5)]

    ids = [t["id"] for t in data["tasks"]]
    assert len(ids) == len(set(ids)), "duplicate task ids"
    assert len(ids) >= 29, ids
    for task in data["tasks"]:
        assert TASK_ID.match(task["id"]), task["id"]
        assert task["id"].split(".")[0] in {str(i) for i in range(8)}, task["id"]
        assert task["status"] in {"done", "current", "todo"}
        assert task["title"].strip() and task["note"].strip()


def test_existing_frame_progress_endpoint_is_untouched(monkeypatch, seeded):
    """The new state must not shadow /api/progress's frame-ETA contract."""
    sentinel = {"done": 1, "planned": 2, "eta_s": 3.0}
    monkeypatch.setattr(state, "progress_from_file", lambda **kw: dict(sentinel))
    assert client.get("/api/progress").json() == sentinel
    assert client.get("/api/progress", params={"planned": 0}).status_code == 422
    assert client.get(JSON_PATH).json()["headline"] == SEED["headline"]


@pytest.mark.parametrize("content", [
    None,                                  # no seed file at all
    "{not json",                           # malformed JSON
    '{"headline": "unknown shape"}',       # missing required keys
    json.dumps({**SEED, "phases": [{"id": "0", "title": "x", "status": "sideways", "note": "y"}]}),
    json.dumps({**SEED, "tasks": [{"id": "nope", "title": "t", "status": "todo", "note": "n"}]}),
    json.dumps({**SEED, "tasks": [{"id": "1.1", "title": "t", "status": "todo"}]}),
])
def test_unknown_or_malformed_seed_falls_back(monkeypatch, tmp_path, content):
    if content is not None:
        (tmp_path / "experiment_progress.json").write_text(content, encoding="utf-8")
    monkeypatch.setattr(config, "DASHBOARD_DIR", tmp_path)

    r = client.get(JSON_PATH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "unavailable" in data["headline"].lower()
    assert data["phases"] == [] and data["gates"] == [] and data["tasks"] == []

    page = client.get(PAGE_PATH)
    assert page.status_code == 200, page.text
    assert "unavailable" in page.text.lower()

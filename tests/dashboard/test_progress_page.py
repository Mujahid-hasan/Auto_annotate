"""Status-only experiment progress: preview page + read-only JSON seed.

Deliberately no charts, metrics, run tables or GPU data: this page exists so the
owner can watch plan progress while the long implementation runs elsewhere.
"""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from dashboard import config, state
from dashboard.app import app

client = TestClient(app)

JSON_PATH = "/api/experiment/progress"
PAGE_PATH = "/experiment/progress"
HEADLINE = "Phase 0 - benchmark lockdown in progress"
PHASE_IDS = tuple(str(i) for i in range(8))
PHASE_TITLES = (
    "Benchmark lockdown", "Experiment core", "Service adapters", "Stages",
    "Arms", "Scoring and decision", "Dashboard", "Verification and real run",
)
GATE_IDS = tuple(f"G{i}" for i in range(5))


def test_progress_page_is_status_only():
    r = client.get(PAGE_PATH)
    assert r.status_code == 200, r.text
    html = r.text
    assert "Experiment progress" in html
    assert HEADLINE in html
    assert "Last updated" in html
    for title in PHASE_TITLES:
        assert title in html, title
    for gate in GATE_IDS:
        assert gate in html, gate
    # The preview must stay a status view, not a second experiment dashboard.
    for forbidden in ("<canvas", "<table", "/api/metrics", "/api/charts",
                      "eta_s", "GPU", "nvidia-smi"):
        assert forbidden not in html, forbidden


def test_progress_api_returns_the_seed_state():
    r = client.get(JSON_PATH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data) == {"updated_at", "headline", "phases", "gates"}
    assert data["headline"] == HEADLINE
    datetime.fromisoformat(data["updated_at"].replace("Z", "+00:00"))

    assert [p["id"] for p in data["phases"]] == list(PHASE_IDS)
    assert [p["title"] for p in data["phases"]] == list(PHASE_TITLES)
    for phase in data["phases"]:
        assert set(phase) == {"id", "title", "status", "note"}
        assert phase["status"] in {"done", "current", "todo"}
        assert phase["note"].strip()
    assert data["phases"][0]["status"] == "current"
    assert data["phases"][1]["status"] == "todo"

    assert [g["id"] for g in data["gates"]] == list(GATE_IDS)
    for gate in data["gates"]:
        assert set(gate) == {"id", "status", "note"}
        assert gate["status"] in {"done", "current", "todo"}
        assert gate["note"].strip()
    assert data["gates"][0]["status"] == "done"


def test_existing_frame_progress_endpoint_is_untouched(monkeypatch):
    """The new state must not shadow /api/progress's frame-ETA contract."""
    sentinel = {"done": 1, "planned": 2, "eta_s": 3.0}
    monkeypatch.setattr(state, "progress_from_file", lambda **kw: dict(sentinel))
    assert client.get("/api/progress").json() == sentinel
    assert client.get("/api/progress", params={"planned": 0}).status_code == 422
    assert client.get(JSON_PATH).json()["headline"] == HEADLINE


@pytest.mark.parametrize("content", [
    None,                                  # no seed file at all
    "{not json",                           # malformed JSON
    '{"headline": "unknown shape"}',       # missing required keys
    json.dumps({
        "updated_at": "2026-12-09T00:00:00+00:00",
        "headline": "bad status",
        "phases": [{"id": "0", "title": "x", "status": "sideways", "note": "y"}],
        "gates": [],
    }),
])
def test_unknown_or_malformed_seed_falls_back(monkeypatch, tmp_path, content):
    if content is not None:
        (tmp_path / "experiment_progress.json").write_text(content, encoding="utf-8")
    monkeypatch.setattr(config, "DASHBOARD_DIR", tmp_path)

    r = client.get(JSON_PATH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "unavailable" in data["headline"].lower()
    assert data["phases"] == [] and data["gates"] == []

    page = client.get(PAGE_PATH)
    assert page.status_code == 200, page.text
    assert "unavailable" in page.text.lower()

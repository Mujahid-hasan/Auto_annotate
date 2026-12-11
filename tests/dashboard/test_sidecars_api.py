"""API contract for GET /api/experiment/runs/{run_id}/sidecars/{frame}.

The read is allowlisted like the other experiment endpoints: run id through
the store grammar and containment, frame as a manifest lookup key only. A run
without sidecars is a 200 with "not recorded" notes - the sidecars are
optional artifacts, not a reason to 404.
"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import experiment_api
from dashboard.app import app

client = TestClient(app)

RUN_ID = "20261209T140322Z__A3__pilot__ab12cd"
FRAME = "20260907_010840__3391786.jpg"
FRAME_2 = "20260907_010940__3391798.jpg"


def _run_meta(run_id=RUN_ID, frames=(FRAME, FRAME_2)):
    return {
        "schema": 1, "run_id": run_id, "arm": "A3", "split": "pilot",
        "config_sha256": "a" * 64, "git_sha": "b" * 40,
        "frames": list(frames), "benchmark_lock_sha256": "c" * 64,
        "services": {"detector": "yolo11l@9090"},
        "started_at": "2026-12-09T14:03:22Z", "host": "ws-01",
    }


def _verify(frame=FRAME, **overrides):
    row = {"frame": frame, "class": "telehandler",
           "box_xyxy": [10.0, 20.0, 110.0, 220.0], "score": 0.42,
           "decision": "kept", "reason": "yes",
           "reply": '{"arm_attached_to_vehicle": true}'}
    row.update(overrides)
    return row


def _tiles(frame=FRAME, **overrides):
    row = {"frame": frame, "image_size": [320, 240], "tile_size": 160,
           "overlap": 0.2,
           "windows": [[0, 0, 160, 120], [160, 0, 160, 120]]}
    row.update(overrides)
    return row


def _append(path, *rows):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    root = tmp_path / "experiments"
    gold = tmp_path / "gold_set"
    gold.mkdir()
    monkeypatch.setattr(experiment_api, "OUT_ROOT", root)
    monkeypatch.setattr(experiment_api, "FRAME_INDEX_PATH",
                        gold / "frame_index.json")
    return SimpleNamespace(root=root, gold=gold)


@pytest.fixture
def run(isolated):
    run_dir = isolated.root / RUN_ID
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(_run_meta()), encoding="utf-8")
    (run_dir / "stats.jsonl").touch()
    (run_dir / "events.jsonl").touch()
    (run_dir / "predictions.jsonl").touch()
    image = isolated.gold / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    (isolated.gold / "frame_index.json").write_text(json.dumps({
        "schema": 1, "frames": {FRAME: str(image), FRAME_2: str(image)},
    }), encoding="utf-8")
    return run_dir


def url(frame=FRAME, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return (f"/api/experiment/runs/{RUN_ID}/sidecars/{frame}"
            + (f"?{query}" if query else ""))


# --- Containment ------------------------------------------------------------

def test_run_id_allowlist_refuses_traversal(run):
    response = client.get(
        f"/api/experiment/runs/..%5C..%5Cetc/sidecars/{FRAME}")
    assert response.status_code == 400
    assert "run_id" in response.json()["detail"]


def test_unknown_run_is_not_found(run):
    assert client.get(
        f"/api/experiment/runs/no-such-run/sidecars/{FRAME}").status_code == 404


def test_frame_outside_the_manifest_is_not_found(run):
    response = client.get(url(frame="20260907_011040__3391810.jpg"))
    assert response.status_code == 404
    assert "not part of this run" in response.json()["detail"]


def test_frame_traversal_is_not_found(run):
    response = client.get(
        f"/api/experiment/runs/{RUN_ID}/sidecars/..%2F..%2Fsecret.jpg")
    assert response.status_code == 404


# --- The view ---------------------------------------------------------------

def test_missing_sidecars_are_not_recorded_but_the_frame_is_served(run):
    body = client.get(url()).json()
    assert body["frame"] == FRAME
    assert body["image"]["servable"] is True
    # The viewer draws its own SVG overlay, so the served thumbnail is plain
    # (no second box layer or legend underneath it).
    assert body["image"]["url"].endswith(f"/preview/{FRAME}?plain=1")
    assert body["canvas"] == {"width": 320, "height": 240, "source": "image"}
    assert body["tiling"]["recorded"] is False
    assert "not recorded" in body["tiling"]["note"]
    assert body["verify"]["recorded"] is False
    assert "not recorded" in body["verify"]["note"]
    assert body["verify"]["rows"] == []


def test_tiling_windows_and_verify_rows_are_formatted(run):
    _append(run / "tiles.jsonl", _tiles())
    _append(run / "verify_boxes.jsonl", _verify(),
            _verify(decision="dropped", reason="clear_negative", score=0.31))
    body = client.get(url()).json()
    assert [w["key"] for w in body["tiling"]["windows"]] == ["tile-0", "tile-1"]
    assert body["tiling"]["windows"][0]["width"] == 160
    assert body["tiling"]["meta"] == "tile 160 px · overlap 20% · 2 windows"
    assert [row["decision"] for row in body["verify"]["rows"]] == [
        "kept", "dropped"]
    assert body["verify"]["counts"] == "2 boxes recorded · 1 kept · 1 dropped"
    assert body["verify"]["rows"][0]["summary"] == (
        "Kept · telehandler · 0.42 · yes")


def test_filters_are_server_side(run):
    _append(run / "tiles.jsonl", _tiles())
    _append(run / "verify_boxes.jsonl",
            _verify(),
            _verify(decision="dropped", reason="clear_negative"),
            _verify(**{"class": "person"}, reason="score_gate", decision="kept"))
    body = client.get(url(), params={"class": "telehandler",
                                     "reason": "yes"}).json()
    assert body["verify"]["shown"] == 1
    assert body["filters"]["clear_visible"] is True
    assert [row["class"] for row in body["verify"]["rows"]] == ["telehandler"]
    # Tiling is per frame, not per box: a box filter cannot narrow it.
    assert len(body["tiling"]["windows"]) == 2


def test_unknown_filter_value_shows_nothing_and_says_so(run):
    _append(run / "verify_boxes.jsonl", _verify())
    body = client.get(url(), params={"class": "ufo"}).json()
    assert body["verify"]["shown"] == 0
    assert body["verify"]["rows"] == []
    assert any("match the active filters" in note for note in body["notes"])


def test_malformed_rows_are_counted_not_fatal(run):
    _append(run / "verify_boxes.jsonl", _verify(), "{broken}", _verify())
    body = client.get(url()).json()
    assert len(body["verify"]["rows"]) == 1
    joined = " ".join(body["notes"])
    assert "malformed row was skipped" in joined
    assert "duplicate row was ignored" in joined


def test_unservable_image_still_uses_the_sidecar_size(run, isolated):
    (isolated.gold / "frame_index.json").write_text(json.dumps({
        "schema": 1, "frames": {FRAME_2: str(isolated.gold / "frame.png")},
    }), encoding="utf-8")
    _append(run / "tiles.jsonl", _tiles())
    _append(run / "verify_boxes.jsonl", _verify())
    body = client.get(url()).json()
    assert body["image"]["servable"] is False
    assert body["canvas"] == {"width": 320, "height": 240,
                              "source": "sidecar"}
    assert body["verify"]["rows"][0]["rect"] is not None


def test_no_image_and_no_tiles_cannot_place_boxes(run, isolated):
    (isolated.gold / "frame_index.json").write_text(
        json.dumps({"schema": 1, "frames": {}}), encoding="utf-8")
    _append(run / "verify_boxes.jsonl", _verify())
    body = client.get(url()).json()
    assert body["canvas"] is None
    assert body["verify"]["rows"][0]["rect"] is None
    assert any("listed but not drawn" in note for note in body["notes"])

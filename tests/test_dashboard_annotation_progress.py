import json

import pytest

from dashboard import annotation_progress as ap
from dashboard import config


def payload(stamp="2026-11-27T10:00:00Z", frames=None):
    return {
        "schema": 1,
        "saved_at": stamp,
        "frames": frames if frames is not None else {
            "a.jpg": {
                "boxes": [{"class": "person", "box_xyxy": [1, 2, 3, 4]}],
                "none": {"telehandler": False, "mixer": True, "person": False},
                "done": False,
            }
        },
    }


def test_load_missing_returns_not_found(tmp_path):
    assert ap.load(path=tmp_path / "none.json") == {"status": "not_found"}


def test_load_corrupt_returns_not_found(tmp_path):
    path = tmp_path / "gold.json"
    path.write_text("{not json", encoding="utf-8")
    assert ap.load(path=path) == {"status": "not_found"}


def test_save_round_trip(tmp_path):
    path = tmp_path / "gold.json"
    doc = ap.save(payload(), path=path, backup_dir=tmp_path / "backups",
                  now="2026-11-27T10:00:00Z")
    assert doc["saved_at"] == "2026-11-27T10:00:00Z"
    assert ap.load(path=path) == doc
    assert json.loads(path.read_text(encoding="utf-8")) == doc


@pytest.mark.parametrize("bad", [
    {"schema": 2, "saved_at": "2026-11-27T10:00:00Z", "frames": {}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z", "frames": {},
     "destination": "/tmp/elsewhere.json"},
    {"schema": 1, "saved_at": "not-a-time", "frames": {}},
    {"schema": 1, "saved_at": "TZ", "frames": {}},
    {"schema": 1, "saved_at": "T/evilZ", "frames": {}},
    {"schema": 1, "saved_at": "2026-13-01T00:00:00Z", "frames": {}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z\n", "frames": {}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"../app.py": {"boxes": [], "none": {}, "done": False}}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"a.jpg": {"boxes": [{"class": "bird", "box_xyxy": [0, 0, 1, 1]}],
                          "none": {}, "done": False}}},
    {"schema": 1, "saved_at": "2026-11-27T10:00:00Z",
     "frames": {"a.jpg": {"boxes": [], "none": {"person": "yes"}, "done": False}}},
])
def test_save_refuses_bad_payloads_without_writing(tmp_path, bad):
    path = tmp_path / "gold.json"
    with pytest.raises(ValueError):
        ap.save(bad, path=path, backup_dir=tmp_path / "backups")
    assert not path.exists()


def test_five_backups_rotate(tmp_path):
    path = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    for i in range(7):
        stamp = "2026-11-27T10:%02d:00Z" % i
        ap.save(payload(stamp=stamp), path=path, backup_dir=backups, now=stamp)
    names = sorted(item.name for item in backups.iterdir())
    assert len(names) == 5
    assert names[-1].endswith("10-06-00Z.json")
    assert names[0].endswith("10-02-00Z.json")
    assert ap.load(path=path)["saved_at"] == "2026-11-27T10:06:00Z"


def test_failed_replace_keeps_last_good_file(tmp_path, monkeypatch):
    path = tmp_path / "gold.json"
    backups = tmp_path / "backups"
    ap.save(payload(), path=path, backup_dir=backups, now="2026-11-27T10:00:00Z")
    before = path.read_bytes()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(ap.os, "replace", boom)
    with pytest.raises(OSError):
        ap.save(payload(stamp="2026-11-27T10:01:00Z"), path=path,
                backup_dir=backups, now="2026-11-27T10:01:00Z")
    assert path.read_bytes() == before
    assert sorted(p.name for p in backups.glob("annotation_gold.*.json"))


def test_runtime_gold_store_is_ignored():
    text = (config.REPO / ".gitignore").read_text(encoding="utf-8")
    lines = text.splitlines()
    for entry in ("dashboard/annotation_gold.json",
                  "dashboard/annotation_gold.json.tmp",
                  "dashboard/annotation_gold.json.*.tmp",
                  "dashboard/annotation_gold.backups/"):
        assert entry in lines, entry

"""Benchmark lockdown (Task 0.1).

Written first (TDD RED): the modules under test do not exist yet. All fixtures
live in tmp_path; the real benchmark JSONs are never opened for writing.
"""

import json
import sys

import pytest

from conftest import REPO, run_script

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

LOCKED = ("gold_annotation.json", "gold_manifest.json", "gold_references.json")
CLASSES = ("person", "telehandler", "mixer")
SEED = 20261209
VERIFY_SCRIPT = REPO / "scripts" / "annotation" / "verify_benchmark.py"


def _frames():
    frames = []
    for i in range(15):
        frames.append({
            "image": f"shared_{i:02d}.jpg",
            "sets": ["shared"],
            "states": {c: "present" for c in CLASSES},
        })
    for i in range(15):
        frames.append({
            "image": f"person_{i:02d}.jpg",
            "sets": ["person"],
            "states": {
                "person": "present",
                "telehandler": "present" if i < 6 else "verified absent",
                "mixer": "verified absent",
            },
        })
    return frames


def _benchmark(tmp_path):
    base = tmp_path / "gold_set"
    base.mkdir()
    payloads = {
        "gold_annotation.json": {"schema_version": 1, "frames": [], "boxes": []},
        "gold_manifest.json": {"schema_version": 1, "frames": _frames()},
        "gold_references.json": {"schema_version": 1, "person": {},
                                 "telehandler": {}, "mixer": {}},
    }
    for name, payload in payloads.items():
        (base / name).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return base


def _build_lock(base, lock_path):
    from lock_benchmark import write_lock

    return write_lock(base, lock_path, seed=SEED)


def test_lock_has_all_hashes_split_and_threshold(tmp_path):
    base = _benchmark(tmp_path)
    lock_path = tmp_path / "benchmark.lock.json"
    _build_lock(base, lock_path)

    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    assert lock["schema"] == 1
    assert lock["iou_threshold"] == 0.5
    assert set(lock["files"]) == set(LOCKED)
    for name in LOCKED:
        assert len(lock["files"][name]["sha256"]) == 64
        assert lock["files"][name]["bytes"] == (base / name).stat().st_size
    assert lock["split"]["seed"] == SEED


def test_verify_ok_and_split_disjoint_union_30(tmp_path):
    from verify_benchmark import verify_benchmark

    base = _benchmark(tmp_path)
    lock_path = tmp_path / "benchmark.lock.json"
    _build_lock(base, lock_path)

    assert verify_benchmark(lock_path, base) == 0
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    pilot, sealed = lock["split"]["pilot"], lock["split"]["sealed"]
    assert len(pilot) == 10 and len(sealed) == 20
    assert not (set(pilot) & set(sealed))
    assert len(set(pilot) | set(sealed)) == 30


@pytest.mark.parametrize("victim", LOCKED)
def test_one_byte_change_fails_verification(tmp_path, victim):
    from verify_benchmark import check, verify_benchmark

    base = _benchmark(tmp_path)
    lock_path = tmp_path / "benchmark.lock.json"
    _build_lock(base, lock_path)
    assert check(lock_path, base) == []

    # Flip exactly one byte (schema_version 1 -> 2) while keeping valid JSON.
    target = base / victim
    raw = target.read_bytes()
    marker = b'"schema_version": 1'
    idx = raw.index(marker) + len(marker) - 1
    changed = bytearray(raw)
    changed[idx] = ord("2")
    assert bytes(changed) != raw
    target.write_bytes(bytes(changed))

    problems = check(lock_path, base)
    assert problems
    assert any(victim in p for p in problems)
    with pytest.raises(SystemExit) as exc:
        verify_benchmark(lock_path, base)
    assert exc.value.code == 1


def test_cli_exits_1_and_prints_problem(tmp_path, capsys):
    from verify_benchmark import verify_benchmark

    base = _benchmark(tmp_path)
    lock_path = tmp_path / "benchmark.lock.json"
    _build_lock(base, lock_path)

    missing = base / "gold_references.json"
    missing.unlink()
    with pytest.raises(SystemExit) as exc:
        verify_benchmark(lock_path, base)
    assert exc.value.code == 1
    printed = capsys.readouterr().out
    assert "gold_references.json" in printed

    proc = run_script(VERIFY_SCRIPT, str(lock_path), str(base))
    assert proc.returncode == 1
    assert "gold_references.json" in proc.stdout


@pytest.mark.parametrize("payload, marker", [
    ("[]", "lock"),
    ('{"files": []}', "files"),
    ('{"split": []}', "split"),
    ("MISSING", "cannot read lock file"),
])
def test_check_returns_problems_for_invalid_lock(tmp_path, payload, marker):
    """check() must never raise on malformed locks - it returns problem strings."""
    from verify_benchmark import check

    base = _benchmark(tmp_path)
    lock_path = tmp_path / "invalid.lock.json"
    if payload != "MISSING":
        lock_path.write_text(payload, encoding="utf-8")

    problems = check(lock_path, base)
    assert problems
    assert all(isinstance(p, str) and p for p in problems)
    assert any(marker in p for p in problems)


def test_write_lock_creates_missing_output_directory(tmp_path):
    from lock_benchmark import write_lock

    base = _benchmark(tmp_path)
    out = tmp_path / "nested" / "deeper" / "benchmark.lock.json"
    result = write_lock(base, out, seed=SEED)
    assert result == out
    assert out.is_file()
    assert json.loads(out.read_text(encoding="utf-8"))["schema"] == 1


def test_iou_threshold_is_single_sourced_from_lock_benchmark(tmp_path, monkeypatch):
    """verify_benchmark must use lock_benchmark.IOU_THRESHOLD, not a literal."""
    import importlib

    import lock_benchmark as lb
    import verify_benchmark as vb

    base = _benchmark(tmp_path)
    lock_path = tmp_path / "benchmark.lock.json"
    lb.write_lock(base, lock_path, seed=SEED, iou_threshold=0.7)

    monkeypatch.setattr(lb, "IOU_THRESHOLD", 0.7)
    try:
        reloaded = importlib.reload(vb)
        assert reloaded.check(lock_path, base) == []
    finally:
        monkeypatch.undo()
        importlib.reload(vb)

"""Stratified pilot/sealed split (Task 0.2).

Written first (TDD RED): the module under test does not exist yet.
The fixtures are synthetic copies of the gold manifest's *shape* so the test
never reads or writes the real benchmark files.
"""

import json
import sys

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

SEED = 20261209
CLASSES = ("person", "telehandler", "mixer")


def _frames():
    """30 frames mirroring the gold manifest: 15 shared (all classes present),
    15 person-only frames (person always present, telehandler on 6)."""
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


def _write_manifest(tmp_path):
    base = tmp_path / "gold_set"
    base.mkdir()
    (base / "gold_manifest.json").write_text(
        json.dumps({"schema_version": 1, "frames": _frames()}, indent=2) + "\n",
        encoding="utf-8",
    )
    return base


def test_split_sizes_and_disjoint_completeness(tmp_path):
    from split_pilot_sealed import split_frames

    frames = _frames()
    pilot, sealed = split_frames(frames, seed=SEED)

    assert len(pilot) == 10
    assert len(sealed) == 20
    assert not (set(pilot) & set(sealed))
    assert set(pilot) | set(sealed) == {f["image"] for f in frames}


def test_split_is_stratified_by_sets(tmp_path):
    from split_pilot_sealed import split_frames

    frames = _frames()
    pilot, sealed = split_frames(frames, seed=SEED)
    shared = {f["image"] for f in frames if f["sets"] == ["shared"]}
    person = {f["image"] for f in frames if f["sets"] == ["person"]}

    assert len(set(pilot) & shared) == 5
    assert len(set(sealed) & shared) == 10
    assert len(set(pilot) & person) == 5
    assert len(set(sealed) & person) == 10


def test_each_half_has_every_class_present(tmp_path):
    from split_pilot_sealed import split_frames

    frames = _frames()
    pilot, sealed = split_frames(frames, seed=SEED)
    by_name = {f["image"]: f for f in frames}

    for half in (pilot, sealed):
        half_frames = [by_name[name] for name in half]
        for cls in CLASSES:
            assert any(f["states"][cls] == "present" for f in half_frames), (
                cls, half)


def test_split_is_reproducible_and_seed_sensitive(tmp_path):
    from split_pilot_sealed import split_frames

    frames = _frames()
    first = split_frames(frames, seed=SEED)
    assert first == split_frames(frames, seed=SEED)
    assert first != split_frames(frames, seed=SEED + 1)


def test_split_reads_manifest_from_directory(tmp_path):
    from split_pilot_sealed import split_from_manifest

    base = _write_manifest(tmp_path)
    pilot, sealed = split_from_manifest(base / "gold_manifest.json", seed=SEED)
    assert len(pilot) == 10 and len(sealed) == 20
    assert not (set(pilot) & set(sealed))


def test_selection_is_hash_ordered_not_rng_ordered(tmp_path):
    """Selection must be a sha256 ranking, stable across Python versions."""
    import hashlib

    from split_pilot_sealed import split_frames

    frames = _frames()
    groups = {}
    for frame in frames:
        groups.setdefault(frame["sets"][0], []).append(frame["image"])

    expected = []
    for key in sorted(groups):
        ranked = sorted(
            sorted(groups[key]),
            key=lambda name: hashlib.sha256(
                f"{SEED}:{key}:{name}".encode("utf-8")).hexdigest(),
        )
        expected.extend(ranked[:5])

    pilot, sealed = split_frames(frames, seed=SEED)
    assert pilot == sorted(expected)
    assert sealed == sorted(f["image"] for f in frames
                            if f["image"] not in set(expected))

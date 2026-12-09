"""Frame index: manifest basename -> absolute image path (Task 0.3).

Written first (TDD RED): ``make_frame_index`` does not exist yet. Every fixture
lives in ``tmp_path``; the real Datasets and gold_set are never written to.
"""

import json
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

DATASETS = {
    "telehandler": "telehandler_all_all_20261107_122637",
    "mixer": "concrete_mixer_truck_all_all_20261103_172908",
    "person": "person_rawp23_all_20261113_210759",
}


def _write_dataset(root, cls, basenames):
    """Create Datasets/<dataset>/annotations.json plus the referenced images."""
    dataset_dir = root / DATASETS[cls]
    image_dir = dataset_dir / "images" / "dump"
    image_dir.mkdir(parents=True)
    rows = []
    for name in basenames:
        image = image_dir / name
        image.write_bytes(b"fake-jpeg")
        rows.append({"image": f"images/dump/{name}", "boxes": []})
    (dataset_dir / "annotations.json").write_text(
        json.dumps(rows, indent=2) + "\n", encoding="utf-8")


@pytest.fixture
def datasets_root(tmp_path):
    """Three synthetic datasets: a shared frame in both machines, one person."""
    root = tmp_path / "Datasets"
    _write_dataset(root, "telehandler", ["shared_00.jpg"])
    _write_dataset(root, "mixer", ["shared_00.jpg"])
    _write_dataset(root, "person", ["person_00.jpg"])
    return root


@pytest.fixture
def manifest_path(tmp_path, datasets_root):
    path = tmp_path / "gold_set" / "gold_manifest.json"
    path.parent.mkdir()
    frames = [
        {"image": "shared_00.jpg", "sets": ["shared"]},
        {"image": "person_00.jpg", "sets": ["person"]},
    ]
    path.write_text(
        json.dumps({"schema_version": 1, "frames": frames}, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def test_every_manifest_basename_resolves_to_existing_file(manifest_path, datasets_root):
    from make_frame_index import build_index

    index = build_index(manifest_path, datasets_root)

    frames = index["frames"]
    assert set(frames) == {"shared_00.jpg", "person_00.jpg"}
    for basename, path in frames.items():
        assert path.endswith(basename)
        assert Path(path).is_absolute()
        assert Path(path).is_file()


def test_three_datasets_are_represented(datasets_root):
    from make_frame_index import load_dataset_images

    indexes = load_dataset_images(datasets_root)

    assert set(indexes) == {"telehandler", "mixer", "person"}
    # The shared frame exists in both machine datasets; person has its own.
    assert "shared_00.jpg" in indexes["telehandler"]
    assert "shared_00.jpg" in indexes["mixer"]
    assert "person_00.jpg" in indexes["person"]


def test_duplicate_basename_resolves_deterministically(datasets_root, manifest_path):
    from make_frame_index import build_index

    frames = build_index(manifest_path, datasets_root)["frames"]

    # Identical copies exist in telehandler and mixer; DATASETS order decides.
    assert DATASETS["telehandler"] in frames["shared_00.jpg"]
    assert DATASETS["person"] in frames["person_00.jpg"]


def test_missing_basename_raises_clear_error(tmp_path, datasets_root):
    from make_frame_index import FrameNotFoundError, build_index

    manifest = tmp_path / "gold_manifest.json"
    manifest.write_text(
        json.dumps({"frames": [{"image": "ghost_frame.jpg", "sets": ["shared"]}]}),
        encoding="utf-8",
    )

    with pytest.raises(FrameNotFoundError) as exc:
        build_index(manifest, datasets_root)

    message = str(exc.value)
    assert "ghost_frame.jpg" in message
    for cls in DATASETS:
        assert cls in message


def test_missing_image_file_raises_clear_error(tmp_path, datasets_root):
    from make_frame_index import FrameNotFoundError, build_index

    # The annotation row names the frame but the image is gone from disk.
    (datasets_root / DATASETS["person"] / "images" / "dump" / "person_00.jpg").unlink()
    manifest = tmp_path / "gold_manifest.json"
    manifest.write_text(
        json.dumps({"frames": [{"image": "person_00.jpg", "sets": ["person"]}]}),
        encoding="utf-8",
    )

    with pytest.raises(FrameNotFoundError) as exc:
        build_index(manifest, datasets_root)

    assert "person_00.jpg" in str(exc.value)


def test_write_index_creates_parent_directory(tmp_path, manifest_path, datasets_root):
    from make_frame_index import write_index

    out = tmp_path / "nested" / "frame_index.json"
    result = write_index(out, manifest_path, datasets_root)

    assert result == out
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert set(payload["frames"]) == {"shared_00.jpg", "person_00.jpg"}
    assert set(payload["datasets"]) == {"telehandler", "mixer", "person"}

import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "model_comparison"))

from freeze_export import freeze_export, ExportError


def _zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def test_freeze_writes_a_deterministic_fingerprint(tmp_path):
    src = _zip(tmp_path / "in.zip", {"images/a.jpg": b"a", "labels/a.txt": b"0 0.5 0.5 0.2 0.2"})
    first = freeze_export(src, tmp_path / "out1")
    second = freeze_export(src, tmp_path / "out2")
    assert first["dataset_fingerprint"] == second["dataset_fingerprint"]
    assert first["source_sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert first["files"] == 2
    assert (tmp_path / "out1" / "images" / "a.jpg").read_bytes() == b"a"
    assert (tmp_path / "out1" / "labels" / "a.txt").read_bytes() == b"0 0.5 0.5 0.2 0.2"
    assert first["entries"] == [
        {"path": "images/a.jpg", "sha256": hashlib.sha256(b"a").hexdigest()},
        {"path": "labels/a.txt", "sha256": hashlib.sha256(b"0 0.5 0.5 0.2 0.2").hexdigest()},
    ]


def test_path_traversal_is_rejected(tmp_path):
    src = _zip(tmp_path / "evil.zip", {"safe.txt": b"ok", "../escape.txt": b"x"})
    with pytest.raises(ExportError, match="unsafe path"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("member", ["/etc/passwd", "C:evil.txt", "C:/evil.txt"])
def test_rooted_and_drive_relative_members_are_rejected(tmp_path, member):
    src = _zip(tmp_path / "evil.zip", {"safe.txt": b"ok", member: b"x"})
    with pytest.raises(ExportError, match="unsafe path"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_unjudged_boxes_are_refused(tmp_path):
    src = _zip(tmp_path / "in.zip", {"images/a.jpg": b"a",
                                     "crops/unjudged/excavator/x.jpg": b"x"})
    with pytest.raises(ExportError, match="unjudged"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_unjudged_is_matched_case_insensitively(tmp_path):
    src = _zip(tmp_path / "in.zip", {"images/a.jpg": b"a",
                                     "crops/Unjudged/excavator/x.jpg": b"x"})
    with pytest.raises(ExportError, match="unjudged"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_directory_members_are_skipped(tmp_path):
    src = _zip(tmp_path / "in.zip", {"images/": b"", "images/a.jpg": b"a"})
    manifest = freeze_export(src, tmp_path / "out")
    assert manifest["files"] == 1
    assert manifest["entries"] == [
        {"path": "images/a.jpg", "sha256": hashlib.sha256(b"a").hexdigest()},
    ]
    assert (tmp_path / "out" / "images" / "a.jpg").read_bytes() == b"a"


def test_duplicate_members_are_rejected(tmp_path):
    src = tmp_path / "dup.zip"
    with zipfile.ZipFile(src, "w") as archive:
        archive.writestr("a.txt", b"1")
        archive.writestr("a.txt", b"2")
    with pytest.raises(ExportError, match="duplicate"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_bad_zip_raises_and_leaves_nothing_behind(tmp_path):
    src = tmp_path / "bad.zip"
    src.write_bytes(b"not a zip")
    with pytest.raises(ExportError):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "out").exists()

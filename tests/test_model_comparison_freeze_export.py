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


def test_path_traversal_is_rejected(tmp_path):
    src = _zip(tmp_path / "evil.zip", {"../escape.txt": b"x"})
    with pytest.raises(ExportError, match="unsafe path"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()


def test_unjudged_boxes_are_refused(tmp_path):
    src = _zip(tmp_path / "in.zip", {"crops/unjudged/excavator/x.jpg": b"x"})
    with pytest.raises(ExportError, match="unjudged"):
        freeze_export(src, tmp_path / "out")

"""Ticket 12a - opaque working-crop viewer adapter."""

import hashlib
import json

import pytest

import hitl_round as hr
import pipeline
import view_crop


CLASS = "concrete_mixer_truck"


@pytest.fixture()
def crop_scope(tmp_path):
    out = tmp_path / "reports" / "confirmation" / CLASS
    crop = out / "staged" / "c0107.jpg"
    crop.parent.mkdir(parents=True)
    crop.write_bytes(b"verified crop bytes")
    manifest = {
        "crop_id": "c0107",
        "file": "staged/c0107.jpg",
        "width": 20,
        "height": 10,
        "bytes": crop.stat().st_size,
        "sha256": hashlib.sha256(crop.read_bytes()).hexdigest(),
    }
    (out / "manifest_working.jsonl").write_text(
        json.dumps(manifest) + "\n", encoding="utf-8")
    ctx = pipeline.PipelineContext(
        class_name=CLASS,
        experiment="confirmation",
        repo=tmp_path,
        config={"templates": {}},
        cfg={},
        dataset_dir=tmp_path / "dataset",
        decision_bar=tmp_path / "decision-bar.md",
        definition_file=tmp_path / "definition.md",
        out_dir=out,
        expected_counts={},
    )
    return hr.WorkingScope(ctx), crop.resolve()


def test_view_crop_resolves_manifest_id_verifies_hash_and_calls_injected_opener(
        crop_scope):
    scope, expected = crop_scope
    opened = []

    resolved = view_crop.view_crop(scope, "c0107", opener=opened.append)

    assert resolved == expected
    assert opened == [expected]


def test_view_crop_refuses_unknown_held_or_path_like_ids_without_opening(
        crop_scope):
    scope, _expected = crop_scope
    opened = []

    for crop_id in ("c9999", "../manifest_held.jsonl", "staged_held/c0107.jpg"):
        with pytest.raises(hr.ScopeError, match="unknown working crop"):
            view_crop.view_crop(scope, crop_id, opener=opened.append)

    assert opened == []


def test_view_crop_detects_byte_drift_before_calling_opener(crop_scope):
    scope, crop = crop_scope
    opened = []
    crop.write_bytes(b"tampered")

    with pytest.raises(hr.ScopeError, match="hash drift"):
        view_crop.view_crop(scope, "c0107", opener=opened.append)

    assert opened == []

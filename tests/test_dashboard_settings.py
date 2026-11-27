import json

import pytest

from dashboard import config, settings


def test_all_four_workflows_are_allowlisted_with_config_defaults():
    assert set(settings.WORKFLOWS) == {
        "crop-verification", "annotation", "classifier", "inference"}
    cv = settings.get_settings("crop-verification")
    assert cv["classes"] == list(config.CLASSES)
    assert cv["vllm_url"] == config.SERVER_URL + "/v1"
    assert cv["model"] == "qwen3-vl-verification"
    assert cv["prompt_mode"] == "strict"
    ann = settings.get_settings("annotation")
    assert ann["dataset"] == settings.DATASETS[0]
    assert ann["box_rule"] == "whole"
    assert ann["discriminators"] == "sharpened"


def test_classifier_defaults_match_the_legacy_shape():
    body = settings.get_settings("classifier")
    assert body["score_files"] == sorted(config.SCORES_FILES)
    assert body["curve_files"] == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


@pytest.mark.parametrize("workflow", ["../app.py", "nope", "", None])
def test_unknown_workflow_refused(workflow):
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.get_settings(workflow)


def test_unknown_field_refused():
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.effective("crop-verification", {"rm_rf": True})


@pytest.mark.parametrize("bad", [
    {"model": "not-a-model"},
    {"classes": ["../escape"]},
    {"prompt_mode": "ignore-all-rules"},
    {"limit": -1},
    {"limit": "1; rm -rf /"},
    {"output": "../../app.py"},
])
def test_bad_values_refused(bad):
    with pytest.raises(ValueError):
        settings.effective("crop-verification", bad)


@pytest.mark.parametrize("path", [
    "../app.py", "/etc/passwd", r"C:\Windows\win.ini",
    "Datasets/../app.py", "reports/../../CLAUDE.md",
])
def test_path_traversal_and_absolute_paths_refused(path):
    with pytest.raises(ValueError, match="not allowlisted"):
        settings.effective("crop-verification", {"annotations": path})


def test_allowed_path_is_normalised_to_repo_relative_posix():
    out = settings.effective("crop-verification",
                             {"annotations": "reports/annotation/telehandler/annotations.json"})
    assert out["annotations"] == "reports/annotation/telehandler/annotations.json"


def test_save_is_atomic_and_only_persists_allowlisted_fields(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_PATH", path)
    saved = settings.save_settings("crop-verification", {"limit": 5})
    assert saved["limit"] == 5
    assert json.loads(path.read_text(encoding="utf-8"))["crop-verification"]["limit"] == 5
    assert not (tmp_path / "settings.json.tmp").exists()
    assert settings.get_settings("crop-verification")["limit"] == 5


def test_defaults_never_come_from_the_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    out = settings.effective("crop-verification", {"limit": 1})
    assert out["model"] == "qwen3-vl-verification"

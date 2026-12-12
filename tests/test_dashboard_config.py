from dashboard import config


def test_safety_constants():
    assert config.ALLOWED_GPUS == ("1", "2")
    assert config.FORBIDDEN_GPUS == ("0", "5")
    assert config.MAXLEN_FRAME == 65536
    assert config.MAXLEN_CROP == 8192
    assert config.SERVER_PORT == 9013
    assert config.TASKS == ("annotate_full", "annotate_verify150")
    assert config.STATE_PATH.name == "state.json"
    assert config.EVENTS_PATH.name == "events.jsonl"
    assert config.CLASSIFIER_RESULTS_ROOT.name == "model_comparison"
    # Slice 6b: HTTP-first GPU telemetry with a gated, capped SSH fallback.
    assert config.GPU_AGENT_PORT == 9014
    assert config.GPU_AGENT_TIMEOUT_S == 3
    assert config.GPU_REFRESH_SECONDS == 60
    assert config.SSH_SAMPLE_COOLDOWN_S == 600
    assert config.SSH_SAMPLE_BACKOFF_MAX_S == 7200

def test_classifier_results_roots_default_to_checkout_and_sibling_worktrees(monkeypatch, tmp_path):
    from pathlib import Path
    monkeypatch.delenv(config.CLASSIFIER_RESULTS_ENV, raising=False)
    repo = tmp_path / "Auto_annotate"
    own = repo / "reports" / "model_comparison"
    own.mkdir(parents=True)
    worktrees = tmp_path / "Auto_annotate-worktrees"
    other = worktrees / "classifier-comparison" / "reports" / "model_comparison"
    other.mkdir(parents=True)
    (worktrees / "not-a-checkout").mkdir()
    monkeypatch.setattr(config, "REPO", repo)
    monkeypatch.setattr(config, "CLASSIFIER_RESULTS_ROOT", own)
    monkeypatch.setattr(config, "CLASSIFIER_WORKTREES_DIR", worktrees)
    assert config.classifier_results_roots() == [own, other]


def test_classifier_results_roots_env_override_is_a_pathsep_list(monkeypatch, tmp_path):
    import os
    first, second = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv(config.CLASSIFIER_RESULTS_ENV,
                       f"{first}{os.pathsep}{second}{os.pathsep}")
    assert config.classifier_results_roots() == [first, second]


def test_classifier_results_roots_dedupe_and_ignore_blank_entries(monkeypatch, tmp_path):
    import os
    monkeypatch.setenv(config.CLASSIFIER_RESULTS_ENV,
                       f"{tmp_path}{os.pathsep}{tmp_path}{os.pathsep}")
    assert config.classifier_results_roots() == [tmp_path]

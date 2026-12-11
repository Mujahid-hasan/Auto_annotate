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

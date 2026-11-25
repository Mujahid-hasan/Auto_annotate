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

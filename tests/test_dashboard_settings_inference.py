import pytest

from dashboard import config, settings


EXPECTED = {
    "image", "vllm_url", "model", "classes", "prompt_mode",
    "score", "box_rule", "discriminators", "max_tokens",
}


def test_inference_fields_are_allowlisted():
    fields = settings.FIELDS["inference"]
    assert set(fields) == EXPECTED
    assert fields["model"].choices == settings.MODELS
    assert fields["classes"].choices == config.CLASSES
    assert fields["prompt_mode"].choices == settings.PROMPT_MODES
    assert fields["box_rule"].choices == settings.BOX_RULES
    assert fields["discriminators"].choices == settings.DISCRIMINATORS
    assert fields["vllm_url"].choices == settings.VLLM_URLS
    assert fields["score"].nullable is True


def test_inference_effective_refuses_unknown_and_unsafe_values():
    with pytest.raises(ValueError):
        settings.effective("inference", {"model": "evil-model"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"vllm_url": "http://attacker.example/v1"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"classes": ["not-a-class"]})
    with pytest.raises(ValueError):
        settings.effective("inference", {"prompt_mode": "anything"})
    with pytest.raises(ValueError):
        settings.effective("inference", {"max_tokens": 10 ** 9})


def test_inference_resolve_path_is_repo_rooted_and_contained():
    resolved = settings.resolve_path("reports/annotation/gold_set/annotate.html")
    assert resolved == (config.REPO / "reports/annotation/gold_set/annotate.html").resolve()
    with pytest.raises(ValueError):
        settings.resolve_path("../app.py")
    with pytest.raises(ValueError):
        settings.resolve_path(r"C:\Windows\win.ini")

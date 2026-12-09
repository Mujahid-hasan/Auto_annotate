"""VLM verifier client (Task 2.4).

Written first (TDD RED): ``experiment.services.vlm_client`` did not exist
when this file was written. The model replies are synthetic fixtures -
messy LLM-style output written by hand, not recorded from a server (the
VLM is not reachable) - and the network seam is injected, so no test here
touches the network. Contract:
``docs/experiments/services.md`` section 3 (the VLM call path in
``scripts/annotation/vlm.py``).
"""
import base64
import io
import json
import sys

import pytest
from PIL import Image

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

# Synthetic messy replies (the VLM server is unreachable; nothing here is
# recorded live).

# The six yes/no questions of the yaml's feature_question.
FEATURE_KEYS = (
    "chassis_visible", "arm_attached_to_vehicle", "telescopic_arm",
    "pivot_low_at_rear", "front_mast", "wide_bucket_at_front",
)

CLEAN_REPLY = (
    '{"chassis_visible": true, "arm_attached_to_vehicle": true, '
    '"telescopic_arm": true, "pivot_low_at_rear": true, '
    '"front_mast": false, "wide_bucket_at_front": false}')

# A realistic reply: prose, a fence, mixed yes/no spellings, a numeric
# answer and a trailing comma before the closing brace.
FENCED_REPLY = """Here is my read of the crop:

```json
{
  "chassis_visible": "Yes",
  "arm_attached_to_vehicle": "YES",
  "telescopic_arm": true,
  "pivot_low_at_rear": 1,
  "front_mast": "no",
  "wide_bucket_at_front": "No",
}
```

The arm is attached to a visible chassis."""

SINGLE_QUOTED_REPLY = (
    "The answers are {'chassis_visible': 'yes', "
    "'arm_attached_to_vehicle': 'no', 'telescopic_arm': True} as far as "
    "I can tell.")

# The yaml also asks for the tip, which is not a yes/no question.
TIP_REPLY = (
    '{"chassis_visible": "yes", "tip": "forks", "front_mast": "no"}')

PROSE_ONLY_REPLY = (
    "I think this is a telehandler: the boom pivots low at the rear.")

TRUNCATED_REPLY = '{"chassis_visible": "yes", "arm_attached_to_vehicle":'


# --- parsing the model's answers -------------------------------------------

def test_fenced_reply_with_prose_and_yes_no_variants_parses():
    from experiment.services.vlm_client import parse_answers

    answers = parse_answers(FENCED_REPLY)

    assert answers == {
        "chassis_visible": True,
        "arm_attached_to_vehicle": True,
        "telescopic_arm": True,
        "pivot_low_at_rear": True,
        "front_mast": False,
        "wide_bucket_at_front": False,
    }


def test_single_quoted_python_literal_parses():
    from experiment.services.vlm_client import parse_answers

    assert parse_answers(SINGLE_QUOTED_REPLY) == {
        "chassis_visible": True,
        "arm_attached_to_vehicle": False,
        "telescopic_arm": True,
    }


@pytest.mark.parametrize("raw, expected", [
    ("yes", True), ("Yes", True), ("YES.", True), ("true", True),
    ("y", True), (1, True), (True, True),
    ("no", False), ("NO", False), ("false", False), ("n", False),
    (0, False), (False, False),
])
def test_yes_no_variants_normalize(raw, expected):
    from experiment.services.vlm_client import parse_answers

    assert parse_answers('{"q": %s}' % json.dumps(raw)) == {"q": expected}


def test_missing_keys_are_left_out():
    from experiment.services.vlm_client import parse_answers

    assert parse_answers('{"chassis_visible": "yes"}') == {
        "chassis_visible": True}


def test_empty_object_has_no_answers():
    from experiment.services.vlm_client import parse_answers

    assert parse_answers("{}") == {}


def test_first_object_wins_over_later_prose_braces():
    from experiment.services.vlm_client import parse_answers

    reply = '{"chassis_visible": "yes"}\nNote {the tip is not visible}'

    assert parse_answers(reply) == {"chassis_visible": True}


def test_object_after_a_balanced_prose_brace_still_parses():
    from experiment.services.vlm_client import parse_answers

    reply = 'The tip looks like {forks} to me.\n{"chassis_visible": "yes"}'

    assert parse_answers(reply) == {"chassis_visible": True}


def test_object_after_an_unbalanced_prose_brace_still_parses():
    from experiment.services.vlm_client import parse_answers

    reply = 'The tip is {forks\n{"chassis_visible": "yes"}'

    assert parse_answers(reply) == {"chassis_visible": True}


def test_echoed_schema_template_does_not_hide_the_answer():
    from experiment.services.vlm_client import parse_answers

    reply = (
        'The schema was {"chassis_visible": true|false, '
        '"arm_attached_to_vehicle": true|false} and the answer is '
        '{"chassis_visible": "yes", "arm_attached_to_vehicle": "no"}')

    assert parse_answers(reply) == {
        "chassis_visible": True, "arm_attached_to_vehicle": False}


def test_keys_prefer_an_object_that_answers_them():
    from experiment.services.vlm_client import parse_answers

    reply = '{"note": "yes"}\n{"chassis_visible": "yes"}'

    assert parse_answers(reply, keys=["chassis_visible"]) == {
        "chassis_visible": True}


def test_braces_inside_a_string_do_not_end_the_object():
    from experiment.services.vlm_client import parse_answers

    reply = '{"tip": "bucket {wide} and }", "chassis_visible": "yes"}'

    assert parse_answers(reply, keys=["chassis_visible"]) == {
        "chassis_visible": True}


def test_keys_limits_parsing_to_the_requested_questions():
    from experiment.services.vlm_client import parse_answers

    assert parse_answers(TIP_REPLY, keys=FEATURE_KEYS) == {
        "chassis_visible": True, "front_mast": False}


def test_non_yes_no_answer_is_unparseable():
    from experiment.services.vlm_client import VlmParseError, parse_answers

    with pytest.raises(VlmParseError, match="tip"):
        parse_answers(TIP_REPLY)


@pytest.mark.parametrize("value", [2, None, "Yes, clearly visible"])
def test_non_yes_no_answer_values_are_rejected(value):
    from experiment.services.vlm_client import VlmParseError, parse_answers

    with pytest.raises(VlmParseError):
        parse_answers('{"q": %s}' % json.dumps(value))


@pytest.mark.parametrize("reply", [
    '["chassis_visible", "yes"]', "{1, 2}", "42",
])
def test_non_object_json_reply_is_unparseable(reply):
    from experiment.services.vlm_client import VlmParseError, parse_answers

    with pytest.raises(VlmParseError):
        parse_answers(reply)


@pytest.mark.parametrize("reply", [
    "", "   ", PROSE_ONLY_REPLY, "```json\n```", TRUNCATED_REPLY,
])
def test_reply_without_a_complete_object_is_unparseable(reply):
    from experiment.services.vlm_client import VlmParseError, parse_answers

    with pytest.raises(VlmParseError):
        parse_answers(reply)


def test_parse_error_is_a_value_error():
    from experiment.services.vlm_client import VlmParseError

    assert issubclass(VlmParseError, ValueError)


# --- the computed rule ------------------------------------------------------

@pytest.mark.parametrize("answers, required, expected", [
    ({"a": True, "b": True}, ["a", "b"], True),
    ({"a": True, "b": False}, ["a", "b"], False),
    ({"a": True}, [], True),
    ({"a": True}, ["a", "b"], False),
    ({"a": True, "x": False}, ["a"], True),
    ({}, ["a"], False),
], ids=["all-yes", "one-no", "empty-required", "missing-key",
        "extra-keys-ignored", "empty-answers"])
def test_is_machine_is_all_of_the_required_answers(
        answers, required, expected):
    from experiment.services.vlm_client import is_machine

    assert is_machine(answers, required) is expected


# --- the network seam -------------------------------------------------------

@pytest.fixture
def crop(tmp_path):
    """A real (tiny) image file, so encoding is exercised, not mocked."""
    path = tmp_path / "crop.png"
    Image.new("RGB", (7, 5), (10, 20, 30)).save(path)
    return path


class FakeCall:
    """Stands in for ``vlm.call_vlm``: records the request, returns a reply."""

    def __init__(self, content):
        self.content = content
        self.image_b64 = None
        self.prompt = None

    def __call__(self, image_b64, prompt):
        self.image_b64 = image_b64
        self.prompt = prompt
        return {"choices": [{"message": {"content": self.content}}]}, 0.5


def test_verify_sends_the_crop_and_returns_parsed_answers(crop):
    from experiment.services.vlm_client import VlmVerifier

    call = FakeCall(FENCED_REPLY)

    answers = VlmVerifier(call=call).verify(
        crop, "FEATURE QUESTION", FEATURE_KEYS)

    assert answers["chassis_visible"] is True
    assert answers["front_mast"] is False
    assert call.prompt == "FEATURE QUESTION"
    sent = base64.b64decode(call.image_b64)
    assert sent[:2] == b"\xff\xd8"  # JPEG magic: the VLM payload is JPEG
    assert Image.open(io.BytesIO(sent)).size == (7, 5)


def test_verify_forwards_keys_to_the_parser(crop):
    from experiment.services.vlm_client import VlmVerifier

    # The tip answer is not yes/no: parsing it would raise, so a returned
    # answer proves keys reached the parser.
    answers = VlmVerifier(call=FakeCall(TIP_REPLY)).verify(
        crop, "Q", ["chassis_visible"])

    assert answers == {"chassis_visible": True}


def test_verify_requires_keys(crop):
    from experiment.services.vlm_client import VlmVerifier

    with pytest.raises(TypeError):
        VlmVerifier(call=FakeCall(CLEAN_REPLY)).verify(crop, "Q")


def test_verify_reply_without_content_is_unparseable(crop):
    from experiment.services.vlm_client import VlmParseError, VlmVerifier

    def call(image_b64, prompt):
        return {"choices": []}, 0.1

    with pytest.raises(VlmParseError):
        VlmVerifier(call=call).verify(crop, "Q", FEATURE_KEYS)


def test_verify_does_not_swallow_service_errors(crop):
    from experiment.services.vlm_client import VlmVerifier

    def call(image_b64, prompt):
        raise ConnectionError("vlm down")

    with pytest.raises(ConnectionError):
        VlmVerifier(call=call).verify(crop, "Q", FEATURE_KEYS)


def test_default_call_is_the_shared_vlm_call_path(crop, monkeypatch):
    from experiment.services import vlm_client

    seen = []

    def fake_call(image_b64, prompt):
        seen.append(prompt)
        return {"choices": [{"message": {"content": CLEAN_REPLY}}]}, 0.1

    monkeypatch.setattr(vlm_client, "call_vlm", fake_call)

    answers = vlm_client.VlmVerifier().verify(crop, "Q", FEATURE_KEYS)

    assert seen == ["Q"]
    assert answers["telescopic_arm"] is True

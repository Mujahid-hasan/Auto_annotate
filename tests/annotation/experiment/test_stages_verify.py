"""verify stage (Task 3.3).

Written first (TDD RED): ``experiment.stages.verify`` did not exist when
this file was written.

The stage crops each box from its frame, asks the VLM the class's feature
question and computes the verdict from the answers with the class's feature
rule. Class knowledge comes from the discriminator yaml files, so several
tests load the real ``configs/discriminators_telehandler.yaml`` and assert
the prompt and keys are the file's, not a hardcoded copy.

Every service is faked: the verifier is a fake except in the end-to-end
tests, which use the real ``VlmVerifier`` over an injected ``call`` (no
network), and the cropper is injected except where a real tiny image proves
the crop.
"""
import base64
import io
import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

TELEHANDLER = REPO / "configs" / "discriminators_telehandler.yaml"
PERSON = REPO / "configs" / "discriminators_person.yaml"
FRAME = (2048, 1536)

# A full, rule-satisfying telehandler answer: every positive evidence yes,
# both veto flags no, an allowed tip.
GOOD_TELEHANDLER_REPLY = (
    '{"chassis_visible": true, "arm_attached_to_vehicle": true, '
    '"telescopic_arm": true, "pivot_low_at_rear": true, '
    '"front_mast": false, "wide_bucket_at_front": false, "tip": "forks"}')


def _box(cls="telehandler", xyxy=(0, 0, 100, 100), score=0.25,
         sources=("detect",)):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _ctx(frame_path=Path("frame.jpg"), image_size=FRAME):
    from experiment.stages import FrameContext

    return FrameContext(frame_path, image_size, "A1", 0, None)


def _spec(cls="telehandler", question="Q?", rule=None):
    from experiment.stages.verify import DiscriminatorSpec

    return DiscriminatorSpec(
        cls=cls, labels=(cls,), question=question,
        rule=dict(rule if rule is not None else {"require_all": ["boom"]}))


class FakeCropper:
    """Injected cropper: opens no image, one distinct token per box."""

    def __init__(self):
        self.calls = []

    def __call__(self, frame_path, box, pad):
        self.calls.append((frame_path, box, pad))
        return f"crop-{len(self.calls)}"


class FakeVerifier:
    """Injected feature verifier: per-call answers or raised errors."""

    def __init__(self, answers=None, errors=None):
        self.answers = dict(answers or {})  # call index -> answers
        self.errors = dict(errors or {})    # call index -> exception
        self.calls = []

    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        index = len(self.calls)
        self.calls.append((image_b64, prompt, tuple(keys), tuple(text_keys)))
        if index in self.errors:
            raise self.errors[index]
        return self.answers.get(index, {})


# --- keep / drop: the rule decides, the stage obeys -------------------------

def test_yes_keeps_the_box_and_tags_verify():
    from experiment.stages.verify import make_verify

    box = _box()
    verifier = FakeVerifier({0: {"boom": True}})

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(_ctx(), [box])

    assert out == [_box(sources=("detect", "verify"))]


def test_yes_does_not_duplicate_an_existing_verify_tag():
    from experiment.stages.verify import make_verify

    box = _box(sources=("detect", "verify"))

    out = make_verify(
        FakeVerifier({0: {"boom": True}}), {"telehandler": _spec()},
        cropper=FakeCropper())(_ctx(), [box])

    assert out == [box]


def test_no_drops_the_box():
    from experiment.stages.verify import make_verify

    verifier = FakeVerifier({0: {"boom": False}})

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(_ctx(), [_box()])

    assert out == []
    assert len(verifier.calls) == 1  # a parsed no is never retried


def test_an_unanswered_required_question_is_ambiguous_and_kept():
    """A no built only from a missing answer is not a parsed negative."""
    from experiment.stages.verify import make_verify

    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier({0: {"something_else": True}}), {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["ambiguous"] == 1
    assert ctx.stage_counts["verify"]["rejected"] == 0


def test_an_empty_answer_set_is_kept_and_counted_as_an_error():
    """Nothing parsed is unusable, not a no: keep and count it."""
    from experiment.stages.verify import make_verify

    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier({0: {}}), {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["verify_error"] == 1


# --- selective verify: the score gate ---------------------------------------
# The A3 pilot measured verify dropping 15 TP and 15 FP; above detector score
# 0.5 the drops were 10 TP / 4 FP, below it 5 TP / 11 FP. A confident box is
# kept without asking the VLM, and skipped boxes carry their own provenance.

def test_a_high_score_box_skips_the_vlm_and_is_kept():
    from experiment.stages.verify import make_verify

    box = _box(score=0.9, sources=("detect", "tile"))
    verifier = FakeVerifier({0: {"boom": False}})  # would have said no
    ctx = _ctx()

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [box])

    assert out == [
        _box(score=0.9, sources=("detect", "tile", "verify_skipped"))]
    assert verifier.calls == []  # the VLM was never asked
    assert ctx.stage_counts["verify"]["skipped"] == 1
    assert ctx.stage_counts["verify"]["rejected"] == 0


def test_the_score_gate_is_inclusive():
    from experiment.stages.verify import make_verify

    verifier = FakeVerifier()
    ctx = _ctx()

    make_verify(
        verifier, {"telehandler": _spec()}, cropper=FakeCropper(),
        protect_score=0.6)(ctx, [_box(score=0.6)])

    assert verifier.calls == []
    assert ctx.stage_counts["verify"]["skipped"] == 1


def test_the_score_gate_is_configurable():
    from experiment.stages.verify import make_verify

    verifier = FakeVerifier({0: {"boom": True}})
    ctx = _ctx()

    out = make_verify(
        verifier, {"telehandler": _spec()}, cropper=FakeCropper(),
        protect_score=0.6)(ctx, [_box(score=0.59)])

    assert len(verifier.calls) == 1
    assert [box.sources for box in out] == [("detect", "verify")]


def test_protect_score_none_disables_the_gate():
    from experiment.stages.verify import make_verify

    verifier = FakeVerifier({0: {"boom": True}})
    ctx = _ctx()

    out = make_verify(
        verifier, {"telehandler": _spec()}, cropper=FakeCropper(),
        protect_score=None)(ctx, [_box(score=0.99)])

    assert len(verifier.calls) == 1
    assert [box.sources for box in out] == [("detect", "verify")]
    assert ctx.stage_counts["verify"]["skipped"] == 0


@pytest.mark.parametrize("bad_score", [-0.1, 1.5, "0.5", True])
def test_a_bad_protect_score_is_rejected(bad_score):
    from experiment.stages.verify import make_verify

    with pytest.raises(ValueError, match="protect_score"):
        make_verify(FakeVerifier(), {}, cropper=FakeCropper(),
                    protect_score=bad_score)


# --- selective verify: a drop needs a parsed negative ----------------------
# The rule treats a missing answer as not-yes, so a partial reply can read as
# a no. That inferred no is ambiguous, not evidence: only a no that survives
# answering every missing question in the model's favour drops a box.

@pytest.mark.parametrize("answers", [
    {"boom": True},
    {"front_mast": False},
    {"tip": "forks"},
    {"boom": True, "tip": "forks"},
    {"something_else": True},
])
def test_a_box_is_never_dropped_without_a_negative_answer(answers):
    from experiment.stages.verify import make_verify

    box = _box()
    ctx = _ctx()
    spec = _spec(rule={
        "require_all": ["boom"], "veto_flags": ["front_mast"],
        "veto_tips": ["hook on a cable"], "allowed_tips": ["forks"]})

    out = make_verify(
        FakeVerifier({0: answers}), {"telehandler": spec},
        cropper=FakeCropper())(ctx, [box])

    assert len(out) == 1  # never dropped: no answer here is a negative
    assert (out[0].cls, out[0].xyxy) == (box.cls, box.xyxy)
    assert ctx.stage_counts["verify"]["rejected"] == 0


def test_an_explicit_veto_is_a_negative_even_when_required_keys_are_missing():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={
        "require_all": ["boom"], "veto_flags": ["front_mast"]})
    ctx = _ctx()

    out = make_verify(
        FakeVerifier({0: {"front_mast": True}}), {"telehandler": spec},
        cropper=FakeCropper())(ctx, [_box()])

    assert out == []
    assert ctx.stage_counts["verify"]["rejected"] == 1


def test_a_missing_tip_is_ambiguous_when_the_rule_allows_only_some_tips():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={"require_all": ["boom"], "allowed_tips": ["forks"]})
    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier({0: {"boom": True}}), {"telehandler": spec},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["ambiguous"] == 1


def test_an_empty_tip_is_treated_as_missing():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={"require_all": ["boom"], "allowed_tips": ["forks"]})
    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier({0: {"boom": True, "tip": ""}}), {"telehandler": spec},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["ambiguous"] == 1


# --- the rule's vetoes ------------------------------------------------------

def test_a_vetoed_tip_drops_the_box():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={
        "require_all": ["boom"], "veto_tips": ["hook on a cable"]})
    verifier = FakeVerifier({0: {"boom": True, "tip": "a hook on a cable"}})

    out = make_verify(
        verifier, {"telehandler": spec},
        cropper=FakeCropper())(_ctx(), [_box()])

    assert out == []
    assert verifier.calls[0][3] == ("tip",)  # the tip was asked for


def test_an_allowed_tip_is_kept_and_an_unlisted_tip_is_dropped():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={"require_all": ["boom"], "allowed_tips": ["forks"]})
    verifier = FakeVerifier({
        0: {"boom": True, "tip": "forks"},
        1: {"boom": True, "tip": "bucket"},
    })
    ctx = _ctx()
    boxes = [_box(xyxy=(0, 0, 10, 10)), _box(xyxy=(20, 20, 30, 30))]

    out = make_verify(
        verifier, {"telehandler": spec}, cropper=FakeCropper())(ctx, boxes)

    assert [box.xyxy for box in out] == [(0, 0, 10, 10)]
    assert ctx.stage_counts["verify"]["accepted"] == 1
    assert ctx.stage_counts["verify"]["rejected"] == 1


def test_a_veto_flag_drops_the_box():
    from experiment.stages.verify import make_verify

    spec = _spec(rule={
        "require_all": ["boom"], "veto_flags": ["front_mast"]})
    verifier = FakeVerifier({0: {"boom": True, "front_mast": True}})

    out = make_verify(
        verifier, {"telehandler": spec},
        cropper=FakeCropper())(_ctx(), [_box()])

    assert out == []


def test_tip_is_only_requested_when_the_rule_reads_it():
    from experiment.stages.verify import make_verify

    no_tip = FakeVerifier({0: {"boom": True}})
    tip_rule = FakeVerifier({0: {"boom": True, "tip": "forks"}})
    specs = {"telehandler": _spec(rule={"require_all": ["boom"]})}
    tip_specs = {"telehandler": _spec(rule={
        "require_all": ["boom"], "allowed_tips": ["forks"]})}

    make_verify(no_tip, specs, cropper=FakeCropper())(_ctx(), [_box()])
    make_verify(tip_rule, tip_specs, cropper=FakeCropper())(_ctx(), [_box()])

    assert no_tip.calls[0][3] == ()
    assert tip_rule.calls[0][3] == ("tip",)


# --- failures: fail-open, never a silent drop -------------------------------

@pytest.mark.parametrize("error", [
    ConnectionError("vlm down"),
    TimeoutError("timed out"),
    RuntimeError("http 500"),
])
def test_a_service_error_keeps_the_box_and_counts_it(error):
    from experiment.stages.verify import make_verify

    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier(errors={0: error}), {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["verify_error"] == 1


def test_an_unparseable_reply_keeps_the_box_and_counts_it():
    from experiment.services.vlm_client import VlmParseError
    from experiment.stages.verify import make_verify

    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier(errors={0: VlmParseError("no object")}),
        {"telehandler": _spec()}, cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["verify_error"] == 1


def test_a_cropper_failure_keeps_the_box_and_counts_it():
    from experiment.stages.verify import make_verify

    def broken_cropper(frame_path, box, pad):
        raise OSError("unreadable frame")

    box = _box()
    ctx = _ctx()

    out = make_verify(
        FakeVerifier(), {"telehandler": _spec()},
        cropper=broken_cropper)(ctx, [box])

    assert out == [box]
    assert ctx.stage_counts["verify"]["verify_error"] == 1


def test_continues_after_one_failure():
    from experiment.stages.verify import make_verify

    first = _box(xyxy=(0, 0, 10, 10))
    second = _box(xyxy=(20, 20, 30, 30))
    verifier = FakeVerifier(
        {1: {"boom": True}}, errors={0: ConnectionError("vlm down")})
    ctx = _ctx()

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [first, second])

    assert out[0] == first
    assert out[1] == _box(xyxy=(20, 20, 30, 30),
                          sources=("detect", "verify"))
    assert ctx.stage_counts["verify"]["verify_error"] == 1


def test_a_class_without_a_spec_passes_through_untouched_and_counted():
    from experiment.stages.verify import make_verify

    box = _box("person")
    ctx = _ctx()
    verifier = FakeVerifier()

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, [box])

    assert out == [box]
    assert verifier.calls == []
    assert ctx.stage_counts["verify"]["no_spec"] == 1


def test_interrupts_propagate():
    from experiment.stages.verify import make_verify

    class Interrupting(FakeVerifier):
        def verify_b64(self, image_b64, prompt, keys, text_keys=()):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        make_verify(
            Interrupting(), {"telehandler": _spec()},
            cropper=FakeCropper())(_ctx(), [_box()])


# --- counts and the cropper ------------------------------------------------

def test_counts_are_recorded_on_the_context():
    from experiment.stages.verify import make_verify

    boxes = [
        _box("telehandler", (0, 0, 10, 10)),   # accepted
        _box("telehandler", (20, 20, 30, 30)),  # rejected
        _box("telehandler", (40, 40, 50, 50)),  # error
        _box("person", (60, 60, 70, 70)),       # no spec
    ]
    verifier = FakeVerifier(
        {0: {"boom": True}, 1: {"boom": False}},
        errors={2: ConnectionError("vlm down")})
    ctx = _ctx()

    out = make_verify(
        verifier, {"telehandler": _spec()},
        cropper=FakeCropper())(ctx, boxes)

    assert [box.cls for box in out] == [
        "telehandler", "telehandler", "person"]
    assert ctx.stage_counts["verify"] == {
        "accepted": 1, "rejected": 1, "verify_error": 1, "no_spec": 1,
        "skipped": 0, "ambiguous": 0}


def test_counts_exist_even_with_no_boxes():
    from experiment.stages.verify import make_verify

    ctx = _ctx()

    make_verify(
        FakeVerifier(), {}, cropper=FakeCropper())(ctx, [])

    assert ctx.stage_counts["verify"] == {
        "accepted": 0, "rejected": 0, "verify_error": 0, "no_spec": 0,
        "skipped": 0, "ambiguous": 0}


def test_the_cropper_is_called_once_per_box_with_the_pad():
    from experiment.stages.verify import make_verify

    box = _box()
    cropper = FakeCropper()
    verifier = FakeVerifier({0: {"boom": True}})

    make_verify(
        verifier, {"telehandler": _spec()},
        cropper=cropper, pad=0.25)(_ctx(), [box])

    assert cropper.calls == [(Path("frame.jpg"), box, 0.25)]
    assert verifier.calls[0][0] == "crop-1"  # the cropper's payload


@pytest.mark.parametrize("bad_pad", [-0.1, "0.5", True])
def test_a_bad_pad_is_rejected(bad_pad):
    from experiment.stages.verify import make_verify

    with pytest.raises(ValueError, match="pad"):
        make_verify(FakeVerifier(), {}, cropper=FakeCropper(), pad=bad_pad)


# --- the yaml is the only source of class knowledge -------------------------

def test_load_discriminator_spec_reads_the_telehandler_yaml():
    from experiment.stages.verify import load_discriminator_spec

    raw = yaml.safe_load(TELEHANDLER.read_text(encoding="utf-8"))

    spec = load_discriminator_spec(TELEHANDLER)

    assert spec.cls == "telehandler"
    assert spec.labels == tuple(raw["labels"])
    assert spec.question == raw["feature_question"]
    assert spec.rule == raw["feature_rule"]
    assert spec.question.strip()
    assert spec.rule["require_all"]


def test_every_rule_key_is_asked_in_the_yaml_question():
    """The loaded question and keys are the file's, not a hardcoded copy."""
    from experiment.stages.verify import load_discriminator_spec
    from verify import feature_keys

    spec = load_discriminator_spec(TELEHANDLER)

    for key in feature_keys(spec.rule):
        assert key in spec.question, key
    assert "tip" in spec.question


def test_the_stage_prompt_and_keys_come_from_the_loaded_yaml():
    from experiment.stages.verify import load_discriminator_spec, make_verify
    from verify import feature_keys, feature_prompt

    spec = load_discriminator_spec(TELEHANDLER)
    answers = {key: False for key in feature_keys(spec.rule)}
    for key in spec.rule["require_all"]:
        answers[key] = True
    answers["tip"] = "forks"
    verifier = FakeVerifier({0: answers})

    out = make_verify(
        verifier, {"telehandler": spec},
        cropper=FakeCropper())(_ctx(), [_box()])

    assert [box.sources for box in out] == [("detect", "verify")]
    _image, prompt, keys, text_keys = verifier.calls[0]
    assert prompt == feature_prompt(spec.question)
    assert keys == tuple(feature_keys(spec.rule))
    assert text_keys == ("tip",)


def test_the_person_rule_never_asks_for_a_tip():
    from experiment.stages.verify import load_discriminator_spec, make_verify

    spec = load_discriminator_spec(PERSON)
    verifier = FakeVerifier({0: {"human_feature_visible": True}})

    out = make_verify(
        verifier, {"person": spec},
        cropper=FakeCropper())(_ctx(), [_box("person")])

    assert len(out) == 1
    assert verifier.calls[0][3] == ()


@pytest.mark.parametrize("broken, key", [
    ({"labels": [], "feature_question": "Q"}, "feature_rule"),
    ({"labels": [], "feature_rule": {"require_all": ["a"]}},
     "feature_question"),
    ({"feature_question": "Q", "feature_rule": {"require_all": ["a"]}},
     "labels"),
])
def test_load_discriminator_spec_rejects_a_missing_key(
        tmp_path, broken, key):
    from experiment.stages.verify import load_discriminator_spec

    broken = dict(broken, meta={"class": "telehandler"})
    path = tmp_path / "disc.yaml"
    path.write_text(yaml.safe_dump(broken), encoding="utf-8")

    with pytest.raises(ValueError, match=key):
        load_discriminator_spec(path)


def test_load_discriminator_spec_rejects_a_missing_class(tmp_path):
    from experiment.stages.verify import load_discriminator_spec

    path = tmp_path / "disc.yaml"
    path.write_text(yaml.safe_dump({
        "labels": [], "feature_question": "Q",
        "feature_rule": {"require_all": ["a"]}}), encoding="utf-8")

    with pytest.raises(ValueError, match="meta.class"):
        load_discriminator_spec(path)


# --- end to end through the real client and a real crop ---------------------

def _png(tmp_path, size=(200, 200)):
    path = tmp_path / "frame.png"
    Image.new("RGB", size, (10, 20, 30)).save(path)
    return path


def test_real_client_and_cropper_keep_a_matching_box(tmp_path):
    from experiment.services.vlm_client import VlmVerifier
    from experiment.stages.verify import load_discriminator_spec, make_verify
    from verify import feature_prompt

    frame = _png(tmp_path)
    spec = load_discriminator_spec(TELEHANDLER)
    sent = {}

    def call(image_b64, prompt):
        sent["image"], sent["prompt"] = image_b64, prompt
        return {"choices": [{"message": {
            "content": GOOD_TELEHANDLER_REPLY}}]}, 0.1

    ctx = _ctx(frame, (200, 200))
    box = _box(xyxy=(50, 50, 150, 150))

    out = make_verify(
        VlmVerifier(call=call), {"telehandler": spec},
        pad=0.5)(ctx, [box])

    assert [box.sources for box in out] == [("detect", "verify")]
    assert sent["prompt"] == feature_prompt(spec.question)
    crop = Image.open(io.BytesIO(base64.b64decode(sent["image"])))
    # 100 px box + 50 px pad each side, clamped to the 200 px frame.
    assert crop.size == (200, 200)


def test_real_client_parse_error_keeps_the_box_and_counts_it(tmp_path):
    from experiment.services.vlm_client import VlmVerifier
    from experiment.stages.verify import load_discriminator_spec, make_verify

    frame = _png(tmp_path)
    spec = load_discriminator_spec(TELEHANDLER)

    def call(image_b64, prompt):
        return {"choices": [{"message": {
            "content": "I cannot tell from this crop."}}]}, 0.1

    ctx = _ctx(frame, (200, 200))

    out = make_verify(
        VlmVerifier(call=call), {"telehandler": spec},
        pad=0.0)(ctx, [_box(xyxy=(50, 50, 150, 150))])

    assert len(out) == 1
    assert ctx.stage_counts["verify"]["verify_error"] == 1

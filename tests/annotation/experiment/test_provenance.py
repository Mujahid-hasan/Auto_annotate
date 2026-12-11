"""Per-stage box provenance sidecars: verify_boxes.jsonl and tiles.jsonl.

Written first (TDD RED): ``experiment.record.ProvenanceRecorder`` did not
exist when this file was written.

The run store keeps only surviving boxes (predictions.jsonl); these additive
sidecars keep what each stage saw, kept and threw away, so a dashboard can
show the tiling grid, the detected boxes, and the dropped ones. They are
OPTIONAL artifacts: a run that never ran a recording stage has no sidecar,
and a reader must treat a missing file as "not recorded", never as empty.

Every row is buffered per frame and flushed per frame by the runner, so a
crash keeps every completed frame (and the rows of the frame that failed).
"""
import json
import sys
from pathlib import Path

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

FRAME = "frame_01.jpg"
FRAME_SIZE = (2048, 1536)
TILE_SIZE = 1024
OVERLAP = 0.2

VERIFY_FIELDS = {
    "frame", "class", "box_xyxy", "score", "decision", "reason", "reply"}
TILE_FIELDS = {"frame", "image_size", "tile_size", "overlap", "windows"}


def _jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]


def _box(cls="telehandler", xyxy=(0, 0, 100, 100), score=0.25,
         sources=("detect",)):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


def _spec(cls="telehandler", rule=None):
    from experiment.stages.verify import DiscriminatorSpec

    return DiscriminatorSpec(
        cls=cls, labels=(cls,), question="Q?",
        rule=dict(rule if rule is not None else {"require_all": ["boom"]}))


def _ctx(recorder, frame=FRAME, image_size=FRAME_SIZE):
    from experiment.stages import FrameContext

    return FrameContext(
        Path(frame), image_size, "A3", 0, None, provenance=recorder)


class FakeCropper:
    """Injected verify cropper: opens no image, one token per box."""

    def __call__(self, frame_path, box, pad):
        return "crop"


class FakeTileCropper:
    """Injected detect cropper: writes nothing, one path per tile."""

    def __init__(self):
        self.calls = []

    def __call__(self, frame_path, tile):
        self.calls.append((frame_path, tile))
        return Path(f"tile-{len(self.calls)}.jpg")


class FakeDetector:
    """Injected detector: no boxes, calls recorded."""

    def __init__(self):
        self.calls = []

    def detect(self, image_path):
        self.calls.append(image_path)
        return []


class FakeVerifier:
    """Injected feature verifier: per-call answers or raised errors."""

    def __init__(self, answers=None, errors=None):
        self.answers = dict(answers or {})
        self.errors = dict(errors or {})
        self.calls = []

    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        index = len(self.calls)
        self.calls.append((image_b64, prompt, tuple(keys), tuple(text_keys)))
        if index in self.errors:
            raise self.errors[index]
        return self.answers.get(index, {})


def _verify(recorder, boxes, verifier, spec=None, protect_score=0.5):
    from experiment.stages.verify import make_verify

    ctx = _ctx(recorder)
    recorder.begin_frame(FRAME)
    out = make_verify(
        verifier, {"telehandler": spec or _spec()},
        cropper=FakeCropper(), protect_score=protect_score)(ctx, boxes)
    recorder.flush_frame()
    return out


# --- verify_boxes.jsonl: one row per evaluated box --------------------------

def test_a_kept_box_is_recorded_as_yes(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)

    out = _verify(recorder, [_box()], FakeVerifier({0: {"boom": True}}))

    assert [box.sources for box in out] == [("detect", "verify")]
    rows = _jsonl(tmp_path / "verify_boxes.jsonl")
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == VERIFY_FIELDS
    assert row == {
        "frame": FRAME,
        "class": "telehandler",
        "box_xyxy": [0, 0, 100, 100],
        "score": 0.25,
        "decision": "kept",
        "reason": "yes",
        "reply": '{"boom": true}',
    }


def test_a_score_gated_box_is_recorded_without_a_reply(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)
    verifier = FakeVerifier({0: {"boom": False}})  # would have said no

    _verify(recorder, [_box(score=0.9)], verifier)

    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert (row["decision"], row["reason"], row["reply"]) == (
        "kept", "score_gate", "")
    assert verifier.calls == []


def test_a_dropped_clear_negative_is_recorded(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)

    out = _verify(recorder, [_box()], FakeVerifier({0: {"boom": False}}))

    assert out == []
    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert (row["decision"], row["reason"]) == ("dropped", "clear_negative")
    assert row["reply"] == '{"boom": false}'


def test_an_ambiguous_keep_is_recorded(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)

    out = _verify(
        recorder, [_box()], FakeVerifier({0: {"something_else": True}}))

    assert len(out) == 1
    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert (row["decision"], row["reason"]) == ("kept", "ambiguous")


def test_a_verify_error_keep_is_recorded_with_the_error_text(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)

    out = _verify(
        recorder, [_box()],
        FakeVerifier(errors={0: ConnectionError("vlm down")}))

    assert len(out) == 1
    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert (row["decision"], row["reason"]) == ("kept", "verify_error")
    assert "ConnectionError: vlm down" in row["reply"]


def test_a_class_without_a_spec_is_recorded(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)

    _verify(recorder, [_box("person")], FakeVerifier())

    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert (row["class"], row["decision"], row["reason"], row["reply"]) == (
        "person", "kept", "no_spec", "")


def test_the_reply_excerpt_is_bounded(tmp_path):
    from experiment.record import REPLY_MAX_CHARS, ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)
    spec = _spec(rule={"require_all": ["boom"], "allowed_tips": ["forks"]})

    _verify(
        recorder, [_box()],
        FakeVerifier({0: {"boom": True, "tip": "x" * 500}}), spec=spec)

    row = _jsonl(tmp_path / "verify_boxes.jsonl")[0]
    assert len(row["reply"]) == REPLY_MAX_CHARS


# --- tiles.jsonl: the window plan actually used -----------------------------

def test_tile_windows_are_recorded_for_a_known_frame(tmp_path):
    from experiment.record import ProvenanceRecorder
    from experiment.stages.detect import make_detect
    from experiment.stages.tile import tile_windows

    recorder = ProvenanceRecorder(tmp_path)
    ctx = _ctx(recorder)
    recorder.begin_frame(FRAME)

    make_detect(
        FakeDetector(), FakeTileCropper(), tile_size=TILE_SIZE,
        overlap=OVERLAP)(ctx, [])
    recorder.flush_frame()

    rows = _jsonl(tmp_path / "tiles.jsonl")
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == TILE_FIELDS
    assert row["frame"] == FRAME
    assert row["image_size"] == list(FRAME_SIZE)
    assert row["tile_size"] == TILE_SIZE
    assert row["overlap"] == OVERLAP
    # 2048x1536 at 1024/0.2: 3 columns x 2 rows (Task 3.1).
    assert len(row["windows"]) == 6
    assert row["windows"][0] == [0, 0, 1024, 1024]
    x0, y0, x1, y1 = tile_windows(FRAME_SIZE, TILE_SIZE, OVERLAP)[-1]
    assert row["windows"][-1] == [x0, y0, x1 - x0, y1 - y0]


# --- optional artifacts and per-frame durability ---------------------------

def test_no_sidecar_is_created_when_no_stage_records(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)
    recorder.begin_frame(FRAME)
    recorder.flush_frame()

    assert not (tmp_path / "verify_boxes.jsonl").exists()
    assert not (tmp_path / "tiles.jsonl").exists()


def test_an_unflushed_frame_is_lost_but_flushed_frames_survive(tmp_path):
    """Per-frame flush is the durability contract: a crash keeps the past."""
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)
    recorder.begin_frame("first.jpg")
    recorder.record_verify(
        cls="person", xyxy=(0, 0, 10, 10), score=0.5,
        decision="kept", reason="yes")
    recorder.flush_frame()

    recorder.begin_frame("second.jpg")
    recorder.record_verify(
        cls="person", xyxy=(20, 20, 30, 30), score=0.5,
        decision="kept", reason="yes")
    # No flush: the process "crashed" mid-frame.

    rows = _jsonl(tmp_path / "verify_boxes.jsonl")
    assert [row["frame"] for row in rows] == ["first.jpg"]


def test_a_frame_cannot_be_reopened_before_it_is_flushed(tmp_path):
    from experiment.record import ProvenanceRecorder

    recorder = ProvenanceRecorder(tmp_path)
    recorder.begin_frame(FRAME)

    try:
        recorder.begin_frame("other.jpg")
    except RuntimeError as exc:
        assert FRAME in str(exc)
    else:  # pragma: no cover - the assertion is the test
        raise AssertionError("a nested frame must be refused")

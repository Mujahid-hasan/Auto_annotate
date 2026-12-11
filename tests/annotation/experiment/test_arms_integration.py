"""Two-frame integration per arm A0-A5 (Task 4.2).

Every pre-registered arm runs end to end through the real runner
(``run_arm``), the real registry (``build_registry``) and the real stages on
two frames of the benchmark's pilot split, read from the committed lock,
manifest and frame index (read-only - nothing is ever written there).

Only the services are fakes, injected at the boundary the registry already
takes them from: a detector (also under A0's ``vlm_propose`` name - its real
adapter is a scheduled follow-up), a SAM3-like client (tighten + find_all), a
feature verifier, the tile cropper and the verify frame cropper, and a frame
warper. The runner's ``size_probe`` is injected too, so no image is ever
opened and no network call is made.

Everything asserted is read back from the artifacts the run wrote, not from
the return value: two prediction lines (one per pilot frame), the count
relations of every stage of the arm's config (not magic numbers), non-empty
box lists, every box inside the frame, a positive total timing, and
byte-identical predictions when the same arm runs twice with the same seed.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

ARM_FILES = (
    "a0_vlm_only.json",
    "a1_detector.json",
    "a2_tighten.json",
    "a3_verify.json",
    "a4_find_all.json",
    "a5_track.json",
)
ARM_DIR = REPO / "configs" / "experiments"
GOLD_DIR = REPO / "reports" / "annotation" / "gold_set"
LOCK = GOLD_DIR / "benchmark.lock.json"
MANIFEST = GOLD_DIR / "gold_manifest.json"
FRAME_INDEX = GOLD_DIR / "frame_index.json"

# Whole-frame size the runner's size_probe reports. Real frames vary; the
# stages only need a consistent (w, h), and no pixel is read: the size probe
# and the verify cropper are both injected.
FRAME_SIZE = (2048, 1536)
WALL = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
GIT_SHA = "c" * 40


# --- Fakes: services only, the registry and the stages stay real ------------

def _box(cls, xyxy, score=0.5, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


class FakeClock:
    """Injected clock: every monotonic read advances by ``step`` seconds."""

    def __init__(self, mono=100.0, step=0.25):
        self.mono = mono
        self.step = step

    def monotonic(self):
        self.mono += self.step
        return self.mono

    def wall(self):
        return WALL


class FakeDetector:
    """Injected detector: the same tile-local boxes for every tile."""

    def __init__(self, boxes=()):
        self.boxes = list(boxes)

    def detect(self, image_path):
        return list(self.boxes)


class FakeSam3:
    """Injected SAM3-like client: tighten refines, find_all finds concepts."""

    def __init__(self):
        self._find_all_calls = 0

    def tighten(self, image_path, box, cls):
        x1, y1, x2, y2 = box.xyxy
        # A tighter box inside the prompt, as a good mask would be.
        return _box(cls, (x1 + 1, y1 + 1, max(x1 + 2, x2 - 1),
                          max(y1 + 2, y2 - 1)), min(box.score + 0.05, 1.0))

    def find_all(self, image_path, concept, min_score=0.0):
        # A shifted spot per call, so frame 2's additions neither duplicate
        # nor associate with frame 1's: track sees them as unmatched boxes.
        self._find_all_calls += 1
        origin = 100.0 + 50.0 * self._find_all_calls
        # The real client's Box.cls is the concept text verbatim; the stage
        # is the one that maps it to the arm's canonical class.
        # Above A4's min_score floor (0.85): the stage must still add it.
        return [_box(concept, (origin, origin, origin + 80, origin + 80),
                     score=0.9, sources=("find_all",))]


class FakeVerifier:
    """Injected feature verifier answering from the real discriminator rules.

    ``specs_by_keys`` maps the boolean key tuple the stage asks for to the
    loaded ``DiscriminatorSpec``; the answers then satisfy that spec's rule
    (required evidence yes, veto flags no, an allowed tip), so a verified box
    survives exactly as a real VLM answer would. The key tuples are asserted
    distinct where the mapping is built - a fake keyed only by them would
    answer the wrong rule otherwise.
    """

    def __init__(self, specs_by_keys=None):
        self.specs_by_keys = dict(specs_by_keys or {})

    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        spec = self.specs_by_keys.get(tuple(keys))
        if spec is None:
            return {}
        answers = {
            key: key in spec.rule.get("require_all", []) for key in keys}
        if text_keys:
            allowed = spec.rule.get("allowed_tips") or ["forks"]
            answers["tip"] = allowed[0]
        return answers


class FakeWarper:
    """Injected frame warper: unavailable, so track falls back to plain IoU."""

    def __call__(self, previous_path, current_path):
        return None


# Scores below the verify stage's protect line (0.5), so every box is really
# sent to the (fake) VLM and the verify count relations stay exercised.
DETECT_BOXES = [
    _box("person", (10, 10, 110, 210), 0.45, ("detect",)),
    _box("telehandler", (200, 200, 500, 600), 0.4, ("detect",)),
    _box("mixer", (600, 100, 900, 400), 0.35, ("detect",)),
]


def _tile_cropper(frame_path, tile):
    """Injected tile cropper: names the tile, writes nothing."""
    return Path(f"tile_{tile[0]}_{tile[1]}_{tile[2]}_{tile[3]}.jpg")


def _frame_cropper(frame_path, box, pad):
    """Injected verify cropper: an encoded payload, no image opened."""
    return "encoded-crop"


def _size_probe(path):
    return FRAME_SIZE


def _verifier_specs(config):
    """The arm's verify specs, indexed by the key tuple the stage asks."""
    from experiment.stages.verify import load_discriminator_spec
    from verify import feature_keys

    verify = next(
        (stage for stage in config.stages if stage.stage == "verify"), None)
    if verify is None:
        return {}
    specs = {}
    for path in verify.params["specs"].values():
        spec = load_discriminator_spec(REPO / path)
        key = tuple(feature_keys(spec.rule))
        assert key not in specs, (
            f"two discriminator specs ask the same features {key}: "
            f"{spec.cls} and {specs[key].cls}")
        specs[key] = spec
    return specs


def _services(config):
    """The fake service bundle, keyed exactly as the arm configs name it."""
    return {
        "yolo11l": FakeDetector(DETECT_BOXES),
        "vlm_propose": FakeDetector(DETECT_BOXES),  # A0: adapter is a follow-up
        "sam3": FakeSam3(),
        "vlm": FakeVerifier(_verifier_specs(config)),
        "cropper": _tile_cropper,
        "frame_cropper": _frame_cropper,
        "warper": FakeWarper(),
    }


# --- Benchmark frames: the real pilot split, two frames, read-only ---------

def _pilot_frames_file(tmp_path):
    """The first two pilot frames, resolved through the real helpers."""
    from run_arm import resolve_frames

    pilot = resolve_frames(
        split="pilot", lock_path=LOCK, frame_index_path=FRAME_INDEX,
        manifest_path=MANIFEST)
    assert len(pilot) >= 2, (
        f"{LOCK}: pilot split resolved to {len(pilot)} frame(s); the "
        f"two-frame integration needs at least 2")
    chosen = pilot[:2]
    path = tmp_path / "frames.txt"
    path.write_text(
        "".join(f"{frame.name}\n" for frame in chosen), encoding="utf-8")
    return path, chosen


def _run(arm_file, config, frames_file, *, out_root, suffix):
    from run_arm import run_arm

    return run_arm(
        ARM_DIR / arm_file,
        frames_file=frames_file, out_root=out_root,
        run_id=f"20261210T120000Z__{config.arm}__pilot__{suffix}",
        services=_services(config), clock=FakeClock(), probe=None,
        git_sha=GIT_SHA, size_probe=_size_probe,
        lock_path=LOCK, gold_dir=GOLD_DIR,
        frame_index_path=FRAME_INDEX, manifest_path=MANIFEST)


def _jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]


def _arm(filename):
    from run_arm import load_arm_config

    return load_arm_config(ARM_DIR / filename)[0]


# --- Per-line assertions: count relations, never magic numbers --------------

def _check_stage_counts(stage, counts):
    """The relations one stage's counts must satisfy, whatever the values.

    Each one encodes a stage contract (a source stage sees nothing, tighten
    never drops, verify only loses boxes to a parsed no...), so a stage
    replaced by a passthrough or a box-dropper cannot pass.
    """
    assert {"in", "out"} <= set(counts), (stage, counts)
    count_in, count_out = counts["in"], counts["out"]
    if stage == "tile":
        assert count_out == count_in  # documented passthrough
    elif stage == "detect":
        assert count_in == 0  # source stage
        assert count_out > 0
        assert counts["below_conf"] >= 0
    elif stage == "nms":
        assert count_out <= count_in
    elif stage == "tighten":
        assert count_out == count_in  # never drops a box
        assert counts["tighten_failed"] <= count_in
    elif stage == "verify":
        assert counts["verify_error"] == 0  # the fakes never fail
        assert (counts["accepted"] + counts["rejected"]
                + counts["no_spec"] + counts["verify_error"]
                + counts["skipped"] + counts["ambiguous"]) == count_in
        assert count_out == count_in - counts["rejected"]
        assert counts["accepted"] > 0
    elif stage == "find_all":
        assert counts["candidates"] == (
            counts["below_min_score"] + counts["invalid"]
            + counts["duplicates"] + counts["capped"] + counts["added"])
        assert count_out == count_in + counts["added"]
        assert counts["added"] > 0
    elif stage == "track":
        assert count_out == count_in + counts["propagated"]
        assert (counts["warp_failed"] + counts["warped"]
                + counts["warp_rejected"]) <= 1
    elif stage == "fuse":
        assert count_out == (
            count_in - counts["rule_dropped"] - counts["merged"])


def _check_prediction(row, config):
    """Every relation one written prediction line must satisfy."""
    from experiment.record import validate_prediction

    validate_prediction(row)
    assert row["arm"] == config.arm
    assert row["seed"] == config.seed
    stage_names = [stage.stage for stage in config.stages]
    assert set(row["stages"]) == set(stage_names)
    for stage, counts in row["stages"].items():
        _check_stage_counts(stage, counts)
    assert set(row["timing_ms"]) == set(stage_names) | {"total"}
    assert row["timing_ms"]["total"] > 0
    assert row["boxes"], f"{config.arm} {row['frame']}: no boxes survived"
    width, height = FRAME_SIZE
    for box in row["boxes"]:
        x1, y1, x2, y2 = box["box_xyxy"]
        assert 0 <= x1 <= x2 <= width, box
        assert 0 <= y1 <= y2 <= height, box


# --- The integration assertions ---------------------------------------------

@pytest.mark.parametrize("filename", ARM_FILES)
def test_two_pilot_frames_run_every_stage_within_the_frame(filename, tmp_path):
    from experiment.record import validate_summary

    config = _arm(filename)
    frames_file, chosen = _pilot_frames_file(tmp_path)

    result = _run(filename, config, frames_file,
                  out_root=tmp_path / "runs", suffix="run001")

    assert result.exit_status == "ok"
    assert result.exit_code == 0
    assert result.frames_done == 2
    summary = json.loads(
        (result.run_dir / "summary.json").read_text(encoding="utf-8"))
    validate_summary(summary)
    assert summary["exit_status"] == "ok"
    events = _jsonl(result.run_dir / "events.jsonl")
    assert events
    assert [event for event in events if event["level"] == "error"] == []

    rows = _jsonl(result.run_dir / "predictions.jsonl")
    assert len(rows) == 2  # one prediction line per pilot frame
    assert [row["frame"] for row in rows] == [frame.name for frame in chosen]
    for row in rows:
        _check_prediction(row, config)

    if config.arm == "A5":
        # Frame 2 carries frame 1's find_all additions: unanchored, so
        # require_anchor must refuse to propagate them.
        assert rows[1]["stages"]["track"]["unanchored"] > 0


@pytest.mark.parametrize("filename", ARM_FILES)
def test_same_seed_twice_gives_identical_predictions(filename, tmp_path):
    config = _arm(filename)
    frames_file, _chosen = _pilot_frames_file(tmp_path)

    first = _run(filename, config, frames_file,
                 out_root=tmp_path / "runs_a", suffix="det001")
    second = _run(filename, config, frames_file,
                  out_root=tmp_path / "runs_b", suffix="det002")

    # Two lines, not an empty file trivially equal to another empty one.
    assert len(_jsonl(first.run_dir / "predictions.jsonl")) == 2
    assert (first.run_dir / "predictions.jsonl").read_bytes() == (
        second.run_dir / "predictions.jsonl").read_bytes()

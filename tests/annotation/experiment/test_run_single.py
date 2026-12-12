"""run_single: the whole stage pipeline on one arbitrary image.

The service bundle is fake (the same boundary the arm integration tests
inject), the stages and the runner are real, and the image is a tiny
synthetic PNG in ``tmp_path`` - no network, no gold set, no real frame.
"""
import json
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

CLASSES = ("person", "telehandler", "mixer")


# --- Fakes: services only, the registry and the stages stay real ------------

def _box(cls, xyxy, score=0.5, sources=()):
    from experiment.stages import Box

    return Box(cls, xyxy, score, sources)


class FakeDetector:
    """Two overlapping person boxes (NMS must suppress one) and a machine."""

    def detect(self, image_path):
        return [
            _box("person", (1, 1, 20, 20), 0.9, ("detect",)),
            _box("person", (2, 2, 21, 21), 0.8, ("detect",)),
            _box("telehandler", (5, 5, 30, 30), 0.4, ("detect",)),
        ]


class BrokenDetector:
    """A detector whose service is down: the stage must surface it."""

    def detect(self, image_path):
        from experiment.services import ServiceError

        raise ServiceError(
            "detector http://192.168.55.23:8092/detect: connection refused")


class FakeSam3:
    def tighten(self, image_path, box, cls):
        x1, y1, x2, y2 = box.xyxy
        return _box(cls, (x1 + 1, y1 + 1, max(x1 + 2, x2 - 1),
                          max(y1 + 2, y2 - 1)), min(box.score + 0.05, 1.0))

    def find_all(self, image_path, concept, min_score=0.0):
        return [_box(concept, (40, 30, 60, 45), 0.9, ("find_all",))]


class FakeVerifier:
    """Answers the real discriminator rules: person and telehandler pass."""

    POSITIVE = ("human_feature_visible", "chassis_visible",
                "arm_attached_to_vehicle", "telescopic_arm",
                "pivot_low_at_rear")

    def __init__(self):
        self.calls = []

    def verify_b64(self, image_b64, prompt, keys, text_keys=()):
        self.calls.append((prompt, tuple(keys)))
        answers = {
            key: key in self.POSITIVE
            for key in keys if key not in text_keys}
        if text_keys:
            answers["tip"] = "forks"
        return answers


def _tile_cropper(frame_path, tile):
    """Names the tile; the fake detector never opens it."""
    return Path(f"tile_{tile[0]}_{tile[1]}_{tile[2]}_{tile[3]}.jpg")


def _frame_cropper(frame_path, box, pad):
    return "encoded-crop"


def _services(verifier=None):
    return {
        "yolo11l": FakeDetector(),
        "sam3": FakeSam3(),
        "vlm": verifier or FakeVerifier(),
        "cropper": _tile_cropper,
        "frame_cropper": _frame_cropper,
    }


# --- Fixtures ---------------------------------------------------------------

@pytest.fixture
def image(tmp_path):
    from PIL import Image

    path = tmp_path / "picture.png"
    Image.new("RGB", (64, 48), (245, 245, 245)).save(path)
    return path


def _write_arm(tmp_path, stages, name="trace_demo", arm="T1"):
    payload = {"arm": arm, "name": name, "seed": 0, "stages": stages}
    path = tmp_path / "arm.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _full_arm(tmp_path):
    """Every traced stage type except tighten/track, on the real specs."""
    return _write_arm(tmp_path, [
        {"stage": "tile", "params": {"tile": 32, "overlap": 0.25}},
        {"stage": "detect", "service": "yolo11l", "params": {"conf": 0.25}},
        {"stage": "nms", "params": {"iou": 0.5}},
        {"stage": "verify", "service": "vlm", "params": {
            "specs": {
                "person": str(REPO / "configs" / "discriminators_person.yaml"),
                "telehandler": str(
                    REPO / "configs" / "discriminators_telehandler.yaml"),
            },
            "pad": 0.0}},
        {"stage": "find_all", "service": "sam3", "params": {
            "concepts": {"person": "person"}, "max_new": 2,
            "min_score": 0.5}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])


def _run(image, arm, *, out, services=None, registry=None):
    from run_single import run_single

    return run_single(
        image, arm_path=arm, out=out, services=services,
        registry=registry)


def _payload(result):
    return json.loads(
        (result.out_dir / "stages.json").read_text(encoding="utf-8"))


def _stage(payload, name):
    return next(entry for entry in payload["stages"] if entry["stage"] == name)


# --- Happy path -------------------------------------------------------------

def test_full_pipeline_on_one_image_records_every_stage(tmp_path, image):
    from run_single import validate_stages_payload

    arm = _full_arm(tmp_path)
    out = tmp_path / "single"
    result = _run(image, arm, out=out, services=_services())

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.stages_done == result.stages_total == 6
    for name in ("stages.json", "overlay.png", "panels.png", "summary.md",
                 "tiles.jsonl", "verify_boxes.jsonl"):
        assert (out / name).is_file(), name

    payload = _payload(result)
    validate_stages_payload(payload)
    assert [entry["stage"] for entry in payload["stages"]] == [
        "tile", "detect", "nms", "verify", "find_all", "fuse"]
    assert payload["image"]["width"] == 64
    assert payload["image"]["height"] == 48

    tile = _stage(payload, "tile")
    assert tile["tile"]["image_size"] == [64, 48]
    assert tile["tile"]["tile_size"] == 32
    assert tile["tile"]["overlap"] == 0.25
    assert len(tile["tile"]["windows"]) == 6  # 3 columns x 2 rows
    assert all(len(window) == 4 for window in tile["tile"]["windows"])

    detect = _stage(payload, "detect")
    assert len(detect["detections"]) == 18  # 6 tiles x 3 boxes
    assert [row["tile_index"] for row in detect["detections"]] == [
        index for index in range(6) for _ in range(3)]
    for row in detect["detections"]:
        assert row["frame_box"] is not None
        x1, y1, x2, y2 = row["frame_box"]
        assert 0 <= x1 < x2 <= 64 and 0 <= y1 < y2 <= 48
    assert any(row["kept"] for row in detect["detections"])

    nms = _stage(payload, "nms")
    assert len(nms["kept"]) + len(nms["suppressed"]) == len(nms["boxes_in"])
    assert nms["suppressed"]
    for row in nms["suppressed"]:
        assert row["suppressed_by"] is not None
        assert row["iou"] >= 0.5

    verify = _stage(payload, "verify")
    assert verify["boxes"]
    assert len(verify["boxes"]) == verify["counts"]["in"]
    assert {row["decision"] for row in verify["boxes"]} <= {"kept", "dropped"}

    find_all = _stage(payload, "find_all")
    assert find_all["candidates"]
    assert find_all["counts"]["candidates"] == len(find_all["candidates"])
    assert len(find_all["added"]) == find_all["counts"]["added"]

    fuse = _stage(payload, "fuse")
    assert fuse["final"] == payload["final_boxes"]
    assert payload["final_boxes"]


def test_overlay_draws_the_final_boxes(tmp_path, image):
    from PIL import Image, ImageChops

    arm = _full_arm(tmp_path)
    out = tmp_path / "single"
    _run(image, arm, out=out, services=_services())

    original = Image.open(image).convert("RGB")
    overlay = Image.open(out / "overlay.png").convert("RGB")
    assert overlay.size == original.size
    diff = ImageChops.difference(original, overlay)
    assert diff.getbbox() is not None, "overlay.png is the untouched image"

    panels = Image.open(out / "panels.png")
    assert panels.width > 0 and panels.height > original.height


def test_summary_md_names_the_config_and_stage_counts(tmp_path, image):
    arm = _full_arm(tmp_path)
    out = tmp_path / "single"
    _run(image, arm, out=out, services=_services())

    text = (out / "summary.md").read_text(encoding="utf-8")
    assert "T1" in text
    assert str(arm) in text
    for stage in ("tile", "detect", "nms", "verify", "find_all", "fuse"):
        assert f"| {stage} |" in text
    assert "## Final boxes" in text


# --- Error paths ------------------------------------------------------------

def test_stage_error_is_recorded_and_the_run_fails(tmp_path, image):
    def boom(ctx, boxes):
        raise RuntimeError("boom in detect")

    def passthrough(ctx, boxes):
        return boxes

    arm = _write_arm(tmp_path, [
        {"stage": "detect", "service": "yolo11l", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    out = tmp_path / "single"
    result = _run(image, arm, out=out, services={},
                  registry={"detect": boom, "fuse": passthrough})

    assert result.status == "failed"
    assert result.exit_code == 1
    payload = _payload(result)
    assert payload["status"] == "failed"
    assert payload["error"]["stage"] == "detect"
    assert payload["error"]["kind"] == "stage_error"
    assert "boom in detect" in payload["error"]["message"]
    assert payload["stages"][-1]["stage"] == "detect"
    assert payload["stages"][-1]["error"] is not None
    assert (out / "overlay.png").is_file()
    assert "failed" in (out / "summary.md").read_text(encoding="utf-8")


def test_unreachable_service_names_the_hint(tmp_path, image):
    arm = _write_arm(tmp_path, [
        {"stage": "detect", "service": "yolo11l", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    out = tmp_path / "single"
    result = _run(
        image, arm, out=out,
        services={"yolo11l": BrokenDetector(), "cropper": _tile_cropper})

    assert result.status == "failed"
    assert result.exit_code == 2
    error = result.error
    assert error["kind"] == "service_unreachable"
    assert error["service"] == "yolo11l"
    assert "detector-ours" in error["hint"]
    assert "connection refused" in error["message"]


def test_cli_reports_an_unreachable_service_without_a_traceback(
        tmp_path, image, monkeypatch, capsys):
    import run_single

    arm = _write_arm(tmp_path, [
        {"stage": "detect", "service": "yolo11l", "params": {}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ])
    out = tmp_path / "single"
    monkeypatch.setattr(
        run_single, "build_services",
        lambda config, **kwargs: (
            {"yolo11l": BrokenDetector(), "cropper": _tile_cropper}, {}))

    code = run_single.main([
        "--image", str(image), "--arm", str(arm), "--out", str(out)])

    assert code == 2
    err = capsys.readouterr().err
    assert "hint:" in err
    assert "detector-ours" in err
    assert "Traceback" not in err


# --- Output schema contract -------------------------------------------------

def test_schema_contract_rejects_a_missing_top_level_field(tmp_path, image):
    from run_single import validate_stages_payload

    arm = _full_arm(tmp_path)
    result = _run(image, arm, out=tmp_path / "single", services=_services())
    payload = _payload(result)
    del payload["final_boxes"]

    with pytest.raises(ValueError, match="final_boxes"):
        validate_stages_payload(payload)


def test_schema_contract_rejects_a_detect_entry_without_detections(
        tmp_path, image):
    from run_single import validate_stages_payload

    arm = _full_arm(tmp_path)
    result = _run(image, arm, out=tmp_path / "single", services=_services())
    payload = _payload(result)
    detect = _stage(payload, "detect")
    assert "detections" in detect
    del detect["detections"]

    with pytest.raises(ValueError, match="detections"):
        validate_stages_payload(payload)


def test_schema_contract_rejects_a_failed_status_without_error(
        tmp_path, image):
    from run_single import validate_stages_payload

    arm = _full_arm(tmp_path)
    result = _run(image, arm, out=tmp_path / "single", services=_services())
    payload = _payload(result)
    payload["status"] = "failed"

    with pytest.raises(ValueError, match="error"):
        validate_stages_payload(payload)

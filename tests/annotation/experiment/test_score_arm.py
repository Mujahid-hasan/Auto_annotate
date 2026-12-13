"""score_arm: one run directory -> Section 5.1 metrics + bars (Task 5.1).

Written first (TDD RED): ``score_arm`` and ``experiment.matching`` do not
exist yet. Every fixture lives in ``tmp_path`` - the real gold set is never
written to.
"""

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

CLASSES = ("person", "telehandler", "mixer")
SEED = 20261209
RUN_ID = "20261209T140322Z__A1__pilot__ab12cd"

# The pre-registered bars, exactly as configs/experiments/bars.json holds
# them (Section 5.2).
BARS = {
    "schema": 1,
    "iou_threshold": 0.5,
    "bars": {
        "B1": {"metric": "recall", "per_class_min": {
            "person": 0.85, "mixer": 0.85, "telehandler": 0.9}},
        "B2": {"metric": "precision", "per_class_min": {
            "person": 0.8, "mixer": 0.8, "telehandler": 0.8}},
        "B3": {"metric": "micro_f1", "min": 0.82},
        "B5": {"metric": "mean_iou", "min": 0.65,
               "tightness_range": [0.7, 1.4], "tightness_min_share": 0.9},
    },
}


# --- Benchmark fixture: 30 frames, valid lock, crafted states ---------------

def _manifest_frames():
    """30 frames; 0-2 carry the special states, the rest are all present."""
    frames = []
    for index in range(30):
        name = f"frame_{index:02d}.jpg"
        if index == 0:
            states = {"person": "present",
                      "telehandler": "verified absent",
                      "mixer": "verified absent"}
        elif index == 1:
            states = {"person": "present", "telehandler": "unannotated",
                      "mixer": "present"}
        elif index == 2:
            states = {"person": "verified absent",
                      "telehandler": "verified absent",
                      "mixer": "unannotated"}
        else:
            states = {cls: "present" for cls in CLASSES}
        frames.append({"image": name, "states": states, "sets": ["shared"]})
    return frames


def _references(frames):
    refs = {cls: {} for cls in CLASSES}
    for frame in frames:
        for cls in CLASSES:
            if frame["states"][cls] == "present":
                refs[cls][frame["image"]] = [
                    {"box_xyxy": [0.0, 0.0, 10.0, 10.0],
                     "status": "good", "drawn": True}]
    # frame_00: the hand-computed fixture - 3 human boxes plus a merged
    # detector reference (drawn false) that must never count as gold.
    refs["person"]["frame_00.jpg"] = [
        {"box_xyxy": [0.0, 0.0, 10.0, 10.0], "status": "good", "drawn": True},
        {"box_xyxy": [20.0, 0.0, 30.0, 10.0], "status": "good", "drawn": True},
        {"box_xyxy": [40.0, 0.0, 50.0, 10.0], "status": "good", "drawn": True},
        {"box_xyxy": [60.0, 60.0, 70.0, 70.0], "status": "good",
         "drawn": False},
    ]
    return refs


@dataclass
class Bench:
    gold_dir: Path
    lock: Path
    manifest: Path
    references: Path
    bars: Path


@pytest.fixture
def bench(tmp_path):
    from lock_benchmark import write_lock

    gold_dir = tmp_path / "gold_set"
    gold_dir.mkdir()
    frames = _manifest_frames()
    payloads = {
        "gold_annotation.json": {"schema": 1, "frames": [],
                                 "references": {}},
        "gold_manifest.json": {"schema_version": 1, "frames": frames},
        "gold_references.json": _references(frames),
    }
    for name, payload in payloads.items():
        (gold_dir / name).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    lock = gold_dir / "benchmark.lock.json"
    write_lock(gold_dir, lock, seed=SEED)
    bars = tmp_path / "bars.json"
    bars.write_text(json.dumps(BARS, indent=2) + "\n", encoding="utf-8")
    return Bench(gold_dir=gold_dir, lock=lock,
                 manifest=gold_dir / "gold_manifest.json",
                 references=gold_dir / "gold_references.json", bars=bars)


# --- Run fixture: written through the real run store -----------------------

def _prediction(frame, boxes):
    return {
        "frame": frame,
        "arm": "A1",
        "seed": 0,
        "boxes": [
            {"class": cls, "box_xyxy": [float(value) for value in box],
             "score": 0.9, "sources": ["detect"]}
            for cls, box in boxes
        ],
        "timing_ms": {"total": 1.0},
        "stages": {},
    }


def _make_run(tmp_path, bench, *, frames, predictions, split="custom",
              run_id=RUN_ID, gpu_s_total=12.0, wall_s_total=24.0,
              peak_vram_mb=2048.0, exit_status="ok", summary=True):
    from experiment.record import RunStore

    store = RunStore.create(tmp_path / "runs", run_id, {
        "experiment_id": "exp-20261209-1",
        "arm": "A1",
        "config_sha256": "a" * 64,
        "git_sha": "b" * 40,
        "split": split,
        "frames": list(frames),
        "benchmark_lock_sha256": hashlib.sha256(
            bench.lock.read_bytes()).hexdigest(),
        "services": {"detector": "fake@0"},
        "started_at": "2026-12-09T14:03:22Z",
        "host": "test",
    })
    for record in predictions:
        store.append_prediction(record)
    if summary:
        store.write_summary({
            "schema": 1,
            "run_id": run_id,
            "frames_total": len(frames),
            "frames_done": len(frames),
            "gpu_s_total": gpu_s_total,
            "wall_s_total": wall_s_total,
            "peak_vram_mb": peak_vram_mb,
            "stage_ms": {},
            "per_class": {},
            "exit_status": exit_status,
            "exit_code": 0 if exit_status == "ok" else 1,
        })
    return store.run_dir


def _score(tmp_path, bench, run_dir, **overrides):
    from score_arm import score_run

    kwargs = dict(
        gold_dir=bench.gold_dir,
        lock_path=bench.lock,
        manifest_path=bench.manifest,
        references_path=bench.references,
        bars_path=bench.bars,
        out_path=tmp_path / "results.json",
    )
    kwargs.update(overrides)
    return score_run(run_dir, **kwargs)


def _split_frames(bench, part):
    return json.loads(bench.lock.read_text(encoding="utf-8"))["split"][part]


def _relock(bench):
    """Re-hash deliberately modified gold files so the lock check passes."""
    from lock_benchmark import write_lock

    write_lock(bench.gold_dir, bench.lock, seed=SEED)


GOLDEN_FRAMES = ["frame_00.jpg"]
GOLDEN_PREDICTIONS = [
    _prediction("frame_00.jpg", [
        ("person", (0, 0, 10, 8)),        # IoU 0.8 on gold 1, tightness 0.8
        ("person", (15, 0, 35, 10)),      # IoU 0.5 on gold 2, tightness 2.0
        ("person", (60, 60, 70, 70)),     # on the detector reference: fp
        ("person", (80, 80, 90, 90)),     # fp
        ("person", (200, 200, 210, 210)),  # fp
    ]),
]


# --- The hand-computed golden fixture --------------------------------------

def test_hand_computed_fixture(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    results = _score(tmp_path, bench, run_dir)

    person = results["per_class"]["person"]
    assert (person["tp"], person["fp"], person["fn"]) == (2, 3, 1)
    assert person["precision"] == pytest.approx(0.4)
    assert person["recall"] == pytest.approx(2 / 3)
    assert person["f1"] == pytest.approx(0.5)
    assert person["mean_iou"] == pytest.approx(0.65)
    assert person["tightness"]["median"] == pytest.approx(1.4)

    # The merged detector reference (drawn false) is not a gold box: if it
    # were, the third prediction would match and tp would be 3.
    assert person["tp"] == 2

    # Verified absent with no prediction: a scored frame, but 0/0 has no value.
    telehandler = results["per_class"]["telehandler"]
    assert (telehandler["tp"], telehandler["fp"],
            telehandler["fn"]) == (0, 0, 0)
    assert telehandler["precision"] is None
    assert telehandler["recall"] is None

    # Micro pools the classes; this frame only contributes person boxes.
    assert results["micro"]["tp"] == 2
    assert results["micro"]["fp"] == 3
    assert results["micro"]["fn"] == 1
    assert results["micro"]["precision"] == pytest.approx(0.4)
    assert results["micro"]["recall"] == pytest.approx(2 / 3)
    assert results["micro"]["f1"] == pytest.approx(0.5)
    assert results["mean_iou"] == pytest.approx(0.65)
    assert results["tightness"]["median"] == pytest.approx(1.4)

    # Every gold box of this fixture is small (10x10 = 100 px^2).
    small = person["size_bucket_recall"]["small"]
    assert (small["matched"], small["total"]) == (2, 3)
    assert small["recall"] == pytest.approx(2 / 3)
    assert person["size_bucket_recall"]["large"]["recall"] is None

    assert results["iou_threshold"] == 0.5
    assert results["arm"] == "A1"
    # A crafted frame list is an explicit "custom" run, not a benchmark split.
    assert results["split"] == "custom"
    assert results["run_id"] == RUN_ID

    # B5's mean IoU is exactly on its bar (0.65 >= 0.65) but the tightness
    # share (0.5) is far below 0.9, so B5 fails as a whole.
    b5 = results["bars"]["B5"]
    assert b5["mean_iou"]["pass"] is True
    assert b5["tightness"]["pass"] is False
    assert b5["pass"] is False
    b1 = results["bars"]["B1"]
    assert b1["per_class"]["person"]["pass"] is False
    assert b1["per_class"]["telehandler"]["pass"] is False
    assert b1["pass"] is False


# --- Bootstrap CIs ---------------------------------------------------------

def test_results_carry_bootstrap_ci_per_class_and_micro(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    results = _score(tmp_path, bench, run_dir)

    # One frame: every bootstrap resample is that frame, so the CI collapses
    # to the point estimate and every draw is kept.
    person = results["per_class"]["person"]
    assert person["ci"]["precision"]["interval"] == [pytest.approx(0.4)] * 2
    assert person["ci"]["recall"]["interval"] == [pytest.approx(2 / 3)] * 2
    assert person["ci"]["f1"]["interval"] == [pytest.approx(0.5)] * 2
    assert person["ci"]["f1"]["draws_kept"] == 1000
    assert results["micro"]["ci"]["f1"]["interval"] == [pytest.approx(0.5)] * 2
    # Verified absent with no boxes: every draw is 0/0 -> undefined.
    assert results["per_class"]["telehandler"]["ci"] == {
        "precision": {"interval": None, "draws_kept": 0},
        "recall": {"interval": None, "draws_kept": 0},
        "f1": {"interval": None, "draws_kept": 0},
    }
    # results.json stays strict JSON: no NaN/Infinity, ever.
    json.dumps(results, allow_nan=False)


def test_results_record_the_bootstrap_parameters(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    results = _score(tmp_path, bench, run_dir)

    # The sealed artifact is self-describing: the CI numbers above can only
    # be reproduced with these parameters.
    assert results["bootstrap"] == {
        "draws": 1000, "seed": 20261209, "level": 0.95}


def test_scoring_is_deterministic(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    first = _score(tmp_path, bench, run_dir)
    second = _score(tmp_path, bench, run_dir)

    assert second == first


# --- Manifest states -------------------------------------------------------

def test_unannotated_frames_are_never_negatives(tmp_path, bench):
    frames = ["frame_01.jpg", "frame_02.jpg"]
    predictions = [
        _prediction("frame_01.jpg", [
            ("person", (0, 0, 10, 10)),           # present gold, matches
            ("telehandler", (500, 500, 510, 510)),  # unannotated: ignored
            ("mixer", (0, 0, 10, 10)),            # present gold, matches
        ]),
        _prediction("frame_02.jpg", [
            ("person", (0, 0, 10, 10)),    # verified absent: false positive
            ("mixer", (500, 500, 510, 510)),  # unannotated: ignored
        ]),
    ]
    run_dir = _make_run(tmp_path, bench, frames=frames,
                        predictions=predictions)

    results = _score(tmp_path, bench, run_dir)

    telehandler = results["per_class"]["telehandler"]
    assert telehandler["fp"] == 0
    assert telehandler["ignored_predictions"] == 1
    assert telehandler["frames_unannotated"] == 1

    mixer = results["per_class"]["mixer"]
    assert mixer["fp"] == 0
    assert mixer["ignored_predictions"] == 1
    assert mixer["frames_unannotated"] == 1

    person = results["per_class"]["person"]
    assert person["frames_scored"] == 2
    assert person["fp"] == 1  # only the verified-absent frame


def test_unknown_manifest_state_is_rejected(tmp_path, bench):
    from lock_benchmark import write_lock

    manifest = json.loads(bench.manifest.read_text(encoding="utf-8"))
    manifest["frames"][0]["states"]["person"] = "maybe"
    bench.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    write_lock(bench.gold_dir, bench.lock, seed=SEED)  # keep the lock valid
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match="maybe"):
        _score(tmp_path, bench, run_dir)


# --- Bars ------------------------------------------------------------------

def test_bars_pass_on_a_perfect_run(tmp_path, bench):
    frames = ["frame_03.jpg"]
    predictions = [_prediction("frame_03.jpg", [
        ("person", (0, 0, 10, 10)),
        ("telehandler", (0, 0, 10, 10)),
        ("mixer", (0, 0, 10, 10)),
    ])]
    run_dir = _make_run(tmp_path, bench, frames=frames,
                        predictions=predictions)

    results = _score(tmp_path, bench, run_dir)

    assert results["micro"]["f1"] == pytest.approx(1.0)
    assert all(bar["pass"] for bar in results["bars"].values())


def test_unknown_bar_id_is_rejected(tmp_path, bench):
    bars = json.loads(bench.bars.read_text(encoding="utf-8"))
    bars["bars"]["B9"] = {"metric": "mystery"}
    bench.bars.write_text(json.dumps(bars), encoding="utf-8")
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match="B9"):
        _score(tmp_path, bench, run_dir)


# --- Cost ------------------------------------------------------------------

def test_cost_metrics_come_from_the_run_summary(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS,
                        gpu_s_total=12.0, wall_s_total=24.0,
                        peak_vram_mb=2048.0)

    results = _score(tmp_path, bench, run_dir, usd_per_gpu_hour=1.8)

    cost = results["cost"]
    assert cost["gpu_s_per_frame"] == pytest.approx(12.0)
    assert cost["wall_s_per_frame"] == pytest.approx(24.0)
    assert cost["peak_vram_mb"] == pytest.approx(2048.0)
    assert cost["usd_rate_per_gpu_hour"] == pytest.approx(1.8)
    assert cost["usd_per_1k_frames"] == pytest.approx(12.0 * 1000 / 3600 * 1.8)


def test_usd_is_null_without_a_configured_rate(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    cost = _score(tmp_path, bench, run_dir)["cost"]

    assert cost["usd_per_1k_frames"] is None
    assert cost["usd_rate_per_gpu_hour"] is None


# --- Inputs, hashes and the sealed-run discipline --------------------------

def test_input_hashes_cover_every_consumed_file(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    inputs = _score(tmp_path, bench, run_dir)["inputs"]

    expected = {
        "run_json": run_dir / "run.json",
        "predictions_jsonl": run_dir / "predictions.jsonl",
        "summary_json": run_dir / "summary.json",
        "gold_manifest_json": bench.manifest,
        "gold_references_json": bench.references,
        "benchmark_lock_json": bench.lock,
        "bars_json": bench.bars,
    }
    assert set(inputs) == set(expected)
    for name, path in expected.items():
        assert inputs[name]["sha256"] == hashlib.sha256(
            path.read_bytes()).hexdigest()
        assert inputs[name]["bytes"] == path.stat().st_size


def test_results_json_is_canonical(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    out = tmp_path / "results.json"

    _score(tmp_path, bench, run_dir, out_path=out)

    text = out.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert text == json.dumps(json.loads(text), sort_keys=True) + "\n"


def test_default_output_is_results_json_in_the_run_directory(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    _score(tmp_path, bench, run_dir, out_path=None)

    assert (run_dir / "results.json").is_file()


def test_tampered_manifest_is_refused(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    victim = bench.manifest
    victim.write_text(victim.read_text(encoding="utf-8") + " ",
                      encoding="utf-8")

    with pytest.raises(ValueError, match="gold_manifest.json"):
        _score(tmp_path, bench, run_dir)


def test_a_run_recording_another_lock_hash_is_refused(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    meta["benchmark_lock_sha256"] = "0" * 64
    (run_dir / "run.json").write_text(json.dumps(meta), encoding="utf-8")

    with pytest.raises(ValueError, match="benchmark_lock_sha256"):
        _score(tmp_path, bench, run_dir)


def test_predictions_sidecar_hash_is_verified(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    sidecar = run_dir / "predictions.sha256"
    digest = hashlib.sha256(
        (run_dir / "predictions.jsonl").read_bytes()).hexdigest()

    sidecar.write_text(f"{digest}  predictions.jsonl\n", encoding="utf-8")
    _score(tmp_path, bench, run_dir)  # the sealed hash matches

    sidecar.write_text("0" * 64 + "  predictions.jsonl\n", encoding="utf-8")
    with pytest.raises(ValueError, match="predictions.sha256"):
        _score(tmp_path, bench, run_dir)


def test_sealed_run_requires_the_predictions_hash(tmp_path, bench):
    sealed = _split_frames(bench, "sealed")
    run_dir = _make_run(tmp_path, bench, frames=sealed,
                        predictions=[_prediction(frame, [])
                                     for frame in sealed],
                        split="sealed")

    with pytest.raises(ValueError, match="predictions.sha256"):
        _score(tmp_path, bench, run_dir)

    digest = hashlib.sha256(
        (run_dir / "predictions.jsonl").read_bytes()).hexdigest()
    (run_dir / "predictions.sha256").write_text(
        f"{digest}  predictions.jsonl\n", encoding="utf-8")
    _score(tmp_path, bench, run_dir)


# --- Malformed runs --------------------------------------------------------

def test_prediction_frames_must_match_the_run_frames(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=["frame_03.jpg"],
                        predictions=[_prediction("frame_04.jpg", [])])

    with pytest.raises(ValueError, match="frame_04"):
        _score(tmp_path, bench, run_dir)


def test_duplicate_prediction_frames_are_rejected(tmp_path, bench):
    run_dir = _make_run(
        tmp_path, bench, frames=["frame_03.jpg"],
        predictions=[_prediction("frame_03.jpg", []),
                     _prediction("frame_03.jpg", [])])

    with pytest.raises(ValueError, match="duplicate"):
        _score(tmp_path, bench, run_dir)


def test_duplicate_run_frames_are_rejected(tmp_path, bench):
    run_dir = _make_run(
        tmp_path, bench, frames=["frame_03.jpg", "frame_03.jpg"],
        predictions=[_prediction("frame_03.jpg", [])])

    with pytest.raises(ValueError, match="duplicate"):
        _score(tmp_path, bench, run_dir)


def test_a_run_without_summary_is_refused(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS, summary=False)

    with pytest.raises(ValueError, match="summary"):
        _score(tmp_path, bench, run_dir)


def test_a_failed_run_is_refused(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS, exit_status="failed")

    with pytest.raises(ValueError, match="failed"):
        _score(tmp_path, bench, run_dir)


# --- Locked inputs, not just the CLI defaults ------------------------------

def test_an_identical_manifest_copy_is_accepted(tmp_path, bench):
    """Overrides are allowed - unverified ones are not."""
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    copy = tmp_path / "manifest_copy.json"
    copy.write_bytes(bench.manifest.read_bytes())

    _score(tmp_path, bench, run_dir, manifest_path=copy)


@pytest.mark.parametrize("kind", ["manifest", "references"])
def test_an_override_outside_the_lock_is_rejected(tmp_path, bench, kind):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    source = bench.manifest if kind == "manifest" else bench.references
    payload = json.loads(source.read_text(encoding="utf-8"))
    if kind == "manifest":
        payload["frames"][0]["states"]["person"] = "unannotated"
    else:
        payload["person"]["frame_00.jpg"].append(
            {"box_xyxy": [500.0, 500.0, 510.0, 510.0],
             "status": "good", "drawn": True})
    modified = tmp_path / f"modified_{kind}.json"
    modified.write_text(json.dumps(payload), encoding="utf-8")

    override = ({"manifest_path": modified} if kind == "manifest"
                else {"references_path": modified})
    with pytest.raises(ValueError, match=f"modified_{kind}"):
        _score(tmp_path, bench, run_dir, **override)


# --- The run's split claim -------------------------------------------------

@pytest.mark.parametrize("split, parts", [
    ("pilot", ("pilot",)),
    ("sealed", ("sealed",)),
    ("all", ("pilot", "sealed")),
])
def test_a_run_must_cover_its_locked_split(tmp_path, bench, split, parts):
    frames = [name for part in parts for name in _split_frames(bench, part)]
    run_dir = _make_run(tmp_path, bench, frames=frames,
                        predictions=[_prediction(frame, [])
                                     for frame in frames],
                        split=split)
    if split == "sealed":
        digest = hashlib.sha256(
            (run_dir / "predictions.jsonl").read_bytes()).hexdigest()
        (run_dir / "predictions.sha256").write_text(
            f"{digest}  predictions.jsonl\n", encoding="utf-8")

    results = _score(tmp_path, bench, run_dir)

    assert results["split"] == split


def test_a_sealed_claim_over_pilot_frames_is_rejected(tmp_path, bench):
    pilot = _split_frames(bench, "pilot")
    run_dir = _make_run(tmp_path, bench, frames=pilot,
                        predictions=[_prediction(frame, [])
                                     for frame in pilot],
                        split="sealed")

    with pytest.raises(ValueError, match="split"):
        _score(tmp_path, bench, run_dir)


# --- Sidecar encoding ------------------------------------------------------

def test_a_bom_prefixed_predictions_sidecar_is_read(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    digest = hashlib.sha256(
        (run_dir / "predictions.jsonl").read_bytes()).hexdigest()
    # PowerShell's default on Windows: UTF-8 with a BOM.
    (run_dir / "predictions.sha256").write_text(
        f"{digest}  predictions.jsonl\n", encoding="utf-8-sig")

    _score(tmp_path, bench, run_dir)


def test_an_undecodable_predictions_sidecar_names_the_file(tmp_path, bench):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    (run_dir / "predictions.sha256").write_bytes(
        b"\xff\xfe" + "hash  predictions.jsonl\n".encode("utf-16-le"))

    with pytest.raises(ValueError, match="predictions.sha256"):
        _score(tmp_path, bench, run_dir)


# --- Value validation ------------------------------------------------------

@pytest.mark.parametrize("rate", [float("nan"), float("inf"), -1.0])
def test_an_invalid_usd_rate_is_rejected(tmp_path, bench, rate):
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match="usd_per_gpu_hour"):
        _score(tmp_path, bench, run_dir, usd_per_gpu_hour=rate)


def test_a_non_numeric_bar_minimum_is_rejected(tmp_path, bench):
    bars = json.loads(bench.bars.read_text(encoding="utf-8"))
    bars["bars"]["B1"]["per_class_min"]["person"] = "0.85"
    bench.bars.write_text(json.dumps(bars), encoding="utf-8")
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match="per_class_min"):
        _score(tmp_path, bench, run_dir)


@pytest.mark.parametrize("field, value", [("drawn", "false"), ("status", 1)])
def test_reference_field_types_are_checked(tmp_path, bench, field, value):
    payload = json.loads(bench.references.read_text(encoding="utf-8"))
    payload["person"]["frame_00.jpg"][0][field] = value
    bench.references.write_text(json.dumps(payload), encoding="utf-8")
    _relock(bench)
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match=field):
        _score(tmp_path, bench, run_dir)


def test_a_non_finite_reference_coordinate_is_rejected(tmp_path, bench):
    payload = json.loads(bench.references.read_text(encoding="utf-8"))
    payload["person"]["frame_00.jpg"][0]["box_xyxy"] = [
        0.0, 0.0, float("nan"), 10.0]
    bench.references.write_text(json.dumps(payload), encoding="utf-8")
    _relock(bench)
    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    with pytest.raises(ValueError, match="box_xyxy"):
        _score(tmp_path, bench, run_dir)


# --- One read for parsing and hashing --------------------------------------

def test_read_predictions_returns_the_bytes_it_parsed(tmp_path, bench):
    from score_arm import read_predictions

    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)

    records, raw = read_predictions(run_dir / "predictions.jsonl")

    assert raw == (run_dir / "predictions.jsonl").read_bytes()
    assert [record["frame"] for record in records] == GOLDEN_FRAMES


# --- CLI -------------------------------------------------------------------

def test_cli_writes_results_and_returns_0(tmp_path, bench, capsys):
    import score_arm

    run_dir = _make_run(tmp_path, bench, frames=GOLDEN_FRAMES,
                        predictions=GOLDEN_PREDICTIONS)
    out = tmp_path / "cli-results.json"

    code = score_arm.main([
        "--run", str(run_dir),
        "--gold-dir", str(bench.gold_dir),
        "--lock", str(bench.lock),
        "--manifest", str(bench.manifest),
        "--references", str(bench.references),
        "--bars", str(bench.bars),
        "--out", str(out),
    ])

    assert code == 0
    assert out.is_file()
    printed = capsys.readouterr().out
    assert "person" in printed
    assert "B1" in printed


def test_cli_returns_2_on_a_missing_run(tmp_path, capsys):
    import score_arm

    code = score_arm.main(["--run", str(tmp_path / "nope")])

    assert code == 2
    assert "score_arm:" in capsys.readouterr().err

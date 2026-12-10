"""decide: sealed results.json files -> DECISION.md (Task 5.3).

Written first (TDD RED): ``scripts/annotation/decide.py`` does not exist yet.
Every fixture lives in ``tmp_path`` - the real reports directory is never
written to.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

CLASSES = ("person", "telehandler", "mixer")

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


# --- Fixture world: gold dir, bars file, run dirs ---------------------------

def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")


def _digest(path):
    data = Path(path).read_bytes()
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


@pytest.fixture
def world(tmp_path):
    """The gold dir and bars file every fabricated results.json hashes."""
    gold = tmp_path / "gold_set"
    gold.mkdir()
    (gold / "gold_manifest.json").write_text(
        '{"frames": []}\n', encoding="utf-8")
    (gold / "gold_references.json").write_text(
        '{"person": {}}\n', encoding="utf-8")
    (gold / "benchmark.lock.json").write_text(
        '{"schema": 1}\n', encoding="utf-8")
    bars = tmp_path / "bars.json"
    _write_json(bars, BARS)
    return {"root": tmp_path, "gold": gold, "bars": bars}


def _ci(value, kept=1000):
    return {"interval": None if value is None else [value, value],
            "draws_kept": kept}


def _metrics(*, recall=0.95, precision=0.95, f1=0.95, mean_iou=0.9,
             tight=0.95, micro_f1=0.95, micro_kept=1000):
    per_class = {
        cls: {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "mean_iou": mean_iou,
            "ci": {"precision": _ci(precision),
                   "recall": _ci(recall),
                   "f1": _ci(f1)},
        }
        for cls in CLASSES
    }
    # micro holds scalars AND a nested ci dict (RESULTS_SCHEMA_VERSION was
    # not bumped when ci was added): consumers must index it by name.
    micro = {
        "precision": precision,
        "recall": recall,
        "f1": micro_f1,
        "ci": {"precision": _ci(precision, micro_kept),
               "recall": _ci(recall, micro_kept),
               "f1": _ci(micro_f1, micro_kept)},
    }
    tightness = {"n": 10, "median": 1.0, "p90": 1.2, "in_range_share": tight}
    return per_class, micro, mean_iou, tightness


def _make_results(world, arm, *, run_id=None, split="sealed", gpu=2.0,
                  wall=3.0, recall=0.95, precision=0.95, f1=0.95,
                  mean_iou=0.9, tight=0.95, micro_f1=0.95, micro_kept=1000,
                  peak_vram=4096.0):
    """Write one run directory whose results.json hashes its real artifacts.

    run.json and summary.json are schema-valid and the cost block is derived
    from the summary with score_arm.cost_metrics, exactly as a real
    results.json is.
    """
    from score_arm import cost_metrics, evaluate_bars

    run_id = run_id or f"run_{arm}"
    run_dir = world["root"] / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_json(run_dir / "run.json", {
        "schema": 1,
        "run_id": run_id,
        "arm": arm,
        "config_sha256": "a" * 64,
        "git_sha": "b" * 40,
        "split": split,
        "frames": [],
        "benchmark_lock_sha256": "c" * 64,
        "services": {},
        "started_at": "2026-12-09T14:03:22Z",
        "host": "test",
    })
    (run_dir / "predictions.jsonl").write_text(
        '{"frame": "f.jpg"}\n', encoding="utf-8")
    frames_done = 0 if gpu is None else 10
    summary = {
        "schema": 1,
        "run_id": run_id,
        "frames_total": frames_done,
        "frames_done": frames_done,
        "gpu_s_total": 0.0 if gpu is None else gpu * frames_done,
        "wall_s_total": 0.0 if wall is None else wall * frames_done,
        "peak_vram_mb": peak_vram,
        "stage_ms": {},
        "per_class": {},
        "exit_status": "ok",
        "exit_code": 0,
    }
    _write_json(run_dir / "summary.json", summary)
    per_class, micro, m_iou, tightness = _metrics(
        recall=recall, precision=precision, f1=f1, mean_iou=mean_iou,
        tight=tight, micro_f1=micro_f1, micro_kept=micro_kept)
    payload = {
        "schema": 1,
        "run_id": run_id,
        "arm": arm,
        "split": split,
        "iou_threshold": 0.5,
        "bootstrap": {"draws": 1000, "seed": 20261209, "level": 0.95},
        "classes": sorted(CLASSES),
        "per_class": per_class,
        "micro": micro,
        "mean_iou": m_iou,
        "tightness": tightness,
        "cost": cost_metrics(summary, None),
        "bars": evaluate_bars(per_class=per_class, micro=micro,
                              mean_iou_value=m_iou,
                              tightness_values=tightness, config=BARS),
        "inputs": {
            "run_json": _digest(run_dir / "run.json"),
            "predictions_jsonl": _digest(run_dir / "predictions.jsonl"),
            "summary_json": _digest(run_dir / "summary.json"),
            "gold_manifest_json": _digest(world["gold"] / "gold_manifest.json"),
            "gold_references_json": _digest(
                world["gold"] / "gold_references.json"),
            "benchmark_lock_json": _digest(
                world["gold"] / "benchmark.lock.json"),
            "bars_json": _digest(world["bars"]),
        },
    }
    path = run_dir / "results.json"
    _write_json(path, payload)
    return path


def _run(world, *paths, out=None):
    from decide import run_decision

    return run_decision(
        [str(path) for path in paths],
        bars_path=world["bars"],
        gold_dir=world["gold"],
        out_path=out or (world["root"] / "DECISION.md"))


# --- The winner rule (plan 5.4) -------------------------------------------

def test_one_arm_passing_every_bar_wins(world):
    passing = _make_results(world, "A1", gpu=3.0)
    failing = _make_results(world, "A2", gpu=1.0, micro_f1=0.5)

    decision = _run(world, passing, failing)

    assert decision["status"] == "winner"
    assert decision["winner"]["arm"] == "A1"
    assert decision["ranking"] == ["A1"]


def test_two_passing_arms_pick_the_lower_gpu_cost(world):
    expensive = _make_results(world, "A1", gpu=3.0, micro_f1=0.99)
    cheap = _make_results(world, "A2", gpu=1.0, micro_f1=0.84)

    decision = _run(world, expensive, cheap)

    # 5.4 ranks by cost, not by F1.
    assert decision["ranking"] == ["A2", "A1"]
    assert decision["winner"]["arm"] == "A2"


def test_gpu_ties_break_on_lower_wall_time(world):
    slow = _make_results(world, "A1", gpu=2.0, wall=5.0)
    fast = _make_results(world, "A2", gpu=2.0, wall=4.0)

    assert _run(world, slow, fast)["winner"]["arm"] == "A2"


def test_a_passing_arm_without_cost_is_refused(world):
    path = _make_results(world, "A1", gpu=None, wall=None)

    with pytest.raises(ValueError, match="gpu_s_per_frame"):
        _run(world, path)


# --- No deployment --------------------------------------------------------

def test_no_arm_passing_is_no_deployment_and_every_gap_is_listed(world):
    bad_recall = _make_results(world, "A1", recall=0.5, micro_f1=0.5)
    bad_geometry = _make_results(world, "A2", mean_iou=0.5, tight=0.5)

    decision = _run(world, bad_recall, bad_geometry)

    assert decision["status"] == "no-deployment"
    assert decision["winner"] is None
    gaps = {(gap["arm"], gap["bar"], gap["subject"])
            for gap in decision["gaps"]}
    for cls in CLASSES:
        assert ("A1", "B1", cls) in gaps
    assert ("A1", "B3", "micro_f1") in gaps
    assert ("A2", "B5", "mean_iou") in gaps
    assert ("A2", "B5", "tightness_in_range") in gaps
    # A check that passed is never listed as a gap.
    assert not any(arm == "A1" and bar == "B2" for arm, bar, _ in gaps)


def test_a_gap_records_the_actual_and_the_required_value(world):
    path = _make_results(world, "A1", recall=0.5)

    gaps = [gap for gap in _run(world, path)["gaps"]
            if gap["bar"] == "B1" and gap["subject"] == "person"]

    assert gaps[0]["actual"] == pytest.approx(0.5)
    assert gaps[0]["required"] == pytest.approx(0.85)
    assert gaps[0]["margin"] == pytest.approx(-0.35)


# --- The Pareto front -----------------------------------------------------

def test_a_dominated_arm_is_never_on_the_pareto_front(world):
    dominated = _make_results(world, "A1", gpu=4.0, micro_f1=0.70)
    best = _make_results(world, "A2", gpu=3.0, micro_f1=0.80)

    decision = _run(world, dominated, best)

    assert decision["pareto"] == ["A2"]
    assert decision["dominated"] == {"A1": "A2"}


def test_trade_off_arms_share_the_pareto_front(world):
    accurate = _make_results(world, "A1", gpu=5.0, micro_f1=0.90)
    cheap = _make_results(world, "A2", gpu=2.0, micro_f1=0.80)

    decision = _run(world, accurate, cheap)

    assert decision["pareto"] == ["A1", "A2"]
    assert decision["dominated"] == {}


# --- Artifact verification ------------------------------------------------

def test_tampered_artifact_is_refused_naming_the_file(world):
    path = _make_results(world, "A1")
    (path.parent / "predictions.jsonl").write_text(
        "tampered\n", encoding="utf-8")

    with pytest.raises(ValueError, match="predictions.jsonl"):
        _run(world, path)


def test_a_missing_artifact_is_refused_naming_the_file(world):
    path = _make_results(world, "A1")
    (path.parent / "summary.json").unlink()

    with pytest.raises(ValueError, match="summary.json"):
        _run(world, path)


def test_a_byte_count_mismatch_is_refused(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["inputs"]["run_json"]["bytes"] += 1
    _write_json(path, payload)

    with pytest.raises(ValueError, match="bytes"):
        _run(world, path)


def test_an_unknown_recorded_input_cannot_be_verified(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["inputs"]["mystery_artifact"] = {"sha256": "0" * 64, "bytes": 1}
    _write_json(path, payload)

    with pytest.raises(ValueError, match="mystery_artifact"):
        _run(world, path)


def test_a_missing_inputs_entry_is_refused(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["inputs"]["summary_json"]
    _write_json(path, payload)

    with pytest.raises(ValueError, match="summary_json"):
        _run(world, path)


# --- Which results enter the decision -------------------------------------

def test_a_non_sealed_results_file_is_ignored_with_a_note(world):
    sealed = _make_results(world, "A1")
    pilot = _make_results(world, "A2", split="pilot")

    decision = _run(world, sealed, pilot)

    assert decision["winner"]["arm"] == "A1"
    assert [row["run_id"] for row in decision["ignored"]] == ["run_A2"]


def test_two_results_for_one_arm_are_rejected(world):
    first = _make_results(world, "A1")
    second = _make_results(world, "A1", run_id="run_A1_again")

    with pytest.raises(ValueError, match="A1"):
        _run(world, first, second)


def test_no_sealed_results_is_an_error(world):
    pilot = _make_results(world, "A1", split="pilot")

    with pytest.raises(ValueError, match="sealed"):
        _run(world, pilot)


@pytest.mark.parametrize("split", [None, "sealed-ish"])
def test_an_unknown_split_is_refused(world, split):
    path = _make_results(world, "A1", split="pilot")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if split is None:
        del payload["split"]
    else:
        payload["split"] = split
    _write_json(path, payload)

    with pytest.raises(ValueError, match="split"):
        _run(world, path)


def test_the_ignored_list_is_sorted_by_path(world):
    sealed = _make_results(world, "A1")
    late = _make_results(world, "A2", split="pilot", run_id="z_run")
    early = _make_results(world, "A3", split="pilot", run_id="a_run")

    decision = _run(world, sealed, late, early)

    assert [Path(row["path"]).parent.name for row in decision["ignored"]] == [
        "a_run", "z_run"]


# --- Consistency of the sealed artifacts ----------------------------------

def test_a_bars_block_that_disagrees_with_bars_json_is_refused(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["bars"]["B3"]["pass"] = False
    _write_json(path, payload)

    with pytest.raises(ValueError, match="B3"):
        _run(world, path)


def test_sealed_results_must_agree_with_the_bars_threshold(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["iou_threshold"] = 0.75
    _write_json(path, payload)

    with pytest.raises(ValueError, match="iou_threshold"):
        _run(world, path)


def test_a_tampered_cost_is_refused(world):
    """cost is recomputed from the verified summary.json, not trusted."""
    path = _make_results(world, "A1", gpu=4.0)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["cost"]["gpu_s_per_frame"] = 0.5
    _write_json(path, payload)

    with pytest.raises(ValueError, match="gpu_s_per_frame"):
        _run(world, path)


def test_a_tampered_split_is_refused(world):
    """A pilot run relabelled sealed must not enter the decision."""
    path = _make_results(world, "A1", split="pilot")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["split"] = "sealed"
    _write_json(path, payload)

    with pytest.raises(ValueError, match="split"):
        _run(world, path)


@pytest.mark.parametrize("field, value", [
    ("run_id", "another_run"), ("arm", "A9")])
def test_a_tampered_run_id_or_arm_is_refused(world, field, value):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[field] = value
    _write_json(path, payload)

    with pytest.raises(ValueError, match=field):
        _run(world, path)


def test_a_results_missing_a_metric_key_fails_cleanly(world, capsys):
    """A missing metric must be `decide: ...` + exit 2, never a KeyError."""
    import decide

    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["per_class"]["person"]["recall"]
    _write_json(path, payload)

    code = decide.main([
        "--results", str(path), "--bars", str(world["bars"]),
        "--gold-dir", str(world["gold"]),
        "--out", str(world["root"] / "DECISION.md")])

    assert code == 2
    err = capsys.readouterr().err
    assert "decide:" in err
    assert "recall" in err


# --- CI quoting -----------------------------------------------------------

def test_a_full_ci_is_quoted(world):
    path = _make_results(world, "A1")
    out = world["root"] / "DECISION.md"

    _run(world, path, out=out)

    text = out.read_text(encoding="utf-8")
    assert "unreliable" not in text
    assert "[0.950, 0.950]" in text


def test_a_short_ci_is_reported_as_unreliable(world):
    path = _make_results(world, "A1", micro_kept=10)
    out = world["root"] / "DECISION.md"

    _run(world, path, out=out)

    text = out.read_text(encoding="utf-8")
    assert "unreliable" in text
    assert "10/1000" in text
    assert "with CI CI" not in text
    assert "with CI unreliable" in text


def test_unknown_ci_keys_are_tolerated(world):
    path = _make_results(world, "A1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["micro"]["ci"]["f1"]["note"] = "extra metadata"
    payload["micro"]["ci"]["mystery"] = {"interval": [0.1, 0.2],
                                        "draws_kept": 1000}
    _write_json(path, payload)

    assert _run(world, path)["status"] == "winner"


# --- DECISION.md ---------------------------------------------------------

def test_decision_md_has_the_table_front_and_portability_notes(world):
    dominated = _make_results(world, "A1", gpu=4.0, micro_f1=0.70)
    best = _make_results(world, "A2", gpu=3.0, micro_f1=0.90)
    out = world["root"] / "DECISION.md"

    _run(world, dominated, best, out=out)

    text = out.read_text(encoding="utf-8")
    assert "# DECISION" in text
    assert "| Arm |" in text
    assert "## Pareto front" in text
    assert "A1 (by A2)" in text
    assert "## Portability notes" in text
    assert "Portable to TAI" in text
    assert "## Verified inputs" in text
    assert str(world["bars"]) in text


def test_decision_md_is_deterministic(world):
    first_path = _make_results(world, "A1")
    second_path = _make_results(world, "A2", gpu=1.0)
    first = world["root"] / "first.md"
    second = world["root"] / "second.md"

    _run(world, first_path, second_path, out=first)
    _run(world, first_path, second_path, out=second)

    assert first.read_text(encoding="utf-8") == second.read_text(
        encoding="utf-8")


# --- CLI -----------------------------------------------------------------

def test_cli_writes_decision_md_and_returns_0(world, capsys):
    import decide

    path = _make_results(world, "A1")
    out = world["root"] / "cli-DECISION.md"

    code = decide.main([
        "--results", str(path), "--bars", str(world["bars"]),
        "--gold-dir", str(world["gold"]), "--out", str(out)])

    assert code == 0
    assert out.is_file()
    assert "winner A1" in capsys.readouterr().out


def test_cli_returns_2_on_an_unreadable_results_file(world, capsys):
    import decide

    bad = world["root"] / "broken" / "results.json"
    _write_json(bad, {"schema": 1})

    code = decide.main([
        "--results", str(bad), "--bars", str(world["bars"]),
        "--gold-dir", str(world["gold"]),
        "--out", str(world["root"] / "DECISION.md")])

    assert code == 2
    assert "decide:" in capsys.readouterr().err


def test_cli_discovers_results_under_the_results_root(world):
    import decide

    _make_results(world, "A1")
    out = world["root"] / "root-DECISION.md"

    code = decide.main([
        "--results-root", str(world["root"] / "runs"),
        "--bars", str(world["bars"]), "--gold-dir", str(world["gold"]),
        "--out", str(out)])

    assert code == 0
    assert out.is_file()


def test_cli_reports_an_empty_results_root(world, capsys):
    import decide

    empty = world["root"] / "empty"
    empty.mkdir()

    code = decide.main([
        "--results-root", str(empty), "--bars", str(world["bars"]),
        "--gold-dir", str(world["gold"]),
        "--out", str(world["root"] / "DECISION.md")])

    assert code == 2
    assert "results.json" in capsys.readouterr().err

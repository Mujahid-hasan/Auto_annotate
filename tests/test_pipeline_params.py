"""Ticket 01 (mixer confirmation board): class parameterization of the pipeline.

Deterministic seams only: config resolution, output-base / decision-bar paths,
expected counts, the class-aware uncertain-cause rule, the CLI surface, and the
byte-identical Phase 0 re-score regression. No model behaviour is tested.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import pipeline
from scoring import uncertain_cause

REPO = Path(__file__).resolve().parent.parent
PHASE0 = REPO / "reports" / "phase0" / "telehandler"

PIPELINE_SCRIPTS = [
    "preflight.py", "design_set.py", "crop_stats.py", "stage.py",
    "stage_held_back.py", "dry_run.py", "run_phase0.py", "run_sealed.py",
    "score_phase0.py", "score_sealed.py", "discovery_analysis.py",
]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- config-driven resolution -----------------------------------------------


def test_resolver_maps_each_class_to_its_config_entry():
    for name in ("telehandler", "concrete_mixer_truck"):
        ctx = pipeline.resolve(name)
        assert ctx.class_name == name
        assert ctx.dataset_dir.name == ctx.cfg["dataset_dir"]
        assert ctx.dataset_dir == ctx.repo / "Datasets" / ctx.cfg["dataset_dir"]


def test_datasets_root_resolution_for_both_classes():
    for name in ("telehandler", "concrete_mixer_truck"):
        ctx = pipeline.resolve(name)
        assert (ctx.dataset_dir / "annotations.json").is_file(), ctx.dataset_dir
        assert (ctx.dataset_dir / "crops").is_dir(), ctx.dataset_dir


def test_decision_bar_path_is_config_driven():
    ctx = pipeline.resolve("telehandler")
    assert ctx.decision_bar == REPO / "docs" / "verification" / "telehandler-decision-bar.md"
    assert ctx.decision_bar.is_file()
    mixer = pipeline.resolve("concrete_mixer_truck")
    assert mixer.decision_bar == REPO / "docs" / "verification" / "concrete_mixer_truck-decision-bar.md"


def test_output_base_follows_experiment_and_class():
    ctx = pipeline.resolve("telehandler", experiment="phase0")
    assert ctx.out_dir == PHASE0
    mixer = pipeline.resolve("concrete_mixer_truck")
    assert mixer.out_dir == REPO / "reports" / "confirmation" / "concrete_mixer_truck"


def test_expected_counts_come_from_config():
    ctx = pipeline.resolve("telehandler")
    assert ctx.expected_counts["eligible_boxes"] == 1097
    assert ctx.expected_counts["working_boxes"] == 823
    assert ctx.expected_counts["held_back_boxes"] == 274
    # mixer counts are measured in preflight, never assumed (plan §2)
    assert pipeline.resolve("concrete_mixer_truck").expected_counts == {}


def test_unknown_class_fails_closed():
    with pytest.raises(ValueError):
        pipeline.resolve("no_such_class")


# --- class-aware scoring seam ------------------------------------------------


def test_uncertain_cause_uses_the_target_class():
    checklist = {"competing_structure": "no"}
    assert uncertain_cause(checklist, "telehandler", "telehandler") == "unusable_crop"
    assert uncertain_cause(checklist, "Telehandler ", "telehandler") == "unusable_crop"
    assert uncertain_cause(checklist, "concrete mixer truck", "telehandler") == "class_ambiguity"
    mixer = "concrete_mixer_truck"
    assert uncertain_cause(checklist, "concrete mixer truck", mixer) == "unusable_crop"
    assert uncertain_cause(checklist, "telehandler", mixer) == "class_ambiguity"


# --- CLI surface --------------------------------------------------------------


@pytest.mark.parametrize("script", PIPELINE_SCRIPTS)
def test_pipeline_scripts_expose_class_argument(script):
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / script), "--help"],
        capture_output=True, text=True, cwd=REPO,
    )
    assert proc.returncode == 0, proc.stderr
    assert "--class" in proc.stdout, script


# --- byte-identical Phase 0 regression ----------------------------------------


REGRESSION_INPUTS = [
    "raw.jsonl", "raw_sealed.jsonl", "manifest_working.jsonl",
    "manifest_held_back.jsonl", "mapping_working.json", "mapping_held_back.json",
    "mapping_examples.json", "measurement_run.json", "sealed_run.json",
    "box_opened.json",
]


@pytest.mark.skipif(not (PHASE0 / "raw.jsonl").exists(),
                    reason="local gitignored Phase 0 raw logs not present")
def test_rescore_phase0_is_byte_identical(tmp_path):
    base = tmp_path / "reports" / "phase0" / "telehandler"
    base.mkdir(parents=True)
    for name in REGRESSION_INPUTS:
        shutil.copyfile(PHASE0 / name, base / name)
    bar = tmp_path / "docs" / "verification"
    bar.mkdir(parents=True)
    shutil.copyfile(REPO / "docs" / "verification" / "telehandler-decision-bar.md",
                    bar / "telehandler-decision-bar.md")

    committed_scores = json.loads((PHASE0 / "scores.json").read_text())
    committed_sealed = json.loads((PHASE0 / "sealed_scores.json").read_text())
    common = ["--class", "telehandler", "--experiment", "phase0",
              "--out-dir", str(base), "--config", str(tmp_path / "classes.yaml")]
    shutil.copyfile(REPO / "configs" / "classes.yaml", tmp_path / "classes.yaml")

    working = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "score_phase0.py"), *common,
         "--date", committed_scores["date"], "--no-inspect"],
        capture_output=True, text=True, cwd=tmp_path,
    )
    assert working.returncode == 0, working.stdout + working.stderr
    assert sha256(base / "scores.json") == sha256(PHASE0 / "scores.json")

    sealed = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "score_sealed.py"), *common,
         "--scored-at", committed_sealed["scored_at"]],
        capture_output=True, text=True, cwd=tmp_path,
    )
    assert sealed.returncode == 0, sealed.stdout + sealed.stderr
    assert sha256(base / "sealed_scores.json") == sha256(PHASE0 / "sealed_scores.json")
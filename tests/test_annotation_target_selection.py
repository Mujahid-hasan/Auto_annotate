"""Issue #2 — per-run target and discriminator config selection.

Everything is tested at the agreed seam: the scorer command line, with raw
proposal and verification JSONL plus a per-class config in, and the metrics
table out. The committed fixtures are small and deterministic; no model call,
GPU or local raw log is needed. The golden outputs were produced by the
pre-change scorers, so they pin the existing numbers.
"""

import shutil
from pathlib import Path

import pytest

from conftest import run_script

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts" / "annotation"
SCORER = SCRIPTS / "score_pipeline.py"
SCORE = SCRIPTS / "score.py"
FIX = Path(__file__).resolve().parent / "fixtures"
ANN = FIX / "annotation"
TELE_CONFIG = REPO / "configs" / "discriminators_telehandler.yaml"
PERSON_CONFIG = FIX / "discriminators_person_minimal.yaml"


def fixture_args(root, target="telehandler", config=TELE_CONFIG,
                 extra=(), omit=()):
    """Build the scorer CLI, allowing individual flags to be omitted."""
    pairs = {
        "--dataset": str(root / "dataset"),
        "--propose": str(root / "proposals.jsonl"),
        "--verify": str(root / "verifications.jsonl"),
        "--answer-key": str(root),
        "--target": target,
        "--config": str(config),
    }
    args = [part for flag, value in pairs.items() if flag not in omit
            for part in (flag, value)]
    return args + list(extra)


def isolated(tmp_path):
    """Copy the committed fixtures into an isolated directory."""
    shutil.copytree(ANN / "dataset", tmp_path / "dataset")
    for name in ("proposals.jsonl", "verifications.jsonl", "key.json", "answers.csv"):
        shutil.copyfile(ANN / name, tmp_path / name)
    return tmp_path


def test_pipeline_fixture_baseline_is_byte_identical(tmp_path):
    root = isolated(tmp_path)
    proc = run_script(SCORER, *fixture_args(
        root, extra=("--rule", "tip_only", "--label", "fixture")))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == (ANN / "pipeline_expected.txt").read_text(encoding="utf-8")


def test_stage_fixture_baseline_is_byte_identical(tmp_path):
    root = isolated(tmp_path)
    proc = run_script(SCORE, *fixture_args(root))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == (ANN / "score_expected.txt").read_text(encoding="utf-8")


def test_scorer_honours_selected_target_in_the_metric(tmp_path):
    """The reported name and its metric both follow --target.

    --rescue none is required: under the default --rescue all, verification-
    confirmed boxes are deliberately counted as named <target> regardless of
    the proposal's label (the existing rescue rule).
    """
    root = isolated(tmp_path)
    common = ("--rule", "tip_only", "--rescue", "none")
    tele = run_script(SCORER, *fixture_args(root, extra=common))
    assert tele.returncode == 0, tele.stdout + tele.stderr
    assert "candidates (claim telehandler) 2" in tele.stdout
    assert "NAMING     called 'telehandler'     2/3 = 66.7%" in tele.stdout

    person = run_script(SCORER, *fixture_args(root, target="person",
                                       config=PERSON_CONFIG, extra=common))
    assert person.returncode == 0, person.stdout + person.stderr
    assert "candidates (claim person) 0" in person.stdout
    assert "NAMING     called 'person'     0/3 = 0.0%" in person.stdout
    assert "NAMING     called 'telehandler'" not in person.stdout


def test_default_config_comes_from_the_class_entry(tmp_path):
    root = isolated(tmp_path)
    proc = run_script(SCORER, *fixture_args(root, omit=("--config",),
                                     extra=("--rule", "tip_only", "--label", "fixture")))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == (ANN / "pipeline_expected.txt").read_text(encoding="utf-8")


def test_unknown_target_fails_closed(tmp_path):
    root = isolated(tmp_path)
    proc = run_script(SCORER, *fixture_args(root, target="no_such_class",
                                     omit=("--config",)))
    assert proc.returncode != 0
    assert "unknown annotation target: no_such_class" in proc.stderr


def test_missing_config_fails_closed(tmp_path):
    root = isolated(tmp_path)
    proc = run_script(SCORER, *fixture_args(
        root, config=REPO / "configs" / "not_a_config.yaml"))
    assert proc.returncode != 0
    assert "discriminator config not found" in proc.stderr


def test_config_for_a_different_class_fails_closed(tmp_path):
    """A person config cannot silently score a telehandler run."""
    root = isolated(tmp_path)
    proc = run_script(SCORER, *fixture_args(root, config=PERSON_CONFIG))
    assert proc.returncode != 0
    assert "does not match discriminator config class" in proc.stderr


def test_config_without_class_metadata_fails_closed(tmp_path):
    """An explicit config must declare which class it describes."""
    meta_less = tmp_path / "no_meta.yaml"
    meta_less.write_text(
        "labels: [person]\ncurrent: 'person'\n"
        "feature_question: 'what do you see?'\nfeature_rule: {require_all: []}\n",
        encoding="utf-8")
    root = tmp_path / "run"
    root.mkdir(parents=True, exist_ok=True)
    isolated(root)
    proc = run_script(SCORER, *fixture_args(root, target="person", config=meta_less))
    assert proc.returncode != 0
    assert "has no meta.class" in proc.stderr


@pytest.mark.parametrize("script", [
    "propose.py", "verify.py", "score.py", "score_pipeline.py", "adjudicate.py",
])
def test_every_stage_exposes_target_selection(script):
    """Proposal, verification, scoring and adjudication share one interface."""
    proc = run_script(SCRIPTS / script, "--help")
    assert proc.returncode == 0, proc.stderr
    assert "--target" in proc.stdout, script
    assert "--config" in proc.stdout, script
    assert "--answer-key" in proc.stdout, script

"""Explicit experiment records: contract, allocation, launcher rules, backfill.

Every fixture is a fabricated run root in ``tmp_path``; the real
``reports/experiments`` is never read or written. The backfill tests use the
real 11 pilot run timestamps but a fixed UTC+6 zone, so the expected
date grouping does not depend on the machine running the tests.
"""

import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

NOW = datetime(2026, 12, 13, 8, 42, 11, tzinfo=timezone.utc)
TZ = timezone(timedelta(hours=6))  # the owner's zone: the design's real dates


def _record(experiment_id="exp-20261213-1", **overrides):
    payload = {
        "schema": 1,
        "experiment_id": experiment_id,
        "label": "Experiment 1",
        "date": "2026-12-13",
        "split": "pilot",
        "created_at": "2026-12-13T08:42:11Z",
        "created_by": "tests",
        "host": "ws-01",
        "legacy_runs": [],
    }
    payload.update(overrides)
    return payload


def _write(root, payload):
    path = root / "_registry" / f"{payload['experiment_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _run_dir(root, run_id, *, started_at, arm="A1", split="pilot",
             experiment_id=None):
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    payload = {
        "schema": 1,
        "run_id": run_id,
        "arm": arm,
        "config_sha256": "a" * 64,
        "git_sha": "b" * 40,
        "split": split,
        "frames": [],
        "benchmark_lock_sha256": "c" * 64,
        "services": {},
        "started_at": started_at,
        "host": "ws-01",
    }
    if experiment_id is not None:
        payload.update(schema=2, experiment_id=experiment_id)
    (run_dir / "run.json").write_text(
        json.dumps(payload, sort_keys=True), encoding="utf-8")
    return run_dir


# The real 11 pilot runs: (run id, arm, started_at UTC). Local is UTC+6.
PILOT_RUNS = (
    ("20261210T084330Z__A1__pilot__ae7802", "A1", "2026-12-10T08:43:31Z"),
    ("20261210T151602Z__A1__pilot__5dfff4", "A1", "2026-12-10T15:16:02Z"),
    ("20261210T163308Z__A3__pilot__8aa9dc", "A3", "2026-12-10T16:33:08Z"),
    ("20261211T010127Z__A3__pilot__78d73d", "A3", "2026-12-11T01:01:28Z"),
    ("20261211T061631Z__A4__pilot__649a32", "A4", "2026-12-11T06:16:33Z"),
    ("20261211T065249Z__A4__pilot__90b056", "A4", "2026-12-11T06:52:51Z"),
    ("20261211T083519Z__A4__pilot__bcf574", "A4", "2026-12-11T08:35:21Z"),
    ("20261211T104047Z__A2__pilot__bf174a", "A2", "2026-12-11T10:40:48Z"),
    ("20261211T111725Z__A5__pilot__26537a", "A5", "2026-12-11T11:17:26Z"),
    ("20261211T120835Z__A5__pilot__f49a5a", "A5", "2026-12-11T12:08:37Z"),
    ("20261211T183722Z__A4__pilot__5e6358", "A4", "2026-12-11T18:37:22Z"),
)


def _pilot_root(tmp_path):
    for run_id, arm, started in PILOT_RUNS:
        _run_dir(tmp_path, run_id, started_at=started, arm=arm)
    return tmp_path


# --- Contract ---------------------------------------------------------------

def test_a_valid_record_round_trips(tmp_path):
    from experiment import experiments

    path = _write(tmp_path, _record())

    assert experiments.read_experiment(path) == _record()
    assert [record["experiment_id"] for record in
            experiments.load_experiments(tmp_path)] == ["exp-20261213-1"]


@pytest.mark.parametrize("overrides, match", [
    ({"extra": 1}, "unknown field"),
    ({"experiment_id": "experiment-one"}, "experiment_id"),
    ({"date": "13 Dec 2026"}, "date"),
    ({"date": "2026-02-30"}, "date"),
    ({"label": ""}, "label"),
    ({"label": "x" * 81}, "label"),
    ({"created_at": "2026-12-13 08:42"}, "created_at"),
    ({"legacy_runs": ["has space"]}, "legacy_runs"),
    ({"legacy_runs": ["run-1", "run-1"]}, "duplicate"),
])
def test_a_bad_record_field_is_rejected(tmp_path, overrides, match):
    from experiment import experiments

    path = _write(tmp_path, _record(**overrides))

    with pytest.raises(ValueError, match=match):
        experiments.read_experiment(path)


def test_the_filename_must_match_the_id(tmp_path):
    from experiment import experiments

    payload = _record("exp-20261213-1")
    path = tmp_path / "_registry" / "exp-20261213-2.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="filename"):
        experiments.read_experiment(path)


# --- Allocation and creation ------------------------------------------------

def test_ids_are_the_smallest_free_number_per_date():
    from experiment.experiments import allocate_id

    records = [{"experiment_id": "exp-20261213-1"},
               {"experiment_id": "exp-20261213-3"},
               {"experiment_id": "exp-20261212-1"}]

    assert allocate_id(records, "20261213") == "exp-20261213-2"
    assert allocate_id(records, "20261214") == "exp-20261214-1"


def test_labels_continue_after_the_highest_existing():
    from experiment.experiments import next_label

    records = [{"label": "Experiment 1"}, {"label": "Experiment 7"},
               {"label": "Nightly"}]

    assert next_label(records) == "Experiment 8"
    assert next_label(records, "Backfill 10 Dec") == "Backfill 10 Dec"


def test_create_is_exclusive_and_never_overwrites(tmp_path):
    from experiment.experiments import create_experiment

    first = create_experiment(
        tmp_path, date="2026-12-13", split="pilot",
        experiment_id="exp-20261213-1", now=NOW)
    path = tmp_path / "_registry" / "exp-20261213-1.json"
    before = path.read_bytes()

    again = create_experiment(
        tmp_path, date="2026-12-13", split="pilot",
        experiment_id="exp-20261213-1", label="Other", now=NOW)

    assert again == first
    assert path.read_bytes() == before


def test_create_retries_after_an_id_collision(tmp_path, monkeypatch):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1", split="sealed"))
    real = experiments._create_exclusive
    calls = []

    def racing(path, payload):
        # Another launcher takes the k we just allocated, then we retry.
        if not calls:
            calls.append(path)
            _write(tmp_path, _record("exp-20261213-2", split="sealed"))
            raise FileExistsError(path)
        real(path, payload)

    monkeypatch.setattr(experiments, "_create_exclusive", racing)
    record = experiments.create_experiment(
        tmp_path, date="2026-12-13", split="pilot", now=NOW)

    assert record["experiment_id"] == "exp-20261213-3"
    assert calls


def test_create_reuses_a_concurrent_record_for_the_same_date_and_split(
        tmp_path, monkeypatch):
    from experiment import experiments

    real = experiments._create_exclusive
    calls = []

    def racing(path, payload):
        if not calls:
            calls.append(path)
            real(path, payload)
            raise FileExistsError(path)
        real(path, payload)

    monkeypatch.setattr(experiments, "_create_exclusive", racing)
    record = experiments.create_experiment(
        tmp_path, date="2026-12-13", split="pilot", now=NOW)

    assert record["experiment_id"] == "exp-20261213-1"
    assert len(experiments.load_experiments(tmp_path)) == 1


# --- Launcher resolution (design 4.4) ---------------------------------------

def test_resolve_attaches_to_the_newest_record_of_the_date_and_split(
        tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1"))
    _write(tmp_path, _record("exp-20261213-2", label="Experiment 2"))
    _write(tmp_path, _record("exp-20261212-1", date="2026-12-12",
                             label="Experiment 3"))

    record = experiments.resolve_experiment(
        tmp_path, date="2026-12-13", split="pilot")

    assert record["experiment_id"] == "exp-20261213-2"


def test_resolve_creates_when_no_record_matches_the_split(tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1", split="sealed"))

    record = experiments.resolve_experiment(
        tmp_path, date="2026-12-13", split="pilot", now=NOW)

    assert record["experiment_id"] == "exp-20261213-2"
    assert record["label"] == "Experiment 2"


def test_resolve_refuses_a_split_mismatch_unless_allowed(tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1", split="sealed"))

    with pytest.raises(ValueError, match="allow-split-mix"):
        experiments.resolve_experiment(
            tmp_path, date="2026-12-13", split="pilot",
            experiment_id="exp-20261213-1")
    record = experiments.resolve_experiment(
        tmp_path, date="2026-12-13", split="pilot",
        experiment_id="exp-20261213-1", allow_split_mix=True)
    assert record["split"] == "sealed"


def test_resolve_requires_an_explicit_id_to_exist(tmp_path):
    from experiment import experiments

    with pytest.raises(ValueError, match="does not exist"):
        experiments.resolve_experiment(
            tmp_path, date="2026-12-13", split="pilot",
            experiment_id="exp-20261213-9")


# --- Backfill (design 4.5) ---------------------------------------------------

def test_backfill_groups_the_real_pilot_runs_into_three_experiments(
        tmp_path):
    from experiment import experiments

    _pilot_root(tmp_path)

    groups, notes = experiments.plan_backfill(tmp_path, tz=TZ)

    assert notes == []
    assert [(group.date, group.split, len(group.runs))
            for group in groups] == [
        ("2026-12-10", "pilot", 3),
        ("2026-12-11", "pilot", 7),
        ("2026-12-12", "pilot", 1),
    ]
    assert [group.experiment["label"] for group in groups] == [
        "Experiment 1", "Experiment 2", "Experiment 3"]
    assert [group.experiment["experiment_id"] for group in groups] == [
        "exp-20261210-1", "exp-20261211-1", "exp-20261212-1"]
    # The 11 Dec 18:37 UTC run is 12 Dec locally - the whole reason the
    # grouping uses the local date, not the UTC one.
    assert groups[2].run_ids == (
        "20261211T183722Z__A4__pilot__5e6358",)

    labels = experiments._version_labels(groups[1].runs)
    assert [labels[run_id] for run_id, arm, _ in PILOT_RUNS[3:10]
            if arm == "A4"] == ["A4 v1", "A4 v2", "A4 v3"]
    assert [labels[run_id] for run_id, arm, _ in PILOT_RUNS[3:10]
            if arm == "A5"] == ["A5 v1", "A5 v2"]


def test_backfill_dry_run_writes_nothing(tmp_path):
    from experiment import experiments

    _pilot_root(tmp_path)

    experiments.backfill(tmp_path, tz=TZ)

    assert not (tmp_path / "_registry").exists()


def test_backfill_apply_writes_the_records_and_is_idempotent(tmp_path):
    from experiment import experiments

    _pilot_root(tmp_path)

    applied, _notes = experiments.backfill(
        tmp_path, write=True, now=NOW, tz=TZ)

    assert [group.experiment["experiment_id"] for group in applied] == [
        "exp-20261210-1", "exp-20261211-1", "exp-20261212-1"]
    records = experiments.load_experiments(tmp_path)
    assert [record["label"] for record in records] == [
        "Experiment 1", "Experiment 2", "Experiment 3"]
    assert [len(record["legacy_runs"]) for record in records] == [3, 7, 1]
    assert all(record["split"] == "pilot" for record in records)

    again, _notes = experiments.plan_backfill(tmp_path, tz=TZ)
    assert again == []
    experiments.backfill(tmp_path, write=True, now=NOW, tz=TZ)
    assert len(experiments.load_experiments(tmp_path)) == 3


def test_backfill_never_rewrites_run_json(tmp_path):
    from experiment import experiments

    _pilot_root(tmp_path)
    before = {
        path.parent.name: path.read_bytes()
        for path in tmp_path.glob("*/run.json")}

    experiments.backfill(tmp_path, write=True, now=NOW, tz=TZ)

    assert {path.parent.name: path.read_bytes()
            for path in tmp_path.glob("*/run.json")} == before


def test_backfill_skips_assigned_and_schema_two_runs(tmp_path):
    from experiment import experiments

    _pilot_root(tmp_path)
    _write(tmp_path, _record(
        "exp-20261210-2", date="2026-12-10",
        legacy_runs=["20261210T084330Z__A1__pilot__ae7802"]))
    _run_dir(
        tmp_path, "20261210T170000Z__A1__pilot__000001",
        started_at="2026-12-10T17:00:00Z",
        experiment_id="exp-20261210-2")

    groups, _notes = experiments.plan_backfill(tmp_path, tz=TZ)

    assigned = {run_id for group in groups for run_id in group.run_ids}
    assert "20261210T084330Z__A1__pilot__ae7802" not in assigned
    assert "20261210T170000Z__A1__pilot__000001" not in assigned
    assert len(groups[0].runs) == 2  # the other two 10 Dec runs


def test_backfill_notes_a_run_without_started_at(tmp_path):
    from experiment import experiments

    _run_dir(tmp_path, "run-no-time", started_at=None)

    groups, notes = experiments.plan_backfill(tmp_path, tz=TZ)

    assert groups == []
    assert notes == ["run-no-time: no started_at; left unassigned"]


# --- assign / prune ---------------------------------------------------------

def test_assign_adds_one_run_to_a_record(tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1"))

    record = experiments.assign(
        tmp_path, "exp-20261213-1", "20261210T084330Z__A1__pilot__ae7802")

    assert record["legacy_runs"] == [
        "20261210T084330Z__A1__pilot__ae7802"]
    assert experiments.load_experiments(tmp_path)[0]["legacy_runs"] == (
        record["legacy_runs"])


def test_assign_refuses_a_run_already_in_another_experiment(tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1",
                             legacy_runs=["run-1"]))
    _write(tmp_path, _record("exp-20261213-2", label="Experiment 2"))

    with pytest.raises(ValueError, match="already assigned"):
        experiments.assign(tmp_path, "exp-20261213-2", "run-1")


def test_prune_lists_only_empty_records(tmp_path):
    from experiment import experiments

    _write(tmp_path, _record("exp-20261213-1", legacy_runs=["run-1"]))
    _write(tmp_path, _record("exp-20261213-2", label="Experiment 2"))

    assert experiments.prune(tmp_path) == ["exp-20261213-2"]
    assert len(experiments.load_experiments(tmp_path)) == 2

    assert experiments.prune(tmp_path, write=True) == ["exp-20261213-2"]
    assert [record["experiment_id"] for record in
            experiments.load_experiments(tmp_path)] == ["exp-20261213-1"]

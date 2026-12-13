#!/usr/bin/env python3
"""Explicit experiment records: read/write, id and label allocation, backfill.

One file per experiment lives in ``<out_root>/_registry/<experiment_id>.json``
(schema 1, exact fields). The record is identity only - the runs are the
content:

- ``experiment_id``: ``exp-YYYYMMDD-N``, N the smallest free number for that
  local date.
- ``label``: what the UI shows (``Experiment 1``), auto-numbered after the
  highest existing label unless given.
- ``date``: the local date the owner reads (``YYYY-MM-DD``).
- ``split``: the run split recorded when the experiment was created.
- ``legacy_runs``: schema-1 run ids assigned by the backfill; empty for new
  experiments.

Creation is exclusive (``O_CREAT | O_EXCL``): two launchers racing on one id
cannot overwrite each other. The loser re-reads the winner's record and uses
it when it is for the same date and split, otherwise it retries the next free
number (bounded).

Commands::

    python scripts/annotation/experiment/experiments.py backfill --dry-run
    python scripts/annotation/experiment/experiments.py backfill --write
    python scripts/annotation/experiment/experiments.py assign <id> <run_id>
    python scripts/annotation/experiment/experiments.py prune --dry-run

The backfill groups each unassigned schema-1 run by (local date of
``started_at``, split), in ascending date order so ``Experiment 1`` is the
oldest batch. It never rewrites ``run.json`` (immutable, hashed by
``results.json``); membership goes into the record's ``legacy_runs``. It is
idempotent: a run already named by a schema-2 ``run.json.experiment_id`` or by
any ``legacy_runs`` list is skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from dataclasses import dataclass, replace
from datetime import date as date_cls, datetime, timedelta, timezone
from pathlib import Path

# Run as ``python scripts/annotation/experiment/experiments.py``: the package
# parent (for ``experiment.record``) and the repo root (for ``dashboard``)
# are not on sys.path.
ANNOTATION_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = ANNOTATION_DIR.parents[1]
for _entry in (ANNOTATION_DIR, REPO_ROOT):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from dashboard.format import parse_ts  # noqa: E402
from experiment.record import (  # noqa: E402
    EXPERIMENT_ID_PATTERN, RUN_ID_PATTERN, write_canonical_json)

# --- Registry contract -------------------------------------------------------

EXPERIMENT_SCHEMA_VERSION = 1
REGISTRY_DIRNAME = "_registry"

# The exact top-level fields of one record, no others.
EXPERIMENT_FIELDS = (
    "schema", "experiment_id", "label", "date", "split", "created_at",
    "created_by", "host", "legacy_runs",
)

MAX_LABEL_LENGTH = 80
# How many id collisions one create may tolerate before giving up.
MAX_CREATE_ATTEMPTS = 100

BACKFILL_CREATED_BY = "scripts/annotation/experiment/experiments.py"
LAUNCHER_CREATED_BY = "scripts/annotation/run_arm.py"

_LABEL_PATTERN = re.compile(r"^Experiment ([0-9]+)$")
_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DAY_PATTERN = re.compile(r"^[0-9]{8}$")


def registry_dir(out_root: Path | str) -> Path:
    """The registry directory for a run root (it may not exist yet)."""
    return Path(out_root) / REGISTRY_DIRNAME


def experiment_path(out_root: Path | str, experiment_id: str) -> Path:
    """The one file that holds an experiment record."""
    if not isinstance(experiment_id, str) or not (
            EXPERIMENT_ID_PATTERN.fullmatch(experiment_id)):
        raise ValueError(
            f"experiment_id: expected to match "
            f"{EXPERIMENT_ID_PATTERN.pattern!r}, got {experiment_id!r}")
    return registry_dir(out_root) / f"{experiment_id}.json"


# --- Validation --------------------------------------------------------------

def _object(where: str, value: object, fields: tuple[str, ...]) -> dict:
    """Require exactly ``fields``; reject unknown and missing keys."""
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    unknown = sorted(set(value) - set(fields))
    if unknown:
        raise ValueError(
            f"{where}: unknown field {unknown[0]!r}; "
            f"allowed: {', '.join(fields)}")
    missing = [name for name in fields if name not in value]
    if missing:
        raise ValueError(f"{where}: missing required field {missing[0]!r}")
    return value


def _text(where: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a string, got {value!r}")
    return value


def _date(where: str, value: object) -> str:
    if not isinstance(value, str) or not _DATE_PATTERN.fullmatch(value):
        raise ValueError(f"{where}: expected YYYY-MM-DD, got {value!r}")
    try:
        date_cls.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{where}: invalid date {value!r}: {exc}") from exc
    return value


def _utc_timestamp(where: str, value: object) -> str:
    """An aware ISO-8601 timestamp at UTC (a naive one is not UTC)."""
    _text(where, value)
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"{where}: expected an ISO-8601 timestamp, got {value!r}") from exc
    if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
        raise ValueError(f"{where}: expected UTC, got {value!r}")
    return value


def validate_experiment_record(payload: dict, *, path: Path | str | None = None
                               ) -> dict:
    """Validate one registry record: exact fields, id grammar, date, runs."""
    where = str(path) if path is not None else "experiment record"
    _object(where, payload, EXPERIMENT_FIELDS)
    schema = payload["schema"]
    if isinstance(schema, bool) or schema != EXPERIMENT_SCHEMA_VERSION:
        raise ValueError(
            f"{where}.schema: expected {EXPERIMENT_SCHEMA_VERSION}, "
            f"got {schema!r}")
    experiment_id = _text(f"{where}.experiment_id", payload["experiment_id"])
    if not EXPERIMENT_ID_PATTERN.fullmatch(experiment_id):
        raise ValueError(
            f"{where}.experiment_id: expected to match "
            f"{EXPERIMENT_ID_PATTERN.pattern!r}, got {experiment_id!r}")
    if path is not None and Path(path).stem != experiment_id:
        raise ValueError(
            f"{where}.experiment_id: {experiment_id!r} does not match the "
            f"filename {Path(path).name!r}")
    label = _text(f"{where}.label", payload["label"])
    if not label.strip() or len(label) > MAX_LABEL_LENGTH:
        raise ValueError(
            f"{where}.label: expected 1..{MAX_LABEL_LENGTH} characters, "
            f"got {label!r}")
    _date(f"{where}.date", payload["date"])
    _text(f"{where}.split", payload["split"])
    _utc_timestamp(f"{where}.created_at", payload["created_at"])
    _text(f"{where}.created_by", payload["created_by"])
    _text(f"{where}.host", payload["host"])
    legacy = payload["legacy_runs"]
    if not isinstance(legacy, list):
        raise ValueError(
            f"{where}.legacy_runs: expected a list, got {legacy!r}")
    seen = set()
    for index, run_id in enumerate(legacy):
        _text(f"{where}.legacy_runs[{index}]", run_id)
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise ValueError(
                f"{where}.legacy_runs[{index}]: expected to match "
                f"{RUN_ID_PATTERN.pattern!r}, got {run_id!r}")
        if run_id in seen:
            raise ValueError(
                f"{where}.legacy_runs[{index}]: duplicate run {run_id!r}")
        seen.add(run_id)
    return payload


# --- Reading -----------------------------------------------------------------

def read_experiment(path: Path | str) -> dict:
    """Read and validate one record file; every error names the file."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"{path}: cannot read: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: not UTF-8 text: {exc}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return validate_experiment_record(payload, path=path)


def _id_parts(experiment_id: str) -> tuple[str, int]:
    """(YYYYMMDD, N) for an id; the grammar is validated on read."""
    day = experiment_id[4:12]
    return day, int(experiment_id.rsplit("-", 1)[1])


def _sort_key(record: dict) -> tuple:
    """Date, then the numeric id suffix (so -10 follows -9), then the id."""
    day, number = _id_parts(record["experiment_id"])
    return (record["date"], day, number, record["experiment_id"])


def load_experiments(out_root: Path | str) -> list[dict]:
    """Every valid record under ``out_root``, sorted oldest first.

    A corrupt record raises instead of being skipped: this reader is used by
    writers, and allocating ids over a silently ignored file could reuse it.
    The dashboard has its own tolerant reader.
    """
    directory = registry_dir(out_root)
    if not directory.is_dir():
        return []
    records = [read_experiment(path)
               for path in sorted(directory.glob("*.json"))]
    return sorted(records, key=_sort_key)


def find_experiment(records: list[dict], experiment_id: str) -> dict | None:
    for record in records:
        if record["experiment_id"] == experiment_id:
            return record
    return None


def newest_experiment(records: list[dict], date: str,
                      split: str) -> dict | None:
    """The newest record for one (date, split), or None."""
    matches = [record for record in records
               if record["date"] == date and record["split"] == split]
    if not matches:
        return None
    return max(
        matches, key=lambda record: _id_parts(record["experiment_id"])[1])


# --- Allocation and creation -------------------------------------------------

def allocate_id(records: list[dict], day: str) -> str:
    """``exp-<day>-<k>`` with k the smallest free number for that date."""
    if not isinstance(day, str) or not _DAY_PATTERN.fullmatch(day):
        raise ValueError(f"day: expected YYYYMMDD, got {day!r}")
    used = {_id_parts(record["experiment_id"])[1]
            for record in records
            if _id_parts(record["experiment_id"])[0] == day}
    number = 1
    while number in used:
        number += 1
    return f"exp-{day}-{number}"


def next_label(records: list[dict], label: str | None = None) -> str:
    """The given label, or ``Experiment N`` with N = highest existing + 1."""
    if label is not None:
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"label: expected non-empty text, got {label!r}")
        label = label.strip()
        if len(label) > MAX_LABEL_LENGTH:
            raise ValueError(
                f"label: expected at most {MAX_LABEL_LENGTH} characters, "
                f"got {len(label)}")
        return label
    numbers = []
    for record in records:
        match = _LABEL_PATTERN.fullmatch(record.get("label", ""))
        if match:
            numbers.append(int(match.group(1)))
    return f"Experiment {max(numbers, default=0) + 1}"


def _iso_z(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _create_exclusive(path: Path, payload: dict) -> None:
    """Write one record with O_CREAT | O_EXCL, never replacing a file."""
    data = (json.dumps(payload, sort_keys=True, allow_nan=False)
            + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
    except BaseException:
        # A half-written record would be worse than none: remove it.
        try:
            path.unlink()
        except OSError:
            pass
        raise


def create_experiment(
        out_root: Path | str, *, date: str, split: str,
        label: str | None = None, experiment_id: str | None = None,
        created_by: str = LAUNCHER_CREATED_BY, host: str | None = None,
        legacy_runs=(), now: datetime | None = None) -> dict:
    """Create one record exclusively and return it.

    On ``FileExistsError`` the existing record is re-read: when it is for the
    same date and split it is returned (a concurrent launcher won the race);
    otherwise the next free id is tried, bounded.
    """
    _date("experiment.date", date)
    if not isinstance(split, str):
        raise ValueError(f"experiment.split: expected a string, got {split!r}")
    if not isinstance(created_by, str) or not created_by:
        raise ValueError(
            f"experiment.created_by: expected non-empty text, "
            f"got {created_by!r}")
    legacy = list(legacy_runs)
    directory = registry_dir(out_root)
    directory.mkdir(parents=True, exist_ok=True)
    moment = now if now is not None else datetime.now(timezone.utc)
    hostname = platform.node() if host is None else host
    day = date.replace("-", "")

    for _attempt in range(MAX_CREATE_ATTEMPTS):
        records = load_experiments(out_root)
        chosen_id = (experiment_id if experiment_id is not None
                     else allocate_id(records, day))
        payload = {
            "schema": EXPERIMENT_SCHEMA_VERSION,
            "experiment_id": chosen_id,
            "label": next_label(records, label),
            "date": date,
            "split": split,
            "created_at": _iso_z(moment),
            "created_by": created_by,
            "host": hostname,
            "legacy_runs": legacy,
        }
        validate_experiment_record(payload)
        path = directory / f"{chosen_id}.json"
        try:
            _create_exclusive(path, payload)
        except FileExistsError:
            existing = read_experiment(path)
            if existing["date"] == date and existing["split"] == split:
                return existing
            if experiment_id is not None:
                raise ValueError(
                    f"{path}: already exists for another date or split "
                    f"({existing['date']}, {existing['split']!r})") from None
            continue  # someone took this k: recompute
        return payload
    raise RuntimeError(
        f"{directory}: no free experiment id after {MAX_CREATE_ATTEMPTS} "
        "attempts")


def resolve_experiment(
        out_root: Path | str, *, date: str, split: str,
        experiment_id: str | None = None, label: str | None = None,
        new: bool = False, allow_split_mix: bool = False,
        created_by: str = LAUNCHER_CREATED_BY, host: str | None = None,
        now: datetime | None = None) -> dict:
    """Attach a run to an experiment, creating one when needed (design 4.4).

    Order: an explicit ``experiment_id`` must exist (a split mismatch is
    refused unless ``allow_split_mix``); an explicit label or ``new`` creates;
    otherwise the newest record for (date, split) is used, or one is created.
    """
    records = load_experiments(out_root)
    if experiment_id is not None:
        record = find_experiment(records, experiment_id)
        if record is None:
            raise ValueError(
                f"experiment {experiment_id!r} does not exist under "
                f"{registry_dir(out_root)}")
        if (record["split"] and split and record["split"] != split
                and not allow_split_mix):
            raise ValueError(
                f"experiment {experiment_id} is for split "
                f"{record['split']!r}, the run is {split!r}; pass "
                "--allow-split-mix to attach anyway")
        return record
    if label is not None or new:
        return create_experiment(
            out_root, date=date, split=split, label=label,
            created_by=created_by, host=host, now=now)
    record = newest_experiment(records, date, split)
    if record is not None:
        return record
    return create_experiment(
        out_root, date=date, split=split, created_by=created_by, host=host,
        now=now)


# --- Backfill ----------------------------------------------------------------

@dataclass(frozen=True)
class BackfillGroup:
    """One planned experiment: a (local date, split) batch of runs."""

    date: str
    split: str
    runs: tuple[dict, ...]
    experiment: dict

    @property
    def run_ids(self) -> tuple[str, ...]:
        return tuple(run["run_id"] for run in self.runs)


def _read_run_json(run_dir: Path) -> dict | None:
    """Tolerant run.json read: a missing or broken file is not a run."""
    try:
        payload = json.loads(
            (run_dir / "run.json").read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _local_date(moment: datetime, tz) -> str:
    """The owner's local date: system zone by default, ``tz`` in tests."""
    return (moment.astimezone(tz) if tz is not None
            else moment.astimezone()).date().isoformat()


def _unassigned_runs(out_root: Path | str, tz=None
                     ) -> tuple[list[dict], list[str]]:
    """Schema-1 runs no record names yet, plus the notes for skipped ones."""
    records = load_experiments(out_root)
    assigned = {run_id for record in records
                for run_id in record["legacy_runs"]}
    root = Path(out_root)
    runs: list[dict] = []
    notes: list[str] = []
    if not root.is_dir():
        return runs, notes
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        meta = _read_run_json(child)
        if meta is None:
            continue
        run_id = child.name
        if meta.get("experiment_id"):
            continue  # schema 2 already points at a record
        if run_id in assigned:
            continue
        moment = parse_ts(meta.get("started_at"))
        if moment is None:
            notes.append(f"{run_id}: no started_at; left unassigned")
            continue
        split = meta.get("split")
        arm = meta.get("arm")
        runs.append({
            "run_id": run_id,
            "arm": arm if isinstance(arm, str) else "",
            "split": split if isinstance(split, str) else "",
            "started_at": meta.get("started_at"),
            "date": _local_date(moment, tz),
        })
    return runs, notes


def plan_backfill(out_root: Path | str, tz=None
                  ) -> tuple[list[BackfillGroup], list[str]]:
    """Group unassigned runs by (local date, split) and simulate the records.

    Nothing is written; the returned groups carry the id and label the apply
    would use, so the dry run prints the exact outcome.
    """
    runs, notes = _unassigned_runs(out_root, tz)
    records = load_experiments(out_root)
    batches: dict[tuple[str, str], list[dict]] = {}
    for run in runs:
        batches.setdefault((run["date"], run["split"]), []).append(run)
    groups: list[BackfillGroup] = []
    for (day, split) in sorted(batches):
        members = tuple(sorted(
            batches[(day, split)],
            key=lambda run: (parse_ts(run["started_at"]), run["run_id"])))
        experiment_id = allocate_id(records, day.replace("-", ""))
        record = {
            "schema": EXPERIMENT_SCHEMA_VERSION,
            "experiment_id": experiment_id,
            "label": next_label(records),
            "date": day,
            "split": split,
            "created_at": "",
            "created_by": BACKFILL_CREATED_BY,
            "host": "",
            "legacy_runs": [run["run_id"] for run in members],
        }
        records.append(record)
        groups.append(BackfillGroup(
            date=day, split=split, runs=members, experiment=record))
    return groups, notes


def backfill(out_root: Path | str, *, write: bool = False,
             now: datetime | None = None, tz=None
             ) -> tuple[list[BackfillGroup], list[str]]:
    """Plan the backfill; with ``write`` create the records, one per group."""
    groups, notes = plan_backfill(out_root, tz)
    if not write:
        return groups, notes
    applied: list[BackfillGroup] = []
    for group in groups:
        record = create_experiment(
            out_root, date=group.date, split=group.split,
            legacy_runs=group.run_ids, created_by=BACKFILL_CREATED_BY,
            now=now)
        applied.append(replace(group, experiment=record))
    return applied, notes


def assign(out_root: Path | str, experiment_id: str, run_id: str,
           *, write: bool = True) -> dict:
    """Add one run to a record's ``legacy_runs`` (never touches run.json).

    A run may belong to one experiment only: assigning it to a second one is
    an error, and a schema-2 run that already points at a record is refused
    unless it is the same one (then it is a no-op).
    """
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(
            f"run_id: expected to match {RUN_ID_PATTERN.pattern!r}, "
            f"got {run_id!r}")
    records = load_experiments(out_root)
    target = find_experiment(records, experiment_id)
    if target is None:
        raise ValueError(
            f"experiment {experiment_id!r} does not exist under "
            f"{registry_dir(out_root)}")
    meta = _read_run_json(Path(out_root) / run_id)
    if meta is not None and meta.get("experiment_id"):
        current = meta["experiment_id"]
        if current == experiment_id:
            return target
        raise ValueError(
            f"run {run_id} already points at {current} in run.json")
    for record in records:
        if run_id in record["legacy_runs"]:
            if record["experiment_id"] == experiment_id:
                return record
            raise ValueError(
                f"run {run_id} is already assigned to "
                f"{record['experiment_id']}")
    updated = dict(target)
    updated["legacy_runs"] = [*target["legacy_runs"], run_id]
    validate_experiment_record(updated)
    if write:
        write_canonical_json(
            experiment_path(out_root, experiment_id), updated)
    return updated


def prune(out_root: Path | str, *, write: bool = False) -> list[str]:
    """Ids of records no run refers to (an empty experiment is harmless).

    Run this only while nothing is launching: a record is written before its
    run directory, so a prune during a launch could remove the new record.
    """
    records = load_experiments(out_root)
    used = {record["experiment_id"] for record in records
            if record["legacy_runs"]}
    root = Path(out_root)
    if root.is_dir():
        for child in root.iterdir():
            if not child.is_dir():
                continue
            meta = _read_run_json(child)
            if meta is not None and isinstance(meta.get("experiment_id"), str):
                used.add(meta["experiment_id"])
    empty = [record["experiment_id"] for record in records
             if record["experiment_id"] not in used]
    if write:
        for experiment_id in empty:
            experiment_path(out_root, experiment_id).unlink(missing_ok=True)
    return empty


# --- CLI ---------------------------------------------------------------------

def _version_labels(runs) -> dict[str, str]:
    """run_id -> ``A4 v2`` (or ``A4`` when the arm has one run)."""
    by_arm: dict[str, list[dict]] = {}
    for run in runs:
        by_arm.setdefault(run["arm"] or "?", []).append(run)
    labels: dict[str, str] = {}
    for arm, members in by_arm.items():
        for index, run in enumerate(members, 1):
            labels[run["run_id"]] = (
                f"{arm} v{index}" if len(members) > 1 else arm)
    return labels


def format_backfill(groups: list[BackfillGroup],
                    notes: list[str]) -> list[str]:
    """The dry-run table: experiment, local date, split, arms, runs."""
    total = sum(len(group.runs) for group in groups)
    lines = [f"{total} unassigned run(s) -> {len(groups)} experiment(s)"]
    for group in groups:
        record = group.experiment
        lines.append(
            f"{record['label']}  {record['experiment_id']}  "
            f"{group.date}  split {group.split or '(none)'}  "
            f"{len(group.runs)} run(s)")
        labels = _version_labels(group.runs)
        arms: dict[str, list[str]] = {}
        for run in group.runs:
            arms.setdefault(run["arm"] or "?", []).append(
                labels[run["run_id"]])
        lines.append("  arms: " + ", ".join(
            f"{arm} ({', '.join(versions)})"
            for arm, versions in arms.items()))
        for run in group.runs:
            lines.append(
                f"    {labels[run['run_id']]:<7} {run['run_id']}  "
                f"started {run['started_at']}  local {run['date']}")
    lines.extend(f"note: {note}" for note in notes)
    return lines


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="experiments.py", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    root_default = str(REPO_ROOT / "reports" / "experiments")
    run = commands.add_parser(
        "backfill", help="group unassigned runs into experiments")
    run.add_argument("--root", default=root_default)
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="print the plan, write nothing (the default)")
    mode.add_argument("--write", action="store_true",
                      help="create the planned registry records")

    one = commands.add_parser(
        "assign", help="add one run to an experiment's legacy_runs")
    one.add_argument("experiment_id")
    one.add_argument("run_id")
    one.add_argument("--root", default=root_default)

    empty = commands.add_parser(
        "prune", help="list (or remove) records no run refers to")
    empty.add_argument("--root", default=root_default)
    empty.add_argument("--write", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        if args.command == "backfill":
            groups, notes = backfill(args.root, write=args.write)
            for line in format_backfill(groups, notes):
                print(line)
            if not args.write:
                print("dry run: no file was written (pass --write to apply)")
            return 0
        if args.command == "assign":
            record = assign(args.root, args.experiment_id, args.run_id)
            print(f"{record['experiment_id']}: "
                  f"{len(record['legacy_runs'])} legacy run(s)")
            return 0
        ids = prune(args.root, write=args.write)
        for experiment_id in ids:
            print(f"{experiment_id}{'' if args.write else '  (would remove)'}")
        if not ids:
            print("every record has a run")
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"experiments: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

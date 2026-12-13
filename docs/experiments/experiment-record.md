# Experiment record - identity for a dated batch of runs

Status: implemented by slice S1 of
`docs/superpowers/specs/2026-12-13-dashboard-experiment-ux-design.md`
(section 4). Owners:

| Piece | File |
|---|---|
| Record read/write, id and label allocation, backfill, assign, prune | `scripts/annotation/experiment/experiments.py` |
| `run.json` schema 2 and the experiment-id grammar | `scripts/annotation/experiment/record.py` |
| Launcher flags and attachment | `scripts/annotation/run_arm.py` |
| Dashboard reader (`ExperimentRecord`, `list_experiments`) | `dashboard/experiment_store.py` |

## Why

A run directory names its arm and split, but nothing says which dated batch a
run belongs to. Grouping by `arm + split` made every A4 run one "experiment"
forever, and two runs of the same arm were indistinguishable. The experiment
is now an explicit record the launcher writes, so the dashboard groups by
what the launcher decided, not by a heuristic.

## Where

```
reports/experiments/                 the run root
├── _registry/
│   ├── exp-20261210-1.json          one file per experiment
│   ├── exp-20261211-1.json
│   └── exp-20261212-1.json
├── 20261210T084330Z__A1__pilot__ae7802/   run directories (unchanged)
└── ...
```

`_registry` is invisible to the existing readers: `experiment_store.list_runs`
skips directories without a `run.json`, and `decide.py` globs
`*/results.json`. One file per experiment means no shared mutable file and no
cross-experiment lock.

## Record schema

`schema: 1`, exactly these fields, no others:

```json
{
  "schema": 1,
  "experiment_id": "exp-20261213-1",
  "label": "Experiment 1",
  "date": "2026-12-13",
  "split": "pilot",
  "created_at": "2026-12-13T08:42:11Z",
  "created_by": "scripts/annotation/run_arm.py",
  "host": "Hasan",
  "legacy_runs": []
}
```

| Field | Type | Rule |
|---|---|---|
| `schema` | int | exactly `1` |
| `experiment_id` | str | `^exp-[0-9]{8}-[0-9]{1,3}$`, equal to the filename stem |
| `label` | str | 1..80 characters; what the UI shows (`Experiment 1`) |
| `date` | str | `YYYY-MM-DD`, the local date the owner reads |
| `split` | str | may be `""`; a run of another split is refused on attach unless overridden |
| `created_at` | str | ISO-8601 UTC timestamp with a timezone |
| `created_by` | str | the writer (`scripts/annotation/run_arm.py`, the backfill, ...) |
| `host` | str | `platform.node()` at creation |
| `legacy_runs` | list[str] | schema-1 run ids assigned by the backfill; empty for a new experiment |

The record is identity only: nothing about a run (arm, frames, status) is
copied into it. The runs are the content.

## Id and label allocation

- `label` = `Experiment N` with N = highest existing N + 1, unless a label is
  given. Labels are not required to be unique when given explicitly.
- `experiment_id` = `exp-<YYYYMMDD of date>-<k>` with k the smallest free
  number for that date. Sorting uses the numeric suffix, so `-10` follows
  `-9`.
- Creation is exclusive: `os.open(path, O_CREAT | O_EXCL | O_WRONLY)`. A
  launcher that loses the race re-reads the winner's record and uses it when
  it has the same date and split; otherwise it retries the next k (bounded at
  100 attempts). A record is never overwritten.

## `run.json` schema 2

Schema 2 is schema 1 plus one required field:

```json
{"schema": 2, "run_id": "...", "experiment_id": "exp-20261213-1", "arm": "A1", "...": "..."}
```

- `schema == 1`: exactly the original 11 fields. Legacy runs stay valid and
  are **never rewritten** - `run.json` is immutable and hashed by
  `results.json`.
- `schema == 2`: the same 11 fields plus `experiment_id`, matching the id
  grammar.
- Any other schema is refused.

Readers use the field tolerantly: a schema-1 run simply has no pointer
(`dashboard.experiment_store.RunInfo.experiment_id` is `None`). Legacy
membership lives in the record's `legacy_runs` instead.

## Launcher (`scripts/annotation/run_arm.py`)

```
--experiment <id>        attach to an existing experiment
--experiment-label TEXT  create an experiment with this label
--new-experiment         create an experiment with the next automatic label
--date YYYY-MM-DD        override the local date (cannot be combined with --experiment)
--allow-split-mix       attach even when the experiment's split differs
```

Resolution order for a real run (a dry run writes nothing):

1. `--experiment`: the record must exist. A split mismatch is refused unless
   `--allow-split-mix` is given.
2. `--experiment-label` / `--new-experiment`: create a record (the three
   flags are mutually exclusive).
3. None: attach to the newest record whose `date` is the run's local date
   (the dashboard host's zone, the same conversion as
   `experiment_view.time_label`) and whose `split` matches the run; create
   one when none matches.

The record is written before `RunStore.create`, so `run.json` carries its id.
If the run then fails to start, an empty experiment remains - harmless and
visible (0 runs); `prune` can remove it.

## Backfill of existing runs

```
python scripts/annotation/experiment/experiments.py backfill --dry-run   # the default
python scripts/annotation/experiment/experiments.py backfill --write
python scripts/annotation/experiment/experiments.py assign <experiment_id> <run_id>
python scripts/annotation/experiment/experiments.py prune [--write]
```

Rules:

- Each unassigned schema-1 run is grouped by (local date of `started_at`,
  `split`). A run without `started_at` is left unassigned with a note.
- Groups are created in ascending date order, so `Experiment 1` is the oldest
  batch. Existing records keep their numbers; the backfill continues after
  the highest one.
- `run.json` is never rewritten. Membership is written as `legacy_runs`.
- Idempotent: a run already named by `run.json.experiment_id` or by any
  `legacy_runs` list is skipped, so a second run writes nothing.
- The dry run prints the exact table and writes no file.

Applied to this checkout (11 pilot runs, local UTC+6):

| Experiment | Id | Date (local) | Split | Runs |
|---|---|---|---|---|
| Experiment 1 | `exp-20261210-1` | 2026-12-10 | pilot | 3 - A1 v1, A1 v2, A3 |
| Experiment 2 | `exp-20261211-1` | 2026-12-11 | pilot | 7 - A3, A4 v1-v3, A2, A5 v1-v2 |
| Experiment 3 | `exp-20261212-1` | 2026-12-12 | pilot | 1 - A4 |

The A4 run at `20261211T183722Z` belongs to 12 Dec locally, not 11 Dec:
grouping by the UTC date would put it in the wrong experiment, which is why
the local date is the rule. Sealed runs present in the checkout form their own
(date, split) experiment after these three.

`assign` adds one run to one record and refuses a run already claimed by
another record (or by a schema-2 `run.json`). `prune` lists records no run
refers to; only run it while nothing is launching, because a record is written
before its run directory.

## Dashboard reading

`dashboard.experiment_store`:

- `RunInfo.experiment_id` - `run.json.experiment_id` when present, else
  `None`. Reading never writes.
- `ExperimentRecord` - one validated registry record (`legacy_runs` is a
  tuple, `problem` carries a non-fatal note).
- `read_experiment_registry(out_root)` -> `(records, problems)`: tolerant. A
  bad file is skipped with a note; a legacy run id claimed by two records
  stays with the lexicographically first experiment id, and the later record
  carries a `problem` note with the duplicate dropped.
- `list_experiments(out_root)` -> the records, oldest first by
  (date, numeric id suffix).

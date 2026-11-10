# 01 — Class-agnostic pipeline (prefactor)

**What to build:** every pipeline script (preflight, design-set, staging, dry run,
runner, scorer, sealed variants) takes the class, dataset, and output location from
config/CLI instead of hardcoded telehandler values — so the mixer run uses the exact
same code path Phase 0 used, with zero math changes.

**Blocked by:** None — can start immediately (global gate OPEN: plan approved
2026-11-10, FR ceiling ≤ 10%).

**Status:** resolved

- [x] TDD: write failing tests first for class parameterization (config-driven class
      name, output base, decision-bar path, expected counts), then make them pass.
- [x] Grep gate: no hardcoded `telehandler` string remains in script *logic*
      (docstrings/history notes allowed). Paste the grep output proving it.
- [x] **Byte-identical regression:** re-score the committed Phase 0 raw logs
      read-only with the refactored code; sha256 of regenerated `scores.json` and
      `sealed_scores.json` must equal the committed files. Paste both hash pairs.
      Any difference = ticket FAILS, no exceptions.
- [x] All existing tests pass (`python -m pytest tests/ -q`, 43 at last count) plus
      the new ones. Paste the summary line.
- [x] `datasets_root` resolution still works for both classes (smoke output pasted).
- [x] No sends, no server started, nothing written inside any dataset folder.
- [x] One commit, message starts `01:` (the commit that carries this file).

## Evidence

### TDD red state (tests written before `scripts/pipeline.py` existed)

```
$ python -m pytest tests/test_pipeline_params.py -q
ModuleNotFoundError: No module named 'pipeline'
1 error in 0.26s
```

New tests live in `tests/test_pipeline_params.py` (resolver for both classes,
datasets_root smoke, decision-bar paths, output base per experiment, expected-count
pins, unknown-class rejection, target-class `uncertain_cause`, `--class` in `--help`
for all 11 scripts, and the byte-identity regression as a test).

### Grep gate

```
$ grep -rni telehandler scripts/
scripts/crop_stats.py:9:    is a "bad" crop a *different machine* that could be mistaken for a telehandler,
scripts/crop_stats.py:12:Contrast answers it. A confirmed telehandler crop contains a machine edge, so it has
scripts/dry_run.py:2:"""Phase 0 telehandler dry run: 20 crops x 2 arms through Qwen3-VL at :9013.
scripts/run_phase0.py:2:"""Phase 0 telehandler ticket 07: discovery pass, then measurement, working set only.
scripts/stage_held_back.py:4:Phase 0 history: this ran as ticket 09 for the telehandler's 274 held-back
Binary file scripts/__pycache__/crop_stats.cpython-314.pyc matches
Binary file scripts/__pycache__/dry_run.cpython-314.pyc matches
Binary file scripts/__pycache__/run_phase0.cpython-314.pyc matches
Binary file scripts/__pycache__/score_sealed.cpython-314.pyc matches
Binary file scripts/__pycache__/stage_held_back.cpython-314.pyc matches
```

All five source hits are docstrings/history notes (allowed); the `.pyc` hits are
gitignored bytecode caches of those same docstrings. Zero hits in script logic.

### Byte-identical regression (raw logs copied to a temp dir, read-only; temp deleted after)

```
scores.json:
  regenerated: d10cd714ccb72e4eca401331adeb76650f96ebeeed8c8d80148ac6ae36aa0517
  committed  : d10cd714ccb72e4eca401331adeb76650f96ebeeed8c8d80148ac6ae36aa0517
  MATCH: True
sealed_scores.json:
  regenerated: 88aff786e05b9027611dc55142c45c106f331b4c9aefb739b279a15c67d92275
  committed  : 88aff786e05b9027611dc55142c45c106f331b4c9aefb739b279a15c67d92275
  MATCH: True
```

Re-scored with `score_phase0.py --class telehandler --experiment phase0 --date
2026-11-08 --no-inspect` and `score_sealed.py ... --scored-at
2026-11-08T17:07:37+00:00`. The timestamp overrides exist only to reproduce the
committed bytes in the regression; normal runs keep current timestamps. The same
check also runs as `test_rescore_phase0_is_byte_identical` in the suite.

### Test suite

```
$ python -m pytest tests/ -q
..............................................................           [100%]
62 passed in 7.07s
```

43 existing + 19 new, zero failures, zero skips.

### datasets_root smoke (both classes)

```
telehandler: datasets_root resolves -> G:\Project\Insite\Auto_annotate\Datasets\telehandler_all_all_20261107_122637 (exists=True)
concrete_mixer_truck: datasets_root resolves -> G:\Project\Insite\Auto_annotate\Datasets\concrete_mixer_truck_all_all_20261103_172908 (exists=True)
```

### Hygiene

No sends, no server started (no runner or server script was executed at all).
The regression wrote only into a system temp directory, which was deleted;
nothing was written inside any dataset folder. Phase 0 raw logs were read only.

## Implementation notes (for later tickets)

- New seam: `scripts/pipeline.py` — `PipelineContext` resolved from
  `--class/--experiment/--config/--out-dir`; every pipeline script takes
  `pipeline.add_class_args(parser)`. Output base defaults to
  `reports/<experiment>/<class>/`; telehandler Phase 0 keeps
  `--experiment phase0`.
- `configs/classes.yaml`: telehandler pins (expected counts, example/design
  counts, decision-bar date, owner decisions, carry-forward rationale,
  basename-grouping note) moved into config so regenerated Phase 0 artifacts
  stay byte-identical. Mixer has **no** `expected_counts` — its pool is measured
  in preflight, never assumed (plan §2).
- Counts in scorers/runner derive from run metadata (`working_boxes`,
  `arms_requested`, `sealed_boxes`, `held_back_boxes_never_read`) and split.json;
  literals 1097/823/274/823-rows are gone from logic.
- `uncertain_cause(checklist, seen_class, target_class)` now takes the target
  class; config-key underscores normalize to spaces so `concrete_mixer_truck`
  matches the model's "concrete mixer truck" self-report. Telehandler output is
  unchanged (regression proves it).
- Scoring fail-closed until a class config carries `carry_forward` (mixer gets
  it in ticket 11). Sealed scorer keeps the Phase 0 arm-B shape; tickets 11/14
  own arm-selection adaptation. Ticket-provenance strings kept as history.
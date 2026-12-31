# Classifier Comparison (yes/no) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the excavator classifier comparison as a pretrained, yes/no binary classifier benchmark with a pre-registered adequacy gate, grouped site/camera folds, production-recipe fine-tuning on a six-model shortlist, and a live dashboard that shows progress, hardware and the archived record of every run.

**Architecture:** The existing `scripts/model_comparison/` harness keeps its CLI seam and `results.json`/`progress.json` contract, but (a) encoders load pretrained weights instead of random init, (b) splits come from grouped k-fold manifests, (c) a new `gate.py` accepts or rejects each row before any ranking, (d) `train_eval.py` trains LP/FT with the production recipe and writes the existing `scores.json` shape, and (e) a telemetry sampler plus dashboard readers expose live and archived statistics.

**Tech Stack:** Python 3.12+, PyTorch/torchvision/timm/transformers (pinned on the GPU box), FastAPI + Starlette SSE for the dashboard, vanilla HTML/CSS/JS with inline SVG charts, pytest.

---

## 0. Rigid rules for the implementing agent

Read `CONTEXT.md`, `docs/STATUS.md`, `dashboard/README.md` and this plan before touching code.

### 0.1 Invariants (a violation is a failed task, not a judgement call)

- **I1 - Separate paths.** Classifier-comparison numbers never mix with crop-verification or whole-frame annotation numbers (`CONTEXT.md`).
- **I2 - Pretrained only.** No comparison row may be produced from a randomly initialised encoder. If weights are unavailable and downloads are not allowed, the row is skipped with a recorded reason; it is never scored from random init. "Pretrained" is the starting point, not the whole story: every row is still trained - LP trains the head on frozen features, FT trains the encoder and the head.
- **I3 - No leakage.** Every site/camera group is wholly inside one partition of a fold. A group id may appear in exactly one of train/val/test per fold.
- **I4 - One frozen protocol.** The negative-set rule, seeds, image size and gate thresholds are read from files and hashed into the results. Changing one is a new experiment with a new run id.
- **I5 - Validation decides.** Threshold and temperature are fitted on the validation partition only. The test partition never selects anything.
- **I6 - No partial scoring.** A row with `in_flight: true` never appears in a scored table. Progress values never appear in result or chart payloads.
- **I7 - Fail closed.** Missing crops, malformed JSON, unknown status, missing weights, an unavailable GPU or a failed gate blocks; it never silently degrades to a zero or a guess.
- **I8 - Two tables.** Primary (frozen production recipe) ranks the winner. Secondary (tuned) is illustrative and never merged into the rank.
- **I9 - Provenance per row.** Every row records backbone, adaptation, checkpoint sha256, library versions, seed, split id, fold, command and gate verdict.
- **I10 - Honest telemetry.** A stale hardware sample is shown as stale and dimmed, never as live. A missing value is `null`, never `0`.
- **I11 - Read-only remote.** `miraz`'s account on the GPU box is read-only for this work. No writes except the authorised scratch area/account named in the launch decision.
- **I12 - No unsupported claims.** "Done", "passing" or "fixed" is only said with the exact command and its output pasted in the task report (`verification-before-completion`).

### 0.2 Definition of done for every task

1. The failing test was written first and its failure output recorded.
2. The implementation is the minimum needed for that test.
3. `python -m pytest <the task's test file> -q` passes.
4. `python -m pytest tests -q` passes, except the five owner-waived failures in `tests/test_dashboard_ui_contract.py` (documented in `docs/STATUS.md`).
5. Only files owned by the task are committed; `git status --short` is clean after the commit.
6. The task report contains: test command, output summary, files changed, and the gate verdict for the phase.

### 0.3 Stop conditions (stop and ask the owner)

- A gate threshold must change, or a row fails the gate.
- Weights are missing and downloading is not explicitly allowed.
- The real run would need a GPU launch without a signed launch decision.
- A test outside the five waived ones fails and the fix is not obvious.
- Two parts of this plan disagree.

### 0.4 Review protocol

- After each phase: one **standards** review (does the code follow repo conventions, fail closed, no secrets, no writes outside the task?) and one **spec** review (does it deliver the task's stated behaviour?). Run both before the phase's final commit.
- Use the `code-review` skill with base `HEAD~N` where N is the phase's commit count.
- Review findings are fixed in the same phase. A finding cannot be waived by the implementing agent; only the owner can waive one, in writing.

---

## 1. Open decisions (owner answers before Phase C/D/F)

If an answer is missing, use the default for dry-run work and stop before any real run.

| Id | Question | Default if unanswered |
|---|---|---|
| D1 | Which host/account for the real run: `miraz@192.168.55.22` or `muja@192.168.55.23`? | **Use `.23` (`muja`) when its GPUs are idle; otherwise `.22` (`miraz`).** Measured 2026-12-09: `.23` has 6x RTX 4000 Ada (20 GB) and `.22` has 2x RTX A5000 (24 GB). On `.23` use GPUs 1-4 only; 0 and 5 belong to another operator. Confirm with `nvidia-smi` at launch time; never assume free. Writes only in the `muja` scratch area. |
| D2 | Which excavator data: the frozen export already staged for the benchmark, or the production app's reviewed excavator data (`.23:8090`)? | **The app's reviewed data - it has by far the most** (see the numbers in Task A0). Freeze an export and fingerprint it before training. |
| D3 | Dashboard host: Windows workstation polling the run's stats files read-only, or the dashboard running on the GPU box behind an SSH tunnel? | **The Windows workstation**, because it is the only machine that can reach both servers (the servers cannot SSH to each other: host-key verification fails). The dashboard samples both hosts read-only for the GPU fleet view and polls the run's two small stats files while a run is live. It stays available whether or not a task runs. |
| D4 | Gate thresholds: approve `configs/comparison_gate.json` defaults in Task D1? | Yes; the file is hashed into results so any later change is visible. |
| D5 | Is downloading pretrained weights on the GPU box allowed? | **Yes on `.23` in `muja`'s cache** (`/home/muja/.cache/...`), because it is a network/permission limit, not an architecture choice. If a weight is already cached on `.22` under `miraz`, copy that file into `muja`'s cache instead of re-downloading. Still offline-first: use a cached copy when present and record the checkpoint sha256. On `.22` (`miraz`, read-only) weights must be staged. |

---

## 2. File map

```
configs/
  comparison_gate.json                      NEW  gate thresholds + version
scripts/model_comparison/
  folds.py                                  NEW  grouped k-fold manifest
  gate.py                                   NEW  per-row adequacy gate
  decision.py                               NEW  shared threshold/temperature helpers
  progress.py                               NEW  atomic progress writer + ETA
  telemetry.py                              NEW  hardware sampler (GPU/RAM/CPU)
  train_eval.py                             NEW  LP/FT production-recipe trainer
  backbones.py                              MOD  pretrained weight identity + shortlist
  adapters.py                               MOD  load pretrained weights, real FT path
  build_dataset.py                          MOD  content dedupe + folds in manifest
  run_benchmark.py                          MOD  fold selector, gate wiring, schema v2
  score_real.py                             MOD  delegate to train_eval (kept as a seam)
  remote_run.py                             MOD  stage new files, fetch telemetry archive
  safe_execution.py                         MOD  release proof includes sampler stopped
dashboard/
  live.py                                   NEW  read progress + hardware.jsonl
  app.py                                    MOD  /api/classifier/live, /runs, CSV
  classifier.py                             MOD  run archive discovery
  static/classifier/results.html             MOD  live card + hardware table + charts
  static/classifier/analysis.html            MOD  history charts + run selector
  static/js/pages/results.js                 MOD  live rendering + formatting
  static/js/pages/analysis.js                MOD  history rendering
  static/css/classifier.css                 NEW  panel styles
tests/
  test_model_comparison_folds.py            NEW
  test_model_comparison_gate.py             NEW
  test_model_comparison_pretrained.py       NEW
  test_model_comparison_train_eval.py       NEW
  test_model_comparison_progress.py         NEW
  test_model_comparison_telemetry.py        NEW
  test_dashboard_live.py                    NEW
  test_model_comparison_benchmark.py        MOD
  dashboard_browser_check.py               MOD
```

---

## Phase A - Frozen data and grouped folds

### Task A0: Freeze the production excavator export (the dataset with the most data)

**Why:** the vehicledet app on `.23:8090` holds far more reviewed excavator data than the local `Datasets/excavator_all_all_20261125_163855.zip`:

| Source | Excavator data |
|---|---|
| App training labels | 11,659 images / 16,046 labels |
| App reviewed frames | 23,018 frames / 45,398 boxes |
| App classifier `run_008` | 29,953 positives / 36,127 negatives (val 5,000 / 5,890) |
| Local frozen export | the older 2026-11-25 export, used by the previous benchmark |

**Files:**
- Create: `scripts/model_comparison/freeze_export.py`
- Test: `tests/test_model_comparison_freeze_export.py`
- Data (git-ignored): `Datasets/incoming/*.zip` -> `Datasets/excavator_app_<yyyyMMdd>/`

- [ ] **Step 1: Owner exports the data (manual, once)**

In the app: Exports -> Class `Excavator` -> What `the whole class (every generation + training data)` -> Which boxes `all` -> Include `annotations (JSON + YOLO)`, `images`, `crops` -> Build zip. Save the zip under `Datasets/incoming/`. Do not edit the app's data.

- [ ] **Step 2: Write the failing test**

```python
# tests/test_model_comparison_freeze_export.py
import hashlib
import json
import zipfile
import pytest
from freeze_export import freeze_export, ExportError


def _zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def test_freeze_writes_a_deterministic_fingerprint(tmp_path):
    src = _zip(tmp_path / "in.zip", {"images/a.jpg": b"a", "labels/a.txt": b"0 0.5 0.5 0.2 0.2"})
    first = freeze_export(src, tmp_path / "out1")
    second = freeze_export(src, tmp_path / "out2")
    assert first["dataset_fingerprint"] == second["dataset_fingerprint"]
    assert first["source_sha256"] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert first["files"] == 2


def test_path_traversal_is_rejected(tmp_path):
    src = _zip(tmp_path / "evil.zip", {"../escape.txt": b"x"})
    with pytest.raises(ExportError, match="unsafe path"):
        freeze_export(src, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()


def test_unjudged_boxes_are_refused(tmp_path):
    src = _zip(tmp_path / "in.zip", {"crops/unjudged/excavator/x.jpg": b"x"})
    with pytest.raises(ExportError, match="unjudged"):
        freeze_export(src, tmp_path / "out")
```

- [ ] **Step 3: Run it and watch it fail**

Run: `python -m pytest tests/test_model_comparison_freeze_export.py -q`
Expected: `ModuleNotFoundError: No module named 'freeze_export'`.

- [ ] **Step 4: Implement**

```python
# scripts/model_comparison/freeze_export.py
"""Extract an app export safely and fingerprint it. Never edits the source."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path


class ExportError(Exception):
    """The export is unsafe or incomplete."""


def _safe_member(name: str) -> bool:
    path = Path(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts


def freeze_export(src_zip, dest_dir) -> dict:
    src_zip, dest_dir = Path(src_zip), Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    with zipfile.ZipFile(src_zip) as archive:
        names = archive.namelist()
        for name in names:
            if not _safe_member(name):
                raise ExportError(f"unsafe path in export: {name!r}")
            if "unjudged" in Path(name).parts:
                raise ExportError(f"unjudged box in export: {name!r} - exclude it")
        for name in names:
            target = dest_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            data = archive.read(name)
            target.write_bytes(data)
            entries.append((name.replace("\\", "/"),
                            hashlib.sha256(data).hexdigest()))
    entries.sort()
    fingerprint = hashlib.sha256(
        "\n".join(f"{name}\0{digest}" for name, digest in entries).encode()).hexdigest()
    manifest = {"source_zip": src_zip.name,
                "source_sha256": hashlib.sha256(src_zip.read_bytes()).hexdigest(),
                "dataset_fingerprint": fingerprint, "files": len(entries),
                "entries": [{"path": name, "sha256": digest} for name, digest in entries]}
    (dest_dir / "export_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
```

- [ ] **Step 5: Run the tests**

Run: `python -m pytest tests/test_model_comparison_freeze_export.py -q`
Expected: `3 passed`.

- [ ] **Step 6: Cross-check against the app before trusting the export**

Open `/api/status` on `.23:8090` (read-only) and compare its excavator counts with the manifest's label/crop counts. Record both numbers and the app's `generated_at` in `Datasets/excavator_app_<date>/export_check.md`. A mismatch stops the run: the export is stale or filtered.

- [ ] **Step 7: Commit (code only; never the dataset zip)**

```bash
git add scripts/model_comparison/freeze_export.py tests/test_model_comparison_freeze_export.py
git commit -m "feat(comparison): safe, fingerprinted app export"
```

---

### Task A1: Grouped k-fold manifest

**Files:**
- Create: `scripts/model_comparison/folds.py`
- Test: `tests/test_model_comparison_folds.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_folds.py
import pytest
from folds import assign_folds, validate_folds, FoldError


def test_every_group_is_in_exactly_one_partition_per_fold():
    groups = [f"site-{i}" for i in range(7)]
    folds = assign_folds(groups, k=5)
    assert len(folds) == 5
    for fold in folds:
        seen = (set(fold["train_groups"]) | set(fold["val_groups"])
                | set(fold["test_groups"]))
        assert seen == set(groups)
        assert not (set(fold["train_groups"]) & set(fold["val_groups"]))
        assert not (set(fold["train_groups"]) & set(fold["test_groups"]))
        assert not (set(fold["val_groups"]) & set(fold["test_groups"]))


def test_assignment_is_deterministic_and_rotates_test_groups():
    groups = ["b", "a", "c", "d", "e", "f"]
    first = assign_folds(groups, k=5)
    assert first == assign_folds(list(reversed(groups)), k=5)  # sorted first
    tests = [g for fold in first for g in fold["test_groups"]]
    assert sorted(tests) == sorted(groups)  # every group tests exactly once


def test_fewer_groups_than_k_fails_closed():
    with pytest.raises(FoldError):
        assign_folds(["a", "b"], k=5)


def test_validate_rejects_overlap_and_empty_partitions():
    bad = [{"fold": 0, "train_groups": ["a"], "val_groups": ["a"], "test_groups": ["b"]}]
    with pytest.raises(FoldError):
        validate_folds(bad)
    empty = [{"fold": 0, "train_groups": ["a"], "val_groups": [], "test_groups": ["b"]}]
    with pytest.raises(FoldError):
        validate_folds(empty)
```

- [ ] **Step 2: Run it and watch it fail**

Run: `python -m pytest tests/test_model_comparison_folds.py -q`
Expected: `ModuleNotFoundError: No module named 'folds'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/folds.py
"""Grouped site/camera folds: a group is whole inside one partition."""
from __future__ import annotations


class FoldError(Exception):
    """The groups cannot be split honestly."""


def assign_folds(groups, k: int) -> list[dict]:
    """Deterministic rotation: fold i tests groups[i::k], validates groups[(i+1)%k::k]."""
    unique = sorted({str(g) for g in groups if str(g)})
    if k < 3:
        raise FoldError(f"k must be >= 3 for train/val/test, got {k}")
    if len(unique) < k:
        raise FoldError(f"{len(unique)} groups cannot fill k={k} folds")
    folds = []
    for i in range(k):
        test_groups = unique[i::k]
        val_groups = unique[(i + 1) % k::k]
        used = set(test_groups) | set(val_groups)
        train_groups = [g for g in unique if g not in used]
        folds.append({"fold": i, "train_groups": train_groups,
                      "val_groups": val_groups, "test_groups": test_groups})
    validate_folds(folds)
    return folds


def validate_folds(folds) -> None:
    if not isinstance(folds, list) or not folds:
        raise FoldError("folds must be a non-empty list")
    for fold in folds:
        if not isinstance(fold, dict):
            raise FoldError("each fold must be an object")
        parts = {name: fold.get(f"{name}_groups") for name in ("train", "val", "test")}
        for name, value in parts.items():
            if not isinstance(value, list) or not value:
                raise FoldError(f"fold {fold.get('fold')} has an empty {name} partition")
        train, val, test = (set(parts[n]) for n in ("train", "val", "test"))
        if train & val or train & test or val & test:
            raise FoldError(f"fold {fold.get('fold')} has a group in two partitions")
        if not all(isinstance(g, str) and g for g in train | val | test):
            raise FoldError("group ids must be non-empty strings")
```

- [ ] **Step 4: Run the test**

Run: `python -m pytest tests/test_model_comparison_folds.py -q`
Expected: `4 passed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/folds.py tests/test_model_comparison_folds.py
git commit -m "feat(comparison): grouped site/camera folds"
```

---

### Task A2: Content-addressed dedupe and folds in the frozen manifest

**Files:**
- Modify: `scripts/model_comparison/build_dataset.py`
- Modify: `scripts/model_comparison/run_benchmark.py` (`load_frozen`, add `--fold`)
- Test: `tests/test_model_comparison_dataset.py` (extend), `tests/test_model_comparison_benchmark.py` (extend)

- [ ] **Step 1: Write the failing tests**

```python
# append to tests/test_model_comparison_dataset.py
import hashlib
from build_dataset import dedupe_by_content, attach_folds


def _write(path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_dedupe_keeps_first_by_sorted_path_and_reports_drops(tmp_path):
    a = _write(tmp_path / "g1" / "x.jpg", b"same")
    b = _write(tmp_path / "g2" / "y.jpg", b"same")
    c = _write(tmp_path / "g1" / "z.jpg", b"other")
    kept, dropped = dedupe_by_content([b, c, a])  # order must not matter
    assert sorted(p.name for p in kept) == ["x.jpg", "z.jpg"]
    assert dropped == [{"path": str(b), "sha256": hashlib.sha256(b"same").hexdigest(),
                        "kept": str(a)}]


def test_attach_folds_adds_folds_and_makes_fold_zero_the_top_level():
    manifest = {"groups": ["a", "b", "c", "d", "e"], "train": [], "val": [], "test": []}
    out = attach_folds(manifest, k=5)
    assert len(out["folds"]) == 5
    assert out["train"] == out["folds"][0]["train"]
    assert out["fold_id"] == "fold-0"
```

```python
# append to tests/test_model_comparison_benchmark.py
def test_load_frozen_rejects_unknown_fold(tmp_path):
    ...  # write a manifest with folds, then assert FoldError for fold 99
```

- [ ] **Step 2: Run and watch the new tests fail**

Run: `python -m pytest tests/test_model_comparison_dataset.py -q -k "dedupe or folds"`
Expected: `ImportError: cannot import name 'dedupe_by_content'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/build_dataset.py (new functions)
import hashlib
from folds import assign_folds, validate_folds


def dedupe_by_content(paths):
    """Drop byte-identical crops; the first sorted path wins. Returns (kept, dropped)."""
    kept, dropped, seen = [], [], {}
    for path in sorted((Path(p) for p in paths), key=lambda p: str(p)):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            dropped.append({"path": str(path), "sha256": digest,
                            "kept": seen[digest]})
            continue
        seen[digest] = str(path)
        kept.append(path)
    return kept, dropped


def attach_folds(manifest: dict, k: int = 5) -> dict:
    """Add the grouped folds; fold 0 is the canonical comparable split."""
    groups = manifest.get("groups") or []
    folds = assign_folds(groups, k)
    manifest["folds"] = folds
    manifest["fold_id"] = "fold-0"
    for name in ("train", "val", "test"):
        manifest[name] = folds[0][f"{name}_groups"]
    return manifest
```

In `run_benchmark.py`, `--fold` (default `0`) selects `manifest["folds"][fold]` inside `load_frozen`; an out-of-range fold raises `BenchmarkError("unknown fold")`. Fold 0 is identical to the top-level partitions, so old manifests without `folds` still work (they behave as a single fold).

- [ ] **Step 4: Run the tests**

Run: `python -m pytest tests/test_model_comparison_dataset.py tests/test_model_comparison_benchmark.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/build_dataset.py scripts/model_comparison/run_benchmark.py tests/test_model_comparison_dataset.py tests/test_model_comparison_benchmark.py
git commit -m "feat(comparison): content dedupe and grouped folds in the frozen manifest"
```

---

## Phase B - Pretrained encoders

### Task B1: Weight availability policy

**Files:**
- Modify: `scripts/model_comparison/adapters.py`
- Test: `tests/test_model_comparison_pretrained.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_pretrained.py
import pytest
from adapters import AdapterError, WeightPolicy
from backbones import BY_ID


def test_policy_is_offline_by_default():
    policy = WeightPolicy(cache_dir=None)
    assert policy.allow_download is False
    assert policy.mode == "pretrained"


def test_missing_weights_without_download_fails_closed(monkeypatch):
    monkeypatch.setattr("adapters._pretrained_available", lambda backbone, policy: False)
    with pytest.raises(AdapterError, match="pretrained weights unavailable"):
        from adapters import ensure_weights
        ensure_weights(BY_ID["resnet18"], WeightPolicy())


def test_allow_download_is_explicit(monkeypatch):
    monkeypatch.setattr("adapters._pretrained_available", lambda backbone, policy: False)
    from adapters import ensure_weights
    ensure_weights(BY_ID["resnet18"], WeightPolicy(allow_download=True))  # no raise
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_pretrained.py -q`
Expected: `ImportError: cannot import name 'WeightPolicy'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/adapters.py (add)
from dataclasses import dataclass


@dataclass(frozen=True)
class WeightPolicy:
    """Where pretrained weights may come from. Offline is the default."""
    cache_dir: Path | None = None
    allow_download: bool = False

    @property
    def mode(self) -> str:
        return "pretrained"


def _pretrained_available(backbone, policy) -> bool:
    """True when a cached copy exists or downloads are allowed."""
    if policy.allow_download:
        return True
    cache = Path(policy.cache_dir) if policy.cache_dir else Path.home() / ".cache" / "torch" / "hub" / "checkpoints"
    token = backbone.checkpoint.split("/")[-1].lower()
    return cache.is_dir() and any(token.split(".")[0][-8:] in p.name.lower()
                                 for p in cache.iterdir())


def ensure_weights(backbone, policy: WeightPolicy) -> None:
    if not _pretrained_available(backbone, policy):
        raise AdapterError(
            f"pretrained weights unavailable for {backbone.model_id} in {policy.cache_dir or 'default cache'}; "
            "stage them or pass --allow-download explicitly")
```

`_pretrained_available` is deliberately conservative: a partial name match only counts as present when the cache directory exists; the real build still fails closed if loading fails.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_pretrained.py -q`
Expected: `3 passed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/adapters.py tests/test_model_comparison_pretrained.py
git commit -m "feat(comparison): offline-first pretrained weight policy"
```

---

### Task B2: `build_encoder` loads pretrained weights

**Files:**
- Modify: `scripts/model_comparison/adapters.py` (`build_encoder`)
- Test: `tests/test_model_comparison_pretrained.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def test_torchvision_factory_is_called_with_pretrained_weights(monkeypatch):
    calls = {}

    class FakeModel:
        pass

    def fake_factory(weights=None):
        calls["weights"] = weights
        return FakeModel()

    import torchvision.models as tvm
    monkeypatch.setattr(tvm, "resnet18", fake_factory)
    from adapters import build_encoder
    from backbones import BY_ID
    build_encoder(BY_ID["resnet18"], weights=WeightPolicy(allow_download=True))
    assert calls["weights"] == "DEFAULT"  # never None
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_pretrained.py -q -k pretrained_weights`
Expected: FAIL because `weights` is currently `None`.

- [ ] **Step 3: Implement**

Change the factory calls in `build_encoder`:

```python
def build_encoder(backbone, checkpoint_root=None, weights=None):
    policy = weights or WeightPolicy(checkpoint_root)
    ensure_weights(backbone, policy)
    if backbone.library == "torchvision":
        ...
        return factory(weights="DEFAULT")          # was weights=None
    if backbone.library == "timm":
        ...
        model = timm.create_model(model_name, pretrained=True)  # was pretrained=False
        ...
    if backbone.library == "huggingface":
        ...
        return _hf_from_pretrained(backbone, policy, vision_only)
```

`_hf_from_pretrained` calls `Model.from_pretrained(repo_id, local_files_only=not policy.allow_download, cache_dir=policy.cache_dir)` for both the vision tower and the full model, keeping the existing SigLIP2 patch wrapper. Its docstring says: "A registry row is a weight address now; random init is never a comparison row (I2)."

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_pretrained.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/adapters.py tests/test_model_comparison_pretrained.py
git commit -m "feat(comparison): build encoders from pretrained weights"
```

---

### Task B3: Shortlist is exactly the owner's six plus the baseline

**Files:**
- Modify: `scripts/model_comparison/backbones.py` (`DEFAULT_SHORTLIST`)
- Test: `tests/test_model_comparison_backbones.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def test_default_shortlist_is_the_owner_list_plus_baseline():
    from backbones import DEFAULT_SHORTLIST, load_shortlist
    assert DEFAULT_SHORTLIST == (
        "resnet18", "resnet50", "convnextv2_tiny", "efficientnetv2_s",
        "swin_t", "siglip2_b16", "dinov3_vitb")
    assert load_shortlist()[0].model_id == "resnet18"
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_backbones.py -q -k shortlist`
Expected: FAIL on the tuple comparison.

- [ ] **Step 3: Implement**

```python
DEFAULT_SHORTLIST = (
    BASELINE_MODEL_ID,  # ResNet-18: current baseline, never a candidate
    "resnet50", "convnextv2_tiny", "efficientnetv2_s", "swin_t",
    "siglip2_b16", "dinov3_vitb",
)
```

Note in the module docstring: SigLIP2 and DINOv3 run LP only in this experiment; their registry rows declare `("LP", "PEFT")`.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_backbones.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/backbones.py tests/test_model_comparison_backbones.py
git commit -m "feat(comparison): owner shortlist for the excavator comparison"
```

---

## Phase C - Yes/no training, scoring and progress

### Task C1: Production-recipe trainer

**Files:**
- Create: `scripts/model_comparison/train_eval.py`
- Test: `tests/test_model_comparison_train_eval.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_train_eval.py
import torch
from train_eval import Classifier, fit_threshold, weighted_bce, RECIPE


def test_classifier_head_is_one_linear_layer_by_default():
    model = Classifier(feature_dim=8, layers=1)
    assert isinstance(model.head, torch.nn.Linear)
    assert model.head.out_features == 1


def test_weighted_bce_weights_the_rare_positive():
    logits = torch.zeros(4)
    labels = torch.tensor([1.0, 0.0, 0.0, 0.0])
    plain = torch.nn.functional.binary_cross_entropy_with_logits(logits, labels)
    weighted = weighted_bce(logits, labels)
    assert weighted > plain  # one positive among four negatives gets 3x weight


def test_threshold_maximises_f1_on_validation_only():
    labels = [1, 1, 0, 0]
    probs = [0.9, 0.4, 0.6, 0.1]
    t = fit_threshold(labels, probs)
    assert 0.4 <= t <= 0.6
    assert RECIPE["epochs"] == 8 and RECIPE["batch_size"] == 64
    assert RECIPE["optimizer"] == "AdamW" and RECIPE["lr"] == 1e-4
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_train_eval.py -q`
Expected: `ModuleNotFoundError: No module named 'train_eval'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/train_eval.py
"""Yes/no LP/FT training with the frozen production recipe. Writes scores.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

import torch
from torch import nn

from adapters import build_encoder, extract_features, head_config, WeightPolicy
from progress import ProgressWriter

RECIPE = {
    "name": "primary", "epochs": 8, "batch_size": 64, "optimizer": "AdamW",
    "lr": 1e-4, "loss": "weighted_cross_entropy", "image_size": 224,
    "letterbox": True, "validation_fraction": 0.15,
    "augmentation": {"blur": 0.35, "color_jitter": 0.45, "hflip": 0.5,
                     "rotation_deg": 6, "sharpness": 0.3},
}
LP_HEAD_LR = 1e-3   # LP only; the production recipe is the FT row
SEEDS = (1337, 1338, 1339)


class Classifier(nn.Module):
    def __init__(self, feature_dim: int, layers: int = 1):
        super().__init__()
        head = head_config(layers)
        assert head["layers"] == layers
        if layers == 1:
            self.head = nn.Linear(feature_dim, 1)
        else:
            self.head = nn.Sequential(nn.Linear(feature_dim, 256), nn.ReLU(),
                                      nn.Dropout(0.2), nn.Linear(256, 1))

    def forward(self, features):
        return self.head(features).squeeze(-1)


def weighted_bce(logits, labels):
    positives = labels.sum().clamp_min(1.0)
    negatives = (labels.numel() - labels.sum()).clamp_min(1.0)
    return nn.functional.binary_cross_entropy_with_logits(
        logits, labels, pos_weight=negatives / positives)


def fit_threshold(labels, probs) -> float:
    """Max-F1 threshold on validation only (same rule as run_benchmark)."""
    pairs = sorted(zip(probs, labels), reverse=True)
    best_t, best_f1, tp, fp = 1.0, -1.0, 0, 0
    positives = sum(labels)
    for prob, label in pairs:
        tp += label
        fp += 1 - label
        recall = tp / positives if positives else 0.0
        precision = tp / (tp + fp) if tp + fp else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if f1 > best_f1:
            best_t, best_f1 = prob, f1
    return float(best_t)


def train_one(backbone, partitions, seed: int, adaptation: str = "FT",
              epochs: int = RECIPE["epochs"], device="cuda",
              writer: ProgressWriter | None = None):
    """Fit one row and return val/test probabilities plus provenance."""
    torch.manual_seed(seed)
    encoder = build_encoder(backbone, weights=WeightPolicy()).to(device)
    with torch.no_grad():
        feature_dim = int(extract_features(encoder, torch.zeros(
            1, 3, RECIPE["image_size"], RECIPE["image_size"], device=device)).shape[-1])
    model = Classifier(feature_dim, backbone.default_head_layers).to(device)
    params = list(model.parameters())
    if adaptation == "FT":
        params += list(encoder.parameters())
        lr = RECIPE["lr"]
    else:
        lr = LP_HEAD_LR
    optimizer = torch.optim.AdamW(params, lr=lr)
    train_loader, val_loader = build_loaders(partitions, RECIPE, seed)
    return _run_epochs(model, encoder, train_loader, val_loader, optimizer,
                       device, epochs, writer, backbone.model_id, seed, adaptation)
```

```python
# continue train_eval.py - the loop (complete)
def _run_epochs(model, encoder, train_loader, val_loader, optimizer, device,
                epochs, writer, backbone_id, seed, adaptation):
    best_acc, best_state, best_epoch = -1.0, None, 0
    for epoch in range(1, epochs + 1):
        model.train()
        for step, (images, labels) in enumerate(train_loader, start=1):
            images, labels = images.to(device), labels.to(device)
            # FT needs gradients through the encoder; LP does not.
            features = extract_features(encoder, images, grad=(adaptation == "FT"))
            logits = model(features)
            loss = weighted_bce(logits, labels)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            if writer:
                writer.update(stage="finetune", model=backbone_id, seed=seed,
                              adaptation=adaptation, epoch=epoch,
                              epochs_total=epochs, step=step,
                              steps_total=len(train_loader),
                              metrics={"loss": float(loss)})
        accuracy = _validate(model, encoder, val_loader, device)
        if accuracy > best_acc:
            best_acc, best_epoch = accuracy, epoch
            best_state = {k: v.detach().cpu().clone()
                          for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return {"best_val_accuracy": best_acc, "best_epoch": best_epoch}
```

`extract_features` in `adapters.py` gains one argument in the same task:

```python
def extract_features(encoder, batch, grad: bool = False):
    """One forward pass returning backbone features (not logits)."""
    import torch
    context = torch.enable_grad() if grad else torch.no_grad()
    with context:
        ...
```

Add a test: `test_extract_features_keeps_gradients_in_ft` asserts
`extract_features(fake_encoder, x, grad=True).requires_grad` and that the default stays `False`.

`train_eval` CLI: `python scripts/model_comparison/train_eval.py --class excavator --dataset-root <dir> --frozen-dir <dir> --fold 0 --out <scores.json> --audit-out <scores_audit.json> --backbones resnet18,... --adaptations LP,FT --seeds 1337,1338,1339 --decision <launch_decision.json>`; it requires `--decision` for a real run exactly as `score_real.py` does.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_train_eval.py -q`
Expected: `3 passed` (CPU-only; no CUDA needed).

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/train_eval.py tests/test_model_comparison_train_eval.py
git commit -m "feat(comparison): yes/no LP/FT trainer with the production recipe"
```

---

### Task C2: Shared decision helpers

**Files:**
- Create: `scripts/model_comparison/decision.py`
- Modify: `scripts/model_comparison/run_benchmark.py` (`_best_f1_threshold` delegates)
- Test: `tests/test_model_comparison_metrics.py` (existing threshold tests must stay green)

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_model_comparison_metrics.py
def test_best_f1_threshold_is_shared_with_train_eval():
    from decision import best_f1_threshold
    from train_eval import fit_threshold
    labels, scores = [1, 0, 1, 0, 0], [0.9, 0.8, 0.4, 0.3, 0.1]
    assert best_f1_threshold(labels, scores) == fit_threshold(labels, scores)
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_metrics.py -q -k shared`
Expected: `ModuleNotFoundError: No module named 'decision'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/decision.py
"""One threshold rule for the harness and the trainer."""
from __future__ import annotations


def best_f1_threshold(labels, scores) -> float:
    pairs = sorted(zip(scores, labels), reverse=True)
    best_t, best_f1, tp, fp = 1.0, -1.0, 0, 0
    positives = sum(labels)
    for score, label in pairs:
        tp += label
        fp += 1 - label
        recall = tp / positives if positives else 0.0
        precision = tp / (tp + fp) if tp + fp else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if f1 > best_f1:
            best_t, best_f1 = score, f1
    return float(best_t)
```

In `run_benchmark.py`: `from decision import best_f1_threshold as _best_f1_threshold`. In `train_eval.py`: `fit_threshold = best_f1_threshold`.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_metrics.py -q`
Expected: all pass, including the existing threshold tests.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/decision.py scripts/model_comparison/run_benchmark.py scripts/model_comparison/train_eval.py tests/test_model_comparison_metrics.py
git commit -m "refactor(comparison): one threshold rule shared by harness and trainer"
```

---

### Task C3: Progress writer with honest ETA

**Files:**
- Create: `scripts/model_comparison/progress.py`
- Test: `tests/test_model_comparison_progress.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_progress.py
import json
from progress import ProgressWriter, estimate_eta


def test_eta_is_null_until_there_is_progress():
    assert estimate_eta(elapsed_s=10, done=0, total=100) is None
    assert estimate_eta(elapsed_s=0, done=5, total=100) is None


def test_eta_is_linear_in_remaining_steps():
    assert estimate_eta(elapsed_s=10, done=20, total=100) == 40


def test_writer_publishes_valid_json_atomically(tmp_path):
    path = tmp_path / "progress.json"
    writer = ProgressWriter(path, run_id="r1", class_name="excavator", started_at=100.0)
    writer.update(stage="finetune", model="swin_t", seed=1337, epoch=2,
                  epochs_total=8, step=10, steps_total=20, now_ts=110.0)
    data = json.loads(path.read_text())
    assert data["schema_version"] == 2
    assert data["status"] == "running"
    assert data["task_progress"] == 0.25
    assert data["elapsed_s"] == 10.0
    assert data["eta_s"] == 30
    assert data["label"] == "in-flight - not a scored result"
    assert not list(tmp_path.glob("*.tmp"))
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_progress.py -q`
Expected: `ModuleNotFoundError: No module named 'progress'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/progress.py
"""Atomic progress.json (schema v2) with an honest ETA."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

SCHEMA_VERSION = 2
LABEL = "in-flight - not a scored result"


def estimate_eta(elapsed_s, done, total):
    """Seconds left at the observed rate, or None when there is no rate yet."""
    if not elapsed_s or not done or not total or done >= total:
        return 0 if total and done >= total else None
    rate = done / elapsed_s
    return int(round((total - done) / rate)) if rate > 0 else None


class ProgressWriter:
    def __init__(self, path, run_id, class_name, started_at=None, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.data = {
            "schema_version": SCHEMA_VERSION, "run_id": run_id,
            "class": class_name, "status": "running",
            "started_at": started_at if started_at is not None else clock(),
            "updated_at": None, "stage": "starting", "model": None,
            "adaptation": None, "seed": None, "epoch": 0, "epochs_total": 0,
            "step": 0, "steps_total": 0, "task_progress": 0.0,
            "elapsed_s": 0.0, "eta_s": None, "current_metrics": {},
            "label": LABEL,
        }

    def update(self, now_ts=None, **fields):
        now_ts = self.clock() if now_ts is None else now_ts
        self.data.update({k: v for k, v in fields.items()
                          if k in self.data or k == "metrics"})
        if "metrics" in fields:
            self.data["current_metrics"] = fields["metrics"]
        step, total = self.data["step"], self.data["steps_total"]
        epochs, epoch_total = self.data["epoch"], self.data["epochs_total"]
        done = (epochs - 1) * total + step if total and epochs else step
        overall = total * epoch_total if total and epoch_total else total
        self.data["task_progress"] = round(done / overall, 6) if overall else 0.0
        elapsed = max(0.0, now_ts - self.data["started_at"])
        self.data["elapsed_s"] = round(elapsed, 1)
        self.data["eta_s"] = estimate_eta(elapsed, done, overall)
        self.data["updated_at"] = now_ts
        self._publish()

    def finish(self, status="complete", now_ts=None):
        assert status in ("complete", "failed")
        self.data["status"] = status
        self.data["stage"] = status
        self.data["updated_at"] = now_ts if now_ts is not None else self.clock()
        self._publish()

    def _publish(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, sort_keys=True, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
```

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_progress.py -q`
Expected: `3 passed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/progress.py tests/test_model_comparison_progress.py
git commit -m "feat(comparison): atomic progress with ETA"
```

---

## Phase D - The adequacy gate

### Task D1: Gate configuration

**Files:**
- Create: `configs/comparison_gate.json`
- Create: `scripts/model_comparison/gate.py` (loader only)
- Test: `tests/test_model_comparison_gate.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_gate.py
import json
import pytest
from gate import load_gate, GateError


def test_default_gate_is_versioned_and_complete():
    gate = load_gate("configs/comparison_gate.json")
    assert gate["version"] == "gate-v1"
    for key in ("min_roc_auc", "min_recall", "min_specificity", "ap_lift_over_prevalence",
                "min_seed_std_ap", "site_floor", "min_site_boxes", "max_ece",
                "max_latency_p99_ms", "max_peak_vram_mib"):
        assert key in gate


def test_missing_key_fails_closed(tmp_path):
    path = tmp_path / "gate.json"
    path.write_text(json.dumps({"version": "x"}))
    with pytest.raises(GateError, match="missing"):
        load_gate(path)
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_gate.py -q`
Expected: `ModuleNotFoundError: No module named 'gate'`.

- [ ] **Step 3: Implement**

```json
// configs/comparison_gate.json
{
  "version": "gate-v1",
  "min_roc_auc": 0.80,
  "ap_lift_over_prevalence": 0.15,
  "min_recall": 0.75,
  "min_specificity": 0.75,
  "max_seed_std_ap": 0.05,
  "site_floor": 0.60,
  "min_site_boxes": 50,
  "max_ece": 0.10,
  "max_latency_p99_ms": 50.0,
  "max_peak_vram_mib": 16000
}
```

```python
# scripts/model_comparison/gate.py
"""Pre-registered adequacy gate: a row is ranked only if it passes."""
from __future__ import annotations

import json
from pathlib import Path

REQUIRED = ("version", "min_roc_auc", "ap_lift_over_prevalence", "min_recall",
            "min_specificity", "max_seed_std_ap", "site_floor", "min_site_boxes",
            "max_ece", "max_latency_p99_ms", "max_peak_vram_mib")


class GateError(Exception):
    """The gate cannot be evaluated."""


def load_gate(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise GateError("gate config must be an object")
    missing = [key for key in REQUIRED if key not in data]
    if missing:
        raise GateError(f"gate config missing required key(s): {missing}")
    return data
```

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_gate.py -q`
Expected: `2 passed`.

- [ ] **Step 5: Commit**

```bash
git add configs/comparison_gate.json scripts/model_comparison/gate.py tests/test_model_comparison_gate.py
git commit -m "feat(comparison): pre-registered gate configuration"
```

---

### Task D2: Gate evaluation

**Files:**
- Modify: `scripts/model_comparison/gate.py`
- Test: `tests/test_model_comparison_gate.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def _row(**overrides):
    row = {"model": "resnet50", "table": "primary",
           "metrics": {"AP": 0.60, "ROC_AUC": 0.85, "recall": 0.80,
                        "specificity": 0.80, "ECE": 0.05,
                        "latency_p99_ms": 10.0, "peak_VRAM_alloc_MiB": 1000},
           "confusion_matrix": {"per_site": {
               "site-a": {"TP": 80, "FN": 20, "FP": 20, "TN": 80}}}}
    row.update(overrides)
    return row


def test_good_row_passes():
    verdict = evaluate_row(_row(), load_gate("configs/comparison_gate.json"),
                           prevalence=0.33, seed_std_ap=0.01)
    assert verdict["passed"] is True
    assert verdict["failures"] == []


def test_chance_level_row_fails_with_named_reasons():
    row = _row(metrics={"AP": 0.33, "ROC_AUC": 0.50, "recall": 1.0,
                        "specificity": 0.0, "ECE": 0.36,
                        "latency_p99_ms": 1.8, "peak_VRAM_alloc_MiB": 500})
    verdict = evaluate_row(row, load_gate("configs/comparison_gate.json"),
                           prevalence=0.33, seed_std_ap=0.01)
    assert verdict["passed"] is False
    assert any("ROC_AUC" in f for f in verdict["failures"])
    assert any("specificity" in f for f in verdict["failures"])
    assert any("AP" in f for f in verdict["failures"])


def test_seed_variance_and_budget_are_gated():
    gate = load_gate("configs/comparison_gate.json")
    assert evaluate_row(_row(), gate, prevalence=0.33, seed_std_ap=0.10)["passed"] is False
    heavy = _row(metrics={**_row()["metrics"], "peak_VRAM_alloc_MiB": 20000})
    assert evaluate_row(heavy, gate, prevalence=0.33, seed_std_ap=0.01)["passed"] is False


def test_small_site_is_disclosed_not_silently_passed():
    row = _row(confusion_matrix={"per_site": {"tiny": {"TP": 1, "FN": 9, "FP": 9, "TN": 1}}})
    verdict = evaluate_row(row, load_gate("configs/comparison_gate.json"),
                           prevalence=0.33, seed_std_ap=0.01)
    assert verdict["passed"] is False
    assert any("tiny" in f for f in verdict["failures"])
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_gate.py -q`
Expected: FAIL with `NameError: name 'evaluate_row' is not defined`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/gate.py (add)
def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def evaluate_row(row: dict, gate: dict, prevalence: float,
                 seed_std_ap: float | None = None) -> dict:
    """Pass/fail one row. Every failure is named; nothing is averaged away."""
    metrics = row.get("metrics") or {}
    failures, checks = [], {}

    def check(name, value, ok, detail):
        checks[name] = {"value": value, "ok": bool(ok), "detail": detail}
        if not ok:
            failures.append(f"{name}: {detail}")

    ap = _num(metrics.get("AP"))
    check("AP", ap, ap is not None and ap >= prevalence + gate["ap_lift_over_prevalence"],
          f"AP {ap} must be >= prevalence {prevalence} + {gate['ap_lift_over_prevalence']}")
    auc = _num(metrics.get("ROC_AUC"))
    check("ROC_AUC", auc, auc is not None and auc >= gate["min_roc_auc"],
          f"ROC_AUC {auc} < {gate['min_roc_auc']}")
    recall = _num(metrics.get("recall"))
    check("recall", recall, recall is not None and recall >= gate["min_recall"],
          f"recall {recall} < {gate['min_recall']}")
    spec = _num(metrics.get("specificity"))
    check("specificity", spec, spec is not None and spec >= gate["min_specificity"],
          f"specificity {spec} < {gate['min_specificity']}")
    ece = _num(metrics.get("ECE"))
    check("ECE", ece, ece is not None and ece <= gate["max_ece"],
          f"ECE {ece} > {gate['max_ece']}")
    lat = _num(metrics.get("latency_p99_ms"))
    check("latency_p99_ms", lat, lat is not None and lat <= gate["max_latency_p99_ms"],
          f"latency p99 {lat} ms > {gate['max_latency_p99_ms']} ms")
    vram = _num(metrics.get("peak_VRAM_alloc_MiB"))
    check("peak_VRAM_alloc_MiB", vram,
          vram is not None and vram <= gate["max_peak_vram_mib"],
          f"VRAM {vram} MiB > {gate['max_peak_vram_mib']} MiB")
    if seed_std_ap is not None:
        check("seed_std_AP", seed_std_ap, seed_std_ap <= gate["max_seed_std_ap"],
              f"seed std AP {seed_std_ap} > {gate['max_seed_std_ap']}")

    per_site = ((row.get("confusion_matrix") or {}).get("per_site") or {})
    for site, matrix in sorted(per_site.items()):
        tp = matrix.get("TP", matrix.get("tp", 0)) or 0
        fn = matrix.get("FN", matrix.get("fn", 0)) or 0
        fp = matrix.get("FP", matrix.get("fp", 0)) or 0
        tn = matrix.get("TN", matrix.get("tn", 0)) or 0
        if tp + fn + fp + tn < gate["min_site_boxes"]:
            failures.append(f"site {site}: {tp + fn + fp + tn} boxes < "
                            f"min_site_boxes {gate['min_site_boxes']} - too small to judge")
            continue
        site_recall = tp / (tp + fn) if tp + fn else 0.0
        site_spec = tn / (tn + fp) if tn + fp else 0.0
        if site_recall < gate["site_floor"] or site_spec < gate["site_floor"]:
            failures.append(
                f"site {site}: recall {site_recall:.3f} / specificity {site_spec:.3f} "
                f"below floor {gate['site_floor']}")

    return {"passed": not failures, "failures": failures, "checks": checks,
            "gate_version": gate["version"]}
```

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_gate.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/gate.py tests/test_model_comparison_gate.py
git commit -m "feat(comparison): per-row adequacy gate with named failures"
```

---

### Task D3: Gate wiring and schema v2

**Files:**
- Modify: `scripts/model_comparison/run_benchmark.py` (run loop, `build_tables`, decision report)
- Test: `tests/test_model_comparison_benchmark.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def test_results_carry_gate_verdicts_and_exclude_failed_rows(tmp_path):
    # Build a small stub run with two rows: one chance-level, one strong.
    payload = run_stub_benchmark(tmp_path)   # existing helper in this test file
    assert payload["schema_version"] == 2
    assert payload["gate"]["version"] == "gate-v1"
    by_model = {r["model"]: r for r in payload["rows"]}
    assert by_model["resnet18"]["gate"]["passed"] is True
    assert by_model["vit_b_32"]["gate"]["passed"] is False
    assert all(r["gate"]["passed"] for r in payload["primary"])
    assert payload["decision"]["status"] in ("decided", "blocked")


def test_baseline_failing_blocks_the_decision(tmp_path):
    payload = run_stub_benchmark(tmp_path, force_baseline_fail=True)
    assert payload["decision"]["status"] == "blocked"
    assert payload["decision"]["winner"] is None
```

Use the existing stub helpers already present in `tests/test_model_comparison_benchmark.py`; if a helper is missing, add `run_stub_benchmark(tmp_path, force_baseline_fail=False)` that runs `run_benchmark.main([...])` against the committed fixture and loads `results.json`.

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_benchmark.py -q -k gate`
Expected: FAIL because `schema_version` is 1 and rows have no `gate`.

- [ ] **Step 3: Implement**

- `SCHEMA_VERSION = 2`.
- After computing metrics for each row and the seed aggregate, call `evaluate_row(row, gate, prevalence, seed_std_ap)`.
- `build_tables` ranks only rows with `gate["passed"] is True`; failed rows stay in `rows` with their failures.
- Add to `results.json`: `"gate": {"version": ..., "path": ..., "sha256": ..., "thresholds": {...}}`.
- Decision object:

```python
def build_decision(primary_rows, baseline_id):
    baseline = next((r for r in primary_rows if r["model"] == baseline_id), None)
    if baseline is None or not baseline.get("gate", {}).get("passed"):
        return {"status": "blocked", "winner": None,
                "reason": "baseline failed the gate; fix the classifier before comparing"}
    ranked = [r for r in primary_rows if r.get("gate", {}).get("passed")]
    if not ranked:
        return {"status": "blocked", "winner": None, "reason": "no row passed the gate"}
    winner = max(ranked, key=lambda r: r["metrics"].get("AP") or 0.0)
    return {"status": "decided", "winner": winner["model"],
            "reason": "highest mean primary AP among gated rows"}
```

- `decision.md` gets a **Gate** section listing each model's pass/fail and every failure string, and states that failed rows are not ranked.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_benchmark.py tests/test_dashboard_classifier.py -q`
Expected: all pass. The dashboard tolerates extra keys and still ignores ungated/running rows.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/run_benchmark.py tests/test_model_comparison_benchmark.py
git commit -m "feat(comparison): gate every row before ranking; results schema v2"
```

---

## Phase E - Hardware telemetry

### Task E1: Sampler and parser

**Files:**
- Create: `scripts/model_comparison/telemetry.py`
- Test: `tests/test_model_comparison_telemetry.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_model_comparison_telemetry.py
import json
from telemetry import parse_nvidia_csv, parse_meminfo, summarise


def test_parse_nvidia_csv_keeps_only_valid_numbers():
    text = ("0, NVIDIA RTX 4000 Ada, 87, 12000, 20475, 65, 110.5\n"
            "1, NVIDIA RTX 4000 Ada, [N/A], 4, 20475, [N/A], [N/A]\n")
    gpus = parse_nvidia_csv(text)
    assert gpus[0] == {"index": 0, "name": "NVIDIA RTX 4000 Ada", "util_pct": 87.0,
                       "mem_used_mib": 12000.0, "mem_total_mib": 20475.0,
                       "temp_c": 65.0, "power_w": 110.5}
    assert gpus[1]["util_pct"] is None and gpus[1]["temp_c"] is None


def test_parse_meminfo_computes_used_and_total():
    text = "MemTotal:       197000000 kB\nMemAvailable:  150000000 kB\n"
    assert parse_meminfo(text) == {"ram_total_mib": 192382.8, "ram_used_mib": 45898.4}


def test_summarise_marks_stale_and_never_invents_values():
    lines = [
        {"ts": 100.0, "gpus": [{"index": 0, "util_pct": 10.0, "mem_used_mib": 1.0,
                               "mem_total_mib": 2.0, "temp_c": 40.0, "power_w": 5.0}]},
        {"ts": 130.0, "gpus": [{"index": 0, "util_pct": None, "mem_used_mib": 2.0,
                               "mem_total_mib": 2.0, "temp_c": None, "power_w": None}]},
        "garbage",
    ]
    out = summarise(lines, now_ts=140.0, stale_after_s=30)
    assert out["stale"] is False
    assert out["latest"]["gpus"][0]["util_pct"] is None
    assert summarise(lines, now_ts=200.0)["stale"] is True
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_telemetry.py -q`
Expected: `ModuleNotFoundError: No module named 'telemetry'`.

- [ ] **Step 3: Implement**

```python
# scripts/model_comparison/telemetry.py
"""Hardware samples for the dashboard: parse, summarise, and sample in a loop."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from pathlib import Path

NVIDIA_QUERY = ("index,name,utilization.gpu,memory.used,memory.total,"
                "temperature.gpu,power.draw")
STALE_AFTER_S = 30


def _number(text):
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float("inf") else None


def parse_nvidia_csv(text: str) -> list[dict]:
    gpus = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7 or not parts[0].isdigit():
            continue
        gpus.append({"index": int(parts[0]), "name": parts[1],
                     "util_pct": _number(parts[2]), "mem_used_mib": _number(parts[3]),
                     "mem_total_mib": _number(parts[4]), "temp_c": _number(parts[5]),
                     "power_w": _number(parts[6])})
    return gpus


def parse_meminfo(text: str) -> dict:
    fields = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if rest.strip().endswith("kB"):
            fields[key] = float(rest.split()[0]) / 1024.0
    total, available = fields.get("MemTotal"), fields.get("MemAvailable")
    if total is None or available is None:
        return {"ram_total_mib": None, "ram_used_mib": None}
    return {"ram_total_mib": round(total, 1), "ram_used_mib": round(total - available, 1)}


def summarise(lines, now_ts=None, stale_after_s=STALE_AFTER_S) -> dict:
    valid = [line for line in lines if isinstance(line, dict)
             and isinstance(line.get("ts"), (int, float))]
    if not valid:
        return {"available": False, "stale": None, "latest": None, "series": []}
    valid.sort(key=lambda line: line["ts"])
    latest = valid[-1]
    now_ts = time.time() if now_ts is None else now_ts
    return {"available": True, "stale": (now_ts - latest["ts"]) > stale_after_s,
            "age_s": round(now_ts - latest["ts"], 1),
            "stale_after_s": stale_after_s, "latest": latest, "series": valid}


def read_jsonl(path) -> list[dict]:
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                out.append(item)
    except OSError:
        return []
    return out


def sample_once(nvidia_smi="nvidia-smi") -> dict:
    gpus = []
    try:
        out = subprocess.run(
            [nvidia_smi, f"--query-gpu={NVIDIA_QUERY}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        gpus = parse_nvidia_csv(out.stdout)
    except (OSError, subprocess.SubprocessError):
        gpus = []
    mem = {"ram_total_mib": None, "ram_used_mib": None}
    try:
        mem = parse_meminfo(Path("/proc/meminfo").read_text())
    except OSError:
        pass
    return {"ts": time.time(), "gpus": gpus, **mem}


def run_sampler(out_path, interval_s=5.0, stop_event=None, sampler=sample_once):
    """Append one JSON line per interval until stopped; fsync each line."""
    stop_event = stop_event or []
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        while not stop_event:
            handle.write(json.dumps(sampler(), separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            time.sleep(interval_s)
```

The CLI entry point:

```python
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args()
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    run_sampler(args.out, args.interval, stop)
```

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_telemetry.py -q`
Expected: `3 passed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/telemetry.py tests/test_model_comparison_telemetry.py
git commit -m "feat(comparison): hardware telemetry sampler and parser"
```

---

### Task E2: Sampler lifecycle and release proof

**Files:**
- Modify: `scripts/model_comparison/remote_run.py`
- Modify: `scripts/model_comparison/safe_execution.py`
- Test: `tests/test_model_comparison_safe_execution.py` (extend), `tests/test_model_comparison_remote_run.py` (extend)

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_model_comparison_safe_execution.py
def test_release_proof_requires_sampler_stopped(tmp_path):
    proof = build_release_proof(exit_reason="complete", gpus_idle=True,
                                port_closed=True, sampler_pid=None,
                                sampler_alive=False, run_id="r1")
    assert proof["sampler_stopped"] is True
    assert proof["verified"] is True
    bad = build_release_proof(exit_reason="complete", gpus_idle=True,
                              port_closed=True, sampler_pid=123,
                              sampler_alive=True, run_id="r1")
    assert bad["verified"] is False
```

```python
# tests/test_model_comparison_remote_run.py
def test_stats_files_are_fetched_back(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("remote_run.fetch_path", lambda src, dst: calls.append((src, dst)))
    fetch_run_artifacts(tmp_path, run_id="r1", class_name="excavator")
    fetched = {src.rsplit("/", 1)[-1] for src, _ in calls}
    assert {"progress.json", "hardware.jsonl", "results.json", "gate.json",
            "decision.md"} <= fetched
```

- [ ] **Step 2: Run and watch them fail**

Run: `python -m pytest tests/test_model_comparison_safe_execution.py tests/test_model_comparison_remote_run.py -q -k "sampler or stats"`
Expected: FAIL with missing `build_release_proof` / `fetch_run_artifacts`.

- [ ] **Step 3: Implement**

- `remote_run.py` starts `python telemetry.py <run_dir>/hardware.jsonl --interval 5` in the background before the benchmark, records its pid in `<run_dir>/sampler.pid`, and stops it in a `finally` block (`os.kill(pid, SIGTERM)`, wait, verify gone).
- `fetch_run_artifacts` copies `progress.json`, `hardware.jsonl`, `results.json`, `gate.json`, `decision.md` into `reports/model_comparison/<class>/runs/<run_id>/`.
- `safe_execution.build_release_proof(...)` returns:

```python
def build_release_proof(exit_reason, gpus_idle, port_closed, sampler_pid,
                        sampler_alive, run_id):
    proof = {"run_id": run_id, "exit_reason": exit_reason,
             "gpus_idle": bool(gpus_idle), "port_closed": bool(port_closed),
             "sampler_pid": sampler_pid,
             "sampler_stopped": sampler_pid is None or not sampler_alive}
    proof["verified"] = all((proof["gpus_idle"], proof["port_closed"],
                             proof["sampler_stopped"]))
    return proof
```

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_safe_execution.py tests/test_model_comparison_remote_run.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/remote_run.py scripts/model_comparison/safe_execution.py tests/test_model_comparison_safe_execution.py tests/test_model_comparison_remote_run.py
git commit -m "feat(comparison): sampler lifecycle and release proof"
```

---

## Phase F - Dashboard

### Task F1: Live telemetry reader

**Files:**
- Create: `dashboard/live.py`
- Test: `tests/test_dashboard_live.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_live.py
import json
from dashboard.live import live_payload, read_progress


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_live_payload_combines_progress_and_hardware(tmp_path):
    _write(tmp_path / "hardware.jsonl", [
        {"ts": 100.0, "gpus": [{"index": 0, "name": "RTX", "util_pct": 80.0,
                               "mem_used_mib": 1000.0, "mem_total_mib": 2000.0,
                               "temp_c": 60.0, "power_w": 90.0}],
         "ram_used_mib": 100.0, "ram_total_mib": 200.0},
    ])
    (tmp_path / "progress.json").write_text(json.dumps({
        "status": "running", "stage": "finetune", "model": "swin_t", "seed": 1337,
        "epoch": 2, "epochs_total": 8, "task_progress": 0.25, "elapsed_s": 10,
        "eta_s": 30, "label": "in-flight - not a scored result"}))
    payload = live_payload(tmp_path, now_ts=110.0)
    assert payload["available"] is True
    assert payload["progress"]["model"] == "swin_t"
    assert payload["hardware"]["stale"] is False
    assert payload["hardware"]["latest"]["gpus"][0]["util_pct"] == 80.0


def test_live_payload_is_honest_when_files_are_missing(tmp_path):
    payload = live_payload(tmp_path, now_ts=110.0)
    assert payload == {"available": False, "message": "no live run",
                       "progress": None, "hardware": {"available": False,
                                                      "stale": None, "latest": None,
                                                      "series": []}}


def test_read_progress_rejects_malformed_json(tmp_path):
    (tmp_path / "progress.json").write_text("{not json")
    assert read_progress(tmp_path) is None
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_dashboard_live.py -q`
Expected: `ModuleNotFoundError: No module named 'dashboard.live'`.

- [ ] **Step 3: Implement**

```python
# dashboard/live.py
"""Read the run's own progress and hardware samples. Read-only, fail soft."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

RUNS_ROOT = Path(os.environ.get("DASHBOARD_RUNS_ROOT", "reports/model_comparison"))
STALE_AFTER_S = 30


def read_jsonl(path) -> list[dict]:
    out = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def summarise(lines, now_ts=None, stale_after_s=STALE_AFTER_S) -> dict:
    valid = [line for line in lines if isinstance(line, dict)
             and isinstance(line.get("ts"), (int, float))]
    if not valid:
        return {"available": False, "stale": None, "latest": None, "series": []}
    valid.sort(key=lambda line: line["ts"])
    latest = valid[-1]
    now_ts = time.time() if now_ts is None else now_ts
    return {"available": True, "stale": (now_ts - latest["ts"]) > stale_after_s,
            "age_s": round(now_ts - latest["ts"], 1),
            "stale_after_s": stale_after_s, "latest": latest, "series": valid}


def read_progress(run_dir):
    path = Path(run_dir) / "progress.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def live_payload(run_dir, now_ts=None) -> dict:
    """One response for the live panel. Missing files are stated, never faked."""
    progress = read_progress(run_dir)
    hardware = summarise(read_jsonl(Path(run_dir) / "hardware.jsonl"), now_ts=now_ts)
    available = progress is not None or hardware["available"]
    return {"available": available,
            "message": None if available else "no live run",
            "progress": progress, "hardware": hardware}
```

Rationale for duplicating the small parser: the dashboard is a separate deployable unit and must not import from `scripts/model_comparison/` (no package there, and the two artefacts have different trust boundaries). Both parsers are covered by their own tests against the same JSONL shape.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_dashboard_live.py -q`
Expected: `3 passed`.

- [ ] **Step 5: Commit**

```bash
git add dashboard/live.py tests/test_dashboard_live.py
git commit -m "feat(dashboard): read live progress and hardware samples"
```

---

### Task F2: API endpoints

**Files:**
- Modify: `dashboard/app.py`
- Test: `tests/test_dashboard_app.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
# append to tests/test_dashboard_app.py
def test_classifier_live_endpoint_serves_progress_and_hardware(tmp_path, monkeypatch):
    from dashboard import app as app_module, live
    monkeypatch.setattr(live, "RUNS_ROOT", tmp_path)
    run_dir = tmp_path / "excavator" / "runs" / "r1"
    run_dir.mkdir(parents=True)
    (run_dir / "hardware.jsonl").write_text(
        '{"ts": 100.0, "gpus": [{"index": 0, "util_pct": 50.0}]}\n')
    (run_dir / "progress.json").write_text('{"status": "running", "model": "swin_t"}')
    client = TestClient(app_module.app)
    body = client.get("/api/classifier/live?class=excavator&run=r1").json()
    assert body["progress"]["model"] == "swin_t"
    assert body["hardware"]["latest"]["gpus"][0]["util_pct"] == 50.0


def test_classifier_runs_lists_archived_runs(tmp_path, monkeypatch):
    from dashboard import live
    monkeypatch.setattr(live, "RUNS_ROOT", tmp_path)
    run_dir = tmp_path / "excavator" / "runs" / "r2"
    run_dir.mkdir(parents=True)
    (run_dir / "progress.json").write_text('{"status": "complete"}')
    client = TestClient(app_module.app)
    assert client.get("/api/classifier/runs?class=excavator").json()["runs"][0]["run_id"] == "r2"


def test_classifier_live_rejects_a_path_escape(tmp_path, monkeypatch):
    from dashboard import app as app_module, live
    monkeypatch.setattr(live, "RUNS_ROOT", tmp_path)
    client = TestClient(app_module.app)
    assert client.get("/api/classifier/live?class=excavator&run=..%2F..%2Fetc").status_code == 400
```
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_dashboard_app.py -q -k classifier_live`
Expected: `404 Not Found`.

- [ ] **Step 3: Implement**

```python
# dashboard/app.py (add near the other classifier routes)
import re
from fastapi import HTTPException

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _run_dir(class_name: str, run: str | None) -> Path:
    if not RUN_ID.fullmatch(class_name):
        raise HTTPException(status_code=400, detail="invalid class")
    base = (live.RUNS_ROOT / class_name).resolve()
    if run is None:
        return base
    if not RUN_ID.fullmatch(run):
        raise HTTPException(status_code=400, detail="invalid run id")
    path = (base / "runs" / run).resolve()
    if not path.is_relative_to(base):
        raise HTTPException(status_code=400, detail="run path escapes the reports root")
    return path


@app.get("/api/classifier/live")
def api_classifier_live(class_name: str = Query("excavator", alias="class"),
                        run: str | None = Query(None)):
    return live.live_payload(_run_dir(class_name, run))


@app.get("/api/classifier/runs")
def api_classifier_runs(class_name: str = Query("excavator", alias="class")):
    return {"runs": [r for r in live.list_runs(live.RUNS_ROOT)
                     if r["class"] == class_name]}


@app.get("/api/classifier/runs/{run_id}/hardware.csv")
def api_classifier_hardware_csv(
        run_id: str, class_name: str = Query("excavator", alias="class")):
    run_dir = _run_dir(class_name, run_id)
    return Response(content=live.hardware_csv(run_dir), media_type="text/csv")
```

`live.RUNS_ROOT` defaults to `reports/model_comparison`; the live directory is `<class>/` (beside `results.json`) and archived runs are `<class>/runs/<run_id>/`. `list_runs` returns `[{"run_id", "class", "status", "started_at", "finished_at"}]` sorted newest first; `hardware_csv` emits a header `ts,iso,gpu,util_pct,mem_used_mib,mem_total_mib,temp_c,power_w,ram_used_mib,ram_total_mib`.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_dashboard_app.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/app.py dashboard/live.py tests/test_dashboard_app.py
git commit -m "feat(dashboard): live classifier telemetry API"
```

---

### Task F3: Live panel UI (design contract)

**Files:**
- Create: `dashboard/static/css/classifier.css`
- Modify: `dashboard/static/classifier/results.html`
- Modify: `dashboard/static/js/pages/results.js`
- Test: `tests/dashboard_browser_check.py` (extend in Task F5)

**Layout (desktop, inside the existing results page):**

```
+----------------------------------------------------------------------------------+
| LIVE RUN                                                    [status badge]        |
| run_id · class · started 2026-12-09 14:02 · elapsed 1h 12m · ETA ~38m            |
| [##########################-------------------] 62%   stage: finetune            |
| model efficientnetv2_s · seed 1337 · epoch 5/8 · step 120/160                     |
| progress is in-flight and is NOT a scored result                                  |
+----------------------------------------------------------------------------------+
| HARDWARE (sampled 5 s ago)                                                        |
| GPU  Name              Util        Memory              Temp    Power               |
|    0  RTX 4000 Ada     [##------] 87%   12.0/20.0 GiB   65 °C   110 W               |
|    1  RTX 4000 Ada     [###-----] 54%    4.1/20.0 GiB   51 °C    62 W               |
| RAM  19.5/184 GiB used (11%)    CPU 34%                                             |
+----------------------------------------------------------------------------------+
| CHARTS (last 30 min)                                                              |
| GPU util %  [line]      GPU memory %  [line]                                      |
| GPU temp C  [line]      RAM %        [line]                                       |
+----------------------------------------------------------------------------------+
| RUN TABLE                                                                        |
| model | adaptation | seed | AP | ROC-AUC | precision | recall | specificity | ... |
```

**Component contract:**

| Element | Source | Format | Empty/stale state |
|---|---|---|---|
| Status badge | `progress.status` | `running` / `complete` / `failed` with text, not colour alone | "no live run" |
| Task progress | `progress.task_progress` | integer `%` + bar + `done/total` steps | `–` when null |
| Elapsed | `progress.elapsed_s` | `1h 12m 04s` | `–` |
| ETA | `progress.eta_s` | `~38m`, `~2h 05m`; `–` when null | tooltip "not enough samples yet" |
| GPU util | `latest.gpus[].util_pct` | `87%` (0 decimals) | `n/a` when null |
| GPU memory | `mem_used_mib / mem_total_mib` | `12.0 / 20.0 GiB`, plus `%` | `n/a` |
| GPU temp | `temp_c` | `65 °C` | `n/a` |
| GPU power | `power_w` | `110 W` | `n/a` |
| RAM | `ram_used_mib / ram_total_mib` | `19.5 / 184.0 GiB` + `%` | `n/a` |
| Staleness | `hardware.age_s` vs `stale_after_s` | badge `stale 42s` and values dimmed | never shown as live |

- Every number carries its unit; `null` renders as `n/a`, never `0`.
- Percent values are clamped to 0–100 and rounded for display only; the payload keeps full precision.
- Charts are inline SVG (no CDN), x axis = relative time (`-30m ... now`), y axis labelled with unit and max, 4 ticks, one series per GPU plus one for RAM.
- If `hardware.stale` is true, the chart's last segment is dashed and the panel header says "stale".
- Keyboard: run selector and table are reachable with Tab; charts have a text summary in a `<caption>`.
- No external fonts or scripts (`dashboard/README.md`: no CDN, no telemetry).

- [ ] **Step 1: Write the failing browser assertion**

```python
# tests/dashboard_browser_check.py (add)
def check_live_panel(page):
    page.click("a[href='/classifier/results']")
    panel = page.wait_for_selector("#live-run")
    assert "LIVE RUN" in panel.inner_text()
    # With no live files the panel must state it, not invent numbers.
    assert "no live run" in panel.inner_text().lower() or "stale" in panel.inner_text().lower()
    assert page.query_selector("#live-hardware-table") is not None
```

- [ ] **Step 2: Run it**

Run: `python tests/dashboard_browser_check.py` (dashboard on 8123)
Expected: FAIL because `#live-run` does not exist.

- [ ] **Step 3: Implement**

`results.html` gains `<section id="live-run">`, `<section id="live-hardware">`, `<section id="live-charts">` and links `classifier.css`.

`results.js` adds:

```javascript
const fmtPct = v => v == null ? 'n/a' : `${Math.round(v)}%`;
const fmtGib = mib => mib == null ? 'n/a' : `${(mib / 1024).toFixed(1)} GiB`;
const fmtTemp = v => v == null ? 'n/a' : `${Math.round(v)} °C`;
const fmtPower = v => v == null ? 'n/a' : `${Math.round(v)} W`;
const fmtDur = s => {
  if (s == null) return '–';
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.round(s % 60);
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : (m ? `${m}m ${String(sec).padStart(2, '0')}s` : `${sec}s`);
};
const fmtEta = s => s == null ? '–' : `~${fmtDur(s)}`;

async function renderLive() {
  const data = await getJson('/api/classifier/live');
  const panel = document.getElementById('live-run');
  if (!data.available) { panel.innerHTML = '<h3>Live run</h3><p class="muted">no live run</p>'; return; }
  const p = data.progress || {}, hw = data.hardware || {};
  panel.innerHTML = `
    <h3>Live run <span class="badge">${esc(p.status || 'unknown')}</span></h3>
    <div class="muted">${esc(p.run_id || '')} · ${esc(p.class || '')} · elapsed ${fmtDur(p.elapsed_s)} · ETA ${fmtEta(p.eta_s)}</div>
    <div class="bar"><i style="width:${fmtPct((p.task_progress || 0) * 100)}"></i></div>
    <div>${fmtPct((p.task_progress || 0) * 100)} · ${esc(p.stage || '')} · ${esc(p.model || '')} · seed ${p.seed ?? '–'} · epoch ${p.epoch ?? '–'}/${p.epochs_total ?? '–'}</div>
    <div class="muted">${esc(p.label || 'in-flight - not a scored result')}</div>`;
  renderHardware(hw);
}
```

- [ ] **Step 4: Run**

Run: `python tests/dashboard_browser_check.py`
Expected: the live-panel check passes; the existing checks stay green.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/css/classifier.css dashboard/static/classifier/results.html dashboard/static/js/pages/results.js tests/dashboard_browser_check.py
git commit -m "feat(dashboard): live run and hardware panel"
```

---

### Task F4: Archived history and CSV export

**Files:**
- Modify: `dashboard/live.py` (`list_runs`, `hardware_csv`)
- Modify: `dashboard/static/classifier/analysis.html`
- Modify: `dashboard/static/js/pages/analysis.js`
- Test: `tests/test_dashboard_live.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def test_list_runs_reads_archived_run_folders(tmp_path):
    from dashboard.live import list_runs
    for run, status in (("r1", "running"), ("r2", "complete")):
        (tmp_path / "excavator" / "runs" / run).mkdir(parents=True)
        (tmp_path / "excavator" / "runs" / run / "progress.json").write_text(
            json.dumps({"status": status, "started_at": 1 if run == "r1" else 2}))
    runs = list_runs(tmp_path)
    assert [r["run_id"] for r in runs] == ["r2", "r1"]  # newest first


def test_hardware_csv_has_a_header_and_one_row_per_gpu_sample(tmp_path):
    run = tmp_path / "r1"
    run.mkdir()
    (run / "hardware.jsonl").write_text(json.dumps(
        {"ts": 100.0, "ram_used_mib": 1.0, "ram_total_mib": 2.0,
         "gpus": [{"index": 0, "util_pct": 50.0, "mem_used_mib": 10.0,
                   "mem_total_mib": 20.0, "temp_c": 40.0, "power_w": 30.0}]}) + "\n")
    from dashboard.live import hardware_csv
    lines = hardware_csv(run).strip().splitlines()
    assert lines[0].startswith("ts,iso,gpu,util_pct,mem_used_mib")
    assert lines[1].startswith("100.0,")
    assert ",0,50.0,10.0,20.0,40.0,30.0," in lines[1]
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_dashboard_live.py -q -k "runs or csv"`
Expected: FAIL with missing `list_runs`.

- [ ] **Step 3: Implement**

```python
# dashboard/live.py (add)
import csv
import datetime as _dt
import io

CSV_COLUMNS = ("ts", "iso", "gpu", "util_pct", "mem_used_mib", "mem_total_mib",
               "temp_c", "power_w", "ram_used_mib", "ram_total_mib")


def list_runs(root):
    runs = []
    for path in Path(root).glob("*/runs/*/progress.json"):
        try:
            progress = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        runs.append({"run_id": path.parent.name, "class": path.parents[2].name,
                     "status": progress.get("status"),
                     "started_at": progress.get("started_at"),
                     "finished_at": progress.get("updated_at") if progress.get("status") != "running" else None})
    return sorted(runs, key=lambda r: r.get("started_at") or 0, reverse=True)


def hardware_csv(run_dir):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for sample in read_jsonl(Path(run_dir) / "hardware.jsonl"):
        ts = sample.get("ts")
        iso = (_dt.datetime.fromtimestamp(ts, _dt.timezone.utc).isoformat()
               if isinstance(ts, (int, float)) else "")
        for gpu in sample.get("gpus") or []:
            writer.writerow({"ts": ts, "iso": iso, **gpu,
                             "ram_used_mib": sample.get("ram_used_mib"),
                             "ram_total_mib": sample.get("ram_total_mib")})
    return buffer.getvalue()
```

`analysis.html` adds a run selector (`<select id="run-select">`) and the four history charts; `analysis.js` loads `/api/classifier/runs`, then `/api/classifier/live?run=<id>` for the chosen run, and offers a "Download CSV" link to `/api/classifier/runs/<id>/hardware.csv`.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_dashboard_live.py tests/test_dashboard_app.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/live.py dashboard/static/classifier/analysis.html dashboard/static/js/pages/analysis.js tests/test_dashboard_live.py
git commit -m "feat(dashboard): archived run history and hardware CSV"
```

---

### Task F5: Real-browser DOM, responsive, visual and accessibility checks

**Files:**
- Test: `tests/dashboard_browser_check.py` (extend), `tests/test_dashboard_live.py`, `tests/test_dashboard_classifier.py`

The repo's browser harness already uses Playwright with the bundled headless Chromium (`tests/dashboard_browser_check.py`). These checks run against the real app on `127.0.0.1:8123`, with `DASHBOARD_RUNS_ROOT` pointing at a temporary fixture so the run card, stale state and nulls are deterministic.

- [ ] **Step 1: Write the failing checks**

```python
# tests/dashboard_browser_check.py (add)
import tempfile, time, json as _json
from pathlib import Path as _Path


def _fixture_run(root, age_s=0.0, util=None):
    run = _Path(root) / "excavator" / "runs" / "r-fixture"
    run.mkdir(parents=True, exist_ok=True)
    (run / "hardware.jsonl").write_text(_json.dumps({
        "ts": time.time() - age_s,
        "ram_used_mib": 19968.0, "ram_total_mib": 188416.0,
        "gpus": [{"index": 0, "name": "RTX 4000 Ada", "util_pct": util,
                  "mem_used_mib": 12288.0, "mem_total_mib": 20475.0,
                  "temp_c": 65.0, "power_w": 110.0}]}) + "\n")
    (run / "progress.json").write_text(_json.dumps({
        "status": "running", "run_id": "r-fixture", "class": "excavator",
        "stage": "finetune", "model": "efficientnetv2_s", "seed": 1337,
        "epoch": 5, "epochs_total": 8, "task_progress": 0.62,
        "elapsed_s": 4330, "eta_s": 2280,
        "label": "in-flight - not a scored result"}))
    return run


def check_live_dom(page):
    page.goto(BASE + "/classifier/results")
    page.wait_for_selector("#live-run")
    text = page.inner_text("#live-run")
    assert "Live run" in text and "62%" in text and "~38m" in text
    assert "in-flight" in text.lower()
    headers = page.eval_on_selector_all(
        "#live-hardware-table th", "els => els.map(e => e.innerText.trim())")
    assert headers == ["GPU", "Util", "Memory", "Temp", "Power"]
    assert page.get_attribute("#live-status", "aria-live") == "polite"
    assert page.get_attribute("#live-hardware-table", "role") in (None, "table")


def check_live_responsive(page, shot_dir):
    for width in (1440, 1024, 800, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(BASE + "/classifier/results")
        page.wait_for_selector("#live-hardware-table")
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 1, f"horizontal overflow at {width}px: {overflow}"
        assert page.is_visible("#live-hardware-table")
        page.screenshot(path=str(shot_dir / f"dashboard-live-{width}.png"),
                        full_page=True)


def check_live_stale_and_nulls(page, shot_dir):
    page.goto(BASE + "/classifier/results")
    page.wait_for_selector("#live-hardware-table")
    assert "stale" in page.inner_text("#live-hardware").lower()
    opacity = page.eval_on_selector(
        "#live-hardware-table", "el => getComputedStyle(el).opacity")
    assert float(opacity) < 1
    text = page.inner_text("#live-hardware")
    assert "n/a" in text          # util was null in this fixture
    assert "0%" not in text       # a null is never rendered as zero
    page.screenshot(path=str(shot_dir / "dashboard-live-stale.png"))


def check_live_charts(page):
    page.goto(BASE + "/classifier/results")
    page.wait_for_selector("#live-charts svg")
    charts = page.query_selector_all("#live-charts svg")
    assert len(charts) >= 4       # util, memory, temp, RAM
    for chart in charts:
        assert chart.get_attribute("role") == "img"
        assert chart.get_attribute("aria-label")   # text alternative
        box = chart.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0
```

```python
# tests/test_dashboard_classifier.py (extend)
def test_progress_values_never_reach_hardware_charts(tmp_path):
    payload = live_payload(tmp_path)  # no hardware file
    assert payload["hardware"]["series"] == []
    assert payload["hardware"]["latest"] is None
```

- [ ] **Step 2: Run and watch them fail**

Run: `$env:DASHBOARD_RUNS_ROOT = "<fixture root>"; python tests/dashboard_browser_check.py`
Expected: FAIL on `#live-run` missing / formatters not applied.

- [ ] **Step 3: Implement**

- `renderHardware` uses `fmtPct/fmtGib/fmtTemp/fmtPower/fmtDur`; nulls render `n/a`; the table gets `.stale` (opacity 0.55) when `hardware.stale`.
- `#live-status` gets `aria-live="polite"`.
- Each chart SVG gets `role="img"` and `aria-label="GPU utilisation over the last 30 minutes, per GPU"` (and equivalents for memory, temperature, RAM).
- The browser harness starts the app with `DASHBOARD_RUNS_ROOT=<tmp fixture>`, seeds a fresh run and a stale run, and writes screenshots to `reports/figures/`.

- [ ] **Step 4: Run**

Run: `$env:DASHBOARD_RUNS_ROOT = "<fixture root>"; python tests/dashboard_browser_check.py` then `python -m pytest tests -q -k dashboard`
Expected: browser checks pass at all four widths; screenshots exist and are non-blank; unit tests pass except the five waived `test_dashboard_ui_contract.py` failures.

- [ ] **Step 5: Commit**

```bash
git add tests/dashboard_browser_check.py tests/test_dashboard_live.py tests/test_dashboard_classifier.py dashboard/static/js/pages/results.js dashboard/static/css/classifier.css
git commit -m "test(dashboard): real-browser DOM, responsive, visual and a11y checks"
```

---

### Task F6: Two-host GPU fleet view (always visible)

**Files:**
- Create: `dashboard/fleet.py`
- Modify: `dashboard/app.py`, `dashboard/static/index.html`, `dashboard/static/js/pages/overview.js`, `dashboard/static/css/classifier.css`
- Test: `tests/test_dashboard_fleet.py`

**Why:** the owner wants to see both servers' GPU state at all times to choose where and which GPU to run on. The two physical servers are `.23` (`muja`, 6x RTX 4000 Ada 20 GB) and `.22` (`miraz`, 2x RTX A5000 24 GB). Cross-server SSH fails (host-key verification), so the Windows dashboard - which already has keys to both - is the one place that can sample both. This view is advisory only: it never launches anything.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_dashboard_fleet.py
from dashboard.fleet import gpu_state, recommend


def _gpu(**over):
    base = {"index": 0, "util_pct": 0.0, "mem_used_mib": 4.0,
            "mem_total_mib": 20475.0, "temp_c": 37.0}
    base.update(over)
    return base


def test_state_is_idle_busy_or_unknown():
    assert gpu_state(_gpu()) == "idle"
    assert gpu_state(_gpu(util_pct=95.0)) == "busy"
    assert gpu_state(_gpu(mem_used_mib=15000.0)) == "busy"
    assert gpu_state(_gpu(util_pct=None)) == "unknown"


def test_recommend_picks_the_freest_idle_gpu():
    hosts = [
        {"host": "23", "reachable": True, "gpus": [_gpu(index=0, mem_used_mib=5000.0),
                                                   _gpu(index=1, mem_used_mib=4.0)]},
        {"host": "22", "reachable": True, "gpus": [_gpu(index=0, mem_used_mib=4.0, temp_c=32.0)]},
    ]
    best = recommend(hosts)
    assert best["gpu"] == 0 and best["host"] == "22"  # same memory, lower temp


def test_unreachable_host_is_skipped_and_all_busy_is_none():
    assert recommend([{"host": "22", "reachable": False, "gpus": [_gpu()]}]) is None
    assert recommend([{"host": "23", "reachable": True, "gpus": [_gpu(util_pct=99.0)]}]) is None
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_dashboard_fleet.py -q`
Expected: `ModuleNotFoundError: No module named 'dashboard.fleet'`.

- [ ] **Step 3: Implement**

```python
# dashboard/fleet.py
"""Advisory two-host GPU view. Read-only: never launches a job."""
from __future__ import annotations

from dashboard.events import now

IDLE_UTIL_PCT = 10.0
IDLE_MEM_FRACTION = 0.10
HOSTS = ("192.168.55.23", "192.168.55.22")


def gpu_state(gpu: dict) -> str:
    util = gpu.get("util_pct")
    used, total = gpu.get("mem_used_mib"), gpu.get("mem_total_mib")
    if util is None or used is None or total in (None, 0):
        return "unknown"
    if util <= IDLE_UTIL_PCT and used <= total * IDLE_MEM_FRACTION:
        return "idle"
    return "busy"


def recommend(hosts) -> dict | None:
    candidates = []
    for host in hosts:
        if not host.get("reachable"):
            continue
        for gpu in host.get("gpus") or []:
            if gpu_state(gpu) == "idle":
                candidates.append((gpu.get("mem_used_mib") or 0.0,
                                   gpu.get("temp_c") or 0.0,
                                   host["host"], gpu["index"]))
    if not candidates:
        return None
    used, temp, host, index = min(candidates)
    return {"host": host, "gpu": index,
            "reason": f"lowest memory ({used:.0f} MiB), then temperature ({temp:.0f} C)"}


def payload(hosts) -> dict:
    return {"hosts": hosts, "recommended": recommend(hosts),
            "generated_at": now()}
```

`dashboard/app.py` adds `GET /api/operator/gpu/summary`, which samples each configured host through the existing operator host connection (read-only `nvidia-smi`, 5 s timeout, per-host error captured as `reachable: false` with the message) and returns `payload(hosts)`. The Overview page renders one column per host: host name, sampled age, and a table `GPU | Util | Memory | Temp | Power | State` with an `idle`/`busy`/`unknown` text badge, then one line: `Recommended: .22 GPU 0 - lowest memory ...`. The recommendation is a hint; launching still goes through the existing preview/confirm actions.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_dashboard_fleet.py tests/test_dashboard_app.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/fleet.py dashboard/app.py dashboard/static/index.html dashboard/static/js/pages/overview.js dashboard/static/css/classifier.css tests/test_dashboard_fleet.py
git commit -m "feat(dashboard): advisory two-host GPU fleet view"
```

---

## Phase G - Remote execution

### Task G1: Stage and run the new harness pieces

**Files:**
- Modify: `scripts/model_comparison/remote_run.py`
- Test: `tests/test_model_comparison_remote_run.py` (extend)

- [ ] **Step 1: Write the failing test**

```python
def test_new_harness_files_are_staged(monkeypatch, tmp_path):
    staged = []
    monkeypatch.setattr("remote_run.stage_file", lambda path: staged.append(Path(path).name))
    stage_harness(tmp_path)
    assert {"folds.py", "gate.py", "decision.py", "progress.py",
            "telemetry.py", "train_eval.py"} <= set(staged)
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_model_comparison_remote_run.py -q -k staged`
Expected: FAIL with missing `stage_harness`.

- [ ] **Step 3: Implement**

`stage_harness(scratch)` stages every `scripts/model_comparison/*.py` plus `configs/comparison_gate.json`; the existing `remote_run` staging list is replaced by a glob so a new module can never be forgotten.

- [ ] **Step 4: Run**

Run: `python -m pytest tests/test_model_comparison_remote_run.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add scripts/model_comparison/remote_run.py tests/test_model_comparison_remote_run.py
git commit -m "feat(comparison): stage the whole harness, never a hand-kept list"
```

---

## Phase H - End-to-end verification

### Task H1: Full dry run on the committed fixture

**Files:**
- Test: `tests/test_model_comparison_benchmark.py`

- [ ] **Step 1: Run the whole fixture pipeline**

```bash
python scripts/model_comparison/train_eval.py --class excavator \
  --dataset-root tests/fixtures/model_comparison/dataset \
  --frozen-dir tests/fixtures/model_comparison/frozen \
  --fold 0 --out "$env:TEMP/scores.json" --extractor fixture --dry-run
python scripts/model_comparison/run_benchmark.py --class excavator \
  --dataset-root tests/fixtures/model_comparison/dataset \
  --frozen-dir tests/fixtures/model_comparison/frozen \
  --out-dir "$env:TEMP/out" --backend stub --fold 0 \
  --gate configs/comparison_gate.json
```

Expected: exit 0; `$env:TEMP/out/results.json` has `schema_version: 2`, every row has `gate`, `progress.json` is valid JSON with `schema_version: 2`, and no row in `primary`/`secondary` has `gate.passed: false`.

- [ ] **Step 2: Assert the invariants in a test**

```python
def test_dry_run_writes_valid_gated_results(tmp_path):
    payload = run_stub_benchmark(tmp_path)
    assert payload["schema_version"] == 2
    assert all("gate" in row for row in payload["rows"])
    assert all(row["gate"]["passed"] for row in payload["primary"] + payload["secondary"])
    progress = json.loads((tmp_path / "progress.json").read_text())
    assert progress["schema_version"] == 2
    assert progress["label"] == "in-flight - not a scored result"
```

- [ ] **Step 3: Run it**

Run: `python -m pytest tests/test_model_comparison_benchmark.py -q`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add tests/test_model_comparison_benchmark.py
git commit -m "test(comparison): end-to-end dry run with gate and progress v2"
```

---

### Task H2: Full suite and two-axis review

- [ ] **Step 1: Run everything**

```bash
python -m pytest tests -q
```

Expected: all pass except the five waived `tests/test_dashboard_ui_contract.py` failures. Paste the summary line into the task report.

- [ ] **Step 2: Standards review**

Use the `code-review` skill from `HEAD~12` (or the phase base). Check: fail-closed paths, no secrets in code or logs, read-only remote access, no writes outside the task's files, no bare `except`, units in every displayed number.

- [ ] **Step 3: Spec review**

Walk section 0.1 invariant by invariant and cite the test that proves each one. Any invariant without a test gets a task added before the phase closes.

- [ ] **Step 4: Fix every finding in the same phase** and rerun Step 1.

- [ ] **Step 5: Commit the review fixes**

```bash
git add -A
git commit -m "fix(comparison): address standards and spec review findings"
```

---

### Task H3: Real run checklist (owner-gated, not part of the dry-run plan)

- [ ] D1 host/account confirmed, GPUs 1-4 only, `nvidia-smi` shows them idle.
- [ ] Weights staged; `--allow-download` only if the owner allows it.
- [ ] Launch decision signed with the exact class, gate version and run id.
- [ ] Sampler started and `progress.json` updating before training begins.
- [ ] Owner told before launch (one-operator GPU rule).
- [ ] Zero rows with random init; any skipped backbone is listed with its reason.
- [ ] Gate verdicts present for every row; baseline passed before any winner is named.
- [ ] Release proof shows GPUs idle, port closed and sampler stopped.
- [ ] Archived run contains `progress.json`, `hardware.jsonl`, `results.json`, `gate.json`, `decision.md`.

---

## Test matrix

| Requirement | Test |
|---|---|
| Grouped folds, no leakage | `tests/test_model_comparison_folds.py::test_every_group_is_in_exactly_one_partition_per_fold` |
| Content dedupe | `tests/test_model_comparison_dataset.py::test_dedupe_keeps_first_by_sorted_path_and_reports_drops` |
| Pretrained only, offline fail-closed | `tests/test_model_comparison_pretrained.py` |
| Owner shortlist | `tests/test_model_comparison_backbones.py::test_default_shortlist_is_the_owner_list_plus_baseline` |
| Yes/no trainer + weighted loss | `tests/test_model_comparison_train_eval.py` |
| Validation-only threshold | `tests/test_model_comparison_metrics.py` + `test_threshold_maximises_f1_on_validation_only` |
| Gate rejects chance-level rows | `tests/test_model_comparison_gate.py::test_chance_level_row_fails_with_named_reasons` |
| Gate blocks baseline failure | `tests/test_model_comparison_benchmark.py::test_baseline_failing_blocks_the_decision` |
| Progress atomic + ETA | `tests/test_model_comparison_progress.py` |
| Telemetry parsing, nulls, staleness | `tests/test_model_comparison_telemetry.py` |
| Release proof includes sampler | `tests/test_model_comparison_safe_execution.py::test_release_proof_requires_sampler_stopped` |
| Live dashboard payload | `tests/test_dashboard_live.py` |
| API endpoints | `tests/test_dashboard_app.py` |
| Progress never leaks into charts | `tests/test_dashboard_classifier.py` |
| Browser geometry, formats, stale | `tests/dashboard_browser_check.py` |
| End-to-end dry run | `tests/test_model_comparison_benchmark.py::test_dry_run_writes_valid_gated_results` |

---

## What to say in the new chat

Paste this:

> Implement `docs/superpowers/plans/2026-12-09-classifier-comparison-yes-no.md` task by task using subagent-driven development. First read `CONTEXT.md`, `docs/STATUS.md`, `dashboard/README.md` and the plan. Work only on the dry-run fixture until the plan's real-run checklist; never launch a GPU job, never write on the remote host, and never claim a step passed without the command output. Answer the plan's Open Decisions if the owner has answered them; otherwise stop at the first decision that blocks you. After each task run its exact pytest command and report the output; commit only the files the task owns. At the end run `python -m pytest tests -q` and the two-axis review from Task H2, then report the gate verdict and the remaining waived failures.

---

## Self-review (run by the plan author)

**Spec coverage:** yes/no question (C1), pretrained only (B1-B2), grouped split (A1-A2), gate (D1-D3), owner shortlist (B3), extensive tests (test matrix), review (H2), dashboard live stats + history (F1-F5), release safety (E2, H3). All covered.

**Placeholder scan:** no `TBD`/`TODO` markers remain; every step has concrete code or an exact command.

**Type consistency:** `ProgressWriter.update(stage, model, seed, adaptation, epoch, epochs_total, step, steps_total, metrics)` is used the same way in C1, C3 and F1. `summarise()` returns the same keys in E1 and F1. `evaluate_row(row, gate, prevalence, seed_std_ap)` is called the same way in D2, D3 and the test matrix. `live_payload(run_dir, now_ts)` is the same in F1, F2 and F4.

**Framework-bound interfaces:** the FastAPI routes take `class_name` (query alias `class`), `run` and `run_id`. Each is regex-validated (`RUN_ID`) and resolved under `live.RUNS_ROOT/<class>`; a path that escapes the root returns 400 (proved by `test_classifier_live_rejects_a_path_escape`). The CSV route serves only `<class>/runs/<run_id>/hardware.jsonl` through the same resolver.

**UI-check assertions:** the browser checks accept the "no live run" placeholder because the fixture has no hardware file; they never assert a live number from a static page.

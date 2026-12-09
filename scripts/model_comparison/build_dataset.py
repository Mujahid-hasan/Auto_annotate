#!/usr/bin/env python3
"""Ticket #12: build the frozen grouped split and model-independent negatives.

Reads a conventional per-class crop dataset (one folder per class, each with
``annotations.json``, ``classes.txt`` and ``crops/``) and writes two artifacts:

  split_manifest.json  one frozen site/camera-grouped train/val/test split,
                       its id, group ids and reconciled box counts
  negative_set.json    the plain model-independent negative rule at seed 1337

The class and dataset root are arguments; no class name is hardcoded. Nothing
here uses a GPU, a network or the production box. ``--dry-run`` emits the same
local artifacts and states explicitly that no remote writes occur.

Exit 2 with a message on stderr on any integrity failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable
from pathlib import Path

from folds import FoldError, assign_folds

SCHEMA_VERSION = 1
SEED = 1337
NEG_PER_POS = 1.5
SPLITS = ("train", "val", "test")
STATUSES = ("good", "bad", "unjudged")
RULE = "plain: other-class good boxes at 1.5x positives + all target-class bad labels"


class BuildError(Exception):
    """Integrity failure in the input dataset or arguments."""


def canonical(data: object) -> str:
    """Stable serialization: sorted keys, compact separators, one trailing LF."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def class_folders(dataset_root: Path) -> list[Path]:
    if not dataset_root.is_dir():
        raise BuildError(f"dataset root is not a directory: {dataset_root}")
    folders = sorted(p for p in dataset_root.iterdir() if p.is_dir())
    if not folders:
        raise BuildError(f"dataset root has no class folders: {dataset_root}")
    return folders


def load_boxes(folder: Path) -> tuple[list[dict], list[dict]]:
    """Load one class folder, separating judged boxes from excluded unjudged ones.

    The folder name is authoritative for the class. Only ``good`` and ``bad``
    verdicts are ever returned as data; ``unjudged`` is counted for the audit
    trail and otherwise discarded, so it cannot influence the split or identity.
    """
    cls = folder.name
    classes_txt = folder / "classes.txt"
    if not classes_txt.is_file():
        raise BuildError(f"missing classes.txt in {folder}")
    names = [line.strip() for line in classes_txt.read_text(encoding="utf-8").splitlines()]
    names = [name for name in names if name]
    if not names or names[0] != cls:
        raise BuildError(f"classes.txt in {folder} does not name class {cls!r}: {names}")
    annotations = folder / "annotations.json"
    if not annotations.is_file():
        raise BuildError(f"missing annotations.json in {folder}")
    try:
        entries = json.loads(annotations.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"cannot read annotations.json in {folder}: {exc}") from exc
    if not isinstance(entries, list):
        raise BuildError(f"annotations.json in {folder} is not a list")

    boxes: list[dict] = []
    unjudged: list[dict] = []
    for entry in entries:
        for box in entry["boxes"]:
            status = box.get("status")
            if status not in STATUSES:
                raise BuildError(f"unknown status {status!r} in {folder}")
            if status == "unjudged":
                unjudged.append({"key": box["key"], "class": cls})
                continue
            boxes.append({
                "key": box["key"],
                "class": box["class"],
                "status": status,
                "group": entry["group"],
                "source": entry["source"],
                "image": entry["image"],
                "box_xyxy": box["box_xyxy"],
            })
    return boxes, unjudged


def dataset_fingerprint(dataset_root: Path, folders: list[Path], boxes: list[dict]) -> str:
    """Hash only judged data over canonical LF bytes; order-independent.

    Two rules matter here. ``unjudged`` must not enter the dataset identity at
    all — only judged boxes and ``crops/{good,bad}`` bytes contribute. And
    ``.gitattributes`` uses ``text=auto``, so text can be checked out as CRLF on
    Windows and LF elsewhere; normalising before hashing keeps the split id
    identical on both checkouts, as ``stage_split.py`` already does.
    """
    rows: list[str] = []
    for folder in sorted(folders):
        classes_txt = folder / "classes.txt"
        rel = classes_txt.relative_to(dataset_root).as_posix()
        canonical_bytes = classes_txt.read_bytes().replace(b"\r\n", b"\n")
        rows.append(f"{rel}  {hashlib.sha256(canonical_bytes).hexdigest()}")
        for status in ("good", "bad"):
            crop_root = folder / "crops" / status
            if not crop_root.is_dir():
                continue
            for path in sorted(crop_root.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(dataset_root).as_posix()
                canonical_bytes = path.read_bytes().replace(b"\r\n", b"\n")
                rows.append(f"{rel}  {hashlib.sha256(canonical_bytes).hexdigest()}")
    for box in boxes:
        rows.append("box|" + json.dumps(
            box, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ))
    return digest("\n".join(sorted(rows)))


def assign_groups(groups: set[str], cls: str) -> dict[str, str]:
    """One frozen split: whole groups, never split across train/val/test."""
    if len(groups) < 3:
        raise BuildError(f"need at least 3 site/camera groups for a split, got {len(groups)}")
    ranked = sorted(groups, key=lambda g: digest(f"split|{SEED}|{cls}|{g}"))
    n = len(ranked)
    n_val = max(1, round(n * 0.15))
    n_test = max(1, round(n * 0.15))
    n_train = n - n_val - n_test
    if n_train < 1:
        raise BuildError(f"not enough groups to fill train/val/test: {n}")
    assignment: dict[str, str] = {}
    for group in ranked[:n_train]:
        assignment[group] = "train"
    for group in ranked[n_train:n_train + n_val]:
        assignment[group] = "val"
    for group in ranked[n_train + n_val:]:
        assignment[group] = "test"
    return assignment


def dedupe_by_content(paths: Iterable[str | Path]) -> tuple[list[Path], list[dict]]:
    """Drop byte-identical crops; the first sorted path wins. Returns (kept, dropped)."""
    kept, dropped, seen = [], [], {}
    for path in sorted((Path(p) for p in paths), key=lambda p: str(p)):
        try:
            content = path.read_bytes()
        except OSError as exc:
            raise BuildError(f"cannot read crop for dedupe: {path}: {exc}") from exc
        digest_hex = hashlib.sha256(content).hexdigest()
        if digest_hex in seen:
            dropped.append({"path": str(path), "sha256": digest_hex,
                            "kept": seen[digest_hex]})
            continue
        seen[digest_hex] = str(path)
        kept.append(path)
    return kept, dropped


def attach_folds(manifest: dict, k: int = 5) -> dict:
    """Add the grouped folds and a compatibility mirror of fold 0.

    Accepts both manifest shapes: top-level ``groups`` or the frozen
    ``splits.{train,val,test}.groups``.

    The top-level ``train``/``val``/``test`` keys are only a compatibility view
    of fold 0. Once folds exist, fold selection is authoritative (see
    ``run_benchmark.load_frozen``, which records the selected fold as
    ``fold_id``), and the base ``splits`` are merely the pre-fold assignment.
    Each stored fold carries its partitions under ``{part}_groups``; the short
    ``{part}`` alias exists only for the plan's compatibility test.
    """
    groups = manifest.get("groups")
    if not groups:
        splits = manifest.get("splits") or {}
        groups = sorted({
            group
            for part in ("train", "val", "test")
            for group in (splits.get(part) or {}).get("groups", [])
        })
    folds = assign_folds(groups, k)
    for fold in folds:
        for name in ("train", "val", "test"):
            fold[name] = fold[f"{name}_groups"]
    manifest["folds"] = folds
    manifest["fold_id"] = "fold-0"
    for name in ("train", "val", "test"):
        manifest[name] = folds[0][f"{name}_groups"]
    return manifest


def build(dataset_root: Path, cls: str, out_dir: Path, *, dedupe: bool = False,
          folds_k: int = 0) -> dict:
    folders = class_folders(dataset_root)
    if cls not in {folder.name for folder in folders}:
        raise BuildError(f"class {cls!r} not found under {dataset_root}")
    loaded = [load_boxes(folder) for folder in folders]
    all_boxes = [box for boxes, _ in loaded for box in boxes]
    unjudged_boxes = [item for _, items in loaded for item in items]
    groups = {box["group"] for box in all_boxes}
    assignment = assign_groups(groups, cls)
    fingerprint = dataset_fingerprint(dataset_root, folders, all_boxes)

    target = [box for box in all_boxes if box["class"] == cls]
    counts = {
        split: {
            "groups": sorted(g for g, s in assignment.items() if s == split),
            "positives": 0,
            "bad": 0,
            "other_class_negatives": 0,
        }
        for split in SPLITS
    }
    for box in target:
        counts[assignment[box["group"]]][{"good": "positives", "bad": "bad"}[box["status"]]] += 1

    n_pos = sum(s["positives"] for s in counts.values())
    n_bad = sum(s["bad"] for s in counts.values())
    n_unjudged = len(unjudged_boxes)
    by_class = {
        folder.name: sum(box["class"] == folder.name for box in unjudged_boxes)
        for folder in folders
    }
    other_candidates = [
        box for box in all_boxes if box["class"] != cls and box["status"] == "good"
    ]
    n_requested_others = int(NEG_PER_POS * n_pos)
    # Hash ordering on the frozen key is stable across Python versions and
    # machines: the same seed always picks the same other-class boxes.
    selected_others = sorted(
        other_candidates,
        key=lambda box: digest(f"negative|{SEED}|{cls}|{box['key']}"),
    )[:n_requested_others]
    for box in selected_others:
        counts[assignment[box["group"]]]["other_class_negatives"] += 1
    bad_boxes = [box for box in target if box["status"] == "bad"]
    negative_boxes = sorted(
        (
            {**box, "split": assignment[box["group"]]}
            for box in [*selected_others, *bad_boxes]
        ),
        key=lambda box: box["key"],
    )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "class": cls,
        "dataset_fingerprint": fingerprint,
        "seed": SEED,
        "rule": RULE,
        "splits": counts,
        "excluded": {"unjudged": n_unjudged, "by_class": by_class},
        "totals": {
            "positives": n_pos,
            "bad": n_bad,
            "other_class_candidates": len(other_candidates),
            "selected_other_class_negatives": len(selected_others),
        },
    }
    manifest["split_id"] = digest(canonical(
        {"class": cls, "dataset_fingerprint": fingerprint, "seed": SEED,
         "splits": {split: counts[split]["groups"] for split in SPLITS}}
    ))

    # Both integrations are opt-in: with the flags off the default artifacts
    # stay byte-identical to the committed frozen ones.
    if dedupe:
        crop_paths = [
            path
            for folder in folders
            for status in ("good", "bad")
            if (folder / "crops" / status).is_dir()
            for path in (folder / "crops" / status).rglob("*")
            if path.is_file()
        ]
        kept, dropped = dedupe_by_content(crop_paths)
        manifest["dedupe"] = {"kept": len(kept), "dropped": dropped}
    if folds_k:
        try:
            attach_folds(manifest, folds_k)
        except FoldError as exc:
            raise BuildError(f"cannot attach folds: {exc}") from exc

    negative_set = {
        "schema_version": SCHEMA_VERSION,
        "class": cls,
        "seed": SEED,
        "rule": RULE,
        "positives": n_pos,
        "requested_other_class_negatives": n_requested_others,
        "selected_other_class_negatives": len(selected_others),
        "bad_labels": n_bad,
        "boxes": negative_boxes,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "split_manifest.json").write_text(canonical(manifest), encoding="utf-8", newline="\n")
    (out_dir / "negative_set.json").write_text(canonical(negative_set), encoding="utf-8", newline="\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", required=True, help="target class folder name")
    parser.add_argument("--dataset-root", required=True, type=Path, help="parent of the class folders")
    parser.add_argument("--out-dir", required=True, type=Path, help="local artifact directory")
    parser.add_argument("--dry-run", action="store_true", help="local artifacts only; no GPU/network/remote writes")
    parser.add_argument("--dedupe", action="store_true",
                        help="also report byte-identical crop files (content-addressed); off by default")
    parser.add_argument("--folds", type=int, default=0, metavar="K",
                        help="also attach K grouped folds to the manifest; 0 (default) leaves it unchanged")
    args = parser.parse_args(argv)
    cls = getattr(args, "class")
    try:
        manifest = build(args.dataset_root, cls, args.out_dir,
                         dedupe=args.dedupe, folds_k=args.folds)
    except (BuildError, KeyError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"class={manifest['class']} split_id={manifest['split_id']} "
          f"positives={manifest['totals']['positives']} bad={manifest['totals']['bad']} "
          f"unjudged_excluded={manifest['excluded']['unjudged']}")
    if args.dry_run:
        print("[dry-run] local artifacts only; no GPU, no network, no remote writes")
    print(f"wrote {args.out_dir / 'split_manifest.json'}")
    print(f"wrote {args.out_dir / 'negative_set.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

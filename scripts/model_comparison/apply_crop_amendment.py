#!/usr/bin/env python3
"""Ticket #18 — document an owner-authorised crop partition amendment.

The 2,572 boxes whose crops were lost to basename collisions cannot be scored.
Owner decision (2026-11-26): score the resolvable boxes and disclose the loss.
This CLI does NOT weaken ``score_real.py``'s fail-closed gate. It derives a new,
explicitly amended frozen/dataset pair under a scratch folder:

  * every unresolvable box is removed from both the frozen negative set and the
    normalised annotations;
  * the frozen manifest counts are reduced only by the boxes actually removed;
  * crop files are re-keyed to the surviving annotation order, so the crop that
    belonged to a surviving key is the crop it keeps;
  * an amendment record names every removed key, its split and its role, plus
    SHA-256 hashes of the source artifacts.

The original frozen artifacts and crops are never modified. The amended pair is
verified with the same ``build_crop_index`` / ``build_partitions`` functions the
scorer uses; the test split must be untouched and zero crops may remain missing.
Exit 2 with a message on stderr on any failure.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from score_real import (
    SPLITS,
    atomic_write_json,
    build_crop_index,
    build_partitions,
    load_frozen,
    now_iso,
)

ROLES = ("positive", "bad", "other_class_negatives")


class AmendmentError(Exception):
    """The amendment cannot be built or verified; nothing may be scored."""


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AmendmentError(f"cannot read {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def classify(manifest: dict, partitions: dict, negatives: list[dict],
             missing: list[dict], cls: str) -> list[dict]:
    """Attach a role to every missing key using the frozen partition order."""
    boxes_by_key = {box["key"]: box for box in negatives}
    detailed: list[dict] = []
    for item in missing:
        split, key = item["split"], item["key"]
        part = partitions[split]
        n_pos = manifest["splits"][split]["positives"]
        if key in part["keys"][:n_pos]:
            role = "positive"
        else:
            box = boxes_by_key.get(key)
            if box is None:
                raise AmendmentError(f"missing key {key!r} is not a frozen negative")
            role = "bad" if box.get("class") == cls else "other_class_negatives"
        detailed.append({"split": split, "key": key, "role": role})
    return detailed


def amend(args) -> int:
    cls = args.class_name
    source_frozen = Path(args.frozen_dir)
    source_dataset = Path(args.dataset_root)
    out_frozen = Path(args.out_frozen)
    out_dataset = Path(args.out_dataset)
    manifest, negatives = load_frozen(source_frozen, cls)
    if manifest.get("split_id") != args.expected_split_id:
        raise AmendmentError(
            f"frozen split_id {manifest.get('split_id')!r} does not match the "
            f"announced split {args.expected_split_id!r}; refused")

    crop_index = build_crop_index(source_dataset)
    partitions, missing = build_partitions(
        manifest, negatives, crop_index, cls, source_dataset)
    if not missing:
        raise AmendmentError("the source partition has no missing crops; no amendment needed")
    if any(item["split"] == "test" for item in missing):
        raise AmendmentError(
            "the test partition has unresolvable crops; this amendment would "
            "change the held-out set and is refused")

    removed = classify(manifest, partitions, negatives, missing, cls)
    missing_pairs = {(item["split"], item["key"]) for item in removed}
    key_split = {key: split for split in SPLITS for key in partitions[split]["keys"]}
    counts = Counter((item["split"], item["role"]) for item in removed)

    amended_manifest = copy.deepcopy(manifest)
    amendment = {
        "schema_version": 1,
        "class": cls,
        "generated_at": now_iso(),
        "reason": ("owner decision 2026-11-26: score available crops and disclose "
                   "the train/val shortfall; unresolvable boxes removed explicitly"),
        "source_split_id": manifest["split_id"],
        "source_dataset_fingerprint": manifest.get("dataset_fingerprint"),
        "source_manifest_sha256": sha256_file(source_frozen / "split_manifest.json"),
        "source_negative_set_sha256": sha256_file(source_frozen / "negative_set.json"),
        "removed_total": len(removed),
        "removed_by_split": dict(Counter(item["split"] for item in removed)),
        "removed_by_role": dict(Counter(item["role"] for item in removed)),
        "removed_by_split_and_role": {
            f"{split}|{role}": count for (split, role), count in sorted(counts.items())
        },
        "test_partition_changed": False,
        "removed_keys": removed,
        "verification": "pending",
    }
    manifest_key = {"positive": "positives", "bad": "bad",
                    "other_class_negatives": "other_class_negatives"}
    for split in SPLITS:
        part = amended_manifest["splits"][split]
        for role in ROLES:
            part[manifest_key[role]] -= counts[(split, role)]
        if part["positives"] < 1 or part["bad"] < 0 or part["other_class_negatives"] < 0:
            raise AmendmentError(f"{split} counts went negative after the amendment")
    # Keep the source split id and fingerprint: the dataset did not change, the
    # usable partition did. The amendment record carries the provenance.
    amended_manifest["amendment"] = {
        "reason": amendment["reason"],
        "generated_at": amendment["generated_at"],
        "removed_total": amendment["removed_total"],
        "removed_by_split": amendment["removed_by_split"],
        "record": "amendment_record.json",
    }

    amended_negatives = read_json(source_frozen / "negative_set.json")
    amended_negatives["boxes"] = [
        box for box in amended_negatives["boxes"]
        if (box.get("split"), box["key"]) not in missing_pairs
    ]

    # Rebuild the normalised dataset with only surviving boxes. The original
    # crop index decides which file belongs to which key; re-keying by the new
    # annotation order preserves that association exactly. Build in sibling
    # folders and publish only after verification, so a failure cannot leave a
    # half-written dataset or a mismatched manifest/negative-set pair.
    if out_dataset.exists() or out_frozen.exists():
        raise AmendmentError("an output dataset or frozen folder already exists")
    work_dataset = out_dataset.with_name(out_dataset.name + ".building")
    work_frozen = out_frozen.with_name(out_frozen.name + ".building")
    if work_dataset.exists() or work_frozen.exists():
        raise AmendmentError("stale amendment build folders exist")
    try:
        work_dataset.mkdir(parents=True)
        work_frozen.mkdir(parents=True)
        for folder in sorted(p for p in source_dataset.iterdir() if p.is_dir()):
            annotations_path = folder / "annotations.json"
            if not annotations_path.is_file():
                continue
            entries = read_json(annotations_path)
            if not isinstance(entries, list):
                raise AmendmentError(f"{annotations_path} is not a JSON list")
            kept: list[dict] = []
            grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
            for entry in entries:
                clone = copy.deepcopy(entry)
                clone["boxes"] = []
                stem = Path(entry.get("image", "unknown")).stem
                for box in entry.get("boxes", []):
                    if (key_split.get(box["key"]), box["key"]) in missing_pairs:
                        continue
                    clone["boxes"].append(box)
                    if box.get("status") in ("good", "bad"):
                        grouped[(box["status"], stem)].append(box["key"])
                kept.append(clone)
            target = work_dataset / folder.name
            target.mkdir()
            (target / "annotations.json").write_text(
                json.dumps(kept, sort_keys=True, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8")
            classes = folder / "classes.txt"
            if classes.is_file():
                shutil.copy2(classes, target / "classes.txt")
            for (status, stem), keys in grouped.items():
                crop_dir = target / "crops" / status
                crop_dir.mkdir(parents=True, exist_ok=True)
                for position, key in enumerate(keys):
                    source = crop_index.get(key)
                    if source is None or not source.is_file():
                        raise AmendmentError(f"surviving key {key!r} has no source crop")
                    destination = crop_dir / f"{stem}__{position:06d}.jpg"
                    shutil.copy2(source, destination)

        (work_frozen / "split_manifest.json").write_text(
            json.dumps(amended_manifest, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")), encoding="utf-8")
        (work_frozen / "negative_set.json").write_text(
            json.dumps(amended_negatives, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":")), encoding="utf-8")

        verify_manifest, verify_negatives = load_frozen(work_frozen, cls)
        verify_index = build_crop_index(work_dataset)
        verify_partitions, verify_missing = build_partitions(
            verify_manifest, verify_negatives, verify_index, cls, work_dataset)
        if verify_missing:
            raise AmendmentError(
                f"amended partition still has {len(verify_missing)} missing crops")
        for split in SPLITS:
            declared = verify_manifest["splits"][split]
            expected = (declared["positives"] + declared["bad"]
                        + declared["other_class_negatives"])
            if verify_partitions[split]["n"] != expected:
                raise AmendmentError(
                    f"{split} amended partition has {verify_partitions[split]['n']} "
                    f"rows but declares {expected}")
            if sum(verify_partitions[split]["labels"]) != declared["positives"]:
                raise AmendmentError(f"{split} amended positives disagree with the manifest")
        source_test, amended_test = partitions["test"], verify_partitions["test"]
        test_unchanged = (
            source_test["keys"] == amended_test["keys"]
            and source_test["labels"] == amended_test["labels"]
            and source_test["groups"] == amended_test["groups"])
        if not test_unchanged:
            raise AmendmentError("the test partition changed; refusing to publish")
        amendment["test_partition_changed"] = not test_unchanged
        amendment["verification"] = {
            "status": "verified",
            "missing_crops": 0,
            "test_partition_identical": test_unchanged,
            "rows": {split: verify_partitions[split]["n"] for split in SPLITS},
        }
        atomic_write_json(work_frozen / "amendment_record.json", amendment)
        os.replace(work_frozen, out_frozen)
        os.replace(work_dataset, out_dataset)
    finally:
        shutil.rmtree(work_frozen, ignore_errors=True)
        shutil.rmtree(work_dataset, ignore_errors=True)
    atomic_write_json(Path(args.amendment_out), amendment)
    print(f"amended {len(removed)} boxes (train={counts[('train', 'positive')] + counts[('train', 'bad')] + counts[('train', 'other_class_negatives')]}, "
          f"val={counts[('val', 'positive')] + counts[('val', 'bad')] + counts[('val', 'other_class_negatives')]}); "
          f"test unchanged; verification: 0 missing crops")
    print(f"wrote {out_frozen / 'amendment_record.json'}")
    print(f"wrote {out_dataset}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", dest="class_name", required=True)
    parser.add_argument("--frozen-dir", required=True, type=Path)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--out-frozen", required=True, type=Path)
    parser.add_argument("--out-dataset", required=True, type=Path)
    parser.add_argument("--amendment-out", required=True, type=Path)
    parser.add_argument("--expected-split-id", required=True)
    args = parser.parse_args(argv)
    try:
        return amend(args)
    except (AmendmentError, KeyError, OSError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Integrity preflight for a class's scoring set (class from config/CLI).

Read-only against the dataset. It answers one question before anything is
staged or sent to a model: which boxes may be scored, which must be dropped,
and does every eligible box resolve to exactly one crop file?

Identity rules (from docs/verification/PHASE-0-PLAN.md):
  * a box is (image path, positional index in that image's `boxes` array);
  * never the crop filename, never the `key` suffix (`#0` for all boxes);
  * status is read from annotations.json, never inferred from a folder name;
  * a crop path claimed by two boxes is excluded, both boxes, by identity.

Output goes to reports/<experiment>/<class>/preflight.json (outside the dataset).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

STATUS_GOOD = "good"
STATUS_BAD = "bad"
STATUS_UNJUDGED = "unjudged"
ALLOWED_STATUSES = (STATUS_GOOD, STATUS_BAD, STATUS_UNJUDGED)
SCORED_STATUSES = (STATUS_GOOD, STATUS_BAD)

REASON_COLLISION = "crop_path_collision"
REASON_UNJUDGED = "unjudged"
REASON_DESIGN_SET = "design_set"
REASON_ORDER = (REASON_COLLISION, REASON_UNJUDGED, REASON_DESIGN_SET)


class IntegrityError(RuntimeError):
    """Raised when the data cannot be reconciled. Never caught silently."""


def box_id_for(image: str, index: int) -> str:
    """Stable identity for one detector output."""
    return f"{image}::{index}"


@dataclass(frozen=True)
class Box:
    """One detector output, identified by image path and positional index."""

    image: str
    index: int
    status: str
    cls: str

    @property
    def stem(self) -> str:
        return PurePosixPath(self.image).stem

    @property
    def crop_rel(self) -> str:
        """<status>/<class>/<image-stem>__<box-index>.jpg, relative to crops/.

        The status comes from annotations.json. It is never guessed from a
        directory name, and it is part of the path only because that is how the
        export laid the files out.
        """
        return f"{self.status}/{self.cls}/{self.stem}__{self.index}.jpg"

    @property
    def crop_display(self) -> str:
        return f"crops/{self.crop_rel}"

    @property
    def box_id(self) -> str:
        return box_id_for(self.image, self.index)


@dataclass(frozen=True)
class ExcludedBox:
    box: Box
    reasons: tuple[str, ...]


@dataclass
class Partition:
    eligible: list[Box]
    excluded: list[ExcludedBox]
    collisions: dict[str, list[Box]]

    def counts(self) -> dict:
        by_reason = Counter(
            reason for item in self.excluded for reason in item.reasons
        )
        return {
            "total": len(self.eligible) + len(self.excluded),
            "eligible": len(self.eligible),
            "eligible_good": sum(
                1 for b in self.eligible if b.status == STATUS_GOOD
            ),
            "eligible_bad": sum(
                1 for b in self.eligible if b.status == STATUS_BAD
            ),
            "excluded": len(self.excluded),
            "excluded_by_reason": dict(by_reason),
        }


def load_boxes(entries: list[dict]) -> list[Box]:
    """Turn annotations.json entries into one Box per box, in file order."""
    boxes: list[Box] = []
    for entry in entries:
        image = entry["image"]
        for index, raw in enumerate(entry.get("boxes", [])):
            status = raw.get("status")
            if status not in ALLOWED_STATUSES:
                raise ValueError(
                    f"unknown status {status!r} for {image} box {index}; "
                    f"expected one of {ALLOWED_STATUSES}"
                )
            cls = raw.get("class")
            if not cls:
                raise ValueError(f"missing class for {image} box {index}")
            boxes.append(Box(image=image, index=index, status=status, cls=cls))
    return boxes


def claims_by_crop_path(boxes: list[Box]) -> dict[str, list[Box]]:
    """Every crop path, with every box that claims it."""
    claims: dict[str, list[Box]] = defaultdict(list)
    for box in boxes:
        claims[box.crop_rel].append(box)
    return dict(claims)


def collision_paths(boxes: list[Box]) -> dict[str, list[Box]]:
    """Crop paths claimed by more than one box."""
    return {
        path: group
        for path, group in claims_by_crop_path(boxes).items()
        if len(group) > 1
    }


def validate_spent(boxes: list[Box], spent_ids: set[str]) -> None:
    known = {box.box_id for box in boxes}
    unknown = sorted(spent_ids - known)
    if unknown:
        raise ValueError(
            f"design set contains {len(unknown)} id(s) that are not a known box: "
            f"{unknown[:5]}"
        )


def partition_boxes(
    boxes: list[Box], spent_ids: set[str] | frozenset[str] = frozenset()
) -> Partition:
    """Split boxes into scorable and excluded, with every exclusion reason."""
    spent = set(spent_ids)
    validate_spent(boxes, spent)
    collisions = collision_paths(boxes)

    eligible: list[Box] = []
    excluded: list[ExcludedBox] = []
    for box in boxes:
        reasons: list[str] = []
        if box.crop_rel in collisions:
            reasons.append(REASON_COLLISION)
        if box.status not in SCORED_STATUSES:
            reasons.append(REASON_UNJUDGED)
        if box.box_id in spent:
            reasons.append(REASON_DESIGN_SET)
        if reasons:
            excluded.append(ExcludedBox(box, tuple(reasons)))
        else:
            eligible.append(box)

    # A design crop must come from the pool that would otherwise be scored.
    already_excluded = [
        item for item in excluded
        if item.box.box_id in spent
        and any(reason != REASON_DESIGN_SET for reason in item.reasons)
    ]
    if already_excluded:
        ids = [item.box.box_id for item in already_excluded]
        raise ValueError(
            f"design set contains {len(ids)} box(es) that are already excluded "
            f"for another reason: {ids[:5]}"
        )

    return Partition(eligible=eligible, excluded=excluded, collisions=collisions)


def assert_unique_crop_paths(boxes: list[Box]) -> None:
    """Fail loudly if two boxes resolve to the same crop."""
    for path, group in claims_by_crop_path(boxes).items():
        if len(group) > 1:
            raise IntegrityError(
                f"two boxes resolve to the same crop: {path} "
                f"<- {group[0].box_id} and {group[1].box_id}"
            )


def load_spent(path: Path) -> set[str]:
    """Read a design-set file: box-id strings or {image, box_index} objects."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if not isinstance(data.get("crops"), list):
            raise ValueError(
                f"design-set file must be a list or an object with a 'crops' "
                f"list: {path}"
            )
        entries = data["crops"]
    elif isinstance(data, list):
        entries = data
    else:
        raise ValueError(
            f"design-set file must be a list or an object with a 'crops' "
            f"list: {path}"
        )

    spent: set[str] = set()
    for item in entries:
        if isinstance(item, str):
            spent.add(item)
        elif isinstance(item, dict) and "image" in item and "box_index" in item:
            spent.add(box_id_for(item["image"], item["box_index"]))
        else:
            raise ValueError(f"malformed design-set entry: {item!r}")
    return spent


def unclaimed_crop_files(crops_dir: Path, boxes: list[Box]) -> list[str]:
    claimed = {box.crop_rel for box in boxes}
    on_disk = {
        path.relative_to(crops_dir).as_posix()
        for path in crops_dir.rglob("*.jpg")
        if path.is_file()
    }
    return sorted(on_disk - claimed)


def box_record(box: Box) -> dict:
    return {
        "box_id": box.box_id,
        "image": box.image,
        "box_index": box.index,
        "status": box.status,
        "crop": box.crop_display,
    }


def build_report(
    annotations: Path,
    crops_dir: Path,
    boxes: list[Box],
    partition: Partition,
    unclaimed: list[str],
) -> dict:
    counts = partition.counts()
    counts["distinct_crop_paths_all"] = len({b.crop_rel for b in boxes})
    counts["distinct_crop_paths_eligible"] = len(
        {b.crop_rel for b in partition.eligible}
    )
    return {
        "annotations": str(annotations),
        "crops_dir": str(crops_dir),
        "counts": counts,
        "collisions": {
            "paths": len(partition.collisions),
            "boxes": sum(len(group) for group in partition.collisions.values()),
            "detail": [
                {
                    "crop": path,
                    "boxes": [
                        {"box_id": b.box_id, "status": b.status} for b in group
                    ],
                }
                for path, group in sorted(partition.collisions.items())
            ],
        },
        "unclaimed_crop_files": unclaimed,
        "exclusions": [
            {**box_record(item.box), "reasons": list(item.reasons)}
            for item in partition.excluded
        ],
        "eligible": [box_record(box) for box in partition.eligible],
    }


def print_summary(report: dict, out: Path | None) -> None:
    counts = report["counts"]
    by_reason = counts["excluded_by_reason"]
    collisions = report["collisions"]

    print("=== Integrity preflight ===")
    print(f"annotations : {report['annotations']}")
    print(f"crops dir   : {report['crops_dir']}")
    print()
    print(f"total boxes         : {counts['total']:>6}")
    print(f"excluded            : {counts['excluded']:>6}")
    for reason in REASON_ORDER:
        if reason in by_reason:
            print(f"  {reason:<19}: {by_reason[reason]:>4}")
    print(
        f"eligible            : {counts['eligible']:>6}   "
        f"(good {counts['eligible_good']} / bad {counts['eligible_bad']})"
    )
    print(
        f"distinct crop paths : {counts['distinct_crop_paths_all']:>6}   "
        f"(all boxes)"
    )
    print(
        f"eligible crop paths : {counts['distinct_crop_paths_eligible']:>6}"
    )
    print(
        f"collisions          : {collisions['paths']:>6} paths, "
        f"{collisions['boxes']} boxes"
    )
    print(f"unclaimed crop files: {len(report['unclaimed_crop_files']):>6}")
    if out is not None:
        print(f"wrote {out}")
    print()
    print("OK: every eligible box resolves to exactly one distinct crop file.")


def main(argv: list[str] | None = None) -> int:
    import pipeline

    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("--annotations", type=Path, default=None,
                        help="default: <dataset>/annotations.json from config")
    parser.add_argument("--crops-dir", type=Path, default=None,
                        help="default: <dataset>/crops from config")
    parser.add_argument("--design-set", "--spent", dest="design_set", type=Path,
                        default=None,
                        help="optional design-set file (spent crops)")
    parser.add_argument("--out", type=Path, default=None,
                        help="default: <out-dir>/preflight.json")
    parser.add_argument("--no-write", action="store_true",
                        help="print only; do not write the JSON report")
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    if args.annotations is None:
        args.annotations = ctx.dataset_dir / "annotations.json"
    if args.crops_dir is None:
        args.crops_dir = ctx.dataset_dir / "crops"
    if args.out is None:
        args.out = ctx.out_dir / "preflight.json"

    entries = json.loads(args.annotations.read_text(encoding="utf-8"))
    boxes = load_boxes(entries)
    spent = load_spent(args.design_set) if args.design_set else set()

    partition = partition_boxes(boxes, spent)
    assert_unique_crop_paths(partition.eligible)

    missing = [
        box for box in partition.eligible
        if not (args.crops_dir / box.crop_rel).is_file()
    ]
    if missing:
        raise IntegrityError(
            f"{len(missing)} eligible box(es) have no crop file; first 5: "
            f"{[box.box_id for box in missing[:5]]}"
        )

    unclaimed = unclaimed_crop_files(args.crops_dir, boxes)
    report = build_report(
        args.annotations, args.crops_dir, boxes, partition, unclaimed
    )

    out = None if args.no_write else args.out
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print_summary(report, out)
    if unclaimed:
        print(
            f"WARNING: {len(unclaimed)} crop file(s) on disk are claimed by no box; "
            f"first 5: {unclaimed[:5]}"
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IntegrityError, ValueError) as exc:
        print(f"INTEGRITY FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1)

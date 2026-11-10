#!/usr/bin/env python3
"""Staging + 75/25 image-level split for the confirmation flow (ticket 07).

Consumes the COMMITTED artifacts of tickets 04 and 05 — preflight.json,
spent_set.json and its sha256 lock — never re-derives eligibility from
annotations. The split math is imported from scripts/stage.py (Phase 0,
proven): basename-stem units, deterministic sha256 pseudo-shuffle, greedy
whole-image assignment toward 25% held back. Nothing is duplicated.

Both sides are staged opaque and label-free:

  split.json                  sizes, seed, algorithm, hash locks; no labels
  manifest_working.jsonl      runner input: crop id + bytes metadata only
  manifest_held.jsonl         same schema for the sealed side; no labels,
                              no verdicts, and NO held-back mapping exists —
                              ticket 14 re-derives identity from the recorded
                              seed and joins labels locally after replies
  mapping_working.json        LOCAL join file for the working side only
  staged/<crop-id>.jpg        working bytes (gitignored)
  staged_held/<crop-id>.jpg   held-back bytes (gitignored)

Locks: spent_set.sha256 and preflight_sha256 are over canonical LF bytes
(CRLF normalized), so the check is identical on any checkout. Re-staging is
refused once split.json exists; --verify re-proves every invariant from the
committed artifacts alone (the only permitted dataset read is source-crop
existence).

Exit 1 and a loud message on any integrity failure. No server, no GPU, no
sends. Nothing is ever written inside a dataset folder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pipeline
import stage
from preflight import (
    Box,
    IntegrityError,
    assert_outside_dataset,
    assert_unique_crop_paths,
    load_spent,
)

DEFAULT_SEED = "20261110"
HELD_DIR = "staged_held"
WORKING_DIR = "staged"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IntegrityError(message)


def canonical_sha(path: Path) -> str:
    """sha256 over canonical LF bytes — equals the git blob on any checkout."""
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def load_inputs(out_dir: Path) -> tuple[dict, set[str], str]:
    """Read the committed preflight + spent set; enforce the spent hash lock."""
    out_dir = Path(out_dir)
    preflight_path = out_dir / "preflight.json"
    spent_path = out_dir / "spent_set.json"
    lock_path = out_dir / "spent_set.sha256"
    for path in (preflight_path, spent_path, lock_path):
        require(path.is_file(), f"missing committed input: {path}")
    spent_sha = canonical_sha(spent_path)
    recorded = lock_path.read_text(encoding="utf-8").strip().split()[0]
    require(
        spent_sha == recorded,
        f"spent set lock mismatch: {spent_path} hashes to {spent_sha}, "
        f"recorded {recorded}; the spent set changed since ticket 05",
    )
    pf = json.loads(preflight_path.read_text(encoding="utf-8"))
    spent = load_spent(spent_path)
    require(
        len(pf.get("eligible", [])) == pf.get("counts", {}).get("eligible"),
        "preflight.json eligible list does not match its own counts",
    )
    return pf, spent, spent_sha


def pool_from_preflight(pf: dict, spent: set[str]) -> list[Box]:
    """Eligible pool = ticket-04 eligible minus ticket-05 spent, by box id."""
    eligible_ids = {record["box_id"] for record in pf["eligible"]}
    unknown = sorted(spent - eligible_ids)
    require(
        not unknown,
        f"{len(unknown)} spent id(s) are not in the preflight eligible pool: "
        f"{unknown[:5]}",
    )
    pool: list[Box] = []
    for record in pf["eligible"]:
        if record["box_id"] in spent:
            continue
        crop_rel = record["crop"]
        require(crop_rel.startswith("crops/"), f"bad crop path: {crop_rel}")
        parts = crop_rel[len("crops/"):].split("/")
        require(len(parts) == 3, f"bad crop path: {crop_rel}")
        box = Box(image=record["image"], index=record["box_index"],
                  status=record["status"], cls=parts[1])
        require(
            box.box_id == record["box_id"] and box.crop_display == crop_rel,
            f"preflight record does not reconcile with identity rules: {record}",
        )
        pool.append(box)
    require(bool(pool), "the split pool is empty after spent exclusion")
    assert_unique_crop_paths(pool)
    return pool


def eligibility_sha(pool: list[Box]) -> str:
    """Phase 0 pattern: sha256 of sorted box ids, newline-joined + trailing NL."""
    return stage.sha256_text("\n".join(sorted(b.box_id for b in pool)) + "\n")


def compute_split(pool: list[Box], seed: str):
    """The Phase 0 split math, imported — never reimplemented."""
    units = stage.split_units(pool)
    working, held = stage.split_by_image(pool, units, seed)
    stage.assert_split(pool, units, working, held)
    return working, held, units


# ---------------------------------------------------------------------------
# Staging
# ---------------------------------------------------------------------------


def stage_side(pool, images, ids, crops_dir, out_dir, rel_dir):
    """Copy one side's crops opaque; return (manifest, mapping-or-None)."""
    dest_dir = out_dir / rel_dir
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True)
    manifest, mapping = [], []
    side = sorted((b for b in pool if b.image in images),
                  key=lambda b: ids[b.box_id])
    for box in side:
        crop_id = ids[box.box_id]
        digest, size = stage.stage_file(
            crops_dir / box.crop_rel, dest_dir / f"{crop_id}.jpg")
        width, height = stage.image_size(dest_dir / f"{crop_id}.jpg")
        manifest.append({
            "crop_id": crop_id,
            "file": f"{rel_dir}/{crop_id}.jpg",
            "sha256": digest,
            "bytes": size,
            "width": width,
            "height": height,
        })
        mapping.append({
            "crop_id": crop_id,
            "box_id": box.box_id,
            "image": box.image,
            "box_index": box.index,
            "status": box.status,
            "source_crop": box.crop_display,
            "staged": f"{rel_dir}/{crop_id}.jpg",
            "sha256": digest,
        })
    return manifest, mapping


def run_stage(out_dir: Path, dataset_dir: Path, class_name: str,
              dataset_name: str, seed: str) -> int:
    out_dir = Path(out_dir)
    require(
        not (out_dir / "split.json").exists(),
        "already staged: split.json exists. The split is locked; use --verify. "
        "Nothing was overwritten.",
    )
    pf, spent, spent_sha = load_inputs(out_dir)
    pool = pool_from_preflight(pf, spent)
    working, held, units = compute_split(pool, seed)
    ids = stage.allocate_crop_ids(pool)
    require(len(set(ids.values())) == len(pool), "duplicate crop id")

    crops_dir = dataset_dir / "crops"
    missing = [b for b in pool if not (crops_dir / b.crop_rel).is_file()]
    require(
        not missing,
        f"{len(missing)} pool box(es) have no crop file; first 5: "
        f"{[b.box_id for b in missing[:5]]}",
    )

    working_manifest, working_mapping = stage_side(
        pool, working, ids, crops_dir, out_dir, WORKING_DIR)
    held_manifest, _ = stage_side(
        pool, held, ids, crops_dir, out_dir, HELD_DIR)

    names = sorted(p.name for p in (out_dir / WORKING_DIR).iterdir())
    names += sorted(p.name for p in (out_dir / HELD_DIR).iterdir())
    stage.assert_label_free(names, working_manifest + held_manifest)
    require(
        all(set(r) == stage.MANIFEST_KEYS for r in working_manifest + held_manifest),
        "a manifest grew a field outside the label-free schema",
    )

    working_boxes = len(working_manifest)
    held_boxes = len(held_manifest)
    target = round(len(pool) * stage.TARGET_HELD_BACK_FRACTION)
    eligible_images = {b.image for b in pool}
    multi = [stem for stem, images in units if len(images) > 1]
    multi_live = [stem for stem, images in units
                  if sum(1 for i in images if i in eligible_images) > 1]

    split = {
        "generated_by": "scripts/stage_split.py",
        "class": class_name,
        "dataset": dataset_name,
        "seed": seed,
        "algorithm": (
            "pool = preflight eligible minus spent set; group pool images by "
            "basename stem; sort units by sha256('<seed>|<lexicographically "
            "first image path>'); assign a unit to the held-back side when it "
            "moves that side's box count closer to 25% of the pool"
        ),
        "target_held_back_fraction": stage.TARGET_HELD_BACK_FRACTION,
        "preflight_sha256": canonical_sha(out_dir / "preflight.json"),
        "preflight_eligible_boxes": len(pf["eligible"]),
        "spent_set_sha256": spent_sha,
        "spent_boxes": len(spent),
        "eligible": {
            "boxes": len(pool),
            "images": len(eligible_images),
            "box_ids_sha256": eligibility_sha(pool),
        },
        "working": {"boxes": working_boxes, "images": len(working)},
        "held_back": {"boxes": held_boxes, "images": len(held)},
        "rounding": {
            "target_held_boxes": target,
            "achieved_held_boxes": held_boxes,
            "deviation": held_boxes - target,
            "note": "whole-image units cannot be broken; the greedy walk stops "
                    "at the closest reachable count. Deviation is bounded by "
                    "the largest unit's box count.",
        },
        "basename_grouping": {
            "units": len(units),
            "units_with_multiple_images": len(multi),
            "multi_image_units_in_eligible_pool": len(multi_live),
            "note": "images sharing a basename stem are one split unit and can "
                    "never be separated across sides",
        },
        "held_back_hygiene": (
            "manifest_held.jsonl carries bytes metadata only; no held-back "
            "mapping exists. Ticket 14 re-derives identity from this seed and "
            "algorithm, then joins labels locally after replies exist."
        ),
    }
    stage.write_text(
        out_dir / "manifest_working.jsonl",
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in working_manifest))
    stage.write_text(
        out_dir / "manifest_held.jsonl",
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in held_manifest))
    stage.write_json(out_dir / "mapping_working.json", {
        "generated_by": "scripts/stage_split.py",
        "note": "LOCAL ONLY. Never send this file to the inference server.",
        "entries": working_mapping,
    })
    stage.write_json(out_dir / "split.json", split)

    print(f"=== Staging + split: {class_name} ===")
    print(f"preflight eligible    : {len(pf['eligible']):>5} boxes")
    print(f"spent (ticket 05)     : {len(spent):>5} boxes  "
          f"(sha256 {spent_sha[:16]}... verified)")
    print(f"split pool            : {len(pf['eligible'])} - {len(spent)} = "
          f"{len(pool)} boxes / {len(eligible_images)} images")
    print(f"seed                  : {seed}")
    print(f"target held back      : round({len(pool)} x 0.25) = {target} boxes")
    print(f"working               : {working_boxes:>5} boxes / {len(working)} images")
    print(f"held back             : {held_boxes:>5} boxes / {len(held)} images "
          f"(deviation {held_boxes - target:+d})")
    print(f"held-back share       : {held_boxes / len(pool):.4f}")
    print(f"basename units        : {len(units)} ({len(multi_live)} multi-image "
          f"units live in the pool)")
    print(f"eligible box-id sha256: {split['eligible']['box_ids_sha256']}")
    print(f"label tokens          : 0 in {len(names)} staged names and "
          f"{len(working_manifest) + len(held_manifest)} manifest records")
    print(f"wrote                 : {out_dir}")
    return 0


# ---------------------------------------------------------------------------
# Verify
# ---------------------------------------------------------------------------


def verify(out_dir: Path, dataset_dir: Path | None = None) -> int:
    """Re-prove every invariant from committed artifacts alone."""
    out_dir = Path(out_dir)
    split_path = out_dir / "split.json"
    require(split_path.is_file(), "no split.json — run the staging first")
    split = json.loads(split_path.read_text(encoding="utf-8"))
    checks: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        require(condition, f"{label}: {detail}")
        checks.append(f"OK  {label}" + (f" — {detail}" if detail else ""))

    pf, spent, spent_sha = load_inputs(out_dir)
    check("spent set hash lock holds", spent_sha == split["spent_set_sha256"],
          spent_sha)
    check("preflight hash lock holds",
          canonical_sha(out_dir / "preflight.json") == split["preflight_sha256"])
    check("input counts match the record",
          len(pf["eligible"]) == split["preflight_eligible_boxes"]
          and len(spent) == split["spent_boxes"],
          f"{len(pf['eligible'])} eligible - {len(spent)} spent")

    pool = pool_from_preflight(pf, spent)
    check("pool size and eligibility sha256 match split.json",
          len(pool) == split["eligible"]["boxes"]
          and eligibility_sha(pool) == split["eligible"]["box_ids_sha256"],
          f"{len(pool)} boxes")

    working, held, units = compute_split(pool, split["seed"])
    working_boxes = [b for b in pool if b.image in working]
    held_boxes = [b for b in pool if b.image in held]
    check("recorded seed reproduces the split",
          (len(working_boxes), len(held_boxes))
          == (split["working"]["boxes"], split["held_back"]["boxes"])
          and (len(working), len(held))
          == (split["working"]["images"], split["held_back"]["images"]),
          f"{len(working_boxes)} working / {len(held_boxes)} held back")
    checks.append("OK  whole-image units, colliding basenames on one side — "
                  "assert_split passed")
    target = round(len(pool) * stage.TARGET_HELD_BACK_FRACTION)
    max_unit = max(sum(1 for b in pool if b.image in images)
                   for _, images in units)
    check("75/25 within whole-image rounding",
          abs(len(held_boxes) - target) <= max_unit,
          f"target {target}, achieved {len(held_boxes)}, "
          f"largest unit {max_unit} boxes")

    ids = stage.allocate_crop_ids(pool)
    manifests = {}
    for side, name in (("working", "manifest_working.jsonl"),
                       ("held", "manifest_held.jsonl")):
        records = [json.loads(line) for line in
                   (out_dir / name).read_text(encoding="utf-8").splitlines()
                   if line.strip()]
        manifests[side] = records
        check(f"{name} uses the label-free schema",
              all(set(r) == stage.MANIFEST_KEYS for r in records),
              f"{len(records)} records")
    wids = {r["crop_id"] for r in manifests["working"]}
    hids = {r["crop_id"] for r in manifests["held"]}
    check("manifest ids partition the pool exactly",
          not (wids & hids) and wids | hids == set(ids.values()),
          f"{len(wids)} + {len(hids)} = {len(pool)}")
    check("manifest sizes match split.json",
          len(wids) == split["working"]["boxes"]
          and len(hids) == split["held_back"]["boxes"])

    names = []
    for rel in (WORKING_DIR, HELD_DIR):
        side_dir = out_dir / rel
        if side_dir.exists():
            names += sorted(p.name for p in side_dir.iterdir())
    stage.assert_label_free(
        names, manifests["working"] + manifests["held"])
    checks.append(f"OK  staged names and both manifests carry no label — "
                  f"{len(names)} names scanned")
    split_text = split_path.read_text(encoding="utf-8").lower()
    check("split.json itself carries no label token",
          not any(token in split_text for token in stage.LABEL_TOKENS))

    for side, records in manifests.items():
        rel = WORKING_DIR if side == "working" else HELD_DIR
        side_dir = out_dir / rel
        if not side_dir.exists():
            checks.append(f"NOTE {rel}/ absent (gitignored) — byte check skipped")
            continue
        check(f"{rel} filenames match the manifest",
              {p.name for p in side_dir.iterdir()}
              == {f"{r['crop_id']}.jpg" for r in records})
        bad = []
        for record in records:
            path = out_dir / record["file"]
            data = path.read_bytes()
            if (hashlib.sha256(data).hexdigest() != record["sha256"]
                    or len(data) != record["bytes"]
                    or stage.image_size(path) != (record["width"], record["height"])):
                bad.append(record["crop_id"])
        check(f"{rel} bytes, hashes and sizes match the manifest", not bad,
              f"{len(records)} files")

    mapping = json.loads(
        (out_dir / "mapping_working.json").read_text(encoding="utf-8"))["entries"]
    status_by_id = {b.box_id: b.status for b in pool}
    check("working mapping covers the working set exactly once",
          {e["crop_id"] for e in mapping} == wids and len(mapping) == len(wids))
    check("working mapping identity reconciles with the preflight",
          all(e["box_id"] == f"{e['image']}::{e['box_index']}"
              and status_by_id.get(e["box_id"]) == e["status"]
              for e in mapping))
    check("working mapping images are exactly the split's working images",
          {e["image"] for e in mapping} == working)
    check("no held-back mapping or label file exists",
          not any(out_dir.glob("mapping_held*"))
          and not (out_dir / "held_back.json").exists())

    if dataset_dir is not None and Path(dataset_dir).is_dir():
        crops_dir = Path(dataset_dir) / "crops"
        missing = [b.box_id for b in pool
                   if not (crops_dir / b.crop_rel).is_file()]
        check("source crops resolve on disk (only permitted dataset read)",
              not missing, f"{len(pool)} paths")
    else:
        checks.append("NOTE dataset absent — source-crop existence skipped; "
                      "everything above proved from committed artifacts")

    print(f"=== Verify staging + split: {split['class']} ===")
    for line in checks:
        print(line)
    print(f"\nVERIFY OK: {len(checks)} checks, all real output above.")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("--seed", default=DEFAULT_SEED,
                        help=f"split seed, recorded in split.json "
                             f"(default {DEFAULT_SEED}, pre-registered)")
    parser.add_argument("--verify", action="store_true",
                        help="re-prove every invariant from committed "
                             "artifacts; writes nothing")
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    assert_outside_dataset(ctx.out_dir, ctx.dataset_dir)
    if args.verify:
        return verify(ctx.out_dir, ctx.dataset_dir)
    return run_stage(ctx.out_dir, ctx.dataset_dir, ctx.class_name,
                     ctx.cfg["dataset_dir"], args.seed)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IntegrityError, ValueError, KeyError) as exc:
        print(f"STAGE FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1)
#!/usr/bin/env python3
"""Open the sealed box ONCE — stage the held-back side, label-free.

Phase 0 history: this ran as ticket 09 for the telehandler's 274 held-back
boxes. It is now class-agnostic: counts come from split.json and the class
config's expected-count pins, never from literals.

Re-derives the held-back quarter from split.json's recorded seed and algorithm
(the same stage.py functions), proves the working side reproduces the committed
manifest exactly, then stages the held-back crops under opaque ids. The label
join (mapping_held_back.json) stays local and is never sent anywhere.

Refuses to run again once box_opened.json exists: the box opens once.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone

import pipeline
from preflight import (
    IntegrityError,
    assert_unique_crop_paths,
    load_boxes,
    load_spent,
    partition_boxes,
)
from stage import (
    MANIFEST_KEYS,
    allocate_crop_ids,
    assert_label_free,
    assert_split,
    image_size,
    require,
    sha256_bytes,
    sha256_text,
    split_by_image,
    split_units,
    stage_file,
    write_json,
    write_text,
)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    base = ctx.out_dir
    cfg = ctx.cfg
    pins = ctx.expected_counts

    if (base / "box_opened.json").exists():
        sys.exit("FATAL: box_opened.json exists — the sealed box was already opened. "
                 "It opens once; this script will not run again.")

    dataset_dir = ctx.dataset_dir
    crops_dir = dataset_dir / "crops"

    entries = json.loads((dataset_dir / "annotations.json").read_text(encoding="utf-8"))
    boxes = load_boxes(entries)
    spent = load_spent(ctx.repo / cfg["exclusion_file"])
    eligible = partition_boxes(boxes, spent).eligible
    assert_unique_crop_paths(eligible)

    split = json.loads((base / "split.json").read_text(encoding="utf-8"))
    require(split["dataset"] == cfg["dataset_dir"], "split.json dataset differs from config")
    require(len(eligible) == split["eligible"]["boxes"],
            f"eligible pool is {len(eligible)}, split.json says {split['eligible']['boxes']}")
    if "eligible_boxes" in pins:
        require(len(eligible) == pins["eligible_boxes"],
                f"eligible pool is {len(eligible)}, config expects {pins['eligible_boxes']}")
    eligible_ids = sorted(box.box_id for box in eligible)
    require(sha256_text("\n".join(eligible_ids) + "\n") == split["eligible"]["box_ids_sha256"],
            "eligible box-id set differs from the hash recorded in split.json")

    units = split_units(boxes)
    working, held_back = split_by_image(eligible, units, split["seed"])
    assert_split(eligible, units, working, held_back)

    ids = allocate_crop_ids(eligible)
    working_boxes = [b for b in eligible if b.image in working]
    held_boxes = [b for b in eligible if b.image in held_back]
    require(len(held_boxes) == split["held_back"]["boxes"],
            f"held-back side is {len(held_boxes)} boxes, split.json says "
            f"{split['held_back']['boxes']}")
    if "held_back_boxes" in pins:
        require(len(held_boxes) == pins["held_back_boxes"],
                f"held-back side is {len(held_boxes)} boxes, config expects "
                f"{pins['held_back_boxes']}")
    require(len(held_back) == split["held_back"]["images"],
            f"held-back side is {len(held_back)} images, split.json says "
            f"{split['held_back']['images']}")
    require(len(working_boxes) == split["working"]["boxes"],
            f"working side did not reproduce {split['working']['boxes']} boxes")
    if "working_boxes" in pins:
        require(len(working_boxes) == pins["working_boxes"],
                f"working side is {len(working_boxes)} boxes, config expects "
                f"{pins['working_boxes']}")

    # The re-derived working side must be exactly the committed manifest.
    manifest_working = {
        json.loads(line)["crop_id"]: json.loads(line)
        for line in (base / "manifest_working.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    rederived_working = {ids[b.box_id]: b for b in working_boxes}
    require(set(rederived_working) == set(manifest_working),
            "re-derived working crop ids differ from the committed manifest")
    for crop_id, box in rederived_working.items():
        digest = sha256_bytes((crops_dir / box.crop_rel).read_bytes())
        require(digest == manifest_working[crop_id]["sha256"],
                f"working crop {crop_id} source bytes differ from the committed manifest")
    print(f"Split reproduced from seed {split['seed']}: {len(working_boxes)} working ids "
          f"and hashes match the committed manifest exactly; {len(held_boxes)} held-back "
          f"boxes / {len(held_back)} images revealed for the first time")

    # Stage the held-back crops label-free, in a directory the working runner never reads.
    staged_dir = base / "staged_held"
    if staged_dir.exists():
        shutil.rmtree(staged_dir)
    staged_dir.mkdir(parents=True)

    manifest: list[dict] = []
    mapping: list[dict] = []
    for box in sorted(held_boxes, key=lambda b: ids[b.box_id]):
        crop_id = ids[box.box_id]
        staged = staged_dir / f"{crop_id}.jpg"
        digest, size = stage_file(crops_dir / box.crop_rel, staged)
        width, height = image_size(staged)
        manifest.append({
            "crop_id": crop_id,
            "file": f"staged_held/{crop_id}.jpg",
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
            "staged": f"staged_held/{crop_id}.jpg",
            "sha256": digest,
        })

    require(all(set(record) == MANIFEST_KEYS for record in manifest),
            "held-back manifest grew a field outside the label-free schema")
    staged_names = sorted(path.name for path in staged_dir.iterdir())
    assert_label_free(staged_names, manifest)
    require(not (set(ids[b.box_id] for b in held_boxes) & set(manifest_working)),
            "a held-back id collides with the working manifest")

    write_text(base / "manifest_held_back.jsonl",
               "".join(json.dumps(record, sort_keys=True) + "\n" for record in manifest))
    write_json(base / "mapping_held_back.json", {
        "generated_by": "scripts/stage_held_back.py",
        "note": "LOCAL ONLY. Never send this file to the inference server.",
        "entries": mapping,
    })
    write_json(base / "box_opened.json", {
        "ticket": "09-open-the-sealed-box",
        "opened_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "opened_by": "scripts/stage_held_back.py",
        "seed": split["seed"],
        "held_back_boxes": len(manifest),
        "held_back_images": len(held_back),
        "manifest_sha256": sha256_bytes((base / "manifest_held_back.jsonl").read_bytes()),
        "note": "The sealed box opens once. This record is the timestamp; never re-open.",
    })

    print("=== Stage held-back (sealed box opened) ===")
    print(f"staged                : {len(manifest)} crops -> staged_held/ (opaque ids)")
    print(f"label tokens          : 0 in {len(staged_names)} staged names and "
          f"{len(manifest)} manifest records")
    print(f"manifest_held_back.jsonl sha256: "
          f"{sha256_bytes((base / 'manifest_held_back.jsonl').read_bytes())}")
    print(f"mapping_held_back.json: LOCAL ONLY, {len(mapping)} entries")
    print(f"box_opened.json written: the box is now open and won't be opened again")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IntegrityError, ValueError, KeyError) as exc:
        print(f"STAGE HELD-BACK FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1)
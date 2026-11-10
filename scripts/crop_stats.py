#!/usr/bin/env python3
"""Characterise the 35 design crops without a model, and build review sheets.

Ticket 04 asks for a reject list built from the confusions actually present in the
data. Reading 35 crops by eye is the obvious way to get that, but a crop can be
described by a few objective numbers, and those numbers settle one question that
matters more than any single crop's identity:

    is a "bad" crop a *different machine* that could be mistaken for a telehandler,
    or is it simply *nothing* — ground, sky, or a box that missed its object?

Contrast answers it. A confirmed telehandler crop contains a machine edge, so it has
a contrast floor; the lowest of the five good design crops sets that floor. A crop
below the floor is either an empty patch or a blank patch beside real structure,
and the wider region around the same box separates those two cases.

Everything here is deterministic and re-runnable: no model, no judgement call.
The two review sheets are for a human to confirm the categories; they carry tile
numbers only, never a human status.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath

from PIL import Image, ImageDraw, ImageFilter, ImageStat

from design_set import group_of

REVIEW_TILE = 360
REVIEW_COLS = 4
LABEL_H = 26
PAD = 10


def crop_sd(path: Path) -> float:
    with Image.open(path) as img:
        return ImageStat.Stat(img.convert("L")).stddev[0]


def edge_density(path: Path) -> float:
    with Image.open(path) as img:
        edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
        return ImageStat.Stat(edges).mean[0]


def wide_sd(full_path: Path, box: list[int], factor: float = 2.0) -> float:
    """Contrast of a region `factor` times the box size, centred on the box."""
    x0, y0, x1, y1 = box
    with Image.open(full_path) as full:
        full = full.convert("L")
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        half_x = (x1 - x0) * factor / 2
        half_y = (y1 - y0) * factor / 2
        region = full.crop((
            max(0, int(cx - half_x)), max(0, int(cy - half_y)),
            min(full.width, int(cx + half_x)), min(full.height, int(cy + half_y)),
        ))
        return ImageStat.Stat(region).stddev[0]


def classify(sd: float, wide: float, floor: float) -> str:
    if sd >= floor:
        return "structured"
    return "empty" if wide < floor else "box_missed"


NO_OBJECT_CATEGORIES = {"no_object", "unusable", "no_object_or_unusable"}


def reconcile(rows: list[dict], reads: dict) -> dict:
    """Compare the contrast-based class against the human read, tile by tile."""
    by_tile = {r["tile"]: r for r in rows}
    print()
    print("objective class vs human read")
    print("%4s %12s %-22s %-14s %s" %
          ("tile", "class", "human read", "human category", "agrees"))
    agree = disagree = 0
    wrong_machine = 0
    for tile, entry in sorted((int(k), v) for k, v in reads["reads"].items()):
        row = by_tile[tile]
        predicted_object = row["class"] != "empty"
        human_object = entry["category"] not in NO_OBJECT_CATEGORIES
        same = predicted_object == human_object
        agree += same
        disagree += not same
        wrong_machine += human_object
        print("%4d %12s %-22s %-14s %s" %
              (tile, row["class"], entry["read"], entry["category"],
               "yes" if same else "NO"))
    print()
    print(f"crops read by a human: {agree + disagree}")
    print(f"  contrast class agrees on object/no-object: {agree}")
    print(f"  contrast class wrong:                     {disagree}")
    print(f"  of the human-read crops, contain a machine that is not the target class: "
          f"{wrong_machine}")
    return {"agree": agree, "disagree": disagree, "wrong_machine": wrong_machine}


def measure(crops: list[dict], dataset: Path, class_name: str) -> list[dict]:
    annotations = json.loads((dataset / "annotations.json").read_text(encoding="utf-8"))
    by_image = {entry["image"]: entry for entry in annotations}

    rows = []
    for crop in crops:
        stem = PurePosixPath(crop["image"]).stem
        path = (dataset / "crops" / crop["status"] / class_name
                / f"{stem}__{crop['box_index']}.jpg")
        with Image.open(path) as img:
            width, height = img.size
            sd = ImageStat.Stat(img.convert("L")).stddev[0]
        box = by_image[crop["image"]]["boxes"][crop["box_index"]]["box_xyxy"]
        rows.append({
            "tile": crop["tile"],
            "status": crop["status"],
            "group": crop["group"],
            "width": width,
            "height": height,
            "short_side": min(width, height),
            "crop_sd": round(sd, 1),
            "wide_sd": round(wide_sd(dataset / crop["image"], box), 1),
            "edges": round(edge_density(path), 2),
        })
    return rows


def review_sheet(rows: list[dict], crops_dir: Path, out: Path,
                 title: str) -> Path:
    per_sheet = REVIEW_COLS * ((len(rows) + REVIEW_COLS - 1) // REVIEW_COLS)
    cols = REVIEW_COLS
    lines = (len(rows) + cols - 1) // cols
    width = cols * (REVIEW_TILE + PAD) + PAD
    height = lines * (REVIEW_TILE + LABEL_H + PAD) + PAD
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    for offset, row in enumerate(rows):
        row_i, col = divmod(offset, cols)
        x = PAD + col * (REVIEW_TILE + PAD)
        y = PAD + row_i * (REVIEW_TILE + LABEL_H + PAD)
        draw.rectangle([x, y, x + REVIEW_TILE, y + LABEL_H], fill="black")
        draw.text((x + 5, y + 5), f"#{row['tile']}  {row['width']}x{row['height']}",
                  fill="white")
        with Image.open(crops_dir / f"tile-{row['tile']:02d}.jpg") as img:
            img = img.convert("RGB")
            img.thumbnail((REVIEW_TILE, REVIEW_TILE), Image.LANCZOS)
            sheet.paste(img, (x + (REVIEW_TILE - img.width) // 2,
                              y + LABEL_H + (REVIEW_TILE - img.height) // 2))
        draw.rectangle([x, y + LABEL_H, x + REVIEW_TILE, y + LABEL_H + REVIEW_TILE],
                       outline="black")
    sheet.save(out, format="JPEG", quality=90)
    print(f"wrote {out}  ({title}, {len(rows)} tiles)")
    return out


def main(argv: list[str] | None = None) -> int:
    import pipeline

    root = Path(__file__).resolve().parent.parent

    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("--design-set", type=Path, default=None,
                        help="default: docs/verification/<class>-design-set.json")
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None,
                        help="default: <out-dir>/inspect/crop-stats.json")
    parser.add_argument("--human-reads", type=Path, default=None,
                        help="human read of the design crops, for reconciliation; "
                             "default: docs/verification/<class>-crop-reads.json")
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    inspect = ctx.out_dir / "inspect"
    if args.design_set is None:
        args.design_set = ctx.design_set_file
    if args.dataset is None:
        args.dataset = ctx.dataset_dir
    if args.out is None:
        args.out = inspect / "crop-stats.json"
    if args.human_reads is None:
        args.human_reads = root / "docs" / "verification" / f"{ctx.class_name}-crop-reads.json"

    crops = json.loads(args.design_set.read_text(encoding="utf-8"))["crops"]
    rows = measure(crops, args.dataset, ctx.class_name)

    good = [r for r in rows if r["status"] == "good"]
    bad = [r for r in rows if r["status"] == "bad"]
    floor = min(r["crop_sd"] for r in good)
    for row in rows:
        row["class"] = classify(row["crop_sd"], row["wide_sd"], floor)
        row["group"] = row.get("group") or group_of(
            next(c["image"] for c in crops if c["tile"] == row["tile"]))

    print(f"contrast floor from the {len(good)} confirmed good crops: {floor:.1f}")
    print(f"  (a {len(good)}-crop sample, so the floor is indicative, not a law)")
    print()
    print("%4s %5s %5s %5s %6s %8s %8s %7s  %s" %
          ("tile", "stat", "w", "h", "short", "crop_sd", "wide_sd", "edges", "class"))
    for r in rows:
        print("%4d %5s %5d %5d %6d %8.1f %8.1f %7.2f  %s" %
              (r["tile"], r["status"], r["width"], r["height"], r["short_side"],
               r["crop_sd"], r["wide_sd"], r["edges"], r["class"]))

    counts = {}
    for r in bad:
        counts[r["class"]] = counts.get(r["class"], 0) + 1
    print()
    print(f"bad crops: {len(bad)}")
    for name in ("empty", "box_missed", "structured"):
        print(f"  {name:<12} {counts.get(name, 0):>3}")
    print(f"bad crops below the good-crop contrast floor: "
          f"{counts.get('empty', 0) + counts.get('box_missed', 0)} of {len(bad)}")
    print(f"bad crops with short side under 80 px: "
          f"{sum(1 for r in bad if r['short_side'] < 80)} of {len(bad)}")
    print(f"good crops with short side under 80 px: "
          f"{sum(1 for r in good if r['short_side'] < 80)} of {len(good)}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(
        {"contrast_floor": floor, "tiles": rows}, indent=2) + "\n", encoding="utf-8")
    print(f"\nwrote {args.out}")

    if args.human_reads and args.human_reads.exists():
        reads = json.loads(args.human_reads.read_text(encoding="utf-8"))
        reconcile(rows, reads)

    crops_dir = inspect / "crops"
    if crops_dir.exists():
        structured = [r for r in rows if r["class"] != "empty" and r["status"] == "bad"]
        empty = [r for r in rows if r["class"] == "empty"]
        review_sheet(structured, crops_dir, inspect / "review-structured.jpg",
                     "bad crops that contain something")
        review_sheet(empty, crops_dir, inspect / "review-empty.jpg",
                     "bad crops measured as empty")
    else:
        print("no per-crop exports found; run design_set.py --export-crops first")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

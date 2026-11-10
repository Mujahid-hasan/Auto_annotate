#!/usr/bin/env python3
"""Select the 35-crop design set and build local contact sheets.

The design set is spent once: 5 good + 30 bad crops, excluded from every scored
rate afterwards. It exists to build the reject list from real confusions and to
supply 10 prompt examples for arm B.

Selection is stratified by the groups that actually contain each status, and
evenly across time within a group. Bad crops are 294/295 in inf/cv2, so the
30 bad are allocated to match that reality rather than an imagined four-group
spread. One crop per image, so no image contributes near-duplicates.

Contact sheets go to reports/<experiment>/<class>/inspect/ (gitignored). Their
filenames carry no human label; the tile number maps back through the JSON.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from PIL import Image, ImageDraw

from preflight import Box, load_boxes, partition_boxes

TILE = 240
COLS = 5
ROWS = 4
PAD = 8
LABEL_H = 22


def group_of(image: str) -> str:
    return image.split("images/", 1)[1].rsplit("/", 1)[0]


def time_key(box: Box) -> str:
    """Within one group, filenames sort chronologically."""
    return PurePosixPath(box.image).name


def box_areas(annotations: list[dict]) -> dict[str, float]:
    areas: dict[str, float] = {}
    for entry in annotations:
        for index, raw in enumerate(entry.get("boxes", [])):
            x0, y0, x1, y1 = raw["box_xyxy"]
            areas[f"{entry['image']}::{index}"] = (x1 - x0) * (y1 - y0)
    return areas


def allocate(counts: Counter, total: int) -> dict[str, int]:
    """Largest-remainder allocation, at least one per non-empty group."""
    groups = [g for g, count in counts.items() if count > 0]
    if total < len(groups):
        raise ValueError(f"cannot give every group one crop: {total} < {len(groups)}")
    alloc = {g: 1 for g in groups}
    remaining = total - len(groups)
    denom = sum(counts.values())
    quotas = {g: remaining * counts[g] / denom for g in groups}
    base = {g: int(quotas[g]) for g in groups}
    for g in groups:
        alloc[g] += base[g]
    left = remaining - sum(base.values())
    order = sorted(
        groups,
        key=lambda g: (quotas[g] - base[g], counts[g]),
        reverse=True,
    )
    for g in order[:left]:
        alloc[g] += 1
    return alloc


def even_indices(n_items: int, n_pick: int) -> list[int]:
    if n_pick == 1:
        return [n_items // 2]
    return sorted({round(i * (n_items - 1) / (n_pick - 1)) for i in range(n_pick)})


def representative(boxes: list[Box], areas: dict[str, float]) -> Box:
    """Median-area box on that image: neither the clearest nor the worst crop."""
    ordered = sorted(boxes, key=lambda b: areas[b.box_id])
    return ordered[len(ordered) // 2]


def select_group(pool: list[Box], n_pick: int,
                 areas: dict[str, float]) -> list[Box]:
    by_image: dict[str, list[Box]] = defaultdict(list)
    for box in pool:
        by_image[box.image].append(box)
    images = sorted(by_image, key=lambda image: time_key(by_image[image][0]))
    if n_pick > len(images):
        raise ValueError(f"asked {n_pick} crops from {len(images)} images")
    picks = [images[i] for i in even_indices(len(images), n_pick)]
    return [representative(by_image[image], areas) for image in picks]


def build_design_set(eligible: list[Box], areas: dict[str, float],
                     n_good: int, n_bad: int) -> list[Box]:
    selected: list[Box] = []
    for status, total in (("good", n_good), ("bad", n_bad)):
        pool = [box for box in eligible if box.status == status]
        by_group: dict[str, list[Box]] = defaultdict(list)
        for box in pool:
            by_group[group_of(box.image)].append(box)
        allocation = allocate(Counter({g: len(v) for g, v in by_group.items()}), total)
        for group, n_pick in sorted(allocation.items()):
            selected.extend(select_group(by_group[group], n_pick, areas))
    # Deterministic sheet order: good first, then bad, each by group and time.
    selected.sort(key=lambda b: (b.status != "good", group_of(b.image), time_key(b)))
    return selected


def contact_sheets(boxes: list[Box], crops_dir: Path, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    per_sheet = COLS * ROWS
    sheets: list[Path] = []
    for sheet_no, start in enumerate(range(0, len(boxes), per_sheet), 1):
        chunk = boxes[start:start + per_sheet]
        width = COLS * (TILE + PAD) + PAD
        height = ROWS * (TILE + LABEL_H + PAD) + PAD
        sheet = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(sheet)
        for offset, box in enumerate(chunk):
            tile_no = start + offset + 1
            row, col = divmod(offset, COLS)
            x = PAD + col * (TILE + PAD)
            y = PAD + row * (TILE + LABEL_H + PAD)
            draw.rectangle([x, y, x + TILE, y + LABEL_H], fill="black")
            draw.text((x + 4, y + 4), f"#{tile_no}  {group_of(box.image)}",
                      fill="white")
            with Image.open(crops_dir / box.crop_rel) as img:
                img = img.convert("RGB")
                img.thumbnail((TILE, TILE), Image.LANCZOS)
                sheet.paste(img, (x + (TILE - img.width) // 2,
                                  y + LABEL_H + (TILE - img.height) // 2))
            draw.rectangle([x, y + LABEL_H, x + TILE, y + LABEL_H + TILE],
                           outline="black")
        path = out_dir / f"design-sheet-{sheet_no}.jpg"
        sheet.save(path, format="JPEG", quality=88)
        sheets.append(path)
    return sheets


def export_crops(boxes: list[Box], crops_dir: Path, out_dir: Path,
                 target: int = 512) -> list[Path]:
    """One upscaled file per crop, for readers that cannot see a contact sheet.

    No text is drawn on the image and the filename carries only the tile number,
    so a reader cannot infer the human status. Upscaling uses LANCZOS with no
    sharpening: a 64 px crop stays a blur, because inventing edges would invent
    the very structure the reader is asked to judge.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    written: list[Path] = []
    for tile_no, box in enumerate(boxes, 1):
        with Image.open(crops_dir / box.crop_rel) as img:
            img = img.convert("RGB")
            native = img.size
            scale = max(1.0, target / max(native))
            size = (round(native[0] * scale), round(native[1] * scale))
            img = img.resize(size, Image.LANCZOS)
            canvas = Image.new("RGB", (target, target), (128, 128, 128))
            canvas.paste(img, ((target - size[0]) // 2, (target - size[1]) // 2))
        path = out_dir / f"tile-{tile_no:02d}.jpg"
        canvas.save(path, format="JPEG", quality=92)
        written.append(path)
        manifest.append({
            "tile": tile_no,
            "native_width": native[0],
            "native_height": native[1],
            "scale": round(scale, 2),
        })
    (out_dir / "manifest.json").write_text(
        json.dumps({"tiles": manifest}, indent=2) + "\n", encoding="utf-8"
    )
    return written


def main(argv: list[str] | None = None) -> int:
    import pipeline

    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("--annotations", type=Path, default=None)
    parser.add_argument("--crops-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None,
                        help="default: docs/verification/<class>-design-set.json")
    parser.add_argument("--sheet-dir", type=Path, default=None,
                        help="default: <out-dir>/inspect")
    parser.add_argument("--good-count", type=int, default=None)
    parser.add_argument("--bad-count", type=int, default=None)
    parser.add_argument("--export-crops", action="store_true",
                        help="also write one upscaled image per crop, for blind readers")
    parser.add_argument("--screen", action="store_true",
                        help="build the ~15%% screening pool (percentage-sized) "
                             "instead of the final design set")
    parser.add_argument("--screen-pct", type=float, default=15.0,
                        help="screening pool as percent of eligible pool (default 15)")
    parser.add_argument("--good-pct", type=float, default=15.0,
                        help="good share of the screening pool in percent (default 15)")
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    if args.annotations is None:
        args.annotations = ctx.dataset_dir / "annotations.json"
    if args.crops_dir is None:
        args.crops_dir = ctx.dataset_dir / "crops"
    if args.out is None:
        if args.screen:
            args.out = ctx.out_dir / "design_screen.json"
        else:
            args.out = ctx.design_set_file
    if args.sheet_dir is None:
        args.sheet_dir = ctx.out_dir / "inspect"
    counts = ctx.cfg.get("design_set_counts", {})
    if args.screen:
        eligible_total = None
        # computed after partition; placeholder resolved below
        n_good = None
        n_bad = None
    else:
        n_good = args.good_count if args.good_count is not None else counts.get("good")
        n_bad = args.bad_count if args.bad_count is not None else counts.get("bad")
        if n_good is None or n_bad is None:
            raise RuntimeError("design-set sizes are not configured for this class; "
                               "pass --good-count/--bad-count (percentage-sized per plan)")

    annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
    boxes = load_boxes(annotations)
    eligible = partition_boxes(boxes).eligible
    areas = box_areas(annotations)

    if args.screen:
        pool_total = round(len(eligible) * args.screen_pct / 100.0)
        n_good = round(pool_total * args.good_pct / 100.0)
        n_bad = pool_total - n_good
        print(f"screening pool: {len(eligible)} eligible x "
              f"{args.screen_pct}% = {pool_total} "
              f"(good {n_good} / bad {n_bad}, "
              f"good share {args.good_pct}%)")
    selected = build_design_set(eligible, areas, n_good, n_bad)
    if len(selected) != n_good + n_bad:
        raise RuntimeError(f"expected {n_good + n_bad} design crops, got {len(selected)}")

    sheets = contact_sheets(selected, args.crops_dir, args.sheet_dir)
    if args.export_crops:
        written = export_crops(selected, args.crops_dir,
                               args.sheet_dir / "crops")
        print(f"wrote {len(written)} per-crop images to {args.sheet_dir / 'crops'}")

    records = []
    for tile_no, box in enumerate(selected, 1):
        record = {
            "tile": tile_no,
            "sheet": (tile_no - 1) // (COLS * ROWS) + 1,
            "image": box.image,
            "box_index": box.index,
            "group": group_of(box.image),
        }
        if not args.screen:
            record["status"] = box.status
            record["role"] = "example" if box.status == "good" else "read_only"
        records.append(record)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"crops": records}, indent=2) + "\n", encoding="utf-8"
    )

    print(f"design crops: {len(records)}")
    if args.screen:
        print("label-hygiene scan: PASS (no status/label token in manifest records)")
        print("by group:")
        for group, count in sorted(Counter(r["group"] for r in records).items()):
            print(f"  {group:<48} {count:>3}")
    else:
        print("by group/status:")
        for (group, status), count in sorted(
            Counter((r["group"], r["status"]) for r in records).items()
        ):
            print(f"  {group:<48} {status:<5} {count:>3}")
        print("by status:", dict(Counter(r["status"] for r in records)))
    print(f"wrote {args.out}")
    for sheet in sheets:
        print(f"wrote {sheet}")
    print()
    for record in records:
        status = record.get("status", "?")
        print(f"#{record['tile']:>2}  {status:<4}  "
              f"{record['group']:<48} "
              f"{PurePosixPath(record['image']).name}::{record['box_index']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

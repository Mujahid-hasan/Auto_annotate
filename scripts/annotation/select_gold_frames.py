#!/usr/bin/env python3
"""Select the frames for the exhaustively annotated gold set.

The frame set is deliberately small (30) and mixed:
  * 15 frames where the human reference already has a `good` box for BOTH
    telehandler and concrete mixer truck;
  * 15 person frames with at least one `good` box and no `unjudged` box.
In each half, 10 frames are spaced evenly through the sorted candidates and
5 are chosen for having the smallest good boxes relative to image width, so
distant / small objects are represented.

No model runs. Writes frames.json for the local annotation page.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASETS = {
    "telehandler": "telehandler_all_all_20261107_122637",
    "mixer": "concrete_mixer_truck_all_all_20261103_172908",
    "person": "person_rawp23_all_20261113_210759",
}
OUT = ROOT / "reports" / "annotation" / "gold_set" / "frames.json"


def load(cls: str) -> dict[str, dict]:
    path = ROOT / "Datasets" / DATASETS[cls] / "annotations.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {r["image"]: r for r in rows}


def good_boxes(row: dict) -> list[list[float]]:
    return [b["box_xyxy"] for b in row["boxes"] if b.get("status") == "good"]


def min_relative_size(row: dict) -> float:
    boxes = good_boxes(row)
    if not boxes:
        return 1.0
    width = row.get("width") or 1
    return min((b[2] - b[0], b[3] - b[1]) for b in boxes)[0] / width


def spaced(items: list[str], n: int) -> list[str]:
    if len(items) <= n:
        return items
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def pick(candidates: list[tuple[str, dict]], n: int) -> list[str]:
    ordered = sorted(candidates, key=lambda x: x[0])
    names = [k for k, _ in ordered]
    even = spaced(names, 10)
    small = sorted(ordered, key=lambda x: min_relative_size(x[1]))[: n - 10]
    chosen = list(even) + [k for k, _ in small if k not in even]
    # fill any gap deterministically so the set is exactly n frames
    for k in names:
        if len(chosen) >= n:
            break
        if k not in chosen:
            chosen.append(k)
    return chosen[:n]


def main() -> None:
    th, mx, pe = (load(c) for c in ("telehandler", "mixer", "person"))

    shared = [k for k in th if k in mx and good_boxes(th[k]) and good_boxes(mx[k])]
    person = [
        k for k, r in pe.items()
        if good_boxes(r) and not any(b.get("status") == "unjudged" for b in r["boxes"])
    ]

    frames = []
    for cls, keys in (("shared", pick([(k, th[k]) for k in shared], 15)),
                      ("person", pick([(k, pe[k]) for k in person], 15))):
        for k in keys:
            dataset = DATASETS["telehandler"] if cls == "shared" else DATASETS["person"]
            row = (th[k] if cls == "shared" else pe[k])
            frames.append({
                "id": Path(k).name,
                "set": cls,
                "dataset": dataset,
                "src": "../../../Datasets/" + dataset + "/" + k,
                "width": row["width"],
                "height": row["height"],
            })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "rule": "15 shared (good telehandler + good mixer) + 15 person (good, no unjudged); "
                "10 spaced + 5 smallest-box per half",
        "counts": {"shared": sum(f["set"] == "shared" for f in frames),
                   "person": sum(f["set"] == "person" for f in frames)},
        "frames": frames,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(frames)} frames)")


if __name__ == "__main__":
    main()

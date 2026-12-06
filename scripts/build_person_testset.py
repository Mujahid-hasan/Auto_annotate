#!/usr/bin/env python3
"""Build a frozen, reproducible person crop-verification test set.

Selects 300 human-verified `bad` and 100 `good` person crops, excluding every
frame used by the 17 Nov full-frame stress test. Writes a manifest of crop keys
only — labels stay local and are joined by verify_crops.py from annotations.json.
"""

import argparse
import json
import random
from pathlib import Path

STRESS_LOG = Path("reports/stress/person/top20_u2.jsonl")
ANNOTATIONS = Path("Datasets/person_rawp23_all_20261113_210759/annotations.json")
CROPS_DIR = Path("Datasets/person_rawp23_all_20261113_210759/crops")
SEED = 20261125
N_BAD = 300
N_GOOD = 100


def stress_stems(path):
    stems = set()
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            stems.add(Path(json.loads(line)["image"]).stem)
    return stems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--annotations", type=Path, default=ANNOTATIONS)
    ap.add_argument("--crops-dir", type=Path, default=CROPS_DIR)
    ap.add_argument("--stress-log", type=Path, default=STRESS_LOG)
    ap.add_argument("--out", type=Path, default="reports/stress/person/testset_manifest.jsonl")
    ap.add_argument("--exclusions", type=Path, default="reports/stress/person/testset_excluded.json")
    args = ap.parse_args()

    excluded_frames = stress_stems(args.stress_log)
    data = json.loads(args.annotations.read_text(encoding="utf-8"))

    buckets = {"good": [], "bad": []}
    seen_frames = set()
    missing_files = []
    for entry in data:
        stem = Path(entry["image"]).stem
        seen_frames.add(stem)
        if stem in excluded_frames:
            continue
        for idx, box in enumerate(entry.get("boxes", [])):
            status = box.get("status")
            if status not in buckets or box.get("class") != "person":
                continue
            crop = args.crops_dir / status / "person" / f"{stem}__{idx}.jpg"
            if not crop.is_file():
                missing_files.append(str(crop))
                continue
            buckets[status].append({
                "crop_key": box["key"],
                "image": entry["image"],
                "box_index": idx,
                "status": status,
            })

    rng = random.Random(SEED)
    chosen = []
    for status, n in (("bad", N_BAD), ("good", N_GOOD)):
        pool = buckets[status]
        if len(pool) < n:
            raise SystemExit(f"FATAL: only {len(pool)} {status} crops available, need {n}")
        chosen.extend(rng.sample(pool, n))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for row in chosen:
            f.write(json.dumps({"crop_key": row["crop_key"]}) + "\n")
    args.exclusions.write_text(json.dumps({
        "seed": SEED,
        "excluded_frames_from_stress_test": sorted(excluded_frames),
        "frames_seen_in_dataset": len(seen_frames),
        "pool_good": len(buckets["good"]),
        "pool_bad": len(buckets["bad"]),
        "missing_crop_files": missing_files,
        "selected": {"good": N_GOOD, "bad": N_BAD},
    }, indent=2), encoding="utf-8")

    print(f"Manifest: {args.out} ({len(chosen)} crops: {N_BAD} bad + {N_GOOD} good)")
    print(f"Exclusions: {args.exclusions} ({len(excluded_frames)} stress frames)")
    if missing_files:
        print(f"WARNING: {len(missing_files)} listed crop files missing (excluded)")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Deterministic stratified pilot/sealed split of the 30-frame gold set.

Rule (plan Task 0.2): group frames by ``sets[0]``, sort each group by basename,
then use one ``random.Random(seed)`` to draw 5 frames from each group into the
pilot. The sealed split is the remaining frames. With the 15+15 gold manifest
this yields 10 pilot + 20 sealed frames, stratified 5/10 per set.

Read-only: the manifest is never modified.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "reports" / "annotation" / "gold_set" / "gold_manifest.json"
DEFAULT_SEED = 20261209
PILOT_PER_GROUP = 5


def split_frames(frames: list[dict], seed: int = DEFAULT_SEED,
                 pilot_per_group: int = PILOT_PER_GROUP) -> tuple[list[str], list[str]]:
    """Return (pilot, sealed) basenames. Deterministic for a given seed.

    Group keys are visited in sorted order so the RNG draw order is stable;
    the returned halves are sorted by basename for a stable lock file.
    """
    groups: dict[str, list[str]] = {}
    for frame in frames:
        groups.setdefault(frame["sets"][0], []).append(frame["image"])

    rng = random.Random(seed)
    pilot: list[str] = []
    for key in sorted(groups):
        group = sorted(groups[key])
        pilot.extend(rng.sample(group, min(pilot_per_group, len(group))))

    pilot_set = set(pilot)
    sealed = sorted(f["image"] for f in frames if f["image"] not in pilot_set)
    return sorted(pilot), sealed


def split_from_manifest(manifest_path: str | Path, seed: int = DEFAULT_SEED,
                        pilot_per_group: int = PILOT_PER_GROUP) -> tuple[list[str], list[str]]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    return split_frames(manifest["frames"], seed=seed,
                        pilot_per_group=pilot_per_group)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = ap.parse_args()

    pilot, sealed = split_from_manifest(args.manifest, seed=args.seed)
    print(json.dumps({"seed": args.seed, "pilot": pilot, "sealed": sealed},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

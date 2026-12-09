#!/usr/bin/env python3
"""Write reports/annotation/gold_set/benchmark.lock.json.

Hashes the three frozen benchmark inputs and records the deterministic
pilot/sealed split. The gold JSON files are read only, never rewritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from split_pilot_sealed import DEFAULT_SEED, split_from_manifest

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE = ROOT / "reports" / "annotation" / "gold_set"
DEFAULT_OUT = DEFAULT_BASE / "benchmark.lock.json"
LOCKED_FILES = ("gold_annotation.json", "gold_manifest.json", "gold_references.json")
IOU_THRESHOLD = 0.5
CHUNK = 1 << 20


def sha256_of(path: str | Path) -> dict:
    """Return {"sha256": <hex>, "bytes": <int>} for a file on disk."""
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            size += len(chunk)
            digest.update(chunk)
    return {"sha256": digest.hexdigest(), "bytes": size}


def build_lock(base_dir: str | Path, seed: int = DEFAULT_SEED,
               iou_threshold: float = IOU_THRESHOLD,
               locked_at: str | None = None) -> dict:
    """Build the lock dict from the three files and the manifest-derived split."""
    base_dir = Path(base_dir)
    files = {name: sha256_of(base_dir / name) for name in LOCKED_FILES}
    pilot, sealed = split_from_manifest(base_dir / "gold_manifest.json", seed=seed)
    stamp = locked_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "schema": 1,
        "locked_at": stamp,
        "files": files,
        "split": {"seed": seed, "pilot": pilot, "sealed": sealed},
        "iou_threshold": iou_threshold,
    }


def write_lock(base_dir: str | Path, out_path: str | Path,
               seed: int = DEFAULT_SEED, iou_threshold: float = IOU_THRESHOLD,
               locked_at: str | None = None) -> Path:
    lock = build_lock(base_dir, seed=seed, iou_threshold=iou_threshold,
                      locked_at=locked_at)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gold-dir", default=str(DEFAULT_BASE))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = ap.parse_args()

    out = write_lock(args.gold_dir, args.out, seed=args.seed)
    lock = json.loads(out.read_text(encoding="utf-8"))
    print(f"wrote {out}: {len(lock['split']['pilot'])} pilot / "
          f"{len(lock['split']['sealed'])} sealed, seed {lock['split']['seed']}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Turn the exported gold annotation into scorer inputs.

Input:  reports/annotation/gold_set/gold_annotation.json  (from annotate.html)
Output: reports/annotation/gold_set/gold_manifest.json
        reports/annotation/gold_set/gold_references.json

The human-drawn boxes come from the annotation page. Existing model-predicted
boxes (drawn == false) from the datasets are merged in so the B1 miss/recovery
metric has a detector baseline. No model call is made.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASETS = {
    "telehandler": "telehandler_all_all_20261107_122637",
    "mixer": "concrete_mixer_truck_all_all_20261103_172908",
    "person": "person_rawp23_all_20261113_210759",
}
DEFAULT_OUT = ROOT / "reports" / "annotation" / "gold_set"


def load_index(cls: str) -> dict[str, dict]:
    path = ROOT / "Datasets" / DATASETS[cls] / "annotations.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {r["image"].rsplit("/", 1)[-1]: r for r in rows}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default=str(DEFAULT_OUT / "gold_annotation.json"))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    out = Path(args.out_dir)
    export = json.loads(Path(args.input).read_text(encoding="utf-8"))
    manifest, references = export["manifest"], export["references"]
    index = {cls: load_index(cls) for cls in DATASETS}

    added = 0
    for frame in manifest["frames"]:
        image = frame["image"]
        classes = ("telehandler", "mixer") if frame["sets"][0] == "shared" else ("person",)
        for cls in classes:
            row = index[cls].get(image)
            if not row:
                continue
            for box in row["boxes"]:
                if box.get("drawn") is False:
                    references.setdefault(cls, {}).setdefault(image, []).append({
                        "box_xyxy": box["box_xyxy"],
                        "status": box.get("status", "unjudged"),
                        "drawn": False,
                    })
                    added += 1

    (out / "gold_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out / "gold_references.json").write_text(
        json.dumps(references, indent=2) + "\n", encoding="utf-8")
    print(f"wrote manifest ({len(manifest['frames'])} frames) and references "
          f"({added} detector boxes merged)")


if __name__ == "__main__":
    main()

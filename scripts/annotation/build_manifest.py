"""Build the three-class frame-set manifest from the existing datasets.

Reads the three annotations.json files, selects the two frame sets using the
rules recorded in the manifest, and writes one reproducible JSON artifact.
No image is opened, added or annotated. No model or GPU is involved.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

DEFAULT_DIRS = {
    "mixer": "concrete_mixer_truck_all_all_20261103_172908",
    "telehandler": "telehandler_all_all_20261107_122637",
    "person": "person_rawp23_all_20261113_210759",
}
CLASSES = ("mixer", "telehandler", "person")
LABEL_STATES = {
    "present": "at least one box with status == 'good' for this class on this frame",
    "verified absent": (
        "no 'good' box, at least one human-drawn (drawn == true) 'bad' "
        "box, and no 'unjudged' box for this class on this frame"
    ),
    "unannotated": (
        "no human evidence for this class on this frame; model boxes "
        "are unscoreable drawn counts, never negatives"
    ),
}
TIE_BREAK = (
    "Sort qualifying frames by image file name ascending (lexicographic) "
    "and take the first N."
)


def frame_id(image: str) -> str:
    """A frame is one image file; datasets share it by its file name."""
    return image.rsplit("/", 1)[-1]


def load_dataset(root: Path, name: str) -> dict:
    """Read one class's boxes by frame, merging rows that name the same image."""
    path = root / DEFAULT_DIRS[name] / "annotations.json"
    entries = json.loads(path.read_text(encoding="utf-8"))
    boxes_by_frame = {}
    for entry in entries:
        boxes_by_frame.setdefault(frame_id(entry["image"]), []).extend(
            entry.get("boxes", []))
    return boxes_by_frame


def has_good(boxes_for_frame: list[dict]) -> bool:
    return any(b.get("status") == "good" for b in boxes_for_frame)


def has_unjudged(boxes_for_frame: list[dict]) -> bool:
    return any(b.get("status") == "unjudged" for b in boxes_for_frame)


def label_state(boxes_for_frame: list[dict]) -> str:
    """One class's state on one frame. Model boxes are never negatives."""
    if has_good(boxes_for_frame):
        return "present"
    if (has_unjudged(boxes_for_frame)
            or not any(b.get("status") == "bad" and b.get("drawn") is True
                       for b in boxes_for_frame)):
        return "unannotated"
    return "verified absent"


def add_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--datasets-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shared-count", type=int, default=66)
    parser.add_argument("--person-count", type=int, default=66)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_args(parser)
    args = parser.parse_args(argv)
    boxes = {c: load_dataset(args.datasets_root, c) for c in CLASSES}

    shared_candidates = sorted(
        f for f, bs in boxes["mixer"].items()
        if f in boxes["telehandler"]
        and has_good(bs)
        and has_good(boxes["telehandler"][f])
    )
    person_candidates = sorted(
        f for f, bs in boxes["person"].items()
        if has_good(bs) and not has_unjudged(bs)
    )
    for name, candidates, requested in (
            ("shared", shared_candidates, args.shared_count),
            ("person", person_candidates, args.person_count)):
        if len(candidates) < requested:
            parser.error("%s has fewer than %d qualifying frames (%d)"
                         % (name, requested, len(candidates)))
    selected_shared = shared_candidates[:args.shared_count]
    selected_person = person_candidates[:args.person_count]
    frames = [
        {"image": f,
         "sets": (["shared"] if f in selected_shared else [])
                 + (["person"] if f in selected_person else []),
         "states": {c: label_state(boxes[c].get(f, [])) for c in CLASSES}}
        for f in sorted(set(selected_shared) | set(selected_person))
    ]
    state_totals = {s: 0 for s in LABEL_STATES}
    by_class = {c: dict(state_totals) for c in CLASSES}
    for row in frames:
        for cls, state in row["states"].items():
            state_totals[state] += 1
            by_class[cls][state] += 1
    manifest = {
        "schema_version": 1,
        "selection": {
            "shared": {
                "rule": (
                    "A frame qualifies when it appears in both the mixer and "
                    "telehandler annotations and has at least one box with "
                    "status == 'good' in each. 'good' is a human verdict; the "
                    "box's drawn flag does not gate it."
                ),
                "tie_break": TIE_BREAK,
                "candidate_count": len(shared_candidates),
                "selected_count": len(selected_shared),
            },
            "person": {
                "rule": (
                    "A frame qualifies when it appears in the person annotations, "
                    "has at least one box with status == 'good', and has no box "
                    "with status == 'unjudged'. 'good' is a human verdict; the "
                    "box's drawn flag does not gate it."
                ),
                "tie_break": TIE_BREAK,
                "candidate_count": len(person_candidates),
                "selected_count": len(selected_person),
                "count_discrepancy": (
                    "Parent #1 records 492 fully-judged frames with a good box; "
                    "requiring drawn == true yields 469 and dropping the "
                    "fully-judged requirement yields 528. The owner chose the "
                    "492 rule on 2026-11-25."
                ),
            },
        },
        "label_states": LABEL_STATES,
        "shared_frames": selected_shared,
        "person_frames": selected_person,
        "frames": frames,
        "counts": {
            "shared_frames": len(selected_shared),
            "person_frames": len(selected_person),
            "experiment_frames": len(frames),
            "state_totals": state_totals,
            "by_class": by_class,
            "state_note": (
                "No selected frame appears in an off-set class's dataset: a "
                "shared frame has both vehicle classes present and person "
                "unannotated, a person frame has only person present. No "
                "human-drawn cross-class 'bad' box exists, so no verified-absent "
                "pair occurs here."
            ),
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

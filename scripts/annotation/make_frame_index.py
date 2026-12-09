#!/usr/bin/env python3
"""Map every gold-manifest frame basename to its absolute image path (Task 0.3).

Reads ``Datasets/<dataset>/annotations.json`` for the three source datasets and
the basenames in ``reports/annotation/gold_set/gold_manifest.json``, then writes
``reports/annotation/gold_set/frame_index.json``::

    {"schema": 1, "generated_at": "<ISO-8601>",
     "datasets": {"<class>": "<dataset dir>"},
     "frames": {"<basename>": "<absolute image path>"}}

The same basename can occur in more than one dataset (the shared frames are
byte-identical copies in the telehandler and mixer datasets); the first dataset
in ``DATASETS`` order wins, so the result is deterministic. A basename that no
dataset knows, or an annotation row whose image is missing on disk, raises
``FrameNotFoundError`` naming the frame and the datasets searched. Rows that
escape their dataset directory, or that map one basename to two different
paths, are rejected rather than trusted.

Read-only with respect to the manifest and Datasets; only the index is written.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

# Single-sourced with split_gold_export.py so the dataset mapping cannot drift.
from split_gold_export import DATASETS

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "reports" / "annotation" / "gold_set" / "gold_manifest.json"
DEFAULT_OUT = ROOT / "reports" / "annotation" / "gold_set" / "frame_index.json"
DEFAULT_DATASETS_ROOT = ROOT / "Datasets"


class FrameNotFoundError(LookupError):
    """A manifest basename could not be mapped to an existing image file."""


class FramePathError(ValueError):
    """An annotation row resolves outside its own dataset directory."""


class DuplicateFrameError(ValueError):
    """One basename maps to two different image paths."""


def _add_unique(index: dict[str, Path], basename: str, path: Path,
                source: str) -> None:
    """Insert ``basename -> path``; identical repeats collapse, others clash."""
    existing = index.get(basename)
    if existing is not None and existing != path:
        raise DuplicateFrameError(
            f"frame {basename!r} appears twice in {source} with different "
            f"paths: {existing} and {path}")
    index[basename] = path


def load_dataset_images(datasets_root: str | Path = DEFAULT_DATASETS_ROOT,
                        datasets: dict[str, str] = DATASETS,
                        wanted: set[str] | None = None) -> dict[str, dict[str, Path]]:
    """Return ``{class: {basename: absolute image path}}`` for every dataset.

    Mirrors ``split_gold_export.load_index`` (basename = last ``/`` segment,
    annotation rows keyed by it) but keeps the paths: it is rooted at an
    injectable datasets directory and returns image paths, not annotation rows.

    Every resolved row must stay inside its dataset directory (no ``..`` or
    absolute escapes). A basename that maps to two different paths raises for
    ``wanted`` basenames (all of them when ``wanted`` is None), listing both
    paths; identical repeats collapse silently. The real datasets contain a few
    historical duplicate basenames that no manifest frame uses, so
    ``build_index`` narrows the duplicate check to the manifest's frames.
    """
    root = Path(datasets_root)
    indexes: dict[str, dict[str, Path]] = {}
    for cls, name in datasets.items():
        dataset_dir = (root / name).resolve()
        rows = json.loads(
            (dataset_dir / "annotations.json").read_text(encoding="utf-8"))
        index: dict[str, Path] = {}
        for row in rows:
            basename = row["image"].rsplit("/", 1)[-1]
            path = (dataset_dir / row["image"]).resolve()
            if not path.is_relative_to(dataset_dir):
                raise FramePathError(
                    f"annotation row {row['image']!r} (frame {basename!r}) in "
                    f"dataset {cls!r} resolves to {path}, outside {dataset_dir}")
            if basename in index and index[basename] != path:
                if wanted is None or basename in wanted:
                    raise DuplicateFrameError(
                        f"frame {basename!r} appears twice in dataset {cls!r} "
                        f"with different paths: {index[basename]} and {path}")
                continue  # unreferenced historical duplicate: keep the first
            index[basename] = path
        indexes[cls] = index
    return indexes


def resolve_frame(basename: str, indexes: dict[str, dict[str, Path]],
                  datasets: dict[str, str] = DATASETS) -> Path:
    """Return the absolute image path for ``basename`` or raise a clear error."""
    searched = ", ".join(f"{cls} ({datasets[cls]})" for cls in datasets)
    for cls in datasets:
        path = indexes.get(cls, {}).get(basename)
        if path is None:
            continue
        if not path.is_file():
            raise FrameNotFoundError(
                f"frame {basename!r} is listed in dataset {cls!r} as {path} "
                f"but the image file does not exist; searched: {searched}")
        return path
    raise FrameNotFoundError(
        f"frame {basename!r} not found in any dataset; searched: {searched}")


def build_frames(frames: list[dict], indexes: dict[str, dict[str, Path]]) -> dict[str, str]:
    """Map each manifest frame's ``image`` basename to its absolute path.

    A basename listed twice is only accepted when both entries resolve to the
    same path (identical repeats collapse); a conflict raises.
    """
    result: dict[str, Path] = {}
    for frame in frames:
        basename = frame["image"]
        _add_unique(result, basename, resolve_frame(basename, indexes), "the manifest")
    return {name: str(path) for name, path in result.items()}


def build_index(manifest_path: str | Path = DEFAULT_MANIFEST,
                datasets_root: str | Path = DEFAULT_DATASETS_ROOT) -> dict:
    """Build the frame-index payload from a manifest and the dataset exports."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    frames = manifest["frames"]
    indexes = load_dataset_images(
        datasets_root, wanted={frame["image"] for frame in frames})
    return {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "datasets": dict(DATASETS),
        "frames": build_frames(frames, indexes),
    }


def write_index(out_path: str | Path, manifest_path: str | Path = DEFAULT_MANIFEST,
                datasets_root: str | Path = DEFAULT_DATASETS_ROOT) -> Path:
    """Build the index and write it as JSON; returns the written path."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = build_index(manifest_path, datasets_root)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--datasets-root", default=str(DEFAULT_DATASETS_ROOT))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    out = write_index(args.out, args.manifest, args.datasets_root)
    frames = json.loads(out.read_text(encoding="utf-8"))["frames"]
    print(f"wrote {out} ({len(frames)} frames resolved)")


if __name__ == "__main__":
    main()

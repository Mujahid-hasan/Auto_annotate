#!/usr/bin/env python3
"""Open one manifest-verified working crop by opaque crop ID."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pipeline
from hitl_round import ScopeError, WorkingScope


def platform_open(path: Path) -> None:
    """Open ``path`` with the operating system's default image viewer."""
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    command = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.run([command, str(path)], check=True)


def view_crop(scope: WorkingScope, crop_id: str,
              opener: Callable[[Path], object] = platform_open) -> Path:
    """Verify and open one exact working-manifest crop; accept no file path."""
    path = scope.resolve_crop(crop_id)
    opener(path)
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("crop_id", help="opaque crop_id from the HITL queue")
    args = parser.parse_args(argv)
    try:
        path = view_crop(
            WorkingScope(pipeline.context_from_args(args)), args.crop_id)
    except (ScopeError, OSError, subprocess.SubprocessError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

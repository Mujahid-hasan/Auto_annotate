"""Tighten stage: SAM3 box refinement with per-box failure accounting.

The SAM3 client (Task 2.3) refines one prompted box: ``tighten(image_path,
box, cls) -> Box``. The stage applies it to every box, in order. A success
replaces the box: the class is the prompt's (a client answer never changes
identity), the geometry and score are the client's clamped to the frame,
and the provenance keeps the original sources plus ``tighten``. A failure
(any exception from the client) keeps the ORIGINAL box and counts one
``tighten_failed`` - a box is never dropped silently.

Counts are the Stage's side output: the Stage signature returns boxes only,
so the stage records them on ``ctx.stage_counts`` and ``run_frame`` merges
them into the prediction's ``stages`` map (``{"in": ..., "out": ...,
"tighten_failed": ...}``). Interrupts (``BaseException``) are not service
failures and propagate.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from . import Box, Stage
from .tile import clamp_box


class Tightener(Protocol):
    """The SAM3-like client this stage needs (Task 2.3)."""

    def tighten(self, image_path: Path, box: Box, cls: str) -> Box:
        """Refine one prompted box; raise when the service fails."""


def _tagged(sources: tuple[str, ...], source: str) -> tuple[str, ...]:
    """Append one provenance tag, never duplicating an existing one."""
    if source in sources:
        return sources
    return sources + (source,)


def make_tighten(tightener: Tightener) -> Stage:
    """Build the ``tighten`` stage for a registry."""

    def tighten_stage(ctx, boxes):
        refined: list[Box] = []
        failed = 0
        for box in boxes:
            try:
                tightened = tightener.tighten(ctx.frame_path, box, box.cls)
            except Exception:
                # Accounted for below; the box itself is kept unchanged.
                failed += 1
                refined.append(box)
                continue
            refined.append(Box(
                box.cls, clamp_box(tightened.xyxy, ctx.image_size),
                tightened.score, _tagged(box.sources, "tighten")))
        ctx.stage_counts.setdefault("tighten", {})["tighten_failed"] = failed
        return refined

    return tighten_stage

"""Stage interface shared by every experiment stage (plan Section 6.2).

A stage is a pure ``(context, boxes) -> boxes`` function over whole-frame
coordinates. ``Box`` carries one of the three canonical classes only; a tile
is not a class, so tiling stays internal to the stages that use it
(``stages.tile`` is a geometry helper, not a stage).

These types live here, not in the ``run_arm`` CLI: a CLI script must not be
the import source for library stages. ``run_arm`` re-exports them, so
``from run_arm import Box`` keeps working.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class Box:
    """One predicted box in whole-frame coordinates."""

    cls: str
    xyxy: tuple[float, float, float, float]
    score: float
    sources: tuple[str, ...] = ()


@dataclass
class FrameContext:
    """One frame handed to every stage (Section 6.2).

    Field order is the plan's, so positional construction works:
    ``FrameContext(frame_path, image_size, arm, seed, services)``.
    ``image_size`` is (width, height), computed eagerly by the runner from
    its injected ``size_probe`` (PIL's header read in real runs): a header
    read per frame is negligible and no stage ever opens the image itself.

    ``stage_counts`` is the stages' side-output channel, appended after the
    plan's five fields: the Stage signature returns boxes only, so a stage
    records per-stage numbers here (e.g. ``{"tighten": {"tighten_failed":
    1}}``) and ``run_frame`` merges them into the prediction's ``stages``
    map. It is a fresh dict per context, keyed by stage name.
    """

    frame_path: Path
    image_size: tuple[int, int]
    arm: str
    seed: int
    services: object = None
    stage_counts: dict[str, dict[str, int | float]] = field(
        default_factory=dict)


# Section 6.2's stage signature: pure (context, boxes) -> boxes.
Stage = Callable[[FrameContext, list[Box]], list[Box]]

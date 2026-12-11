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
from typing import Callable, Protocol, Sequence


@dataclass(frozen=True)
class Box:
    """One predicted box in whole-frame coordinates."""

    cls: str
    xyxy: tuple[float, float, float, float]
    score: float
    sources: tuple[str, ...] = ()


class ProvenanceSink(Protocol):
    """The optional sidecar recorder a stage may write through.

    ``experiment.record.ProvenanceRecorder`` is the real implementation; the
    protocol keeps the stage interface independent of the store module.
    """

    def record_verify(self, *, cls: str, xyxy, score: float,
                      decision: str, reason: str, reply: str = "") -> None:
        """Buffer one verify-box provenance row for the current frame."""

    def record_tiles(self, *, image_size, tile_size: int, overlap: float,
                     windows: Sequence[tuple[int, int, int, int]]) -> None:
        """Buffer one tile-window provenance row for the current frame."""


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

    ``provenance`` is the optional sidecar sink, appended last: a stage that
    wants to record what it saw, kept or dropped calls it (verify, detect);
    tests and callers that do not record leave it None.
    """

    frame_path: Path
    image_size: tuple[int, int]
    arm: str
    seed: int
    services: object = None
    stage_counts: dict[str, dict[str, int | float]] = field(
        default_factory=dict)
    provenance: ProvenanceSink | None = None


# Section 6.2's stage signature: pure (context, boxes) -> boxes.
Stage = Callable[[FrameContext, list[Box]], list[Box]]

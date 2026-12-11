"""find_all stage: SAM3 concept search as a recall auditor.

The SAM3 client (Task 2.3) answers ``find_all(image_path, concept) ->
list[Box]`` for one concept phrase. Its ``Box.cls`` is the concept text
verbatim (a documented deviation), so mapping a found box to the arm's
canonical class is this stage's job. The mapping is injected config data -
``concept -> canonical class`` - so class knowledge is never hardcoded here
in a second place.

The stage ADDS boxes to the frame: the output is the incoming boxes plus the
accepted concept boxes. A found box is dropped as a duplicate when its IoU
with an already present box is >= 0.5. Coverage is ANY-class, not
same-class: the canonical classes are mutually exclusive categories of
object, so a concept box sitting on an existing box is that same object
already annotated - under whatever label - and adding it again would double
count it. The same rule dedupes new boxes against each other.

A candidate whose SAM3 score is below the arm's ``min_score`` floor is
dropped before dedupe and before the ``max_new`` cap, so the cap only ever
spends its slots on surviving boxes. The default ``min_score`` is 0.0:
every candidate survives, exactly the pre-floor behavior.

Accepted boxes keep the client's SAM3 concept score, keep the client's
provenance and gain ``find_all``. At most ``max_new`` boxes are added per
frame; when more survive dedupe, the highest scores win (stable sort, so
ties keep config order then the client's order).

A client failure for one concept is counted (``find_all_error``) and the
other concepts still run - a service error is never "nothing found" (error
rule E1) and never drops an existing box. Interrupts (``BaseException``) are
not service failures and propagate.

Counts are the Stage's side output on ``ctx.stage_counts["find_all"]``:
``candidates`` (boxes the client returned), ``below_min_score`` (dropped by
the score floor), ``duplicates``, ``added``, ``capped``, ``invalid``
(clamped away) and ``find_all_error`` (failed concept calls). Every
candidate lands in exactly one of below_min_score/invalid/duplicates/
capped/added.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Mapping, Protocol

from vlm import iou

from . import Box, Stage
from .tile import clamp_box

SOURCE = "find_all"

# A concept box this close to a known box is that object, not a new one.
DUPLICATE_IOU = 0.5

# No score floor by default: every SAM3 candidate survives, as before.
DEFAULT_MIN_SCORE = 0.0


class ConceptFinder(Protocol):
    """The SAM3-like client this stage needs (Task 2.3)."""

    def find_all(self, image_path: Path, concept: str,
                 min_score: float = 0.0) -> list[Box]:
        """Every instance of one concept in one frame; raise on failure."""


def _tagged(sources: tuple[str, ...], source: str) -> tuple[str, ...]:
    """Append one provenance tag, never duplicating an existing one."""
    if source in sources:
        return sources
    return sources + (source,)


def _checked_max_new(max_new: int) -> int:
    """The per-frame cap, validated where it is bound."""
    if (isinstance(max_new, bool) or not isinstance(max_new, int)
            or max_new < 0):
        raise ValueError(
            f"max_new: expected a non-negative integer, got {max_new!r}")
    return max_new


def _checked_min_score(min_score: float) -> float:
    """The SAM3 score floor, validated where it is bound.

    Exactly a number in [0, 1] - never a bool (``True`` would silently mean
    a floor of 1.0), a string from a hand-edited config, or NaN (which
    defeats every comparison and would silently keep everything).
    """
    if (isinstance(min_score, bool)
            or not isinstance(min_score, (int, float))
            or not math.isfinite(min_score)
            or not 0.0 <= min_score <= 1.0):
        raise ValueError(
            f"min_score: expected a number in [0, 1], got {min_score!r}")
    return float(min_score)


def _checked_concepts(concepts: Mapping[str, str]) -> dict[str, str]:
    """The concept -> canonical class mapping, validated.

    The canonical class names themselves are the arm's config; this only
    requires non-empty text on both sides, never a hardcoded class list.
    """
    if not isinstance(concepts, Mapping) or not concepts:
        raise ValueError(
            "concepts: expected a non-empty mapping of concept -> class")
    checked: dict[str, str] = {}
    for concept, cls in concepts.items():
        if not isinstance(concept, str) or not concept.strip():
            raise ValueError(
                f"concepts: expected non-empty concept text, got {concept!r}")
        if not isinstance(cls, str) or not cls.strip():
            raise ValueError(
                f"concepts[{concept!r}]: expected a non-empty class, "
                f"got {cls!r}")
        checked[concept] = cls
    return checked


def make_find_all(finder: ConceptFinder, concepts: Mapping[str, str],
                  *, max_new: int, min_score: float = DEFAULT_MIN_SCORE
                  ) -> Stage:
    """Build the ``find_all`` stage for a registry.

    ``concepts`` maps each SAM3 concept phrase to the canonical class its
    boxes become, in the order the client is asked; ``max_new`` caps how
    many boxes the auditor may add to one frame; ``min_score`` is the SAM3
    score floor applied before dedupe and the cap (0.0 keeps everything).
    """
    concepts = _checked_concepts(concepts)
    max_new = _checked_max_new(max_new)
    min_score = _checked_min_score(min_score)

    def find_all_stage(ctx, boxes):
        counts = {"candidates": 0, "below_min_score": 0, "duplicates": 0,
                  "added": 0, "capped": 0, "invalid": 0, "find_all_error": 0}
        candidates: list[Box] = []
        for concept, cls in concepts.items():
            try:
                found = finder.find_all(ctx.frame_path, concept)
            except Exception:
                # Accounted for below; the existing boxes are untouched.
                counts["find_all_error"] += 1
                continue
            for box in found:
                counts["candidates"] += 1
                if box.score < min_score:
                    counts["below_min_score"] += 1
                    continue
                xyxy = clamp_box(box.xyxy, ctx.image_size)
                if xyxy[2] <= xyxy[0] or xyxy[3] <= xyxy[1]:
                    counts["invalid"] += 1
                    continue
                candidates.append(Box(
                    cls, xyxy, box.score, _tagged(box.sources, SOURCE)))
        # Best concept score first (stable: config order, then the
        # client's order on ties), so the cap keeps the confident boxes.
        candidates.sort(key=lambda box: -box.score)
        accepted: list[Box] = []
        for candidate in candidates:
            if any(iou(candidate.xyxy, known.xyxy) >= DUPLICATE_IOU
                   for known in (*boxes, *accepted)):
                counts["duplicates"] += 1
            elif len(accepted) >= max_new:
                counts["capped"] += 1
            else:
                accepted.append(candidate)
        counts["added"] = len(accepted)
        ctx.stage_counts["find_all"] = counts
        return [*boxes, *accepted]

    return find_all_stage

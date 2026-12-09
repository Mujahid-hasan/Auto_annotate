"""Verify stage: the VLM's feature answers decide whether a box is kept.

Each box is cropped (padded) from its frame and sent to the VLM together with
its class's feature question; the verdict is then computed HERE from the
observable answers and the class's feature rule, so the model is never asked
to affirm the target class.

Class knowledge lives in the discriminator yaml files, not in this module:
``load_discriminator_spec`` parses one file into a ``DiscriminatorSpec`` and
the stage receives a class -> spec mapping as injected data. The question
text, the boolean keys and every rule key come from that spec.

Failure policy (error rule E1, fail-open on errors, fail-closed on answers):

* rule yes         -> keep the box, tagged ``verify`` in its sources;
* rule no          -> drop it (a parsed no is never retried or overridden);
* service/parse error, or an answer set with nothing usable
                    -> KEEP the box and count ``verify_error``;
* class with no spec -> pass the box through untouched and count ``no_spec``.

A box is never dropped silently. Interrupts (``BaseException``) are not
service failures and propagate.

The VLM is asked about an in-memory JPEG crop: ``crop_frame`` cuts it with
the shared ``vlm.crop_b64`` helper and ``VlmVerifier.verify_b64`` takes the
already-encoded payload, so no temp crop file is ever written (a file per box
would buy nothing the client's path API does not already do).

Counts are the Stage's side output on ``ctx.stage_counts["verify"]``:
``accepted``, ``rejected``, ``verify_error`` and ``no_spec``.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol, Sequence

import yaml
from PIL import Image

import verify as feature_rules  # the existing full-rule implementation
from selection import REQUIRED_KEYS
from vlm import crop_b64

from . import Box, Stage

# The yaml's non-boolean question, read by the rule's tip keys. It is the key
# ``verdict_from_features`` reads from the feature mapping.
TIP_KEY = "tip"


@dataclass(frozen=True)
class DiscriminatorSpec:
    """One class's verification question and rule, loaded from its yaml."""

    cls: str
    labels: tuple[str, ...]
    question: str
    rule: dict


def load_discriminator_spec(path: str | Path) -> DiscriminatorSpec:
    """Parse one discriminator yaml into a ``DiscriminatorSpec``.

    This is the one yaml-file-to-spec loader: the question text, the labels
    and every rule key come from the file, so no class knowledge is copied
    into code. A missing required key, a non-mapping file, a missing
    ``meta.class`` or an empty question/rule raises ``ValueError`` naming the
    file.
    """
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(
            f"{path}: cannot read discriminator config: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(
            f"{path}: expected a mapping, got {type(raw).__name__}")
    missing = [key for key in REQUIRED_KEYS if key not in raw]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    cls = (raw.get("meta") or {}).get("class")
    if not isinstance(cls, str) or not cls:
        raise ValueError(f"{path}: meta.class: expected a non-empty string")
    question = raw["feature_question"]
    if not isinstance(question, str) or not question.strip():
        raise ValueError(f"{path}: feature_question: expected non-empty text")
    rule = raw["feature_rule"]
    if not isinstance(rule, dict) or not rule:
        raise ValueError(f"{path}: feature_rule: expected a non-empty mapping")
    labels = raw["labels"]
    if (not isinstance(labels, list)
            or not all(isinstance(label, str) for label in labels)):
        raise ValueError(f"{path}: labels: expected a list of strings")
    return DiscriminatorSpec(
        cls=cls, labels=tuple(labels), question=question, rule=dict(rule))


class FeatureVerifier(Protocol):
    """The VLM feature-question client this stage needs (Task 2.4)."""

    def verify_b64(self, image_b64: str, prompt: str, keys: Sequence[str],
                   text_keys: Sequence[str] = ()
                   ) -> Mapping[str, bool | str]:
        """Answer the feature questions about one encoded crop."""


class Cropper(Protocol):
    """Cuts one padded box out of a frame as an encoded JPEG payload."""

    def __call__(self, frame_path: Path, box: Box, pad: float) -> str: ...


def crop_frame(frame_path: Path, box: Box, pad: float) -> str:
    """Base64 JPEG of ``box`` (padded by ``pad`` of its size) from a frame.

    Uses the shared ``vlm.crop_b64`` helper: native resolution, nearest
    resampling, the padding clamped to the frame. The frame is opened per
    box; a caching cropper can be injected instead.
    """
    with Image.open(frame_path) as image:
        return crop_b64(image.convert("RGB"), box.xyxy, pad=pad)


def _tagged(sources: tuple[str, ...], source: str) -> tuple[str, ...]:
    """Append one provenance tag, never duplicating an existing one."""
    if source in sources:
        return sources
    return sources + (source,)


def _text_keys(rule: dict) -> tuple[str, ...]:
    """The non-boolean questions this rule actually reads."""
    if "veto_tips" in rule or "allowed_tips" in rule:
        return (TIP_KEY,)
    return ()


def _checked_pad(pad: float) -> float:
    """One padding fraction, validated where it is bound."""
    if (isinstance(pad, bool) or not isinstance(pad, (int, float))
            or pad < 0):
        raise ValueError(
            f"pad: expected a non-negative number, got {pad!r}")
    return float(pad)


def make_verify(
        verifier: FeatureVerifier,
        specs: Mapping[str, DiscriminatorSpec],
        *,
        cropper: Cropper = crop_frame,
        pad: float = 0.0) -> Stage:
    """Build the ``verify`` stage for a registry.

    ``specs`` maps a box class to its loaded spec; ``load_discriminator_spec``
    is how a caller fills it. ``cropper`` turns a frame and a box into the
    encoded crop the verifier reads, and ``pad`` is the crop padding as a
    fraction of the box size.
    """
    pad = _checked_pad(pad)

    def verify_stage(ctx, boxes):
        kept: list[Box] = []
        counts = {"accepted": 0, "rejected": 0,
                  "verify_error": 0, "no_spec": 0}
        for box in boxes:
            spec = specs.get(box.cls)
            if spec is None:
                counts["no_spec"] += 1
                kept.append(box)
                continue
            try:
                answers = verifier.verify_b64(
                    cropper(ctx.frame_path, box, pad),
                    feature_rules.feature_prompt(spec.question),
                    feature_rules.feature_keys(spec.rule),
                    text_keys=_text_keys(spec.rule))
            except Exception:
                # Accounted for below; the box itself is kept unchanged.
                counts["verify_error"] += 1
                kept.append(box)
                continue
            verdict = feature_rules.verdict_from_features(
                dict(answers), spec.rule)
            if verdict is None:
                # Nothing usable parsed: not a no, so it is an error.
                counts["verify_error"] += 1
                kept.append(box)
            elif verdict:
                counts["accepted"] += 1
                kept.append(Box(
                    box.cls, box.xyxy, box.score,
                    _tagged(box.sources, "verify")))
            else:
                counts["rejected"] += 1
        ctx.stage_counts["verify"] = counts
        return kept

    return verify_stage

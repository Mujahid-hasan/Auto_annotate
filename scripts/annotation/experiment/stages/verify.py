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

* ``score >= protect_score``
                    -> skip the VLM, keep the box, tag ``verify_skipped``
                       and count ``skipped`` (the score gate);
* rule yes         -> keep the box, tagged ``verify`` in its sources;
* rule no, backed by a parsed negative
                    -> drop it (a parsed no is never retried or overridden);
* rule no, but only because a question went unanswered
                    -> KEEP the box and count ``ambiguous``: the rule reads a
                       missing answer as not-yes, and an inferred no is not
                       evidence the model gave;
* service/parse error, or an answer set with nothing usable
                    -> KEEP the box and count ``verify_error``;
* class with no spec -> pass the box through untouched and count ``no_spec``.

A box is never dropped without a parsed negative, and never dropped
silently. Interrupts (``BaseException``) are not service failures and
propagate.

The VLM is asked about an in-memory JPEG crop: ``crop_frame`` cuts it with
the shared ``vlm.crop_b64`` helper and ``VlmVerifier.verify_b64`` takes the
already-encoded payload, so no temp crop file is ever written (a file per box
would buy nothing the client's path API does not already do).

Counts are the Stage's side output on ``ctx.stage_counts["verify"]``:
``accepted``, ``rejected``, ``verify_error`` and ``no_spec``.

When the context carries a provenance sink, every evaluated box is also
recorded there (``verify_boxes.jsonl``): class, box, score, kept/dropped,
the reason and a bounded excerpt of the reply. Recording never changes what
the stage returns.
"""
from __future__ import annotations

import json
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

# The score gate: a detector box at or above this score is kept without
# asking the VLM. Justification is measured, not assumed - in the A3 pilot
# the VLM's rejections above 0.5 were 10 TP / 4 FP, below it 5 TP / 11 FP -
# and every threshold in [0.4, 0.7] rescued at least as many TPs as FPs, so
# 0.5 is the middle of a stable region, not a fitted optimum. ``None``
# disables the gate; an arm can override it with ``verify.protect_score``.
DEFAULT_PROTECT_SCORE = 0.5

# Provenance tag for a box the score gate kept without a VLM verdict. It is
# deliberately not ``verify``: the terminal ``verified_only`` fuse rule must
# never treat a skipped box as verified evidence.
SKIPPED_SOURCE = "verify_skipped"

# The provenance tag a VLM-confirmed box carries.
VERIFIED_SOURCE = "verify"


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


def _answers_text(answers: Mapping[str, bool | str]) -> str:
    """The parsed reply as one line; the provenance sink bounds its length."""
    return json.dumps(dict(answers), sort_keys=True, default=str)


def _record(ctx, box: Box, decision: str, reason: str,
            reply: str = "") -> None:
    """Record one box decision when the context has a provenance sink."""
    if ctx.provenance is not None:
        ctx.provenance.record_verify(
            cls=box.cls, xyxy=box.xyxy, score=box.score,
            decision=decision, reason=reason, reply=reply)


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


def _checked_protect_score(protect_score: float | None) -> float | None:
    """The score gate's line, validated where it is bound (None = off)."""
    if protect_score is None:
        return None
    if (isinstance(protect_score, bool)
            or not isinstance(protect_score, (int, float))
            or not 0.0 <= protect_score <= 1.0):
        raise ValueError(
            "protect_score: expected None or a number in [0, 1], got "
            f"{protect_score!r}")
    return float(protect_score)


def _optimistic_answers(
        answers: Mapping[str, bool | str], rule: dict
        ) -> dict[str, bool | str]:
    """The answers, missing rule questions filled in the model's favour.

    A rule reads three kinds of question: required evidence
    (``require_all``), veto flags (``veto_flags``) and the free-text tip.
    Each missing one is filled with the value that cannot cause a no -
    required yes, veto no, an allowed tip - so the rule's verdict on the
    result is a no only when an answer the model actually gave causes it.
    """
    filled: dict[str, bool | str] = dict(answers)
    for key in rule.get("require_all", []):
        filled.setdefault(key, True)
    for key in rule.get("veto_flags", []):
        filled.setdefault(key, False)
    if not filled.get(TIP_KEY) and (
            "veto_tips" in rule or "allowed_tips" in rule):
        allowed = rule.get("allowed_tips") or []
        filled[TIP_KEY] = str(allowed[0]).lower() if allowed else ""
    return filled


def _clear_negative(
        answers: Mapping[str, bool | str], rule: dict) -> bool:
    """True when the rule's no cannot be explained by an unanswered question.

    This is the bound on dropping: the rule reads a missing answer as
    not-yes, so a partial reply can produce a no with no negative in it.
    A no that survives answering every missing question in the model's
    favour was caused by a parsed negative (a required answer of no, a veto
    flag of yes, a vetoed or unlisted tip) and only that no drops a box.
    """
    return feature_rules.verdict_from_features(
        _optimistic_answers(answers, rule), rule) is False


def make_verify(
        verifier: FeatureVerifier,
        specs: Mapping[str, DiscriminatorSpec],
        *,
        cropper: Cropper = crop_frame,
        pad: float = 0.0,
        protect_score: float | None = DEFAULT_PROTECT_SCORE) -> Stage:
    """Build the ``verify`` stage for a registry.

    ``specs`` maps a box class to its loaded spec; ``load_discriminator_spec``
    is how a caller fills it. ``cropper`` turns a frame and a box into the
    encoded crop the verifier reads, and ``pad`` is the crop padding as a
    fraction of the box size. ``protect_score`` is the score gate's line: a
    box at or above it is kept without a VLM call (None disables the gate).
    """
    pad = _checked_pad(pad)
    protect_score = _checked_protect_score(protect_score)

    def verify_stage(ctx, boxes):
        kept: list[Box] = []
        counts = {"accepted": 0, "rejected": 0, "verify_error": 0,
                  "no_spec": 0, "skipped": 0, "ambiguous": 0}
        for box in boxes:
            spec = specs.get(box.cls)
            if spec is None:
                counts["no_spec"] += 1
                _record(ctx, box, "kept", "no_spec")
                kept.append(box)
                continue
            if protect_score is not None and box.score >= protect_score:
                # A confident box is kept without asking the VLM. The tag
                # says so, so no consumer mistakes it for a verified box.
                counts["skipped"] += 1
                _record(ctx, box, "kept", "score_gate")
                kept.append(Box(
                    box.cls, box.xyxy, box.score,
                    _tagged(box.sources, SKIPPED_SOURCE)))
                continue
            try:
                answers = verifier.verify_b64(
                    cropper(ctx.frame_path, box, pad),
                    feature_rules.feature_prompt(spec.question),
                    feature_rules.feature_keys(spec.rule),
                    text_keys=_text_keys(spec.rule))
            except Exception as exc:
                # Accounted for below; the box itself is kept unchanged.
                counts["verify_error"] += 1
                _record(ctx, box, "kept", "verify_error",
                        f"{type(exc).__name__}: {exc}")
                kept.append(box)
                continue
            answers = dict(answers)
            verdict = feature_rules.verdict_from_features(answers, spec.rule)
            if verdict is None:
                # Nothing usable parsed: not a no, so it is an error.
                counts["verify_error"] += 1
                _record(ctx, box, "kept", "verify_error",
                        _answers_text(answers))
                kept.append(box)
            elif verdict:
                counts["accepted"] += 1
                _record(ctx, box, "kept", "yes", _answers_text(answers))
                kept.append(Box(
                    box.cls, box.xyxy, box.score,
                    _tagged(box.sources, VERIFIED_SOURCE)))
            elif _clear_negative(answers, spec.rule):
                counts["rejected"] += 1
                _record(ctx, box, "dropped", "clear_negative",
                        _answers_text(answers))
            else:
                # The no rests on a question the model never answered:
                # keep the box and make the ambiguity visible.
                counts["ambiguous"] += 1
                _record(ctx, box, "kept", "ambiguous",
                        _answers_text(answers))
                kept.append(box)
        ctx.stage_counts["verify"] = counts
        return kept

    return verify_stage

"""VLM verifier client: ask the feature questions, parse the answers.

Wraps the existing VLM call path in ``scripts/annotation/vlm.py``
(``call_vlm``, ``encode_jpeg``): the HTTP request, its 900 s timeout and its
two retries on connection errors are not duplicated here. Contract:
``docs/experiments/services.md`` section 3 - POST ``/v1/chat/completions``
on the Qwen3-VL server.

The model answers observable feature questions (see
``configs/discriminators_telehandler.yaml`` -> ``feature_question``), and
the verdict is computed from those answers, never asked of the model
(``feature_rule``). Model replies are messy text - prose, fences, single
quotes, trailing commas, ``Yes``/``NO``/``true`` - so parsing is defensive
and anything unusable raises ``VlmParseError`` instead of guessing.
"""
from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from PIL import Image

from vlm import call_vlm, encode_jpeg


class VlmParseError(ValueError):
    """The VLM reply did not contain usable yes/no feature answers."""


# Answer spellings a model actually produces for a boolean question.
_YES = frozenset({"yes", "y", "true", "1"})
_NO = frozenset({"no", "n", "false", "0"})

# A comma directly before a closing bracket is the most common JSON slip.
_TRAILING_COMMA = re.compile(r",\s*([}\]])")


def encode_image(path: str | Path) -> str:
    """Base64 JPEG payload for an image file, via ``vlm.encode_jpeg``.

    Any image PIL can read is accepted and re-encoded as JPEG, so the
    ``data:image/jpeg;base64,...`` payload ``call_vlm`` builds is always
    truthful about its format. Crop sizing is the caller's contract: no
    MAX_PIXELS guard is applied here.
    """
    with Image.open(path) as image:
        return encode_jpeg(image.convert("RGB"))


def _balanced_span(text: str, start: int) -> str | None:
    """The balanced ``{...}`` block opening at ``start``, if it closes.

    Braces inside JSON strings do not count, so a tip like
    ``"bucket {wide}"`` cannot end the block early. An unbalanced block
    returns None, leaving later ``{`` positions to be tried.
    """
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _parse_object(block: str) -> dict[str, object] | None:
    """One object from one span, or None.

    JSON is tried first, then the same text with trailing commas removed,
    then Python-literal syntax (single quotes, ``True``/``False``).
    """
    for candidate in (block, _TRAILING_COMMA.sub(r"\1", block)):
        try:
            obj = json.loads(candidate)
        except ValueError:
            try:
                obj = ast.literal_eval(candidate)
            except (ValueError, SyntaxError):
                continue
        if isinstance(obj, dict):
            return obj
    return None


def _load_object(text: str, keys: Sequence[str] | None = None
                 ) -> dict[str, object]:
    """First parseable object in the reply; fences and prose are skipped.

    Every ``{`` is tried in order, so a prose brace or an echoed schema
    template before the real answer does not hide it. With ``keys``, the
    first object containing a requested key wins over an earlier object
    that parses but answers none of them.
    """
    fallback = None
    for start, char in enumerate(text):
        if char != "{":
            continue
        span = _balanced_span(text, start)
        if span is None:
            continue
        obj = _parse_object(span)
        if obj is None:
            continue
        if keys is None or any(key in obj for key in keys):
            return obj
        if fallback is None:
            fallback = obj
    if fallback is not None:
        return fallback
    raise VlmParseError(f"no JSON object in reply: {text[:120]!r}")


def _as_bool(key: str, value) -> bool:
    """Normalize one answer to a bool; anything else is unparseable."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        word = value.strip().lower().rstrip(".")
        if word in _YES:
            return True
        if word in _NO:
            return False
    raise VlmParseError(f"{key}: expected a yes/no answer, got {value!r}")


def parse_answers(text: str, keys: Sequence[str] | None = None,
                  text_keys: Sequence[str] = ()) -> dict[str, bool | str]:
    """Parse the feature answers out of one messy model reply.

    Every ``{`` in the reply is tried in order and the first complete
    object that parses is used (markdown fences and prose around it are
    ignored); every yes/no answer is normalized to a bool:
    ``yes``/``y``/``true``/``1`` -> True,
    ``no``/``n``/``false``/``0`` -> False.

    With ``keys``, only those questions are parsed and an absent one is
    simply left out (the rule treats a missing answer as not-yes); this is
    how the yaml's non-boolean ``tip`` question is skipped. Without it,
    every entry of the object must be a yes/no answer.

    ``text_keys`` are the free-text questions (the yaml's ``tip``): they
    are returned as stripped lowercase strings, never as bools. Use this
    only for questions whose answer is not yes/no - a tip like ``forks``
    fed to the boolean parser would raise.

    A reply with no complete object, or an answer that is not yes/no,
    raises ``VlmParseError``.
    """
    obj = _load_object(text, keys)
    if keys is None:
        keys = [key for key in obj if key not in text_keys]
    answers: dict[str, bool | str] = {}
    for key in keys:
        if key in obj:
            answers[key] = _as_bool(key, obj[key])
    for key in text_keys:
        if key in obj:
            value = obj[key]
            answers[key] = "" if value is None else str(value).strip().lower()
    return answers


def is_machine(answers: Mapping[str, bool],
               required: Sequence[str]) -> bool:
    """The positive-evidence rule: every required answer is yes.

    This is ``all(required)`` over the answers: a missing required key
    counts as not-yes, and extra keys are ignored. An empty ``required``
    is vacuously true - the caller's rule (the yaml's ``require_all``)
    always names at least one question.
    """
    return all(answers.get(key) for key in required)


def _reply_text(out: dict) -> str:
    """The assistant text out of one chat-completions response."""
    try:
        content = out["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise VlmParseError(
            f"reply has no choices[0].message.content: {exc}") from exc
    if not isinstance(content, str):
        raise VlmParseError(
            "choices[0].message.content: expected text, "
            f"got {type(content).__name__}")
    return content


class VlmVerifier:
    """Feature-question verifier over the shared VLM call path.

    ``call`` is the network seam: ``call(image_b64, prompt)`` returns
    ``(response, seconds)`` exactly like ``vlm.call_vlm``, which is the
    default. Tests inject a fake, so no test touches the server.
    """

    def __init__(self, call: Callable[[str, str], tuple[dict, float]]
                 | None = None):
        self._call = call_vlm if call is None else call

    def verify(self, image_path: str | Path, prompt: str,
               keys: Sequence[str],
               text_keys: Sequence[str] = ()) -> dict[str, bool | str]:
        """Ask the feature questions about one crop; return the answers.

        ``prompt`` is the feature-question text (the yaml's
        ``feature_question``) and ``image_path`` any image PIL can read.
        ``keys`` is required - the questions to parse - because the yaml
        also asks a non-boolean ``tip`` question that must be skipped; it
        is forwarded to ``parse_answers``, with ``text_keys`` for the
        free-text questions a rule reads (the tip). A transport error from
        the call propagates unchanged: it is a service failure, not an
        unparseable answer.
        """
        return self.verify_b64(
            encode_image(image_path), prompt, keys, text_keys=text_keys)

    def verify_b64(self, image_b64: str, prompt: str,
                   keys: Sequence[str],
                   text_keys: Sequence[str] = ()) -> dict[str, bool | str]:
        """Ask the feature questions about an already-encoded JPEG crop.

        The in-memory entry point: a stage that crops the frame itself
        (``vlm.crop_b64`` returns base64) never writes a temp image. Same
        request and parsing as ``verify``, which encodes a file first.
        """
        out, _seconds = self._call(image_b64, prompt)
        return parse_answers(_reply_text(out), keys=keys, text_keys=text_keys)

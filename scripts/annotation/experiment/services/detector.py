"""Detector client for our YOLO11l service.

The service is ours (``/home/muja/detector-ours`` on 192.168.55.23):
``yolo11_det.pt``, the YOLO11l ``combined_v5`` checkpoint, served at
``http://192.168.55.23:8092``. Contract:
``docs/experiments/services.md`` section 2 - ``GET /health`` and
``POST /detect`` (multipart file upload). This client speaks only
``/detect`` and returns ``Box`` objects in the uploaded image's own pixel
coordinates; mapping tiles back to the frame is the ``detect`` stage's
job (``experiment.stages.detect``).

HTTP goes through ``urllib.request`` like the rest of the annotation
scripts (``vlm.py``). Exactly one retry is made on a connection error: a
timeout or an HTTP error is a service failure, not a flaky socket, and is
never retried. Transport and protocol failures surface as
``ServiceError`` naming the URL; an image path that cannot be read is the
caller's error and stays a ``FileNotFoundError``.
"""
from __future__ import annotations

import http.client
import json
import math
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from ..stages import Box
from . import ServiceError

# The service's raw -> canonical class names (its /health canonical_map),
# plus the canonical names themselves. A reply naming anything else is
# not a box this experiment keeps.
CANONICAL_MAP = {
    "person": "person",
    "telehandler": "telehandler",
    "concrete_mixer_truck": "mixer",
    "mixer": "mixer",
}

# urllib applies ONE socket timeout to the connect and to every read, so
# the doc's separate "5 s connect / 30 s read" recommendation cannot be
# expressed here. 30 s is the slowest recommended read; a LAN connect is
# far below it. Detection itself is ~0.1-0.3 s warm and ~2.3 s cold.
DEFAULT_TIMEOUT_S = 30.0

# One retry after a dropped connection, with a short pause first.
_RETRY_BACKOFF_S = 0.5


def _multipart(field: str, filename: str, payload: bytes
               ) -> tuple[bytes, str]:
    """Encode one file field as multipart/form-data.

    Returns the request body and its Content-Type header (which carries
    the random boundary). The file is sent as an opaque octet stream:
    the service decodes the image itself.
    """
    boundary = uuid.uuid4().hex
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; '
        f'filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n").encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    return head + payload + tail, f"multipart/form-data; boundary={boundary}"


def _is_connection_error(exc: BaseException) -> bool:
    """A dropped or refused connection - retryable once.

    Timeouts are deliberately NOT connection errors for the retry rule:
    a slow detection means the service is busy, and retrying doubles the
    wait. ``urllib`` wraps socket errors in ``URLError``, hence the
    unwrapping.
    """
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    return isinstance(reason, ConnectionError)


def _canonical(name: object) -> str | None:
    """The canonical class for a raw or canonical name, else None."""
    if not isinstance(name, str):
        return None
    return CANONICAL_MAP.get(name.strip().lower())


def _xyxy(raw: object) -> tuple[float, float, float, float] | None:
    """Four finite, ordered coordinates as floats, or None.

    ``json.loads`` happily parses ``NaN``/``Infinity``, and NaN defeats
    every later comparison (clamping included), so non-finite values and
    inverted boxes are rejected here.
    """
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(value) for value in raw)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _score(raw: object) -> float | None:
    """A confidence in [0, 1], or None.

    JSON ``true`` is an int in Python and would otherwise become 1.0, a
    perfect score that could win NMS - so bools, strings, missing values
    and out-of-range or non-finite numbers are all rejected.
    """
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        return None
    return value


def _http_detail(exc: urllib.error.HTTPError, limit: int = 500) -> str:
    """The error body for the message, bounded and best-effort.

    An error reply is diagnostics, not data: a body that cannot be read
    (or is huge) must never mask the HTTP status itself.
    """
    try:
        body = exc.read(limit)
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    return body.decode("utf-8", "replace").strip()


def _parse_boxes(payload: object, url: str) -> list[Box]:
    """The canonical boxes of one /detect reply, in the service's order.

    The reply's ``boxes`` are already filtered by the service, but this is
    the trust boundary: the documented ``boxes`` key is required, each
    entry is re-checked, and entries are skipped only with a counted
    reason. Contract drift must not read as "no detections": a non-empty
    list that parses to nothing raises ``ServiceError`` naming the URL,
    the count and every skip reason.
    """
    if not isinstance(payload, dict):
        raise ServiceError(f"detector {url}: reply is not a JSON object")
    if "boxes" not in payload:
        raise ServiceError(f"detector {url}: reply has no 'boxes' key")
    raw_boxes = payload["boxes"]
    if not isinstance(raw_boxes, list):
        raise ServiceError(f"detector {url}: boxes is not a list")
    boxes: list[Box] = []
    skipped: dict[str, int] = {}
    for item in raw_boxes:
        if not isinstance(item, dict):
            reason = "not an object"
        else:
            cls = _canonical(item.get("class"))
            xyxy = _xyxy(item.get("box_xyxy"))
            score = _score(item.get("score"))
            if cls is None:
                reason = "unknown class"
            elif xyxy is None:
                reason = "bad box"
            elif score is None:
                reason = "bad score"
            else:
                boxes.append(Box(cls, xyxy, score, ("detect",)))
                continue
        skipped[reason] = skipped.get(reason, 0) + 1
    if raw_boxes and not boxes:
        reasons = ", ".join(
            f"{count}x {reason}" for reason, count in skipped.items())
        raise ServiceError(
            f"detector {url}: none of {len(raw_boxes)} boxes parsed "
            f"({reasons})")
    return boxes


class DetectorClient:
    """Client for the YOLO11l detector: ``detect(image_path) -> list[Box]``.

    ``base_url`` is the service root (``http://192.168.55.23:8092``);
    ``timeout_s`` is urllib's socket timeout, covering the connect and
    every read (see ``DEFAULT_TIMEOUT_S``).
    """

    def __init__(self, base_url: str,
                 timeout_s: float = DEFAULT_TIMEOUT_S):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    @property
    def detect_url(self) -> str:
        """The one endpoint this client calls."""
        return f"{self.base_url}/detect"

    def detect(self, image_path: str | Path) -> list[Box]:
        """Detect boxes in one image; coordinates are that image's pixels.

        The file is uploaded as multipart form field ``file``. Only the
        three canonical classes come back, each tagged
        ``sources=("detect",)`` - the client is the producer, so it owns
        the provenance tag. An empty detection is ``[]``; a service
        failure raises ``ServiceError`` and an unreadable path raises
        ``FileNotFoundError``.
        """
        path = Path(image_path)
        body, content_type = _multipart(
            "file", path.name, path.read_bytes())
        return _parse_boxes(self._post(body, content_type), self.detect_url)

    def _post(self, body: bytes, content_type: str) -> object:
        """POST the body and return the decoded JSON reply."""
        request = urllib.request.Request(
            self.detect_url, data=body,
            headers={"Content-Type": content_type}, method="POST")
        raw = self._fetch(request)
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise ServiceError(
                f"detector {self.detect_url}: reply is not JSON: "
                f"{raw[:120]!r}") from exc

    def _fetch(self, request: urllib.request.Request) -> bytes:
        """One call, plus one retry on a connection error only."""
        url = self.detect_url
        attempts_left = 2
        while True:
            attempts_left -= 1
            try:
                with urllib.request.urlopen(
                        request, timeout=self.timeout_s) as response:
                    return response.read()
            except urllib.error.HTTPError as exc:
                try:
                    detail = _http_detail(exc)
                finally:
                    exc.close()
                message = f"detector {url}: HTTP {exc.code} {exc.msg}"
                if detail:
                    message += f": {detail}"
                raise ServiceError(message) from exc
            except urllib.error.URLError as exc:
                if isinstance(exc.reason, TimeoutError):
                    raise ServiceError(
                        f"detector {url}: timeout after "
                        f"{self.timeout_s} s") from exc
                if attempts_left and _is_connection_error(exc):
                    time.sleep(_RETRY_BACKOFF_S)
                    continue
                raise ServiceError(
                    f"detector {url}: {exc.reason or exc}") from exc
            except TimeoutError as exc:
                raise ServiceError(
                    f"detector {url}: timeout after "
                    f"{self.timeout_s} s") from exc
            except ConnectionError as exc:
                if attempts_left:
                    time.sleep(_RETRY_BACKOFF_S)
                    continue
                raise ServiceError(f"detector {url}: {exc}") from exc
            except http.client.HTTPException as exc:
                raise ServiceError(
                    f"detector {url}: HTTP protocol error "
                    f"{type(exc).__name__}: {exc}") from exc

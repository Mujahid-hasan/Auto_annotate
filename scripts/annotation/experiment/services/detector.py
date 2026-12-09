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
never retried. Every failure surfaces as ``ServiceError`` naming the URL.
"""
from __future__ import annotations

import json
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

# urllib applies one socket timeout to the connect and to every read.
# 20 s covers the ~5 s connect a remote host needs plus the 10-30 s read
# window: detection is ~0.1-0.3 s warm and ~2.3 s cold, and the service
# shares its GPU with other work.
DEFAULT_TIMEOUT_S = 20.0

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
    """Four coordinates as floats, or None when the entry is malformed."""
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(value) for value in raw)
    except (TypeError, ValueError):
        return None
    return x1, y1, x2, y2


def _parse_boxes(payload: object, url: str) -> list[Box]:
    """The canonical boxes of one /detect reply, in the service's order.

    The reply's ``boxes`` are already filtered by the service, but this is
    the trust boundary: each entry is re-checked, a class outside the
    three canonical names is skipped, and a malformed entry is skipped
    rather than failing the frame. A reply that is not an object with a
    list of boxes is a contract violation and raises ``ServiceError``.
    """
    if not isinstance(payload, dict):
        raise ServiceError(f"detector {url}: reply is not a JSON object")
    raw_boxes = payload.get("boxes") or []
    if not isinstance(raw_boxes, list):
        raise ServiceError(f"detector {url}: boxes is not a list")
    boxes: list[Box] = []
    for item in raw_boxes:
        if not isinstance(item, dict):
            continue
        cls = _canonical(item.get("class"))
        if cls is None:
            continue
        xyxy = _xyxy(item.get("box_xyxy"))
        if xyxy is None:
            continue
        score = item.get("score")
        boxes.append(Box(
            cls, xyxy,
            float(score) if isinstance(score, (int, float)) else 0.0,
            ("detect",)))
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
        the provenance tag. An empty detection is ``[]``; any service
        failure raises ``ServiceError``.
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
                raise ServiceError(
                    f"detector {url}: HTTP {exc.code} {exc.msg}") from exc
            except urllib.error.URLError as exc:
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

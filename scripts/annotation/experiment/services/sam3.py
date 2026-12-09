"""SAM3 client for our own vehicledet instance (port 8091).

The service is ours: the same vehicledet web app as the 8090 dashboard,
run by muja from ``/home/muja/sam3-ours`` on 192.168.55.23, GPU cuda:0.
Contract: ``docs/experiments/services.md`` section 1b (discovered live).
Two calls are used - ``POST /api/sam`` with a box prompt (the ``tighten``
stage) and ``POST /api/find_all`` with a concept phrase (the future
``find_all`` stage).

The public methods take a local ``image_path``, as the stages do, but the
server has no upload route: it only works on frames its open generation
already holds, addressed by ``image_idx`` + ``image_key``. This client
therefore identifies the frame by the path's FILE NAME - the current
frame is addressed from ``GET /api/state`` directly; a frame the
generation holds but is not current is made current with ``POST
/api/nav`` (a session state change, allowed on our own instance) and
read from the returned state; a name the generation does not hold raises
``ServiceError`` naming the frame and the server. The server's pixels are
authoritative: the local file is never read, so a same-named but
different picture cannot be detected here.

HTTP goes through ``urllib.request`` like the rest of the annotation
scripts. Every call carries the ``X-Annotator`` identity header (one name
is one annotate session). Exactly one retry is made on a connection
error: a timeout or an HTTP error is a service failure, not a flaky
socket, and is never retried. ``/api/sam`` and ``/api/find_all`` write
nothing, and ``/api/nav`` only moves this annotator's session position,
so a retry cannot duplicate work. Transport and protocol failures surface
as ``ServiceError`` naming the URL; a mask larger than its prompt raises
``GrownMaskError`` (a model outcome, not a transport failure).
"""
from __future__ import annotations

import http.client
import json
import math
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple

from ..stages import Box
from . import ServiceError

# urllib applies ONE socket timeout to the connect and to every read, so
# the doc's "5 s connect / 60 s read" split cannot be expressed here. 60 s
# is the slowest recommended read: a cold find_all took 12.2 s on our
# instance (model load) and 7.1 s warm over a whole frame, and the 8090
# discovery recommends 60 s as well. A LAN connect is far below it.
DEFAULT_TIMEOUT_S = 60.0

# The identity every call sends. One name is one annotate session, so
# concurrent experiment runs should pass distinct names.
DEFAULT_ANNOTATOR = "autoannot-experiment"

# One retry after a dropped connection, with a short pause first.
_RETRY_BACKOFF_S = 0.5


class GrownMaskError(ServiceError):
    """SAM3 answered with a mask LARGER than the prompt box.

    A model outcome, not a transport failure, so the message names the two
    boxes and never the service URL. The tighten stage counts it as a
    failed refinement and keeps the original box - a "tighten" must never
    enlarge or merge a good detection.
    """


def _area(xyxy: tuple[float, float, float, float]) -> float:
    return (xyxy[2] - xyxy[0]) * (xyxy[3] - xyxy[1])


class _Frame(NamedTuple):
    """The open frame one call works on: index, key and source size.

    ``idx`` + ``key`` are what ``/api/sam`` and ``/api/find_all`` verify
    against the session's current position; ``w``/``h`` size the find-all
    area.
    """

    idx: int
    key: str
    w: int
    h: int


def _is_connection_error(exc: BaseException) -> bool:
    """A dropped or refused connection - retryable once.

    Timeouts are deliberately NOT connection errors for the retry rule:
    a slow call means the service is busy, and retrying doubles the wait.
    ``urllib`` wraps socket errors in ``URLError``, hence the unwrapping.
    """
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    return isinstance(reason, ConnectionError)


def _xyxy(raw: object) -> tuple[float, float, float, float] | None:
    """Four finite, ordered coordinates as floats, or None.

    ``json.loads`` happily parses ``NaN``/``Infinity``, and NaN defeats
    every later comparison (clamping included), so non-finite values and
    inverted boxes are rejected here - the same rule as the detector
    client.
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
    perfect score that could win the ranking - so bools, strings, missing
    values and out-of-range or non-finite numbers are all rejected.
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


def _object(payload: object, url: str) -> dict:
    """The reply as a JSON object, with the server's own error text lifted.

    Every route answers ``{"error": ...}`` on failure - some with an HTTP
    error status (mapped in ``_fetch``), but a 200 must never be trusted
    to carry data just because it parsed.
    """
    if not isinstance(payload, dict):
        raise ServiceError(f"sam3 {url}: reply is not a JSON object")
    error = payload.get("error")
    if error:
        raise ServiceError(f"sam3 {url}: {error}")
    return payload


def _count(raw: object) -> int | None:
    """A JSON integer as an int, or None.

    ``int(True)`` is 1 and ``int(0.9)`` is 0 - both would silently point
    at the wrong frame or size - so bools, fractions and non-finite
    numbers are rejected instead of coerced.
    """
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value) or value != int(value):
        return None
    return int(value)


def _frame_of(payload: object, url: str) -> _Frame:
    """The frame fields of a /api/state or /api/nav reply."""
    data = _object(payload, url)
    idx = _count(data.get("image_idx"))
    w = _count(data.get("src_w"))
    h = _count(data.get("src_h"))
    key = data.get("image_key")
    if (idx is None or w is None or h is None or w <= 0 or h <= 0
            or not isinstance(key, str) or not key):
        raise ServiceError(
            f"sam3 {url}: reply has no usable frame "
            f"(image_idx, image_key, src_w, src_h)")
    return _Frame(idx, key, w, h)


def _mask_box(payload: object, url: str
              ) -> tuple[tuple[float, float, float, float], float]:
    """The best-scored mask's box and score from one /api/sam reply.

    The service sorts masks by score already, but this is the trust
    boundary: every mask is re-checked and only a mask with a valid box
    AND score can win. A reply with no usable mask is contract drift, not
    "nothing to tighten", so it raises ``ServiceError`` with the reasons.
    """
    masks = _object(payload, url).get("masks")
    if not isinstance(masks, list):
        raise ServiceError(f"sam3 {url}: reply has no 'masks' list")
    best = None
    skipped: dict[str, int] = {}
    for mask in masks:
        if not isinstance(mask, dict):
            reason = "not an object"
        else:
            xyxy = _xyxy(mask.get("box"))
            score = _score(mask.get("score"))
            if xyxy is None:
                reason = "no valid box"
            elif score is None:
                reason = "no valid score"
            else:
                if best is None or score > best[1]:
                    best = (xyxy, score)
                continue
        skipped[reason] = skipped.get(reason, 0) + 1
    if best is None:
        reasons = ", ".join(f"{count}x {reason}"
                            for reason, count in skipped.items()) or "no masks"
        raise ServiceError(
            f"sam3 {url}: no mask with a valid box and score ({reasons})")
    return best


def _found_boxes(payload: object, url: str, concept: str,
                 min_score: float) -> list[Box]:
    """The concept boxes of one /api/find_all reply, in the server's order.

    ``found`` is searched down to the server floor, not to the page's
    confidence slider, so ``min_score`` is the caller's filter (0.0 keeps
    everything). Entries are skipped only with a counted reason; a
    non-empty list that parses to nothing raises ``ServiceError`` -
    contract drift must not read as "nothing found".
    """
    data = _object(payload, url)
    if "found" not in data:
        raise ServiceError(f"sam3 {url}: reply has no 'found' key")
    raw = data["found"]
    if not isinstance(raw, list):
        raise ServiceError(f"sam3 {url}: found is not a list")
    boxes: list[Box] = []
    parsed = 0
    skipped: dict[str, int] = {}
    for item in raw:
        if not isinstance(item, dict):
            reason = "not an object"
        else:
            xyxy = _xyxy(item.get("box"))
            score = _score(item.get("score"))
            if xyxy is None:
                reason = "bad box"
            elif score is None:
                reason = "bad score"
            else:
                parsed += 1
                if score >= min_score:
                    boxes.append(Box(concept, xyxy, score, ("find_all",)))
                continue
        skipped[reason] = skipped.get(reason, 0) + 1
    if raw and not parsed:
        reasons = ", ".join(f"{count}x {reason}"
                            for reason, count in skipped.items())
        raise ServiceError(
            f"sam3 {url}: none of {len(raw)} found boxes parsed ({reasons})")
    return boxes


class Sam3Client:
    """Client for our SAM3 instance: ``tighten`` and ``find_all``.

    ``base_url`` is the service root (``http://192.168.55.23:8091``);
    ``annotator`` is the ``X-Annotator`` identity; ``timeout_s`` is
    urllib's socket timeout, covering the connect and every read (see
    ``DEFAULT_TIMEOUT_S``).
    """

    def __init__(self, base_url: str, annotator: str = DEFAULT_ANNOTATOR,
                 timeout_s: float = DEFAULT_TIMEOUT_S):
        self.base_url = base_url.rstrip("/")
        self.annotator = annotator
        self.timeout_s = timeout_s

    @property
    def state_url(self) -> str:
        return f"{self.base_url}/api/state"

    @property
    def frames_url(self) -> str:
        return f"{self.base_url}/api/frames"

    @property
    def nav_url(self) -> str:
        return f"{self.base_url}/api/nav"

    @property
    def sam_url(self) -> str:
        return f"{self.base_url}/api/sam"

    @property
    def find_all_url(self) -> str:
        return f"{self.base_url}/api/find_all"

    def tighten(self, image_path: str | Path, box: Box, cls: str) -> Box:
        """Refine one prompted box on the frame named by ``image_path``.

        Sends ``{image_idx, image_key, points: [], box, window: null}`` -
        the documented box-prompt payload - and returns the best-scored
        mask as a ``Box`` whose class is the prompt's (a client answer
        never changes identity) and whose geometry is the mask's, tagged
        ``sources=("tighten",)``. ``cls`` is not sent: ``/api/sam``'s box
        prompt carries no class.

        A mask covering MORE area than the prompt raises
        ``GrownMaskError`` instead of being returned: the stage then keeps
        the original box, so a grown mask can never enlarge or merge a
        good detection. The reply's ``grew`` flag is not used - its exact
        semantics are undocumented - the area comparison is the rule.
        ``ServiceError`` is raised on a service failure.
        """
        frame = self._frame(image_path)
        reply = self._post_json(self.sam_url, {
            "image_idx": frame.idx,
            "image_key": frame.key,
            "points": [],
            "box": [float(value) for value in box.xyxy],
            "window": None,
        })
        xyxy, score = _mask_box(reply, self.sam_url)
        prompt_area, mask_area = _area(box.xyxy), _area(xyxy)
        if mask_area > prompt_area:
            raise GrownMaskError(
                f"sam3 mask {list(xyxy)} (area {mask_area:g}) is larger "
                f"than the prompt box {list(box.xyxy)} "
                f"(area {prompt_area:g})")
        return Box(cls, xyxy, score, ("tighten",))

    def find_all(self, image_path: str | Path, concept: str,
                 min_score: float = 0.0) -> list[Box]:
        """Every instance of ``concept`` in the frame, as ``Box`` objects.

        The area is the whole frame (the stage signature has no area);
        ``text`` is the concept, which the server caps at 80 chars.
        Results come back down to the server floor (0.1 on our instance),
        so ``min_score`` is the caller's confidence filter - the default
        keeps everything the server found. ``cls`` is the concept as
        asked: mapping found boxes to a canonical class is the future
        ``find_all`` stage's decision, since only it knows the arm's
        target class. Each box is tagged ``sources=("find_all",)``.
        """
        if not isinstance(concept, str) or not concept.strip():
            raise ValueError("concept must be a non-empty string")
        text = concept.strip()
        try:
            threshold = float(min_score)
        except (TypeError, ValueError):
            raise ValueError(
                f"min_score must be a number, not {min_score!r}") from None
        if not math.isfinite(threshold):
            raise ValueError(f"min_score must be finite, not {min_score!r}")
        frame = self._frame(image_path)
        reply = self._post_json(self.find_all_url, {
            "image_idx": frame.idx,
            "image_key": frame.key,
            "area": [0, 0, frame.w, frame.h],
            "text": text,
        })
        return _found_boxes(reply, self.find_all_url, text, threshold)

    def _frame(self, image_path: str | Path) -> _Frame:
        """Resolve a local frame path to the server frame it names.

        Only the file name is used; the server holds the pixels. The
        current frame is addressed from ``/api/state`` directly. Any
        other frame the open generation holds is navigated to first,
        because ``/api/sam`` and ``/api/find_all`` verify ``image_idx``
        against the session's CURRENT position (their 409 stamp check) -
        the keys of frames "ahead" in state are not usable without that
        move. A name the generation does not hold is a ``ServiceError``:
        the server has no upload route.
        """
        name = Path(image_path).name
        state = _object(self._get_json(self.state_url), self.state_url)
        if state.get("image_name") == name and "image_idx" in state:
            return _frame_of(state, self.state_url)
        row = next((item for item in self._rows()
                    if item.get("name") == name), None)
        if row is None:
            generation = state.get("gen") or "the open generation"
            raise ServiceError(
                f"sam3 {self.base_url}: frame {name!r} is not in "
                f"{generation} - the server has no upload route, so it can "
                f"only work on frames it already holds")
        try:
            idx = int(row["i"])
        except (KeyError, TypeError, ValueError):
            raise ServiceError(
                f"sam3 {self.frames_url}: frame row has no image index"
            ) from None
        frame = _frame_of(self._post_json(self.nav_url, {"image": idx + 1}),
                          self.nav_url)
        if frame.idx != idx:
            raise ServiceError(
                f"sam3 {self.nav_url}: asked for image {idx + 1} but the "
                f"session is on image {frame.idx + 1}")
        return frame

    def _rows(self) -> list[dict]:
        """The open generation's frame rows (``i`` and ``name`` are used)."""
        payload = _object(self._get_json(self.frames_url), self.frames_url)
        rows = payload.get("rows")
        if not isinstance(rows, list):
            raise ServiceError(
                f"sam3 {self.frames_url}: reply has no 'rows' list")
        return [row for row in rows if isinstance(row, dict)]

    def _get_json(self, url: str) -> object:
        return self._json(self._fetch(url, None), url)

    def _post_json(self, url: str, payload: dict) -> object:
        body = json.dumps(payload).encode("utf-8")
        return self._json(self._fetch(url, body), url)

    @staticmethod
    def _json(raw: bytes, url: str) -> object:
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise ServiceError(
                f"sam3 {url}: reply is not JSON: {raw[:120]!r}") from exc

    def _fetch(self, url: str, body: bytes | None) -> bytes:
        """One call, plus one retry on a connection error only."""
        headers = {"X-Annotator": self.annotator}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url, data=body, headers=headers,
            method="POST" if body is not None else "GET")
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
                message = f"sam3 {url}: HTTP {exc.code} {exc.msg}"
                if detail:
                    message += f": {detail}"
                raise ServiceError(message) from exc
            except urllib.error.URLError as exc:
                if isinstance(exc.reason, TimeoutError):
                    raise ServiceError(
                        f"sam3 {url}: timeout after "
                        f"{self.timeout_s} s") from exc
                if attempts_left and _is_connection_error(exc):
                    time.sleep(_RETRY_BACKOFF_S)
                    continue
                raise ServiceError(f"sam3 {url}: {exc.reason or exc}") from exc
            except TimeoutError as exc:
                raise ServiceError(
                    f"sam3 {url}: timeout after {self.timeout_s} s") from exc
            except ConnectionError as exc:
                if attempts_left:
                    time.sleep(_RETRY_BACKOFF_S)
                    continue
                raise ServiceError(f"sam3 {url}: {exc}") from exc
            except http.client.HTTPException as exc:
                raise ServiceError(
                    f"sam3 {url}: HTTP protocol error "
                    f"{type(exc).__name__}: {exc}") from exc

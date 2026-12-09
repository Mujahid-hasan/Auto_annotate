"""SAM3 client (Task 2.3) against our own 8091 instance.

Written first (TDD RED): ``experiment.services.sam3`` did not exist when
this file was written. The service is ours - the same vehicledet web app
run by muja from ``/home/muja/sam3-ours`` at ``http://192.168.55.23:8091``
(``docs/experiments/services.md`` section 1b). Every response fixture
below is a real reply recorded from 8091 on 2026-12-09, with two trims
noted where they happen (long polygon points, the tail of a found list);
the state fixtures keep only the fields the client reads. ``urllib
.request.urlopen`` is mocked, so every test except the live one runs
without the network.

The live test needs one gold frame. Our instance's smoke generation
holds two copied frames that are NOT in the gold set, and the server has
no upload route, so in this environment the client cannot address a gold
frame: the live test catches that ``ServiceError`` and skips with its
message.
"""
import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

BASE = "http://sam3.test:8091"

FRAME0 = Path("20260205_001024__2078298.jpg")
FRAME1 = Path("20260205_043124__2079859.jpg")

# GET /api/state, trimmed to the fields the client reads (the real reply
# also has boxes, grid, stats, flags, ...). Values are from the served reply
# while frame 0 was current.
STATE_FRAME0 = {
    "user": "experiment-dev",
    "gen": "bobcat/ours_v1",
    "done": False,
    "image_idx": 0,
    "image_key": "72ec84897bcc",
    "image_name": "20260205_001024__2078298.jpg",
    "src_w": 7571,
    "src_h": 2619,
    "ahead": [{"idx": 1, "key": "791f5839d624", "w": 7571, "h": 2619}],
}

# GET /api/state after POST /api/nav {"image": 2}, trimmed the same way.
NAV_RESPONSE = {
    "user": "experiment-dev",
    "gen": "bobcat/ours_v1",
    "done": False,
    "image_idx": 1,
    "image_key": "791f5839d624",
    "image_name": "20260205_043124__2079859.jpg",
    "src_w": 7571,
    "src_h": 2619,
    "ahead": [],
}

# GET /api/frames - the two-frame smoke generation, rows verbatim.
FRAMES_RESPONSE = {
    "current": 0,
    "n_images": 2,
    "rows": [
        {"i": 0, "judged": 1, "m": False, "manual": 1, "n": 1,
         "name": "20260205_001024__2078298.jpg",
         "users": ["experiment-dev"], "v": True},
        {"i": 1, "judged": 1, "m": False, "manual": 1, "n": 1,
         "name": "20260205_043124__2079859.jpg", "users": [], "v": True},
    ],
}

# POST /api/sam for box [1850, 500, 2200, 750] on frame 0. Real reply;
# polygons[0] is trimmed from 39 points to its first 6 (the client never
# reads polygon points).
SAM_RESPONSE = {
    "cached": True,
    "decode_ms": 23.2,
    "encode_ms": 0.0,
    "grew": False,
    "masks": [{
        "area": 15772,
        "box": [1910, 560, 2170, 699],
        "polygons": [[[2160, 579], [2139, 563], [2121, 566],
                      [2108, 560], [2105, 571], [2084, 579]]],
        "score": 0.7556,
        "touches": [],
    }],
    "model": "sam3.pt",
    "total_ms": 35.3,
    "window": [1536, 0, 2560, 1024],
}

# POST /api/find_all for text "excavator" over the whole frame. Real reply;
# `found` is trimmed from 41 entries to its first 8 (every kept entry is
# verbatim) and the summary fields are the reply's own.
FIND_ALL_RESPONSE = {
    "already_boxed": 5,
    "defaults": {"clf": 0.8, "sam": 0.2},
    "floor": 0.1,
    "found": [
        {"box": [3273.1, 1884.2, 3843.5, 2555.0], "score": 0.9741},
        {"box": [2349.8, 944.2, 2554.2, 1404.4], "score": 0.961},
        {"box": [3153.4, 1881.4, 3472.5, 2284.2], "score": 0.9331},
        {"box": [5810.7, 865.5, 5914.4, 993.9], "score": 0.8716},
        {"box": [3638.1, 493.0, 3784.3, 572.8], "score": 0.8485},
        {"box": [5004.8, 469.3, 5081.2, 555.9], "score": 0.6232},
        {"box": [3275.0, 853.6, 3287.0, 894.4], "score": 0.5915},
        {"box": [6545.9, 1116.1, 6642.4, 1327.7], "score": 0.5757},
    ],
    "ms": 7068.7,
    "text": "excavator",
    "tiles": 27,
    "used": "\u201cexcavator\u201d",
}

# SYNTHETIC - no grown mask was recorded from 8091, so this is built from
# the documented /api/sam response shape: the mask box is larger than the
# prompt box it would answer ([100,100,200,200], area 10000).
GROWN_SAM_RESPONSE = {
    "cached": False,
    "decode_ms": 20.0,
    "encode_ms": 0.0,
    "grew": True,
    "masks": [{"area": 18200, "box": [90, 90, 220, 230],
               "polygons": [], "score": 0.8, "touches": []}],
    "model": "sam3.pt",
    "total_ms": 20.0,
    "window": [0, 0, 512, 512],
}


class FakeResponse:
    """The minimal urlopen result: a context manager with ``read``."""

    def __init__(self, payload):
        self._body = (payload if isinstance(payload, bytes)
                      else json.dumps(payload).encode())

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class FakeServer:
    """The network seam: one canned reply per URL path, requests recorded.

    A route value may be a payload, an exception to raise, or a callable
    taking the request. An unregistered path fails the test loudly: the
    client calling an endpoint it should not is itself a finding.
    """

    def __init__(self, **routes):
        self.routes = routes
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        path = urllib.parse.urlparse(request.full_url).path
        assert path in self.routes, f"unexpected request: {path}"
        reply = self.routes[path]
        if callable(reply):
            reply = reply(request)
        if isinstance(reply, BaseException):
            raise reply
        return FakeResponse(reply)

    @property
    def paths(self):
        return [urllib.parse.urlparse(r.full_url).path
                for r in self.requests]


def _client(**kwargs):
    from experiment.services.sam3 import Sam3Client

    return Sam3Client(kwargs.pop("base_url", BASE), **kwargs)


def _box(cls="telehandler", xyxy=(1850.0, 500.0, 2200.0, 750.0), score=0.5):
    from experiment.stages import Box

    return Box(cls, xyxy, score)


def _payload(request):
    return json.loads(request.data)


@pytest.fixture
def urlopen():
    """The network seam: every client HTTP call goes through it."""
    with mock.patch("urllib.request.urlopen") as patched:
        yield patched


@pytest.fixture
def sleep():
    """The retry pause, patched: retry tests must not sleep for real."""
    with mock.patch("time.sleep") as patched:
        yield patched


# --- tighten: the recorded box-prompt pair ---------------------------------

def test_tighten_returns_the_recorded_tighter_box(urlopen):
    urlopen.side_effect = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": SAM_RESPONSE})

    out = _client().tighten(FRAME0, _box(), "telehandler")

    assert out.cls == "telehandler"
    assert out.xyxy == (1910.0, 560.0, 2170.0, 699.0)
    assert out.score == 0.7556
    assert out.sources == ("tighten",)


def test_tighten_area_never_exceeds_the_input_box_area(urlopen):
    """The plan's core assertion on the real recorded pair."""
    urlopen.side_effect = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": SAM_RESPONSE})
    box = _box()

    out = _client().tighten(FRAME0, box, box.cls)

    def area(xyxy):
        return (xyxy[2] - xyxy[0]) * (xyxy[3] - xyxy[1])

    assert area(out.xyxy) <= area(box.xyxy)


def test_tighten_raises_when_the_best_mask_is_larger_than_the_prompt(urlopen):
    """A grown mask must never replace a box: raise, so the stage keeps it.

    The fixture is synthetic (no grown reply was recorded from 8091); the
    error is a model outcome, so it names the boxes, not the service URL.
    """
    from experiment.services import ServiceError
    from experiment.services.sam3 import GrownMaskError

    urlopen.side_effect = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": GROWN_SAM_RESPONSE})

    with pytest.raises(GrownMaskError) as excinfo:
        _client().tighten(FRAME0, _box(xyxy=(100.0, 100.0, 200.0, 200.0)),
                          "telehandler")

    assert isinstance(excinfo.value, ServiceError)
    message = str(excinfo.value)
    assert "larger than the prompt box" in message
    assert BASE not in message



def test_tighten_sends_the_recorded_box_prompt(urlopen):
    server = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": SAM_RESPONSE})
    urlopen.side_effect = server

    _client(annotator="experiment-dev", timeout_s=5.0).tighten(
        FRAME0, _box(), "telehandler")

    sam_request = server.requests[-1]
    assert sam_request.full_url == BASE + "/api/sam"
    assert sam_request.get_method() == "POST"
    assert sam_request.get_header("Content-type") == "application/json"
    assert _payload(sam_request) == {
        "image_idx": 0,
        "image_key": "72ec84897bcc",
        "points": [],
        "box": [1850.0, 500.0, 2200.0, 750.0],
        "window": None,
    }
    assert urlopen.call_args.kwargs["timeout"] == 5.0


def test_tighten_picks_the_best_scored_mask(urlopen):
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/sam": {"masks": [
            {"box": [1, 2, 30, 40], "score": 0.4},
            {"box": [5, 6, 70, 80], "score": 0.9},
        ]},
    })

    out = _client().tighten(FRAME0, _box(), "telehandler")

    assert out.xyxy == (5.0, 6.0, 70.0, 80.0)
    assert out.score == 0.9


def test_tighten_skips_a_mask_without_a_box(urlopen):
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/sam": {"masks": [
            {"area": 10, "score": 0.9, "polygons": []},
            {"box": [5, 6, 70, 80], "score": 0.5},
        ]},
    })

    out = _client().tighten(FRAME0, _box(), "telehandler")

    assert out.xyxy == (5.0, 6.0, 70.0, 80.0)


def test_tighten_without_any_box_raises_service_error(urlopen):
    """The plan: a response without a box is a ServiceError, never []."""
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/sam": {"masks": [{"area": 10, "score": 0.9,
                               "polygons": []}]},
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    message = str(excinfo.value)
    assert BASE + "/api/sam" in message
    assert "box" in message


def test_tighten_with_no_masks_raises_service_error(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0, "/api/sam": {"masks": []}})

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    assert BASE + "/api/sam" in str(excinfo.value)


def test_tighten_with_a_non_object_reply_raises_service_error(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0, "/api/sam": [1, 2]})

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    assert "JSON object" in str(excinfo.value)


# --- find_all: the recorded concept-search pair ----------------------------

def test_find_all_returns_the_recorded_boxes(urlopen):
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": FIND_ALL_RESPONSE,
    })

    boxes = _client().find_all(FRAME0, "excavator")

    assert len(boxes) == 8
    first = boxes[0]
    assert first.cls == "excavator"
    assert first.xyxy == (3273.1, 1884.2, 3843.5, 2555.0)
    assert first.score == 0.9741
    assert first.sources == ("find_all",)


def test_find_all_sends_the_full_frame_area_and_the_concept(urlopen):
    server = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": FIND_ALL_RESPONSE,
    })
    urlopen.side_effect = server

    _client().find_all(FRAME0, "excavator")

    request = server.requests[-1]
    assert request.full_url == BASE + "/api/find_all"
    assert request.get_method() == "POST"
    assert _payload(request) == {
        "image_idx": 0,
        "image_key": "72ec84897bcc",
        "area": [0, 0, 7571, 2619],
        "text": "excavator",
    }


def test_find_all_can_filter_at_a_min_score(urlopen):
    """The page filters at find_conf; the client keeps everything by default."""
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": FIND_ALL_RESPONSE,
    })

    boxes = _client().find_all(FRAME0, "excavator", min_score=0.9)

    assert [box.score for box in boxes] == [0.9741, 0.961, 0.9331]


def test_find_all_coerces_a_numeric_min_score(urlopen):
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": FIND_ALL_RESPONSE,
    })

    boxes = _client().find_all(FRAME0, "excavator", min_score="0.9")

    assert [box.score for box in boxes] == [0.9741, 0.961, 0.9331]


@pytest.mark.parametrize("min_score", [
    float("nan"), float("inf"), "high", None,
], ids=["nan", "inf", "string", "none"])
def test_find_all_rejects_a_bad_min_score(urlopen, min_score):
    """A NaN threshold would silently filter everything: reject it."""
    with pytest.raises(ValueError) as excinfo:
        _client().find_all(FRAME0, "excavator", min_score=min_score)

    assert "min_score" in str(excinfo.value)
    urlopen.assert_not_called()


def test_find_all_without_the_found_key_is_a_service_error(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": {"text": "excavator"},
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().find_all(FRAME0, "excavator")

    assert BASE + "/api/find_all" in str(excinfo.value)
    assert "found" in str(excinfo.value)


def test_find_all_skips_a_malformed_entry(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": {"found": [
            {"box": [1, 2, 3], "score": 0.9},
            {"box": [5, 6, 70, 80], "score": 0.5},
        ]},
    })

    boxes = _client().find_all(FRAME0, "excavator")

    assert [box.xyxy for box in boxes] == [(5.0, 6.0, 70.0, 80.0)]


def test_find_all_where_every_entry_is_malformed_is_a_service_error(urlopen):
    """Contract drift must not read as "nothing found"."""
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": {"found": [
            {"box": [1, 2, 3], "score": 0.9},
            {"box": [5, 6, 70, 80], "score": True},
        ]},
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().find_all(FRAME0, "excavator")

    assert "none of 2" in str(excinfo.value)


def test_find_all_with_an_empty_found_list_is_an_empty_list(urlopen):
    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/find_all": {"found": [], "already_boxed": 0},
    })

    assert _client().find_all(FRAME0, "excavator") == []


def test_find_all_rejects_an_empty_concept(urlopen):
    with pytest.raises(ValueError):
        _client().find_all(FRAME0, "  ")

    urlopen.assert_not_called()


# --- frame addressing: local name -> server frame -------------------------

def test_the_current_frame_is_addressed_without_navigation(urlopen):
    server = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": SAM_RESPONSE})
    urlopen.side_effect = server

    _client().tighten(FRAME0, _box(), "telehandler")

    assert server.paths == ["/api/state", "/api/sam"]


def test_another_frame_is_navigated_to_first(urlopen):
    """The server verifies image_idx against the CURRENT frame, so a frame
    it holds but is not on must be navigated to (allowed on our instance)."""
    server = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/frames": FRAMES_RESPONSE,
        "/api/nav": NAV_RESPONSE,
        "/api/sam": SAM_RESPONSE,
    })
    urlopen.side_effect = server

    _client().tighten(FRAME1, _box(), "telehandler")

    assert server.paths == ["/api/state", "/api/frames", "/api/nav",
                            "/api/sam"]
    nav = server.requests[2]
    assert nav.full_url == BASE + "/api/nav"
    assert _payload(nav) == {"image": 2}  # the server numbers images from 1
    sam = server.requests[3]
    assert _payload(sam)["image_idx"] == 1
    assert _payload(sam)["image_key"] == "791f5839d624"


def test_a_frame_the_server_does_not_hold_is_a_service_error(urlopen):
    """No upload route: a local file the server lacks cannot be addressed."""
    from experiment.services import ServiceError

    server = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/frames": FRAMES_RESPONSE,
    })
    urlopen.side_effect = server

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(Path("not_on_the_server.jpg"), _box(), "telehandler")

    message = str(excinfo.value)
    assert "not_on_the_server.jpg" in message
    assert BASE in message
    assert "/api/sam" not in server.paths


def test_navigation_landing_on_another_frame_is_a_service_error(urlopen):
    """The frame list and the session moved apart: never prompt the wrong one."""
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/frames": FRAMES_RESPONSE,
        "/api/nav": {**NAV_RESPONSE, "image_idx": 0},
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME1, _box(), "telehandler")

    assert "asked for image 2" in str(excinfo.value)


@pytest.mark.parametrize("field,value", [
    ("image_idx", True),
    ("image_idx", 0.9),
    ("src_w", float("inf")),
    ("src_h", "2619"),
    ("image_key", ""),
], ids=["bool-index", "fractional-index", "inf-width", "string-height",
        "empty-key"])
def test_a_malformed_state_frame_field_is_a_service_error(
        urlopen, field, value):
    """int(True) is 1 and int(0.9) is 0: they must be rejected, not coerced."""
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(
        **{"/api/state": {**STATE_FRAME0, field: value}})

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    assert "no usable frame" in str(excinfo.value)


def test_no_open_generation_is_a_service_error(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": urllib.error.HTTPError(
            BASE + "/api/state", 400, "Bad Request", None,
            io.BytesIO(b'{"error":"open a generation first"}')),
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    message = str(excinfo.value)
    assert BASE + "/api/state" in message
    assert "400" in message
    assert "open a generation first" in message


# --- identity --------------------------------------------------------------

def test_every_call_carries_the_annotator_header(urlopen):
    server = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/frames": FRAMES_RESPONSE,
        "/api/nav": NAV_RESPONSE,
        "/api/sam": SAM_RESPONSE,
    })
    urlopen.side_effect = server

    _client(annotator="experiment-dev").tighten(FRAME1, _box(), "telehandler")

    assert [r.get_header("X-annotator") for r in server.requests] == [
        "experiment-dev"] * 4


def test_a_trailing_slash_in_the_base_url_is_harmless(urlopen):
    server = FakeServer(
        **{"/api/state": STATE_FRAME0, "/api/sam": SAM_RESPONSE})
    urlopen.side_effect = server

    _client(base_url=BASE + "/").tighten(FRAME0, _box(), "telehandler")

    assert server.requests[0].full_url == BASE + "/api/state"
    assert server.requests[1].full_url == BASE + "/api/sam"


# --- failures: ServiceError, and only connection errors retry --------------

def test_sam_http_error_raises_service_error_with_url_status_and_body(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0,
        "/api/sam": urllib.error.HTTPError(
            BASE + "/api/sam", 409, "Conflict", None,
            io.BytesIO(b'{"error":"that was drawn on image 2, but you are '
                       b'on image 1 - nothing was written"}')),
    })

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    message = str(excinfo.value)
    assert BASE + "/api/sam" in message
    assert "409" in message
    assert "nothing was written" in message


def test_a_non_json_reply_is_a_service_error(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = FakeServer(**{
        "/api/state": STATE_FRAME0, "/api/sam": b"not json"})

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    assert "not JSON" in str(excinfo.value)


def test_timeout_raises_service_error_without_retry(urlopen):
    from experiment.services import ServiceError

    urlopen.side_effect = TimeoutError("timed out")

    with pytest.raises(ServiceError) as excinfo:
        _client(timeout_s=1.0).tighten(FRAME0, _box(), "telehandler")

    assert BASE + "/api/state" in str(excinfo.value)
    assert urlopen.call_count == 1


def test_one_retry_on_connection_error(urlopen, sleep):
    urlopen.side_effect = [
        urllib.error.URLError(ConnectionResetError("reset")),
        FakeResponse(STATE_FRAME0),
        FakeResponse(SAM_RESPONSE),
    ]

    out = _client().tighten(FRAME0, _box(), "telehandler")

    assert out.score == 0.7556
    assert urlopen.call_count == 3
    sleep.assert_called_once()


def test_connection_error_after_the_retry_raises_service_error(
        urlopen, sleep):
    from experiment.services import ServiceError

    urlopen.side_effect = urllib.error.URLError(
        ConnectionRefusedError("refused"))

    with pytest.raises(ServiceError) as excinfo:
        _client().tighten(FRAME0, _box(), "telehandler")

    assert BASE + "/api/state" in str(excinfo.value)
    assert urlopen.call_count == 2  # exactly one retry
    sleep.assert_called_once()


# --- live: our 8091 instance, one real gold frame --------------------------

@pytest.mark.live
@pytest.mark.skipif(os.environ.get("AUTOANNOT_LIVE") != "1",
                    reason="live service test: set AUTOANNOT_LIVE=1")
def test_live_tighten_on_a_gold_frame():
    """Tighten one known gold box on our own instance.

    Only a frame the server genuinely lacks is a skip: the open
    generation's frame list is queried first, and in this environment it
    holds two copied frames (20260205_001024__2078298.jpg,
    20260205_043124__2079859.jpg) that are not in the gold set, so the
    gold frame is absent and the test skips naming it. Transport, HTTP,
    contract and auth errors are NOT caught: once the frame exists, a
    500, a 401, a timeout or a down server fails the test instead of
    hiding as a skip.
    """
    from experiment.services.sam3 import Sam3Client
    from experiment.stages import Box

    server = "http://192.168.55.23:8091"
    annotator = "experiment-dev"
    index = json.loads(
        (REPO / "reports" / "annotation" / "gold_set" / "frame_index.json")
        .read_text(encoding="utf-8"))
    name, path = next(iter(index["frames"].items()))
    gold = json.loads(
        (REPO / "reports" / "annotation" / "gold_set" / "gold_annotation.json")
        .read_text(encoding="utf-8"))
    annotation = gold["annotation"]["frames"][name]["boxes"][0]
    box = Box(annotation["class"], tuple(annotation["box_xyxy"]), 1.0)

    request = urllib.request.Request(
        server + "/api/frames", headers={"X-Annotator": annotator})
    with urllib.request.urlopen(request, timeout=30) as response:
        rows = json.loads(response.read())["rows"]
    if name not in {row.get("name") for row in rows}:
        pytest.skip(f"gold frame {name!r} is not on {server}")

    out = Sam3Client(server, annotator=annotator,
                     timeout_s=60.0).tighten(Path(path), box, box.cls)
    assert isinstance(out, Box)
    assert out.xyxy[2] > out.xyxy[0] and out.xyxy[3] > out.xyxy[1]

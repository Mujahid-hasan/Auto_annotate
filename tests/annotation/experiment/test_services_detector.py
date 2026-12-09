"""Detector client (Task 2.2).

Written first (TDD RED): ``experiment.services.detector`` did not exist
when this file was written. The detector is our own YOLO11l service
(``http://192.168.55.23:8092``); its contract is
``docs/experiments/services.md`` section 2. The response fixtures below
are shaped exactly like the documented ``POST /detect`` reply, and
``urllib.request.urlopen`` is mocked, so every test except the live one
runs without the network. The live test reads one gold frame (read-only)
and is skipped unless ``AUTOANNOT_LIVE=1``.
"""
import http.client
import io
import json
import os
import sys
import urllib.error
from pathlib import Path
from unittest import mock

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

BASE = "http://detector.test:8092"

JPEG_BYTES = b"\xff\xd8\xff\xe0fake-jpeg-bytes"

# One ``POST /detect`` reply as documented in services.md: ``boxes`` is
# filtered to the canonical classes, ``class_raw`` keeps the service's own
# name, and ``classes_raw`` has every raw detection as an object (as the
# real reply does - verified live, not a list of names).
DETECT_RESPONSE = {
    "boxes": [
        {"class": "person", "box_xyxy": [10, 20, 30, 40],
         "score": 0.9, "class_raw": "person"},
        {"class": "telehandler", "box_xyxy": [100, 200, 300, 400],
         "score": 0.5, "class_raw": "telehandler"},
        {"class": "mixer", "box_xyxy": [500, 600, 700, 800],
         "score": 0.25, "class_raw": "concrete_mixer_truck"},
    ],
    "classes_raw": [
        {"class": "person", "box_xyxy": [10, 20, 30, 40], "score": 0.9},
        {"class": "telehandler", "box_xyxy": [100, 200, 300, 400],
         "score": 0.5},
        {"class": "concrete_mixer_truck", "box_xyxy": [500, 600, 700, 800],
         "score": 0.25},
    ],
    "conf": 0.25,
    "image_wh": [1920, 1080],
    "imgsz": 640,
    "model": "yolo11_det.pt",
    "ms": 105.4,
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


@pytest.fixture
def urlopen():
    """The network seam: the detector client's one HTTP call."""
    with mock.patch("urllib.request.urlopen") as patched:
        yield patched


@pytest.fixture
def image(tmp_path):
    """A real file on disk: detect reads the bytes, it does not decode."""
    path = tmp_path / "frame.jpg"
    path.write_bytes(JPEG_BYTES)
    return path


@pytest.fixture
def sleep():
    """The retry pause, patched: retry tests must not sleep for real."""
    with mock.patch("time.sleep") as patched:
        yield patched


# --- parsing the documented reply ------------------------------------------

def test_detect_parses_the_documented_response(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(DETECT_RESPONSE)

    boxes = DetectorClient(BASE, timeout_s=5.0).detect(image)

    assert [(box.cls, box.xyxy, box.score) for box in boxes] == [
        ("person", (10.0, 20.0, 30.0, 40.0), 0.9),
        ("telehandler", (100.0, 200.0, 300.0, 400.0), 0.5),
        ("mixer", (500.0, 600.0, 700.0, 800.0), 0.25),
    ]


def test_detect_tags_its_boxes_with_the_detect_source(urlopen, image):
    """The client is the producer: it owns the provenance tag."""
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(DETECT_RESPONSE)

    boxes = DetectorClient(BASE).detect(image)

    assert [box.sources for box in boxes] == [("detect",)] * 3


def test_detect_accepts_raw_and_canonical_names(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": [
        {"class": "concrete_mixer_truck", "box_xyxy": [1, 2, 3, 4],
         "score": 0.9, "class_raw": "concrete_mixer_truck"},
        {"class": "person", "box_xyxy": [5, 6, 7, 8],
         "score": 0.8, "class_raw": "person"},
        {"class": "mixer", "box_xyxy": [9, 10, 11, 12],
         "score": 0.7, "class_raw": "concrete_mixer_truck"},
    ]})

    boxes = DetectorClient(BASE).detect(image)

    assert [box.cls for box in boxes] == ["mixer", "person", "mixer"]


def test_detect_skips_unknown_classes(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": [
        {"class": "excavator", "box_xyxy": [1, 2, 3, 4], "score": 0.9,
         "class_raw": "excavator"},
        {"class": "person", "box_xyxy": [5, 6, 7, 8], "score": 0.8,
         "class_raw": "person"},
    ]})

    boxes = DetectorClient(BASE).detect(image)

    assert [box.cls for box in boxes] == ["person"]


def test_empty_detections_are_an_empty_list(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": []})

    assert DetectorClient(BASE).detect(image) == []


def test_unparseable_reply_is_a_service_error(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(b"not json")

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert BASE + "/detect" in str(excinfo.value)


def test_a_non_object_json_reply_is_a_service_error(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(b"[1, 2]")

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert "JSON object" in str(excinfo.value)


def test_a_reply_without_the_boxes_key_is_a_service_error(urlopen, image):
    """A renamed field must not read as "no detections"."""
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"model": "yolo11_det.pt"})

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    message = str(excinfo.value)
    assert BASE + "/detect" in message
    assert "boxes" in message


@pytest.mark.parametrize("boxes", [None, {"class": "person"}, "many"],
                         ids=["null", "object", "string"])
def test_boxes_that_are_not_a_list_are_a_service_error(
        urlopen, image, boxes):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": boxes})

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert "not a list" in str(excinfo.value)


def test_a_non_empty_boxes_list_that_parses_to_nothing_is_a_service_error(
        urlopen, image):
    """Every entry skipped is contract drift, not an empty frame."""
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": [
        {"class": "forklift", "box_xyxy": [1, 2, 3, 4], "score": 0.9},
        {"class": "person", "box_xyxy": [10, 20, 5, 30], "score": 0.9},
        {"class": "person", "box_xyxy": [1, 2, 3, 4], "score": True},
    ]})

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    message = str(excinfo.value)
    assert "none of 3 boxes parsed" in message
    assert "unknown class" in message
    assert "bad box" in message
    assert "bad score" in message


@pytest.mark.parametrize("xyxy", [
    [1, 2, 3],                  # three coordinates
    [1, 2, 3, "wide"],          # not a number
    [float("nan"), 2, 3, 4],    # json.loads parses NaN
    [1, 2, float("inf"), 4],    # ... and Infinity
    [10, 20, 5, 30],            # x2 < x1
    [1, 10, 3, 5],              # y2 < y1
    "1,2,3,4",                 # not a sequence of numbers
], ids=["short", "non-numeric", "nan", "inf", "inverted-x", "inverted-y",
        "string"])
def test_a_malformed_box_is_skipped(urlopen, image, xyxy):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": [
        {"class": "person", "box_xyxy": xyxy, "score": 0.9},
        {"class": "person", "box_xyxy": [5, 6, 7, 8], "score": 0.5},
    ]})

    boxes = DetectorClient(BASE).detect(image)

    assert [box.xyxy for box in boxes] == [(5.0, 6.0, 7.0, 8.0)]


@pytest.mark.parametrize("score", [
    True, False, "0.9", None, -0.1, 1.5, float("nan"),
], ids=["true", "false", "string", "null", "negative", "above-one", "nan"])
def test_an_invalid_score_is_skipped(urlopen, image, score):
    """JSON true is an int: it must never become a winning 1.0."""
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": [
        {"class": "person", "box_xyxy": [1, 2, 3, 4], "score": score},
        {"class": "person", "box_xyxy": [5, 6, 7, 8], "score": 0.5},
    ]})

    boxes = DetectorClient(BASE).detect(image)

    assert [box.score for box in boxes] == [0.5]


# --- the request -----------------------------------------------------------

def test_detect_posts_the_file_as_multipart_to_detect(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(DETECT_RESPONSE)

    DetectorClient(BASE, timeout_s=5.0).detect(image)

    request = urlopen.call_args.args[0]
    assert request.full_url == BASE + "/detect"
    assert request.get_method() == "POST"
    content_type = request.get_header("Content-type")
    assert content_type.startswith("multipart/form-data; boundary=")
    body = request.data
    assert b'name="file"' in body
    assert b'filename="frame.jpg"' in body
    assert JPEG_BYTES in body
    assert urlopen.call_args.kwargs["timeout"] == 5.0


def test_a_trailing_slash_in_the_base_url_is_harmless(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse({"boxes": []})

    DetectorClient(BASE + "/").detect(image)

    assert urlopen.call_args.args[0].full_url == BASE + "/detect"


def test_a_string_image_path_is_accepted(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.return_value = FakeResponse(DETECT_RESPONSE)

    boxes = DetectorClient(BASE).detect(str(image))

    assert len(boxes) == 3
    assert b'filename="frame.jpg"' in urlopen.call_args.args[0].data


def test_an_empty_image_file_is_uploaded_as_empty_bytes(urlopen, tmp_path):
    from experiment.services.detector import DetectorClient

    path = tmp_path / "empty.jpg"
    path.write_bytes(b"")
    urlopen.return_value = FakeResponse({"boxes": []})

    assert DetectorClient(BASE).detect(path) == []
    assert b'filename="empty.jpg"' in urlopen.call_args.args[0].data


def test_a_missing_image_stays_a_file_not_found_error(urlopen, tmp_path):
    """A bad path is the caller's bug, not a service failure."""
    from experiment.services.detector import DetectorClient

    with pytest.raises(FileNotFoundError):
        DetectorClient(BASE).detect(tmp_path / "missing.jpg")

    urlopen.assert_not_called()


# --- failures: ServiceError, and only connection errors retry --------------

def test_http_error_raises_service_error_with_the_url(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = urllib.error.HTTPError(
        BASE + "/detect", 500, "Internal Server Error", None,
        None)

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert BASE + "/detect" in str(excinfo.value)
    assert "500" in str(excinfo.value)
    assert urlopen.call_count == 1  # an HTTP error is never retried


def test_http_error_body_is_reported_and_closed(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    fp = io.BytesIO(
        b'{"error":"multipart file field \'file\' (or \'image\') required"}')
    urlopen.side_effect = urllib.error.HTTPError(
        BASE + "/detect", 400, "Bad Request", None, fp)

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    message = str(excinfo.value)
    assert "400" in message
    assert "multipart file field" in message
    assert fp.closed  # the error object is not leaked


def test_http_error_body_is_bounded(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = urllib.error.HTTPError(
        BASE + "/detect", 500, "Internal Server Error", None,
        io.BytesIO(b"x" * 1000))

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert "x" * 500 in str(excinfo.value)
    assert "x" * 501 not in str(excinfo.value)


def test_an_http_protocol_error_is_a_service_error(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = http.client.BadStatusLine("bogus")

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert "BadStatusLine" in str(excinfo.value)


def test_timeout_raises_service_error_without_retry(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = TimeoutError("timed out")

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE, timeout_s=1.0).detect(image)

    assert BASE + "/detect" in str(excinfo.value)
    assert urlopen.call_count == 1


def test_timeout_wrapped_in_urlerror_is_not_retried(urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = urllib.error.URLError(TimeoutError("timed out"))

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE, timeout_s=1.0).detect(image)

    # The dedicated timeout message, not the generic URLError one.
    assert "timeout" in str(excinfo.value)
    assert urlopen.call_count == 1


def test_one_retry_on_connection_error(urlopen, sleep, image):
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = [
        urllib.error.URLError(ConnectionResetError("reset")),
        FakeResponse(DETECT_RESPONSE),
    ]

    boxes = DetectorClient(BASE).detect(image)

    assert len(boxes) == 3
    assert urlopen.call_count == 2
    sleep.assert_called_once()


def test_connection_error_after_the_retry_raises_service_error(
        urlopen, sleep, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = urllib.error.URLError(
        ConnectionRefusedError("refused"))

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert BASE + "/detect" in str(excinfo.value)
    assert urlopen.call_count == 2  # exactly one retry
    sleep.assert_called_once()


# --- live: our service, one real gold frame --------------------------------

@pytest.mark.live
@pytest.mark.skipif(os.environ.get("AUTOANNOT_LIVE") != "1",
                    reason="live service test: set AUTOANNOT_LIVE=1")
def test_live_detect_on_a_gold_frame():
    from experiment.services.detector import DetectorClient
    from experiment.stages import Box

    index = json.loads(
        (REPO / "reports" / "annotation" / "gold_set" / "frame_index.json")
        .read_text(encoding="utf-8"))
    frame = Path(next(iter(index["frames"].values())))

    boxes = DetectorClient(
        "http://192.168.55.23:8092", timeout_s=30.0).detect(frame)

    assert isinstance(boxes, list)
    assert all(isinstance(box, Box) for box in boxes)
    assert all(box.cls in ("person", "telehandler", "mixer")
               for box in boxes)
    assert all(box.sources == ("detect",) for box in boxes)
    assert all(len(box.xyxy) == 4 and box.xyxy[2] > box.xyxy[0]
               and box.xyxy[3] > box.xyxy[1] for box in boxes)

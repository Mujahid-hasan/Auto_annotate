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
# name, and ``classes_raw`` has every raw detection.
DETECT_RESPONSE = {
    "boxes": [
        {"class": "person", "box_xyxy": [10, 20, 30, 40],
         "score": 0.9, "class_raw": "person"},
        {"class": "telehandler", "box_xyxy": [100, 200, 300, 400],
         "score": 0.5, "class_raw": "telehandler"},
        {"class": "mixer", "box_xyxy": [500, 600, 700, 800],
         "score": 0.25, "class_raw": "concrete_mixer_truck"},
    ],
    "classes_raw": ["person", "telehandler", "concrete_mixer_truck"],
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

    with pytest.raises(ServiceError):
        DetectorClient(BASE, timeout_s=1.0).detect(image)

    assert urlopen.call_count == 1


def test_one_retry_on_connection_error(urlopen, image):
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = [
        urllib.error.URLError(ConnectionResetError("reset")),
        FakeResponse(DETECT_RESPONSE),
    ]

    boxes = DetectorClient(BASE).detect(image)

    assert len(boxes) == 3
    assert urlopen.call_count == 2


def test_connection_error_after_the_retry_raises_service_error(
        urlopen, image):
    from experiment.services import ServiceError
    from experiment.services.detector import DetectorClient

    urlopen.side_effect = urllib.error.URLError(
        ConnectionRefusedError("refused"))

    with pytest.raises(ServiceError) as excinfo:
        DetectorClient(BASE).detect(image)

    assert BASE + "/detect" in str(excinfo.value)
    assert urlopen.call_count == 2  # exactly one retry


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

"""The VLM call seam must survive a transient TCP reset without turning an
unanswered tile into an empty tile. A failed connection is retried a bounded
number of times; after that the error still propagates so propose.py's
fail-closed guard aborts the frame. Deterministic HTTP errors are never retried.
"""

import json
import sys
import urllib.error

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))
import vlm  # noqa: E402


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def _ok():
    return {"choices": [{"message": {"content": "[]"}}]}


def test_transient_reset_is_retried(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            raise ConnectionResetError(10054, "connection reset")
        return FakeResponse(_ok())

    monkeypatch.setattr(vlm.urllib.request, "urlopen", fake_urlopen)
    out, _ = vlm.call_vlm("b64", "prompt", retries=2, retry_backoff=0)
    assert out == _ok()
    assert len(calls) == 2


def test_permanent_reset_exhausts_retries_and_raises(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        calls.append(timeout)
        raise ConnectionResetError(10054, "connection reset")

    monkeypatch.setattr(vlm.urllib.request, "urlopen", fake_urlopen)
    try:
        vlm.call_vlm("b64", "prompt", retries=2, retry_backoff=0)
    except ConnectionResetError:
        pass
    else:
        raise AssertionError("expected ConnectionResetError to propagate")
    assert len(calls) == 3  # first attempt + two retries


def test_http_error_is_never_retried(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        calls.append(timeout)
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)

    monkeypatch.setattr(vlm.urllib.request, "urlopen", fake_urlopen)
    try:
        vlm.call_vlm("b64", "prompt", retries=2, retry_backoff=0)
    except urllib.error.HTTPError:
        pass
    else:
        raise AssertionError("expected HTTPError to propagate")
    assert len(calls) == 1

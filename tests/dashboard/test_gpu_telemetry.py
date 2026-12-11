"""Unit tests for HTTP-first GPU telemetry (dashboard/gpu_telemetry.py).

The opener is injected: every HTTP outcome (ok, 503, timeout, bad JSON) is a
fixture here, and the no-retry rule is asserted by counting opener calls.
"""

import json
import urllib.error

import pytest

from dashboard import config, gpu_telemetry

HOST = {"id": "megabeast", "address": "192.168.55.23"}


class FakeResponse:
    def __init__(self, body):
        self.body = body
        self.closed = False

    def read(self):
        return self.body

    def close(self):
        self.closed = True


class FakeOpener:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def __call__(self, url, timeout=None):
        self.calls.append({"url": url, "timeout": timeout})
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def opener_returning(body):
    return FakeOpener(FakeResponse(json.dumps(body).encode()))


def test_agent_url_is_built_from_the_registry_host_and_config():
    assert gpu_telemetry.agent_url(HOST) == (
        f"http://192.168.55.23:{config.GPU_AGENT_PORT}/status")


def test_fetch_status_is_one_bounded_request_with_no_retry():
    opener = opener_returning({"gpus": []})
    payload = gpu_telemetry.fetch_status(HOST, opener=opener)
    assert payload == {"gpus": []}
    assert len(opener.calls) == 1                    # exactly one attempt
    assert opener.calls[0]["timeout"] == config.GPU_AGENT_TIMEOUT_S
    assert opener.calls[0]["url"].endswith("/status")
    failing = FakeOpener(urllib.error.URLError("connection refused"))
    with pytest.raises(gpu_telemetry.AgentUnreachable):
        gpu_telemetry.fetch_status(HOST, opener=failing)
    assert len(failing.calls) == 1                   # a failure is not retried


def test_fetch_status_maps_every_transport_failure_to_unreachable():
    for failure in (urllib.error.HTTPError(
                        "http://192.168.55.23:9014/status", 503, "no nvidia-smi",
                        {}, None),
                    urllib.error.URLError("connection refused"),
                    TimeoutError("timed out")):
        with pytest.raises(gpu_telemetry.AgentUnreachable):
            gpu_telemetry.fetch_status(HOST, opener=FakeOpener(failure))


def test_fetch_status_refuses_invalid_or_non_object_json():
    for body in (b"not json", b"[1, 2]", b"null", b'"text"'):
        with pytest.raises(gpu_telemetry.AgentUnreachable):
            gpu_telemetry.fetch_status(HOST, opener=FakeOpener(FakeResponse(body)))


def test_fetch_status_closes_the_response_even_when_reading_fails():
    class Broken(FakeResponse):
        def read(self):
            raise OSError("reset by peer")

    response = Broken(b"")
    with pytest.raises(gpu_telemetry.AgentUnreachable):
        gpu_telemetry.fetch_status(HOST, opener=FakeOpener(response))
    assert response.closed is True


def test_retry_label_is_utc_clock_or_none():
    assert gpu_telemetry.retry_label("2026-12-10T14:05:00+00:00") == "14:05 UTC"
    assert gpu_telemetry.retry_label("2026-12-10T16:05:00+02:00") == "14:05 UTC"
    assert gpu_telemetry.retry_label(None) is None
    assert gpu_telemetry.retry_label("not-a-time") is None


def test_fallback_reason_is_honest_about_the_next_step():
    assert gpu_telemetry.fallback_reason(None) == (
        "agent unreachable; SSH fallback available on request")
    assert gpu_telemetry.fallback_reason("2026-12-10T14:05:00+00:00") == (
        "agent unreachable; SSH retry at 14:05 UTC")
    failed = gpu_telemetry.fallback_reason("2026-12-10T14:05:00+00:00",
                                          attempted=True)
    assert "SSH fallback failed" in failed and "14:05 UTC" in failed

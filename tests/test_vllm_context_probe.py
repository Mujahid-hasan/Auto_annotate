"""External-behaviour tests for the vLLM context-length stress probe."""
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from stress import vllm_context_probe as probe_mod


def _serve(body, status=200):
    """A real local HTTP endpoint returning a canned chat completion."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Do not let the first request race the serving thread: under a loaded
    # suite that race showed up as a spurious None prompt_tokens.
    for _ in range(50):
        try:
            with socket.create_connection(server.server_address, timeout=0.2):
                break
        except OSError:
            thread.join(0.02)
    return server, "http://127.0.0.1:%d/v1" % server.server_address[1]


def _completion(prompt_tokens):
    return {"choices": [{"message": {"content": "a site image"}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 3}}


def test_pad_reserves_tokens_for_the_image_and_reply():
    assert len(probe_mod.build_pad(4096)) == (4096 - 2048) * 4


def test_probe_records_real_prompt_tokens_and_fails_on_window_overflow(tmp_path):
    server, base = _serve(_completion(70000))
    try:
        result = probe_mod.probe(base, str(tmp_path / "probe.json"),
                                 targets=(4096,), maxlen=65536)
    finally:
        server.shutdown()
    row = result["requests"][0]
    assert row["prompt_tokens"] == 70000
    assert row["within_window"] is False
    assert result["ok"] is False


def test_probe_passes_when_the_measured_prompt_fits_the_window(tmp_path):
    server, base = _serve(_completion(4000))
    try:
        result = probe_mod.probe(base, str(tmp_path / "probe.json"),
                                 targets=(4096,), maxlen=65536)
    finally:
        server.shutdown()
    row = result["requests"][0]
    assert row["within_window"] is True
    assert result["ok"] is True

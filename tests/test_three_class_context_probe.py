"""Tests for measuring the real three-class proposal prompt against vLLM."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from stress import three_class_context_probe as probe_mod


def _serve(body):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.dumps(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, "http://127.0.0.1:%d/v1" % server.server_address[1]


def _completion(prompt_tokens):
    return {"choices": [{"message": {"content": "[]"}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": 128}}


def test_measure_records_the_real_prompt_token_count(tmp_path):
    server, base = _serve(_completion(6123))
    try:
        result = probe_mod.measure(base, "THREE CLASS PROMPT", side=2048,
                                   maxlen=8192, out=str(tmp_path / "m.json"))
    finally:
        server.shutdown()
    assert result["prompt_tokens"] == 6123
    assert result["prompt_chars"] == len("THREE CLASS PROMPT")
    assert result["within_window"] is True


def test_measure_flags_a_prompt_that_exceeds_the_window(tmp_path):
    server, base = _serve(_completion(9000))
    try:
        result = probe_mod.measure(base, "THREE CLASS PROMPT", side=2048,
                                   maxlen=8192, out=str(tmp_path / "m.json"))
    finally:
        server.shutdown()
    assert result["prompt_tokens"] == 9000
    assert result["within_window"] is False

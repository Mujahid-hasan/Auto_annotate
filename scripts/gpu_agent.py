#!/usr/bin/env python3
"""Read-only GPU telemetry agent for the GPU box.

GET /status returns nvidia-smi values as JSON. It writes nothing, honours no
request parameters and the only subprocess it runs is nvidia-smi.

Run on the GPU box:  python3 gpu_agent.py --port 9014
"""

import argparse
import json
import socket
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NVIDIA_SMI = [
    "nvidia-smi",
    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,"
    "utilization.memory,power.draw,temperature.gpu",
    "--format=csv,noheader,nounits",
]

FIELDS = ("index", "name", "total_mib", "used_mib", "util_pct",
          "util_mem_pct", "power_w", "temp_c")
_INT_FIELDS = ("index", "total_mib", "used_mib", "util_pct", "util_mem_pct", "temp_c")
_FLOAT_FIELDS = ("power_w",)


def _number(text, kind):
    """One numeric cell; N/A and blanks stay None. Never guesses."""
    value = str(text).strip()
    if not value or value.upper() in ("N/A", "NA", "-", "[N/A]"):
        return None
    try:
        return kind(float(value))
    except ValueError:
        return None


def parse_csv(stdout):
    """nvidia-smi CSV -> card dicts in the dashboard's stored sample schema."""
    cards = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != len(FIELDS):
            continue
        row = dict(zip(FIELDS, parts))
        index = _number(row["index"], int)
        if index is None:
            continue
        card = {"index": index, "name": row["name"] or None}
        for field in _INT_FIELDS[1:]:
            card[field] = _number(row[field], int)
        for field in _FLOAT_FIELDS:
            card[field] = _number(row[field], float)
        card["mib"] = card["used_mib"]  # legacy field name, same measurement
        cards.append(card)
    return cards


def read_gpus(runner=subprocess.run):
    proc = runner(NVIDIA_SMI, capture_output=True, text=True, timeout=10)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "nvidia-smi failed").strip()[:500])
    return parse_csv(proc.stdout)


def status_payload(runner=subprocess.run):
    return {"ts": datetime.now(timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "gpus": read_gpus(runner)}


class Handler(BaseHTTPRequestHandler):
    """GET only: /status. Query strings are ignored, never read."""

    def do_GET(self):
        if self.path.split("?", 1)[0] != "/status":
            self._send(404, {"error": "not found"})
            return
        try:
            body = status_payload()
        except Exception as exc:  # nvidia-smi missing/failed: honest 503
            self._send(503, {"error": str(exc)})
            return
        self._send(200, body)

    def _send(self, status, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        """Quiet: the tmux pane shows the startup line only."""


def serve(bind="0.0.0.0", port=9014):
    server = ThreadingHTTPServer((bind, port), Handler)
    print(f"gpu_agent listening on {bind}:{port}")
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Read-only GPU telemetry agent")
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9014)
    args = parser.parse_args()
    serve(args.bind, args.port)


if __name__ == "__main__":
    main()

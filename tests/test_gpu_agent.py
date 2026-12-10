"""Hermetic tests for the read-only GPU agent."""

import json
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import gpu_agent

CSV8 = ("0, NVIDIA RTX A5000, 24564, 1, 0, 2, 24.15, 32\n"
        "1, NVIDIA RTX A5000, 24564, 22446, 100, 95, 145.60, [N/A]\n"
        "2, only, three\n"
        "3, NVIDIA RTX A5000, N/A, N/A, N/A, N/A, N/A, N/A\n")


def test_parse_csv_maps_the_eight_columns():
    cards = gpu_agent.parse_csv(CSV8)
    assert [c["index"] for c in cards] == [0, 1, 3]
    assert cards[0] == {"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32, "mib": 1}
    assert cards[1]["temp_c"] is None   # [N/A] stays null, never guessed
    assert cards[2]["used_mib"] is None


def test_parse_csv_skips_rows_with_a_bad_shape():
    assert gpu_agent.parse_csv("0, only, three\n") == []
    assert gpu_agent.parse_csv("") == []


def test_read_gpus_refuses_a_failed_nvidia_smi():
    proc = mock.Mock(returncode=1, stdout="", stderr="driver error")
    try:
        gpu_agent.read_gpus(lambda *a, **k: proc)
    except RuntimeError as exc:
        assert "driver error" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


def test_http_status_is_read_only_json():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gpu_agent.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    fake = {"ts": "2026-12-10T00:00:00+00:00", "hostname": "megabeast",
            "gpus": [{"index": 0, "name": "x", "total_mib": 1, "used_mib": 0,
                      "util_pct": 0, "util_mem_pct": 0, "power_w": 20.0,
                      "temp_c": 30, "mib": 0}]}
    try:
        with mock.patch.object(gpu_agent, "status_payload", return_value=fake):
            body = json.loads(urllib.request.urlopen(
                base + "/status?ignored=1", timeout=5).read())
        assert body == fake           # query strings are ignored, never read
        with mock.patch.object(gpu_agent, "status_payload",
                               side_effect=RuntimeError("no nvidia-smi")):
            try:
                urllib.request.urlopen(base + "/status", timeout=5)
            except urllib.error.HTTPError as exc:
                assert exc.code == 503
                assert json.loads(exc.read())["error"] == "no nvidia-smi"
            else:
                raise AssertionError("expected HTTP 503")
        try:
            urllib.request.urlopen(base + "/write", timeout=5)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("expected HTTP 404")
    finally:
        server.shutdown()
        server.server_close()


def test_deploy_script_plans_exactly_one_connection():
    repo = Path(__file__).resolve().parent.parent
    script = repo / "scripts" / "deploy_gpu_agent.ps1"
    deploy = subprocess.run(["powershell", "-NoProfile", "-File", str(script), "-DryRun"],
                            capture_output=True, text=True)
    assert deploy.returncode == 0, deploy.stderr
    assert deploy.stdout.count("ssh ") == 1
    status = subprocess.run(["powershell", "-NoProfile", "-File", str(script),
                             "-Status", "-DryRun"], capture_output=True, text=True)
    assert status.returncode == 0, status.stderr
    assert "ssh" not in status.stdout.lower()   # status is HTTP only

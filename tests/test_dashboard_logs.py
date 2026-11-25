import hashlib
import json
from dashboard import config, logs


def _seed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    run = tmp_path / "phase0/telehandler"
    run.mkdir(parents=True)
    row = {"crop_id": "c0003", "arm": "arm-a", "ts": "2026-11-25T00:00:00+00:00",
           "prompt_tokens": 10, "raw": json.dumps({"verdict": "uncertain"})}
    (run / "discovery.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    (run / "discovery_console.log").write_text(
        "  50/823 c0066 arm-a: prompt=938 completion=105 latency=1.2107s json_ok=True\n",
        encoding="utf-8")
    return run


def test_logs_payload_is_read_only_and_bounded(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    payload = logs.logs_payload(tail=10)
    assert payload["logs"]
    assert any(r["verdict"] == "uncertain" for r in payload["logs"])
    assert any(r["severity"] == "info" for r in payload["logs"])
    assert all(set(r) >= {"ts", "source", "crop", "arm", "verdict", "severity", "detail"}
               for r in payload["logs"])


def test_run_history_reports_artifact_hash(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    history = logs.run_history()
    row = next(r for r in history if r["path"].endswith("discovery.jsonl"))
    artifact = config.REPORTS / "phase0/telehandler/discovery.jsonl"
    expected = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert row["sha256"] == expected
    assert row["rows"] == 1

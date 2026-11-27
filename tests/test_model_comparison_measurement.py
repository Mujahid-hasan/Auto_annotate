"""Ticket #16: latency and VRAM measurement protocol.

External behaviour only: the benchmark CLI is exercised as a subprocess
against the committed synthetic fixture. No GPU, no network, no private
imports. Dry-run cannot measure anything, so it must publish an explicit
not-measured disclosure instead of plausible-looking numbers.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "run_benchmark.py"
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"

LATENCY_VRAM_COLUMNS = (
    "latency_p50_ms", "latency_p90_ms", "latency_p99_ms", "throughput_img_s",
    "peak_VRAM_alloc_MiB", "peak_VRAM_reserved_MiB",
)


def run_cli(tmp_path):
    out = tmp_path / "reports" / "model_comparison"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", "excavator",
         "--frozen-dir", str(FROZEN),
         "--out-dir", str(out),
         "--dry-run"],
        capture_output=True, text=True, cwd=REPO,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads((out / "excavator" / "results.json").read_text(encoding="utf-8"))


def test_dry_run_does_not_publish_fabricated_latency_or_vram(tmp_path):
    """No GPU means no numbers: the columns stay null and say why."""
    results = run_cli(tmp_path)
    for row in results["rows"]:
        for column in LATENCY_VRAM_COLUMNS:
            assert row["metrics"][column] is None, (row["model"], column)
    measurement = results.get("measurement", {})
    assert measurement.get("status") == "not_measured"
    assert "CUDA" in measurement.get("reason", "")


def test_protocol_declares_cuda_timing_and_separate_vram_estimators(tmp_path):
    """A real-run protocol is declared even though dry-run cannot measure."""
    results = run_cli(tmp_path)
    measurement = results.get("measurement", {})
    latency = measurement.get("latency", {})
    vram = measurement.get("vram", {})

    estimator = latency.get("estimator", "")
    assert "CUDA event" in estimator
    assert "synchron" in estimator.lower()
    assert latency.get("warmup", 0) > 0
    assert latency.get("batch", 0) > 0
    assert latency.get("precision")
    assert latency.get("flags")
    precision = latency.get("precision", "")
    assert "unquantised" in precision and "no checkpoint weights" in precision
    assert "AWQ" not in precision and "4-bit" not in precision
    assert latency.get("percentiles") == ["p50", "p90", "p99"]
    assert latency.get("throughput_regime")

    assert "reset_peak_memory_stats" in vram.get("allocated", "")
    assert "max_memory_allocated" in vram.get("allocated", "")
    assert "max_memory_reserved" in vram.get("reserved", "")
    assert vram.get("separate_columns") is True

    assert results.get("cuda_cudnn_versions")
    assert "cuda" in results["cuda_cudnn_versions"]
    assert results.get("library_versions")


def test_rows_carry_cuda_cudnn_and_library_versions(tmp_path):
    """Version provenance belongs on every row, not only in the header."""
    results = run_cli(tmp_path)
    for row in results["rows"]:
        provenance = row.get("provenance", {})
        versions = provenance.get("cuda_cudnn_versions", {})
        assert "cuda" in versions, row["model"]
        assert "cudnn" in versions, row["model"]
        assert provenance.get("library_versions"), row["model"]

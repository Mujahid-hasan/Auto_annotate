#!/usr/bin/env python3
"""Ticket #18 — gated real measurement backend.

This module is imported lazily by ``run_benchmark.py`` only after a matching
launch decision has been validated. It is never imported in dry-run. Every
number it returns comes from a real CUDA measurement; if CUDA, a library or a
device is unavailable it raises instead of inventing a value.

The protocol constants mirror ``MEASUREMENT_PROTOCOL_DISCLOSURE`` in the CLI:
10 warmup iterations and 50 timed iterations at batch 1 for latency percentiles,
50 timed iterations at batch 64 for throughput, and separate allocated/reserved
peak VRAM columns via ``reset_peak_memory_stats``.
"""
from __future__ import annotations

import statistics

WARMUP = 10
ITERATIONS = 50
LATENCY_BATCH = 1
THROUGHPUT_BATCH = 64
IMAGE_SIZE = 224
MIB = 2**20


class MeasurementError(RuntimeError):
    """A real measurement could not be taken; no value is substituted."""


def cuda_context(device_index: int):
    """Return (torch, device) or fail closed. No device means no measurement."""
    try:
        import torch
    except ImportError as exc:
        raise MeasurementError("torch is not installed; no latency or VRAM can be measured") from exc
    if not torch.cuda.is_available():
        raise MeasurementError("CUDA is unavailable; no latency or VRAM can be measured")
    count = torch.cuda.device_count()
    if device_index < 0 or device_index >= count:
        raise MeasurementError(f"GPU {device_index} is unavailable (device_count={count})")
    return torch, torch.device("cuda", device_index)


def cuda_versions(torch, device_index: int = 0) -> dict:
    """Library/CUDA/cuDNN provenance read from the live runtime, not declared."""
    cudnn = None
    cudnn_error = None
    try:
        cudnn = torch.backends.cudnn.version()
    except Exception as exc:
        cudnn_error = f"{type(exc).__name__}: {exc}"
    try:
        gpu = torch.cuda.get_device_name(device_index)
    except Exception as exc:
        gpu = f"not available ({type(exc).__name__}: {exc})"
    return {
        "cuda": str(torch.version.cuda) if torch.version.cuda else "not available",
        "cudnn": str(cudnn) if cudnn is not None else (
            f"not available ({cudnn_error})" if cudnn_error else "not available"),
        "gpu": gpu,
        "device_index": device_index,
    }


def _percentile(sorted_values: list[float], fraction: float) -> float:
    if not sorted_values:
        raise MeasurementError("no timing samples were recorded")
    rank = (len(sorted_values) - 1) * fraction
    lower = int(rank)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = rank - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def measure(model, torch, device) -> dict:
    """Measure one model. Every returned number is observed on the device."""
    model.eval()
    latency_input = torch.zeros(
        (LATENCY_BATCH, 3, IMAGE_SIZE, IMAGE_SIZE), device=device)
    throughput_input = torch.zeros(
        (THROUGHPUT_BATCH, 3, IMAGE_SIZE, IMAGE_SIZE), device=device)

    with torch.no_grad():
        for _ in range(WARMUP):
            model(latency_input)
        torch.cuda.synchronize(device)

        samples: list[float] = []
        for _ in range(ITERATIONS):
            start = torch.cuda.Event(enable_timing=True)
            end = torch.cuda.Event(enable_timing=True)
            start.record()
            model(latency_input)
            end.record()
            torch.cuda.synchronize(device)
            samples.append(float(start.elapsed_time(end)))
    ordered = sorted(samples)

    with torch.no_grad():
        for _ in range(WARMUP):
            model(throughput_input)
        torch.cuda.synchronize(device)
    torch.cuda.reset_peak_memory_stats(device)
    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    with torch.no_grad():
        start.record()
        for _ in range(ITERATIONS):
            model(throughput_input)
        end.record()
        torch.cuda.synchronize(device)
    elapsed_seconds = float(start.elapsed_time(end)) / 1000.0
    if elapsed_seconds <= 0:
        raise MeasurementError("throughput timer returned a non-positive duration")
    throughput = (ITERATIONS * THROUGHPUT_BATCH) / elapsed_seconds
    allocated = float(torch.cuda.max_memory_allocated(device)) / MIB
    reserved = float(torch.cuda.max_memory_reserved(device)) / MIB

    return {
        "status": "measured",
        "reason": "CUDA events with torch.cuda.synchronize(); no estimated values",
        "p50_ms": round(_percentile(ordered, 0.50), 6),
        "p90_ms": round(_percentile(ordered, 0.90), 6),
        "p99_ms": round(_percentile(ordered, 0.99), 6),
        "mean_ms": round(statistics.fmean(ordered), 6),
        "samples": ITERATIONS,
        "batch": LATENCY_BATCH,
        "warmup": WARMUP,
        "throughput_img_s": round(throughput, 6),
        "throughput_batch": THROUGHPUT_BATCH,
        "throughput_iterations": ITERATIONS,
        "peak_allocated_MiB": round(allocated, 6),
        "peak_reserved_MiB": round(reserved, 6),
        "allocator": {
            "allocated": "torch.cuda.reset_peak_memory_stats(); torch.cuda.max_memory_allocated()",
            "reserved": "torch.cuda.max_memory_reserved()",
            "separate_columns": True,
        },
    }

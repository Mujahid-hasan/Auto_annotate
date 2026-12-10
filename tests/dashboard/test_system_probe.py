"""Live system probe with injected fakes (Task 6.2).

No real hardware is touched by the unit tests: a fake NVML module and a fake
psutil module are injected, and the missing-NVML case is an explicit
``nvml=None`` - never the absence of the package on the test machine. The one
live accuracy check at the bottom follows plan 7.4 and skips unless this host
has nvidia-smi, pynvml and a GPU.
"""

import builtins
import importlib.util
import logging
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from dashboard import format as fmt
from dashboard import system_probe

GIB = 1024**3


class FakePsutil:
    """Just the two psutil calls the probe makes."""

    def __init__(self, cpu=35.2, used=8 * GIB, total=16 * GIB):
        self.cpu = cpu
        self.memory = SimpleNamespace(used=used, total=total)
        self.cpu_intervals = []

    def cpu_percent(self, interval=None):
        self.cpu_intervals.append(interval)
        return self.cpu

    def virtual_memory(self):
        return self.memory


class FakeNvml:
    """A pynvml-shaped module: the functions and constant the probe reads."""

    NVML_TEMPERATURE_GPU = 0

    def __init__(self, *, init_error=False, init_failures=0, handle_error=False,
                 util_error=False, memory_error=False, temp_error=False,
                 power_error=False):
        self.init_error = init_error
        self.init_failures = init_failures
        self.handle_error = handle_error
        self.util_error = util_error
        self.memory_error = memory_error
        self.temp_error = temp_error
        self.power_error = power_error
        self.init_calls = 0
        self.shutdown_calls = 0
        self.handle_indices = []

    def nvmlInit(self):
        self.init_calls += 1
        if self.init_error or self.init_calls <= self.init_failures:
            raise RuntimeError("NVML init failed (no driver)")

    def nvmlShutdown(self):
        self.shutdown_calls += 1

    def nvmlDeviceGetHandleByIndex(self, index):
        self.handle_indices.append(index)
        if self.handle_error:
            raise RuntimeError("NVML device lookup failed")
        return f"handle-{index}"

    def nvmlDeviceGetUtilizationRates(self, handle):
        if self.util_error:
            raise RuntimeError("NVML utilization read failed")
        return SimpleNamespace(gpu=87, memory=10)

    def nvmlDeviceGetMemoryInfo(self, handle):
        if self.memory_error:
            raise RuntimeError("NVML memory read failed")
        return SimpleNamespace(used=12 * GIB, total=24 * GIB)

    def nvmlDeviceGetTemperature(self, handle, sensor):
        assert sensor == self.NVML_TEMPERATURE_GPU
        if self.temp_error:
            raise RuntimeError("NVML temperature read failed")
        return 71

    def nvmlDeviceGetPowerUsage(self, handle):
        if self.power_error:
            raise RuntimeError("power reads unsupported on this GPU")
        return 220400  # milliwatts


def _probe(nvml=None, psutil_module=None):
    return system_probe.SystemProbe(
        nvml=nvml, psutil_module=FakePsutil() if psutil_module is None else psutil_module)


# --- Snapshot contract -------------------------------------------------------

def test_snapshot_returns_the_documented_keys():
    snapshot = _probe(FakeNvml()).snapshot()
    assert set(snapshot) == {"gpu", "ram", "cpu_pct"}
    assert set(snapshot["gpu"]) == {
        "util_pct", "mem_used_mb", "mem_total_mb", "temp_c", "power_w"}
    assert set(snapshot["ram"]) == {"used_mb", "total_mb"}


def test_gpu_values_are_read_from_nvml():
    assert _probe(FakeNvml()).gpu() == {
        "util_pct": 87,
        "mem_used_mb": 12288.0,
        "mem_total_mb": 24576.0,
        "temp_c": 71,
        "power_w": 220.4,
    }


def test_gpu_percent_uses_the_percent_scale_formatter():
    """Cross-module contract: util_pct is 0-100, so it goes through fmt_pct100."""
    snapshot = _probe(FakeNvml()).snapshot()
    assert fmt.fmt_pct100(snapshot["gpu"]["util_pct"]) == "87.0%"


# --- Honest degradation ------------------------------------------------------

def test_missing_nvml_is_none_never_zeros():
    assert _probe(nvml=None).gpu() is None
    assert _probe(nvml=None).snapshot()["gpu"] is None


def test_failed_nvml_init_is_none():
    assert _probe(FakeNvml(init_error=True)).gpu() is None


@pytest.mark.parametrize("failure", ["util_error", "memory_error", "temp_error"])
def test_failed_required_read_is_none_not_a_partial_reading(failure):
    assert _probe(FakeNvml(**{failure: True})).gpu() is None


def test_unsupported_power_read_is_none_not_zero():
    gpu = _probe(FakeNvml(power_error=True)).gpu()
    assert gpu is not None
    assert gpu["power_w"] is None
    assert gpu["util_pct"] == 87


# --- Lifecycle ---------------------------------------------------------------

def test_nvml_is_initialised_once_and_uses_device_zero():
    nvml = FakeNvml()
    probe = _probe(nvml)
    probe.gpu()
    probe.gpu()
    assert nvml.init_calls == 1
    assert nvml.handle_indices == [0]


def test_failed_handle_lookup_shuts_nvml_down():
    """A failed lookup must not leak one init refcount per attempt."""
    nvml = FakeNvml(handle_error=True)
    probe = _probe(nvml)
    for _ in range(3):
        assert probe.gpu() is None
    assert nvml.init_calls == 3
    assert nvml.shutdown_calls == 3


def test_init_retries_after_a_failure():
    nvml = FakeNvml(init_failures=1)
    probe = _probe(nvml)
    assert probe.gpu() is None
    assert probe.gpu() is not None
    assert nvml.init_calls == 2
    # The failed init never incremented the refcount, so nothing to release.
    assert nvml.shutdown_calls == 0


def test_close_is_idempotent():
    nvml = FakeNvml()
    probe = _probe(nvml)
    probe.gpu()
    probe.close()
    probe.close()
    assert nvml.shutdown_calls == 1


def test_probe_reinitialises_after_close():
    nvml = FakeNvml()
    probe = _probe(nvml)
    assert probe.gpu() is not None
    probe.close()
    assert probe.gpu() is not None
    assert nvml.init_calls == 2


def test_close_without_nvml_is_a_noop():
    _probe(nvml=None).close()


# --- Logging -----------------------------------------------------------------

def test_nvml_failure_is_logged_with_a_traceback(caplog):
    with caplog.at_level(logging.WARNING, logger="dashboard.system_probe"):
        assert _probe(FakeNvml(init_error=True)).gpu() is None
    assert caplog.records
    assert caplog.records[-1].exc_info is not None


# --- Import degradation ------------------------------------------------------

def test_load_nvml_degrades_when_the_driver_library_is_missing(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pynvml":
            raise OSError("libnvidia-ml not found")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert system_probe._load_nvml() is None


# --- RAM / CPU ---------------------------------------------------------------

def test_ram_is_a_mebibyte_pair():
    assert _probe(nvml=None).ram() == (8192.0, 16384.0)


def test_cpu_pct_uses_a_non_blocking_sample():
    psutil = FakePsutil(cpu=35.2)
    probe = system_probe.SystemProbe(nvml=None, psutil_module=psutil)
    assert probe.cpu_pct() == 35.2
    assert psutil.cpu_intervals == [None]


def test_missing_psutil_is_a_clear_error():
    probe = system_probe.SystemProbe(nvml=None, psutil_module=None)
    with pytest.raises(RuntimeError):
        probe.ram()
    with pytest.raises(RuntimeError):
        probe.cpu_pct()


# --- Plan 7.4 accuracy check (live, skipped off a GPU host) ------------------

@pytest.mark.live
def test_live_sample_matches_nvidia_smi():
    """One live sample vs nvidia-smi within the plan's tolerances.

    Skips unless this host has nvidia-smi, pynvml and a GPU. Device 0 is used
    by both sides; nvidia-smi's CSV is queried with ``nounits`` so the fields
    parse as plain numbers.
    """
    if shutil.which("nvidia-smi") is None:
        pytest.skip("nvidia-smi not available")
    if importlib.util.find_spec("pynvml") is None:
        pytest.skip("pynvml not installed")
    probe = system_probe.SystemProbe()
    try:
        gpu = probe.gpu()
        if gpu is None:
            pytest.skip("no GPU present")
        output = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=30)
        if output.returncode != 0:
            pytest.skip(f"nvidia-smi failed: {output.stderr.strip()}")
        util, mem_used, mem_total, temp = (
            float(part) for part in output.stdout.splitlines()[0].split(","))
    finally:
        probe.close()

    assert abs(gpu["util_pct"] - util) <= 10
    assert abs(gpu["mem_used_mb"] - mem_used) <= 256
    assert abs(gpu["mem_total_mb"] - mem_total) <= 256
    assert abs(gpu["temp_c"] - temp) <= 3

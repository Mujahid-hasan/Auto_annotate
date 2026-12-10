"""Live system probe with injected fakes (Task 6.2).

No real hardware is touched: a fake NVML module and a fake psutil module are
injected, and the missing-NVML case is an explicit ``nvml=None`` - never the
absence of the package on the test machine.
"""

from types import SimpleNamespace

import pytest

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

    def __init__(self, *, init_error=False, memory_error=False,
                 power_error=False):
        self.init_error = init_error
        self.memory_error = memory_error
        self.power_error = power_error
        self.init_calls = 0
        self.handle_indices = []

    def nvmlInit(self):
        self.init_calls += 1
        if self.init_error:
            raise RuntimeError("NVML init failed (no driver)")

    def nvmlDeviceGetHandleByIndex(self, index):
        self.handle_indices.append(index)
        return f"handle-{index}"

    def nvmlDeviceGetUtilizationRates(self, handle):
        return SimpleNamespace(gpu=87, memory=10)

    def nvmlDeviceGetMemoryInfo(self, handle):
        if self.memory_error:
            raise RuntimeError("NVML memory read failed")
        return SimpleNamespace(used=12 * GIB, total=24 * GIB)

    def nvmlDeviceGetTemperature(self, handle, sensor):
        assert sensor == self.NVML_TEMPERATURE_GPU
        return 71

    def nvmlDeviceGetPowerUsage(self, handle):
        if self.power_error:
            raise RuntimeError("power reads unsupported on this GPU")
        return 220400  # milliwatts


def _probe(nvml=None, psutil_module=None):
    return system_probe.SystemProbe(
        nvml=nvml, psutil_module=FakePsutil() if psutil_module is None else psutil_module)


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


def test_missing_nvml_is_none_never_zeros():
    assert _probe(nvml=None).gpu() is None
    assert _probe(nvml=None).snapshot()["gpu"] is None


def test_failed_nvml_init_is_none():
    assert _probe(FakeNvml(init_error=True)).gpu() is None


def test_failed_nvml_read_is_none_not_a_partial_reading():
    assert _probe(FakeNvml(memory_error=True)).gpu() is None


def test_unsupported_power_read_is_none_not_zero():
    gpu = _probe(FakeNvml(power_error=True)).gpu()
    assert gpu is not None
    assert gpu["power_w"] is None
    assert gpu["util_pct"] == 87


def test_nvml_is_initialised_once_and_uses_device_zero():
    nvml = FakeNvml()
    probe = _probe(nvml)
    probe.gpu()
    probe.gpu()
    assert nvml.init_calls == 1
    assert nvml.handle_indices == [0]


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

"""Live hardware probe for the experiment dashboard (Task 6.2).

Reads the machine's GPU through NVML (``pynvml``) and RAM/CPU through psutil,
returning the payload documented for ``GET /api/system/live`` (plan 7.3)::

    {"gpu": {"util_pct", "mem_used_mb", "mem_total_mb", "temp_c", "power_w"},
     "ram": {"used_mb", "total_mb"},
     "cpu_pct"}

The class also implements the stats sampler's ``Probe`` protocol from
``scripts/annotation/experiment/stats.py`` by shape - ``gpu()``, ``ram()`` and
``cpu_pct()`` - so the runner can sample hardware without opening a device
itself (plan 7.4: the concrete probe belongs to the dashboard).

Honesty rules (plan 7.4: never a fake 0):

* ``gpu()`` is None when NVML is unavailable, when initialisation fails, or
  when a required read fails - never a dict of zeros. Power is the one
  optional reading: a driver that does not support it yields ``power_w:
  None`` while the other fields stay real.
* ``pynvml`` is optional and is not installed in this environment, so the
  default probe reports no GPU here; when it is installed the same code reads
  device ``device_index`` (default 0). psutil is required for CPU/RAM and
  raises a clear ``RuntimeError`` when an injected probe disables it.

Units follow the run store's stats row: memory is mebibytes (``/ 1024**2``,
so 32 GiB is 32768 MB as in the plan's example), utilisation is a 0-100
percent, temperature is Celsius and power is watts (NVML reports milliwatts).

Both libraries are injectable (``nvml``, ``psutil_module``) so tests run
without hardware: an explicit ``None`` means "unavailable", the default
sentinel loads the real module lazily.
"""
from __future__ import annotations

# Distinguishes "caller did not inject anything" (use the real module) from an
# explicit None (this probe has no NVML/psutil - tests rely on that).
_UNSET = object()


def _load_nvml():
    try:
        import pynvml
    except ImportError:
        return None
    return pynvml


def _load_psutil():
    try:
        import psutil
    except ImportError:
        return None
    return psutil


class SystemProbe:
    """One live sample of GPU, RAM and CPU, with injectable modules.

    Not synchronised: NVML and psutil calls are safe to make from several
    threads (the sampler thread and dashboard request handlers share it), and
    the only mutable state is the cached device handle, whose worst case is a
    duplicated lookup.
    """

    def __init__(self, nvml=_UNSET, psutil_module=_UNSET, device_index=0):
        self._nvml = _load_nvml() if nvml is _UNSET else nvml
        self._psutil = _load_psutil() if psutil_module is _UNSET else psutil_module
        self._device_index = device_index
        self._handle = None

    def _device_handle(self):
        """The NVML device handle, initialising NVML on first use."""
        if self._handle is None:
            self._nvml.nvmlInit()
            self._handle = self._nvml.nvmlDeviceGetHandleByIndex(self._device_index)
        return self._handle

    def gpu(self) -> dict | None:
        """GPU metrics, or None when NVML cannot provide them (never zeros)."""
        nvml = self._nvml
        if nvml is None:
            return None
        try:
            handle = self._device_handle()
            util = nvml.nvmlDeviceGetUtilizationRates(handle)
            memory = nvml.nvmlDeviceGetMemoryInfo(handle)
            temperature = nvml.nvmlDeviceGetTemperature(
                handle, nvml.NVML_TEMPERATURE_GPU)
            try:
                power_w = nvml.nvmlDeviceGetPowerUsage(handle) / 1000.0
            except Exception:
                # Power is optional: some GPUs/drivers do not expose it, and
                # the rest of the reading is still real.
                power_w = None
            return {
                "util_pct": util.gpu,
                "mem_used_mb": memory.used / 1024**2,
                "mem_total_mb": memory.total / 1024**2,
                "temp_c": temperature,
                "power_w": power_w,
            }
        except Exception:
            # A missing driver, a reset, or any per-function NVML error: the
            # card is unavailable, so report None rather than a partial row.
            return None

    def _psutil_required(self):
        if self._psutil is None:
            raise RuntimeError("psutil is required for CPU/RAM readings")
        return self._psutil

    def cpu_pct(self) -> float:
        """CPU load percentage, sampled non-blocking since the last call."""
        return float(self._psutil_required().cpu_percent(interval=None))

    def ram(self) -> tuple[float, float]:
        """(used, total) RAM in mebibytes."""
        memory = self._psutil_required().virtual_memory()
        return memory.used / 1024**2, memory.total / 1024**2

    def snapshot(self) -> dict:
        """The ``/api/system/live`` payload: gpu, ram object and cpu_pct."""
        used_mb, total_mb = self.ram()
        return {
            "gpu": self.gpu(),
            "ram": {"used_mb": used_mb, "total_mb": total_mb},
            "cpu_pct": self.cpu_pct(),
        }

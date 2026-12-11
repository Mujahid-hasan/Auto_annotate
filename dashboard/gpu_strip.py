"""One-line GPU status for the shell strip.

The strip answers one question on every page: *which GPU is free, right now?*
It is a glance, not a dashboard - the Compute page carries the detail - so this
module formats the smallest honest line per connected host:

    bigbeast reachable · GPU0 free 24.0/24.0 GiB · GPU1 free 24.0/24.0 GiB · 33°C

Honesty rules (the review's banned strings):

* a value that is unknown is **omitted**, never rendered - no ``null``, no
  ``not_measured``, no placeholder;
* VRAM is GiB with one decimal, free/total (``24564 MiB`` is unreadable);
* watts are not shown at all; temperature only when a card reports it;
* the state is a word (``reachable`` / ``unreachable``), never a colour alone.

Pure functions over the ``/api/operator/hosts`` rows: no I/O, so every state is
unit-tested with a fixture.
"""

from __future__ import annotations

# At most this many per-GPU entries fit one strip line at 760px width; the
# most-free cards are kept so the line answers "which GPU can I take".
MAX_GPU_ENTRIES = 2


def gib(mib: float) -> str:
    """MiB -> GiB with one decimal: 24564 -> ``"24.0"``."""
    return f"{float(mib) / 1024:.1f}"


def _free_and_total(card: dict):
    """(index, free MiB, total MiB) or None when the card has no usable pair."""
    index = card.get("index")
    total = card.get("total_mib")
    used = card.get("used_mib")
    if used is None:
        used = card.get("mib")
    if index is None or total is None or used is None:
        return None
    return index, max(0, total - used), total


def gpu_summary(cards) -> str:
    """Compact VRAM line: per-card when it fits, the most-free cards plus a count otherwise."""
    known = [row for row in (_free_and_total(c) for c in (cards or [])
                             if isinstance(c, dict)) if row]
    if not known:
        return ""
    if len(known) <= MAX_GPU_ENTRIES:
        shown = sorted(known, key=lambda row: row[0])
    else:
        # Keep the most free cards (ties: lower index), then show them by index.
        shown = sorted(sorted(known, key=lambda row: -row[1])[:MAX_GPU_ENTRIES],
                       key=lambda row: row[0])
    parts = [f"GPU{index} free {gib(free)}/{gib(total)} GiB"
             for index, free, total in shown]
    if len(known) > MAX_GPU_ENTRIES:
        parts.append(f"+{len(known) - MAX_GPU_ENTRIES} more")
    return " · ".join(parts)


def max_temp_c(cards):
    """Hottest measured card temperature, or None when no card reports one."""
    temps = [c["temp_c"] for c in (cards or [])
             if isinstance(c, dict)
             and isinstance(c.get("temp_c"), (int, float))
             and not isinstance(c.get("temp_c"), bool)]
    return max(temps) if temps else None


def host_line(host: dict) -> dict:
    """One host's strip entry: ``{name, state, detail}`` with detail possibly "".

    ``reachable`` means the host link is usable: it is connected and its last
    probe did not fail. A connected host with no sample yet stays reachable -
    nothing has failed - while a failed probe or a disconnected host is
    honestly ``unreachable``.

    A failed probe keeps the last real measurement instead of erasing it: the
    detail is then prefixed ``last`` so old numbers never read as current ones.
    """
    host = host or {}
    latest = host.get("latest") or {}
    measured = host.get("last_measurement") or latest
    cards = measured.get("gpus") or []
    failed = host.get("probe_failed")
    if failed is None:  # hand-built rows without the probe fields
        failed = bool(latest.get("error"))
    reachable = bool(host.get("connected")) and not failed
    parts = []
    if host.get("connected"):
        summary = gpu_summary(cards)
        if summary and not reachable:
            summary = f"last {summary}"
        parts.append(summary)
        temp = max_temp_c(cards)
        if temp is not None:
            parts.append(f"{int(round(temp))}°C")
    return {
        "name": host.get("name") or host.get("id") or "",
        "state": "reachable" if reachable else "unreachable",
        "detail": " · ".join(part for part in parts if part),
    }


def strip_lines(hosts) -> list:
    """One entry per connected host, in registry order; [] when none is connected."""
    return [host_line(host) for host in (hosts or [])
            if isinstance(host, dict) and host.get("connected")]


def decorate(hosts) -> list:
    """Add the formatted ``strip`` entry to each hosts-snapshot row."""
    return [dict(host, strip=host_line(host)) for host in (hosts or [])]

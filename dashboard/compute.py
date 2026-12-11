"""The Compute page view: host cards, GPU rows, sparklines and history charts.

Everything the page prints or draws is built here, from the existing snapshots:
``dashboard.operators.hosts_snapshot`` rows, the stored GPU history rows and the
audit events. The renderer maps these strings to HTML and these points to SVG;
it formats nothing and never invents a value.

Honesty rules (the review's banned strings):

* a value that is unknown is **omitted**, never rendered - no ``null``, no
  ``not_measured``, no placeholder;
* VRAM is GiB with one decimal (``24564 MiB`` is unreadable);
* temperature is ``36°C``, power is whole ``W``, and both are secondary;
* state is a word: ``FREE`` / ``BUSY`` / ``SELECTED`` (or no badge when nothing
  was measured - a missing measurement is not "free");
* history is the stored samples only: a range with fewer than two samples is an
  honest placeholder, and a range longer than the stored file says how much
  history actually exists.

Pure functions over plain dicts: no I/O, so every state is unit-tested.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from dashboard import operators
from dashboard.gpu_strip import gib
from dashboard.gpu_telemetry import retry_label

# The three ranges the stored history can answer.
RANGES = (1, 6, 24)
SPARK_MINUTES = 60
SPARK_W = 120
SPARK_H = 28
CHART_W = 640
CHART_H = 130
CHART_PAD = {"l": 46, "r": 46, "t": 16, "b": 22}
# Enough annotation labels to read; beyond that the lines stay but labels stop.
MAX_ANNOTATION_LABELS = 8

# One label per audited run action, in both recorded shapes (legacy direct
# action and the gateway's executed `target`).
RUN_LABELS = {
    "start_annotate": ("Annotation started", "start"),
    "stop_annotate": ("Annotation stopped", "stop"),
    "launch_gpu": ("GPU launched", "gpu"),
    "release_gpu": ("GPU released", "gpu"),
    "resume_last_frame": ("Resumed last frame", "start"),
    "cancel": ("Job cancelled", "stop"),
}


def _number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def parse_ts(value):
    """ISO timestamp -> aware datetime, or None when it is unusable."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def age_words(seconds):
    """Seconds -> plain words ("just now", "2 min ago", "3 h ago"), or None.

    A future timestamp (clock skew) reads "just now"; a negative or unusable
    value is unknown and omitted instead of printed as a negative age.
    """
    if not _number(seconds):
        return None
    seconds = float(seconds)
    if seconds < 10:
        return "just now"
    if seconds < 60:
        return f"{int(seconds)} s ago"
    if seconds < 3600:
        return f"{round(seconds / 60)} min ago"
    if seconds < 86400:
        return f"{round(seconds / 3600)} h ago"
    return f"{round(seconds / 86400)} d ago"


def range_label(hours: int) -> str:
    """1 -> "the last hour"; 6/24 -> "the last 6 hours"."""
    return "the last hour" if int(hours) == 1 else f"the last {int(hours)} hours"


def _used_mib(card):
    used = card.get("used_mib")
    return card.get("mib") if used is None else used


def vram_view(card):
    """The VRAM bar: used/total/free in GiB, fill percent and labels, or None."""
    used = _used_mib(card or {})
    total = (card or {}).get("total_mib")
    if not _number(used) or not _number(total) or total <= 0:
        return None
    used = max(0.0, min(float(used), float(total)))
    free = float(total) - used
    return {
        "used_gib": gib(used),
        "total_gib": gib(total),
        "free_gib": gib(free),
        "used_label": f"{gib(used)} / {gib(total)} GiB",
        "free_label": f"{gib(free)} GiB free",
        "used_pct": round(used / float(total) * 100, 1),
    }


def short_gpu_name(name):
    """``NVIDIA RTX A5000`` -> ``RTX A5000``; unknown stays None (omitted)."""
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    if name.startswith("NVIDIA "):
        name = name[len("NVIDIA "):]
    return name


def gpu_title(card):
    """``GPU 0 · RTX A5000`` (the name part only when it was measured)."""
    index = (card or {}).get("index")
    name = short_gpu_name((card or {}).get("name"))
    return f"GPU {index}" + (f" · {name}" if name else "")


def util_text(card):
    util = (card or {}).get("util_pct")
    return f"{util:.0f}%" if _number(util) else None


def secondary_text(card):
    """Secondary line ``36°C · 20W``; each part only when measured."""
    parts = []
    temp = (card or {}).get("temp_c")
    if _number(temp):
        parts.append(f"{round(temp)}°C")
    power = (card or {}).get("power_w")
    if _number(power):
        parts.append(f"{round(power)}W")
    return " · ".join(parts) or None


def badge_view(card, selected: bool):
    """FREE / BUSY / SELECTED as a word, or None when nothing was measured.

    Occupancy is the backend's own rule (``operators.is_occupied``), the same
    one the selection guard uses, so the badge and the 409 can never disagree.
    """
    if selected:
        return {"word": "SELECTED", "tone": "selected"}
    card = card or {}
    if not any(card.get(key) is not None
               for key in ("used_mib", "mib", "util_pct", "util_mem_pct")):
        return None
    busy = operators.is_occupied(card)
    return {"word": "BUSY" if busy else "FREE", "tone": "busy" if busy else "free"}


def sparkline(values):
    """Last-hour VRAM shape: SVG points plus min/max/latest labels, or None.

    Fewer than two measured values draw nothing: one point is not a trend.
    """
    numbers = [float(v) for v in (values or []) if _number(v)]
    if len(numbers) < 2:
        return None
    low, high = min(numbers), max(numbers)
    pad = 2.0
    usable = SPARK_H - 2 * pad
    step = SPARK_W / (len(numbers) - 1)
    points = []
    for position, value in enumerate(numbers):
        x = position * step
        if high == low:
            y = pad + usable / 2
        else:
            y = pad + usable - (value - low) / (high - low) * usable
        points.append(f"{x:.1f},{y:.1f}")
    return {
        "points": " ".join(points),
        "view_box": f"0 0 {SPARK_W} {SPARK_H}",
        "min_label": f"{gib(low)} GiB",
        "max_label": f"{gib(high)} GiB",
        "latest_label": f"{gib(numbers[-1])} GiB",
        "count": len(numbers),
    }


def _card_series(rows, host, index):
    """(ts, used MiB, util %) per stored sample that measured this card."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("host") != host:
            continue
        ts = parse_ts(row.get("ts"))
        if ts is None:
            continue
        for card in row.get("gpus") or []:
            if not isinstance(card, dict) or card.get("index") != index:
                continue
            used = _used_mib(card)
            if _number(used):
                out.append({"ts": ts, "used": float(used),
                            "util": card.get("util_pct")
                            if _number(card.get("util_pct")) else None,
                            "total": card.get("total_mib")
                            if _number(card.get("total_mib")) else None,
                            "name": short_gpu_name(card.get("name"))})
    out.sort(key=lambda item: item["ts"])
    return out


def run_annotations(events, start, end):
    """Job events inside the window, labelled, in both recorded event shapes."""
    rows = []
    seen = set()
    for event in events or []:
        if not isinstance(event, dict):
            continue
        action = event.get("action")
        if action == "execute":
            action = event.get("target")
        if action not in RUN_LABELS:
            continue
        ts = parse_ts(event.get("ts"))
        if ts is None or not (start <= ts <= end):
            continue
        key = (ts.isoformat(), action)
        if key in seen:
            continue
        seen.add(key)
        label, kind = RUN_LABELS[action]
        rows.append({"ts": ts.isoformat(), "label": label, "kind": kind})
    rows.sort(key=lambda item: item["ts"])
    return rows


def _nice_max(value: float) -> float:
    """Smallest 1/2/2.5/5 x 10^n ceiling, for an axis without a known total."""
    if value <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * power:
            return float(step * power)
    return float(10 * power)


def _clock(ts: datetime) -> str:
    return ts.strftime("%H:%M")


def gpu_chart(host_id, index, rows, hours, now, marks):
    """One per-GPU VRAM/util chart, or an honest placeholder when too thin."""
    start = now - timedelta(hours=int(hours))
    series = [item for item in _card_series(rows, host_id, index)
              if start <= item["ts"] <= now]
    name = series[-1]["name"] if series and series[-1]["name"] else None
    title = f"GPU {index}" + (f" · {name}" if name else "")
    question = f"How busy was GPU {index} in {range_label(hours)}?"
    chart = {
        "key": f"{host_id}:{index}",
        "title": title,
        "question": question,
        "placeholder": None,
        "reason": None,
        "context": f"{host_id} · {len(series)} samples",
        "annotations": [],
        "annotation_note": "",
        "legend": [
            {"label": "VRAM used (GiB)", "style": "solid"},
            {"label": "GPU utilisation (%)", "style": "dashed"},
        ],
        "aria_label": f"{host_id} {title} memory and utilisation history",
    }
    if len(series) < 2:
        chart["placeholder"] = "Not enough data yet"
        chart["reason"] = ("No samples in this range." if not series
                           else "Only one sample in this range.")
        return chart

    first, last = series[0]["ts"], series[-1]["ts"]
    span = (last - first).total_seconds() or 1.0
    plot_w = CHART_W - CHART_PAD["l"] - CHART_PAD["r"]
    plot_h = CHART_H - CHART_PAD["t"] - CHART_PAD["b"]
    top = CHART_PAD["t"]
    bottom = CHART_PAD["t"] + plot_h

    def x(ts):
        return CHART_PAD["l"] + (ts - first).total_seconds() / span * plot_w

    latest_total = next((item["total"] for item in reversed(series)
                         if item["total"]), None)
    peak_used = max(item["used"] for item in series)
    if latest_total:
        max_mib = float(latest_total)
    else:
        max_mib = _nice_max(max(1.0, math.ceil(peak_used / 1024))) * 1024

    def y_vram(value):
        return top + plot_h - (value / max_mib) * plot_h

    def y_util(value):
        value = min(max(float(value), 0.0), 100.0)
        return top + plot_h - (value / 100.0) * plot_h

    vram_points = " ".join(f"{x(item['ts']):.1f},{y_vram(item['used']):.1f}"
                           for item in series)
    util_points = " ".join(f"{x(item['ts']):.1f},{y_util(item['util']):.1f}"
                           for item in series if item["util"] is not None)
    mid = top + plot_h / 2

    # Coverage: say how much of the requested range the stored file really has.
    host_times = [parse_ts(row.get("ts")) for row in rows or []
                  if isinstance(row, dict) and row.get("host") == host_id
                  and row.get("gpus")]
    host_times = [ts for ts in host_times if ts is not None]
    covered = hours
    if host_times:
        covered = (now - max(start, min(host_times))).total_seconds() / 3600
    if covered < hours - 0.1:
        chart["context"] += f" · history covers {covered:.1f} h of the last {int(hours)} h"
    else:
        chart["context"] += " · history covers the full range"

    marks_in = [mark for mark in marks
                if first <= parse_ts(mark["ts"]) <= last]
    annotations = []
    for position, mark in enumerate(marks_in[:MAX_ANNOTATION_LABELS]):
        mark_x = x(parse_ts(mark["ts"]))
        anchor = ("start" if mark_x < CHART_PAD["l"] + 40
                  else "end" if mark_x > CHART_W - CHART_PAD["r"] - 40
                  else "middle")
        annotations.append({
            "x": round(mark_x, 1), "label": mark["label"], "kind": mark["kind"],
            "anchor": anchor, "lane": position % 2,
            "y": top + 4 + (position % 2) * 12,
        })
    chart.update({
        "plot": {"width": CHART_W, "height": CHART_H,
                 "left": CHART_PAD["l"], "right": CHART_W - CHART_PAD["r"],
                 "top": top, "bottom": bottom},
        "vram_points": vram_points,
        "util_points": util_points,
        "left_axis": [
            {"y": top + 4, "label": f"{gib(max_mib)} GiB"},
            {"y": mid + 4, "label": f"{gib(max_mib / 2)} GiB"},
            {"y": bottom, "label": "0 GiB"},
        ],
        "right_axis": [
            {"y": top + 4, "label": "100%"},
            {"y": mid + 4, "label": "50%"},
            {"y": bottom, "label": "0%"},
        ],
        "x_labels": [
            {"x": CHART_PAD["l"], "y": CHART_H - 4,
             "label": f"{_clock(first)} UTC", "anchor": "start"},
            {"x": CHART_W - CHART_PAD["r"], "y": CHART_H - 4,
             "label": f"{_clock(last)} UTC", "anchor": "end"},
        ],
        "annotations": annotations,
        "annotation_note": (f"{len(marks_in)} job event(s) in this range"
                            if marks_in else "No job events in this range"),
    })
    return chart


def host_card(host, rows, now):
    """One host card: identity, connect state, sample age and its GPU rows."""
    host = host or {}
    host_id = host.get("id") or host.get("name") or ""
    latest = host.get("latest") or {}
    # A failed probe never erases the last real measurement: show those rows,
    # their age and one honest note about the probe.
    measured = host.get("last_measurement") or latest
    selected = host.get("selected") or None
    gpus = []
    for card in measured.get("gpus") or []:
        if not isinstance(card, dict):
            continue
        index = card.get("index")
        is_selected = bool(selected and selected.get("index") == index)
        recent = [item["used"] for item in _card_series(rows, host_id, index)
                  if now - timedelta(minutes=SPARK_MINUTES) <= item["ts"] <= now]
        vram = vram_view(card)
        badge = badge_view(card, is_selected)
        gpus.append({
            "index": index,
            "title": gpu_title(card),
            "vram": vram,
            "util": util_text(card),
            "secondary": secondary_text(card),
            "badge": badge,
            "selected": is_selected,
            "spark": sparkline(recent),
            "aria_label": (f"GPU {index} is selected for the next launch"
                           if is_selected
                           else f"Select GPU {index} for the next launch"),
            "select_label": ("Selected for next launch" if is_selected
                             else "Select for next launch"),
            "confirm_label": f"Confirm occupied GPU {index}",
            "occupied_note": None,
        })
        if badge and badge["word"] == "BUSY" and vram:
            gpus[-1]["occupied_note"] = (
                f"GPU {index} on {host_id} is occupied "
                f"({vram['used_label']} in use). Select it anyway?")
    age = age_words(host.get("sample_age_s"))
    meta = " · ".join(part for part in (
        host.get("address"),
        f"user {host['user']}" if host.get("user") else None) if part)
    retry = retry_label(host.get("ssh_retry_at")) if host.get("probe_error") else None
    probe_note = None
    if host.get("probe_error"):
        probe_note = ("Agent unreachable"
                      + (f" · SSH retry at {retry}" if retry
                         else " · SSH fallback available"))
    return {
        "id": host_id,
        "name": host.get("name") or host_id,
        "address": host.get("address"),
        "user": host.get("user"),
        "connected": bool(host.get("connected")),
        "state_word": "Connected" if host.get("connected") else "Not connected",
        "state_tone": "connected" if host.get("connected") else "disconnected",
        "age_label": f"last sample {age}" if age else "No sample yet",
        "meta": meta,
        "probe_note": probe_note,
        # The manual fallback button is disabled while the cooldown runs; its
        # label is the next safe attempt, formatted here, never in JS.
        "ssh_retry_label": f"SSH retry {retry}" if retry else None,
        "connect_label": "Disconnect" if host.get("connected") else "Connect",
        "gpus": gpus,
        "empty_text": (None if gpus else
                       ("The last probe returned no GPU rows." if latest
                        else "No GPU sample yet.")),
    }


def selection_view(hosts):
    """The "selected for next launch" note with its real consequences."""
    for host in hosts or []:
        selected = host.get("selected")
        if not selected:
            continue
        sample = host.get("last_measurement") or host.get("latest") or {}
        card = next((card for card in sample.get("gpus") or []
                     if card.get("index") == selected.get("index")), None)
        occupied = operators.is_occupied(card) if card else False
        return {
            "selected": True,
            "host": host.get("id"),
            "index": selected.get("index"),
            "occupied": occupied,
            "tone": "warning" if occupied else "ok",
            "text": (f"GPU {selected.get('index')} on {host.get('id')} "
                     "is selected for the next launch."),
            "consequence": (
                "The choice is saved in the operator state and audited. "
                "Nothing launches automatically; Overview warns if this GPU "
                "is occupied."),
        }
    return {
        "selected": False,
        "host": None,
        "index": None,
        "occupied": False,
        "tone": "neutral",
        "text": "No GPU selected for the next launch.",
        "consequence": ("Pick a GPU row to record which card the next launch "
                        "should use."),
    }


def compute_view(hosts, rows, events, hours=1, now_ts=None):
    """The whole Compute page payload, built once on the server."""
    hours = int(hours)
    if hours not in RANGES:
        raise ValueError(f"hours must be one of {RANGES}")
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    marks = run_annotations(events, start, now)

    targets = []
    for host in hosts or []:
        indices = set()
        for row in rows or []:
            if not isinstance(row, dict) or row.get("host") != host.get("id"):
                continue
            indices.update(card.get("index") for card in row.get("gpus") or []
                           if isinstance(card, dict)
                           and card.get("index") is not None)
        for card in (host.get("latest") or {}).get("gpus") or []:
            if isinstance(card, dict) and card.get("index") is not None:
                indices.add(card.get("index"))
        targets.extend((host.get("id"), index) for index in sorted(indices))

    charts = [gpu_chart(host_id, index, rows, hours, now, marks)
              for host_id, index in targets]
    return {
        "range": {
            "hours": hours,
            "label": range_label(hours),
            "options": [{"hours": option, "label": f"{option} h",
                         "active": option == hours} for option in RANGES],
        },
        "hosts": [host_card(host, rows, now) for host in hosts or []],
        "selection": selection_view(hosts),
        "charts": charts,
        "charts_empty_text": None if charts else (
            "No GPU history yet. Connect a host and sample it."),
        "annotations": {
            "total": len(marks),
            "note": (f"{len(marks)} job event(s) in this range"
                     if marks else "No job events in this range"),
        },
    }

"""The Compute page view: host cards, GPU rows, sparklines and history charts.

Everything the page prints or draws is built here, from the existing snapshots:
``dashboard.operators.hosts_snapshot`` rows, the stored GPU history rows and the
audit events. The renderer maps these strings to HTML and these points to SVG;
it formats nothing and never invents a value.

Honesty rules (the review's banned strings):

* a value that is unknown is **omitted**, never rendered - no ``null``, no
  ``not_measured``, no placeholder;
* VRAM is GiB with one decimal (``24564 MiB`` is unreadable), printed once per
  row as free/total with used/total in the bar's accessible name;
* temperature is ``36°C``; it is the only per-card secondary fact;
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
# Small multiples: the same two series at a glance, without axes or marks.
SMALL_W = 320
SMALL_H = 64
SMALL_PAD = {"l": 4, "r": 4, "t": 6, "b": 6}
# One caption for the whole history block, so no chart repeats the legend.
HISTORY_CAPTION = ("VRAM used (solid) and utilisation (dashed); "
                   "the amber marks are job events.")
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


def _count(n, noun) -> str:
    """``1 GPU`` / ``8 GPUs``: a number with its noun, never a bare digit."""
    n = int(n)
    return f"{n} {noun}" + ("" if n == 1 else "s")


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
    """The VRAM bar: used/total/free in GiB, fill percent and the merged label.

    One number is printed once: the row shows free/total, the bar's accessible
    name carries used/total, and the fill percent is the bar itself.
    """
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
        "free_total_label": f"{gib(free)} / {gib(total)} GiB",
        "used_total_label": f"{gib(used)} / {gib(total)} GiB",
        "aria_label": f"VRAM {gib(used)} of {gib(total)} GiB used",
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


def temp_text(card):
    """``36°C`` when measured; the table has a temp column, not a power one."""
    temp = (card or {}).get("temp_c")
    return f"{round(temp)}°C" if _number(temp) else None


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
        # One line under the sparkline; the unit is printed once.
        "values_label": (f"min {gib(low)} · max {gib(high)} · "
                         f"now {gib(numbers[-1])} GiB"),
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


def _chart_geometry(series, width, height, pad):
    """Time-proportional x, VRAM and utilisation y, for any chart size."""
    first, last = series[0]["ts"], series[-1]["ts"]
    span = (last - first).total_seconds() or 1.0
    plot_w = width - pad["l"] - pad["r"]
    plot_h = height - pad["t"] - pad["b"]
    top = pad["t"]
    bottom = pad["t"] + plot_h

    def x(ts):
        return pad["l"] + (ts - first).total_seconds() / span * plot_w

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

    return {
        "first": first, "last": last, "x": x, "max_mib": max_mib,
        "top": top, "bottom": bottom,
        "left": pad["l"], "right": width - pad["r"],
        "width": width, "height": height,
        "vram_points": " ".join(
            f"{x(item['ts']):.1f},{y_vram(item['used']):.1f}" for item in series),
        "util_points": " ".join(
            f"{x(item['ts']):.1f},{y_util(item['util']):.1f}"
            for item in series if item["util"] is not None),
    }


def gpu_chart(host_id, index, rows, hours, now, marks, full=True, host_count=1):
    """One per-GPU VRAM/util chart, or an honest placeholder when too thin.

    ``full`` draws the axes and job marks for the selected GPU; the rest are
    small multiples labelled by GPU index, with no repeated question or legend.
    """
    start = now - timedelta(hours=int(hours))
    series = [item for item in _card_series(rows, host_id, index)
              if start <= item["ts"] <= now]
    name = series[-1]["name"] if series and series[-1]["name"] else None
    label = f"GPU {index}"
    if full and name:
        label += f" · {name}"
    if host_count > 1:
        label += f" · {host_id}"
    chart = {
        "key": f"{host_id}:{index}",
        "label": label,
        "full": bool(full),
        "placeholder": None,
        "reason": None,
        "context": None,
        "annotations": [],
        "aria_label": f"{host_id} GPU {index} memory and utilisation history",
    }
    if len(series) < 2:
        chart["placeholder"] = "Not enough data yet"
        chart["reason"] = ("No samples in this range." if not series
                           else "Only one sample in this range.")
        return chart

    if full:
        width, height, pad = CHART_W, CHART_H, CHART_PAD
    else:
        width, height, pad = SMALL_W, SMALL_H, SMALL_PAD
    geo = _chart_geometry(series, width, height, pad)
    chart["vram_points"] = geo["vram_points"]
    chart["util_points"] = geo["util_points"]
    if not full:
        chart["view_box"] = f"0 0 {width} {height}"
        return chart

    # Coverage: say how much of the requested range the stored file really has.
    host_times = [parse_ts(row.get("ts")) for row in rows or []
                  if isinstance(row, dict) and row.get("host") == host_id
                  and row.get("gpus")]
    host_times = [ts for ts in host_times if ts is not None]
    context = f"{host_id} · {len(series)} samples"
    if host_times:
        covered = (now - max(start, min(host_times))).total_seconds() / 3600
        if covered < hours - 0.1:
            context += (f" · history covers {covered:.1f} h "
                        f"of the last {int(hours)} h")
    chart["context"] = context

    marks_in = [mark for mark in marks
                if geo["first"] <= parse_ts(mark["ts"]) <= geo["last"]]
    annotations = []
    for position, mark in enumerate(marks_in[:MAX_ANNOTATION_LABELS]):
        mark_x = geo["x"](parse_ts(mark["ts"]))
        anchor = ("start" if mark_x < geo["left"] + 40
                  else "end" if mark_x > geo["right"] - 40
                  else "middle")
        annotations.append({
            "x": round(mark_x, 1), "label": mark["label"], "kind": mark["kind"],
            "anchor": anchor, "lane": position % 2,
            "y": geo["top"] + 4 + (position % 2) * 12,
        })
    max_mib = geo["max_mib"]
    mid = geo["top"] + (geo["bottom"] - geo["top"]) / 2
    chart.update({
        "plot": {"width": geo["width"], "height": geo["height"],
                 "left": geo["left"], "right": geo["right"],
                 "top": geo["top"], "bottom": geo["bottom"]},
        "left_axis": [
            {"y": geo["top"] + 4, "label": f"{gib(max_mib)} GiB"},
            {"y": mid + 4, "label": f"{gib(max_mib / 2)} GiB"},
            {"y": geo["bottom"], "label": "0 GiB"},
        ],
        "right_axis": [
            {"y": geo["top"] + 4, "label": "100%"},
            {"y": mid + 4, "label": "50%"},
            {"y": geo["bottom"], "label": "0%"},
        ],
        "x_labels": [
            {"x": geo["left"], "y": geo["height"] - 4,
             "label": f"{_clock(geo['first'])} UTC", "anchor": "start"},
            {"x": geo["right"], "y": geo["height"] - 4,
             "label": f"{_clock(geo['last'])} UTC", "anchor": "end"},
        ],
        "annotations": annotations,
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
        occupied = operators.is_occupied(card)
        gpus.append({
            "index": index,
            "title": gpu_title(card),
            "vram": vram,
            "util": util_text(card),
            "temp": temp_text(card),
            "badge": badge,
            # Selected is a choice, not a claim that the card is free.
            "free": None if badge is None else not occupied,
            "selected": is_selected,
            "spark": sparkline(recent),
            "aria_label": (f"GPU {index} is selected"
                           if is_selected else f"Select GPU {index}"),
            "select_label": "Selected" if is_selected else "Select",
            "confirm_label": f"Confirm occupied GPU {index}",
            "occupied_note": None,
        })
        if badge and badge["word"] == "BUSY" and vram:
            gpus[-1]["occupied_note"] = (
                f"GPU {index} on {host_id} is occupied "
                f"({vram['used_total_label']} in use). Select it anyway?")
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
    free = sum(1 for gpu in gpus if gpu["free"] is True)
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
        "summary": f"{_count(len(gpus), 'GPU')} · {free} free",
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
    """The selected GPU note, with its real consequence and confirm action."""
    for host in hosts or []:
        selected = host.get("selected")
        if not selected:
            continue
        sample = host.get("last_measurement") or host.get("latest") or {}
        card = next((card for card in sample.get("gpus") or []
                     if card.get("index") == selected.get("index")), None)
        occupied = operators.is_occupied(card) if card else False
        vram = vram_view(card) if card else None
        return {
            "selected": True,
            "host": host.get("id"),
            "index": selected.get("index"),
            "occupied": occupied,
            "tone": "warning" if occupied else "ok",
            "text": (f"GPU {selected.get('index')} on {host.get('id')} is "
                     "selected. Launch a job from Controls."),
            "note": (f"GPU {selected.get('index')} is occupied"
                     + (f" ({vram['used_total_label']} in use)" if vram else "")
                     + "." if occupied else None),
            "confirm_label": (f"Confirm occupied GPU {selected.get('index')}"
                              if occupied else None),
        }
    return {
        "selected": False,
        "host": None,
        "index": None,
        "occupied": False,
        "tone": "neutral",
        "text": "No GPU selected for the next launch.",
        "note": None,
        "confirm_label": None,
    }


def compute_view(hosts, rows, events, hours=1, now_ts=None):
    """The whole Compute page payload, built once on the server."""
    hours = int(hours)
    if hours not in RANGES:
        raise ValueError(f"hours must be one of {RANGES}")
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    start = now - timedelta(hours=hours)
    marks = run_annotations(events, start, now)
    host_cards = [host_card(host, rows, now) for host in hosts or []]

    gpu_total = sum(len(card["gpus"]) for card in host_cards)
    free_total = sum(1 for card in host_cards for gpu in card["gpus"]
                     if gpu["free"] is True)
    status = (f"{_count(len(host_cards), 'host')} · "
              f"{_count(gpu_total, 'GPU')}"
              + (f" · {free_total} free" if gpu_total else ""))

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

    selected_key = next(
        (f"{host.get('id')}:{host['selected'].get('index')}"
         for host in hosts or [] if host.get("selected")), None)
    keys = [f"{host_id}:{index}" for host_id, index in targets]
    full_key = selected_key if selected_key in keys else (keys[0] if keys else None)
    charts = [gpu_chart(host_id, index, rows, hours, now, marks,
                        full=f"{host_id}:{index}" == full_key,
                        host_count=len(host_cards))
              for host_id, index in targets]
    charts.sort(key=lambda chart: 0 if chart["full"] else 1)

    event_count = len(marks)
    event_note = (f"{event_count} job event" + ("" if event_count == 1 else "s")
                  if event_count else "no job events")
    return {
        "range": {
            "hours": hours,
            "label": range_label(hours),
            "options": [{"hours": option, "label": f"{option} h",
                         "active": option == hours} for option in RANGES],
        },
        "status": {"text": status},
        "hosts": host_cards,
        "selection": selection_view(hosts),
        "history": {
            "title": "History",
            "subtitle": f"{range_label(hours)} · {event_note}",
            "caption": HISTORY_CAPTION,
            "charts": charts,
            "empty_text": None if charts else (
                "No GPU history yet. Connect a host and sample it."),
        },
    }

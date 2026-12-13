"""Formatted view for the Logs page.

Split out of dashboard/results.py in slice S0: level words and tones,
plain time labels, sources, time-range options, the note about undated
console lines and the artifact history rows.
"""

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config, format as fmt
from dashboard.results_shared import (_age, _unique, formatted, number,
                                      prune)


# --- Logs --------------------------------------------------------------------

RANGE_OPTIONS = (
    ("all", "All time"),
    ("1h", "Last hour"),
    ("24h", "Last 24 hours"),
    ("7d", "Last 7 days"),
)

SEVERITY_WORDS = {
    "info": {"label": "Info", "tone": "info"},
    "warning": {"label": "Warning", "tone": "warning"},
    "error": {"label": "Error", "tone": "error"},
}

# One line per event. The design budget for the fully painted tail (200 events,
# design 9.3) is 9,000 chars of body text; a row's fixed parts (time, level,
# source, separators) are about 28 chars and the page around the rows about
# 860, which leaves roughly 2,550 for 200 messages - 12 chars each plus the
# ellipsis. The full message stays in ``detail``: it is the row's title, and
# Copy shown / Download shown carry it too.
MESSAGE_LIMIT = 12


def _local_clock(timestamp):
    """ISO timestamp -> ``"13:43:27"`` in this machine's local time zone.

    The artifacts store aware ISO strings; a naive one is read as UTC (the
    zone the pipeline writes). The operator reads the clock of the machine
    the console runs on, so every row uses the same zone.
    """
    parsed = fmt.parse_ts(timestamp)
    return None if parsed is None else parsed.astimezone().strftime("%H:%M:%S")


def _message_lines(detail):
    """The message split into lines; a multi-line message is a disclosure."""
    return str(detail or "").splitlines() or [""]


def _one_line(text, limit=MESSAGE_LIMIT):
    """The message clamped to one line; ``detail`` keeps the full text."""
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "…"


def log_row(row, now=None):
    """One log line, formatted; only the fields the row really has.

    ``short`` is the clamped one-line message (the full text stays in
    ``detail`` for the title and the copy). ``multiline`` marks a message with
    more than one line (a traceback, a JSON body): ``first_line`` is then its
    clamped summary and ``continuation_lines`` the count the page hides behind
    the disclosure. A single-line row carries neither of those.
    """
    severity = SEVERITY_WORDS.get(str(row.get("severity") or ""))
    timestamp = row.get("ts")
    clock = _local_clock(timestamp)
    detail = row.get("detail")
    lines = _message_lines(detail)
    multiline = len(lines) > 1
    view = {
        "level": severity["label"] if severity else None,
        "tone": severity["tone"] if severity else None,
        "clock": clock,
        "age": _age(timestamp, now) if clock else None,
        "source": row.get("source") or None,
        "crop": row.get("crop") or None,
        "arm": row.get("arm") or None,
        "verdict": row.get("verdict") or None,
        "detail": row.get("detail") or None,
        "short": (_one_line(detail) if detail and
                  len(str(detail)) > MESSAGE_LIMIT else None),
        "multiline": multiline,
        "first_line": _one_line(lines[0]) if multiline else None,
        "continuation_lines": len(lines) - 1 if multiline else None,
    }
    return prune(view)


def _history_view(history):
    out = []
    for item in history or []:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        relative = None
        if path:
            try:
                relative = Path(path).resolve().relative_to(config.REPO).as_posix()
            except (OSError, ValueError):
                relative = Path(path).name
        size = number(item.get("bytes"))
        out.append({
            "file": Path(path).name if path else None,
            "path": relative,
            "rows": fmt.fmt_count(item.get("rows")) if number(item.get("rows")) is not None else None,
            "size": fmt.fmt_bytes(size) if size is not None else None,
            # The hash is not a table column (design 4.6); it stays in the
            # payload for anyone reading the JSON.
            "sha": (str(item.get("sha256"))[:12] if item.get("sha256") else None),
            "last": item.get("last_ts") or None,
        })
    return out


HISTORY_COLUMNS = ["File", "Rows", "Size", "Last"]


@formatted
def logs_page(payload, range_value="all", now=None, refresh_error=None):
    """The Logs page view: rows, counts, filters, range state and sources."""
    now = now or datetime.now(timezone.utc).isoformat()
    raw_rows = [row for row in (payload or {}).get("logs") or []
                if isinstance(row, dict)]
    rows = [log_row(row, now) for row in raw_rows]
    counts = Counter(row["level"] for row in rows if row.get("level"))
    moments = [moment for moment in (fmt.parse_ts(row.get("ts"))
                                       for row in raw_rows) if moment]
    last_clock = (max(moments).astimezone().strftime("%H:%M:%S")
                  if moments else None)
    counts_view = {"events": len(rows),
                   "warnings": counts.get("Warning", 0),
                   "errors": counts.get("Error", 0),
                   "last": last_clock}
    counts_text = (f"{counts_view['events']} events · "
                   f"{counts_view['warnings']} warnings · "
                   f"{counts_view['errors']} errors")
    if last_clock:
        counts_text += f" · last {last_clock}"
    undated = int(number((payload or {}).get("undated")) or 0)
    range_labels = dict(RANGE_OPTIONS)
    range_value = range_value if range_value in range_labels else "all"
    sources = _unique(row.get("source") for row in raw_rows)
    notes = []
    plural = "s" if undated != 1 else ""
    if rows:
        files = f"{len(sources)} source file{'s' if len(sources) != 1 else ''}"
        notes.append(f"{files} · newest events first · older ones stay in the files")
    if undated and range_value != "all":
        notes.append(f"The time range hides {undated} console line{plural} "
                     "(they have no timestamp).")
    elif undated:
        notes.append(f"{undated} console line{plural} have no timestamp.")
    if refresh_error:
        notes.append("The last refresh failed; these rows may be stale.")
    return {
        "state": ("stale" if refresh_error and rows
                  else "data" if rows else "empty"),
        "rows": rows,
        "counts": counts_view,
        "counts_text": counts_text,
        # Kept for the shared view tests that still read the old line; the
        # page renders counts_text (design 4.6).
        "count_text": (f"{len(rows)} entries · "
                       f"{counts.get('Info', 0)} info · "
                       f"{counts.get('Warning', 0)} warning · "
                       f"{counts.get('Error', 0)} error"),
        "sources": sources,
        "range": {"value": range_value,
                  "label": range_labels[range_value],
                  "options": [{"value": key, "label": label,
                               "selected": key == range_value}
                              for key, label in RANGE_OPTIONS]},
        "search": {"label": "Search", "placeholder": "text, crop, arm, verdict"},
        "level_filter": {"label": "Level", "options": [
            {"value": "", "label": "All levels"},
            {"value": "Info", "label": "Info"},
            {"value": "Warning", "label": "Warning"},
            {"value": "Error", "label": "Error"},
        ]},
        "source_filter": {"label": "Source", "options": [
            {"value": "", "label": "All sources"}] +
            [{"value": name, "label": name} for name in
             _unique(row.get("source") for row in raw_rows)]},
        "notes": notes,
        "stale_note": "The last refresh failed - these rows may be out of date.",
        "error_view": {
            "title": "The logs could not load.",
            "why": "The dashboard server may still be starting.",
        },
        "pause_label": "Pause",
        "resume_label": "Resume",
        "live_label": "Live",
        "paused_label": "Paused",
        "copy_label": "Copy shown",
        "download_label": "Download shown",
        "history": {
            "title": "Log sources",
            "summary": f"Log sources ({len((payload or {}).get('history') or [])})",
            "rows": _history_view((payload or {}).get("history")),
            "columns": HISTORY_COLUMNS,
            "note": "Every row read comes from one of these files; nothing is invented.",
        },
        "empty": (None if rows else {
            "title": "No log entries yet",
            "what": "This page tails the finished run artifacts under reports.",
            "why": "No readable log file was found.",
            "actions": [{"label": "See the run history", "href": "/runs"}],
        }),
    }


@formatted
def sources_page(history, now=None):
    """The log-source table, fetched separately so the tail paints first."""
    rows = _history_view(history)
    return {
        "state": "data" if rows else "empty",
        "rows": rows,
        "columns": HISTORY_COLUMNS,
        "summary": f"Log sources ({len(rows)})",
        "note": "Every row read comes from one of these files; nothing is invented.",
        "empty": (None if rows else {
            "title": "No log sources",
            "what": "The files this page tails are listed here once they exist.",
            "why": "No readable log artifact was found.",
        }),
    }

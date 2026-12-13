"""Formatted view for the Export page.

Split out of dashboard/results.py in slice S0: source/format/filter
options, recent exports and the preview/written views (rows x columns,
exact size, destination, integrity hash).
"""

from datetime import datetime, timezone

from dashboard import exporters, format as fmt
from dashboard.results_shared import _age, formatted, number


# --- Export ------------------------------------------------------------------

SOURCE_META = {
    "classifier": ("Classifier results",
                   "One row per scored model with its metrics."),
    "annotation": ("Annotation progress", "The current progress snapshot."),
    "infer": ("Inference history", "One row per recorded inference."),
    "logs": ("Log entries", "The current log tail."),
    "run": ("One run", "The audit events of a run, from its report."),
}

FILTER_LABELS = {
    "classifier": {"label": "Baseline or candidate", "table": "Result table"},
    "annotation": {"stalled": "Stalled"},
    "infer": {"target": "Inference target", "status": "Outcome"},
    "logs": {"severity": "Severity"},
}

VALUE_LABELS = {
    "current baseline": "Current baseline",
    "candidate": "Candidate",
    "primary": "Primary table",
    "secondary": "Secondary table",
    "true": "Yes",
    "false": "No",
    "crop": "Crop",
    "full": "Full image",
    "ok": "Succeeded",
    "backend_error": "Backend error",
    "refused": "Refused",
    "info": "Info",
    "warning": "Warning",
    "error": "Error",
}

FORMAT_LABELS = {"json": "JSON", "csv": "CSV", "md": "Markdown"}


def export_sources():
    """The sources the Export page can offer (a run is exported from its report)."""
    return [{"value": source,
             "label": SOURCE_META.get(source, (source, ""))[0],
             "description": SOURCE_META.get(source, ("", ""))[1]}
            for source in exporters.SOURCES if source != "run"]


def export_filters():
    """Per-source filter fields and their labelled values (server allowlists)."""
    out = {}
    for source, fields in exporters.FILTERS.items():
        out[source] = [{
            "value": name,
            "label": FILTER_LABELS.get(source, {}).get(name, name),
            "values": [{"value": value,
                        "label": VALUE_LABELS.get(value, value)}
                       for value in values],
        } for name, values in fields.items()]
    return out


def export_defaults():
    """The first view: a fast, always-populated source with no filter."""
    return {"source": "logs", "format": "json", "filter_field": None,
            "filter_value": None}


def _outcome(event):
    status = event.get("status")
    result = event.get("result")
    if status == "ok":
        return {"word": "Wrote", "tone": "ok"}
    if status == "error" or result == "failed":
        return {"word": "Failed", "tone": "error"}
    if result == "refused":
        return {"word": "Refused", "tone": "warning"}
    return {"word": "Recorded", "tone": "neutral"}


def recent_exports(events, now=None, limit=5):
    """The last exports from the audit log, newest first, fully formatted."""
    now = now or datetime.now(timezone.utc).isoformat()
    rows = []
    for event in reversed(list(events or [])):
        if not isinstance(event, dict) or event.get("action") != "export":
            continue
        outcome = _outcome(event)
        source = str(event.get("source") or "")
        rows.append({
            "when": _age(event.get("ts"), now),
            "source": SOURCE_META.get(source, (source or "Export", ""))[0],
            "format": FORMAT_LABELS.get(str(event.get("format")), None),
            "rows": fmt.fmt_count(event.get("rows")) if number(event.get("rows")) is not None else None,
            "destination": event.get("destination") or None,
            "outcome": outcome["word"],
            "tone": outcome["tone"],
        })
        if len(rows) >= limit:
            break
    return rows


@formatted
def export_page(options=None, events=None, root=None, now=None):
    """The Export page's static skeleton: options, defaults, recent exports."""
    options = options or {}
    recent = recent_exports(events or [], now)
    return {
        "title": "Export settings",
        "preview_title": "Preview",
        "columns_title": "Columns",
        "sources": export_sources(),
        "formats": [{"value": name, "label": FORMAT_LABELS.get(name, name)}
                    for name in exporters.FORMATS],
        "filters": export_filters(),
        "defaults": export_defaults(),
        "destination_root": str(root if root is not None else exporters.EXPORT_ROOT),
        "recent": recent,
        "recent_title": "Recent exports",
        "recent_columns": ["When", "Source", "Format", "Rows", "Destination",
                           "Outcome"],
        "recent_empty": {
            "what": "Exports you write are listed here with their destination.",
            "why": "No export has been recorded in the audit log yet.",
        },
        "filter_label": "Filter (optional)",
        "filter_value_label": "Value",
        "no_filter_label": "No filter",
        "preview_label": "Preview export",
        "write_label": "Write export",
        "previewing_label": "Previewing...",
        "writing_label": "Writing...",
        "stale_note": "Settings changed - preview again before writing.",
        "error_view": {
            "title": "The export page could not load.",
            "why": "The dashboard server may still be starting.",
        },
        "notes": [
            "The file is written under the export folder with a name derived "
            "from the export settings.",
            "Nothing is written until you confirm the preview.",
        ],
    }


@formatted
def export_preview_view(preview, request=None):
    """The preview panel: rows, columns, size, destination, format, integrity."""
    if not isinstance(preview, dict) or preview.get("status") != "ok":
        return {
            "state": "error",
            "title": "The preview failed",
            "message": ((preview or {}).get("warning")
                        or (preview or {}).get("detail")
                        or "The server returned no preview."),
        }
    columns = [str(column) for column in preview.get("columns") or []]
    rows = preview.get("row_count")
    rows_text = fmt.fmt_count(rows) if number(rows) is not None else None
    size = preview.get("size_label") or None
    headline_parts = []
    if rows_text is not None:
        headline_parts.append(f"{rows_text} rows")
    if columns:
        headline_parts.append(f"{len(columns)} columns")
    if size:
        headline_parts.append(size)
    source = (request or {}).get("source")
    fmt_name = (request or {}).get("format")
    field = (request or {}).get("filter_field")
    value = (request or {}).get("filter_value")
    facts = []
    if fmt_name:
        facts.append({"key": "Format", "value": FORMAT_LABELS.get(fmt_name, str(fmt_name))})
    if source:
        facts.append({"key": "Source", "value": SOURCE_META.get(source, (source, ""))[0]})
    facts.append({"key": "Filter",
                  "value": (f"{FILTER_LABELS.get(source, {}).get(field, field)} = "
                            f"{VALUE_LABELS.get(value, value)}")
                  if field else "No filter"})
    if size:
        facts.append({"key": "File size", "value": size})
    return {
        "state": "ready" if rows else "empty",
        "headline": " · ".join(headline_parts) if headline_parts else None,
        "facts": facts,
        "destination": preview.get("destination") or None,
        "destination_label": "Will write to",
        "columns": {"count": len(columns), "label": f"{len(columns)} columns",
                    "items": columns},
        "hash": preview.get("sha256") or None,
        "hash_label": "Integrity (SHA-256)",
        "write_label": (f"Write {rows_text} rows" if rows_text is not None
                        else "Write export"),
        "empty_note": ("This source has no rows right now; writing produces an "
                       "empty file with the column headers only."
                       if not rows else None),
    }


@formatted
def export_written_view(result):
    """The panel after a confirmed write."""
    if not isinstance(result, dict) or result.get("status") != "ok":
        return {
            "state": "error",
            "title": "The export was not written",
            "message": ((result or {}).get("warning")
                        or (result or {}).get("detail")
                        or "The server returned no result."),
        }
    rows = fmt.fmt_count(result.get("row_count"))
    return {
        "state": "written",
        "headline": f"Wrote {rows} rows",
        "destination": result.get("destination") or None,
        "destination_label": "Written to",
    }

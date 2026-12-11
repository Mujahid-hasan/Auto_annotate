"""Pure experiment identity, time labels and stage narrative for the dashboard.

The experiment pages show EXPERIMENTS (an arm on a dataset split), not a flat
run log, and each experiment explains the stages it has been through. This
module owns that logic so the renderer stays thin (the
``dashboard/runs.py`` / ``experiment_api.py`` split):

* :func:`experiment_key` / :func:`group_runs` - the experiment identity and the
  grouped list. The identity is derived from real ``run.json`` fields
  (``arm`` + ``split``), never invented; a missing field becomes "unknown".
* :func:`time_label` - the local start time printed beside every run name
  (``started_at`` is stored in UTC; the owner reads the page on this host).
* :func:`build_stage_view` - the staged narrative: pipeline order, one plain
  sentence per stage, the settings actually recorded in the run artifacts, a
  small preview where data exists, and the definitions quoted from the docs.

Everything here is a pure function of its inputs (no file or network reads), so
every rule is unit-tested directly. Missing data is always a sentence
("not recorded"), never a blank or a placeholder value.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from dashboard.format import parse_ts

# The stage DAG in pipeline order (the plan's architecture line; the same
# order the run page has always drawn).
STAGE_ORDER = ("tile", "detect", "nms", "tighten", "verify", "find_all",
               "track", "fuse")

# One plain-language sentence per stage: what it does to a frame, in the
# owner's words (item 3: "tightening the box").
STAGE_INFO = {
    "tile": ("Tile",
             "Cuts the frame into overlapping tiles so the detector sees small "
             "objects at their real size."),
    "detect": ("Detect",
               "Runs the YOLO detector on every tile and maps each box back "
               "to frame coordinates."),
    "nms": ("NMS",
            "Merges duplicate detections of the same object coming from "
            "overlapping tiles (non-maximum suppression)."),
    "tighten": ("Tighten",
                "Refines a detector box onto the object itself with SAM3 - the "
                "box gets tighter."),
    "verify": ("Verify",
               "Asks the VLM the per-class feature questions for each box and "
               "computes a keep or drop verdict from the answers."),
    "find_all": ("Find all",
                 "Searches the whole frame with SAM3 for objects the detector "
                 "missed."),
    "track": ("Track",
              "Propagates boxes between frames so an object found once keeps "
              "its identity."),
    "fuse": ("Fuse",
             "Combines the surviving boxes from every stage into the run's "
             "final output."),
}

# What each stage turns into a verb for the run's one-line purpose.
STAGE_VERB = {
    "tile": "tiles the frame",
    "detect": "detects objects",
    "nms": "merges duplicate boxes",
    "tighten": "tightens each box",
    "verify": "verifies each box with the VLM",
    "find_all": "searches for missed objects",
    "track": "tracks objects between frames",
    "fuse": "fuses the result",
}

# Definitions the docs give, quoted with their source. Only stages whose
# contract is documented get one - nothing is paraphrased into existence.
STAGE_DEFINITIONS = {
    "tile": {
        "title": "What the contract defines",
        "source": "docs/experiments/run-sidecars.md",
        "text": "tiles.jsonl records image_size [width, height], tile_size "
                "(the tile edge actually used), overlap (0 <= overlap < 1) "
                "and windows (every tile as [x, y, w, h], row by row, "
                "top-left first). The last row/column window is clamped to "
                "the frame.",
    },
    "verify": {
        "title": "What the contract defines",
        "source": "docs/experiments/run-sidecars.md",
        "text": "verify_boxes.jsonl records one row per box the verify stage "
                "evaluated: class, box_xyxy, score, decision (kept | "
                "dropped), reason and a bounded reply (at most 200 "
                "characters; it is never assumed to be complete JSON).",
    },
}

# Which recorded service belongs to which stage (docs/experiments/services.md,
# the stage mapping at the end of the file).
STAGE_SERVICES = {
    "detect": ("yolo11l",),
    "tighten": ("sam3",),
    "find_all": ("sam3",),
    "verify": ("vlm",),
}

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# --- Time labels ------------------------------------------------------------

def time_label(started_at: object, tz=None) -> str:
    """A run's start time in the reader's local time, or an honest sentence.

    ``run.json.started_at`` is UTC. The owner reads the page on the dashboard
    host, so the label converts to that host's local time (``tz`` defaults to
    the system zone; tests pass a fixed one). Example at UTC+6:
    ``2026-12-11T12:08:37Z`` -> ``11 Dec 2026, 6:08 p.m.``.
    """
    moment = parse_ts(started_at)
    if moment is None:
        return "time not recorded"
    local = moment.astimezone(tz) if tz is not None else moment.astimezone()
    hour = local.hour % 12 or 12
    meridiem = "a.m." if local.hour < 12 else "p.m."
    return (f"{local.day} {_MONTHS[local.month - 1]} {local.year}, "
            f"{hour}:{local.minute:02d} {meridiem}")


def _moment_key(started_at: object) -> datetime:
    """Sort key for a timestamp; a missing one sorts last, never first."""
    return parse_ts(started_at) or datetime.min.replace(tzinfo=timezone.utc)


# --- Experiment identity and grouping ---------------------------------------

def _text(value: object) -> str:
    return value if isinstance(value, str) and value else ""


def experiment_key(arm: object, split: object) -> str:
    """A stable, URL-safe key for one experiment (arm + split)."""
    raw = f"{_text(arm) or 'unknown'} {_text(split) or 'unknown'}"
    slug = "".join(character if character.isalnum() else "-"
                  for character in raw.lower()).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "unknown"


def group_runs(runs: list[dict]) -> list[dict]:
    """Group run rows into experiments, newest experiment first.

    ``runs`` are the API's run rows (``run_id``, ``arm``, ``split``,
    ``started_at``, ``status``, ``stages`` ...). An experiment is one
    (arm, split); its runs keep the input order (the store's newest first).
    The group holding the newest run is marked ``current`` - the only
    "current" the recorded data can prove.
    """
    groups: dict[str, dict] = {}
    for row in runs:
        arm = _text(row.get("arm"))
        split = _text(row.get("split"))
        key = experiment_key(arm, split)
        group = groups.get(key)
        if group is None:
            group = {
                "key": key,
                "arm": arm or "unknown",
                "split": split or "unknown",
                "label": f"{arm or 'Unknown arm'} · {split or 'unknown split'}",
                "runs": [],
                "stages": [],
                "current": False,
            }
            groups[key] = group
        group["runs"].append(row)
        for name in row.get("stages") or []:
            if name not in group["stages"]:
                group["stages"].append(name)
    ordered = sorted(groups.values(),
                     key=lambda group: _moment_key(
                         group["runs"][0].get("started_at")),
                     reverse=True)
    for index, group in enumerate(ordered):
        newest = group["runs"][0]
        group["current"] = index == 0
        group["run_count"] = len(group["runs"])
        group["latest_started_at"] = newest.get("started_at")
        group["latest_time"] = time_label(newest.get("started_at"))
        group["latest_status"] = newest.get("status") or ""
        group["stages"] = ordered_stages(group["stages"])
        group["stage_summary"] = stage_chain(group["stages"])
    return ordered


def ordered_stages(names) -> list[str]:
    """Stage names in pipeline order; unknown names keep their order, last."""
    seen = list(dict.fromkeys(name for name in names if isinstance(name, str)))
    known = [name for name in STAGE_ORDER if name in seen]
    return known + [name for name in seen if name not in STAGE_ORDER]


def stage_chain(names) -> str:
    """``["detect", "verify"]`` -> ``"detect → verify"`` (empty for none)."""
    return " → ".join(ordered_stages(names))


def stage_title(name: str) -> str:
    return STAGE_INFO.get(name, (name.replace("_", " ").capitalize(), ""))[0]


def purpose_line(names) -> str:
    """One sentence describing what an experiment does, from its stages."""
    verbs = [STAGE_VERB[name] for name in ordered_stages(names)
             if name in STAGE_VERB]
    if not verbs:
        return "No stage was recorded for this run, so what it did is not recorded."
    if len(verbs) == 1:
        joined = verbs[0]
    else:
        joined = ", ".join(verbs[:-1]) + " and " + verbs[-1]
    return f"This experiment {joined}."


# --- Stage settings ---------------------------------------------------------

def _time_text(seconds: float | None) -> str:
    """A duration short enough to read: ms, seconds, minutes or hours."""
    if seconds is None or not math.isfinite(seconds) or seconds < 0:
        return ""
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    if seconds < 3600:
        return f"{seconds / 60:.1f} min"
    return f"{seconds / 3600:.1f} h"


def _ms(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number >= 0 else None


def _count(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        return ""
    return str(value)


def summarize_tiles(rows) -> dict | None:
    """Distinct tile sizes/overlaps plus frame and window counts, or None."""
    rows = [row for row in (rows or []) if isinstance(row, dict)
            and isinstance(row.get("windows"), list)]
    if not rows:
        return None
    sizes = sorted({row["tile_size"] for row in rows
                    if isinstance(row.get("tile_size"), int)})
    overlaps = sorted({float(row["overlap"]) for row in rows
                       if isinstance(row.get("overlap"), (int, float))})
    return {
        "tile_sizes": sizes,
        "overlaps": overlaps,
        "frames": len({row.get("frame") for row in rows}),
        "windows": sum(len(row["windows"]) for row in rows),
    }


def _pct_text(fraction: float) -> str:
    text = f"{fraction * 100:.1f}"
    return text[:-2] + "%" if text.endswith(".0") else text + "%"


def summarize_verify(rows) -> dict | None:
    """Boxes kept/dropped and the reason histogram, or None when no rows."""
    rows = [row for row in (rows or []) if isinstance(row, dict)]
    if not rows:
        return None
    kept = sum(1 for row in rows if row.get("decision") == "kept")
    reasons: dict[str, int] = {}
    for row in rows:
        reason = row.get("reason")
        if isinstance(reason, str) and reason:
            reasons[reason] = reasons.get(reason, 0) + 1
    return {
        "boxes": len(rows),
        "kept": kept,
        "dropped": len(rows) - kept,
        "reasons": sorted(reasons.items(), key=lambda item: (-item[1], item[0])),
    }


def _class_list(entry: dict) -> list[str]:
    """The checker's per-class definition lines, from its own fields."""
    lines = []
    if entry.get("feature_question"):
        lines.append("Question: " + " ".join(entry["feature_question"].split()))
    if entry.get("rule_text"):
        lines.append("Verdict rule: " + entry["rule_text"])
    if entry.get("labels"):
        lines.append("Label menu: " + ", ".join(entry["labels"]))
    return lines


def build_stage_view(*, stage_ms=None, frames=None, last_stages=None,
                     tiles=None, verify=None, services=None,
                     definitions=None) -> dict:
    """The staged narrative for one run: every stage, described and grounded.

    All inputs are already-recorded values (the API passes the summary's
    ``stage_ms``, the last prediction's display rows, normalized sidecar rows,
    ``run.json.services`` and the checker definition entries). A stage with no
    record is stated as not recorded - never rendered blank.
    """
    stage_ms = stage_ms if isinstance(stage_ms, dict) else {}
    last_by_stage = {}
    for row in last_stages or []:
        if isinstance(row, dict) and isinstance(row.get("stage"), str):
            last_by_stage[row["stage"]] = row
    tile_meta = summarize_tiles(tiles)
    verify_meta = summarize_verify(verify)
    services = services if isinstance(services, dict) else {}
    definitions = definitions if isinstance(definitions, list) else []
    checker_classes = [entry for entry in definitions if isinstance(entry, dict)]

    stages = []
    missing = []
    for name in STAGE_ORDER:
        title, what = STAGE_INFO[name]
        milliseconds = _ms(stage_ms.get(name))
        last = last_by_stage.get(name)
        meta = tile_meta if name == "tile" else (
            verify_meta if name == "verify" else None)
        recorded = (milliseconds is not None or last is not None
                    or meta is not None)
        settings: list[str] = []
        if milliseconds is not None:
            settings.append("Time: " + _time_text(milliseconds / 1000))
            frame_count = _ms(frames)
            if frame_count:
                settings.append("Per frame: "
                                + _time_text(milliseconds / 1000 / frame_count))
        if last is not None:
            parts = []
            if last.get("in"):
                parts.append(f"{last['in']} in → {last['out']} out")
            elif last.get("out"):
                parts.append(f"{last['out']} out")
            if last.get("detail") and last["detail"] != "—":
                parts.append(str(last["detail"]))
            if last.get("ms") and last["ms"] != "—":
                parts.append(str(last["ms"]))
            if parts:
                settings.append("Last frame: " + " · ".join(parts))
        if name == "tile" and tile_meta is not None:
            if tile_meta["tile_sizes"]:
                settings.append("Tile " + ", ".join(
                    f"{size} px" for size in tile_meta["tile_sizes"]))
            if tile_meta["overlaps"]:
                settings.append("Overlap " + ", ".join(
                    _pct_text(value) for value in tile_meta["overlaps"]))
            settings.append(f"{tile_meta['frames']} frame"
                            f"{'' if tile_meta['frames'] == 1 else 's'} tiled · "
                            f"{tile_meta['windows']} window"
                            f"{'' if tile_meta['windows'] == 1 else 's'}")
        if name == "verify" and verify_meta is not None:
            settings.append(f"{verify_meta['boxes']} box"
                            f"{'' if verify_meta['boxes'] == 1 else 'es'} · "
                            f"{verify_meta['kept']} kept · "
                            f"{verify_meta['dropped']} dropped")
            if verify_meta["reasons"]:
                settings.append("Reasons: " + " · ".join(
                    f"{reason} {count}"
                    for reason, count in verify_meta["reasons"]))
        for service in STAGE_SERVICES.get(name, ()):
            endpoint = services.get(service)
            if isinstance(endpoint, str) and endpoint:
                settings.append(f"Service {service}: {endpoint}")

        preview = {"kind": "none", "items": []}
        if name == "tile" and tile_meta is not None:
            first = next((row for row in tiles or []
                          if isinstance(row, dict) and row.get("windows")), None)
            if first is not None:
                preview = {"kind": "tiles",
                           "image_size": list(first["image_size"]),
                           "windows": [list(window) for window in first["windows"]],
                           "windows_total": len(first["windows"])}
        elif name == "verify" and verify_meta is not None:
            preview = {"kind": "counts", "items": [
                {"label": "kept", "value": str(verify_meta["kept"])},
                {"label": "dropped", "value": str(verify_meta["dropped"])},
            ]}
        elif milliseconds is not None:
            preview = {"kind": "counts", "items": [
                {"label": "time", "value": _time_text(milliseconds / 1000)}]}

        definition = None
        documented = STAGE_DEFINITIONS.get(name)
        if documented is not None:
            definition = dict(documented)
        if name == "verify" and checker_classes:
            definition = definition or {"title": "Checker questions",
                                        "source": "configs/discriminators_*.yaml",
                                        "text": ""}
            definition = dict(definition)
            definition["classes"] = [
                {"class": entry.get("class", ""),
                 "label": entry.get("label", ""),
                 "file": entry.get("file", ""),
                 "lines": _class_list(entry),
                 "sharpened": entry.get("sharpened", ""),
                 "note": entry.get("note", "")}
                for entry in checker_classes]

        row = {"name": name, "title": title, "what": what,
               "state": "recorded" if recorded else "not recorded",
               "settings": settings,
               "preview": preview,
               "definition": definition}
        if recorded:
            stages.append(row)
        else:
            missing.append({"name": name, "title": title})

    return {
        "stages": stages,
        "missing": missing,
        "missing_text": ("Not recorded in this run: " + ", ".join(
            row["title"] for row in missing) + ".") if missing else "",
        "purpose": purpose_line([row["name"] for row in stages]),
    }

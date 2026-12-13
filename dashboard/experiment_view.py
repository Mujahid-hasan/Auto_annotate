"""Pure experiment identity, time labels and stage narrative for the dashboard.

The experiment pages show a TREE - an experiment contains arms, an arm contains
versions (one per run), and a version opens the run page - and each run
explains the stages it has been through. This module owns that logic so the
renderer stays thin (the ``dashboard/runs.py`` / ``experiment_api.py`` split):

* :func:`build_experiment_tree` - the list page's tree. The explicit registry
  record is the identity when it exists; without one, the legacy
  :func:`group_runs` grouping (an arm on a dataset split) is kept, so the page
  works before and after the identity registry lands.
* :func:`time_label` / :func:`date_label` - the local labels printed beside a
  run and an experiment (``started_at`` is stored in UTC; the owner reads the
  page on this host).
* :func:`build_stage_view` - the staged narrative: pipeline order, one plain
  sentence per stage, the settings actually recorded in the run artifacts, a
  small preview where data exists, and the definitions quoted from the docs.

Everything here is a pure function of its inputs (no file or network reads), so
every rule is unit-tested directly. Missing data is always a sentence
("not recorded"), never a blank or a placeholder value.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

from dashboard.format import parse_ts

# The stage DAG in pipeline order (the plan's architecture line; the same
# order the run page has always drawn). ``merge`` was added after the plan by
# the containment-merge stage; it sits with the other dedupe/refine stages.
STAGE_ORDER = ("tile", "detect", "nms", "tighten", "verify", "find_all",
               "merge", "track", "fuse")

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
    "merge": ("Merge",
              "Removes duplicate boxes that sit inside a larger box of the same "
              "object (containment merge); the larger box wins."),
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
    "merge": "merges duplicate boxes",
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


def date_label(value: object, tz=None) -> str:
    """A date as the page prints it (``12 Dec 2026``), or an honest sentence.

    ``YYYY-MM-DD`` (the registry record's local date) is read literally; any
    other timestamp is converted to the reader's local date first, the same
    conversion :func:`time_label` uses.
    """
    text = _text(value)
    if not text:
        return "date not recorded"
    day = None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            day = datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            day = None
    if day is None:
        moment = parse_ts(value)
        if moment is not None:
            day = (moment.astimezone(tz) if tz is not None
                   else moment.astimezone())
    if day is None:
        return "date not recorded"
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _local_date(started_at: object, tz=None) -> str:
    """The reader's local date of a timestamp (``YYYY-MM-DD``, or "")."""
    moment = parse_ts(started_at)
    if moment is None:
        return ""
    local = moment.astimezone(tz) if tz is not None else moment.astimezone()
    return f"{local.year:04d}-{local.month:02d}-{local.day:02d}"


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


# --- The experiment tree ----------------------------------------------------
# The list page shows a tree: an experiment contains arms, an arm contains
# versions (one run each, oldest first), a version opens the run page. The
# registry record (one JSON file per experiment, written by the launcher) is
# the identity when it exists; without it the legacy arm·split grouping above
# is the fallback, so the page works before and after the registry lands.

def _field(record: object, name: str, default=None):
    """One record field from either a mapping or a record object."""
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def _record_entry(record: object) -> dict:
    """One registry record normalized; a record without an id is dropped."""
    legacy = _field(record, "legacy_runs")
    experiment_id = _text(_field(record, "experiment_id"))
    return {
        "experiment_id": experiment_id,
        "label": _text(_field(record, "label")) or experiment_id,
        "date": _text(_field(record, "date")),
        "split": _text(_field(record, "split")),
        "legacy_runs": [run_id for run_id in legacy or []
                        if isinstance(run_id, str) and run_id]
        if isinstance(legacy, (list, tuple)) else [],
    }


def _arm_key(arm: str) -> tuple:
    """Natural arm order: A2 before A10, unknown names after the numbered."""
    parts = re.split(r"(\d+)", arm or "")
    return tuple((0, int(part), "") if part.isdigit() else (1, 0, part.upper())
                 for part in parts if part)


def _version_key(row: dict) -> tuple:
    """Oldest first; a run without a timestamp sorts last, never first."""
    moment = parse_ts(row.get("started_at"))
    return (moment is None,
            moment or datetime.min.replace(tzinfo=timezone.utc),
            _text(row.get("run_id")))


def _split_text(runs: list[dict]) -> str:
    """The distinct splits of a run set: ``pilot`` or ``pilot + sealed``."""
    names: list[str] = []
    for row in runs:
        split = _text(row.get("split"))
        if split and split not in names:
            names.append(split)
    return " + ".join(names)


def _arm_entry(arm: str, runs: list[dict]) -> dict:
    """One arm of an experiment: its runs as versions, oldest first.

    ``version`` is the chronological index and ``label`` the display name:
    ``A4 v2`` only when the arm ran more than once, else plain ``A4`` - the
    sub-tabs appear only when there is something to switch between.
    """
    ordered = sorted(runs, key=_version_key)
    show_versions = len(ordered) > 1
    versions = []
    for index, row in enumerate(ordered):
        display = (row.get("display")
                   if isinstance(row.get("display"), dict) else {})
        version = index + 1
        versions.append({
            "run_id": _text(row.get("run_id")),
            "version": version,
            "label": f"{arm} v{version}" if show_versions else arm,
            "status": _text(row.get("status")),
            "started_label": (_text(display.get("started_at"))
                              or time_label(row.get("started_at"))),
            "frames": _text(display.get("frames")),
            "wall": _text(display.get("elapsed")),
            "exit_code": _text(display.get("exit_code")),
            "scored": bool(row.get("scored")),
        })
    return {"arm": arm, "run_count": len(ordered),
            "show_versions": show_versions, "versions": versions}


def _experiment_entry(*, experiment_id: str, label: str, date: str,
                      split: str, record_missing: bool,
                      runs: list[dict]) -> dict:
    """One experiment with its arms, every printed value preformatted."""
    arms: dict[str, list[dict]] = {}
    for row in runs:
        arms.setdefault(_text(row.get("arm")) or "unknown", []).append(row)
    arm_entries = [_arm_entry(arm, rows) for arm, rows
                   in sorted(arms.items(), key=lambda item: _arm_key(item[0]))]
    latest = max(runs, key=_version_key) if runs else None
    final_date = date or _local_date((latest or {}).get("started_at"))
    return {
        "experiment_id": experiment_id,
        "label": label or experiment_id,
        "date": final_date,
        "date_label": date_label(final_date),
        "split": split or _split_text(runs),
        "arm_count": len(arm_entries),
        "run_count": len(runs),
        "latest_status": _text((latest or {}).get("status")),
        "latest_time": (time_label((latest or {}).get("started_at"))
                        if latest else ""),
        "record_missing": bool(record_missing),
        "arms": arm_entries,
    }


def _legacy_tree(rows: list[dict]) -> dict:
    """The pre-registry fallback: one experiment per arm·split group."""
    experiments = []
    for group in group_runs(rows):
        newest = group["runs"][0]
        experiments.append(_experiment_entry(
            experiment_id=group["key"], label=group["label"],
            date=_local_date(newest.get("started_at")), split=group["split"],
            record_missing=False, runs=group["runs"]))
    return {"experiments": experiments,
            "unassigned": {"run_count": 0, "runs": []}}


def build_experiment_tree(records, runs) -> dict:
    """The list page's tree: experiments -> arms -> versions, plus unassigned.

    ``records`` are the registry's explicit experiment records (mappings or
    objects with ``experiment_id``, ``label``, ``date``, ``split`` and
    ``legacy_runs``); ``runs`` are the API's run rows. A run joins an
    experiment by its own ``experiment_id`` (schema-2 ``run.json``) or by a
    record's ``legacy_runs`` list. A run naming an experiment with no record is
    grouped under that id with ``record_missing`` - never merged elsewhere -
    and a run with no id at all lands in ``unassigned``. With no records the
    legacy arm·split grouping is returned instead.
    """
    rows = [row for row in runs or [] if isinstance(row, dict)]
    entries = [entry for entry in
               (_record_entry(record) for record in records or [])
               if entry["experiment_id"]]
    if not entries:
        return _legacy_tree(rows)

    by_id = {entry["experiment_id"]: entry for entry in entries}
    legacy_index: dict[str, str] = {}
    # A run named by two records keeps the lexicographically first record.
    for entry in sorted(entries, key=lambda item: item["experiment_id"]):
        for run_id in entry["legacy_runs"]:
            legacy_index.setdefault(run_id, entry["experiment_id"])

    grouped: dict[str, list[dict]] = {
        experiment_id: [] for experiment_id in by_id}
    record_missing: dict[str, list[dict]] = {}
    unassigned: list[dict] = []
    for row in rows:
        run_id = _text(row.get("run_id"))
        experiment_id = _text(row.get("experiment_id")) or legacy_index.get(
            run_id, "")
        if not experiment_id:
            unassigned.append(row)
        elif experiment_id in grouped:
            grouped[experiment_id].append(row)
        else:
            record_missing.setdefault(experiment_id, []).append(row)

    experiments = [
        _experiment_entry(experiment_id=entry["experiment_id"],
                          label=entry["label"], date=entry["date"],
                          split=entry["split"], record_missing=False,
                          runs=grouped[entry["experiment_id"]])
        for entry in entries]
    experiments.extend(
        _experiment_entry(experiment_id=experiment_id, label=experiment_id,
                          date="", split="", record_missing=True, runs=rows_)
        for experiment_id, rows_ in record_missing.items())
    # Date descending, then id ascending (two stable sorts keep it explicit).
    experiments.sort(key=lambda entry: entry["experiment_id"])
    experiments.sort(key=lambda entry: entry["date"], reverse=True)
    return {"experiments": experiments,
            "unassigned": {"run_count": len(unassigned), "runs": unassigned}}


def experiment_block(run_id: str, tree: dict) -> dict | None:
    """Where one run sits in the tree, for the run page's breadcrumb.

    Returns the arm and version of the run with its neighbours inside that
    arm (``prev_run_id`` / ``next_run_id``), or None when the run is not in
    the tree (unassigned).
    """
    for experiment in (tree or {}).get("experiments") or []:
        for arm in experiment.get("arms") or []:
            versions = arm.get("versions") or []
            ids = [version.get("run_id") for version in versions]
            if run_id not in ids:
                continue
            index = ids.index(run_id)
            version = versions[index]
            return {
                "experiment_id": experiment.get("experiment_id"),
                "label": experiment.get("label"),
                "date_label": experiment.get("date_label"),
                "arm": arm.get("arm"),
                "version": version.get("version"),
                "version_label": version.get("label"),
                "show_versions": bool(arm.get("show_versions")),
                "run_count": arm.get("run_count"),
                "prev_run_id": ids[index - 1] if index > 0 else None,
                "next_run_id": (ids[index + 1]
                                if index + 1 < len(ids) else None),
            }
    return None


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


# --- Frame gallery ----------------------------------------------------------
# A run's result images are its frames: the run store writes no image artifact
# of its own, and the preview endpoint serves one bounded thumbnail per frame.
# The gallery is therefore a model of the manifest, ordered and labelled here
# so the page only creates buttons and images.

def build_frame_gallery(frames, *, selected=None, servable=None) -> dict:
    """Every frame of a run as one gallery item, in manifest order.

    ``servable`` maps a frame to whether its image resolves (frame index entry
    and file on disk); an unknown frame is assumed servable and the API always
    passes the complete map. The selected frame is the requested one when it is
    in the manifest, else the first frame. No frames is a sentence, not an
    empty grid.
    """
    names = [name for name in frames or [] if isinstance(name, str) and name]
    servable = servable if isinstance(servable, dict) else {}
    items = [{
        "frame": name,
        "index": index + 1,
        "label": f"Frame {index + 1}",
        "servable": bool(servable.get(name, True)),
        "selected": name == selected,
    } for index, name in enumerate(names)]
    if items and not any(item["selected"] for item in items):
        items[0]["selected"] = True
    missing = sum(1 for item in items if not item["servable"])
    note = ""
    if not items:
        note = "This run records no frames, so there are no result images to show."
    elif missing:
        note = (f"{missing} of {len(items)} frames have no servable image; "
                "their tile says so.")
    return {
        "count": len(items),
        "items": items,
        "note": note,
        "selected": next((item["frame"] for item in items if item["selected"]), ""),
    }


# --- Stage strip ------------------------------------------------------------
# One entry per stage, in pipeline order, with its one-line purpose and the
# output it actually recorded for the selected frame. A stage with no record is
# still listed (its absence is a fact); nothing is inferred from a later stage.

def _counts_line(row: dict) -> str:
    """The last frame's counts of one stage, as the strip prints them."""
    parts = []
    if row.get("in") and row["in"] != "—":
        parts.append(f"{row['in']} in → {row.get('out') or '0'} out")
    elif row.get("out") and row["out"] != "—":
        parts.append(f"{row['out']} out")
    if row.get("detail") and row["detail"] != "—":
        parts.append(str(row["detail"]))
    if row.get("ms") and row["ms"] != "—":
        parts.append(str(row["ms"]))
    return " · ".join(parts)


def _plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def _class_label(name: str) -> str:
    return str(name).replace("_", " ").capitalize()


def build_stage_tabs(*, stage_ms=None, last_stages=None, frame="",
                     tile_row=None, verify_rows=None,
                     predictions=None) -> dict:
    """The stage strip above the frame viewer: purpose, state and real output.

    ``last_stages`` are the formatted per-stage rows of the run's last
    prediction (``{"stage", "in", "out", "detail", "ms"}``), ``stage_ms`` the
    summary's per-stage totals, ``tile_row`` the normalized tiles.jsonl row for
    this frame, ``verify_rows`` its verify rows and ``predictions`` its final
    boxes. Every line is built from those values only; a stage that recorded
    nothing says so.
    """
    stage_ms = stage_ms if isinstance(stage_ms, dict) else {}
    rows = [row for row in last_stages or []
            if isinstance(row, dict) and isinstance(row.get("stage"), str)]
    last_by_stage = {row["stage"]: row for row in rows}
    # Every documented stage is listed, then any stage the run recorded that
    # the docs do not know yet: the strip is the pipeline, not only the hits.
    names = ordered_stages(list(STAGE_ORDER) + list(last_by_stage)
                           + list(stage_ms))
    tile_row = tile_row if isinstance(tile_row, dict) else None
    verify_rows = [row for row in verify_rows or [] if isinstance(row, dict)]
    predictions = predictions if isinstance(predictions, list) else None

    stages = []
    for name in names:
        title, what = STAGE_INFO.get(
            name, (name.replace("_", " ").capitalize(), ""))
        row = last_by_stage.get(name)
        milliseconds = _ms(stage_ms.get(name))
        lines: list[str] = []
        if milliseconds is not None:
            lines.append("Time in this run: " + _time_text(milliseconds / 1000))
        if row is not None:
            counts = _counts_line(row)
            if counts:
                lines.append("Last frame: " + counts)
        recorded = milliseconds is not None or row is not None
        layers: list[str] = []
        tab = ""
        if name == "tile":
            if tile_row is not None:
                recorded = True
                windows = tile_row.get("windows") or []
                size = tile_row.get("image_size") or []
                facts = []
                if isinstance(size, list) and len(size) == 2:
                    facts.append(f"{size[0]}×{size[1]} frame")
                if isinstance(tile_row.get("tile_size"), int):
                    facts.append(f"{tile_row['tile_size']} px tile")
                overlap = tile_row.get("overlap")
                if isinstance(overlap, (int, float)) and not isinstance(overlap, bool):
                    facts.append(_pct_text(float(overlap)) + " overlap")
                lines.append(
                    f"{len(windows)} {_plural(len(windows), 'window', 'windows')} "
                    "on this frame"
                    + (" · " + " · ".join(facts) if facts else ""))
                if windows:
                    layers = ["tiling"]
            elif recorded:
                lines.append("No tiling row was recorded for this frame.")
        elif name == "verify":
            if verify_rows:
                recorded = True
                kept = sum(1 for entry in verify_rows
                           if entry.get("decision") == "kept")
                dropped = sum(1 for entry in verify_rows
                              if entry.get("decision") == "dropped")
                lines.append(
                    f"{len(verify_rows)} "
                    f"{_plural(len(verify_rows), 'box', 'boxes')} on this frame · "
                    f"{kept} kept · {dropped} dropped")
                layers = ["kept", "dropped"]
                tab = "result"
            elif recorded:
                lines.append("No verify boxes were recorded for this frame.")
        elif name == "fuse" and predictions is not None:
            recorded = True
            lines.append(f"{len(predictions)} final "
                         f"{_plural(len(predictions), 'box', 'boxes')} on this frame")
            layers = ["result"]
            tab = "result"

        if not recorded:
            note = "No output was recorded for this stage in this run."
        elif layers:
            note = ("The recorded boxes are drawn on the image; the tab switches "
                    "to the result view." if tab else
                    "The recorded windows are drawn as a thin grey layer.")
        else:
            note = ("This stage records counts, not boxes, so there is no "
                    "per-stage image; the numbers above are its output.")
        stages.append({
            "name": name,
            "title": title,
            "what": what or "This stage is not described in the pipeline docs.",
            "state": "recorded" if recorded else "not recorded",
            "state_label": "Recorded" if recorded else "Not recorded",
            "lines": lines,
            "note": note,
            "layers": layers,
            "tab": tab,
        })

    recorded_names = [row["name"] for row in stages
                      if row["state"] == "recorded"]
    return {
        "frame": frame if isinstance(frame, str) else "",
        "stages": stages,
        "default": recorded_names[0] if recorded_names else (
            stages[0]["name"] if stages else ""),
        "order_text": stage_chain(names),
    }


# --- Scored result ----------------------------------------------------------
# The experiment narrative leads with what the newest run actually scored, so
# a template description is never mistaken for a result.

def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _fraction(value: object) -> float | None:
    number = _number(value)
    return number if number is not None and 0 <= number <= 1 else None


def scored_result(results) -> dict:
    """The scored numbers of one run's results.json, or an honest sentence.

    Only the fields the scorer actually writes are read; every value is
    formatted here so the page prints strings unchanged.
    """
    if not isinstance(results, dict):
        return {"recorded": False, "lines": [],
                "note": "This run has not been scored yet: no results.json was recorded."}
    lines: list[str] = []
    micro = results.get("micro") if isinstance(results.get("micro"), dict) else {}
    f1 = _fraction(micro.get("f1"))
    if f1 is not None:
        line = "Micro-F1 " + _pct_text(f1)
        precision = _fraction(micro.get("precision"))
        recall = _fraction(micro.get("recall"))
        if precision is not None and recall is not None:
            line += (f" (precision {_pct_text(precision)}, "
                     f"recall {_pct_text(recall)})")
        lines.append(line)
    mean_iou = _fraction(results.get("mean_iou"))
    if mean_iou is not None:
        lines.append("Mean IoU " + _pct_text(mean_iou))
    tightness = results.get("tightness") if isinstance(
        results.get("tightness"), dict) else {}
    median = _number(tightness.get("median"))
    in_range = _fraction(tightness.get("in_range_share"))
    if median is not None or in_range is not None:
        parts = []
        if median is not None:
            parts.append(f"median {median:.2f}")
        if in_range is not None:
            parts.append("in range " + _pct_text(in_range))
        lines.append("Tightness: " + ", ".join(parts))
    per_class = results.get("per_class") if isinstance(
        results.get("per_class"), dict) else {}
    for name, metrics in sorted(per_class.items()):
        if not isinstance(metrics, dict):
            continue
        bits = []
        for key in ("precision", "recall", "f1"):
            value = _fraction(metrics.get(key))
            if value is not None:
                bits.append(f"{key} {_pct_text(value)}")
        if bits:
            lines.append(_class_label(name) + ": " + ", ".join(bits))
    if not lines:
        return {"recorded": False, "lines": [],
                "note": "results.json records no scored numbers."}
    return {"recorded": True, "lines": lines, "note": ""}

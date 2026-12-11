"""Read-only views of the optional run sidecars for the experiment page.

Two OPTIONAL artifacts sit beside a run's required streams (the contract is
``docs/experiments/run-sidecars.md``, the writer is
``scripts/annotation/experiment/record.py``)::

    tiles.jsonl         one row per frame the detect stage tiled
    verify_boxes.jsonl  one row per box the verify stage evaluated

They are provenance, not results: ``predictions.jsonl`` keeps only the boxes
that survived the DAG, so the dropped ones exist nowhere else. This module
turns the raw JSONL into the one formatted view the P2 page renders (the
``dashboard/runs.py`` / ``experiment_api.py`` split): tolerant parsing,
row validation, duplicate accounting, class/reason filtering, and box/window
geometry mapped into the served image's coordinate space. The renderer only
creates SVG rectangles and prints the strings built here.

Reader rules, all from the contract and all unit-tested:

* A missing file is **not recorded**, never an empty stage. An existing file
  with no valid row is recorded-but-empty and says so.
* A torn final line (a hard crash mid-append) is ignored silently; any other
  unparseable line is skipped and counted with its line number.
* A row that fails validation is skipped and counted, never fatal.
* An exact duplicate row is ignored and counted (drawing it twice would be a
  lie about how many boxes the stage evaluated).
* ``reply`` is bounded to ``REPLY_MAX_CHARS``; a longer one is truncated for
  display and the truncation is stated - it was never guaranteed to be
  complete JSON.
* An unknown class or reason is kept (real recorded data) but flagged; an
  unknown decision cannot be styled and is skipped.
* Geometry is never invented: the canvas is the served image's real pixel
  size when readable, else the tiling row's recorded ``image_size``, else
  unknown (the rows are listed, not drawn).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

# Mirrors scripts/annotation/experiment/record.py. The dashboard cannot import
# scripts/, so these stay in sync with the contract by hand (as experiment_api
# restates RUN_ID_PATTERN and the gold filter).
VERIFY_SIDECAR = "verify_boxes.jsonl"
TILES_SIDECAR = "tiles.jsonl"
VERIFY_DECISIONS = ("kept", "dropped")
VERIFY_REASONS = (
    "score_gate", "clear_negative", "ambiguous", "verify_error", "no_spec",
    "yes")
REPLY_MAX_CHARS = 200


# --- Small tolerant readers -------------------------------------------------

def _finite(value: object) -> float | None:
    """A real finite number (never a bool), or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _integer(value: object, minimum: int | None = None) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if minimum is not None and value < minimum:
        return None
    return value


@dataclass(frozen=True)
class JsonlRead:
    """What one sidecar file yielded: valid rows plus an honest account."""

    name: str
    exists: bool
    rows: tuple[dict, ...] = ()
    skipped: int = 0
    duplicates: int = 0
    first_problem: str | None = None


def _read_sidecar(path: Path, validate) -> JsonlRead:
    """Parse, validate and dedupe one optional JSONL sidecar.

    ``validate`` maps one raw row to ``(normalized, problem)``: a problem
    string means the row is skipped and counted.
    """
    name = path.name
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return JsonlRead(name=name, exists=False)
    except OSError:
        return JsonlRead(name=name, exists=True,
                         first_problem=f"{name}: the file could not be read")
    text = data.decode("utf-8-sig", errors="replace")
    lines = text.split("\n")
    # Only a final line WITHOUT its newline is a torn write; anything else is
    # a complete line and is accounted for.
    torn_index = len(lines) - 1 if text and not text.endswith("\n") else -1
    rows: list[dict] = []
    seen: set[str] = set()
    skipped = duplicates = 0
    first_problem: str | None = None

    def problem(message: str) -> None:
        nonlocal skipped, first_problem
        skipped += 1
        if first_problem is None:
            first_problem = message

    for index, line in enumerate(lines):
        if not line.strip():
            continue
        where = f"{name}:{index + 1}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            if index == torn_index:
                continue  # a torn final line is not a row
            problem(f"{where}: invalid JSON: {exc.msg}")
            continue
        if not isinstance(raw, dict):
            problem(f"{where}: expected an object")
            continue
        normalized, issue = validate(raw)
        if issue is not None:
            problem(f"{where}: {issue}")
            continue
        key = json.dumps(normalized, sort_keys=True, default=str)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        rows.append(normalized)
    return JsonlRead(name=name, exists=True, rows=tuple(rows),
                     skipped=skipped, duplicates=duplicates,
                     first_problem=first_problem)


# --- Row validation (mirrors record.validate_*_row, as a tolerant reader) ---

def validate_verify_row(row: dict) -> tuple[dict | None, str | None]:
    """Normalize one verify_boxes row, or say why it is unusable.

    Unknown extra fields are ignored (forward compatible); an unknown
    ``reason`` is kept and flagged (the box is still real evidence); an
    unknown class is kept as recorded. ``reply`` is bounded for display.
    """
    frame = row.get("frame")
    if not isinstance(frame, str) or not frame:
        return None, "frame must be a non-empty string"
    cls = row.get("class")
    if not isinstance(cls, str):
        return None, "class must be a string"
    xyxy = row.get("box_xyxy")
    if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
        return None, "box_xyxy must be 4 numbers"
    box = []
    for part in xyxy:
        number = _finite(part)
        if number is None:
            return None, "box_xyxy must be 4 finite numbers"
        box.append(number)
    score = _finite(row.get("score"))
    if score is None or not 0.0 <= score <= 1.0:
        return None, "score must be a number in [0, 1]"
    decision = row.get("decision")
    if decision not in VERIFY_DECISIONS:
        return None, "decision must be kept or dropped"
    reason = row.get("reason")
    if not isinstance(reason, str) or not reason:
        return None, "reason must be a non-empty string"
    reply = row.get("reply")
    if not isinstance(reply, str):
        return None, "reply must be a string"
    # The box is normalized to x1 <= x2, y1 <= y2 (the preview does the same),
    # so a hand-edited inverted box still draws where it means to.
    x1, y1, x2, y2 = box
    return {
        "frame": frame,
        "class": cls,
        "box_xyxy": [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)],
        "score": score,
        "decision": decision,
        "reason": reason,
        "reason_documented": reason in VERIFY_REASONS,
        "reply": reply[:REPLY_MAX_CHARS],
        "reply_truncated": len(reply) > REPLY_MAX_CHARS,
        "reply_length": len(reply),
    }, None


def validate_tile_row(row: dict) -> tuple[dict | None, str | None]:
    """Normalize one tiles row, or say why it is unusable."""
    frame = row.get("frame")
    if not isinstance(frame, str) or not frame:
        return None, "frame must be a non-empty string"
    size = row.get("image_size")
    if not isinstance(size, (list, tuple)) or len(size) != 2:
        return None, "image_size must be [width, height]"
    width = _integer(size[0], minimum=1)
    height = _integer(size[1], minimum=1)
    if width is None or height is None:
        return None, "image_size must be two integers >= 1"
    tile_size = _integer(row.get("tile_size"), minimum=1)
    if tile_size is None:
        return None, "tile_size must be an integer >= 1"
    overlap = _finite(row.get("overlap"))
    if overlap is None or not 0.0 <= overlap < 1.0:
        return None, "overlap must be a fraction in [0, 1)"
    windows = row.get("windows")
    if not isinstance(windows, (list, tuple)):
        return None, "windows must be a list"
    clean = []
    for window in windows:
        if not isinstance(window, (list, tuple)) or len(window) != 4:
            return None, "every window must be [x, y, w, h]"
        x = _integer(window[0], minimum=0)
        y = _integer(window[1], minimum=0)
        w = _integer(window[2], minimum=1)
        h = _integer(window[3], minimum=1)
        if None in (x, y, w, h):
            return None, "every window must be four integers (w, h >= 1)"
        clean.append([x, y, w, h])
    return {
        "frame": frame,
        "image_size": [width, height],
        "tile_size": tile_size,
        "overlap": overlap,
        "windows": clean,
    }, None


# --- One run's sidecars -----------------------------------------------------

@dataclass(frozen=True)
class RunSidecars:
    """Both sidecars of one run, grouped by frame."""

    tiles: JsonlRead
    verify: JsonlRead
    tile_by_frame: dict
    verify_by_frame: dict
    tile_replaced: int
    frames: tuple[str, ...]

    def ordered_frames(self, manifest_frames: list[str]) -> list[str]:
        """Manifest order first, then any extra frame the sidecars recorded."""
        known = [frame for frame in dict.fromkeys(manifest_frames)
                 if frame in self.frames]
        extra = sorted(frame for frame in self.frames
                       if frame not in manifest_frames)
        return known + extra


def load_run_sidecars(run_dir: Path | str) -> RunSidecars:
    """Read both sidecars of a run directory (missing files are not recorded).

    A frame can appear more than once in ``tiles.jsonl`` only through a writer
    bug; the last row wins (the latest recorded state, like the preview's
    predictions), and the replacement is counted.
    """
    run_dir = Path(run_dir)
    tiles = _read_sidecar(run_dir / TILES_SIDECAR, validate_tile_row)
    verify = _read_sidecar(run_dir / VERIFY_SIDECAR, validate_verify_row)
    tile_by_frame: dict[str, dict] = {}
    replaced = 0
    for row in tiles.rows:
        if row["frame"] in tile_by_frame:
            replaced += 1
        tile_by_frame[row["frame"]] = row
    verify_by_frame: dict[str, list[dict]] = {}
    for row in verify.rows:
        verify_by_frame.setdefault(row["frame"], []).append(row)
    frames = list(dict.fromkeys(
        [row["frame"] for row in tiles.rows]
        + [row["frame"] for row in verify.rows]))
    return RunSidecars(tiles=tiles, verify=verify,
                       tile_by_frame=tile_by_frame,
                       verify_by_frame=verify_by_frame,
                       tile_replaced=replaced, frames=tuple(frames))


# --- Geometry ---------------------------------------------------------------

def _size(value: object) -> tuple[float, float] | None:
    """A positive (width, height) pair, or None."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    width, height = _finite(value[0]), _finite(value[1])
    if width is None or height is None or width <= 0 or height <= 0:
        return None
    return width, height


def image_dimensions(path: Path | str | None) -> tuple[int, int] | None:
    """The real pixel size of an image, read from its header only.

    ``Image.open`` is lazy: only the header is parsed, so a 20 MP frame costs
    a few KB. An unreadable file (or a decompression bomb) is unknown, never
    an invented size.
    """
    if path is None:
        return None
    try:
        with Image.open(path) as image:
            width, height = image.size
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return (width, height) if width > 0 and height > 0 else None


def resolve_canvas(image_size: tuple[int, int] | None,
                   tile_row: dict | None) -> dict | None:
    """The coordinate space an overlay is drawn in, or None when unknown.

    The served image wins (the overlay must sit on what is displayed), then
    the tiling sidecar's recorded frame size. Nothing else can vouch for a
    frame size, so nothing else is used.
    """
    if image_size is not None:
        return {"width": image_size[0], "height": image_size[1],
                "source": "image"}
    if tile_row is not None:
        width, height = tile_row["image_size"]
        return {"width": width, "height": height, "source": "sidecar"}
    return None


def map_box(box: object, source_size: object,
            canvas_size: object) -> dict | None:
    """Map one xyxy box from ``source_size`` into ``canvas_size``, clamped.

    Returns ``{x, y, width, height, clipped}`` with the top-left corner and
    the size in canvas pixels, or None when the box (or a size) is unusable:
    a zero image size can never divide, and a degenerate box draws nothing.
    ``clipped`` is True when the box had to be cut to the source bounds.
    """
    source = _size(source_size)
    canvas = _size(canvas_size)
    if source is None or canvas is None:
        return None
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    parts = [_finite(part) for part in box]
    if any(part is None for part in parts):
        return None
    x1, y1, x2, y2 = parts
    x1, x2 = min(x1, x2), max(x1, x2)
    y1, y2 = min(y1, y2), max(y1, y2)
    sw, sh = source
    cw, ch = canvas
    clipped = x1 < 0 or y1 < 0 or x2 > sw or y2 > sh
    x1, x2 = min(max(x1, 0.0), sw), min(max(x2, 0.0), sw)
    y1, y2 = min(max(y1, 0.0), sh), min(max(y2, 0.0), sh)
    if x2 <= x1 or y2 <= y1:
        return None
    scale_x, scale_y = cw / sw, ch / sh
    mapped = [round(x1 * scale_x, 2), round(y1 * scale_y, 2),
              round(x2 * scale_x, 2), round(y2 * scale_y, 2)]
    return {"x": mapped[0], "y": mapped[1],
            "width": round(mapped[2] - mapped[0], 2),
            "height": round(mapped[3] - mapped[1], 2),
            "clipped": clipped}


def map_window(window: object, source_size: object,
               canvas_size: object) -> dict | None:
    """Map one [x, y, w, h] tile window into the canvas space."""
    if not isinstance(window, (list, tuple)) or len(window) != 4:
        return None
    x, y, w, h = window
    if None in (x, y, w, h):
        return None
    return map_box([x, y, x + w, y + h], source_size, canvas_size)


# --- Display strings --------------------------------------------------------

def _num_text(value: float) -> str:
    """A coordinate without a fake decimal tail: 100.0 -> 100, 10.25 -> 10.2."""
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _box_text(box: list[float]) -> str:
    return ", ".join(_num_text(part) for part in box)


def _pct(fraction: float) -> str:
    """0.2 -> "20%", 0.125 -> "12.5%" (no trailing .0)."""
    text = f"{fraction * 100:.1f}"
    return text[:-2] + "%" if text.endswith(".0") else text + "%"


def _reply_display(row: dict) -> str:
    if not row["reply"]:
        return "No reply was recorded for this box (the VLM was not asked, " \
               "or nothing usable was parsed)."
    return row["reply"]


# --- The frame view ---------------------------------------------------------

def _filter_options(rows: list[dict], field: str, all_label: str,
                    active: str) -> list[dict]:
    """One select's options: All, every recorded value, then the active one."""
    values = sorted({row[field] for row in rows})
    if active and active not in values:
        values.append(active)
    options = [{"value": "", "label": all_label, "selected": active == ""}]
    for value in values:
        options.append({"value": value, "label": value,
                        "selected": value == active})
    return options


def filter_verify_rows(rows: list[dict], class_filter: str,
                       reason_filter: str) -> list[dict]:
    """Rows matching both filters (an empty filter matches everything)."""
    return [row for row in rows
            if (not class_filter or row["class"] == class_filter)
            and (not reason_filter or row["reason"] == reason_filter)]


def _verify_note(read: JsonlRead, frame_rows: list[dict]) -> str:
    if not read.exists:
        return ("Verify boxes were not recorded for this run: there is no "
                "verify_boxes.jsonl. Runs made before the sidecar contract, "
                "or arms without a verify stage, do not have one.")
    if not frame_rows:
        return "No verify boxes were recorded for this frame."
    return ""


def _tiling_note(read: JsonlRead, tile_row: dict | None) -> str:
    if not read.exists:
        return ("Tiling was not recorded for this run: there is no "
                "tiles.jsonl. Runs made before the sidecar contract, or arms "
                "without a detect stage, do not have one.")
    if tile_row is None:
        return "No tiling row was recorded for this frame."
    return ""


def _accounting_notes(sidecars: RunSidecars) -> list[str]:
    """One sentence per limitation of the parsed data (never invented)."""
    notes = []
    for read in (sidecars.tiles, sidecars.verify):
        if read.first_problem:
            notes.append(
                f"{read.name}: {read.skipped} malformed "
                f"{'row was' if read.skipped == 1 else 'rows were'} skipped "
                f"(first: {read.first_problem}).")
        if read.duplicates:
            notes.append(f"{read.name}: {read.duplicates} duplicate "
                         f"{'row was' if read.duplicates == 1 else 'rows were'} "
                         "ignored.")
    if sidecars.tile_replaced:
        notes.append(f"{TILES_SIDECAR}: {sidecars.tile_replaced} earlier row "
                     f"for a repeated frame {'was' if sidecars.tile_replaced == 1 else 'were'} "
                     "replaced by the later one.")
    undocumented = [row for row in sidecars.verify.rows
                    if not row["reason_documented"]]
    if undocumented:
        notes.append(f"{VERIFY_SIDECAR}: {len(undocumented)} row"
                     f"{'' if len(undocumented) == 1 else 's'} carry a reason "
                     "outside the documented set; they are kept and shown as "
                     "recorded.")
    truncated = [row for row in sidecars.verify.rows if row["reply_truncated"]]
    if truncated:
        notes.append(f"{VERIFY_SIDECAR}: {len(truncated)} repl"
                     f"{'y was' if len(truncated) == 1 else 'ies were'} longer "
                     f"than {REPLY_MAX_CHARS} characters and "
                     f"{'is' if len(truncated) == 1 else 'are'} shown truncated.")
    return notes


def build_frame_view(run_id: str, frame: str, *,
                     manifest_frames: list[str], run_dir: Path | str,
                     image_path: Path | str | None,
                     preview_url: str,
                     class_filter: str = "",
                     reason_filter: str = "") -> dict:
    """Everything the P2 overlay and its controls print for one frame."""
    sidecars = load_run_sidecars(run_dir)
    tile_row = sidecars.tile_by_frame.get(frame)
    frame_rows = sidecars.verify_by_frame.get(frame, [])

    image_size = image_dimensions(image_path)
    canvas = resolve_canvas(image_size, tile_row)
    canvas_size = (canvas["width"], canvas["height"]) if canvas else None
    source_size = (tile_row["image_size"] if tile_row is not None
                   else image_size)

    notes = _accounting_notes(sidecars)
    if sidecars.frames and len(manifest_frames) > 1:
        ordered = sidecars.ordered_frames(manifest_frames)
        extras = [name for name in ordered if name not in manifest_frames]
        in_manifest = len(ordered) - len(extras)
        notes.append(f"Sidecar rows were recorded for {in_manifest} of "
                     f"{len(manifest_frames)} manifest frames.")
        if extras:
            shown = ", ".join(extras[:3]) + ("…" if len(extras) > 3 else "")
            notes.append(f"{len(extras)} sidecar frame"
                         f"{'' if len(extras) == 1 else 's'} "
                         f"{'is' if len(extras) == 1 else 'are'} not in the "
                         f"run manifest: {shown}.")
    if canvas is None:
        notes.append("Neither the frame image nor a tiling row gives the "
                     "frame size, so the boxes are listed but not drawn.")
    elif (tile_row is not None and image_size is not None
          and list(image_size) != list(tile_row["image_size"])):
        width, height = tile_row["image_size"]
        notes.append(f"The tiling sidecar records {width}×{height} but the "
                     f"served image is {image_size[0]}×{image_size[1]}; the "
                     "overlay is scaled to the image.")

    image_note = ""
    if image_size is None:
        image_note = ("The frame image is not servable (not in the frame index, "
                      "or missing on disk), so no preview is shown.")
        if canvas is not None:
            image_note += (" The overlay below uses the frame size recorded in "
                           f"the tiling sidecar ({canvas['width']}×"
                           f"{canvas['height']}).")

    windows = []
    if tile_row is not None:
        for index, window in enumerate(tile_row["windows"]):
            rect = map_window(window, source_size, canvas_size)
            if rect is None:
                continue
            windows.append({
                "key": f"tile-{index}",
                **rect,
                "label": (f"tile {index + 1} · {_num_text(rect['width'])}×"
                          f"{_num_text(rect['height'])} at "
                          f"{_num_text(rect['x'])},{_num_text(rect['y'])}"),
            })

    shown_rows = filter_verify_rows(frame_rows, class_filter, reason_filter)
    rows = []
    for index, row in enumerate(shown_rows):
        rect = map_box(row["box_xyxy"], source_size, canvas_size)
        rows.append({
            "key": f"box-{index}",
            "class": row["class"],
            "reason": row["reason"],
            "decision": row["decision"],
            "decision_label": row["decision"].capitalize(),
            "score": f"{row['score']:.2f}",
            "summary": (f"{row['decision'].capitalize()} · {row['class']} · "
                        f"{row['score']:.2f} · {row['reason']}"),
            "reply_display": _reply_display(row),
            "box_text": _box_text(row["box_xyxy"]),
            "rect": rect,
            "clipped": bool(rect and rect["clipped"]),
        })

    kept = sum(1 for row in frame_rows if row["decision"] == "kept")
    dropped = sum(1 for row in frame_rows if row["decision"] == "dropped")
    counts = ""
    if frame_rows:
        counts = (f"{len(frame_rows)} box{'' if len(frame_rows) == 1 else 'es'} "
                  f"recorded · {kept} kept · {dropped} dropped")
    filtered = bool(class_filter or reason_filter)
    if filtered:
        counts += f" · showing {len(shown_rows)}"
        if not shown_rows:
            notes.append("No verify boxes match the active filters.")

    return {
        "run_id": run_id,
        "frame": frame,
        "canvas": canvas,
        "image": {"servable": image_size is not None,
                  "url": preview_url if image_size is not None else "",
                  "note": image_note},
        "tiling": {
            "recorded": sidecars.tiles.exists,
            "note": _tiling_note(sidecars.tiles, tile_row),
            "meta": (f"tile {tile_row['tile_size']} px · overlap "
                     f"{_pct(tile_row['overlap'])} · "
                     f"{len(tile_row['windows'])} window"
                     f"{'' if len(tile_row['windows']) == 1 else 's'}"
                     if tile_row is not None else ""),
            "windows": windows,
        },
        "verify": {
            "recorded": sidecars.verify.exists,
            "note": _verify_note(sidecars.verify, frame_rows),
            "counts": counts,
            "rows": rows,
            "total": len(frame_rows),
            "kept": kept,
            "dropped": dropped,
            "shown": len(shown_rows),
        },
        "filters": {
            "visible": bool(sidecars.verify.rows),
            "classes": _filter_options(
                list(sidecars.verify.rows), "class", "All classes",
                class_filter),
            "reasons": _filter_options(
                list(sidecars.verify.rows), "reason", "All reasons",
                reason_filter),
            "active": {"class": class_filter, "reason": reason_filter},
            "clear_visible": filtered,
        },
        "notes": notes,
    }

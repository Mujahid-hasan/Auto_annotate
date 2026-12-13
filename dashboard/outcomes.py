"""Box outcomes for the experiment frame inspector (read-only).

Joins one frame's final predictions against the human gold boxes at IoU 0.5 and
attaches the verify stage's kept/dropped decision to every recorded box. Gold
labels live in ``reports/annotation/gold_set``:

* ``gold_annotation.json`` - ``references`` maps a class to a frame to the
  human boxes (``{"box_xyxy": [...], "status": "good", "drawn": true}``);
* ``gold_manifest.json`` - one row per frame with a per-class state
  (``present``, ``verified absent``, ``unannotated``).

Both are only ever read. The filter for a usable gold box restates
``score_arm.load_gold_references`` (the dashboard cannot import scripts/): a
box counts when ``status == "good"`` and ``drawn`` is true.

What the view answers, in the owner's words: which boxes were **correct** (a
final box that matches a gold box), which were **accepted** (verify kept) and
which were **discarded** (verify dropped). The summary counts only final
predictions - the same unit ``score_arm`` scores - so a discarded box never
inflates TP/FP; it is listed separately with its own gold match, which is how
a verifier mistake stays visible. A class the humans did not annotate on this
frame is "not judged", never a false positive.
"""
from __future__ import annotations

import math

from dashboard.sidecars import map_box, map_window

IOU_THRESHOLD = 0.5
# Below this overlap two boxes are not the same object at all: an overlap that
# small is coincidence, not a box-position error.
POSITION_FLOOR = 0.1

# The state vocabulary of gold_manifest.json (its own label_states block).
_STATE_PRESENT = "present"
_STATE_ABSENT = "verified absent"
_STATE_UNANNOTATED = "unannotated"
_JUDGED_STATES = (_STATE_PRESENT, _STATE_ABSENT)


# --- Small tolerant readers -------------------------------------------------

def _finite(value: object) -> float | None:
    """A real finite number (never a bool), or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def normalize_box(value: object) -> tuple[float, float, float, float] | None:
    """An ordered xyxy tuple of finite numbers, or None."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    parts = [_finite(part) for part in value]
    if any(part is None for part in parts):
        return None
    x1, y1, x2, y2 = parts
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def iou(a: object, b: object) -> float:
    """Intersection over union of two xyxy boxes (0.0 when unusable)."""
    first, second = normalize_box(a), normalize_box(b)
    if first is None or second is None:
        return 0.0
    ax1, ay1, ax2, ay2 = first
    bx1, by1, bx2, by2 = second
    width = min(ax2, bx2) - max(ax1, bx1)
    height = min(ay2, by2) - max(ay1, by1)
    if width <= 0 or height <= 0:
        return 0.0
    intersection = width * height
    union = ((ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1)
             - intersection)
    return intersection / union if union > 0 else 0.0


def _num_text(value: float) -> str:
    """A coordinate without a fake decimal tail: 100.0 -> 100, 10.25 -> 10.2."""
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def box_text(box: object) -> str:
    """One box as "x1, y1, x2, y2", or the em dash when unusable."""
    normalized = normalize_box(box)
    if normalized is None:
        return "—"
    return ", ".join(_num_text(part) for part in normalized)


def _score_text(value: object) -> str:
    number = _finite(value)
    return f"{number:.2f}" if number is not None else "—"


# --- Gold labels ------------------------------------------------------------

class GoldRead:
    """One frame's gold boxes and per-class annotation states."""

    def __init__(self, boxes: list[dict], states: dict[str, str], notes: list[str],
                 available: bool):
        self.boxes = boxes
        self.states = states
        self.notes = notes
        # The annotation file was readable: an empty references section then
        # means "nothing annotated", not "the labels are missing".
        self.available = available

    def judged(self, cls: str) -> bool:
        """Can a prediction of ``cls`` be called right or wrong on this frame?"""
        if self.states.get(cls) in _JUDGED_STATES:
            return True
        return any(box["class"] == cls for box in self.boxes)


def _good_reference(entry: object) -> bool:
    """The gold filter of score_arm.load_gold_references (kept in sync by hand)."""
    return (isinstance(entry, dict) and entry.get("status") == "good"
            and entry.get("drawn", True) is True)


def gold_from_payloads(annotation: object, manifest: object,
                       frame: str) -> GoldRead:
    """The frame's usable gold boxes plus the manifest state of each class.

    A missing or malformed file is a note, never an exception: the outcome
    list then says the gold labels are unavailable instead of scoring against
    nothing. ``references`` is keyed by the short class names the predictions
    use (person, telehandler, mixer).
    """
    notes: list[str] = []
    states: dict[str, str] = {}
    boxes: list[dict] = []

    if isinstance(manifest, dict):
        frames = manifest.get("frames")
        row = next((entry for entry in frames if isinstance(entry, dict)
                    and entry.get("image") == frame), None) if isinstance(
                        frames, list) else None
        if row is None:
            notes.append(f"gold manifest has no row for {frame}: "
                         "the classes are treated as not judged.")
        else:
            raw_states = row.get("states")
            if isinstance(raw_states, dict):
                states = {str(name): str(value)
                          for name, value in raw_states.items()}
            else:
                notes.append(f"gold manifest row for {frame} has no states.")
    elif manifest is None:
        notes.append("gold manifest is missing or unreadable: "
                     "the classes are treated as not judged.")
    else:
        notes.append("gold manifest is not an object: ignored.")

    references = annotation.get("references") if isinstance(
        annotation, dict) else None
    if isinstance(references, dict):
        for cls, section in references.items():
            entries = section.get(frame) if isinstance(section, dict) else None
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not _good_reference(entry):
                    continue
                box = normalize_box(entry.get("box_xyxy"))
                if box is None:
                    notes.append(f"gold {cls} box on {frame} has no usable "
                                 "coordinates: skipped.")
                    continue
                boxes.append({"class": str(cls), "box": box})
    elif annotation is None:
        notes.append("gold annotations are missing or unreadable: "
                     "boxes cannot be scored.")
    else:
        notes.append("gold annotations are not an object: ignored.")

    for index, box in enumerate(boxes):
        box["key"] = f"gold-{index}"
    return GoldRead(boxes, states, notes, isinstance(annotation, dict))


# --- Matching ---------------------------------------------------------------

def _greedy_match(pairs: list[tuple[float, int, int]],
                  taken_left: set[int], taken_right: set[int]) -> dict[int, tuple[int, float]]:
    """Assign (iou, left, right) candidates highest first, one-to-one."""
    matched: dict[int, tuple[int, float]] = {}
    for value, left, right in sorted(pairs, reverse=True):
        if value < IOU_THRESHOLD:
            break
        if left in taken_left or right in taken_right:
            continue
        taken_left.add(left)
        taken_right.add(right)
        matched[left] = (right, value)
    return matched


# --- The view ---------------------------------------------------------------

def _verify_display(row: dict) -> dict:
    reply = row.get("reply") or ""
    return {
        "decision": row["decision"],
        "decision_label": row["decision"].capitalize(),
        "reason": row["reason"],
        "reason_documented": row.get("reason_documented", True),
        "reply_display": reply or ("No reply was recorded for this box "
                                   "(the checker was not asked, or nothing "
                                   "usable was parsed)."),
        "reply_truncated": row.get("reply_truncated", False),
        "score": _score_text(row.get("score")),
    }


def _outcome_for(cls: str, matched_gold: dict | None, gold: GoldRead) -> tuple[str, str]:
    if matched_gold is not None:
        return "tp", "Correct"
    if not gold.judged(cls):
        return "unjudged", "Not judged"
    return "fp", "Wrong"


def _row_display(entry: dict, gold: GoldRead) -> dict:
    matched = entry.get("gold")
    outcome, label = _outcome_for(entry["class"], matched, gold)
    verify = entry.get("verify")
    row = {
        "key": entry["key"],
        "kind": entry["kind"],
        "kind_label": ("Final box" if entry["kind"] == "final"
                       else "Not in final output"),
        "class": entry["class"],
        "class_label": entry["class"].replace("_", " ").capitalize(),
        "box_text": box_text(entry["box"]),
        "score": _score_text(entry.get("score")),
        "outcome": outcome,
        "outcome_label": label,
        "iou": (f"{entry['iou']:.2f}" if entry.get("iou") is not None else ""),
        "gold_text": box_text(matched["box"]) if matched else "",
        "gold_class": matched["class"] if matched else "",
        "verify": _verify_display(verify) if verify is not None else None,
        "accepted": bool(verify and verify["decision"] == "kept"),
        "discarded": bool(verify and verify["decision"] == "dropped"),
        "sources": ", ".join(str(source) for source in entry.get("sources") or []),
        "definition_anchor": f"definition-{entry['class']}",
    }
    if row["discarded"]:
        row["kind_label"] = "Discarded by verify"
    elif row["accepted"] and entry["kind"] == "final":
        row["kind_label"] = "Accepted final box"
    return row


def build_outcome_view(run_id: str, frame: str, *,
                       predictions: list[dict],
                       verify_rows: list[dict],
                       gold: GoldRead,
                       class_filter: str = "",
                       reason_filter: str = "") -> dict:
    """Everything the frame inspector's outcome list prints for one frame.

    ``predictions`` are the final boxes of predictions.jsonl (raw box dicts),
    ``verify_rows`` the normalized verify_boxes rows for this frame. The class
    and reason filters narrow the listed rows exactly like the overlay's
    filters; the summary always describes the whole frame.
    """
    notes = list(gold.notes)
    gold_boxes = list(gold.boxes)

    # Join each final prediction to at most one verify row (same class, IoU).
    verify_entries = [{"key": f"verify-{index}", "kind": "verify",
                       "class": row["class"], "box": row["box_xyxy"],
                       "score": row.get("score"), "sources": [],
                       "verify": row}
                      for index, row in enumerate(verify_rows)]
    pairs = [(iou(pred.get("box_xyxy"), entry["box"]), index, entry_index)
             for index, pred in enumerate(predictions)
             for entry_index, entry in enumerate(verify_entries)
             if pred.get("class") == entry["class"]]
    attached = _greedy_match(pairs, set(), set())

    entries = []
    for index, pred in enumerate(predictions):
        entry = {"key": f"final-{index}", "kind": "final",
                 "class": pred.get("class"), "box": pred.get("box_xyxy"),
                 "score": pred.get("score"),
                 "sources": pred.get("sources") or [],
                 "verify": (verify_entries[attached[index][0]]["verify"]
                            if index in attached else None)}
        entries.append(entry)
    used = {attached[index][0] for index in attached}
    entries.extend(entry for index, entry in enumerate(verify_entries)
                   if index not in used)

    # Gold matching: final predictions first, then the remaining recorded
    # boxes against the gold nobody claimed. The summary only counts final
    # predictions, so a discarded duplicate cannot steal their match.
    taken_gold: set[int] = set()
    for entry_kind in ("final", "verify"):
        group = [entry for entry in entries if entry["kind"] == entry_kind]
        pairs = [(iou(entry["box"], gold_box["box"]), index, gold_index)
                 for index, entry in enumerate(group)
                 for gold_index, gold_box in enumerate(gold_boxes)
                 if entry["class"] == gold_box["class"]]
        matched = _greedy_match(pairs, set(), taken_gold)
        for entry_index, (gold_index, value) in matched.items():
            group[entry_index]["gold"] = gold_boxes[gold_index]
            group[entry_index]["iou"] = value

    rows = [_row_display(entry, gold) for entry in entries]
    final_rows = [row for row in rows if row["kind"] == "final"]
    matched_gold = {entry["gold"]["key"] for entry in entries
                    if entry.get("gold")}
    summary = {
        "tp": sum(1 for row in final_rows if row["outcome"] == "tp"),
        "fp": sum(1 for row in final_rows if row["outcome"] == "fp"),
        "fn": len(gold_boxes) - len(matched_gold),
        "unjudged": sum(1 for row in final_rows if row["outcome"] == "unjudged"),
        "accepted": sum(1 for row in rows if row["accepted"]),
        "discarded": sum(1 for row in rows if row["discarded"]),
    }
    summary["text"] = (f"TP {summary['tp']} / FP {summary['fp']} / "
                       f"FN {summary['fn']}")
    detail = [f"{summary['tp']} correct", f"{summary['fp']} wrong",
              f"{summary['fn']} missed"]
    if summary["unjudged"]:
        detail.append(f"{summary['unjudged']} not judged")
    detail.append(f"{summary['accepted']} accepted by verify")
    detail.append(f"{summary['discarded']} discarded by verify")
    summary["detail"] = " · ".join(detail)

    matched_gold = {entry["gold"]["key"] for entry in entries
                    if entry.get("gold")}
    missed = []
    for index, gold_box in enumerate(gold_boxes):
        if gold_box["key"] in matched_gold:
            continue
        missed.append({
            "key": f"missed-{index}",
            "class": gold_box["class"],
            "class_label": gold_box["class"].replace("_", " ").capitalize(),
            "box_text": box_text(gold_box["box"]),
            "state": gold.states.get(gold_box["class"], "unknown"),
        })

    def keep(row: dict) -> bool:
        if class_filter and row["class"] != class_filter:
            return False
        if reason_filter and not (row["verify"]
                                  and row["verify"]["reason"] == reason_filter):
            return False
        return True

    shown_rows = [row for row in rows if keep(row)]
    shown_missed = [row for row in missed
                    if not class_filter or row["class"] == class_filter]
    filtered = bool(class_filter or reason_filter)
    if filtered and not shown_rows:
        notes.append("No recorded boxes match the active filters.")

    return {
        "run_id": run_id,
        "frame": frame,
        "gold": {
            "available": gold.available,
            "judged_classes": [{"class": cls,
                                "state": gold.states.get(cls, "unknown")}
                               for cls in sorted(gold.states)],
            "notes": list(gold.notes),
        },
        "summary": summary,
        "rows": shown_rows,
        "total_rows": len(rows),
        "shown": len(shown_rows),
        "missed": shown_missed,
        "total_missed": len(missed),
        "filters": {"class": class_filter, "reason": reason_filter,
                    "active": filtered},
        "notes": notes,
    }

# --- Right / wrong classification (the frame viewer) ------------------------
# The owner reads the frame in two tabs: Ground truth, and the experiment's
# result with every box marked right or wrong. The wrong ones are grouped by
# kind - position, class, missed, extra - so the summary sentence can say what
# actually went wrong instead of one opaque FP count.

MATCH_CATEGORIES = (
    ("accurate", "Accurate"),
    ("position", "Wrong · position"),
    ("class", "Wrong · class"),
    ("extra", "Wrong · extra"),
    ("missed", "Wrong · missed"),
    ("unjudged", "Not judged"),
)

# The one legend: colour is the outcome, line style is the source/decision.
# The owner's round-3 rule is that a box must read as right or wrong at a
# glance; three class colours cannot tell six outcomes apart, so the outcome
# owns the colour and the class stays on the box as data-class (and in its
# tooltip).
MATCH_LEGEND = {
    "items": [
        {"style": "accurate", "label": "Accurate: matches a ground-truth object"},
        {"style": "position", "label": "Wrong · position: same object, box off"},
        {"style": "class", "label": "Wrong · class: right place, wrong class"},
        {"style": "extra", "label": "Wrong · extra: no ground-truth object"},
        {"style": "missed", "label": "Wrong · missed: ground truth with no box"},
        {"style": "unjudged", "label": "Not judged: class not annotated here"},
        {"style": "kept", "label": "Verify kept"},
        {"style": "dropped", "label": "Verify dropped"},
        {"style": "gold", "label": "Ground truth"},
        {"style": "tiling", "label": "Tiling window (off by default)"},
    ],
}


def _class_label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def classify_predictions(predictions: list[dict], gold_boxes: list[dict],
                         judged=None) -> dict:
    """Classify final prediction boxes against gold, greedy one-to-one.

    Pairs are assigned highest IoU first. A pair is considered when the
    classes agree (IoU >= ``POSITION_FLOOR``) or when the overlap is already
    a match (IoU >= ``IOU_THRESHOLD``, any class). The assigned pair decides
    the category:

    * same class, IoU >= 0.5 -> ``accurate``;
    * different class, IoU >= 0.5 -> ``class`` (right place, wrong label);
    * same class, 0.1 <= IoU < 0.5 -> ``position`` (on the object, box off);
    * otherwise the prediction -> ``extra`` (or ``unjudged`` when its class
      was not annotated on this frame).

    Gold left unmatched is ``missed``. Returns rows, missed gold and counts.
    """
    judged = judged or (lambda cls: True)
    normalized = [normalize_box(pred.get("box_xyxy")) for pred in predictions]
    pairs = []
    for index, box in enumerate(normalized):
        if box is None:
            continue
        for gold_index, gold in enumerate(gold_boxes):
            value = iou(box, gold["box"])
            same_class = predictions[index].get("class") == gold["class"]
            if (same_class and value >= POSITION_FLOOR) or value >= IOU_THRESHOLD:
                pairs.append((value, index, gold_index))
    assigned: dict[int, tuple[int, float]] = {}
    taken_gold: set[int] = set()
    for value, index, gold_index in sorted(pairs, reverse=True):
        if index in assigned or gold_index in taken_gold:
            continue
        assigned[index] = (gold_index, value)
        taken_gold.add(gold_index)

    rows = []
    for index, prediction in enumerate(predictions):
        cls = prediction.get("class") if isinstance(prediction.get("class"), str) else ""
        match = assigned.get(index)
        gold = gold_boxes[match[0]] if match else None
        value = match[1] if match else None
        if gold is None:
            category = "unjudged" if not judged(cls) else "extra"
        elif value is not None and value >= IOU_THRESHOLD:
            category = "accurate" if cls == gold["class"] else "class"
        elif cls == gold["class"]:
            category = "position"
        else:
            category = "extra"
        rows.append({
            "key": f"pred-{index}",
            "kind": "final",
            "class": cls,
            "class_label": _class_label(cls) if cls else "Unknown class",
            "box": normalized[index],
            "score": _score_text(prediction.get("score")),
            "category": category,
            "category_label": dict(MATCH_CATEGORIES).get(category, category),
            "iou": f"{value:.2f}" if value is not None else "",
            "gold_class": gold["class"] if gold else "",
            "gold_box": gold["box"] if gold else None,
        })
    missed = [{"key": gold["key"], "class": gold["class"],
               "class_label": _class_label(gold["class"]), "box": gold["box"]}
              for index, gold in enumerate(gold_boxes)
              if index not in taken_gold]
    counts = {name: 0 for name, _ in MATCH_CATEGORIES}
    for row in rows:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    counts["missed"] = len(missed)
    counts["gold"] = len(gold_boxes)
    counts["proposed"] = len(predictions)
    return {"rows": rows, "missed": missed, "counts": counts}


def _plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def match_summary(counts: dict, *, gold_available: bool = True) -> str:
    """The owner-shaped sentence: truth, proposal, then each mismatch kind."""
    if not gold_available:
        return ("Gold labels are unavailable for this frame: the boxes are "
                "listed but not scored.")
    line = (f"Ground truth has {counts['gold']} "
            f"{_plural(counts['gold'], 'object', 'objects')}; you proposed "
            f"{counts['proposed']} - {counts['accurate']} accurate, "
            f"{counts['position']} with clearly different box positions, "
            f"{counts['class']} with a different class, "
            f"{counts['missed']} missed, {counts['extra']} extra.")
    if counts.get("unjudged"):
        line += (f" {counts['unjudged']} not judged (the class is not "
                 "annotated on this frame).")
    return line


def _ground_truth_summary(boxes: list[dict], states: dict[str, str],
                          available: bool) -> str:
    if not available:
        return ("Gold labels are unavailable for this frame: no ground-truth "
                "boxes can be shown.")
    if not boxes:
        return "Ground truth records no boxes for this frame."
    per_class: dict[str, int] = {}
    for box in boxes:
        per_class[box["class"]] = per_class.get(box["class"], 0) + 1
    line = (f"Ground truth: {len(boxes)} "
            f"{_plural(len(boxes), 'object', 'objects')} - " +
            ", ".join(f"{_class_label(name)} {count}"
                      for name, count in sorted(per_class.items())) + ".")
    unannotated = sorted(name for name, state in states.items()
                         if state == "unannotated")
    if unannotated:
        line += (" Not annotated on this frame: " +
                 ", ".join(_class_label(name) for name in unannotated) + ".")
    return line


def _rect(box, source_size, canvas_size) -> dict | None:
    """A box mapped into the served canvas, or None when the canvas is unknown."""
    if box is None or source_size is None or canvas_size is None:
        return None
    return map_box(box, source_size, canvas_size)


def _toggle(value: str, label: str, count: int, attr: str,
            *, disabled: bool = False, style: str = "") -> dict:
    """One layer toggle. ``style`` is its swatch (the legend merged into the
    toggle): the outcome style by default, its own name."""
    return {"value": value, "label": label, "count": count, "attr": attr,
            "checked": True, "disabled": disabled, "style": style or value}


def _master(value: str, label: str, count: int, checked: bool) -> dict:
    """A whole-layer switch (ground truth / experiment output) for one tab."""
    return {"value": value, "label": label, "count": count,
            "checked": checked, "master": True,
            "style": "gold" if value == "ground_truth" else "output"}


def match_stats(counts: dict, *, gold_available: bool = True) -> dict:
    """How many boxes were right, how many wrong, with the wrong kinds.

    The owner's per-image question, answered with the same classification the
    boxes are drawn from. Without gold there is nothing to score, so the
    numbers are omitted entirely and one sentence says why.
    """
    if not gold_available:
        return {
            "scored": False,
            "chips": [],
            "text": ("Gold labels are unavailable for this frame: the boxes "
                     "are listed but not scored."),
        }
    kinds = [(name, label, counts.get(name, 0))
             for name, label in MATCH_CATEGORIES
             if name in ("position", "class", "extra")]
    wrong = sum(count for _, _, count in kinds)
    chips = [
        {"key": "correct", "label": "Correct",
         "count": str(counts.get("accurate", 0)), "tone": "correct"},
        {"key": "wrong", "label": "Wrong", "count": str(wrong),
         "tone": "wrong"},
    ]
    chips.extend({"key": name, "label": label, "count": str(count),
                  "tone": "wrong"} for name, label, count in kinds if count)
    if counts.get("missed"):
        chips.append({"key": "missed", "label": "Wrong · missed",
                      "count": str(counts["missed"]), "tone": "wrong"})
    if counts.get("unjudged"):
        chips.append({"key": "unjudged", "label": "Not judged",
                      "count": str(counts["unjudged"]), "tone": "neutral"})
    text = f"{counts.get('accurate', 0)} correct · {wrong} wrong"
    if counts.get("missed"):
        text += f" · {counts['missed']} missed"
    if counts.get("unjudged"):
        text += f" · {counts['unjudged']} not judged"
    return {"scored": True, "chips": chips, "text": text}


def build_match_view(*, run_id: str, frame: str, predictions: list[dict],
                     verify_rows: list[dict], gold: GoldRead,
                     source_size=None, canvas_size=None,
                     tile_row: dict | None = None) -> dict:
    """The frame viewer's two tabs: ground truth, and the classified result.

    Every display string and every mapped rectangle is built here; the page
    only creates SVG elements and switches tabs. ``source_size`` is the frame
    coordinate space of the recorded boxes and ``canvas_size`` the served
    image's space (both None when unknown: boxes are then listed, not drawn).
    ``tile_row`` (a normalized tiles.jsonl row) adds the tiling windows as a
    layer that is off by default and toggled with the other overlay layers.
    """
    classified = classify_predictions(predictions, list(gold.boxes),
                                      gold.judged)
    ground_truth = [{
        "key": box["key"],
        "class": box["class"],
        "class_label": _class_label(box["class"]),
        "box_text": box_text(box["box"]),
        "rect": _rect(box["box"], source_size, canvas_size),
        "state": gold.states.get(box["class"], "unknown"),
        "style": "gold",
    } for box in gold.boxes]

    # One row per verify box, joined to a final prediction (same class, greedy
    # at IoU 0.5) so the kept/dropped layer never draws a box twice.
    verify_entries = [{"key": f"verify-{index}", "class": row["class"],
                       "box": row["box_xyxy"], "row": row}
                      for index, row in enumerate(verify_rows or [])]
    pairs = [(iou(pred.get("box_xyxy"), entry["box"]), index, entry_index)
             for index, pred in enumerate(predictions)
             for entry_index, entry in enumerate(verify_entries)
             if pred.get("class") == entry["class"]]
    attached = _greedy_match(pairs, set(), set())
    joined = {index: attached[index][0] for index in attached}
    used_verify = set(joined.values())

    result = []
    for index, row in enumerate(classified["rows"]):
        entry_index = joined.get(index)
        decision = (verify_entries[entry_index]["row"]["decision"]
                    if entry_index is not None else "")
        result.append({
            **row,
            # One style per outcome; the class stays on the box as data-class.
            "style": row["category"],
            "decision": decision,
            "decision_label": decision.capitalize() if decision else "",
            "rect": _rect(row["box"], source_size, canvas_size),
            "title": (f"{row['category_label']} · {row['class_label']} "
                      f"{row['score']}"
                      + (f" · IoU {row['iou']}" if row["iou"] else "")
                      + (f" · matched {_class_label(row['gold_class'])}"
                         if row["gold_class"] else "")
                      + (f" · verify {decision}" if decision else "")),
        })
    for entry_index, entry in enumerate(verify_entries):
        if entry_index in used_verify:
            continue
        decision = entry["row"]["decision"]
        result.append({
            "key": entry["key"], "kind": "verify",
            "class": entry["class"], "class_label": _class_label(entry["class"]),
            "box": entry["box"], "score": _score_text(entry["row"].get("score")),
            "category": "", "category_label": "",
            "iou": "", "gold_class": "", "gold_box": None,
            "style": "kept" if decision == "kept" else "dropped",
            "decision": decision,
            "decision_label": decision.capitalize(),
            "rect": _rect(entry["box"], source_size, canvas_size),
            "title": (f"Verify {decision} · {_class_label(entry['class'])} · "
                      f"{_score_text(entry['row'].get('score'))} · "
                      f"{entry['row'].get('reason') or 'no reason'}"),
        })
    missed = [{**row, "rect": _rect(row["box"], source_size, canvas_size),
               "style": "missed",
               "title": f"Missed ground truth · {row['class_label']}"}
              for row in classified["missed"]]

    counts = dict(classified["counts"])
    counts["kept"] = sum(1 for row in verify_rows or []
                        if row.get("decision") == "kept")
    counts["dropped"] = sum(1 for row in verify_rows or []
                          if row.get("decision") == "dropped")
    # The two master layers: each tab starts with its own layer on and the
    # other off (viewed separately), and either can be switched on to compare
    # both on the same image.
    gt_masters = [
        _master("ground_truth", "Ground truth", len(ground_truth), True),
        _master("output", "Experiment output", len(result), False),
    ]
    result_masters = [
        _master("ground_truth", "Ground truth", len(ground_truth), False),
        _master("output", "Experiment output", len(result), True),
    ]
    # One stable toggle set for the output layer: every outcome category and
    # both checker decisions, each with its real count. A zero-count layer
    # keeps its toggle (disabled) instead of vanishing from the row, so the
    # owner's tick boxes no longer move between frames. Both tabs show the
    # same set because these toggles filter the output layer, which either tab
    # can display through its output master; only the masters are per tab.
    layer_toggles = [
        _toggle(name, label, counts.get(name, 0), "category",
                disabled=not counts.get(name))
        for name, label in MATCH_CATEGORIES
    ]
    for decision in ("kept", "dropped"):
        layer_toggles.append(_toggle(
            decision, "Verify " + decision, counts[decision], "decision",
            disabled=not counts[decision]))
    gt_toggles = [dict(toggle) for toggle in layer_toggles]
    result_toggles = [dict(toggle) for toggle in layer_toggles]
    # The tiling windows: a real layer, off by default (owner round 2 item 7:
    # the slicing grid confuses; now it can be switched on when wanted).
    tiling = []
    if isinstance(tile_row, dict):
        for index, window in enumerate(tile_row.get("windows") or []):
            rect = map_window(window, tile_row.get("image_size"), canvas_size)
            if rect is None:
                continue
            tiling.append({
                "key": f"tile-{index}", **rect,
                "title": (f"Tile {index + 1} · {rect['width']}×"
                          f"{rect['height']} at {rect['x']},{rect['y']}"),
            })
    if tiling:
        tile_toggle = _toggle("tiling", "Tiling windows", len(tiling),
                              "category")
        tile_toggle["checked"] = False
        gt_toggles.append(dict(tile_toggle))
        result_toggles.append(dict(tile_toggle))
    return {
        "run_id": run_id,
        "frame": frame,
        "canvas": ({"width": canvas_size[0], "height": canvas_size[1]}
                   if canvas_size else None),
        "legend": MATCH_LEGEND,
        "stats": match_stats(counts, gold_available=gold.available),
        "tabs": [
            {"value": "ground_truth", "label": "Ground truth", "active": True,
             "summary": _ground_truth_summary(
                 ground_truth, gold.states, gold.available),
             "masters": gt_masters,
             "toggles": gt_toggles},
            {"value": "result", "label": "Experiment result", "active": False,
             "summary": match_summary(counts,
                                      gold_available=gold.available),
             "masters": result_masters,
             "toggles": result_toggles},
        ],
        "ground_truth": ground_truth,
        "result": result,
        "missed": missed,
        "tiling": tiling,
        "counts": counts,
        "notes": ([("The frame size is unknown, so the boxes are listed but "
                    "not drawn.")] if canvas_size is None else []),
    }

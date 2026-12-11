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

IOU_THRESHOLD = 0.5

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

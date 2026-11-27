"""Durable gold-set annotation progress — dashboard-local runtime data only."""

import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dashboard import config

STORE_PATH = config.DASHBOARD_DIR / "annotation_gold.json"
BACKUP_DIR = config.DASHBOARD_DIR / "annotation_gold.backups"
MAX_BACKUPS = 5
CLASSES = ("telehandler", "mixer", "person")
_SAVED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate(payload):
    """Return a normalised document or raise ValueError before any disk write."""
    if not isinstance(payload, dict):
        raise ValueError("progress must be an object")
    if set(payload) != {"schema", "saved_at", "frames"}:
        raise ValueError("progress keys must be schema, saved_at, frames")
    if payload["schema"] != 1:
        raise ValueError("schema must be 1")
    saved_at = payload["saved_at"]
    if not isinstance(saved_at, str) or not _SAVED_AT_RE.fullmatch(saved_at):
        raise ValueError("saved_at must be an ISO-8601 UTC timestamp ending in Z")
    try:
        datetime.strptime(saved_at[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        raise ValueError("saved_at must be a real calendar date and time")
    frames = payload["frames"]
    if not isinstance(frames, dict):
        raise ValueError("frames must be an object")
    clean = {}
    for frame_id, rec in frames.items():
        if (not isinstance(frame_id, str) or not frame_id
                or frame_id in (".", "..") or "/" in frame_id
                or "\\" in frame_id or "\x00" in frame_id or len(frame_id) > 200):
            raise ValueError("invalid frame id")
        if not isinstance(rec, dict) or set(rec) != {"boxes", "none", "done"}:
            raise ValueError("frame keys must be boxes, none, done")
        if not isinstance(rec["done"], bool):
            raise ValueError("done must be a bool")
        if not isinstance(rec["boxes"], list) or not isinstance(rec["none"], dict):
            raise ValueError("boxes must be a list and none must be an object")
        boxes = []
        for box in rec["boxes"]:
            if not isinstance(box, dict) or set(box) != {"class", "box_xyxy"}:
                raise ValueError("box keys must be class, box_xyxy")
            if box["class"] not in CLASSES:
                raise ValueError("unknown box class")
            xy = box["box_xyxy"]
            if (not isinstance(xy, list) or len(xy) != 4
                    or any(isinstance(v, bool) or not isinstance(v, (int, float))
                           or not 0 <= v <= 100000 for v in xy)
                    or xy[0] >= xy[2] or xy[1] >= xy[3]):
                raise ValueError("invalid box_xyxy")
            boxes.append({"class": box["class"],
                          "box_xyxy": [round(float(v), 1) for v in xy]})
        none = {}
        for key, value in rec["none"].items():
            if key not in CLASSES or not isinstance(value, bool):
                raise ValueError("invalid none entry")
            none[key] = value
        clean[frame_id] = {"boxes": boxes, "none": none, "done": rec["done"]}
    return {"schema": 1, "saved_at": saved_at, "frames": clean}


def _rotate(path, backup_dir, stamp):
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = stamp.replace(":", "-").replace(".", "-")
    target = backup_dir / ("annotation_gold." + name + ".json")
    shutil.copy2(path, target)
    old = sorted(backup_dir.glob("annotation_gold.*.json"))
    for item in old[:-MAX_BACKUPS]:
        item.unlink()
    return target


def save(payload, *, path=None, backup_dir=None, now=None):
    """Validate, copy the old file into the rolling tail, then os.replace."""
    state = validate(payload)
    stamp = now or utc_now()
    document = {"schema": 1, "saved_at": stamp, "frames": state["frames"]}
    path = Path(STORE_PATH if path is None else path)
    backup_dir = Path(BACKUP_DIR if backup_dir is None else backup_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        _rotate(path, backup_dir, stamp)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, sort_keys=True, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)
    return document


def load(*, path=None):
    """Return the validated document, or not_found. Never reconstruct rows."""
    path = Path(STORE_PATH if path is None else path)
    if not path.is_file():
        return {"status": "not_found"}
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return {"status": "not_found"}

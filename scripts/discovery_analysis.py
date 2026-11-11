#!/usr/bin/env python3
"""Ticket 07 discovery analysis: render and cluster every false accept.

Joins discovery.jsonl replies to human status via mapping_working.json LOCAL ONLY
(labels never leave this machine). A false accept is a human-bad crop the model
called good. Every false accept is rendered on a contact sheet with the model's
own account (seen_class, reason, confidence, checklist); clusters are keyed on the
normalized seen_class self-report and their counts printed.

Discovery reports no rate — only the error-analysis counts the ticket requires.
"""
import argparse
import csv
import json
import re
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import pipeline

REPO = Path(__file__).resolve().parent.parent
BASE = DISCOVERY = MAPPING = DEFINITION = SHEET_DIR = DETAILS = CATEGORY_CSV = None

COLS, ROWS = 3, 4
TILE_W, IMG_H, CAP_H = 400, 300, 150
TILE_H = IMG_H + CAP_H


def configure(ctx):
    global BASE, DISCOVERY, MAPPING, DEFINITION, SHEET_DIR, DETAILS, CATEGORY_CSV
    BASE = ctx.out_dir
    DISCOVERY = BASE / "discovery.jsonl"
    MAPPING = BASE / "mapping_working.json"  # LOCAL ONLY, never sent to the server
    DEFINITION = ctx.definition_file
    SHEET_DIR = BASE / "inspect" / "discovery-fa"
    DETAILS = BASE / "discovery_false_accepts.json"
    CATEGORY_CSV = BASE / "discovery_false_accepts_by_category.csv"


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def normalize_seen(value):
    if value is None:
        return "(null)"
    return re.sub(r"\s+", " ", str(value).strip().lower()) or "(empty)"


def render_sheet(items, sheet_path, base):
    sheet = Image.new("RGB", (COLS * TILE_W, ROWS * TILE_H), "white")
    draw = ImageDraw.Draw(sheet)
    f_small, f_bold = font(15), font(17)
    for idx, item in enumerate(items):
        cx, cy = (idx % COLS) * TILE_W, (idx // COLS) * TILE_H
        draw.rectangle([cx, cy, cx + TILE_W - 1, cy + TILE_H - 1], outline="black")
        with Image.open(base / item["file"]) as img:
            img = img.convert("RGB")
            img.thumbnail((TILE_W - 10, IMG_H - 10), Image.LANCZOS)
            sheet.paste(img, (cx + (TILE_W - img.width) // 2,
                              cy + (IMG_H - img.height) // 2))
        y = cy + IMG_H + 4
        draw.text((cx + 6, y), f"{item['crop_id']}  conf={item['confidence']}", fill="black", font=f_bold)
        y += 22
        draw.text((cx + 6, y), f"saw: {item['seen_class']}", fill="darkred", font=f_small)
        y += 20
        for line in textwrap.wrap(item["reason"] or "(no reason)", width=50)[:3]:
            draw.text((cx + 6, y), line, fill="black", font=f_small)
            y += 18
        cl = item["checklist"] or {}
        summary = " ".join(f"{k}={v}" for k, v in cl.items())
        draw.text((cx + 6, cy + TILE_H - 22), summary[:90], fill="gray", font=f_small)
        item["sheet"] = sheet_path.name
        item["tile"] = idx + 1
    sheet.save(sheet_path, quality=92)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    args = ap.parse_args(argv)
    configure(pipeline.context_from_args(args))

    status = {e["crop_id"]: e["status"] for e in json.loads(MAPPING.read_text())["entries"]}
    rows = []
    with open(DISCOVERY) as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    if len(rows) != len(status) or len({r["crop_id"] for r in rows}) != len(status):
        sys.exit(f"FATAL: discovery log has {len(rows)} rows, "
                 f"expected {len(status)} unique crops")

    invalid, false_accepts = [], []
    for r in rows:
        try:
            reply = json.loads(r["raw"])
        except (ValueError, TypeError):
            invalid.append(r["crop_id"])
            continue
        if status[r["crop_id"]] == "bad" and reply.get("verdict") == "good":
            false_accepts.append({
                "crop_id": r["crop_id"],
                "file": r["file"],
                "seen_class": reply.get("seen_class"),
                "reason": reply.get("reason"),
                "confidence": reply.get("confidence"),
                "checklist": reply.get("checklist"),
                "prompt_sha256": r["prompt_sha256"],
            })

    print(f"Discovery records: {len(rows)}; unparseable replies: {len(invalid)} {invalid}")
    if invalid:
        sys.exit(f"FATAL: {len(invalid)} unparseable replies in discovery.jsonl "
                 f"{invalid}; zero invalid JSON is tolerated. Halting and "
                 "reporting, never skipping.")
    print(f"False accepts (human bad, model good): {len(false_accepts)}")

    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    false_accepts.sort(key=lambda x: (normalize_seen(x["seen_class"]), x["crop_id"]))
    per_sheet = COLS * ROWS
    for start in range(0, len(false_accepts), per_sheet):
        chunk = false_accepts[start:start + per_sheet]
        sheet_path = SHEET_DIR / f"sheet-{start // per_sheet + 1:02d}.jpg"
        render_sheet(chunk, sheet_path, BASE)
        print(f"Rendered {len(chunk)} false accepts -> {sheet_path.relative_to(BASE)}")

    clusters = defaultdict(list)
    for item in false_accepts:
        clusters[normalize_seen(item["seen_class"])].append(item["crop_id"])

    definition = DEFINITION.read_text()
    m = re.search(r"confusable:\s*\[([^\]]+)\]", definition)
    confusable = [c.strip() for c in m.group(1).split(",")] if m else []
    print(f"\nDefinition confusable list: {', '.join(confusable)}")
    print("\nFalse-accept clusters (model self-report, not ground truth):")
    with open(CATEGORY_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["category_seen_class", "count", "crop_ids"])
        for category, ids in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print(f"  {category}: {len(ids)}  [{', '.join(ids)}]")
            writer.writerow([category, len(ids), " ".join(ids)])

    DETAILS.write_text(json.dumps({
        "source": "discovery.jsonl",
        "label_source": "mapping_working.json (local only)",
        "n_records": len(rows),
        "n_invalid_json": len(invalid),
        "invalid_json_crop_ids": invalid,
        "n_false_accepts": len(false_accepts),
        "clusters": {k: len(v) for k, v in clusters.items()},
        "definition_confusable": confusable,
        "false_accepts": false_accepts,
    }, indent=2) + "\n")
    print(f"\nDetails: {DETAILS.relative_to(BASE)}\nCategories: {CATEGORY_CSV.relative_to(BASE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
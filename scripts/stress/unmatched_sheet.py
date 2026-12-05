"""Build the adjudication kit for the 392 boxes the VLM drew that no human boxed.

Why: RESULTS.md section 5 says precision is understated, not proven. 392 of the
879 proposals in the person stress test matched no human box - but the reference
is not frame-complete, so an unmatched box is UNKNOWN, not wrong. The only way
to close it is to look at them. 392 is too many to trust unaided, hence a
40-crop sample and a decision rule.

What this writes, into reports/stress/person/unmatched/:

    u01.jpg .. u392.jpg     one clean crop each: the box padded ~10% of its
                            longer side, extended to a SQUARE so nothing is
                            squashed, resized to 160x160. Nothing is drawn on
                            the crop - the box is in unmatched.json, not the
                            picture, so the eye is not led.
    unmatched_sheet_NN.png  12 crops per sheet (6 per row), index printed
                            under each crop
    unmatched.json          index -> image, box, best IoU, page
    unmatched_answers.csv   one row per crop, blank label column, to fill in
    README.md               how to judge, and the decision rule

Usage:
    python scripts/stress/unmatched_sheet.py
    python scripts/stress/unmatched_sheet.py --score unmatched_answers.csv

Scoring is CPU-only and reads the source JPEGs once each, so it is safe to run
alongside annotate_full.
"""

import argparse
import csv
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "annotation"))

from vlm import DATASETS, iou, read_jsonl  # noqa: E402

DATASET = "person_rawp23_all_20261113_210759"
RESULTS = os.path.join("reports", "stress", "person")
SRC = os.path.join(RESULTS, "top20_u2.jsonl")
OUT = os.path.join(RESULTS, "unmatched")

CROP = 160          # final crop size, px
MARGIN = 0.10       # padding, as a fraction of the box's longer side
COLS = 6            # crops per row
PER_SHEET = 12      # crops per contact sheet -> 2 rows
SAMPLE_STRIDE = 10  # the 40-crop sample: u01, u11, u21, ... u391
LABELS = ("real_person", "not_person", "unusable")


def human_boxes(entry):
    return [b["box_xyxy"] for b in entry["boxes"]
            if b.get("drawn") and b.get("status") == "good"]


def collect(base, src):
    """Every proposal whose best IoU against any human box is < 0.5, in order."""
    ann = {e["image"]: e for e in json.load(
        open(os.path.join(base, "annotations.json"), encoding="utf-8"))}
    out = []
    for rec in read_jsonl(src):
        human = human_boxes(ann[rec["image"]])
        for b in rec["boxes"]:
            box = [float(v) for v in b["box"]]
            best = max([iou(box, g) for g in human] or [0.0])
            if best < 0.5:
                out.append({"image": rec["image"], "box": box,
                            "best_iou": round(best, 4)})
    return out


def square_crop(src, box):
    """Pad ~10%, extend to a square, clip to the frame. Never squashes."""
    W, H = src.size
    x0, y0, x1, y1 = box
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    side = max(w, h) * (1.0 + 2.0 * MARGIN)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0

    lo_x, lo_y = cx - side / 2.0, cy - side / 2.0
    # Clip the square to the frame, then paste it back onto a square canvas so
    # the padding stays padding instead of shrinking the square.
    cx0, cy0 = max(0.0, lo_x), max(0.0, lo_y)
    cx1, cy1 = min(float(W), lo_x + side), min(float(H), lo_y + side)
    piece = src.crop((int(round(cx0)), int(round(cy0)),
                      int(round(cx1)), int(round(cy1))))
    canvas = Image.new("RGB", (CROP, CROP), (0, 0, 0))
    s = CROP / side
    pw, ph = max(1, int(round(piece.width * s))), max(1, int(round(piece.height * s)))
    piece = piece.resize((pw, ph), Image.LANCZOS)
    canvas.paste(piece, (int(round((cx0 - lo_x) * s)),
                         int(round((cy0 - lo_y) * s))))
    return canvas


def fonts():
    try:
        return (ImageFont.truetype("arialbd.ttf", 17),
                ImageFont.truetype("arial.ttf", 13))
    except Exception:
        f = ImageFont.load_default()
        return f, f


def render_sheet(page, items, out):
    """12 crops, 6 per row, index under each crop. Light bg: easiest to judge."""
    bold, small = fonts()
    gap, margin, header = 14, 24, 40
    cell_w, crop_h = CROP, CROP
    rows = (len(items) + COLS - 1) // COLS
    cell_h = crop_h + 30
    width = margin * 2 + COLS * cell_w + (COLS - 1) * gap
    height = header + rows * cell_h + (rows - 1) * gap + margin
    sheet = Image.new("RGB", (width, height), (250, 250, 250))
    d = ImageDraw.Draw(sheet)
    d.text((margin, 14), "Unmatched proposals  -  page %02d  -  %d crops"
           % (page, len(items)), fill=(20, 20, 24), font=bold)

    for i, it in enumerate(items):
        r, c = divmod(i, COLS)
        ox = margin + c * (cell_w + gap)
        oy = header + r * (cell_h + gap)
        sheet.paste(it["crop"], (ox, oy))
        d.rectangle([ox - 1, oy - 1, ox + crop_h, oy + crop_h],
                    outline=(205, 205, 210))
        label = it["index"]
        d.text((ox + (crop_h - d.textlength(label, font=bold)) / 2, oy + crop_h + 4),
               label, fill=(20, 20, 24), font=bold)
        sub = "iou %.2f" % it["best_iou"]
        d.text((ox + (crop_h - d.textlength(sub, font=small)) / 2, oy + crop_h + 21),
               sub, fill=(120, 120, 128), font=small)
    sheet.save(os.path.join(out, "unmatched_sheet_%02d.png" % page))


def score(csv_path, props_true, n_props, n_unmatched):
    """Apply the decision rule to a filled-in answers CSV."""
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    tallies, bad = {}, []
    for r in rows:
        v = (r.get("label") or "").strip()
        if not v:
            continue
        if v not in LABELS:
            bad.append((r.get("index"), v))
            continue
        tallies[v] = tallies.get(v, 0) + 1
    if bad:
        print("ignoring %d unrecognised label(s): %s"
              % (len(bad), ", ".join("%s=%r" % b for b in bad[:5])))

    real = tallies.get("real_person", 0)
    notp = tallies.get("not_person", 0)
    unus = tallies.get("unusable", 0)
    answered = real + notp + unus
    decidable = real + notp
    if decidable == 0:
        print("nothing scored yet")
        return
    frac = real / decidable
    implied = (props_true + frac * n_unmatched) / n_props
    print("answered            %d / %d" % (answered, len(rows)))
    print("  real_person       %d" % real)
    print("  not_person        %d" % notp)
    print("  unusable          %d  (%.1f%% - excluded from the fraction)"
          % (unus, 100.0 * unus / max(1, answered)))
    print("real-person share   %.1f%% of %d decidable crops" % (100 * frac, decidable))
    print("implied precision   %.1f%%  = (%d + %.1f) / %d"
          % (100 * implied, props_true, frac * n_unmatched, n_props))
    if frac >= 0.70:
        print("VERDICT: usable - >=70% real implies precision >=85%")
    elif frac < 0.40:
        print("VERDICT: not usable - <40% real")
    else:
        print("VERDICT: inconclusive (40-70%) - read the %d remaining crops"
              % (len(rows) - answered))


def write_readme(out, n_crops, pages, props_true, n_props, n_unmatched, sample_n):
    cur = "%.1f%%" % (100.0 * props_true / n_props)
    at70 = "%.1f%%" % (100.0 * (props_true + 0.70 * n_unmatched) / n_props)
    at40 = "%.1f%%" % (100.0 * (props_true + 0.40 * n_unmatched) / n_props)
    text = """# Unmatched proposals - adjudication kit

{nm} boxes the VLM drew in the 20 densest person frames that matched **no** human
box (best IoU < 0.5). The reference is not frame-complete, so these are
**unknown**, not wrong - this kit exists to find out which.

- `u01.jpg .. u{n:03d}.jpg` - clean crops, box padded ~10%, squared, 160x160.
  Nothing drawn on them on purpose: the box is in `unmatched.json`, not the picture.
- `unmatched_sheet_01..{p:02d}.png` - {per} per sheet, {cols} per row, index under each crop
- `unmatched.json` - index -> image, box, best IoU, page
- `unmatched_answers.csv` - fill this in
- `README.md` - this file

## How to judge

Fill the `label` column with exactly one of:

| label | means |
|---|---|
| `real_person` | a person is there. The human reference simply never boxed it. |
| `not_person` | not a person: machine, cone, shadow, reflection, double-box of a person already counted, ground texture. |
| `unusable` | cannot tell: too small, too blurred, too occluded. Excluded from the fraction. |

Judge the crop, not the intent. A person in the padding but not near the centre
still counts as `real_person` - the box is loose, not wrong.

Rows with `sample=1` are a {sn}-crop stratified sample (u01, u11, u21, ... u{last}). Do those
first; they are enough for the call.

## Decision rule

Precision today is {pt}/{np} = {cur} on boxes that did match, and unknown on the
{n}, which are the only unknown left.

    precision = ({pt} + real_share * {n}) / {np}

| real-person share of the sample | implied precision | call |
|---|---|---|
| **>= 70%** | **{p70}** | **usable** - precision clears 85% |
| 40-70% | {p40} - {p70} | inconclusive, read the rest |
| < 40% | < {p40} | not usable |

The 85% line sits at about 66% real, so 70% is the conservative threshold.

`unusable` crops are dropped from the denominator and reported separately as a
caveat: if they are a large share, the sample is not telling you much.

## Score it

    python scripts/stress/unmatched_sheet.py --score \\
        reports/stress/person/unmatched/unmatched_answers.csv
""".format(nm=n_unmatched, n=n_unmatched, pt=props_true, np=n_props, cur=cur,
           p70=at70, p40=at40, per=PER_SHEET, cols=COLS, sn=sample_n, p=pages,
           last=(n_crops - 1) // SAMPLE_STRIDE * SAMPLE_STRIDE + 1)
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=DATASET)
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--score", default="",
                    help="path to a filled-in unmatched_answers.csv")
    args = ap.parse_args()

    base = os.path.join(DATASETS, args.dataset)
    out = os.path.abspath(args.out)

    props_true = n_props = 0
    for rec in read_jsonl(args.src):
        props_true += rec["props_true"]
        n_props += rec["n_props"]

    if args.score:
        rows = list(csv.DictReader(open(args.score, encoding="utf-8")))
        score(args.score, props_true, n_props, len(rows))
        return

    os.makedirs(out, exist_ok=True)
    items = collect(base, args.src)
    print("unmatched: %d  (of %d proposals, %d true positives)"
          % (len(items), n_props, props_true))

    # Group by image so each 21 MP JPEG is decoded once, not once per crop.
    order = {}
    for rec in read_jsonl(args.src):
        order[rec["image"]] = [i for i, it in enumerate(items)
                               if it["image"] == rec["image"]]
    crops, skipped = {}, []
    for image, idxs in order.items():
        if not idxs:
            continue
        src = Image.open(os.path.join(base, image)).convert("RGB")
        for i in idxs:
            it = items[i]
            x0, y0, x1, y1 = it["box"]
            if x1 <= x0 or y1 <= y0:
                skipped.append(it["image"])
                continue
            crops[i] = square_crop(src, it["box"])
        src.close()
        print("   %-46s %3d crops" % (os.path.basename(image)[:46], len(idxs)))

    if skipped:
        print("WARNING: %d degenerate box(es) skipped: %s"
              % (len(skipped), skipped[:3]))

    key, cells = {}, []
    for i, it in enumerate(items, 1):
        if i - 1 not in crops:
            continue
        index = "u%02d" % i
        page = (i - 1) // PER_SHEET + 1
        crop = crops[i - 1]
        crop.save(os.path.join(out, index + ".jpg"), quality=95)
        key[index] = {"image": it["image"],
                      "box": [round(v, 1) for v in it["box"]],
                      "best_iou": it["best_iou"], "page": page}
        cells.append({"index": index, "crop": crop, "best_iou": it["best_iou"]})

    pages = 0
    for start in range(0, len(cells), PER_SHEET):
        pages += 1
        render_sheet(pages, cells[start:start + PER_SHEET], out)

    with open(os.path.join(out, "unmatched.json"), "w", encoding="utf-8") as f:
        json.dump(key, f, indent=1)

    with open(os.path.join(out, "unmatched_answers.csv"), "w", encoding="utf-8",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["index", "label", "sample", "notes"])
        for i in range(1, len(cells) + 1):
            w.writerow(["u%02d" % i, "", 1 if (i - 1) % SAMPLE_STRIDE == 0 else 0, ""])

    sample_n = sum(1 for i in range(len(cells)) if i % SAMPLE_STRIDE == 0)
    write_readme(out, len(cells), pages, props_true, n_props, len(cells), sample_n)

    print("\ncrops   %d  -> %s" % (len(cells), os.path.join(out, "u01.jpg")))
    print("sheets  %d  -> unmatched_sheet_01..%02d.png" % (pages, pages))
    print("index      -> unmatched.json")
    print("fill in    -> unmatched_answers.csv  (%d-crop sample flagged)" % sample_n)
    print("score with -> python scripts/stress/unmatched_sheet.py --score %s"
          % os.path.join(out, "unmatched_answers.csv"))


if __name__ == "__main__":
    main()

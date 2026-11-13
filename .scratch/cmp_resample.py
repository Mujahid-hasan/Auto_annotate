import json
import os
from collections import Counter

R = r"G:\Project\Insite\Auto_annotate\reports\annotation\telehandler"


def load(p):
    out = []
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


base = [r for r in load(os.path.join(R, "raw_class_test20.jsonl"))
        if r["config"] == "s1024u2"]
rs = load(os.path.join(R, "raw_resample.jsonl"))
common = set(r["image"] for r in base) & set(r["image"] for r in rs)
print("resampler comparison, s1024u2 config, same %d frames" % len(common))
print("%-10s %14s %10s %10s" % ("resampler", "recall", "proposals", "unmatched"))


def agg(rows, label):
    sel = [r for r in rows if r["image"] in common]
    if not sel:
        print("%-10s (no rows)" % label)
        return
    g = sum(r["n_good"] for r in sel)
    f = sum(r["n_good_found"] for r in sel)
    pr = sum(r["n_pred"] for r in sel)
    dm = sum(r["n_det_missed"] for r in sel)
    dmf = sum(r["n_det_missed_found"] for r in sel)
    print("%-10s %6d/%-7d %10d %9.1f%%   det-miss %d/%d"
          % (label, f, g, pr, 100 * (pr - f) / pr if pr else 0, dmf, dm))


agg(base, "LANCZOS")
for tag in ("bicubic", "nearest"):
    agg([r for r in rs if r.get("tag") == tag], tag.upper())

print()
print("per-frame, LANCZOS vs BICUBIC vs NEAREST (good boxes found):")
for im in sorted(common):
    bm = next((r for r in base if r["image"] == im), None)
    cm = next((r for r in rs if r["image"] == im and r.get("tag") == "bicubic"), None)
    nm = next((r for r in rs if r["image"] == im and r.get("tag") == "nearest"), None)
    g = bm["n_good"] if bm else 0
    print("  %-44s good=%d  L=%s  B=%s  N=%s"
          % (os.path.basename(im)[:44], g,
             bm["n_good_found"] if bm else "-",
             cm["n_good_found"] if cm else "-",
             nm["n_good_found"] if nm else "-"))

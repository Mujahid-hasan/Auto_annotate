"""Aggregate the 20-frame class test into a results table."""
import json
import os
import sys
from collections import Counter

REPO = r"G:\Project\Insite\Auto_annotate"
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    REPO, "reports", "annotation", "telehandler", "raw_class_test20.jsonl")
rows = []
for line in open(path, encoding="utf-8"):
    line = line.strip()
    if line:
        rows.append(json.loads(line))

order = ["whole", "s2048", "s1024u2"]
print("frames in test: %d" % len({r["image"] for r in rows}))
print()
print("%-10s %7s %10s %10s %8s %8s %10s %10s %9s"
      % ("config", "frames", "recall", "det-miss", "proposals", "unmatched",
         "req/frame", "tok/frame", "sec/frame"))
for cfg in order:
    sel = [r for r in rows if r["config"] == cfg]
    if not sel:
        continue
    g = sum(r["n_good"] for r in sel)
    f = sum(r["n_good_found"] for r in sel)
    dm = sum(r["n_det_missed"] for r in sel)
    dmf = sum(r["n_det_missed_found"] for r in sel)
    pr = sum(r["n_pred"] for r in sel)
    nb = sum(r["n_on_bad"] for r in sel)
    fp = sum(r["n_pure_fp"] for r in sel)
    req = sum(r["requests"] for r in sel) / len(sel)
    tok = sum(r["prompt_tokens"] for r in sel) / len(sel)
    print("%-10s %7d %4d/%-4d %4d/%-4d %8.1f %7.1f%% %10.1f %10.0f %9s"
          % (cfg, len(sel), f, g, dmf, dm, pr / len(sel),
             100 * (pr - f) / pr if pr else 0, req, tok, "-"))
    print("           unmatched breakdown: on human-'bad' %d, pure FP %d, of %d proposals"
          % (nb, fp, pr))

print()
print("=== per-frame recall by config (human-good found / total) ===")
imgs = sorted({r["image"] for r in rows})
print("%-46s %-8s %-9s %-9s" % ("frame", "good", "whole", "s2048"))
for im in imgs:
    per = {r["config"]: r for r in rows if r["image"] == im}
    g = list(per.values())[0]["n_good"]
    w = per.get("whole")
    s = per.get("s2048")
    print("%-46s %-8d %-9s %-9s"
          % (os.path.basename(im)[:46], g,
             ("%d/%d" % (w["n_good_found"], g)) if w else "-",
             ("%d/%d" % (s["n_good_found"], g)) if s else "-"))

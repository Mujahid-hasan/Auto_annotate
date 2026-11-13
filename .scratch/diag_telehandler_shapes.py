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


def norm(s):
    return (s or "").strip().lower().replace(" ", "_")


rows = load(os.path.join(R, "raw_verification.jsonl"))


def stats(vals, label):
    if not vals:
        print("  %-26s (none)" % label)
        return
    v = sorted(vals)
    print("  %-26s n=%3d  p10=%6.2f p50=%6.2f p90=%6.2f"
          % (label, len(v), v[int(len(v) * .1)], v[len(v) // 2], v[int(len(v) * .9)]))


for cfg in ("s2048", "s1024u2"):
    sel = [r for r in rows if r["config"] == cfg]
    print("=" * 78)
    print(cfg)
    good = [r for r in sel if r["truth"] == "good"]
    fa = [r for r in sel if r["truth"] != "good"
          and norm(r.get("label")) == "telehandler"]
    print("  box aspect ratio (long/short side):")
    stats([max(r["box"][2] - r["box"][0], r["box"][3] - r["box"][1]) /
           max(1, min(r["box"][2] - r["box"][0], r["box"][3] - r["box"][1]))
           for r in good], "human-good telehandlers")
    stats([max(r["box"][2] - r["box"][0], r["box"][3] - r["box"][1]) /
           max(1, min(r["box"][2] - r["box"][0], r["box"][3] - r["box"][1]))
           for r in fa], "false accepts")
    print("  crop short side in px (what the verifier actually saw):")
    stats([min(r["crop"]) for r in good], "human-good telehandlers")
    stats([min(r["crop"]) for r in fa], "false accepts")
    print("  longest side:")
    stats([max(r["crop"]) for r in good], "human-good telehandlers")
    stats([max(r["crop"]) for r in fa], "false accepts")
    print()

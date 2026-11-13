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


rows = load(os.path.join(R, "raw_verification.jsonl"))


def norm(s):
    return (s or "").strip().lower().replace(" ", "_")


for cfg in ("s2048", "s1024u2"):
    sel = [r for r in rows if r["config"] == cfg]
    if not sel:
        continue
    print("=" * 78)
    print(cfg, " proposals:", len(sel))
    truth = Counter(r["truth"] for r in sel)
    print("  truth:", dict(truth))
    acc = [r for r in sel if norm(r.get("label")) == "telehandler"]
    print("  accepted as telehandler: %d" % len(acc))
    print("    of which truth=good : %d" % sum(1 for r in acc if r["truth"] == "good"))
    print("    of which truth=bad  : %d" % sum(1 for r in acc if r["truth"] == "bad"))
    print("    of which truth=unlab: %d" % sum(1 for r in acc if r["truth"] == "unlab"))
    print("  precision of accepted: %.1f%%   false-accept: %.1f%%"
          % (100 * sum(1 for r in acc if r["truth"] == "good") / max(1, len(acc)),
             100 * sum(1 for r in acc if r["truth"] != "good") / max(1, len(acc))))
    g = [r for r in sel if r["truth"] == "good"]
    ga = [r for r in g if norm(r.get("label")) == "telehandler"]
    print("  RETENTION: %d of %d true telehandlers kept (%.1f%%)"
          % (len(ga), len(g), 100 * len(ga) / max(1, len(g))))
    print()
    print("  what the forced choice said, by truth:")
    for t in ("good", "unlab"):
        s = [r for r in sel if r["truth"] == t]
        c = Counter(norm(r.get("label")) for r in s)
        print("    truth=%-6s n=%3d  %s" % (t, len(s), c.most_common(6)))
    print()
    print("  confidence of the false accepts (truth!=good, labelled telehandler):")
    fa = [r for r in acc if r["truth"] != "good"]
    cf = Counter(round(r.get("confidence") or 0, 1) for r in fa)
    print("    ", sorted(cf.items()))
    print("  sample reasons:")
    for r in fa[:6]:
        print("     - %s" % (r.get("reason") or "")[:88])
    print()

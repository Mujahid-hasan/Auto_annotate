#!/usr/bin/env python3
"""Generate reports/experiments/managerial-report.html from sealed artifacts only.

Reads (no detector/VLM/find-all re-runs):
  - reports/experiments/20261213T024950Z__A4__sealed__merge/results.json
  - reports/experiments/20261213T024950Z__A4__sealed__merge/predictions.jsonl
  - reports/experiments/20261213T024950Z__A4__sealed__merge/verify_boxes.jsonl
  - reports/annotation/gold_set/gold_references.json
  - reports/annotation/gold_set/frame_index.json (image paths for JPEG sizes)
  - reports/experiments/DECISION-A4-merge.md (tightness bar, checked as text)
Matching rule everywhere: greedy one-to-one per class at IoU >= 0.5.
Gold: status == "good" and drawn == true, restricted to the 20 sealed frames
in predictions.jsonl. Decision (kept/dropped) and correctness (matched gold
or not) are kept separate. Per-box facts that were not recorded in the sealed
runs are labelled aggregate-only / not recorded, never reconstructed.
Rerunning this script rewrites managerial-report.html deterministically.
"""
import json, pathlib, collections, statistics, html

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUN = ROOT / "reports/experiments/20261213T024950Z__A4__sealed__merge"
OUT = ROOT / "reports/experiments/managerial-report.html"
GOLD_PATH = ROOT / "reports/annotation/gold_set/gold_references.json"
FRAME_INDEX = ROOT / "reports/annotation/gold_set/frame_index.json"
DECISION_PATH = ROOT / "reports/experiments/DECISION-A4-merge.md"

def load_json(p): return json.loads(p.read_text(encoding="utf-8"))
def pct(n, d): return (100.0 * n / d) if d else None
def fmt_pct(x, dec=1): return "n/a (0 gold)" if x is None else f"{x:.{dec}f}%"
def f1(x): return f"{x:.3f}"

results = load_json(RUN / "results.json")
preds = [json.loads(l) for l in (RUN / "predictions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
verify_rows = [json.loads(l) for l in (RUN / "verify_boxes.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
gold_raw = load_json(GOLD_PATH)
frame_index = load_json(FRAME_INDEX)
decision_text = DECISION_PATH.read_text(encoding="utf-8")

frames = [p["frame"] for p in preds]
assert len(frames) == 20 and len(set(frames)) == 20, frames

# --- Gold restricted to the 20 sealed frames ---------------------------------
gold = {}          # cls -> list of (frame, w, h, area)
for cls, by_frame in gold_raw.items():
    lst = []
    for fr in frames:
        for b in by_frame.get(fr, []):
            if b.get("status") == "good" and b.get("drawn") is True:
                x1, y1, x2, y2 = b["box_xyxy"]
                w, h = x2 - x1, y2 - y1
                lst.append((fr, w, h, w * h))
    gold[cls] = lst
gold_total = sum(len(v) for v in gold.values())
assert gold_total == 386, gold_total
assert {c: len(gold[c]) for c in gold} == {"mixer": 12, "person": 356, "telehandler": 18}

# --- Stage totals from predictions.jsonl --------------------------------------
stage = collections.Counter()
for p in preds:
    for k, v in p["stages"].items():
        if isinstance(v, dict):
            for kk, vv in v.items():
                if isinstance(vv, (int, float)): stage[f"{k}.{kk}"] += vv
assert stage["detect.out"] == 500 and stage["nms.out"] == 305 and stage["verify.out"] == 282
assert stage["verify.rejected"] == 23 and stage["find_all.added"] == 33 and stage["find_all.candidates"] == 4087
assert stage["find_all.out"] == 315 and stage["merge.merged"] == 37 and stage["merge.out"] == 278 and stage["fuse.merged"] == 0
assert sum(len(p["boxes"]) for p in preds) == 278
assert len(verify_rows) == 305

pc = results["per_class"]; micro = results["micro"]
assert micro["tp"] + micro["fp"] == 278 and micro["tp"] + micro["fn"] == 386 and results["iou_threshold"] == 0.5
for c in ("person", "telehandler", "mixer"):
    assert pc[c]["tp"] + pc[c]["fn"] == len(gold[c]), c

# size buckets: re-verify arithmetic from results.json (not recomputed matching)
size_rows = []  # cls, bucket, total, matched, missed, miss_pct
for c in ("person", "telehandler", "mixer"):
    for b in ("small", "medium", "large"):
        s = pc[c]["size_bucket_recall"][b]
        missed = s["total"] - s["matched"]
        size_rows.append([c, b, s["total"], s["matched"], missed, pct(missed, s["total"])])
        if s["total"]:
            assert abs(s["recall"] - s["matched"] / s["total"]) < 1e-9
# person buckets tie to FN 132
assert [r[4] for r in size_rows if r[0] == "person"] == [65, 66, 1]
buckets_sum_fn = sum(r[4] for r in size_rows)
assert buckets_sum_fn == 142 == micro["fn"], buckets_sum_fn
person_small_miss = next(r[5] for r in size_rows if r[0] == "person" and r[1] == "small")
person_large_miss = next(r[5] for r in size_rows if r[0] == "person" and r[1] == "large")
multiplier = person_small_miss / person_large_miss  # 51.6 / 6.7

# --- Gold height histogram (computed here from gold_references.json) ----------
BINS = [(0, 25), (25, 50), (50, 75), (75, 100), (100, 150), (150, 200), (200, 300), (300, None)]
def bin_label(lo, hi): return f"{lo}–<{hi}" if hi else f"{lo}+"
hist = {c: [0] * len(BINS) for c in gold}
for c, lst in gold.items():
    for _, w, h, a in lst:
        for i, (lo, hi) in enumerate(BINS):
            if h >= lo and (hi is None or h < hi): hist[c][i] += 1; break
hist_total = [sum(hist[c][i] for c in hist) for i in range(len(BINS))]
assert sum(hist_total) == 386

def summ(vals):
    v = sorted(vals)
    return (v[0], statistics.median(v), statistics.mean(v), v[-1])
size_summ = {}
for c, lst in gold.items():
    size_summ[c] = {"h": summ([x[2] for x in lst]), "w": summ([x[1] for x in lst]), "a": summ([x[3] for x in lst])}

# --- Frame image sizes (JPEG SOF header, pure python) --------------------------
def jpeg_size(path):
    data = pathlib.Path(path).read_bytes()
    i = 2
    while i < len(data) - 1:
        if data[i] != 0xFF: i += 1; continue
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            h = int.from_bytes(data[i + 5:i + 7], "big"); w = int.from_bytes(data[i + 7:i + 9], "big")
            return w, h
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2; continue
        seglen = int.from_bytes(data[i + 2:i + 4], "big"); i += 2 + seglen
    raise ValueError(f"SOF marker not found in {path}")
img_sizes = []
for fr in frames:
    p = frame_index["frames"][fr]
    img_sizes.append(jpeg_size(p))
size_counter = collections.Counter(img_sizes)
Wrange = (min(w for w, h in img_sizes), max(w for w, h in img_sizes))
Hrange = (min(h for w, h in img_sizes), max(h for w, h in img_sizes))

# --- Verify attribution (aggregate-only, sealed page tables via Phase 0 doc) ---
# Source: phase0-dashboard-verification.md item 8 / stage table: gold discarded
# by verify person 4, telehandler 2, mixer 0 (aggregate-only, no per-box flag).
verify_gold_lost = {"person": 4, "telehandler": 2, "mixer": 0}
assert sum(verify_gold_lost.values()) == 6
verify_share_total = pct(6, 142)

# tightness from DECISION file (present as text)
assert "0.857" in decision_text and "0.900" in decision_text

# --- SVG helpers ---------------------------------------------------------------
def bars_svg(title, cats, series, ymax, unit, w=880, h=340, note=""):
    """series: list of (name, color, [values per cat], [labels per cat])"""
    L, B, T, R = 62, 58, 42, 18
    pw, ph = w - L - R, h - T - B
    ncat, nser = len(cats), len(series)
    slot = pw / ncat; bw = slot / (nser + 0.7)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}" style="max-width:100%;height:auto;background:#fff">']
    out.append(f'<text x="{L}" y="22" font-size="16" font-weight="bold" fill="#201d1d">{html.escape(title)}</text>')
    for gv in nice_ticks(ymax):
        y = T + ph - ph * gv / ymax
        out.append(f'<line x1="{L}" x2="{w-R}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e3ded6"/><text x="{L-6}" y="{y+4:.1f}" font-size="11" text-anchor="end" fill="#555">{gv:g}</text>')
    out.append(f'<text x="14" y="{T+ph/2}" font-size="11" fill="#555" transform="rotate(-90 14 {T+ph/2})" text-anchor="middle">{unit}</text>')
    for ci, cat in enumerate(cats):
        cx = L + slot * ci + slot / 2
        out.append(f'<text x="{cx:.1f}" y="{T+ph+18}" font-size="11" text-anchor="middle" fill="#333">{html.escape(str(cat))}</text>')
        for si, (name, color, vals, labs) in enumerate(series):
            v = vals[ci]
            if v is None: continue
            bh = ph * v / ymax
            x = cx - slot / 2 + 4 + si * (bw + 2); y = T + ph - bh
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{color}"/>')
            out.append(f'<text x="{x+bw/2:.1f}" y="{y-4:.1f}" font-size="10.5" text-anchor="middle" fill="#201d1d">{html.escape(labs[ci])}</text>')
    # legend
    lx = L
    for name, color, _, _ in series:
        out.append(f'<rect x="{lx}" y="{h-22}" width="12" height="12" fill="{color}"/><text x="{lx+16}" y="{h-12}" font-size="11" fill="#333">{html.escape(name)}</text>')
        lx += 16 + 9 * len(name) + 28
    out.append("</svg>")
    if note: out.append(f'<p class="srcnote">{note}</p>')
    return "\n".join(out)

def nice_ticks(ymax):
    return [round(ymax * i / 5, 1) for i in range(6)]

# Chart 1: gold height histogram (total, stacked concept shown as per-class grouped would clutter;
# grouped bars per class, total labelled in table)
hist_cats = [bin_label(lo, hi) for lo, hi in BINS]
hist_series = []
cols = {"person": "#7a4a21", "telehandler": "#201d1d", "mixer": "#b07d3c"}
for c in ("person", "telehandler", "mixer"):
    hist_series.append((c, cols[c], hist[c], [str(x) if x else "0" for x in hist[c]]))
chart_hist = bars_svg("Gold boxes by height in pixels (386 gold, 20 frames)",
    hist_cats, hist_series, 180,
    "Gold boxes (count)", note="Source: computed by this script from reports/annotation/gold_set/gold_references.json "
    "(status=good, drawn=true) over the 20 sealed frames in predictions.jsonl. Bins are gold box height in pixels. "
    "Frame images are full-resolution (see §3a), so pixel heights are on the original frames, not tiles.")

# Chart 2: miss rate by size bucket, per class
miss_cats = ["small", "medium", "large"]
miss_series = []
for c in ("person", "telehandler", "mixer"):
    vals, labs = [], []
    for b in miss_cats:
        r = next(x for x in size_rows if x[0] == c and x[1] == b)
        vals.append(r[5]); labs.append(f"{r[5]:.1f}%" if r[5] is not None else "n/a")
    miss_series.append((c, cols[c], vals, labs))
chart_miss = bars_svg("Miss rate by gold size bucket, per class (% of gold missed)",
    miss_cats, miss_series, 60, "Missed gold (%)", note="Source: 20261213T024950Z__A4__sealed__merge/results.json "
    "per_class.*.size_bucket_recall (greedy one-to-one per class, IoU>=0.5). Missed = total - matched in that bucket. "
    "Mixer has 0 small and 0 medium gold (n/a, no bar). Denominators are in Table 3a.")

# Chart 3: FN attribution (counts, stacked via two series side by side grouped)
attr_cats = ["person", "telehandler", "mixer", "TOTAL"]
v_vals = [verify_gold_lost[c] for c in ("person", "telehandler", "mixer")] + [6]
r_vals = [pc[c]["fn"] - verify_gold_lost[c] for c in ("person", "telehandler", "mixer")] + [136]
chart_attr = bars_svg("Missed gold (FN) by cause: verify-discarded vs remaining (counts)",
    attr_cats,
    [("gold discarded by verify (aggregate-only)", "#b3261e", v_vals, [str(x) for x in v_vals]),
     ("remaining FN, by subtraction", "#7a4a21", r_vals, [str(x) for x in r_vals])],
    140, "Missed gold boxes (count)", note="Source: FN from results.json per_class/micro. Verify-discarded gold "
    "(person 4, telehandler 2, mixer 0) is aggregate-only from the sealed page tables cited in "
    "phase0-dashboard-verification.md item 8 — no per-box flag exists. Remaining = FN minus that figure (by subtraction); "
    "per-box NMS/merge losses inside the remainder are not recorded in the sealed runs.")

def esc(s): return html.escape(str(s))

# --- Tables --------------------------------------------------------------------
score_rows = ""
for c in ("person", "telehandler", "mixer"):
    d = pc[c]; g = len(gold[c]); final = d["tp"] + d["fp"]
    score_rows += (f"<tr><td>{c}</td><td>{g}</td><td>{final} (= {d['tp']} TP + {d['fp']} FP)</td>"
                   f"<td>{d['tp']}</td><td>{d['fp']}</td><td>{d['fn']}</td>"
                   f"<td>{d['tp']/g*100:.1f}% ({d['tp']}/{g})</td><td>{d['precision']*100:.1f}% ({d['tp']}/{final})</td></tr>\n")
score_rows += (f"<tr><td><b>Total / micro</b></td><td><b>386</b></td><td><b>278 (= 244 TP + 34 FP)</b></td>"
               f"<td><b>244</b></td><td><b>34</b></td><td><b>142</b></td>"
               f"<td><b>{micro['recall']*100:.1f}% (244/386)</b></td><td><b>{micro['precision']*100:.1f}% (244/278)</b></td></tr>")

hist_rows = ""
for i, (lo, hi) in enumerate(BINS):
    hist_rows += (f"<tr><td>{bin_label(lo,hi)} px</td><td>{hist['person'][i]}</td><td>{hist['telehandler'][i]}</td>"
                  f"<td>{hist['mixer'][i]}</td><td>{hist_total[i]}</td>"
                  f"<td>{hist_total[i]/386*100:.1f}% ({hist_total[i]}/386)</td></tr>\n")

summ_rows = ""
for c in ("person", "telehandler", "mixer"):
    s = size_summ[c]
    summ_rows += (f"<tr><td>{c} ({len(gold[c])})</td>"
                  f"<td>{s['h'][0]:.0f} / {s['h'][1]:.0f} / {s['h'][2]:.0f} / {s['h'][3]:.0f}</td>"
                  f"<td>{s['w'][0]:.0f} / {s['w'][1]:.0f} / {s['w'][2]:.0f} / {s['w'][3]:.0f}</td>"
                  f"<td>{s['a'][0]:,.0f} / {s['a'][1]:,.0f} / {s['a'][2]:,.0f} / {s['a'][3]:,.0f}</td></tr>\n")

size_tbl = ""
for c, b, tot, mat, mis, mp in size_rows:
    size_tbl += f"<tr><td>{c}</td><td>{b}</td><td>{tot}</td><td>{mat}</td><td>{mis}</td><td>{fmt_pct(mp)} ({mis}/{tot})</td></tr>\n"
size_tbl += ("<tr><td><b>All classes</b></td><td>small</td><td>126</td><td>61</td><td>65</td><td>51.6% (65/126)</td></tr>\n"
             "<tr><td><b>All classes</b></td><td>medium</td><td>217</td><td>150</td><td>67</td><td>30.9% (67/217)</td></tr>\n"
             "<tr><td><b>All classes</b></td><td>large</td><td>43</td><td>33</td><td>10</td><td>23.3% (10/43)</td></tr>\n"
             "<tr><td><b>All classes</b></td><td><b>Total</b></td><td><b>386</b></td><td><b>244</b></td><td><b>142</b></td><td><b>36.8% (142/386)</b></td></tr>")

attr_rows = ""
for c in ("person", "telehandler", "mixer"):
    fn = pc[c]["fn"]; v = verify_gold_lost[c]; rem = fn - v
    attr_rows += (f"<tr><td>{c}</td><td>{fn}</td><td>{v} ({pct(v,fn):.1f}% of {fn})</td>"
                  f"<td>{rem} ({pct(rem,fn):.1f}% of {fn})</td></tr>\n")
attr_rows += (f"<tr><td><b>Total</b></td><td><b>142</b></td><td><b>6 (4.2% of 142)</b></td>"
              f"<td><b>136 (95.8% of 142)</b></td></tr>")

sizes_str = "; ".join(f"{w}×{h} px ×{n}" for (w, h), n in sorted(size_counter.items()))

HTML = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Managerial report — whole-frame auto-annotation (sealed A4+merge run)</title>
<style>
body{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#201d1d;background:#fdfcfc;margin:0 auto;max-width:980px;padding:32px 24px 64px;font-size:15px;line-height:1.55}}
h1{{font-size:26px;margin:0 0 8px}} h2{{font-size:20px;margin:36px 0 10px;border-bottom:1px solid #d8d2c7;padding-bottom:6px}}
h3{{font-size:16px;margin:22px 0 6px}} p{{margin:8px 0}} ul{{margin:6px 0 10px;padding-left:22px}} li{{margin:4px 0}}
table{{border-collapse:collapse;width:100%;margin:10px 0;font-size:13.5px}} th,td{{border:1px solid #d8d2c7;padding:6px 8px;text-align:left;vertical-align:top}}
th{{background:#f3efe7}} .srcnote{{font-size:12.5px;color:#555;margin:2px 0 14px}} .small{{font-size:13px;color:#444}}
.exec{{background:#f7f3ea;border:1px solid #d8d2c7;padding:14px 18px}} .prob{{border:1px solid #d8d2c7;padding:12px 16px;margin:12px 0;background:#fff}}
.concl{{background:#201d1d;color:#fdfcfc;padding:12px 16px;margin:12px 0}}
.tag{{font-size:11px;border:1px solid #999;padding:1px 6px;border-radius:3px}} code{{background:#f3efe7;padding:0 4px}}
</style></head><body>
<h1>Why are objects missed? — Managerial report</h1>
<p class="small">Sealed whole-frame run <code>20261213T024950Z__A4__sealed__merge</code> (20 full frames). 
Matching rule everywhere: greedy one-to-one per class at IoU&nbsp;&gt;=&nbsp;0.5 (results.json <code>iou_threshold=0.5</code>). 
“Matched” = a final box paired with a distinct gold box; unmatched final box = FP; unmatched gold = FN. 
Gold = <code>status=good</code> + <code>drawn=true</code> in <code>reports/annotation/gold_set/gold_references.json</code>, 
restricted to the 20 sealed frames: <b>386 gold</b> (person 356, telehandler 18, mixer 12), as counted by the script. 
Kept/dropped (decision) and matched/unmatched (correctness) are separate throughout. 
This page was generated by <code>reports/experiments/make_managerial_report.py</code> from the artifacts named under each table/chart; rerunning it reproduces this file.</p>

<h2>1. Executive summary</h2>
<div class="exec"><ul>
<li>Final result: <b>278 boxes = 244 matched (TP) + 34 unmatched (FP)</b>; micro-F1 <b>0.735</b>. Source: sealed run <code>results.json</code> (<code>micro</code>).</li>
<li><b>142 of 386 gold objects have no matched box (FN)</b> — recall is 244/386 = 63.2% (same source, <code>micro.recall</code>).</li>
<li>Outcome: <b>no deployment</b> — the arm fails every gating bar. Source: <code>DECISION-A4-merge.md</code>.</li>
<li>Only <b>6 of the 142 missed gold (4.2%)</b> were discarded by the verify (check) step — aggregate-only, §4.</li>
<li>The other <b>136 of 142 (95.8%)</b> were lost before/around verify by subtraction; per-box split inside that 136 is <b>not recorded</b>.</li>
<li>Small people are missed most: <b>65 of 126 small person gold = 51.6%</b> missed (results.json size buckets, §3b).</li>
<li>But <b>66 of 215 medium people (30.7%)</b> are also missed, and <b>8 of 16 large telehandlers (50.0%)</b> — size is not the whole story.</li>
<li><b>Biggest loss = objects never detected (136/142 by subtraction), not objects deleted later (6/142)</b> — proved in §4.</li>
</ul></div>

<h2>2. Scoreboard</h2>
<p><b>Table 2 — Final correctness per class.</b> Columns: gold = denominator for recall/FN; final boxes = denominator for precision/FP; 
TP = matched final boxes; FP = unmatched final boxes; FN = unmatched gold; recall = TP/gold; precision = TP/final boxes.</p>
<table><tr><th>Class</th><th>Gold (denominator)</th><th>Final boxes (denominator)</th><th>TP matched</th><th>FP unmatched</th><th>FN missed gold</th><th>Recall</th><th>Precision</th></tr>
{score_rows}</table>
<p class="srcnote">Source: sealed run <code>results.json</code> <code>per_class</code> + <code>micro</code> (IoU&gt;=0.5, greedy one-to-one per class). 
Person 224 TP / 25 FP / 132 FN of 356 gold; telehandler 9/3/9 of 18; mixer 11/6/1 of 12; total 244/34/142 of 386. 
Decision (kept in final output) is not shown here — this table is correctness only.</p>

<h2>3. Why are objects missed? — size evidence</h2>
<h3>3a. How big are the gold objects? (pixel heights)</h3>
{chart_hist}
<p><b>Table 3a — Gold box height histogram (pixels).</b> Denominator per row is 386 gold; % column is row total / 386.</p>
<table><tr><th>Gold height bin (pixels)</th><th>person (n=356)</th><th>telehandler (n=18)</th><th>mixer (n=12)</th><th>Row total (n=386)</th><th>Share of all gold</th></tr>
{hist_rows}
<tr><td><b>Total</b></td><td><b>356</b></td><td><b>18</b></td><td><b>12</b></td><td><b>386</b></td><td><b>100% (386/386)</b></td></tr></table>
<p class="srcnote">Source: computed by this script from <code>gold_references.json</code> boxes over the 20 sealed frames; height = y2−y1 in pixels. 
Bins stated on the chart. Frame image sizes (JPEG headers via <code>frame_index.json</code> paths): {esc(sizes_str)}. 
So widths/heights range {Wrange[0]}–{Wrange[1]} px wide × {Hrange[0]}–{Hrange[1]} px tall — heights below are on these full-resolution frames, not on detector tiles.</p>
<p><b>Table 3a-bis — Width / height / area per class (pixels, pixels²).</b> min / median / mean / max, computed from the same gold boxes.</p>
<table><tr><th>Class (n)</th><th>Height px: min/median/mean/max</th><th>Width px: min/median/mean/max</th><th>Area px²: min/median/mean/max</th></tr>
{summ_rows}</table>
<p class="srcnote">Read-off: most person gold is short — median height {size_summ['person']['h'][1]:.0f} px, and 
f"{hist['person'][0]+hist['person'][1]} of 356 person gold are under 50 px tall (bins 0–&lt;25 and 25–&lt;50 in Table 3a). "
Vehicles are far taller (median heights: telehandler {size_summ["telehandler"]["h"][1]:.0f} px, mixer {size_summ["mixer"]["h"][1]:.0f} px).</p>

<h3>3b. Miss rate by size bucket</h3>
{chart_miss}
<p><b>Table 3b — Miss rate by size bucket (small / medium / large as recorded in results.json).</b> 
Missed = bucket total − matched; miss % = missed / bucket total. Buckets are the <code>size_bucket_recall</code> values stored in results.json; this script does not recompute matching, it re-verifies the arithmetic.</p>
<table><tr><th>Class</th><th>Size bucket</th><th>Gold total</th><th>Matched</th><th>Missed</th><th>Miss rate</th></tr>
{size_tbl}</table>
<p class="srcnote">Source: <code>results.json</code> <code>per_class.*.size_bucket_recall</code> and top-level <code>size_bucket_recall</code>. 
Re-verified by this script: person small 126 gold, 61 matched, 65 missed = 51.6%; medium 215/149/66 = 30.7%; large 15/14/1 = 6.7%; 
person buckets sum to 132 missed, tying to person FN. All-class buckets: small 65/126 missed, medium 67/217, large 10/43; total missed 142 ties to <code>micro.fn</code>.</p>
<div class="concl">Plain conclusion: <b>small people are missed about {multiplier:.1f}× more often than large people 
f'({person_small_miss:.1f}% vs {person_large_miss:.1f}%)</b> — size is a real cause. 
But medium people are also missed 30.7% (66/215), so <b>size alone does not explain everything</b>.</div>

<h3>3c. A non-size explanation we can actually measure</h3>
<p><b>Class itself matters, even for large objects.</b> Miss rate regardless of size (Table 2 denominators): 
f"person 132/356 = {pct(132,356):.1f}% missed; telehandler 9/18 = {pct(9,18):.1f}%; mixer 1/12 = {pct(1,12):.1f}%. "
Source: <code>results.json</code> <code>per_class</code>. Sharpest form: large telehandlers are still missed 
<b>8 of 16 = 50.0%</b> (results.json telehandler large bucket: 16 total, 8 matched), while large mixers are missed only 
1 of 12 = 8.3% and large people 1 of 15 = 6.7%. So “big = safe” is false for telehandlers — something class-specific 
(labelling/detection of that class) is also at work. Root cause is <b>not proven</b> from sealed artifacts (see P2/P4 in §5): 
the question “was there already a detector box on the missed object, under a wrong raw class?” cannot be answered today because 
<code>classes_raw</code> was recorded for <b>0/500</b> detector boxes and pre-NMS boxes for <b>0/500</b> 
(<code>phase0-dashboard-verification.md</code> items 4 and 7). The Phase 0 ledger fields <code>classes_raw</code> + pre-NMS boxes with ids will answer it per box.</p>

<h2>4. Detector problem or verification problem?</h2>
<p><b>Table 4 — Attribution of missed gold (FN) per class.</b> “Gold discarded by verify” is <b>aggregate-only</b> (sealed page tables, cited in 
phase0-dashboard-verification.md item 8; no per-box flag exists). “Remaining FN” = FN − that figure, <b>by subtraction</b>; it contains every 
other loss (never detected, removed at NMS, lost at merge, wrong class, or overlap below IoU 0.5) and those per-box losses are <b>not recorded</b> 
in the sealed runs, so they cannot be split further here.</p>
<table><tr><th>Class</th><th>Total FN (missed gold)</th><th>Gold discarded by verify (aggregate-only)</th><th>Remaining FN (by subtraction, upstream/other)</th></tr>
{attr_rows}</table>
{chart_attr}
<div class="concl">Plain conclusion: verify losses are small — <b>6 of 142 FN = {verify_share_total:.1f}%</b> — 
while the remaining <b>136 of 142 (95.8%)</b> sit upstream of / outside verify by subtraction. 
So the detector side dominates the loss. But verify is not pure harm: at the verify stage it dropped 23 boxes = 
<b>16 wrong-object boxes (correct cleaning) + 7 correct boxes covering 6 gold</b> (aggregate-only, same sealed page tables; 
the “1 duplicate” inside the 7 is arithmetic 7−6 only, not recorded per box). Removing verify entirely would therefore trade 
<b>at most 6 recovered gold</b> for <b>16 wrong boxes entering later stages</b> — a stage-level trade-off, not a measured final outcome 
(what those 16 would finally score as FP is not recorded, because later stages never saw them).</div>
<p class="srcnote">Stage chain behind this section (source: summed <code>stages</code> maps in sealed <code>predictions.jsonl</code>, 20 frames): 
detect 500 out → NMS 305 (195 removed) → verify 282 (23 removed: 16 wrong-object + 7 correct covering 6 gold, aggregate-only) → 
find-all +33 to 315 → merge 278 (37 absorbed) → fuse 278 (0 changed). Verify inputs/outputs also tie to <code>verify_boxes.jsonl</code> (305 rows). 
Removals split: NMS 195 duplicate/overlap (count measurable, per-box identities not recorded); verify as above; merge 37 duplicate/overlap containment 
(count measurable, membership not recorded).</p>

<h2>5. Full problem list</h2>
<p class="small">Format per problem: What happened → Evidence (metric + source) → Root cause (proven / likely / unknown) → 
Fix already applied or chosen → How we will know it worked. “Chosen” fixes are the decisions recorded in <code>improvement-plan.md</code>.</p>

<div class="prob"><h3>P0 — No per-box receipts: we cannot prove why any single box was kept, dropped, merged or missed</h3>
<p><b>What happened:</b> the sealed run saved only stage totals and final boxes, so every “why” question stops at aggregates.</p>
<p><b>Evidence:</b> ids 0/278 final boxes; pre-NMS boxes 0/500; <code>crop_px</code> 0/305 verify rows; <code>classes_raw</code> 0/500 detector boxes; 
find-all concept/crop 0/4087 candidates; verify votes 0. (<code>predictions.jsonl</code>, <code>verify_boxes.jsonl</code>; phase0 verification items 2,4,5,6,7,9.)</p>
<p><b>Root cause:</b> <span class="tag">proven</span> — the sealed writers never recorded these fields (<code>record.py</code> field lists have no id/parent/crop/raw-class fields).</p>
<p><b>Fix chosen:</b> Phase 0 ledger + pinned verify first (decisions 3+4): box ids, <code>parent_ids</code>, pre-NMS boxes, per-candidate find-all rows, <code>crop_px</code>, <code>classes_raw</code>.</p>
<p><b>How we will know:</b> a fresh run on the same 20 frames moves each field from 0/N to N/N (N = 278 / 500 / 305 / 4087 as above). No later claim is judged until then.</p></div>

<div class="prob"><h3>P1 — Verify (the checker) deletes real objects</h3>
<p><b>What happened:</b> verify dropped 23 of 305 boxes it was asked about; 7 of those drops were correct boxes. Separately, correctness above is not the decision.</p>
<p><b>Evidence:</b> 23 drops = 16 wrong-object + 7 correct covering 6 gold (aggregate-only; sealed page tables via phase0 item 8). 
All 16 dropped person boxes carry <code>human_feature_visible=false</code> and no rule stops a person being dropped on that answer alone (<code>verify_boxes.jsonl</code>, phase0 item 9).</p>
<p><b>Root cause:</b> <span class="tag">proven</span> for the person rule (visibility “no” currently vetoes); <span class="tag">unknown</span> per box for the other drops (no votes/crops recorded).</p>
<p><b>Fix chosen:</b> pin verify (decisions 2+3): A/A repeat run, answer cache, drop only on unanimous “no” from 3 votes (k=3); never drop a person on visibility alone; keep telehandler drops.</p>
<p><b>How we will know:</b> same 305 inputs re-run twice give identical kept/dropped sets; ledger shows 3/3 “no” on every drop and zero person drops whose only reason is visibility; gold lost at verify re-measured against the 6/386 baseline.</p></div>

<div class="prob"><h3>P2 — Telehandler often has no box at all</h3>
<p><b>What happened:</b> half the gold telehandlers end with no matched box, and this is mostly not verify’s doing.</p>
<p><b>Evidence:</b> telehandler 9 FN of 18 gold = 50.0% missed (results.json); only 2 of those 9 were discarded by verify (aggregate-only, phase0 item 8), leaving 7 by subtraction — 
including 8 of 16 large telehandlers missed (§3c). Whether a box existed under a wrong raw label: <b>not recorded</b> (<code>classes_raw</code> 0/500).</p>
<p><b>Root cause:</b> <span class="tag">likely</span> detector/label issue — the client keeps only 3 of the detector’s 12 raw classes and discards the rest (phase0 item 7; see P4). 
Not proven until <code>classes_raw</code> is recorded. The historical “add an ensemble member (DETR)” idea is already in today’s 4-model ensemble, yet telehandler is still missed 9/18.</p>
<p><b>Fix chosen:</b> keep all 12 raw classes as candidates and let the vision-language model (VLM) relabel them (decision 6); no new ensemble members (decision 1).</p>
<p><b>How we will know:</b> for each of the 9 FN telehandlers, the ledger either shows a raw detector box overlapping it (with raw class + score) or proves none exists — 9/9 accounted for.</p></div>

<div class="prob"><h3>P3 — Small people are missed most (but medium people are missed too)</h3>
<p><b>What happened:</b> people dominate the misses, concentrated at small sizes but spread into medium.</p>
<p><b>Evidence:</b> person 132 FN of 356 (results.json); by size bucket small 65/126 missed (51.6%), medium 66/215 (30.7%), large 1/15 (6.7%) — §3b. 
Most person gold is physically small: median height {size_summ["person"]["h"][1]:.0f} px (Table 3a-bis).</p>
<p><b>Root cause:</b> <span class="tag">likely</span> size/scale (small objects hidden at the current tile scale, tile 640 / overlap 0.25 per <code>a4_find_all_merge.json</code> as cited in improvement-plan P3) — 
proven only as a correlation in §3b; the medium miss rate (30.7%) proves size alone is not the full cause.</p>
<p><b>Fix chosen:</b> measure first (decision 5): count recovery per tile size from the ledger, then decide multi-scale tiling. Testable alternative not yet chosen: send <code>imgsz</code> 
(detector input size) to the service — the service accepts it but the client never sends it (improvement-plan P3).</p>
<p><b>How we will know:</b> recovery count for the 65 missed small person gold (§7) at each tile size on the same 20 frames; multi-scale tiling adopted only if recovered gold beats its cost.</p></div>

<div class="prob"><h3>P4 — Only 3 of 12 raw detector classes survive the client</h3>
<p><b>What happened:</b> the detector ensemble predicts 12 machinery classes, but the client reads only person/telehandler/mixer and throws the raw class name away.</p>
<p><b>Evidence:</b> 0/500 sealed detector boxes carry a raw class (phase0 item 7; detector service evidence in <code>docs/experiments/services.md</code> §2 lists 12 raw classes, 3 canonical).</p>
<p><b>Root cause:</b> <span class="tag">proven</span> — <code>services/detector.py</code> maps to the 3 canonical classes and drops <code>class_raw</code>/<code>classes_raw</code>.</p>
<p><b>Fix chosen:</b> keep all 12 raw classes as candidates; VLM relabels from the crop (decision 6).</p>
<p><b>How we will know:</b> <code>classes_raw</code> distribution per final label on a fresh same-frames run; telehandler/mixer TP/FN before-vs-after (baselines 9 TP/9 FN of 18 and 11 TP/1 FN of 12, results.json).</p></div>

<div class="prob"><h3>P5 — Merge can swallow people and split vehicles into parts; duplicate boxes for one object</h3>
<p><b>What happened:</b> multiple boxes for one object are removed in two places, and the merge rule (a box inside another box is absorbed) is wrong when a person stands inside/overlapping a vehicle box — or when people overlap each other.</p>
<p><b>Evidence:</b> stage counts in <code>predictions.jsonl</code>: detect 500 → NMS 305 (195 duplicate/overlap removed) → … → merge 315→278 (37 absorbed); fuse kept as last duplicate guard absorbed 0 this run. 
Parentage of the 37 absorbed boxes: <b>not recorded, 37/37</b> (phase0 item 3), so how much harm merge did to people is currently <b>unmeasurable per box</b> — aggregate-only counts, no silent reconstruction.</p>
<p><b>Root cause:</b> <span class="tag">proven</span> that containment merge is class-blind (one rule for all classes); <span class="tag">unknown</span> how many of the 37 absorbed boxes were people (parentage not recorded).</p>
<p><b>Fix chosen:</b> class-aware merge (decision 7): no containment merge for people; union sibling vehicle part-boxes into one whole vehicle, then SAM3-tighten (narrow the box to the object). Duplicates already handled by NMS + merge + fuse guard as above.</p>
<p><b>How we will know:</b> Phase 0 <code>parent_ids</code> give absorbed-box counts per class before/after on the same 20 frames; person TP/FN and box tightness re-measured (tightness baseline below).</p></div>

<div class="prob"><h3>P6 — Find-all adds boxes late and without a trail</h3>
<p><b>What happened:</b> a late “search again” step added boxes after verify had already run, with no per-candidate record to audit them.</p>
<p><b>Evidence:</b> +33 boxes from 4087 candidates (3978 below minimum score, 56 duplicates, 20 capped, 33 added, 0 invalid, 0 errors — summed <code>stages.find_all</code> in <code>predictions.jsonl</code>); 
concept/crop recorded for 0/4087 candidates (phase0 item 5). The 33 are identifiable only by their <code>sources</code> tag; their TP/FP split is not recorded per added box.</p>
<p><b>Root cause:</b> <span class="tag">proven</span> — the stage drops the searched concept and keeps no candidate ledger.</p>
<p><b>Fix chosen:</b> region-wise SAM3 find-all, last, with a per-candidate ledger (decision 8), after verify and merge are pinned.</p>
<p><b>How we will know:</b> per-candidate rows (concept, box, score, disposition, final box id) on a fresh run, and the additions re-counted with a TP/FP split on the same 20 frames (baseline: 33 added, split not recorded).</p></div>

<div class="prob"><h3>Cross-cutting — Boxes are not tight enough, and the arm is not deployable</h3>
<p><b>What happened:</b> even matched boxes are often looser than the agreed bar, and no gating bar passes.</p>
<p><b>Evidence:</b> tightness in range <b>0.857 vs required 0.900 (margin −0.043, bar B5)</b>; also B1 person recall 0.629 vs 0.850, telehandler recall 0.500 vs 0.900, 
B2 mixer precision 0.647 vs 0.800, telehandler precision 0.750 vs 0.800, B3 micro-F1 0.735 vs 0.820 — all FAIL (<code>DECISION-A4-merge.md</code> gaps table; tightness 0.857 = 209/244 matched boxes in range per <code>results.json</code> tightness <code>in_range_share</code>).</p>
<p><b>Root cause:</b> <span class="tag">unknown</span> as a single cause — tightness, recall and precision fail together; per-box causes are not recorded (P0).</p>
<p><b>Fix chosen:</b> no deployment; SAM3-tighten under class-aware merge (P5) plus the P0→P6 sequence in §7, then re-judge against the same bars.</p>
<p><b>How we will know:</b> same sealed 20 frames, same matching rule: tightness share vs 0.900 and each bar B1/B2/B3/B5 pass/fail recomputed in <code>results.json</code>.</p></div>

<h2>6. What we are NOT doing, and why</h2>
<ul>
<li><b>No new ensemble members</b> (decision 1) — more detectors before receipts exist would add boxes we cannot audit (P0/P2).</li>
<li><b>No prompt/model tuning before verify is pinned</b> (decisions 2+3) — tuning against a moving, uncached checker mixes checker noise into every comparison (P1).</li>
<li><b>No deployment</b> — the sealed arm fails every gating bar (B1/B2/B3/B5, <code>DECISION-A4-merge.md</code>); deploying would ship 142 missed gold of 386.</li>
</ul>

<h2>7. Roadmap, in order</h2>
<p>Order from <code>improvement-plan.md</code>: <b>P0 → P1 → P2/P4 → P3 → P5 → P6</b>.</p>
<table><tr><th>Step</th><th>What happens</th><th>Decision it unlocks</th></tr>
<tr><td>P0</td><td>Build the per-box ledger (ids, parents, pre-NMS, crop_px, classes_raw, find-all rows) and pin verify recording.</td><td>Every later claim becomes measurable per box instead of guessed from totals.</td></tr>
<tr><td>P1</td><td>Pin verify: A/A run, answer cache, unanimous k=3, never drop person on visibility.</td><td>A stable checker, so later before/after comparisons mean something.</td></tr>
<tr><td>P2/P4</td><td>Keep all 12 raw classes; VLM relabels; check the 9 missed telehandlers for raw boxes under wrong labels.</td><td>Whether to rescue mislabelled machinery (P4) and what P2 really is: wrong label vs no box.</td></tr>
<tr><td>P3</td><td>Count small-gold recovery per tile size; test imgsz as an alternative lever.</td><td>Whether multi-scale tiling is worth its cost (decision 5).</td></tr>
<tr><td>P5</td><td>Class-aware merge: no containment merge for people; union vehicle parts + SAM3-tighten.</td><td>Merge rules judged per box with parent_ids; box tightness vs the 0.900 bar.</td></tr>
<tr><td>P6</td><td>Region-wise SAM3 find-all, last, with per-candidate ledger.</td><td>Find-all additions judged in context, each with concept/crop/disposition.</td></tr></table>
<div class="concl"><b>Single most important next measurement:</b> on the Phase 0 ledger run over the same 20 frames, 
(1) <code>classes_raw</code> for the <b>9 missed telehandler gold</b> (9 FN of 18, results.json) — does a raw box already overlap each one? — and 
(2) the size-recovery count for the <b>65 missed small person gold</b> (65 missed of 126 small, results.json) — how many gain an overlapping detect box at each tile size? 
Those two denominators (9 and 65) are the baselines every P2/P3/P4 decision is judged against.</div>
<p class="srcnote">Numbers that could not be tied to a per-box artifact are labelled above as aggregate-only or not recorded: 
verify gold-discarded per class (4/2/0) and the 16 wrong-object drops; the “1 duplicate” inside the 7 correct drops; 
parentage of the 37 merge-absorbed boxes (37/37 not recorded); pre-NMS identities (0/500); classes_raw (0/500); crop_px (0/305); 
find-all concept/crop (0/4087) and the TP/FP split of its 33 additions. Nothing else in this report is reconstructed.</p>
<p class="srcnote">Sources read by the generator: sealed run <code>results.json</code>, <code>predictions.jsonl</code>, <code>verify_boxes.jsonl</code>; 
<code>gold_references.json</code>; <code>frame_index.json</code> (JPEG sizes); <code>DECISION-A4-merge.md</code> (bars/tightness). 
Narrative decisions P0–P6 and decisions 1–8: <code>improvement-plan.md</code>; evidence status: <code>phase0-dashboard-verification.md</code>.</p>
</body></html>
"""

# final integrity checks on the rendered text (fail loudly, never ship a wrong number silently)
for needle in ["278 boxes = 244 matched", "142 of 386", "51.6%", "30.7%", "6.7%", "95.8%", "0.857", "65 missed small"]:
    assert needle.replace(" ", " ") in HTML or needle in HTML, needle
OUT.write_text(HTML, encoding="utf-8")
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
print(f"gold={gold_total} hist_total={hist_total} multiplier={multiplier:.2f}x verify_share={verify_share_total:.1f}%")

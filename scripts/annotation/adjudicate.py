"""ADJUDICATION KIT - the review page for the boxes nobody has looked at.

The reference set is NOT frame-complete (HANDOFF-ANNOTATION.md 5.8): the human
graded the crops that existed, nobody scanned each frame for objects that were
never boxed. So a proposal that lands on nothing the reference contains is
UNKNOWN - it is not a negative, and it cannot be scored by a script.

This kit takes the boxes the pipeline ACCEPTED that the reference does not
contain, and puts them in front of the human. That is the only way to close
the precision question on the rescue set.

Outputs (in reports/annotation/telehandler/inspect/<name>/, gitignored):
    <nn>.png       one per item: the machine in its surroundings with the
                   model's box in red, plus the box cut tight
    sheet_Ncol.png printable contact sheet, N columns
    index.html     review page, autosaves to browser storage, downloads a CSV
    key.json       index -> frame, box, geometry (the answer key)
    answers.csv    the file the page downloads; put it back in this folder

Usage:
    python scripts/annotation/adjudicate.py \
        --propose reports/annotation/telehandler/raw_propose_v4.jsonl \
        --verify reports/annotation/telehandler/raw_verify_v4_all_exp.jsonl \
        --rule tip_only --expand 0.03 --sample 40 --out adjudicate_v4
"""
import argparse
import json
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selection  # noqa: E402
from score_pipeline import expand, load_key  # noqa: E402
from sweep_rules import RULES, verdict  # noqa: E402
from vlm import ROOT, area, inter_area, iou, read_jsonl  # noqa: E402

DATASETS = os.path.join(ROOT, "Datasets")

CLASSES = ["telehandler", "skid_steer", "excavator", "boom_lift",
           "wheel_loader", "utility_vehicle", "cement_mixer_truck",
           "water_truck", "mobile_crane", "forklift", "other"]


def aspect(b):
    w = max(1.0, b[2] - b[0])
    h = max(1.0, b[3] - b[1])
    return max(w / h, h / w)


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--propose", required=True)
    ap.add_argument("--verify", required=True)
    ap.add_argument("--rule", default="tip_only")
    ap.add_argument("--expand", type=float, default=0.0)
    ap.add_argument("--rescue", default="all")
    ap.add_argument("--sample", type=int, default=0, help="0 = all of them")
    ap.add_argument("--seed", type=int, default=20261115)
    ap.add_argument("--out", default="adjudicate_v4")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--sheet-cols", default="2,3,4,6")
    ap.add_argument("--pad", type=float, default=4.0)
    selection.add_args(ap)
    args = ap.parse_args()
    selection_ctx = selection.from_args(args)
    target = selection_ctx.target
    classes = list(CLASSES)
    if target not in classes:
        classes.insert(0, target)
    inspect = selection_ctx.inspect_dir
    kit = selection_ctx.answer_key_dir

    rule = RULES[args.rule]
    if args.rescue == "none":
        rescue_set = set()
    elif args.rescue == "all":
        rescue_set = None
    else:
        rescue_set = {s.strip() for s in args.rescue.split(",") if s.strip()}

    base = os.path.join(DATASETS, args.dataset)
    out = os.path.join(inspect, args.out)
    os.makedirs(out, exist_ok=True)

    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    byimg = {e["image"]: e for e in ann}
    key = load_key(kit)
    key_by_image = {}
    for k in key:
        key_by_image.setdefault(k["image"], []).append(k)

    rows = read_jsonl(args.propose)
    props = {}
    for r in rows:
        props.setdefault(r["image"], []).extend(r.get("all", []))
    ver = {}
    for r in read_jsonl(args.verify):
        ver[(r["image"], tuple(round(v, 1) for v in r["box"]))] = r

    def find_ver(pbox, image):
        for k2, r in ver.items():
            if k2[0] == image and iou(list(k2[1]), pbox) >= 0.98:
                return r
        return None

    def in_reference(image, box):
        """True if the box lands on something the reference already contains."""
        good = [b["box_xyxy"] for b in byimg[image]["boxes"]
                if b["status"] == "good"]
        for g in good:
            if iou(box, g) >= 0.5 or inter_area(box, g) / area(g) >= 0.5:
                return True
        for k in key_by_image.get(image, []):
            if iou(box, k["box"]) >= 0.3 or inter_area(box, k["box"]) / area(k["box"]) >= 0.5:
                return True
        return False

    pool = []
    for image, plist in props.items():
        for p in plist:
            r = find_ver(p["box"], image)
            if r is None:
                continue
            v = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                else (r.get("label") == target)
            if not v:
                continue
            if p["label"] != target and not (rescue_set is None
                                             or p["label"] in rescue_set):
                continue
            box = expand(p["box"], args.expand)
            if in_reference(image, box):
                continue
            pool.append({"image": image, "box": box, "label": p["label"]})

    print("accepted boxes NOT in the reference: %d" % len(pool))
    if args.sample and args.sample < len(pool):
        random.Random(args.seed).shuffle(pool)
        pool = pool[:args.sample]
    print("in the kit: %d" % len(pool))

    try:
        font = ImageFont.truetype("arialbd.ttf", 30)
        small = ImageFont.truetype("arial.ttf", 19)
    except Exception:
        font = small = ImageFont.load_default()

    items = []
    for it in pool:
        x0, y0, x1, y1 = [int(round(v)) for v in it["box"]]
        w, h = x1 - x0, y1 - y0
        src = Image.open(os.path.join(base, it["image"])).convert("RGB")
        FW, FH = src.size
        cw, ch = int(w * args.pad), int(h * args.pad)
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        nx0 = max(0, min(cx - cw // 2, FW - 1))
        ny0 = max(0, min(cy - ch // 2, FH - 1))
        nx1, ny1 = min(FW, nx0 + cw), min(FH, ny0 + ch)
        ctx = src.crop((nx0, ny0, nx1, ny1)).copy()
        d = ImageDraw.Draw(ctx)
        d.rectangle([x0 - nx0, y0 - ny0, x1 - nx0, y1 - ny0],
                    outline=(255, 40, 40), width=max(3, int(min(w, h) * 0.10)))
        tight = src.crop((max(0, x0), max(0, y0),
                          min(FW, x1), min(FH, y1))).copy()
        items.append(dict(it, box_w=w, box_h=h,
                          short_px=min(w, h), aspect=round(aspect(it["box"]), 2),
                          ctx=ctx, tight=tight))

    CELL_W, CELL_H = 1000, 400
    for i, it in enumerate(items):
        s1 = min(620 / it["ctx"].width, 340 / it["ctx"].height)
        c1 = it["ctx"].resize((max(1, int(it["ctx"].width * s1)),
                               max(1, int(it["ctx"].height * s1))), Image.NEAREST)
        s2 = min(300 / it["tight"].width, 340 / it["tight"].height)
        c2 = it["tight"].resize((max(1, int(it["tight"].width * s2)),
                                 max(1, int(it["tight"].height * s2))), Image.NEAREST)
        canvas = Image.new("RGB", (CELL_W, CELL_H), (20, 20, 22))
        canvas.paste(c1, (10, 10))
        canvas.paste(c2, (10 + c1.width + 12, 10))
        dd = ImageDraw.Draw(canvas)
        dd.text((10, 358), "#%d    %dx%d px    short %d    aspect %.2f    model said %s"
                % (i + 1, it["box_w"], it["box_h"], it["short_px"], it["aspect"],
                   it["label"]), fill=(255, 214, 90), font=small)
        canvas.save(os.path.join(out, "%02d.png" % (i + 1)))

    for cols in [int(c) for c in str(args.sheet_cols).split(",")]:
        cols = max(1, cols)
        gutter = 70
        rows_n = (len(items) + cols - 1) // cols
        cell_w, cell_h = 620, 250
        sheet = Image.new("RGB", (gutter + cols * (cell_w + 10) + 10,
                                  60 + rows_n * (cell_h + 26) + 10), (18, 18, 20))
        ds = ImageDraw.Draw(sheet)
        ds.text((10, 16),
                "%s candidates the reference does not contain - %d items"
                % (target, len(items)), fill=(240, 240, 240), font=font)
        for i, it in enumerate(items):
            r, c = divmod(i, cols)
            ox = gutter + c * (cell_w + 10)
            oy = 60 + r * (cell_h + 26)
            if c == 0:
                ds.text((8, oy + cell_h // 2 - 16), "row %d" % (r + 1),
                        fill=(255, 214, 90), font=small)
            s1 = min(cell_w / it["ctx"].width, cell_h / it["ctx"].height)
            c1 = it["ctx"].resize((max(1, int(it["ctx"].width * s1)),
                                   max(1, int(it["ctx"].height * s1))), Image.NEAREST)
            sheet.paste(c1, (ox, oy))
            ds.rectangle([ox, oy, ox + cell_w, oy + cell_h], outline=(70, 70, 76))
            ds.rectangle([ox + 3, oy + 3, ox + 3 + 46, oy + 34], fill=(0, 0, 0))
            ds.text((ox + 8, oy + 4), "#%d" % (i + 1), fill=(255, 214, 90), font=small)
            ds.text((ox + 4, oy + cell_h - 22), "%dpx  %s"
                    % (it["short_px"], it["label"]), fill=(200, 200, 210), font=small)
        sheet.save(os.path.join(out, "sheet_%dcol.png" % cols))

    with open(os.path.join(out, "key.json"), "w", encoding="utf-8") as f:
        json.dump({"propose": args.propose, "verify": args.verify,
                   "rule": args.rule, "expand": args.expand,
                   "rescue": args.rescue, "pad": args.pad,
                   "items": [{"index": i + 1, "image": it["image"],
                              "box": it["box"], "box_w": it["box_w"],
                              "box_h": it["box_h"], "short_px": it["short_px"],
                              "aspect": it["aspect"], "model_label": it["label"]}
                             for i, it in enumerate(items)]}, f, indent=1)
    with open(os.path.join(out, "answers.csv"), "w", encoding="utf-8",
              newline="") as f:
        f.write("index,answer,notes\n")
        for i in range(1, len(items) + 1):
            f.write("%d,,\n" % i)

    html = ["""<!doctype html><meta charset="utf-8"><title>Adjudicate</title>
<style>
 body{background:#151517;color:#e8e8ea;font:14px system-ui;margin:0;padding:14px}
 h1{font-size:19px;margin:0 0 4px}
 p{color:#a0a0a8;margin:4px 0 12px;font-size:13px}
 .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(760px,1fr));gap:12px}
 .card{background:#1e1e21;border:1px solid #34343a;border-radius:8px;padding:8px}
 .card img{width:100%;border-radius:4px;display:block}
 .btns{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
 button{background:#2a2a30;color:#d8d8dd;border:1px solid #45454d;border-radius:5px;
        padding:5px 9px;cursor:pointer;font-size:12px}
 button:hover{background:#3a3a44}
 button.on{background:#2f6f4f;color:#fff;border-color:#4fae7c;font-weight:700}
 button.on.bad{background:#8a2f2f;border-color:#c05555}
 #bar{position:sticky;bottom:0;background:#1e1e21;border-top:1px solid #34343a;
      padding:9px 14px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
 .ok{color:#6f6f78}.saved{color:#7bd39b}
</style>
<h1>__TARGET__ candidates the reference does <u>not</u> contain</h1>
<p>Left picture = the machine in its surroundings (red box = the model's box).
Right = the box cut tight. Click the class it actually is; <b>other</b> =
not a __TARGET__ / unrecognisable. <b>Answers save automatically</b> - you can
close the page and come back. Keyboard: <b>1-9</b> picks a class, <b>0</b> = other,
<b>n/p</b> = next/previous.</p>
<div class="grid">""".replace("__TARGET__", target)]
    for i, it in enumerate(items):
        html.append('<div class="card" id="c%d"><img src="%02d.png">'
                    '<div class="btns" data-i="%d">' % (i + 1, i + 1, i + 1))
        for j, c in enumerate(classes):
            html.append('<button data-c="%s" data-k="%d">%s</button>'
                        % (c, j + 1, c))
        html.append("</div></div>")
    html.append("""</div>
<div id="bar">
 <button id="dl" style="background:#2f6f4f;color:#fff;border-color:#4fae7c">Download answers.csv</button>
 <button id="copy">Copy to clipboard</button>
 <span id="cnt" class="ok">0 / N answered</span>
 <span id="sv" class="saved"></span>
 <span class="ok">save the downloaded file into this folder</span>
</div>
<script>
const KEY='adjudicate_answers_v4';
let ans=JSON.parse(localStorage.getItem(KEY)||'{}');
const N=document.querySelectorAll('.card').length;
function save(){localStorage.setItem(KEY,JSON.stringify(ans));
 document.getElementById('sv').textContent='saved '+Object.keys(ans).length+' answers';}
function paint(){
 document.querySelectorAll('.btns').forEach(g=>{const i=+g.dataset.i;
  g.querySelectorAll('button').forEach(b=>{
   const on=(ans[i]===b.dataset.c);
   b.classList.toggle('on',on); b.classList.toggle('bad',on&&b.dataset.c!=='__TARGET__');});});
 document.getElementById('cnt').textContent=Object.keys(ans).length+' / '+N+' answered';}
document.querySelectorAll('.btns').forEach(g=>{
 const i=+g.dataset.i;
 g.querySelectorAll('button').forEach(b=>b.onclick=()=>{
  ans[i]=b.dataset.c; save(); paint();});});
document.getElementById('dl').onclick=()=>{
 let out='index,answer,notes\\n';
 for(let i=1;i<=N;i++) out+=i+','+(ans[i]||'')+',\\n';
 const b=new Blob([out],{type:'text/csv'}),u=URL.createObjectURL(b);
 const a=document.createElement('a'); a.href=u; a.download='answers.csv'; a.click();
 document.getElementById('sv').textContent='downloaded';};
document.getElementById('copy').onclick=()=>{
 let out='index,answer,notes\\n';
 for(let i=1;i<=N;i++) out+=i+','+(ans[i]||'')+',\\n';
 navigator.clipboard.writeText(out).then(()=>document.getElementById('sv').textContent='copied');};
let cur=1;
document.addEventListener('keydown',e=>{
 if(e.target.tagName==='INPUT') return;
 const cls=__CLASSES__;
 if(e.key>='1'&&e.key<='9'){const c=cls[+e.key-1]; if(c){ans[cur]=c;save();paint();}}
 else if(e.key==='0'){ans[cur]='other';save();paint();}
 else if(e.key==='n'||e.key==='p'){const d=(e.key==='n')?1:-1;
  cur=Math.min(N,Math.max(1,cur+d));
  const el=document.getElementById('c'+cur); if(el)el.scrollIntoView({block:'center'});}});
paint();
</script>""".replace("__TARGET__", target).replace("__CLASSES__", json.dumps(classes[:10])))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))

    su = [it["short_px"] for it in items]
    print("short side  p10=%d p50=%d p90=%d" % (pct(su, .1), pct(su, .5), pct(su, .9)))
    print("folder: %s" % out)


if __name__ == "__main__":
    main()

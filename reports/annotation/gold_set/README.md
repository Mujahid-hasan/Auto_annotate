# Gold set — exhaustive annotation

Thirty frames that a human annotates **from scratch**, not by grading existing
boxes. Until this set exists, the 47/47 and 34/39 numbers cannot be treated as
recall, because the existing reference boxes are not frame-complete.

## Files

- `annotate.html` — the annotation page. Open it in a browser.
- `frames.js` and `frames.json` — the generated frame list (30 frames: 15 shared
  telehandler/mixer, 15 person). Paths point to the original images; nothing is
  copied. `python scripts/annotation/select_gold_frames.py` regenerates them.
- `gold_annotation.json` — what you export from the page (not committed).
- `gold_manifest.json`, `gold_references.json` — scorer inputs, produced from the
  export by `python scripts/annotation/split_gold_export.py`.

## Open the page

Option A — double-click `annotate.html`. It works from `file://`: the images and
`frames.js` load from the relative paths.

Option B — if the browser blocks local files, serve the repository root:

```powershell
cd G:\Project\Insite\Auto_annotate
python -m http.server 8765 --bind 127.0.0.1
```

then open `http://127.0.0.1:8765/reports/annotation/gold_set/annotate.html`.

## How to annotate

1. Pick a class with `1` telehandler, `2` mixer truck, `3` person.
2. Drag on **empty space** to draw a box around **every** instance. Coordinates
   are stored in original pixels even when zoomed; 85 MP frames need zoom for
   small or distant objects. Scroll the **wheel** to zoom toward the pointer;
   **middle-drag** or `Space`+drag to pan; **Fit** resets the view.
3. Click a box to select it, drag the box body to move it, drag a corner handle
   to resize it; `Del` removes it.
4. If a class is genuinely absent after a full scan, press its **None** button.
   This records `verified absent`, which is real evidence, not a missing label.
5. Press `Enter` or **Mark done & next**. A frame is done only when all three
   classes are either present or marked none.
6. Progress auto-saves in the browser. Use **Import progress** to continue on
   another machine; **Export** downloads `gold_annotation.json`.

## After exporting

```powershell
python scripts/annotation/split_gold_export.py
python scripts/annotation/score_three_class.py `
  --manifest reports/annotation/gold_set/gold_manifest.json `
  --references reports/annotation/gold_set/gold_references.json `
  --propose <proposal jsonl> --verify <verification jsonl> `
  --out reports/annotation/gold_set/results.json
```

The page itself is deliberately blind: it does not show existing boxes, so the
human pass is independent of what the model previously proposed.

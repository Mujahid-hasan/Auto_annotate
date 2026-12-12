# run_single - one image through the whole stage pipeline

`scripts/annotation/run_single.py` is the diagnostic runner for the
whole-frame auto-annotation experiment: it takes **any** image on disk (no
gold labels, no benchmark lock) and runs the arm's full stage DAG once,
recording every stage's intermediate output.

```powershell
python scripts/annotation/run_single.py --image C:\path\picture.jpg
python scripts/annotation/run_single.py --image picture.jpg `
    --arm configs/experiments/a3_verify.json --out reports/single/try1
```

| argument | default | meaning |
|---|---|---|
| `--image` | (required) | any image on disk |
| `--arm` | `configs/experiments/a4_find_all.json` | arm config JSON |
| `--out` | `reports/single/<UTC stamp>` | output directory; refused if it exists |
| `--variant` | none | a pre-declared threshold variant of the arm |
| `--detector-url` | `http://192.168.55.23:8092` | YOLO11l detector |
| `--sam3-url` | `http://192.168.55.23:8091` | SAM3 instance |

The runner reuses the experiment machinery (`ArmConfig`, the stage registry,
the service clients and `run_arm.run_frame`); it adds only the trace around
it. Exit codes: `0` ok, `1` a stage failed, `2` bad input or an unreachable
service (the message names the service and what to start).

## Outputs

```
<out>/
  stages.json            every stage's trace (schema below)
  tiles.jsonl            tile plan sidecar   (when detect ran)
  verify_boxes.jsonl     verify decisions    (when verify ran)
  overlay.png            the image with the final boxes
  panels.png             one panel per stage
  summary.md             counts, wall time, config
```

`stages.json` is canonical JSON (sorted keys, LF). Top level:

```json
{"schema": 1,
 "status": "ok" | "failed",
 "generated_at": "<ISO-8601 UTC>",
 "wall_s": 12.3,
 "image": {"path": "...", "name": "...", "width": 7571, "height": 2619},
 "arm": {"arm": "A4", "name": "...", "seed": 0,
         "config_path": "...", "config_sha256": "..."},
 "services": {"yolo11l": "...", "sam3": "...", "vlm": "..."},
 "stages": [<stage entry>, ...],
 "final_boxes": [<box record>, ...],
 "error": null | {"kind": "stage_error" | "service_unreachable",
                 "stage": "verify", "type": "ServiceError",
                 "message": "...", "service": "vlm",
                 "hint": "start the VLM: ...", "traceback": "..."}}
```

A **box record** is the run store's fixed mapping:
`{"class", "box_xyxy", "score", "sources"}`.

Every **stage entry** carries `stage`, `service`, `params`, `elapsed_ms`,
`counts`, `boxes_in`, `boxes_out`, `error` (null when it ran), plus the
stage-specific section:

| stage | extra keys |
|---|---|
| `tile` | `tile`: `{image_size, tile_size, overlap, windows: [[x, y, w, h], ...]}` |
| `detect` | `detections`: `[{tile_index, tile, class, score, box, sources, frame_box, kept}]` - `box` tile-local, `frame_box` mapped, `kept` survived conf/clamp |
| `nms` | `kept`: survivors; `suppressed`: `[{class, score, box, suppressed_by, iou}]` |
| `tighten` | `boxes`: `[{input, output, score, decision, reason, checker_reply, elapsed_ms}]`, reason `tightened`/`tighten_failed` |
| `verify` | `boxes`: `[{input, score, decision, reason, checker_reply}]` from the verify sidecar |
| `find_all` | `candidates`: `[{concept, class, score, box, sources, error}]`; `added`: appended boxes |
| `track` | `propagated`: boxes carried from the previous frame |
| `fuse` | `final`: the final boxes (same as `final_boxes`) |

`counts` is the runner's merged map (`in`, `out` plus the stage's own side
counts, e.g. `below_conf`, `rejected`, `added`, `capped`, `merged`).

`validate_stages_payload()` in the module is the executable contract; the
tests in `tests/annotation/experiment/test_run_single.py` pin the happy
path, a stage error path and the schema.

## Real runs

The image must be readable locally (detector, VLM and overlay) and, for the
SAM3 stages (`tighten`/`find_all`), it must be a frame the open generation
on the SAM3 instance already holds - the server has no upload route. A frame
the generation does not hold only costs the find-all calls
(`find_all_error` in the counts), never the run.

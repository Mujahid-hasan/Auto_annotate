# Run sidecars - per-stage box provenance

Status: implemented on `feat/whole-frame-auto-annotation` by
`feat(annotation): record per-stage box provenance sidecars`.
Owner of the pipeline side: `scripts/annotation/experiment/record.py`
(schema constants and `ProvenanceRecorder`). Dashboard/UI code is a separate
change and is not part of this contract.

## Why

`predictions.jsonl` keeps only the boxes that survived the DAG, plus per-stage
counts. It cannot answer "what did this stage see, keep, or throw away?".
The sidecars are an ADDITIVE record of exactly that, so a stage inspector can
draw the tiling grid, the detected boxes, the kept boxes and the dropped
(bad) boxes with filters.

They are **optional artifacts**:

- A run writes a sidecar only when a recording stage actually produced a row.
- Runs made before this change, or arms without `verify`/`detect`, simply do
  not have the file.
- A reader MUST treat a missing file as **"not recorded"**, never as an empty
  stage or an empty frame list.

The required artifacts (`run.json`, `predictions.jsonl`, `stats.jsonl`,
`events.jsonl`, `summary.json`) are unchanged, byte for byte.

## Files

Both live in the run directory, next to `predictions.jsonl`:

| File | Written by | One row per |
|---|---|---|
| `verify_boxes.jsonl` | `verify` stage | box the verify stage evaluated |
| `tiles.jsonl` | `detect` stage | frame the detect stage tiled |

The `tile` DAG entry is an explicit passthrough (a tile is not a `Box`); the
tile geometry is consumed by `detect`, which is where the window plan is
actually used and therefore recorded.

## Common properties

- JSONL: one JSON object per line, UTF-8, LF line endings, canonical JSON
  (sorted keys), written by the same serializer as the other run artifacts.
- Rows are written in run order (frame order of `run.json.frames`).
- `frame` is the manifest basename, the same value `predictions.jsonl` uses,
  so a row joins to its prediction by `frame` (and `tiles.jsonl` by `frame`
  alone).
- Rows are buffered per frame and flushed per frame by the runner
  (`run_arm`), in a `finally`: a crash keeps every completed frame and the
  rows of the frame that failed. At most the open frame can be lost.
- No image data is ever written, and no full prompt: `reply` is bounded.
- Like the other streams, a torn final line is possible after a hard crash;
  readers should ignore a last line that does not parse.

## `verify_boxes.jsonl`

Exact fields (unknown fields are rejected by `validate_verify_row`):

| Field | Type | Values |
|---|---|---|
| `frame` | string | manifest basename |
| `class` | string | canonical box class (`person` / `telehandler` / `mixer`, or whatever the arm's boxes use) |
| `box_xyxy` | number[4] | the box as the stage received it, frame coordinates `[x1, y1, x2, y2]` |
| `score` | number | detector score, `0 <= score <= 1` |
| `decision` | string | `kept` \| `dropped` |
| `reason` | string | `score_gate` \| `clear_negative` \| `ambiguous` \| `verify_error` \| `no_spec` \| `yes` |
| `reply` | string | bounded excerpt, at most 200 characters (see below) |

`reason` maps one-to-one onto the verify stage's outcome:

| `reason` | `decision` | Meaning |
|---|---|---|
| `score_gate` | `kept` | detector score at or above the gate: the VLM was never asked (`verify_skipped` source tag) |
| `yes` | `kept` | the class rule accepted the parsed answers (`verify` source tag) |
| `clear_negative` | `dropped` | the rule said no from a parsed negative, not from a missing answer |
| `ambiguous` | `kept` | the rule said no only because a question went unanswered: kept, counted `ambiguous` |
| `verify_error` | `kept` | service/parse error or nothing usable parsed: kept, counted `verify_error` |
| `no_spec` | `kept` | no discriminator spec for this class: passed through untouched |

`reply` is a diagnostic excerpt, never image data:

- parsed VLM answers as canonical JSON (sorted keys) for `yes`,
  `clear_negative`, `ambiguous`, and for a `verify_error` with nothing usable
  parsed - e.g. `{"boom": true, "tip": "forks"}`;
- the exception text (`"<Type>: <message>"`) for a `verify_error` raised by the
  service or the parser;
- `""` when the VLM was never asked (`score_gate`, `no_spec`).

The recorder truncates `reply` to 200 characters; a reader must not assume it
is complete JSON.

Example rows:

```json
{"box_xyxy": [100.0, 200.0, 300.0, 400.0], "class": "telehandler", "decision": "kept", "frame": "20260907_010840__3391786.jpg", "reason": "yes", "reply": "{\"arm_attached_to_vehicle\": true, \"tip\": \"forks\"}", "score": 0.42}
{"box_xyxy": [10.0, 20.0, 110.0, 220.0], "class": "mixer", "decision": "dropped", "frame": "20260907_010840__3391786.jpg", "reason": "clear_negative", "reply": "{\"drum_visible\": false}", "score": 0.31}
{"box_xyxy": [500.0, 500.0, 900.0, 900.0], "class": "person", "decision": "kept", "frame": "20260907_010841__3391787.jpg", "reason": "score_gate", "reply": "", "score": 0.93}
```

## `tiles.jsonl`

Exact fields (unknown fields are rejected by `validate_tile_row`):

| Field | Type | Values |
|---|---|---|
| `frame` | string | manifest basename |
| `image_size` | integer[2] | `[width, height]` of the frame, both >= 1 |
| `tile_size` | integer | tile edge actually used, >= 1 |
| `overlap` | number | overlap fraction actually used, `0 <= overlap < 1` |
| `windows` | integer[4][] | every tile as `[x, y, w, h]` in frame pixels, row by row, top-left first |

Clipping: the last row/column window is clamped to the frame, so `x + w` may
equal the frame width and the last windows may be smaller than `tile_size`.
The list is exactly what the detector was called on - one entry per detector
call for that frame.

Example (2048x1536 frame, 1024 tile, 0.2 overlap - six windows):

```json
{"frame": "20260907_010840__3391786.jpg", "image_size": [2048, 1536], "overlap": 0.2, "tile_size": 1024, "windows": [[0, 0, 1024, 1024], [819, 0, 1024, 1024], [1638, 0, 410, 1024], [0, 819, 1024, 717], [819, 819, 1024, 717], [1638, 819, 410, 717]]}
```

## Reading from the dashboard

- Check `path.is_file()` before opening; absent means the run predates the
  sidecar or the stage did not run.
- Read line by line; skip a blank or unparseable final line.
- Filter by `frame`, `class`, `decision` and `reason` for the inspector's
  controls.
- Do not derive stage totals from the sidecars: they are a provenance detail,
  `predictions.jsonl.stages` / `stats.jsonl` remain the aggregate source.

## Where the code is

- Schema constants and validators: `scripts/annotation/experiment/record.py`
  (`VERIFY_SIDECAR`, `TILES_SIDECAR`, `VERIFY_ROW_FIELDS`, `VERIFY_DECISIONS`,
  `VERIFY_REASONS`, `REPLY_MAX_CHARS`, `TILE_ROW_FIELDS`,
  `validate_verify_row`, `validate_tile_row`, `ProvenanceRecorder`).
- Writers: `scripts/annotation/experiment/stages/verify.py` (verify rows),
  `scripts/annotation/experiment/stages/detect.py` (tile rows),
  `scripts/annotation/run_arm.py` (per-frame begin/flush).
- Tests: `tests/annotation/experiment/test_provenance.py` and the sidecar
  cases in `tests/annotation/experiment/test_run_arm.py`.

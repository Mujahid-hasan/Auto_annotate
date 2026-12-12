# Auto-Annotate Control Panel — local run

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
# open http://127.0.0.1:8123
python -m pytest tests -q -k dashboard
python tests/dashboard_browser_check.py   # app must be running on 8123
```

The browser check falls back to the bundled ungoogled Chromium when the global
`CHROME_EXECUTABLE_PATH` points at a missing binary, so the command works as written.

Its scored-table assertions only run when local
`reports/model_comparison/<class>/results.json` fixture data is present; without
that data it verifies the "results not yet available" placeholder instead.

Binds to `127.0.0.1` only. No CDN, no external fonts, no telemetry.

Read-only endpoints: `/api/state`, `/api/progress`, `/api/progress/runs`,
`/api/progress/curves`, `/api/metrics`, `/api/curve`,
`/api/charts`, `/api/logs`, `/api/classifier`, `/api/events` (control-action audit),
`/api/stream` (SSE; includes status, GPU and progress).

`/api/progress/runs` is the Progress live-progress view and run selector: a
`now` block (every active run with its status, bar, model/task, elapsed and ETA,
or an explicit reason), the live annotation run, every classifier comparison
run found under the configured roots (`DASHBOARD_RUNS_ROOT`, pathsep-separated;
by default this checkout plus sibling worktrees) in any out-dir layout
(`<class>/progress.json`, `real-run/.../progress.json`, `runs/<id>/...`), merged
by `run_id` and including an in-flight attempt whose artifacts are not fetched
yet, overlapping audit runs, each with its own state, bar, metrics and facts
(value or explicit reason), selected server-side with `?run=<id>`. A run's
`hardware.jsonl` supplies GPU count, VRAM and RAM when it recorded them.

Runs endpoints (`dashboard/runs.py`; run history derived from the audit log):

- `GET /api/runs?range=24h|7d|30d|all&workflow=&status=&q=` - the Runs list view
- `GET /api/runs/{run_id}` - the run report (header, metrics + deltas, charts, artifacts, log)
- `GET /api/runs/{run_id}/artifacts/{artifact_id}` - the run log (JSONL) or a named output file that still exists

The run page is `/runs`; the report is the same page with `?run=<id>`, so a view
can be shared. The `run` export source (preview -> confirm -> write) reuses the
Export machinery: its filter value is a run id validated against the audit log.

Workflow form endpoints (`dashboard/forms.py` formats everything the three form
pages render: labels, help, units, groups, defaults, summaries, results):

- `GET /api/forms/{workflow}` - the formatted form page for `annotation`,
  `crop-verification` or `inference`: at most three visible decisions, the
  Advanced groups, the last run of that workflow and its history rows.
- `POST /api/workflows/{name}/preview` - unchanged payload plus a display-only
  `summary` (plain-word "what will run"); it is part of the hashed payload, so
  the confirmed execute still re-validates it.
- `POST /api/workflows/{name}/execute` - unchanged record plus a display-only
  `view` (result summary, agreement when measured, known cells only).
- `POST /api/infer/{crop|full}/preview` - validates the same allowlisted options
  as the request without calling the model or writing an audit row; returns the
  plain-word summary, prompt fingerprint and, when an existing mount can serve
  it, the input image preview.
- `POST /api/infer/{crop|full}` - unchanged response plus a display-only `view`.

Results and System endpoints (`dashboard/results.py` formats everything the
five pages render; the page modules format nothing):

- `GET /api/classifier/ranking` - Classifier Results: the ranked comparison,
  baseline pinned, dot/bar chart geometry, the extra per-model metrics table,
  the gate-failed models with their reasons, labelled settings and provenance.
- `GET /api/classifier/analysis?model=` - Classifier Analysis: one consolidated
  view per model (PR series per seed, confusion summed over seeds, latency and
  VRAM mean with spread) plus the per-seed detail.
- `GET /api/export/options` - Export: sources, formats, filter allowlists,
  defaults and recent exports.
- `POST /api/export/preview` / `POST /api/export` - unchanged payloads plus the
  preview `view` (rows, columns, exact size, destination, hash) and the written
  `view`; the preview also reports `size_bytes` / `size_label`.
- `GET /api/logs?tail=&range=all|1h|24h|7d&history=0|1` - the tail view;
  `history=0` skips hashing the artifacts (the live poll). `GET /api/logs/sources`
  is the artifact table (file, rows, size, last entry, hash).
- `GET /api/controls` - Controls: grouped named actions with their consequences,
  the class/gate options only Open gate needs, and the summarized history.
- `POST /api/workflows/controls/preview|execute` - unchanged payloads plus the
  display-only `view` (what will run; the plain outcome). The view is not part
  of the hashed preview, so the page sends the preview back without it.

Experiment and hardware endpoints (`dashboard/experiment_api.py`, mounted by
`app.py`; read-only over `reports/experiments/<run_id>/`):

- `GET /api/experiment/runs` - run table rows (arm, split, status, frames, ETA, stage)
- `GET /api/experiment/experiments` - the same runs grouped into EXPERIMENTS: one row per arm·split with its runs nested, each run's local start time, its recorded stage chain and a `current` marker on the experiment of the newest run
- `GET /api/experiment/experiments/{key}` - one experiment's staged narrative (stages in pipeline order, what each does, the recorded settings, the docs' definitions), built from its newest run; `key` is a lookup key, never a path
- `GET /api/experiment/runs/{run_id}` - `run.json` + last stats row + summary if finished + the staged narrative (`stages`) + the frame `gallery` (one labelled item per manifest frame, with image servability)
- `GET /api/experiment/runs/{run_id}/stats?since=<seq>` - stats rows with `seq > since`
- `GET /api/experiment/runs/{run_id}/events?since=<seq>` - event rows (`since` defaults to `-1`: events start at seq 0)
- `GET /api/experiment/runs/{run_id}/stream` - SSE merged stats + events; ends with a `{"type": "done"}` event once the run is finalized (close on it: `EventSource` reconnects otherwise, and without Last-Event-ID resume a reconnect replays the run from the start, so dedupe by `seq`)
- `GET /api/experiment/runs/{run_id}/preview/{frame}` - PNG overlay (bounded thumbnail, cached), predicted boxes solid vs gold dashed; `?plain=1` serves the bare thumbnail (the frame viewer draws its own classified SVG overlay and one legend); `?max=<64..1600>` bounds the thumbnail's long side (the gallery asks for small tiles); `?plain=1&full=1` serves the recorded frame file unmodified (native resolution, original media type) for the viewer's Full detail mode - `max` is refused with it
- `GET /api/experiment/runs/{run_id}/sidecars/{frame}?class=&reason=` - the frame's sidecar view: tiling windows from `tiles.jsonl`, kept/dropped verify boxes from `verify_boxes.jsonl` (server-filtered), mapped into the served image's coordinate space, with "not recorded" notes and malformed-row counts. Both files are optional; a missing one is never an empty stage.
- `GET /api/experiment/runs/{run_id}/outcomes/{frame}?class=&reason=` - per-box outcomes against gold, plus the viewer's `match` block (two tabs, one outcome legend, master layer switches, per-category toggles, correct/wrong stats, summary and mapped boxes) and the per-frame `stage_tabs` strip (pipeline order, one-line purpose, recorded output or "not recorded")
- `GET /api/experiment/compare` - scored results per run (from each run's `results.json`)
- `GET /api/system/live` - live GPU/RAM/CPU snapshot (`gpu` is `null` when NVML is unavailable, never zeros)

`run_id` is allowlisted (`^[0-9A-Za-z_-]+$`, the run store's grammar) and a
`frame` is only a lookup key through the run manifest and
`reports/annotation/gold_set/frame_index.json` - never a path fragment.

The plan's 409 for a still-writing run is deliberately not used: the detail
endpoint is the live view's data source and reports `status: "running"` with
`summary: null` instead; artifacts that only exist after a run finishes
(`results.json`) are simply absent from `compare`.
Supporting modules: `experiment_store.py` (read-only run store and JSONL
tailers), `experiment_view.py` (pure experiment identity/grouping, local-time
labels, the staged narrative, the frame gallery, the stage strip and the scored
result lines), `sidecars.py` (tolerant sidecar parsing,
filtering and overlay geometry), `outcomes.py` (gold matching, the frame
viewer's right/wrong classification, its outcome styles and per-image stats),
`system_probe.py` (NVML/psutil probe)
and `format.py` (the single source of display strings for the API and the UI).

Control actions are preview-then-confirm and write `dashboard/events.jsonl`.
`cancel` stops both scheduled tasks; `resume_last_frame` restarts `annotate_full`,
which continues by frame. `open_gate` only displays the owner's
`reports/confirmation/<class>/gates/<gate>/answers.txt` path — it never writes an
answer or advances a gate. Stage selection is display-only context.

Previews append benign `preview` audit rows by design. The browser check only
previews and cancels, so it writes no `execute` records.

GPU tiles come from `dashboard/state.json`, written only by the one-shot
`gpu_status` action (`scripts/gpu_status.ps1`, one read-only SSH nvidia-smi call).
Nothing polls SSH. The snapshot's age is shown next to the tiles. The old
`release_gpu.ps1 -CheckOnly` command was removed from `gpu_status` because that
switch does not gate its SSH payload and can kill the vLLM server.

The model-comparison panel reads `reports/model_comparison/<class>/results.json`
if present; missing, malformed or in-flight results are never shown as scored.
The control panel's `class` selector is for control actions only: the comparison panel auto-discovers `reports/model_comparison/<class>/results.json` and does not filter by that selector.

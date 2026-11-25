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

Read-only endpoints: `/api/state`, `/api/progress`, `/api/metrics`, `/api/curve`,
`/api/charts`, `/api/logs`, `/api/classifier`, `/api/events` (control-action audit),
`/api/stream` (SSE; includes status, GPU and progress).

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

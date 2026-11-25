"""FastAPI routes for the local auto-annotation control panel."""

import asyncio
from collections.abc import AsyncIterable

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

from dashboard import charts, classifier, config, logs, metrics, state
from dashboard.actions import COMMANDS, DISPLAY_ONLY_ACTIONS
from dashboard.actions import execute as do_execute
from dashboard.actions import preview as do_preview
from dashboard.events import append_event, read_events

app = FastAPI(title="Auto-Annotate Control Panel")
app.mount("/static", StaticFiles(directory=config.DASHBOARD_DIR / "static"), name="static")


def snapshot():
    return {
        "server": state.server_snapshot(),
        "gpu": state.gpu_snapshot(),
        "lock": state.lock_snapshot(),
        "tasks": state.task_snapshot(),
        "metrics_available": sorted(config.SCORES_FILES),
        "progress": state.progress_from_file(),
    }


@app.get("/api/status")
def status():
    return {"ok": True}


@app.get("/")
def index():
    # Task 9 supplies the real static/index.html; until then serve a shell so
    # the health check still returns 200. No new files are created here.
    path = config.DASHBOARD_DIR / "static" / "index.html"
    if path.is_file():
        return FileResponse(path)
    return HTMLResponse("<!doctype html><html><body>Dashboard shell pending</body></html>")


@app.get("/api/state")
def api_state():
    return snapshot()


@app.get("/api/progress")
def api_progress(planned: int = Query(config.PLANNED_FRAMES, ge=1, le=100000)):
    return state.progress_from_file(planned=planned)


@app.get("/api/metrics")
def api_metrics():
    return {key: metrics.load_scores(path) for key, path in config.SCORES_FILES.items()}


@app.get("/api/curve")
def api_curve(key: str = "crop-verification/telehandler"):
    if key not in config.CURVE_FILES:
        raise HTTPException(status_code=400, detail="unknown curve key")
    return metrics.load_curve(config.CURVE_FILES[key])


@app.get("/api/charts")
def api_charts():
    curves = {key: metrics.load_curve(path) for key, path in config.CURVE_FILES.items()}
    payload = charts.chart_payload(curves)
    payload["progress"] = state.progress_from_file()
    return payload


@app.get("/api/classifier")
def api_classifier():
    result = classifier.load_results()
    if result is None:
        return {"status": "unavailable", "message": "results not yet available",
                "primary": [], "secondary": [], "scored": [], "in_flight": [],
                "split_id": "not recorded",
                "source_path": None, "source_sha256": None}
    scored, in_flight = classifier.split_rows(result)
    return {"status": result["status"],
            "message": classifier.availability_message(result),
            "primary": result.get("primary", []),
            "secondary": result.get("secondary", []),
            "scored": scored, "in_flight": in_flight,
            "split_id": result.get("split_id", "not recorded"),
            "source_path": result.get("source_path"),
            "source_sha256": result.get("source_sha256")}


@app.get("/api/events")
def api_events(tail: int = Query(100, ge=1, le=1000)):
    return read_events(config.EVENTS_PATH, tail)


@app.get("/api/logs")
def api_logs(tail: int = Query(50, ge=1, le=200)):
    return logs.logs_payload(tail)


@app.get("/api/stream", response_class=EventSourceResponse)
async def stream() -> AsyncIterable[dict]:
    while True:
        # snapshot() performs blocking I/O; keep it off the ASGI event loop.
        yield await asyncio.to_thread(snapshot)
        await asyncio.sleep(config.POLL_SECONDS)


@app.post("/api/actions/preview")
def api_preview(payload: dict):
    action = payload.get("action")
    if not isinstance(action, str) or (action not in COMMANDS
                                       and action not in DISPLAY_ONLY_ACTIONS):
        raise HTTPException(status_code=400, detail=f"action {action!r} is not allowlisted")
    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(status_code=400, detail="options must be a dict")
    guard = _gpu_owner_guard(action)
    if guard:
        raise HTTPException(status_code=409, detail=guard)
    extra = {}
    if action == "resume_last_frame":
        extra = state.progress_from_file()
    try:
        return do_preview(action, options=options, events_path=config.EVENTS_PATH,
                          extra_checks=extra)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _gpu_owner_guard(action):
    """One operator on the GPU box: refuse launch/release while the harness runs or the runner holds the lock."""
    if action not in config.GPU_OWNED_ACTIONS:
        return None
    # Amendment A.1: classifier.load_progress is added in Task 6. Resolve it
    # defensively so this task stays self-contained and picks it up later.
    reader = getattr(classifier, "load_progress", None)
    try:
        progress = reader() if callable(reader) else None
    except Exception:
        progress = None  # a broken reader must not leak a 500; treat as unknown
    # This guard deliberately runs before confirm/hash validation. A 409 while
    # the harness or runner owns the box is acceptable fail-closed behavior.
    if isinstance(progress, dict) and progress.get("status") == "running":
        return "classifier run in progress - GPU launch/release disabled (owner must be told before launch)"
    if (state.lock_snapshot() or {}).get("state") == "held":
        return "VLM runner lock held - GPU launch/release disabled"
    return None


def _execute(payload):
    preview = payload.get("preview")
    action = preview.get("action") if isinstance(preview, dict) else None
    guard = _gpu_owner_guard(action)
    if guard:
        raise HTTPException(status_code=409, detail=guard)
    record = do_execute(payload.get("preview"), payload.get("confirm") is True,
                        events_path=config.EVENTS_PATH)
    if record.get("target") == "gpu_status" and record.get("result") == "ok":
        try:
            snap = state.write_gpu_snapshot(record.get("stdout"))
            record["gpu_snapshot"] = {"ts": snap["ts"],
                                      "rows": len(state.parse_gpu_csv(snap["nvidia_smi"]))}
        except ValueError as exc:
            record["gpu_snapshot_error"] = str(exc)
            append_event(config.EVENTS_PATH, {"action": "gpu_snapshot",
                                              "result": "failed", "reason": str(exc)})
    return record


@app.post("/api/actions/execute")
def api_execute(payload: dict):
    try:
        return _execute(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

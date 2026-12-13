"""FastAPI routes for the local auto-annotation control panel."""

import asyncio
from collections.abc import AsyncIterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.sse import EventSourceResponse
from fastapi.staticfiles import StaticFiles

from dashboard import (annotation_progress, charts, classifier, compute, config,
                       exporters, forms, gpu_strip, gpu_telemetry, inference, logs,
                       metrics, operators, overview, progress, results, routes, runs,
                       settings as settings_mod, state,
                       workflows as workflows_mod)
from dashboard.actions import COMMANDS, DISPLAY_ONLY_ACTIONS
from dashboard.actions import execute as do_execute
from dashboard.actions import preview as do_preview
from dashboard.events import append_event, read_events
from dashboard import experiment_api, experiment_progress, single_api

app = FastAPI(title="Auto-Annotate Control Panel")
app.include_router(experiment_api.router)
app.include_router(single_api.router)
app.mount("/static", StaticFiles(directory=config.DASHBOARD_DIR / "static"), name="static")

# The gold-set annotation tool is standalone; the Annotation dashboard page
# only links to it. Serve its files and the source images so the link works on
# whatever host/port the dashboard is running on.
GOLD_SET_DIR = config.REPORTS / "annotation" / "gold_set"
if GOLD_SET_DIR.is_dir():
    app.mount("/gold", StaticFiles(directory=GOLD_SET_DIR), name="gold")
app.mount("/Datasets", StaticFiles(directory=config.REPO / "Datasets"), name="datasets")

# The existing static mounts, as repo-relative roots: the only places an
# inference input image can be served from. The form preview never invents a URL.
def _image_mounts():
    mounts = [{"url": "/Datasets", "root": "Datasets"}]
    if GOLD_SET_DIR.is_dir():
        mounts.append({"url": "/gold", "root": "reports/annotation/gold_set"})
    return mounts


def snapshot():
    return {
        "server": state.server_snapshot(),
        "gpu": state.gpu_snapshot(),
        "lock": state.lock_snapshot(),
        "tasks": state.task_snapshot(),
        "metrics_available": sorted(config.SCORES_FILES),
        # The formatted Progress view rides the same read, so the page updates
        # live from the SSE snapshot without formatting anything in JS.
        "progress": state.progress_from_file(view_builder=progress.build_progress_view),
    }


@app.get("/api/status")
def status():
    return {"ok": True}


@app.get("/api/settings/{workflow}")
def api_settings_get(workflow: str):
    try:
        return settings_mod.get_settings(workflow)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/settings/{workflow}")
def api_settings_post(workflow: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    try:
        return settings_mod.save_settings(workflow, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/annotation/gold/progress")
def api_gold_progress_get():
    """Read the durable gold-set copy, or an honest not_found."""
    return annotation_progress.load()


@app.post("/api/annotation/gold/progress")
def api_gold_progress_post(payload: Any = Body(...)):
    """Schema-validate then atomically persist gold-set progress."""
    if not isinstance(payload, dict):
        try:
            append_event(config.EVENTS_PATH, {"action": "gold_progress_refused",
                                              "result": "refused",
                                              "reason": "progress must be an object"})
        except OSError:
            pass
        raise HTTPException(status_code=400, detail="progress must be an object")
    try:
        document = annotation_progress.save(payload, now=payload.get("saved_at"))
    except ValueError as exc:
        try:
            append_event(config.EVENTS_PATH, {"action": "gold_progress_refused",
                                              "result": "refused", "reason": str(exc)})
        except OSError:
            pass
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        append_event(config.EVENTS_PATH, {"action": "gold_progress_save",
                                          "result": "ok", "saved_at": document["saved_at"],
                                          "frames": len(document["frames"])})
    except OSError:
        pass
    return document


_STATIC_DIR = config.DASHBOARD_DIR / "static"


def _serve_page(filename):
    entry = routes.PAGE_BY_FILE.get(filename)
    if entry is None:
        raise ValueError("page not allowlisted")
    return FileResponse(routes.page_path(entry))


def _page_route(filename):
    # Deviation from the plan: a lambda with `filename=_filename` makes FastAPI
    # expose `filename` as an optional query parameter, allowing arbitrary file
    # reads via /progress?filename=../app.py. A zero-argument closure has no
    # client-controllable parameter.
    def endpoint():
        return _serve_page(filename)
    return endpoint


# Every page route, "/" included, is declared once in dashboard/routes.py.
for _route, _filename in routes.PAGE_FILES.items():
    app.add_api_route(_route, _page_route(_filename), methods=["GET"],
                      include_in_schema=False)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """The icon browsers request by convention; every page also links it."""
    return FileResponse(_STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/nav")
def api_nav():
    """The shell's navigation, straight from the manifest."""
    return routes.nav_payload()


@app.get("/api/state")
def api_state():
    return snapshot()


# --- Operator console: narrow, same-origin host/GPU endpoints -----------------
# Every remote contact goes through the allowlist in dashboard.actions. The
# browser can never choose an SSH target or read a foreign origin.

@app.get("/api/operator/hosts")
def api_operator_hosts():
    # Each row carries its one-line strip entry (dashboard.gpu_strip), so the
    # shell strip and the Compute widget read the same single payload.
    return gpu_strip.decorate(operators.hosts_snapshot())


@app.post("/api/operator/hosts/{host}/connect")
def api_operator_connect(host: str):
    try:
        return operators.connect(host)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/operator/hosts/disconnect")
def api_operator_disconnect():
    """Legacy all-host disconnect; per-host control uses the route below."""
    return operators.disconnect()


@app.post("/api/operator/hosts/{host}/disconnect")
def api_operator_disconnect_host(host: str):
    try:
        return operators.disconnect(host)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def _ssh_sample(host):
    """The explicit fallback: at most one SSH connection, then its outcome is persisted."""
    action = host["status_action"]
    if action not in COMMANDS:
        raise HTTPException(status_code=400, detail="host probe is not allowlisted")
    try:
        preview = await asyncio.to_thread(
            do_preview, action, events_path=config.EVENTS_PATH)
        # Telemetry must not hold the UI in "Sampling…" forever. The probe is
        # read-only; a slow probe becomes an honest failure sample, not a hang.
        record = await asyncio.to_thread(
            do_execute, preview, True, config.EVENTS_PATH, timeout=60)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not isinstance(record, dict):
        record = {}
    stdout = record.get("stdout") or ""
    try:
        if record.get("result") != "ok" or not stdout.strip():
            raise ValueError(record.get("stderr") or "gpu_status probe failed")
        sample = await asyncio.to_thread(
            operators.parse_gpu_sample, stdout, host["id"])
    except ValueError as exc:
        await asyncio.to_thread(operators.record_ssh_attempt, host["id"], False)
        _, retry_at = await asyncio.to_thread(
            operators.ssh_sample_allowed, host["id"])
        return await asyncio.to_thread(
            operators.record_failure, host["id"], str(exc), retry_at=retry_at)
    # A parsed measurement is the only success; it resets the backoff.
    await asyncio.to_thread(operators.record_ssh_attempt, host["id"], True)
    return sample


async def _sample_host(host, allow_ssh=False):
    """One allowlisted probe for one connected host, HTTP first.

    The agent is read over HTTP with one bounded request and no retry. SSH is
    spent only when the payload explicitly asks for it *and* the persisted
    cooldown allows it; HTTP outcomes never touch the fallback state.
    """
    try:
        body = await asyncio.to_thread(gpu_telemetry.fetch_status, host)
        return await asyncio.to_thread(
            operators.parse_agent_status, body, host["id"])
    except (gpu_telemetry.AgentUnreachable, ValueError):
        pass  # fall through: no usable HTTP measurement
    allowed, retry_at = await asyncio.to_thread(
        operators.ssh_sample_allowed, host["id"])
    if allow_ssh and allowed:
        return await _ssh_sample(host)
    reason = gpu_telemetry.fallback_reason(retry_at)
    return await asyncio.to_thread(
        operators.record_failure, host["id"], reason,
        retry_at=None if allowed else retry_at)


@app.post("/api/operator/gpu/sample")
async def api_operator_gpu_sample(payload: dict | None = Body(default=None)):
    """Sample the named connected host, or every connected host in one call.

    A single target keeps the original response shape. Multiple targets return
    {"samples": [...]} so no host overwrites another host's telemetry.

    ``allow_ssh`` is honoured only for a single named host: the automatic page
    tick sends false, and only the manual click sends true. Anything else is
    forced to the HTTP-only path, so no automatic request can spend SSH.
    """
    payload = payload if isinstance(payload, dict) else {}
    requested = payload.get("host")
    allow_ssh = payload.get("allow_ssh") is True and requested is not None
    connected_ids = [h["id"] for h in operators.hosts_snapshot() if h.get("connected")]
    if not connected_ids:
        raise HTTPException(status_code=409, detail="no host connected")
    if requested is not None and requested not in connected_ids:
        raise HTTPException(status_code=400, detail="host is not connected")
    snapshot = {h["id"]: h for h in operators.hosts_snapshot()}
    targets = [requested] if requested is not None else connected_ids
    samples = []
    for host_id in targets:
        samples.append(await _sample_host(snapshot[host_id], allow_ssh))
    if len(samples) == 1:
        return samples[0]
    return {"ts": operators.now(), "samples": samples}


@app.get("/api/operator/compute")
def api_operator_compute(hours: int = Query(1)):
    """The formatted Compute page view (dashboard.compute): read-only."""
    if hours not in compute.RANGES:
        raise HTTPException(status_code=400,
                            detail=f"hours must be one of {list(compute.RANGES)}")
    return compute.compute_view(
        operators.hosts_snapshot(),
        operators.history(limit=config.GPU_SAMPLE_LIMIT),
        read_events(config.EVENTS_PATH, 5000),
        hours=hours,
    )


@app.get("/api/operator/gpu/history")
def api_operator_gpu_history(
        host: str | None = None,
        limit: int = Query(60, ge=1, le=config.GPU_SAMPLE_LIMIT)):
    if host is not None and host not in operators.HOSTS:
        raise HTTPException(status_code=400, detail=f"unknown host {host!r}")
    return operators.history(host, limit)


@app.post("/api/operator/gpu/select")
def api_operator_gpu_select(payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    try:
        return operators.select_gpu(payload.get("host"), payload.get("index"),
                                    payload.get("confirm") is True)
    except operators.OccupiedGpuError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/operator/job")
def api_operator_job():
    return state.active_job()


@app.get("/api/operator/summary")
def api_operator_summary():
    job = state.active_job()
    hosts = operators.hosts_snapshot()
    attention = operators.attention_line(job, hosts)
    runs = operators.recent_runs()
    return {"job": job, "hosts": hosts, "attention": attention,
            "recent_runs": runs,
            # The arrival page renders this formatted view; the raw keys above
            # stay for existing API consumers.
            "overview": overview.overview_payload(job, attention, runs)}


@app.get("/api/progress")
def api_progress(planned: int = Query(config.PLANNED_FRAMES, ge=1, le=100000)):
    # Existing keys are unchanged; `view` is the formatted page view.
    return state.progress_from_file(planned=planned,
                                    view_builder=progress.build_progress_view)


@app.get("/api/progress/runs")
def api_progress_runs(run: str = Query("")):
    """The run selector and the selected run's facts (dashboard/progress.py).

    The annotation run comes from the live progress snapshot; classifier
    comparison runs from every class folder's progress.json; audit runs from
    the same derivation the Runs page uses; GPU facts from the stored samples.
    Selection is server-side (`?run=<id>`), so the page only renders it.
    """
    snapshot = state.progress_from_file(view_builder=progress.build_progress_view)
    return progress.build_runs_view(
        snapshot,
        classifier_runs=classifier.run_attempts(),
        audit_runs=_current_runs(),
        hardware_samples=operators.history(limit=config.GPU_SAMPLE_LIMIT),
        now_ts=state.now(),
        requested=run,
        # The errors chart is diagnosis of this run, so it renders in its detail.
        annotation_rows=state.read_jsonl(config.LIVE_PROGRESS_PATH),
    )


# --- Runs: history derived from the audit log, never invented -----------------
# The Runs page reads only these endpoints. Run identity, status, filters and
# every display string are built in dashboard/runs.py from the real event rows;
# artifact downloads are re-resolved from the run's own events server-side, so
# the browser can never choose a path.

def _audit_events():
    return runs.audit_events()


def _job_running():
    try:
        return (state.active_job() or {}).get("state") == "running"
    except Exception:
        return False


def _file_size(path):
    try:
        return Path(path).stat().st_size
    except OSError:
        return None


def _current_runs():
    return runs.build_runs(_audit_events(), now_ts=state.now(),
                           job_running=_job_running())


@app.get("/api/runs")
def api_runs(range_: str = Query("24h", alias="range"),
             workflow: str = Query(""), status: str = Query(""),
             q: str = Query("")):
    """The Runs list view: filtered rows, filters and the teaching empty state."""
    try:
        return runs.runs_page(_audit_events(),
                              {"range": range_, "workflow": workflow,
                               "status": status, "q": q},
                              now_ts=state.now(), job_running=_job_running(),
                              file_size=_file_size)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/runs/{run_id}")
def api_run_report(run_id: str):
    """The run report: header, metrics with deltas, charts, artifacts, log."""
    all_runs = _current_runs()
    run = runs.find_run(all_runs, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return runs.run_report(
        run, all_runs, now_ts=state.now(),
        gpu_samples=operators.history(limit=config.GPU_SAMPLE_LIMIT),
        progress_rows=state.read_jsonl(config.LIVE_PROGRESS_PATH),
        file_size=_file_size)


@app.get("/api/runs/{run_id}/artifacts/{artifact_id}")
def api_run_artifact(run_id: str, artifact_id: str):
    """One artifact of one run: its log, or a named output file that exists."""
    run = runs.find_run(_current_runs(), run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    if artifact_id == "log":
        text = runs.log_text(run)
        return Response(content=text, media_type="application/x-ndjson",
                        headers={"Content-Disposition":
                                 f'attachment; filename="{run["id"]}.jsonl"'})
    path = runs.artifact_path(run, artifact_id)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="artifact not found")
    return FileResponse(path, filename=path.name)


# --- Workflow forms: the formatted view of the three workflow pages ----------
# Labels, help, units, groups, defaults, the what-will-run summary, result
# views and history rows are all built in dashboard/forms.py; the page modules
# render them. The existing action endpoints keep their exact semantics.

@app.get("/api/forms/{workflow}")
def api_forms(workflow: str):
    """Everything /annotation, /crop-verification and /inference render on load."""
    if workflow not in forms.WORKFLOWS:
        raise HTTPException(status_code=400,
                            detail=f"workflow {workflow!r} is not allowlisted")
    try:
        settings_payload = settings_mod.get_settings(workflow)
        defaults_payload = settings_mod.defaults(workflow)
        all_runs = _current_runs()
        mine = [run for run in all_runs if run["workflow"] == workflow]
        now = runs.parse_ts(state.now())
        entries = [{"row": runs.run_row(run, now, file_size=_file_size),
                    "events": [item["raw"] for item in run["events"]]}
                   for run in mine]
        artifacts = (runs.collect_artifacts(mine[0], file_size=_file_size)
                     if mine else [])
        return forms.page_view(workflow, settings_payload, defaults_payload,
                               entries=entries, artifacts=artifacts,
                               class_choices=config.CLASSES)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/progress/curves")
def api_progress_curves():
    """The two per-arm reference charts and the on-demand drill-down catalog.

    Each curve file's recorded write time is passed along so the charts can say
    how old their data is instead of looking live next to live progress.
    """
    curves = {key: metrics.load_curve(path) for key, path in config.CURVE_FILES.items()}
    score_points = [point for path in config.SCORES_FILES.values()
                    for point in metrics.load_scores(path)]
    recorded = {}
    for key, path in config.CURVE_FILES.items():
        try:
            recorded[key] = datetime.fromtimestamp(
                Path(path).stat().st_mtime, timezone.utc).isoformat()
        except OSError:
            continue
    return progress.build_curve_view(curves, score_points, now_ts=state.now(),
                                     recorded=recorded)


# Status-only preview of the long experiment plan. Kept under /api/experiment/*
# because /api/progress is the existing frame-ETA endpoint and must not change.
@app.get("/api/experiment/progress")
def api_experiment_progress():
    return experiment_progress.load()


@app.get("/experiment/progress", response_class=HTMLResponse, include_in_schema=False)
def experiment_progress_page():
    return HTMLResponse(experiment_progress.render_html(experiment_progress.load()))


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
    return classifier.classifier_payload()


# --- Results/System pages: the formatted views (slice 7) ---------------------
# Every display string is built in dashboard/results.py; these endpoints only
# read the real payloads. The existing endpoints keep their exact keys.

@app.get("/api/classifier/ranking")
def api_classifier_ranking():
    """Classifier Results: the ranked comparison, baseline pinned."""
    return results.results_page(classifier.load_results(),
                                results.classifier_settings(),
                                classifier.load_progress())


@app.get("/api/classifier/analysis")
def api_classifier_analysis(model: str = Query("")):
    """Classifier Analysis: one consolidated view for one model."""
    return results.analysis_page(classifier.load_results(), model or None)


@app.post("/api/infer/{target}/preview")
def api_infer_preview(target: str, payload: dict):
    """What the request would send, in plain words - no model call, no audit row."""
    if target not in ("crop", "full"):
        raise HTTPException(status_code=400,
                            detail=f"inference target {target!r} is not allowlisted")
    options = payload.get("options") if isinstance(payload, dict) else None
    allowed = inference.CROP_FIELDS if target == "crop" else inference.FULL_FIELDS
    try:
        validated = inference.validate(options or {}, allowed, target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    options_out, prompt, digest, image_path = validated
    return forms.inference_summary(target, options_out, prompt, digest,
                                   image_path, mounts=_image_mounts(),
                                   image_exists=image_path.is_file())


@app.post("/api/infer/crop")
async def api_infer_crop(payload: Any = Body(...)):
    options, prompt, digest, image_path = inference.prepare(payload, inference.CROP_FIELDS, "crop")
    try:
        raw = await asyncio.to_thread(inference.call, options, prompt, image_path)
    except Exception as exc:
        response = inference.failure("crop", options, digest, str(exc))
        response["view"] = forms.inference_result_view("crop", response)
        return response
    result_rows = inference.rows("crop", raw, inference.provenance(options, digest))
    inference.record("crop", options, digest, "ok", len(result_rows))
    response = {"status": "ok", "rows": result_rows, "warning": None}
    response["view"] = forms.inference_result_view("crop", response)
    return response


@app.post("/api/infer/full")
async def api_infer_full(payload: Any = Body(...)):
    options, prompt, digest, image_path = inference.prepare(payload, inference.FULL_FIELDS, "full")
    try:
        raw = await asyncio.to_thread(inference.call, options, prompt, image_path)
    except Exception as exc:
        response = inference.failure("full", options, digest, str(exc))
        response["view"] = forms.inference_result_view("full", response)
        return response
    result_rows = inference.rows("full", raw, inference.provenance(options, digest))
    if options["save_crops"]:
        await asyncio.to_thread(inference.save_crops, result_rows, image_path, digest)
    inference.record("full", options, digest, "ok", len(result_rows))
    response = {"status": "ok", "rows": result_rows, "warning": None}
    response["view"] = forms.inference_result_view("full", response)
    return response


@app.get("/api/export/options")
def api_export_options():
    """Export page skeleton: sources, formats, filters, defaults, recent exports."""
    return results.export_page(events=read_events(config.EVENTS_PATH, 2000))


@app.post("/api/export/preview")
async def api_export_preview(payload: Any = Body(...)):
    result = await asyncio.to_thread(exporters.preview, payload)
    # Additive display view; the contract keys above are unchanged.
    result["view"] = results.export_preview_view(
        result, payload if isinstance(payload, dict) else None)
    return result


@app.post("/api/export")
async def api_export(payload: Any = Body(...)):
    result = await asyncio.to_thread(exporters.write, payload)
    result["view"] = results.export_written_view(result)
    return result


@app.get("/api/events")
def api_events(tail: int = Query(100, ge=1, le=1000)):
    return read_events(config.EVENTS_PATH, tail)


@app.get("/api/logs")
def api_logs(tail: int = Query(50, ge=1, le=200),
             range_: str = Query("all", alias="range"),
             history: bool = Query(True)):
    """The log tail. ``history=0`` skips hashing the artifacts (the live poll)."""
    if range_ not in logs.RANGES:
        raise HTTPException(status_code=400,
                            detail=f"range must be one of {list(logs.RANGES)}")
    payload = logs.logs_payload(tail, range_name=range_, include_history=history)
    payload["view"] = results.logs_page(payload, range_)
    return payload


@app.get("/api/logs/sources")
def api_log_sources():
    """The log artifacts with their sizes and hashes, fetched after the tail."""
    return results.sources_page(logs.run_history())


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
    # Resolve the reader defensively. A missing or broken reader must fail
    # closed, never turn into an unguarded launch/release or a 500.
    reader = getattr(classifier, "any_progress_running", None)
    if not callable(reader):
        return "classifier progress reader unavailable - GPU launch/release disabled (owner must confirm the box is free)"
    try:
        running = reader()
    except Exception:
        return "classifier progress reader unavailable - GPU launch/release disabled (owner must confirm the box is free)"
    # This guard deliberately runs before confirm/hash validation. A 409 while
    # the harness or runner owns the box is acceptable fail-closed behavior.
    if running:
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


@app.get("/api/controls")
def api_controls():
    """Controls page: grouped named actions, option lists, summarized history."""
    return results.controls_page(_current_runs(), state.now(),
                                 tuple(COMMANDS), DISPLAY_ONLY_ACTIONS,
                                 config.CLASSES, config.GATES)


@app.post("/api/workflows/{name}/preview")
def api_workflow_preview(name: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    action = payload.get("action")
    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise HTTPException(status_code=400, detail="options must be a dict")
    try:
        result = workflows_mod.preview(
            name, action, options=options, events_path=config.EVENTS_PATH,
            view_builder=forms.preview_summary if name in forms.WORKFLOWS else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # Additive display view; it is not part of the hashed preview payload, so
    # the page sends the preview back without it on execute.
    if name == "controls":
        result["view"] = results.control_preview_view(result)
    return result


@app.post("/api/workflows/{name}/execute")
async def api_workflow_execute(name: str, payload: dict):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be a dict")
    preview = payload.get("preview")
    action = preview.get("action") if isinstance(preview, dict) else None
    guard = _gpu_owner_guard(action)
    if guard:
        raise HTTPException(status_code=409, detail=guard)
    try:
        record = await asyncio.to_thread(
            workflows_mod.execute, name, preview,
            payload.get("confirm") is True, config.EVENTS_PATH)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # Additive display view; the record's own keys are unchanged.
    if isinstance(record, dict) and name in forms.WORKFLOWS:
        record["view"] = forms.result_view(name, record)
    elif isinstance(record, dict) and name == "controls":
        record["view"] = results.control_result_view(record)
    return record

# --- Experiment dashboard pages (Phase 6, Task 6.4) -------------------------
# The experiment views answer questions about one experiment, not about the
# day-to-day control panel, so they live in their own directory; dashboard/
# routes.py registers them (page_dir="experiment_pages") and the generic page
# loop above serves them. The mapping below stays the explicit allowlist the
# experiment page helper checks, and nothing is registered twice.
EXPERIMENT_PAGES_DIR = config.DASHBOARD_DIR / "experiment_pages"
EXPERIMENT_PAGE_FILES = {
    page["route"]: page["page_file"] for page in routes.PAGES
    if page.get("page_dir") == "experiment_pages"
}


def _experiment_page(filename: str):
    """Serve one allowlisted experiment page."""
    if filename not in EXPERIMENT_PAGE_FILES.values():
        raise ValueError("page not allowlisted")
    return FileResponse(EXPERIMENT_PAGES_DIR / filename)

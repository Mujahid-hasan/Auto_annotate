"""HTTP surface for the single-image page: ``/api/single/*``.

Every route is a thin wrapper over ``dashboard/single_runs.py``; containment,
the arm allowlist and the upload validation live there and this module only
maps their exceptions to status codes. Blocking work (PIL validation, the
subprocess spawn) runs in a worker thread, so no request waits on the run.

    GET  /api/single/runs                         runs + arms + upload limits + job
    GET  /api/single/runs/{run_id}                one run: header, stages, drills, artifacts
    GET  /api/single/runs/{run_id}/artifact/{id}  overlay / panels / summary / sidecars
    GET  /api/single/services                    preflight: the three GPU services up/down
    POST /api/single/upload                      multipart image -> stored token
    POST /api/single/start                       {upload, arm, confirm: true[, override: true][, manage_services: true]}
    GET  /api/single/job                         the current or last job
    POST /api/single/job/cancel                  terminate the running job

The start route probes the GPU services first and refuses while one is down
(HTTP 409 naming what to start) unless the payload carries ``override: true``
- the page's explicit "start anyway" confirmation - or ``manage_services:
true``, the page's managed mode where the runner starts and stops the services
itself.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from dashboard import single_runs

router = APIRouter()


@router.get("/api/single/runs")
def api_single_runs() -> dict:
    """The run list plus everything the start form needs on load."""
    return {
        "runs": single_runs.list_runs(),
        "arms": single_runs.list_arms(),
        "upload": single_runs.upload_limits(),
        "job": single_runs.job_view(),
    }


@router.get("/api/single/runs/{run_id}")
def api_single_run(run_id: str) -> dict:
    try:
        return single_runs.load_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/single/runs/{run_id}/artifact/{artifact_id}")
def api_single_artifact(run_id: str, artifact_id: str):
    try:
        path, media_type, _label = single_runs.artifact_path(run_id, artifact_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type=media_type)


@router.get("/api/single/services")
def api_single_services() -> dict:
    """The start preflight: each GPU service up/down, with a short timeout."""
    return single_runs.probe_services()


@router.post("/api/single/upload")
async def api_single_upload(file: UploadFile = File(...)) -> dict:
    """Validate with PIL and store under the dashboard's upload directory."""
    # One byte past the limit is enough for save_upload to refuse it.
    data = await file.read(single_runs.MAX_UPLOAD_BYTES + 1)
    try:
        return await asyncio.to_thread(
            single_runs.save_upload, file.filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _start(payload: dict) -> dict:
    """Resolve both allowlisted inputs, probe the services, spawn.

    Runs off the event loop: the probe is at most a couple of seconds per
    service (in parallel) and the spawn returns immediately.
    """
    image = single_runs.upload_path(payload.get("upload"))
    arm = single_runs.arm_path(payload.get("arm"))
    manage_services = payload.get("manage_services") is True
    single_runs.ensure_services(override=payload.get("override") is True,
                               manage_services=manage_services)
    return single_runs.start_job(image=image, arm_path=arm,
                                 manage_services=manage_services)


@router.post("/api/single/start")
async def api_single_start(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="payload must be an object")
    if payload.get("confirm") is not True:
        raise HTTPException(
            status_code=400, detail="start requires explicit confirm=true")
    try:
        return await asyncio.to_thread(_start, payload)
    except single_runs.ServicesDown as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except single_runs.JobBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/single/job")
def api_single_job() -> dict:
    return single_runs.job_view()


@router.post("/api/single/job/cancel")
async def api_single_cancel() -> dict:
    try:
        return await asyncio.to_thread(single_runs.cancel_job)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

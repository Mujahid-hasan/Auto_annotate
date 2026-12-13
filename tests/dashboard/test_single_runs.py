"""Single-image runs: listing, containment, uploads, arms and the job manager.

Every fixture lives in ``tmp_path``: no real run under ``reports/single/`` is
read, no upload is stored in the dashboard and no runner process is spawned -
the job tests inject a fake ``spawn`` and read the recorded argv.
"""

import http.server
import io
import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import single_runs
from dashboard.app import app

client = TestClient(app)

RUN_ID = "20261211T180227Z__pilot_A4"
OTHER_ID = "20261210T100000Z__older"


# --- Fixtures and helpers ---------------------------------------------------

@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Point every write root at tmp_path and start each test with no job."""
    monkeypatch.setattr(single_runs, "SINGLE_ROOT", tmp_path / "single")
    monkeypatch.setattr(single_runs, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(single_runs, "JOB_LOG_DIR", tmp_path / "jobs")
    monkeypatch.setattr(single_runs, "ARMS_DIR", tmp_path / "arms")
    monkeypatch.setattr(single_runs, "RUNNER", tmp_path / "run_single.py")
    monkeypatch.setattr(single_runs, "MANAGED_RUNNER",
                        tmp_path / "run_single_managed.py")
    monkeypatch.setattr(single_runs, "_JOB", None)
    monkeypatch.setattr(single_runs, "_JOB_PROCESS", None)
    (tmp_path / "single").mkdir()
    (tmp_path / "arms").mkdir()
    return tmp_path


def box(cls="person", score=0.9, xyxy=(1.0, 2.0, 30.0, 40.0), sources=None):
    return {"class": cls, "box_xyxy": list(xyxy), "score": score,
            "sources": list(sources or ["detect"])}


def stage(name, counts=None, boxes_in=(), boxes_out=(), error=None, **extra):
    entry = {"stage": name, "service": None, "params": {},
             "elapsed_ms": 1.5, "counts": dict(counts or {}),
             "boxes_in": list(boxes_in), "boxes_out": list(boxes_out),
             "error": error}
    entry.update(extra)
    return entry


def payload(status="ok", stages=None, final_boxes=None, error=None, **overrides):
    body = {
        "schema": 1, "status": status,
        "generated_at": "2026-12-11T18:10:29Z", "wall_s": 12.5,
        "image": {"path": "Datasets/x.jpg", "name": "x.jpg",
                  "width": 320, "height": 240},
        "arm": {"arm": "A4", "name": "detector_verify_find_all", "seed": 0,
                "config_path": "configs/experiments/a4_find_all.json",
                "config_sha256": "a" * 64},
        "services": {"yolo11l": "http://127.0.0.1:8092"},
        "stages": stages if stages is not None else [
            stage("tile", {"in": 0, "out": 0},
                  tile={"image_size": [320, 240], "tile_size": 160,
                        "overlap": 0.25,
                        "windows": [[0, 0, 160, 160], [160, 0, 160, 160]]}),
            stage("detect", {"in": 0, "out": 2, "below_conf": 1},
                  boxes_out=[box(), box("mixer", 0.5)],
                  detections=[
                      {"tile_index": 0, "tile": [0, 0, 160, 160],
                       "class": "person", "score": 0.9,
                       "box": [1.0, 2.0, 30.0, 40.0], "sources": ["detect"],
                       "frame_box": [1.0, 2.0, 30.0, 40.0], "kept": True},
                      {"tile_index": 1, "tile": [160, 0, 160, 160],
                       "class": "mixer", "score": 0.5,
                       "box": [1.0, 2.0, 30.0, 40.0], "sources": ["detect"],
                       "frame_box": [161.0, 2.0, 190.0, 40.0], "kept": True},
                  ]),
        ],
        "final_boxes": final_boxes if final_boxes is not None else [box()],
        "error": error,
    }
    body.update(overrides)
    return body


def write_run(root, run_id, body, *, overlay=True, panels=False, summary=""):
    directory = Path(root) / run_id
    directory.mkdir(parents=True)
    (directory / "stages.json").write_text(json.dumps(body), encoding="utf-8")
    if overlay:
        (directory / "overlay.png").write_bytes(b"\x89PNG fake")
    if panels:
        (directory / "panels.png").write_bytes(b"\x89PNG fake")
    if summary:
        (directory / "summary.md").write_text(summary, encoding="utf-8")
    return directory


def png_bytes(size=(8, 6), color="red"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def gif_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6), "blue").save(buffer, format="GIF")
    return buffer.getvalue()


class FakeProcess:
    """A Popen-shaped fake: line output, a wait gate and terminate().

    ``on_wait`` runs once when the job is waited on - the hook a test uses to
    write the run directory the real runner would have written.
    """

    def __init__(self, lines=(), returncode=0, gate=None, on_wait=None):
        self.stdout = iter(list(lines))
        self.returncode = returncode
        self.gate = gate
        self.on_wait = on_wait
        self.terminated = False

    def wait(self):
        if self.on_wait is not None:
            self.on_wait()
        if self.gate is not None:
            assert self.gate.wait(timeout=10), "the test never released the job"
        return self.returncode

    def terminate(self):
        self.terminated = True
        if self.gate is not None:
            self.gate.set()


def wait_for_settled(timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = single_runs.job_view()
        if view["state"] != "running":
            return view
        time.sleep(0.01)
    raise AssertionError("the job never settled")


# --- Run listing ------------------------------------------------------------

def test_list_runs_reads_run_dirs_newest_first(isolated):
    write_run(isolated / "single", RUN_ID, payload())
    write_run(isolated / "single", OTHER_ID, payload())
    (isolated / "single" / "not-a-run").mkdir()          # no stages.json
    (isolated / "single" / "a_file.txt").write_text("x")
    (isolated / "single" / "..evil").mkdir()              # not the run grammar
    rows = single_runs.list_runs()
    assert [row["run_id"] for row in rows] == [RUN_ID, OTHER_ID]
    first = rows[0]
    assert first["status"] == "ok"
    assert first["arm"] == "A4" and first["image"] == "x.jpg"
    assert first["boxes"] == 1
    assert first["display"]["wall"] == "00:00:12"
    assert first["display"]["boxes"] == "1"
    assert first["display"]["arm"] == "A4"
    assert first["display"]["when"] != single_runs.DASH


def test_list_runs_is_empty_without_a_root(isolated):
    assert single_runs.list_runs(isolated / "missing") == []


def test_list_runs_marks_an_unreadable_trace(isolated):
    directory = isolated / "single" / RUN_ID
    directory.mkdir(parents=True)
    (directory / "stages.json").write_text("{not json", encoding="utf-8")
    rows = single_runs.list_runs()
    assert rows[0]["status"] == "unreadable"
    assert rows[0]["display"]["boxes"] == single_runs.DASH


# --- Containment ------------------------------------------------------------

@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "", "with space", "x.png"])
def test_run_dir_refuses_malformed_ids(isolated, bad):
    with pytest.raises(ValueError):
        single_runs.run_dir(bad)


def test_run_dir_refuses_unknown_ids_and_accepts_a_real_run(isolated):
    with pytest.raises(FileNotFoundError):
        single_runs.run_dir("20990101T000000Z__missing")
    write_run(isolated / "single", RUN_ID, payload())
    assert single_runs.run_dir(RUN_ID) == (isolated / "single" / RUN_ID).resolve()


def test_artifact_ids_are_server_side():
    write_run(Path(single_runs.SINGLE_ROOT), RUN_ID, payload(),
              overlay=True, summary="# hi\n")
    path, media, label = single_runs.artifact_path(RUN_ID, "overlay")
    assert path.name == "overlay.png" and media == "image/png" and label
    with pytest.raises(ValueError):
        single_runs.artifact_path(RUN_ID, "../../app.py")
    with pytest.raises(FileNotFoundError):
        single_runs.artifact_path(RUN_ID, "panels")  # not written by this run
    with pytest.raises(FileNotFoundError):
        single_runs.artifact_path("20990101T000000Z__missing", "overlay")


# --- Detail view ------------------------------------------------------------

def test_load_run_builds_stage_summaries_drills_and_artifacts():
    write_run(Path(single_runs.SINGLE_ROOT), RUN_ID, payload(),
              overlay=True, panels=True, summary="# Summary\n")
    view = single_runs.load_run(RUN_ID)
    assert view["run_id"] == RUN_ID and view["status"] == "ok"
    assert view["image"]["size"] == "320 × 240 px"
    assert view["wall"] == "00:00:12"
    stages = {entry["stage"]: entry for entry in view["stages"]}
    assert stages["tile"]["detail"] == "2 windows · tile 160 px · overlap 0.25"
    assert stages["detect"]["detail"] == "2 raw detections · 2 kept · below conf 1"
    drills = {entry["stage"]: entry for entry in view["drills"]}
    windows = next(table for table in drills["tile"]["tables"]
                   if table["id"] == "tile-windows")
    assert windows["total"] == 2
    assert windows["rows"][0] == ["1", "0", "0", "160", "160"]
    detections = next(table for table in drills["detect"]["tables"]
                      if table["id"] == "detections")
    assert detections["rows"][1][0] == "1" and detections["rows"][1][4] == "kept"
    artifacts = {entry["id"]: entry for entry in view["artifacts"]}
    assert artifacts["overlay"]["exists"] and artifacts["panels"]["exists"]
    assert artifacts["summary"]["exists"]
    assert artifacts["tiles"]["exists"] is False
    assert artifacts["tiles"]["url"] is None
    assert view["summary_md"].startswith("# Summary")


def test_load_run_reports_a_failed_stage_and_the_cli_hint():
    error = {"kind": "service_unreachable", "stage": "verify",
             "type": "ServiceError", "message": "connection refused",
             "service": "vlm",
             "hint": "start the VLM: on 192.168.55.23 run launch_vl_only.sh",
             "traceback": "Traceback ..."}
    body = payload(status="failed", error=error, stages=[
        stage("verify", {"in": 1, "out": 0}, error=error)])
    write_run(Path(single_runs.SINGLE_ROOT), RUN_ID, body, overlay=False)
    view = single_runs.load_run(RUN_ID)
    assert view["status"] == "failed"
    assert view["error"]["kind"] == "service_unreachable"
    assert view["error"]["service"] == "vlm"
    assert "start the VLM" in view["error"]["hint"]
    assert view["stages"][0]["state"] == "failed"
    assert view["notes"] and "overlay.png" in view["notes"][0]
    assert {entry["id"]: entry for entry in view["artifacts"]}["overlay"]["exists"] is False


def test_load_run_offers_a_retry_only_for_a_failed_stored_upload(isolated):
    upload = single_runs.save_upload("photo.png", png_bytes())
    body = payload(status="failed", error={
        "kind": "service_unreachable", "stage": "detect",
        "type": "ServiceError", "message": "refused", "service": "yolo11l",
        "hint": "start it", "traceback": "..."})
    body["image"]["path"] = str(single_runs.upload_path(upload["token"]))
    body["arm"]["config_path"] = "configs/experiments/a4_find_all.json"
    write_run(Path(single_runs.SINGLE_ROOT), RUN_ID, body)
    assert single_runs.load_run(RUN_ID)["retry"] == {
        "upload": upload["token"], "arm": "a4_find_all.json"}
    # An ok run has nothing to retry.
    write_run(Path(single_runs.SINGLE_ROOT), OTHER_ID, payload())
    assert single_runs.load_run(OTHER_ID)["retry"] is None
    # A failed run whose image is not a stored upload has no retry either.
    plain = payload(status="failed", error={
        "kind": "stage_error", "stage": "verify", "type": "ValueError",
        "message": "bad", "service": "vlm", "hint": None, "traceback": "..."})
    write_run(Path(single_runs.SINGLE_ROOT), "20261211T190000Z__plain", plain)
    assert single_runs.load_run("20261211T190000Z__plain")["retry"] is None


def test_load_run_refuses_a_missing_trace(isolated):
    directory = isolated / "single" / RUN_ID
    directory.mkdir(parents=True)
    with pytest.raises(ValueError):
        single_runs.load_run(RUN_ID)


def test_long_stage_tables_are_bounded():
    detections = [{"tile_index": 0, "tile": [0, 0, 10, 10], "class": "person",
                   "score": 0.9, "box": [1, 2, 3, 4], "sources": ["detect"],
                   "frame_box": [1, 2, 3, 4], "kept": True}
                  for _ in range(single_runs.ROW_LIMIT + 5)]
    write_run(Path(single_runs.SINGLE_ROOT), RUN_ID,
              payload(stages=[stage("detect", {"in": 0, "out": 0},
                                    detections=detections)]))
    table = single_runs.load_run(RUN_ID)["drills"][0]["tables"][0]
    assert table["total"] == single_runs.ROW_LIMIT + 5
    assert len(table["rows"]) == single_runs.ROW_LIMIT
    assert table["truncated"] is True


# --- Arm allowlist ----------------------------------------------------------

def write_arm(root, name, arm="A4", stages=True):
    body = {"arm": arm, "name": "detector_verify_find_all"}
    if stages:
        body["stages"] = [{"stage": "tile", "params": {}}]
    (Path(root) / name).write_text(json.dumps(body), encoding="utf-8")


def test_arm_allowlist_is_the_discovered_real_arm_configs(isolated):
    write_arm(isolated / "arms", "a4_find_all.json")
    write_arm(isolated / "arms", "a1_detector.json", arm="A1")
    write_arm(isolated / "arms", "bars.json", stages=False)   # gates, not an arm
    (isolated / "arms" / "broken.json").write_text("{oops", encoding="utf-8")
    arms = single_runs.list_arms()
    assert [entry["file"] for entry in arms] == ["a1_detector.json",
                                                "a4_find_all.json"]
    assert arms[1]["arm"] == "A4" and arms[1]["stages"] == 1
    assert single_runs.arm_path("a4_find_all.json") == (
        isolated / "arms" / "a4_find_all.json").resolve()


@pytest.mark.parametrize("bad", ["bars.json", "broken.json", "missing.json",
                                "../a4_find_all.json", "a4_find_all.txt", ""])
def test_arm_path_refuses_non_arms(isolated, bad):
    write_arm(isolated / "arms", "a4_find_all.json")
    write_arm(isolated / "arms", "bars.json", stages=False)
    (isolated / "arms" / "broken.json").write_text("{oops", encoding="utf-8")
    with pytest.raises(ValueError):
        single_runs.arm_path(bad)


# --- Uploads ----------------------------------------------------------------

def test_valid_upload_is_stored_under_a_server_generated_token(isolated):
    result = single_runs.save_upload("..\\..\\evil name.png", png_bytes())
    assert single_runs.UPLOAD_TOKEN_PATTERN.fullmatch(result["token"])
    assert result["name"] == "evil name.png"          # display text only
    assert result["width"] == 8 and result["height"] == 6
    stored = isolated / "uploads" / result["token"]
    assert stored.is_file()
    assert single_runs.upload_path(result["token"]) == stored.resolve()


def test_upload_refuses_an_oversized_file(isolated, monkeypatch):
    monkeypatch.setattr(single_runs, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(ValueError, match="larger than"):
        single_runs.save_upload("big.png", png_bytes())


def test_upload_refuses_a_non_image(isolated):
    with pytest.raises(ValueError, match="not a readable image"):
        single_runs.save_upload("notes.txt", b"hello, not an image")


def test_upload_refuses_a_non_allowlisted_format(isolated):
    with pytest.raises(ValueError, match="not allowlisted"):
        single_runs.save_upload("anim.gif", gif_bytes())


def test_upload_refuses_an_empty_file(isolated):
    with pytest.raises(ValueError, match="empty"):
        single_runs.save_upload("empty.png", b"")


@pytest.mark.parametrize("bad", ["../x.png", "C:\\Windows\\x.png", "a/b.png",
                                "20261211T180227Z__short.png", ""])
def test_upload_path_refuses_malformed_tokens(isolated, bad):
    with pytest.raises(ValueError):
        single_runs.upload_path(bad)


def test_upload_path_refuses_a_well_formed_but_missing_token(isolated):
    with pytest.raises(FileNotFoundError):
        single_runs.upload_path("20261211T180227Z__" + "a" * 12 + ".png")


# --- Service preflight ------------------------------------------------------

DOWN_URL = "http://127.0.0.1:1"   # nothing listens on port 1


class _StubService(http.server.BaseHTTPRequestHandler):
    """A reachable service: every GET answers 200 with a tiny body."""

    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def stub_service():
    """A local HTTP server standing in for a GPU service on a real port."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubService)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def services(up_url, down=()):
    """The three real service entries pointed at a stub or a dead port."""
    entries = (("detector", "Detector", "/health"),
               ("sam3", "SAM3", "/api/models"),
               ("vlm", "VLM", "/v1/models"))
    return tuple({
        "name": name, "label": label,
        "url": DOWN_URL if name in down else up_url,
        "probe": probe, "hint": f"{label} is down - start it",
    } for name, label, probe in entries)


def test_probe_services_reports_each_service_up_or_down(
        isolated, stub_service, monkeypatch):
    monkeypatch.setattr(
        single_runs, "SERVICES", services(stub_service, down=("sam3",)))
    view = single_runs.probe_services()
    states = {entry["name"]: entry["state"] for entry in view["services"]}
    assert states == {"detector": "up", "sam3": "down", "vlm": "up"}
    assert view["can_start"] is False
    assert view["down"] == ["sam3"]
    assert "SAM3 is down" in view["reason"]
    up = next(entry for entry in view["services"] if entry["name"] == "detector")
    down = next(entry for entry in view["services"] if entry["name"] == "sam3")
    assert up["latency"] and up["latency_ms"] is not None
    assert up["error"] is None and up["probe_url"].endswith("/health")
    assert down["latency"] is None and down["error"]
    assert down["probe_url"].endswith("/api/models")


def test_probe_services_all_up_allows_start(
        isolated, stub_service, monkeypatch):
    monkeypatch.setattr(single_runs, "SERVICES", services(stub_service))
    view = single_runs.probe_services()
    assert view["can_start"] is True and view["reason"] is None
    assert [entry["state"] for entry in view["services"]] == ["up", "up", "up"]


def test_probe_services_honours_its_short_timeout(isolated):
    # A service that answers slower than the probe timeout is "down" with the
    # timeout in the error - the probe must come back, not wait for the reply.
    class Slow(_StubService):
        def do_GET(self):
            time.sleep(1.0)
            super().do_GET()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        view = single_runs.probe_services(
            services=({"name": "detector", "label": "Detector",
                       "url": f"http://127.0.0.1:{server.server_address[1]}",
                       "probe": "/health", "hint": "down"},), timeout_s=0.2)
    finally:
        server.shutdown()
        server.server_close()
    assert view["services"][0]["state"] == "down"
    assert "timed out" in view["services"][0]["error"]


def test_services_endpoint_returns_the_preflight(
        isolated, stub_service, monkeypatch):
    monkeypatch.setattr(
        single_runs, "SERVICES", services(stub_service, down=("vlm",)))
    body = client.get("/api/single/services").json()
    assert body["can_start"] is False
    assert {entry["name"] for entry in body["services"]} == {
        "detector", "sam3", "vlm"}
    assert body["reason"].startswith("VLM is down")


# --- The job manager --------------------------------------------------------

def arm_file(isolated):
    write_arm(isolated / "arms", "a4_find_all.json")
    return single_runs.arm_path("a4_find_all.json")


def test_start_job_spawns_an_argument_list_and_records_the_outcome(isolated):
    image = isolated / "uploads" / "image.png"
    image.parent.mkdir()
    image.write_bytes(png_bytes())
    calls = []

    def spawn(argv, cwd):
        calls.append((argv, cwd))
        return FakeProcess(["run_single: single run ...: ok"], returncode=0)

    view = single_runs.start_job(image=image, arm_path=arm_file(isolated),
                                 out_dir=isolated / "single" / "gui_run",
                                 spawn=spawn)
    assert view["state"] in ("running", "done")
    assert len(calls) == 1
    argv, cwd = calls[0]
    assert argv == [__import__("sys").executable,
                    str(isolated / "run_single.py"),
                    "--image", str(image),
                    "--arm", str(isolated / "arms" / "a4_find_all.json"),
                    "--out", str(isolated / "single" / "gui_run")]
    assert cwd == single_runs.config.REPO
    settled = wait_for_settled()
    assert settled["state"] == "done"
    assert settled["exit_code"] == 0
    assert settled["run_id"] == "gui_run"
    assert settled["tail"] == ["run_single: single run ...: ok"]
    log = Path(settled["log_path"]).read_text(encoding="utf-8")
    assert "run_single: single run ...: ok" in log


def test_failed_job_exposes_the_cli_error_and_hint(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    lines = ["run_single: stage 'verify': [Errno 111] connection refused",
             "run_single: hint: start the VLM: on 192.168.55.23 run "
             "launch_vl_only.sh"]
    single_runs.start_job(image=image, arm_path=arm_file(isolated),
                          out_dir=isolated / "single" / "failed_run",
                          spawn=lambda argv, cwd: FakeProcess(lines, returncode=2))
    settled = wait_for_settled()
    assert settled["state"] == "failed"
    assert settled["exit_code"] == 2
    assert "connection refused" in settled["error"]
    assert settled["hint"].startswith("start the VLM")


def test_start_job_refuses_an_existing_out_dir(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    out = isolated / "single" / "taken"
    out.mkdir()
    calls = []
    with pytest.raises(ValueError, match="already exists"):
        single_runs.start_job(
            image=image, arm_path=arm_file(isolated), out_dir=out,
            spawn=lambda argv, cwd: calls.append(argv) or FakeProcess())
    assert calls == []


def test_a_second_job_is_refused_while_one_runs(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    gate = threading.Event()
    try:
        single_runs.start_job(image=image, arm_path=arm_file(isolated),
                              out_dir=isolated / "single" / "one",
                              spawn=lambda argv, cwd: FakeProcess(gate=gate))
        with pytest.raises(single_runs.JobBusy):
            single_runs.start_job(image=image, arm_path=arm_file(isolated),
                                  out_dir=isolated / "single" / "two",
                                  spawn=lambda argv, cwd: FakeProcess())
    finally:
        gate.set()
    assert wait_for_settled()["state"] == "done"


def test_cancel_terminates_the_process(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    gate = threading.Event()
    process = FakeProcess(gate=gate, returncode=1)
    single_runs.start_job(image=image, arm_path=arm_file(isolated),
                          out_dir=isolated / "single" / "cancelled",
                          spawn=lambda argv, cwd: process)
    view = single_runs.cancel_job()
    assert process.terminated is True
    # The reader thread records the exit; the cancel itself may race it.
    assert view["state"] in ("running", "failed")
    settled = wait_for_settled()
    assert settled["state"] == "failed"
    assert settled["error"]


def test_cancel_without_a_job_is_refused(isolated):
    with pytest.raises(ValueError):
        single_runs.cancel_job()


def test_stage_evidence_comes_from_the_run_directory(isolated):
    out = isolated / "single" / "gui_run"
    out.mkdir(parents=True)
    (out / "tiles.jsonl").write_text("{}\n", encoding="utf-8")
    (out / "verify_boxes.jsonl").write_text("{}\n", encoding="utf-8")
    seen = single_runs._stages_seen(out)
    assert [entry["stage"] for entry in seen] == ["tile + detect", "verify"]
    (out / "stages.json").write_text(json.dumps({"status": "ok"}),
                                    encoding="utf-8")
    assert single_runs._stages_seen(out)[-1]["stage"] == "trace recorded"


def test_retry_reuses_the_stored_upload_and_arm(isolated):
    upload = single_runs.save_upload("photo.png", png_bytes())
    image = single_runs.upload_path(upload["token"])
    single_runs.start_job(
        image=image, arm_path=arm_file(isolated),
        out_dir=isolated / "single" / "failed_retry",
        spawn=lambda argv, cwd: FakeProcess(["run_single: boom"], returncode=1))
    view = wait_for_settled()
    assert view["state"] == "failed"
    assert view["upload"] == upload["token"]
    assert view["arm_file"] == "a4_find_all.json"
    assert single_runs.retry_payload() == {
        "upload": upload["token"], "arm": "a4_find_all.json"}
    # The retry payload starts a second run on the same stored image.
    calls = []
    single_runs.start_job(
        image=single_runs.upload_path(view["upload"]),
        arm_path=single_runs.arm_path(view["arm_file"]),
        out_dir=isolated / "single" / "retried",
        spawn=lambda argv, cwd: calls.append(argv) or FakeProcess())
    assert calls and str(image) in calls[0]
    wait_for_settled()


def test_retry_payload_is_only_for_a_failed_job(isolated):
    assert single_runs.retry_payload() is None


def test_failed_job_summary_comes_from_the_run_trace(isolated):
    upload = single_runs.save_upload("photo.png", png_bytes())
    out = isolated / "single" / "failed_summary"
    error = {"kind": "service_unreachable", "stage": "detect",
             "type": "ServiceError",
             "message": "detector http://127.0.0.1:1/detect: refused",
             "service": "yolo11l",
             "hint": "start the detector: on 192.168.55.23 run "
                     "~/detector-ours/start.sh",
             "traceback": "Traceback ..."}

    def write_trace():
        out.mkdir(parents=True, exist_ok=True)
        (out / "stages.json").write_text(
            json.dumps(payload(status="failed", error=error)),
            encoding="utf-8")

    single_runs.start_job(
        image=single_runs.upload_path(upload["token"]),
        arm_path=arm_file(isolated), out_dir=out,
        spawn=lambda argv, cwd: FakeProcess(
            ["run_single: stage 'detect': connection refused"],
            returncode=2, on_wait=write_trace))
    failure = wait_for_settled()["failure"]
    assert failure["kind"] == "service_unreachable"
    assert failure["stage"] == "detect"
    assert failure["label"] == "Detector"
    assert "Detector" in failure["summary"]
    assert "stage 'detect'" in failure["summary"]
    assert failure["action"].startswith("start the detector")


def test_failed_job_summary_falls_back_to_the_cli_line(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    single_runs.start_job(
        image=image, arm_path=arm_file(isolated),
        out_dir=isolated / "single" / "no_trace",
        spawn=lambda argv, cwd: FakeProcess(
            ["run_single: stage 'verify': vlm http://127.0.0.1:1/v1: "
             "connection refused"], returncode=2))
    failure = wait_for_settled()["failure"]
    assert failure["stage"] == "verify"
    assert failure["label"] == "VLM"
    assert failure["kind"] == "service_unreachable"


# --- Managed mode -----------------------------------------------------------

def lifecycle_payload(**overrides):
    """One lifecycle.json as run_single_managed.py writes it."""
    body = {
        "schema": 1,
        "generated_at": "2026-12-12T06:10:00+00:00",
        "managed": True,
        "out_dir": "reports/single/managed",
        "gpu": {
            "agent": "http://192.168.55.23:9014/status",
            "ours": [1, 2, 3], "idle_max_mib": 1024,
            "before": {"detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB",
                       "gpus": []},
            "after": {"detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB",
                      "gpus": []},
        },
        "services": [
            {"name": "sam3", "label": "SAM3", "start": "started",
             "ready_s": 21.4, "stop": "stopped", "stop_s": 2.0},
            {"name": "detector", "label": "Detector", "start": "reused",
             "ready_s": None, "stop": "skipped", "stop_s": None},
            {"name": "vlm", "label": "VLM", "start": "started",
             "ready_s": 154.0, "stop": "stopped", "stop_s": 2.0},
        ],
        "ssh_connections": 2,
        "timings": {"guard_s": 0.2, "start_s": 160.0, "pipeline_s": 60.0,
                    "stop_s": 4.0, "release_s": 5.0, "total_s": 230.0},
        "pipeline": {"status": "ok", "exit_code": 0, "error": None},
        "release": {"verified": True,
                    "detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB",
                    "checked_at": "2026-12-12T06:09:00Z", "expected_busy": []},
        "sam3_generation": {"focus": "bobcat", "version": "ours_v1"},
        "rollback": False,
        "error": None,
    }
    body.update(overrides)
    return body


def test_managed_job_spawns_the_managed_runner_and_shows_the_lifecycle(
        isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    out = isolated / "single" / "managed_run"

    def on_wait():
        out.mkdir(parents=True, exist_ok=True)
        (out / "lifecycle.json").write_text(
            json.dumps(lifecycle_payload()), encoding="utf-8")

    calls = []

    def spawn(argv, cwd):
        calls.append(argv)
        return FakeProcess(["managed line"], returncode=0, on_wait=on_wait)

    view = single_runs.start_job(image=image, arm_path=arm_file(isolated),
                                 out_dir=out, spawn=spawn,
                                 manage_services=True)
    assert view["managed"] is True
    assert calls[0][1] == str(isolated / "run_single_managed.py")
    settled = wait_for_settled()
    lifecycle = settled["lifecycle"]
    assert lifecycle["present"] is True
    assert {"service": "SAM3", "action": "started",
            "detail": "ready in 00:00:21"} in lifecycle["actions"]
    assert {"service": "Detector", "action": "reused",
            "detail": "already up - left running"} in lifecycle["actions"]
    assert {"service": "VLM", "action": "stopped",
            "detail": "stopped by this run"} in lifecycle["actions"]
    assert lifecycle["released"] is True
    assert lifecycle["ssh_connections"] == 2
    assert lifecycle["wall"] == "00:03:50"
    assert lifecycle["gpu_after"].startswith("GPU 1: 4 MiB")
    assert lifecycle["error"] is None and lifecycle["rollback"] is False


def test_unmanaged_job_has_no_lifecycle(isolated):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    single_runs.start_job(image=image, arm_path=arm_file(isolated),
                          out_dir=isolated / "single" / "plain",
                          spawn=lambda argv, cwd: FakeProcess())
    settled = wait_for_settled()
    assert settled["managed"] is False
    assert settled["lifecycle"] is None


def test_lifecycle_view_reports_a_failed_release_and_error(isolated):
    out = isolated / "single" / "managed_failed"
    out.mkdir(parents=True)
    (out / "lifecycle.json").write_text(json.dumps(lifecycle_payload(
        release={"verified": False, "detail": "GPU 2: 9,000 MiB",
                 "checked_at": None, "expected_busy": []},
        rollback=True,
        error={"kind": "gpu_busy", "message": "GPUs are busy"})),
        encoding="utf-8")
    view = single_runs._lifecycle_view(out)
    assert view["released"] is False
    assert view["release_detail"] == "GPU 2: 9,000 MiB"
    assert view["error"] == "GPUs are busy"
    assert view["rollback"] is True
    assert single_runs._lifecycle_view(isolated / "single" / "nope") is None


def test_ensure_services_lets_managed_mode_start_them(isolated):
    view = {"can_start": False, "reason": "Detector is down"}
    with pytest.raises(single_runs.ServicesDown):
        single_runs.ensure_services(probe=lambda: view)
    assert single_runs.ensure_services(
        probe=lambda: view, manage_services=True) is None
    assert single_runs.ensure_services(probe=lambda: view, override=True) is None


# --- API endpoints ----------------------------------------------------------

def test_runs_endpoint_lists_real_run_arms_and_job(isolated):
    write_run(isolated / "single", RUN_ID, payload())
    write_arm(isolated / "arms", "a4_find_all.json")
    body = client.get("/api/single/runs").json()
    assert [row["run_id"] for row in body["runs"]] == [RUN_ID]
    assert [arm["file"] for arm in body["arms"]] == ["a4_find_all.json"]
    assert body["job"]["state"] == "idle"
    assert body["upload"]["max_bytes"] == single_runs.MAX_UPLOAD_BYTES


def test_runs_endpoint_carries_every_arm_the_page_renders(isolated):
    write_arm(isolated / "arms", "a4_find_all.json")
    write_arm(isolated / "arms", "a0_vlm_only.json", arm="A0")
    write_arm(isolated / "arms", "bars.json", stages=False)
    (isolated / "arms" / "broken.json").write_text("{oops", encoding="utf-8")
    arms = {entry["file"]: entry
            for entry in client.get("/api/single/runs").json()["arms"]}
    assert sorted(arms) == ["a0_vlm_only.json", "a4_find_all.json"]
    assert arms["a0_vlm_only.json"]["arm"] == "A0"
    assert arms["a0_vlm_only.json"]["label"].startswith("A0")
    assert arms["a0_vlm_only.json"]["stages"] == 1


def test_runs_endpoint_stays_200_with_no_arm_configs(isolated):
    body = client.get("/api/single/runs").json()
    assert body["arms"] == [] and body["runs"] == []


def test_detail_and_artifact_endpoints(isolated):
    write_run(isolated / "single", RUN_ID, payload(), overlay=True)
    assert client.get(f"/api/single/runs/{RUN_ID}").status_code == 200
    assert client.get(f"/api/single/runs/{RUN_ID}/artifact/overlay").status_code == 200
    assert client.get(f"/api/single/runs/{RUN_ID}/artifact/panels").status_code == 404
    assert client.get(f"/api/single/runs/{RUN_ID}/artifact/nope").status_code == 400
    assert client.get("/api/single/runs/%2E%2E").status_code == 400
    assert client.get(
        "/api/single/runs/20990101T000000Z__missing").status_code == 404


def test_upload_endpoint_validates_with_pil(isolated):
    response = client.post(
        "/api/single/upload",
        files={"file": ("photo.png", png_bytes(), "image/png")})
    assert response.status_code == 200
    body = response.json()
    assert body["width"] == 8 and body["height"] == 6
    assert single_runs.upload_path(body["token"]).is_file()
    refused = client.post(
        "/api/single/upload",
        files={"file": ("notes.txt", b"not an image", "text/plain")})
    assert refused.status_code == 400
    assert "readable image" in refused.json()["detail"]


def test_start_endpoint_needs_confirm_and_an_allowlisted_input(isolated):
    assert client.post("/api/single/start",
                       json={"upload": "x", "arm": "a4_find_all.json"}
                       ).status_code == 400
    assert client.post(
        "/api/single/start",
        json={"upload": "../x.png", "arm": "a4_find_all.json", "confirm": True}
    ).status_code == 400
    assert client.post(
        "/api/single/start",
        json={"upload": "20261211T180227Z__" + "a" * 12 + ".png",
              "arm": "a4_find_all.json", "confirm": True}
    ).status_code == 404


def test_start_endpoint_spawns_and_status_polls(isolated, monkeypatch):
    image = isolated / "image.png"
    image.write_bytes(png_bytes())
    upload = single_runs.save_upload("photo.png", png_bytes())
    arm_file(isolated)
    gate = threading.Event()
    process = FakeProcess(["line one"], gate=gate)
    monkeypatch.setattr(single_runs, "_spawn", lambda argv, cwd: process)
    try:
        started = client.post("/api/single/start",
                              json={"upload": upload["token"],
                                    "arm": "a4_find_all.json",
                                    "confirm": True, "override": True})
        assert started.status_code == 200
        assert started.json()["state"] == "running"
        assert client.post("/api/single/job/cancel").status_code == 200
        assert process.terminated is True
    finally:
        gate.set()
    wait_for_settled()
    status = client.get("/api/single/job").json()
    assert status["state"] in ("done", "failed")


def test_start_endpoint_is_gated_while_a_service_is_down(
        isolated, monkeypatch):
    upload = single_runs.save_upload("photo.png", png_bytes())
    arm_file(isolated)
    monkeypatch.setattr(single_runs, "SERVICES", services(DOWN_URL))
    calls = []
    monkeypatch.setattr(
        single_runs, "_spawn",
        lambda argv, cwd: calls.append(argv) or FakeProcess())
    refused = client.post("/api/single/start",
                          json={"upload": upload["token"],
                                "arm": "a4_find_all.json", "confirm": True})
    assert refused.status_code == 409
    assert "Detector is down" in refused.json()["detail"]
    assert calls == []
    # The explicit override is the page's "start anyway" confirmation.
    forced = client.post("/api/single/start",
                         json={"upload": upload["token"],
                               "arm": "a4_find_all.json", "confirm": True,
                               "override": True})
    assert forced.status_code == 200
    assert len(calls) == 1
    wait_for_settled()


def test_start_endpoint_managed_mode_is_allowed_while_a_service_is_down(
        isolated, monkeypatch):
    upload = single_runs.save_upload("photo.png", png_bytes())
    arm_file(isolated)
    monkeypatch.setattr(single_runs, "SERVICES", services(DOWN_URL))
    calls = []
    monkeypatch.setattr(
        single_runs, "_spawn",
        lambda argv, cwd: calls.append(argv) or FakeProcess())
    started = client.post("/api/single/start",
                          json={"upload": upload["token"],
                                "arm": "a4_find_all.json", "confirm": True,
                                "manage_services": True})
    assert started.status_code == 200
    assert started.json()["managed"] is True
    assert len(calls) == 1
    wait_for_settled()


# --- Page contract ----------------------------------------------------------

def test_the_single_page_is_in_the_experiment_nav():
    from dashboard import routes
    nav = {page["route"]: page for page in routes.NAV_PAGES}
    assert nav["/experiment/single"]["group"] == "Experiment"
    assert nav["/experiment/single"]["title"] == "Pipeline trace"
    assert routes.PAGE_FILES["/experiment/single"] == "single.html"


def test_the_page_loads_the_shared_shell_and_its_own_module():
    from dashboard import config, routes
    entry = next(page for page in routes.PAGES
                 if page["route"] == "/experiment/single")
    html = routes.page_path(entry).read_text(encoding="utf-8")
    assert 'data-page="single"' in html
    assert 'id="shell"' in html and 'id="page-panels"' in html
    assert "js/shell.js" in html and "js/operator.js" in html
    assert "js/experiment.js" in html and "js/pages/single.js" in html
    assert "/static/css/single.css" in html
    module = (config.DASHBOARD_DIR / "static" / "js" / "pages"
              / "single.js").read_text(encoding="utf-8")
    assert module.startswith("// dashboard/static/js/pages/single.js")
    assert '"use strict"' in module and module.rstrip().endswith("})();")


def test_the_page_takes_its_arms_from_the_runs_payload():
    from dashboard import config
    module = (config.DASHBOARD_DIR / "static" / "js" / "pages"
              / "single.js").read_text(encoding="utf-8")
    # There is no /api/single/arms route: the arm list rides on the runs payload.
    assert 'const RUNS_PATH = "/api/single/runs";' in module
    assert "/api/single/arms" not in module
    # A failed payload is a visible error with a Retry, not an empty select
    # pretending there are no arm configs.
    assert "Arms unavailable" in module
    assert "single-arms-retry" in module

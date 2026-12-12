import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REPORTS = REPO / "reports"
SCRIPTS = REPO / "scripts"
DASHBOARD_DIR = REPO / "dashboard"
STATE_PATH = DASHBOARD_DIR / "state.json"
EVENTS_PATH = DASHBOARD_DIR / "events.jsonl"
GPU_HISTORY_PATH = DASHBOARD_DIR / "gpu_history.jsonl"
OPERATOR_STATE_PATH = DASHBOARD_DIR / "operator_state.json"
GPU_SAMPLE_LIMIT = 720  # 12h at one sample/minute
GPU_OCCUPIED_MIB = 256  # above idle driver allocation => occupied
# Slice 6b: read GPU state over HTTP, spend SSH only as a gated fallback.
GPU_AGENT_PORT = 9014          # read-only agent on the GPU box (scripts/gpu_agent.py)
GPU_AGENT_TIMEOUT_S = 3        # one HTTP probe, no retry
GPU_REFRESH_SECONDS = 60       # visible Compute page: HTTP-only refresh
SSH_SAMPLE_COOLDOWN_S = 600    # base cooldown between SSH fallback attempts
SSH_SAMPLE_BACKOFF_MAX_S = 7200  # 2 h cap
RUNNER_LOCK = REPO / ".runner.lock"
RUNNER_LOCK_OWNER = REPO / ".runner.lock.owner.json"

SERVER_HOST = "192.168.55.23"
SERVER_PORT = 9013
SERVER_URL = f"http://{SERVER_HOST}:{SERVER_PORT}"

ALLOWED_GPUS = ("1", "2")
FORBIDDEN_GPUS = ("0", "5")
MAXLEN_FRAME = 65536
MAXLEN_CROP = 8192
TASKS = ("annotate_full", "annotate_verify150")
POLL_SECONDS = 2
STALL_SECONDS = 600
CLASSIFIER_RESULTS_ROOT = REPORTS / "model_comparison"
# Comparison out-dirs can live in another checkout (a run in a worktree writes
# its progress/hardware files there). DASHBOARD_RUNS_ROOT is a pathsep-separated
# list of roots, the same override name the comparison harness plan uses; when
# it is unset, this checkout's root plus every sibling worktree's comparison
# root is read. Discovery is read-only and covers any layout below a root.
CLASSIFIER_RESULTS_ENV = "DASHBOARD_RUNS_ROOT"
CLASSIFIER_WORKTREES_DIR = REPO.parent / f"{REPO.name}-worktrees"


def classifier_results_roots():
    """Every comparison out-dir this dashboard reads, deduped in order.

    ``DASHBOARD_RUNS_ROOT`` (pathsep separated) is authoritative when set; an
    empty or blank entry is ignored. Otherwise the checkout's own root comes
    first, then the comparison roots of sibling worktrees that exist.
    """
    raw = os.environ.get(CLASSIFIER_RESULTS_ENV, "")
    if raw.strip():
        candidates = [Path(part) for part in raw.split(os.pathsep) if part.strip()]
    else:
        candidates = [CLASSIFIER_RESULTS_ROOT]
        if CLASSIFIER_WORKTREES_DIR.is_dir():
            candidates.extend(sorted(
                path for path in CLASSIFIER_WORKTREES_DIR.glob("*/reports/model_comparison")
                if path.is_dir()))
    roots = []
    for candidate in candidates:
        if candidate not in roots:
            roots.append(candidate)
    return roots

SCORES_FILES = {
    "crop-verification/telehandler": REPORTS / "phase0/telehandler/scores.json",
    "crop-verification/mixer": REPORTS / "confirmation/concrete_mixer_truck/scores.json",
}
CURVE_FILES = {
    "crop-verification/telehandler": REPORTS / "phase0/telehandler/curve.csv",
    "crop-verification/mixer": REPORTS / "confirmation/concrete_mixer_truck/curve.csv",
}

# Live whole-frame annotation log (the scheduled task appends propose rows here).
LIVE_PROGRESS_PATH = REPORTS / "annotation/telehandler/raw_propose_full.jsonl"
PLANNED_FRAMES = 680  # HANDOFF-ANNOTATION.md score_pipeline --frames 680

EXPERIMENT = "confirmation"
CLASSES = ("concrete_mixer_truck", "telehandler")
STAGES = ("propose", "verify", "score")
GATES = (
    "01-design-screening", "02-definition", "03-server-go", "03b-discovery-go",
    "03c-discovery-decision", "04-round-1", "05-round-2", "06-sealed-go", "07-verdict",
)
GPU_OWNED_ACTIONS = ("launch_gpu", "release_gpu")

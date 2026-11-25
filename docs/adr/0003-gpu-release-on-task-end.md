# GPU release is automatic on every task exit

Any task in this repository that starts or holds the on-prem inference server
(vLLM on the GPU box) **must release it automatically when the task ends** — on
success, on failure, and when the chat or process is interrupted (Ctrl-C,
console close, crash, or an agent session being stopped). No GPU or port may be
left held by a task that is no longer running. Releasing is part of the task,
not a follow-up chore or something the owner has to remember.

## Decision

- GPU-using runs go through `scripts/run_safety.py --manage-server`, whose
  finally-style path stops the server (by tmux window / port 9013, never
  `pkill -f 'vllm serve'`) and **verifies** release with `nvidia-smi` on GPUs 1,2
  plus a closed-port check. It writes `<out_dir>/gpu_release.json` as proof and
  exits non-zero if release failed, even when the inner command succeeded.
- The wrapper's OS-held lock (`.runner.lock`) is released by the kernel when
  the process dies, so an interrupted run cannot wedge the next one.
- Manual fallback: `scripts/release_gpu.ps1` (default port 9013, kill by port,
  strip CR from the SSH payload, GPUs 0 and 5 untouched). `scripts/gpu_status.ps1`
  is read-only verification. Do not use `pkill -f 'vllm serve'` — it matches the
  SSH wrapper and kills the session.
- Small deterministic tests and scorer-seam work use no GPU and must never
  start the server. Report "no GPU" explicitly on those tickets.

## Why

The GPU box is shared. GPU 0 and GPU 5 belong to miraz and must never be
touched; a leaked server holds GPUs 1,2 and port 9013, blocking the next run
and another person's work. Past incidents (a dead server that still wrote 652
empty frames, an SSH wrapper killed by its own pattern) make manual cleanup
unreliable. The owner requires that an interrupted chat cannot strand GPU
resources.

## Consequences

- Every GPU-using ticket must state the release evidence (the proof JSON plus
  idle-memory and closed-port readings) in its closure comment. A ticket is
  not done while a GPU or port is still held.
- Interruption safety must be tested at the wrapper seam: the release path
  runs on normal exit, error exit and a Ctrl-C/close signal.
- This ADR extends ADR-0001 (vLLM verification system) and does not change the
  three-class experiment scope in issue #1.

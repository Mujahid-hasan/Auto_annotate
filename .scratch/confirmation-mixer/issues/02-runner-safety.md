# 02 — Runner safety: single-instance lock, resume, automatic GPU release

**What to build:** the run wrapper makes the ticket-09 double-send incident
impossible, survives interruption without re-sending, and ALWAYS returns the GPUs:
server stopped and memory verified released on completion AND on failure.

**Blocked by:** 01 (resolved, `6bc44a3`)

**Status:** resolved (2026-11-10)

- [x] Lock: machine-wide, so a second instance exits FATAL with a clear message even
      when it targets a different `--out-dir`. Demonstrated with two real concurrent
      processes (outputs below).
- [x] Resume: interrupted a run with a hard `taskkill /T /F` (worst case: no finally
      block, no cleanup), restarted, zero duplicate sends (completed-crop count
      before/after + duplicate count pasted). Phase 0's earliest-reply-per-crop rule
      is implemented and has its own demo.
- [x] Automatic shutdown in a finally-style path: completion, failure and Ctrl-C all
      stop the server (QUICKSTART §5: tmux C-c, kill-window) and verify release with
      `nvidia-smi --query-gpu=index,memory.used --format=csv` **and** that port 9013
      stopped answering. All three paths demonstrated with the real server;
      `nvidia-smi` pasted for each. GPU 5 (miraz's) untouched in every output.
- [x] Rule recorded for tickets 08, 09, 10, 12, 13, 14: **a run ticket may not be
      marked resolved without its pasted GPU-release output.**
- [x] Lock/resume logic covered by deterministic tests; process-level demos for the
      rest. Test summary pasted.
- [x] No sends of dataset crops (stub inner command only); no dataset writes.
- [x] One commit, message starts `02:`.

## What exists now

| File | Role |
|---|---|
| `scripts/run_safety.py` | `run` (OS lock + optional server lifecycle + finally release), `dedupe`, `status` |
| `scripts/probe_run.py` | Stub inner command: resumes from a jsonl log, appends rows, never opens a dataset or sends a request |
| `tests/test_run_safety.py` | 28 deterministic tests (OS lock, resume/earliest-reply, nvidia-smi verdict, wrapper paths) |

Usage for later tickets:

```bash
python scripts/run_safety.py run --out-dir reports/confirmation/mixer/<stage> \
    --manage-server -- python scripts/<stage>.py ...
```

`--manage-server` starts vLLM on GPUs 1,2 (`MAXLEN=8192`, plan §8) and stops it in
the `finally` path; without it the wrapper still locks and resumes but touches no
server. Per-run proof lands in `<out-dir>/gpu_release.json`
(`reason`, `inner_rc`, `released`, `detail`, `nvidia_smi`). Exit codes: the inner
command's code is passed through; `1` if release is unverified (this takes
precedence over `130`); `130` on Ctrl-C. The wrapper refuses to start when the
server is already up — it checks port 9013 *and* the tmux window, so the ~105 s
vLLM load window (health still down) cannot be mistaken for "no server". It never
stops a server it did not start (a fail-closed refusal is not a licence to kill).

### Lock scope and mechanics

The lock is **one machine-wide OS byte lock** on `<repo>/.runner.lock`
(`msvcrt.locking` on Windows, `flock` elsewhere), not a per-output-directory PID
file. A lock file is never deleted and its existence never grants access: the
kernel drops the byte lock the instant the owning process dies, so a crash cannot
wedge the next run, and there is no stale-lock reclaim step to race. The owner
pid/start timestamp in `.runner.lock.owner.json` exists only to make the FATAL
message useful, and both lock artifacts are gitignored.

## Evidence

### 1. Lock — two real concurrent processes, different out-dirs

Runner A holds the lock and runs its inner command. Runner B is started while A is
alive, pointed at a **different** `--out-dir`, to prove the lock is not per-stage:

```
A> Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 28980)
A is still running; starting the second runner into a DIFFERENT out-dir now
B> FATAL: another runner holds the lock G:\Project\Insite\Auto_annotate\.runner.lock (pid 28980, started 2026-11-10T13:07:47+00:00). One runner instance at a time - wait for it to finish.
B exit code: 1
A> A: inner command running
Inner command exited: reason=completion rc=0
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock
A exit code: 0
```

B exits FATAL with code 1 and never reaches its inner command, despite its own
empty out-dir. A finishes normally and releases the lock.

### 2. Resume — hard kill mid-flight, zero duplicates

Ten crops x two arms = 20 planned pairs. After 3 rows the runner **and its child**
are killed with `taskkill /T /F` — no `finally`, no cleanup, no unlock:

```
A> Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 30912)
A> RESUME log=...\resume-demo\probe.jsonl planned=20 already=0 todo=20 duplicates_in_log=0
A> SENT(crop_id=probe-001, arm=A)

KILL: hard-killing runner A and its child (taskkill /T /F pid 30912) mid-flight
log rows before restart: 3; completed pairs: 3
stale owner record left behind: True -> {'pid': 30912, 'started': '2026-11-10T13:08:07+00:00'}
lock state after the kill (kernel): free

RESTART: same out-dir, same log

B> Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 12280)
B> RESUME log=...\resume-demo\probe.jsonl planned=20 already=3 todo=17 duplicates_in_log=0
B> SENT(crop_id=probe-002, arm=B)
B> SENT(crop_id=probe-003, arm=A)
B> SENT(crop_id=probe-003, arm=B)
B> SENT(crop_id=probe-004, arm=A)
B> SENT(crop_id=probe-004, arm=B)
B> SENT(crop_id=probe-005, arm=A)
B> SENT(crop_id=probe-005, arm=B)
B> SENT(crop_id=probe-006, arm=A)
B> SENT(crop_id=probe-006, arm=B)
B> SENT(crop_id=probe-007, arm=A)
B> SENT(crop_id=probe-007, arm=B)
B> SENT(crop_id=probe-008, arm=A)
B> SENT(crop_id=probe-008, arm=B)
B> SENT(crop_id=probe-009, arm=A)
B> SENT(crop_id=probe-009, arm=B)
B> SENT(crop_id=probe-010, arm=A)
B> SENT(crop_id=probe-010, arm=B)
B> DONE appended=17 completed=20 of 20
B> Inner command exited: reason=completion rc=0
B> Lock released: G:\Project\Insite\Auto_annotate\.runner.lock

log rows after restart: 20; completed pairs: 20; duplicate pairs: 0
lock state now: free
```

3 completed pairs before the kill; the restart skips exactly those 3, appends 17,
and ends at 20 with **0 duplicates**. The dead process's kernel lock is already
`free` while its stale owner record is still on disk — ownership follows the
kernel, not the file.

Guarantee, stated precisely: an interruption can re-send **at most the single pair
that was in flight**, because a pair is only recorded once its reply is written. It
can never re-send a completed pair.

### 3. Earliest-reply rule (Phase 0's incident rule), applied on demand

```
$ python scripts/run_safety.py dedupe ...\dedupe3\dedupe.jsonl
kept=2 quarantined=2 (earliest reply per pair wins)
--- kept ---
{"crop_id": "crop-001", "arm": "B", "reply": "first-wins"}
{"crop_id": "crop-002", "arm": "B", "reply": "fine"}
--- quarantine ---
{"crop_id": "crop-001", "arm": "B", "reply": "second-copy"}
{"crop_id": "crop-002", "arm": "B", "reply": "third-copy"}
```

The rewritten log keeps the earliest reply per `(crop_id, arm)`; later copies go to
`<log>.duplicates.jsonl`. Resume uses the same rule, so an overlap can never
double-count. Dedupe takes the runner lock and rewrites through a temp file plus
`os.replace`, so a crash during the rewrite cannot truncate the only record of
completed work.

### 4. GPU release — the real server, all three exit paths

Each path starts vLLM on GPUs 1,2 (`MAXLEN=8192`), runs the stub inner command, and
the wrapper stops the server + polls `nvidia-smi` inside the same SSH connection (no
SSH polling).

**(a) Completion** (inner rc 0):

```
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 21928)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 105s
RESUME log=...\gpu2-completion\probe.jsonl planned=2 already=0 todo=2 duplicates_in_log=0
SENT(crop_id=probe-001, arm=A)
SENT(crop_id=probe-002, arm=A)
DONE appended=2 completed=2 of 2
Inner command exited: reason=completion rc=0
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB

GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock
```

**(b) Failure** (inner command exits 3):

```
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 22292)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 106s
RESUME log=...\gpu2-failure\probe.jsonl planned=2 already=0 todo=2 duplicates_in_log=0
SENT(crop_id=probe-001, arm=A)
SENT(crop_id=probe-002, arm=A)
DONE appended=2 completed=2 of 2
SIMULATED FAILURE after writing rows
Inner command exited: reason=failure rc=3
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB

GPU RELEASE VERIFIED (failure): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock
```

**(c) Ctrl-C** — a real console `CTRL_C_EVENT` delivered to the runner's process
group while the inner command is mid-flight (the runner re-enables Ctrl-C for its
group, so an orchestrator-spawned runner still takes the interrupt):

```
wrapper pid 31208 (own process group), manage_server=True
server healthy after 115s
sending console CTRL_C_EVENT to process group 31208
GenerateConsoleCtrlEvent -> True
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 31208)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 105s
probe: sleeping 300.0s before any work
probe: interrupted while idle

Ctrl-C received - releasing the GPUs
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB

GPU RELEASE VERIFIED (interrupt): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock

wrapper exit code: 130
```

Machine-readable proof written by each path (trimmed to the fields that matter):

```
--- gpu2-completion/gpu_release.json ---
{'reason': 'completion', 'inner_rc': 0, 'released': True, 'detail': 'GPU 1: 4 MiB, GPU 2: 4 MiB'}
--- gpu2-failure/gpu_release.json ---
{'reason': 'failure', 'inner_rc': 3, 'released': True, 'detail': 'GPU 1: 4 MiB, GPU 2: 4 MiB'}
--- ctrlc/gpu_release.json ---
{'reason': 'interrupt', 'inner_rc': 130, 'released': True, 'detail': 'GPU 1: 4 MiB, GPU 2: 4 MiB'}
```

Post-demo state, read from the host after the last path:

```
$ ssh ... "nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits; tmux list-windows -t auto-annotate"
0, 314
1, 4
2, 4
3, 4
4, 4
5, 3936
0: bash* (1 panes) [80x24] [layout b25d,80x24,0,0,0] @0 (active)
```

Port 9013 refused (`ConnectionRefusedError [WinError 10061]`). GPU 0 (314 MiB) and
GPU 5 (3936 MiB) are miraz's and were never touched or required idle: the release
verdict judges GPUs 1 and 2 only, and the idle ceiling is 32 MiB per GPU (measured
baseline 4 MiB).

### 5. Review findings and fixes

The first cut of this ticket was handed to a fresh-context reviewer. Every finding
below is fixed in the committed version; the tests named are the regression guards.

| # | Finding | Fix |
|---|---|---|
| C1 | Stale-lock reclaim was a TOCTOU race: two processes could both judge the owner dead and both acquire | Ownership is an OS-held byte lock the kernel drops on process death; the lock file is never deleted and PID liveness is diagnostics only |
| C2 | Lock was per-`--out-dir`, so two stages could run at once against one vLLM server | One machine-wide lock at `<repo>/.runner.lock` (`--lock-path` to override); demo 1 uses different out-dirs |
| C3 | `--manage-server` failed open during the ~105 s load window (`/health` down, no server seen) | Refuse when port 9013 is connectable **or** the `auto-annotate:verification` tmux window exists; release is gated on `launch_issued` |
| C4 | Dedupe rewrote the log in place; a crash mid-rewrite truncated the only record | Rewrite to a temp file, `fsync`, then `os.replace`, all under the runner lock |
| I1 | Ticket over-claimed "never re-sends"; reality is one in-flight pair at most | Guarantee stated precisely in the docstring and in §2 above |
| I2 | `os.kill(pid, 0)` reports a terminated process alive while a handle is open | `OpenProcess` + `GetExitCodeProcess` (`STILL_ACTIVE`); access denied means alive (fail closed) |
| I3 | PID reuse could point a message (and the old reclaim) at an unrelated process | PIDs are diagnostics in `.runner.lock.owner.json`; ownership is the kernel lock |
| I4 | `CREATE_NEW_PROCESS_GROUP` (orchestrator spawn) disables Ctrl-C in the group, and a console-death code looked like a plain failure | `SetConsoleCtrlHandler(None, False)` re-enables it; `-1073741510` / `3221225786` normalize to `130`, `reason=interrupt` |
| I5 | Release verdict checked GPU memory only; a still-serving server could pass, and a stop that raised wrote no proof at all | Verdict requires idle GPUs 1,2 **and** port 9013 closed; `gpu_release.json` is written even when the stop raises |
| I6 | A crash mid-write leaves a partial last line; resume then died on `JSONDecodeError` | `read_log` drops an unterminated trailing line with a warning and tolerates a UTF-8 BOM |
| I7 | Tests missed the second-instance refusal, unverified-release exit code, interrupt path, stop-raises proof, locked dedupe and port-still-open | 11 tests added (17 -> 28) |

Three further real defects were caught by the tests before any server time was
spent:

1. `run_wrapped` returned `None`, so `raise SystemExit(main())` made every run exit
   0 — a failed inner command or an unverified release would have looked green.
2. The `finally` block stopped *any* running server, including one the wrapper had
   refused to take over ("already running" turned a refusal into a kill). Release
   now requires `launch_issued`; covered by
   `test_wrapper_does_not_stop_a_server_it_did_not_start`.
3. `read_log` died on a UTF-8 BOM (a log re-saved on Windows); resume would have
   aborted. Now read with `utf-8-sig`; covered by `test_read_log_tolerates_utf8_bom`.

### 6. Tests

```
$ python -m pytest tests/test_run_safety.py -q
28 passed in 3.04s

$ python -m pytest tests/ -q
90 passed in 11.34s
```

62 pre-existing + 28 new, zero failures, zero skips.

### 7. Hygiene

No dataset crop was sent: the inner command is the stub (`probe_run.py`), the only
network traffic was `/health`. No dataset folder was read or written. Demo logs and
`gpu_release.json` files live under `C:\Users\Hasan\AppData\Local\Temp\opencode\t02\`
and are not committed. `.runner.lock` and `.runner.lock.owner.json` are gitignored;
`ssh.json` is untouched, untracked and never printed.

## Notes for later tickets

- **Every run ticket (08–14) must drive its stage through
  `run_safety.py run --manage-server`** and paste both the
  `GPU RELEASE VERIFIED (<reason>)` line and `gpu_release.json.released == true`
  before marking resolved.
- The orchestrator (ticket 03) gets its disk-file gates: `run_safety.py run` exits
  with the stage's code (non-zero on failure, 1 on release failure), so the
  conductor can gate file creation on exit status alone.
- `status --out-dir ... --log ...` prints lock state and completed-pair counts —
  cheap pre-flight before a resume.
- Dedupe is `dedupe <log>`; it is a no-op rewrite when the log is clean. It always
  exits 0 and appends to the quarantine file on re-runs — treat it as maintenance,
  not as a gate.
- `MAXLEN` default is 8192 (plan §8), not the launcher's 4096 default.
- Known minor gaps left deliberately: the inner command is stopped with
  `proc.terminate()` rather than `CTRL_BREAK_EVENT`, and `enable_ctrl_c_handling`'s
  return value is ignored.

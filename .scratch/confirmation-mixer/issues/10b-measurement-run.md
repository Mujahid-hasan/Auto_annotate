# 10b — Measurement live run: all three arms, working set

**What to do:** run the complete crop×arm measurement matrix built in 10a —
the raw material for every reported number. Nothing held-back is sent or read.
NO new code in this ticket (R9 split: the build happened in 10a).

**Blocked by:** 10a

**Status:** resolved (2026-11-11)

Split record: ticket 10 was split 2026-11-11 (owner-approved, R9) into 10a
(build) and 10b (live run, this file). Criteria unchanged, only distributed.

## Acceptance criteria

- [x] Definition approval + prompt hash precondition re-checked by code before
      the first send; hash over raw bytes recorded in run metadata (pasted).
      → re-checked by code inside the run (`build_plan`, fail-closed) and
      first by the read-only `preflight` (output below — matches 10a's
      byte-for-byte). `measurement_run.json:prompt_sha256` over raw bytes:
      arm-a `a7072c81…bf6af` (= the ticket-06 lock = discovery's seed),
      arm-b `6ebb6153…b3a`, arm-c `2eaa4710…96ca`; owner gate answers in
      `owner_decisions` with answer-file hashes (pasted below).
- [x] Every working crop × arms A/B/C present exactly once; complete-matrix
      count pasted; retries/failed pairs/invalid JSON all zero — any nonzero
      halts the ticket until explained in writing.
      → MEASUREMENT SUMMARY: **matrix complete 738/738** (246 crops × 3 arms),
      requests this invocation 492, invalid JSON 0, downscaled 0, all_fit.
      Metadata matrix: logged_pairs 738, remaining_pairs 0, missing_pairs 0,
      **duplicate_rows 0**, pairs_outside_matrix [], complete true;
      independent count pasted below (738 rows = 246/246/246 by arm, 738
      distinct `(crop_id, arm)`). Retries = duplicate rows in this runner
      (there is no in-run retry loop: a request failure FATALs rc 1 — inner
      rc was 0); failed pairs = missing_pairs 0. Nothing nonzero to explain.
- [x] If discovery found no missing category: arm A seeded VERBATIM from
      discovery records (hash equality proven, pasted), not re-sent.
      → wrapper printed "Seeded arm A VERBATIM from discovery.jsonl: 246
      records appended, zero requests (owner chose proceed at 03c)";
      `arm_a_seed`: verbatim true, resent false,
      prompt_sha256_matches_locked true, manifest_sha256_matches_current
      true.
- [x] Temperature 0.1, max_model_len 8192, downscale policy from ticket 08 —
      recorded per row and in run metadata; owner decisions block included.
      → `measurement_run.json`: temperature 0.1, max_tokens 512,
      max_model_len 8192, image_policy {max_side 0, native, fixed_by "ticket
      08 dry_run_summary.json"}; owner_decisions block with server_go,
      discovery_go, discovery_decision (all pasted below); per-row policy
      fields pinned by 10a's tests.
- [x] Lock held throughout (ticket 02); resume-safe if interrupted.
      → wrapper: "Lock acquired: …\.runner.lock (pid 27136)" at start,
      "Lock released" at exit; one invocation, never interrupted (resume
      path unneeded — matrix completed in a single pass, 492 requests).
- [x] Labels never in prompts, filenames, or server logs; label join happens
      later, locally, in scoring only.
      → artifacts carry opaque crop ids, arms, token counts and latencies
      only; no label join performed in this ticket (that is ticket 11's
      `score_phase0.py`, local).
- [x] Launch path follows 10a's recorded decision (orchestrator stage or
      independent fallback); both produce the same artifacts.
      → independent fallback command, exactly as recorded in 10a (pasted
      below). No orchestrator state created; gates dir unchanged (still
      exactly `03-server-go`, `03b-discovery-go`, `03c-discovery-decision`).
- [x] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
      → wrapper: GPU_RELEASE_POLL ok=1; nvidia-smi GPUs 1,2 at 4 MiB (GPU 5
      3308 MiB is miraz's — untouched); "GPU RELEASE VERIFIED (completion)";
      `gpu_release.json` released=true inner_rc=0; one-shot port check:
      9013 `ConnectionRefusedError [WinError 10061]`. The wrapper's verdict
      is fail-closed on the port (release_verdict returns "port 9013 still
      answering" → NOT verified), so VERIFIED implies the port closed.
- [x] One commit, message starts `10b:`.
      → `measurement.jsonl` (738 rows), `measurement_run.json`,
      `gpu_release.json` (release proof, updated; tracked since ticket 08),
      ticket + board; no quarantine file exists (invalid JSON 0). No
      `measurement_invalid.jsonl` on disk.

## Ticket log

### 2026-11-11 — pre-launch state check (read-only, zero sends)

No runner instance alive (`Get-CimInstance Win32_Process -Filter "Name like
'python%'"` → no output); HEAD `0cb929b` on `f856e1f` (10a), tree clean apart
from untracked `.opencode/`. Read-only preflight re-run:

```
$ python scripts/run_measurement.py preflight --class concrete_mixer_truck
=== MEASUREMENT PREFLIGHT (ticket 10a build; read-only, zero sends) ===
Gate 03-server-go: answered, elected=True (answers: {'Q1': 'yes'})
Discovery decision: proceed at gate 03c-discovery-decision (arm A seeds verbatim, never re-sent)
Prompt arm-a: sha256 a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af (hash over raw bytes, locked by ticket 08)
Prompt arm-b: sha256 6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a (hash over raw bytes, locked by ticket 08)
Prompt arm-c: sha256 2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca (hash over raw bytes, locked by ticket 08)
Image policy: max_side=0, native bytes (ticket 08 dry_run_summary.json, binding)
Settings: temperature 0.1, max_model_len 8192, max_tokens 512
Working crops: 246
Complete matrix: 738 pairs (246 crops x 3 arms)
Arm A: 246 rows seeded VERBATIM from discovery.jsonl (hash equality proven; never re-sent)
To send (arms B/C): 492 requests (246 crops x 2 arms)
Logged so far: 0 pairs; remaining: 738 requests
ZERO SENDS in this ticket; the server stays stopped.
```

Matches 10a's pasted preflight exactly — the dir had not drifted.

### 2026-11-11 — live run (independent fallback, exact 10a command)

```
$ python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/run_measurement.py measurement --class concrete_mixer_truck
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 27136)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 105s
Seeded arm A VERBATIM from discovery.jsonl: 246 records appended, zero requests (owner chose proceed at 03c)
  50 requests this invocation (296/738 pairs logged; latest c0028 arm-c: prompt=3287 latency=1.306s)
  100 requests this invocation (346/738 pairs logged; latest c0071 arm-c: prompt=3293 latency=1.3061s)
  150 requests this invocation (396/738 pairs logged; latest c0100 arm-c: prompt=4301 latency=1.5275s)
  200 requests this invocation (446/738 pairs logged; latest c0127 arm-c: prompt=3299 latency=1.4412s)
  250 requests this invocation (496/738 pairs logged; latest c0161 arm-c: prompt=3353 latency=1.3739s)
  300 requests this invocation (546/738 pairs logged; latest c0189 arm-c: prompt=3301 latency=1.3696s)
  350 requests this invocation (596/738 pairs logged; latest c0233 arm-c: prompt=3408 latency=1.361s)
  400 requests this invocation (646/738 pairs logged; latest c0266 arm-c: prompt=3286 latency=1.3505s)
  450 requests this invocation (696/738 pairs logged; latest c0299 arm-c: prompt=3286 latency=1.2608s)

=== MEASUREMENT SUMMARY (no rates — error analysis only) ===
Matrix complete: 738/738 pairs (246 working crops x 3 arms)
Arm A: 246 rows seeded VERBATIM from discovery.jsonl (never re-sent)
Requests this invocation: 492; invalid JSON: 0; downscaled: 0
prompt_tokens max=5345 avg=1967.3; latency avg=1.35s max=23.2291s; all_fit=True
Owner decisions recorded verbatim (server_go, discovery_go, discovery_decision)
Metadata: G:\Project\Insite\Auto_annotate\reports\confirmation\concrete_mixer_truck\measurement_run.json
Next: scripts/score_phase0.py (ticket 11) joins labels locally and reports the numbers.
Inner command exited: reason=completion rc=0
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3308 MiB

GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock
```

Run window 06:33:53 → 06:45:10 UTC (metadata), 492 requests; server healthy
after 105 s. GPU 0/5 are miraz's — untouched (0 shows 4 MiB, 5 shows 3308 MiB).

### 2026-11-11 — GPU release proof file + port check

`gpu_release.json` (written by the wrapper on the completion path; the verdict
is fail-closed on the port — `release_verdict` marks "port 9013 still
answering" as NOT released):

```
{
  "ts": "2026-11-11T06:45:24+00:00",
  "reason": "completion",
  "inner_rc": 0,
  "released": true,
  "detail": "GPU 1: 4 MiB, GPU 2: 4 MiB",
  "nvidia_smi": "GPU_RELEASE_POLL iterations=1 ok=1\nindex, memory.used [MiB]\n0, 4 MiB\n1, 4 MiB\n2, 4 MiB\n3, 4 MiB\n4, 4 MiB\n5, 3308 MiB\n"
}
```

One-shot port check after the run (single check, not polling):

```
$ python -c "...socket.create_connection(('192.168.55.23', 9013), timeout=5)..."
PORT 9013: ConnectionRefusedError - [WinError 10061] No connection could be made because the target machine actively refused it
```

### 2026-11-11 — independent verification of the log (counts only, no rates)

```
$ python -c "...count rows in measurement.jsonl..."
total rows: 738
by arm: {'arm-a': 246, 'arm-b': 246, 'arm-c': 246}
distinct (crop_id, arm): 738
```

Out-dir listing: `measurement.jsonl` + `measurement_run.json` present; **no
`measurement_invalid.jsonl`** (invalid JSON 0, so no quarantine file);
`gates/` still exactly `03-server-go`, `03b-discovery-go`,
`03c-discovery-decision` (no new gates). No held-back file read or sent
(`held_back_boxes_never_read: 82` in metadata).

### 2026-11-11 — run metadata (measurement_run.json, key fields pasted)

```json
"ticket": "10b-measurement"
"temperature": 0.1, "max_tokens": 512, "max_model_len": 8192
"image_policy": {"max_side": 0, "native": true, "fixed_by": "ticket 08 dry_run_summary.json"}
"owner_decisions": {
  "server_go":          gate 03-server-go, answers {Q1: yes}, channel disk, answer_file_sha256 c105a9ea…ec57c
  "discovery_go":       gate 03b-discovery-go, answers {Q1: yes}, channel disk, answer_file_sha256 295a5b0d…aa4ce
  "discovery_decision": gate 03c-discovery-decision, answers {Q1: proceed, Q2: none}, answer_file_sha256 8598e569…2cc45,
                        meaning "proceed: arm-A discovery records seed the measurement verbatim (ticket 10)"
}
"arm_a_seed": {"records": 246, "verbatim": true, "resent": false,
               "prompt_sha256_matches_locked": true, "manifest_sha256_matches_current": true}
"manifest_sha256": "2c2a477e20fd3a967c91bc6ccec5ba74862e3b6b11c735d761364d5d7e9abb46"
"prompt_sha256": {"arm-a": "a7072c81…bf6af", "arm-b": "6ebb6153…b3a", "arm-c": "2eaa4710…96ca"}
"matrix": {"working_crops": 246, "expected_pairs": 738, "seeded_pairs": 246, "to_send_pairs": 492,
           "logged_pairs": 738, "remaining_pairs": 0, "missing_pairs": 0, "duplicate_rows": 0,
           "pairs_outside_matrix": [], "complete": true}
"records": 738, "requests_this_invocation": 492, "invalid_json_replies": 0,
"downscaled": [], "all_fit": true
```

### 2026-11-11 — commit (on the owner's word)

Committed `measurement.jsonl` + `measurement_run.json` + `gpu_release.json` +
this ticket + the board update. `git status --ignored` checked before the
commit; `ssh.json` / `.opencode/` never added.

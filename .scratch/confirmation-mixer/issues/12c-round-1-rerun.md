# 12c — HITL round 1: working-set re-run + re-score

**What to do:** re-run the working set under the round-1 card (12b) and
re-score. NO new code (12a tooling, ticket 10 mechanics, ticket 11 gates).
The sealed side is neither sent nor read.

**Blocked by:** 12b — owner elected a round. If 12b recorded a skip, this
ticket is closed skipped-with-record (freeze already written there).

**Status:** resolved (2026-11-12) — owner elected **round 2**; frontier 13a.

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build), 12b (owner session), 12c (re-run + re-score, this file).
Criteria unchanged, only distributed.

## Acceptance criteria

- [x] Working set re-run (all three arms, same settings) via ticket 10's
      mechanics and re-scored; all ticket 11 gates re-applied; carry-forward
      record updated. Old prompt hash stays in history — nothing overwritten.
- [x] Round number, answers, card diff, hashes, and new rates logged in the
      round log that ticket 15 reproduces.
- [x] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [x] Ends with the owner's recorded decision: round 2 (13a) or freeze. If
      freeze: write the freeze record here (final card hash, final prompt
      hashes, final carry-forward arm + dial) and close 13a/13b as
      skipped-with-record.
- [x] One commit, message starts `12c:`.

## 1. Preflight (read-only, zero-send) — PASS

`python scripts/hitl_round.py preflight --round 1 --class concrete_mixer_truck`

```
{
  "class": "concrete_mixer_truck",
  "round": 1,
  "zero_send": true,
  "working_crops": 246,
  "arms": ["arm-a", "arm-b", "arm-c"],
  "planned_pairs": 738,
  "crop_hashes_valid": 246,
  "baseline_card_verified": "v00",
  "current_card_verified": "v01",
  "prompt_manifest": "hitl/cards/v01/prompts.json",
  "prompt_sha256": {
    "arm-a": "6794d98d2b35654e2edef6bbec3cd85d4d2eabfbdf8ee69103ce94775fe35f3c",
    "arm-b": "8ea434cf9bf47bb1e55ddfde9425892aa2be13bcb4a2dcabb3ed78192b02d67d",
    "arm-c": "336a567cefd4c3aac6c5175aff9855ed6cc3d65846074133b51fd9b2f34cdb5a"
  },
  "settings": {
    "temperature": 0.1, "max_tokens": 512, "max_model_len": 8192,
    "image_policy": {"max_side": 0, "native": true}
  },
  "owner_election_verified": true,
  "ready_to_run": true,
  "run_blockers": []
}
```

Election yes (gate `04-round-1`), v00→v01 chain verified, no freeze, 246/246
crop hashes, ticket-08 policy (`rd.verify_fixed_policy` + initial image policy
assert), 738 pairs, all three prompt hashes are v01's, output paths structurally
separate from baseline (`hitl/round-01/`). One-shot port check before launch:
`PORT 9013: ConnectionRefusedError` (server stopped, as 12b left it).

## 2. Live re-run (independent fallback, ticket-02 wrapper)

Command (the 10b pattern; the real dir has no orchestrator state):

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/hitl_round.py run --round 1 --class concrete_mixer_truck
```

All three arms sent under v01, NO discovery seed. Final measurement summary:

```
=== MEASUREMENT SUMMARY (no rates — error analysis only) ===
Matrix complete: 738/738 pairs (246 working crops x 3 arms)
Seeded rows: 0; all arms sent under this prompt bundle
Requests this invocation: 1; invalid JSON: 0; downscaled: 0
prompt_tokens max=5529 avg=2151.3; latency avg=1.44s max=43.9137s; all_fit=True
```

`measurement_run.json` (ticket `12c-round-1-rerun`): matrix complete=true,
expected/logged 738, seeded 0, remaining/missing/duplicate 0,
pairs_outside_matrix []; records 738; invalid_json_replies 0; downscaled [];
all_fit true; prompt_tokens_max 5529 avg 2151.3; latency_avg 1.44 max 43.9137
(the 43.9 s row is the post-start warmup request); temp 0.1, max_tokens 512,
max_model_len 8192, image_policy max_side=0 native; manifest_sha256
`2c2a477e…`; prompt_sha256 = v01 (above); `held_back_boxes_never_read: 82`.
Independent log check: **738 rows = 246/246/246 by arm, 738 distinct
(crop_id, arm), 0 duplicates.** The run spanned three invocations because of
the two incidents below (423 + 315 + 1 pairs); the log is the cumulative record.

## 3. Incidents (integrity log for ticket 15)

**Incident A — local PC restart orphaned the remote server.** The owner's PC
restarted mid-run (after 423/738 pairs). The local wrapper died; the kernel
released the OS lock (no stale lock). The remote vLLM server on the GPU box is
a separate machine and kept running (port 9013 OPEN) — the wrapper's cleanup
never ran. Recovery: stopped it via the wrapper's own QUICKSTART §5 mechanism
(`run_safety.ServerControl.stop_and_verify`, single SSH connection, in-connection
nvidia-smi poll — no SSH polling):

```
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 2900 MiB
released = True   detail = GPU 1: 4 MiB, GPU 2: 4 MiB
port 9013 open after stop = False
```

**Incident B — NULL crash-tail merged on resume.** The restart left an
unterminated, NULL-padded partial row (NTFS zero-fill of unflushed bytes).
`run_safety.read_log` drops an unterminated trailing line in memory, so the
first resume read 423 clean pairs and sent the 315 missing ones — but the
append landed directly after the corrupt tail (no separating newline), merging
the partial row with the first new row (c0179 arm-a) into one invalid 1962-byte
line. The final `read_log` then raised `JSONDecodeError: Expecting value: line
1 column 1 (char 0)`; inner rc=1. The wrapper released the GPUs on that failure
(`GPU RELEASE VERIFIED (failure): GPU 1: 4 MiB, GPU 2: 4 MiB`). Recovery (data
only, NO script change): backed up the corrupt original outside the repo, then
atomically dropped the single corrupt segment, preserving the 737 valid rows
byte-for-byte (temp + fsync + os.replace). Post-repair: 737 distinct pairs, 0
duplicates, only c0179 arm-a missing. The final resume re-sent that one pair
(the designed in-flight re-send), completing 738/738. Every row in the committed
log is runner-written under v01; no rate or reply was hand-edited.

**Follow-up (owner requested, pending approval):** a small "crash recovery"
BUILD ticket to (a) detect + safely stop an orphaned server on resume and (b)
truncate a corrupt log tail before appending. New code, so per R9 it is its own
fresh chat — NOT part of 12c (run-only). Drafted only on the owner's word.

## 4. Automatic GPU release (R6) — VERIFIED

`gpu_release.json` (run root, written by the wrapper on the completion path):

```
{
  "ts": "2026-11-12T06:39:54+00:00",
  "reason": "completion",
  "inner_rc": 0,
  "released": true,
  "detail": "GPU 1: 4 MiB, GPU 2: 4 MiB",
  "nvidia_smi": "GPU_RELEASE_POLL iterations=1 ok=1\nindex, memory.used [MiB]\n0, 4 MiB\n1, 4 MiB\n2, 4 MiB\n3, 4 MiB\n4, 4 MiB\n5, 2900 MiB\n"
}
```

Wrapper console: `GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB`,
`Lock released`. One-shot port check after the run: `PORT 9013:
ConnectionRefusedError - refused/closed`. GPUs 0/5 are miraz's — untouched
(0 at 4 MiB, 5 at 2900 MiB).

## 5. Round-log verify (read-only) — VERIFIED

`python scripts/hitl_round.py verify --round 1 --class concrete_mixer_truck`

```
{
  "class": "concrete_mixer_truck",
  "round": 1,
  "status": "verified",
  "round_log": ".../hitl/round-01/round.json",
  "round_log_sha256": "aa1b36fb22fc6b9cb2c7faaa1c8dd710ef2a2826bd9de418a1ebfc9ab863b39b",
  "zero_send": true
}
```

`round.json` rebuilds byte-identical. status=completed, card_update v00→v01
(card `f7061f6a…`, prompts v01), measurement matrix complete 738/738,
`final_carry_forward.status = "refused"`, `next_decision = "pending"` (the
round-2 election is formalized by 13a at gate `05-round-2`; see §7).
`carry_forward.json` ABSENT (refused, by design).

## 6. Re-score (ticket-11 seam, local label join) — separation STILL FAILS

Mechanical selection changed **arm-c → arm-b**, dial **0.9**. At the dial
(twins-allowed):

| Metric | Result | Bar | Verdict |
|---|---|---|---|
| touches | 14/246 = 5.69% (Wilson 3.42–9.32%) | ≤30% | PASS |
| false_accept | 1/161 = 0.62% (Wilson 0.11–3.43%) | ≤1% | PASS |
| false_rejects | 0/85 = 0% (Wilson 0–4.32%) | ≤10% | PASS |
| separation | c0107 at conf 0.9 = dial | all raw FAs < dial | **FAIL** |

`gates.separation`: `{ok: false, dial: 0.9, n_false_accepts: 4, violations:
[{crop_id: c0107, confidence: 0.9}]}`; `gates.false_rejects.breach: false`;
`gates.carry_forward_written: false`; refusals: `["separation: 1 raw false
accept(s) at/above the dial 0.9"]`. `carry_forward: null`.

Per-arm raw false accepts (twins-allowed), all self-report "concrete mixer truck":
- **arm-a (4):** c0030@0.9, c0049@0.9, c0127@0.9, c0318@0.95 — dial 0.95,
  touches 86/246=34.96% (MARGINAL). **Improved from 9 → 4 vs ticket 11; c0107
  is no longer an arm-a false accept.**
- **arm-b (4, SELECTED):** c0107@0.9, c0237@0.85, c0243@0.85, c0318@0.85 —
  dial 0.9, touches 14/246=5.69% (PASS). c0107 is the ONLY raw FA at/above the
  dial; the other three sit at 0.85, safely below.
- **arm-c (4):** c0107@0.95, c0237@0.85, c0243@0.85, c0318@0.9 — dial 0.95,
  touches 34/246=13.82% (PASS).

C-arm rule: C carries only if ≥5pp fewer touches than B at their own dials;
arm-c 13.82% vs arm-b 5.69% → delta −8.13pp (C is worse), so **arm-b** is
selected (template default). arm-c's dial rose to 0.95 because at 0.9 its FA
is 2/161=1.24% (>1%).

**Net effect of card v01:** fixed 5 of the 9 round-1 arm-a confusions (including
c0107 in arm-a), but **c0107 persists in arm-b (0.9) and arm-c (0.95), exactly
at each arm's dial.** The entire separation blocker is now one crop: c0107.
Carry-forward REFUSED again; the sealed box stays shut.

## 7. Owner decision (human gate) — ROUND 2

Presented the re-score (separation still failing on c0107) and asked round 2
(13a) or freeze. **Owner's verbatim selection: "Round 2 (target c0107)".**

Recorded: the owner elects the second and FINAL improvement round, targeting
c0107. No freeze written. `round.json.next_decision` remains `"pending"` because
gate `05-round-2` (election + confusions + round-2 contact sheet) is created and
answered by **13a** (`round-2-prepare` → `ensure_gate`/`read_gate` → `apply-card
v02`); 12c cannot create that gate without 13a's contact sheet. 13a verifies its
precondition from this ticket's recorded election. 13a/13b are NOT skipped.

**Handoff → 13a** (round-2 prep: owner answers + card v02; NO sends). After 13a:
13b (re-run + freeze record) → 14 (sealed, only if carry-forward becomes
eligible) → 15 (report).
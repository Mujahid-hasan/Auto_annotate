# 13b — HITL round 2: re-run + re-score, then the card freezes

**What to do:** re-run the working set under the round-2 card (13a), re-score,
and write the FREEZE record. After this ticket the card is frozen: no further
tuning before the sealed box opens. NO new code.

**Blocked by:** 13a

**Status:** resolved (2026-11-12 — re-run + re-score + freeze complete,
GPU release VERIFIED; carry-forward REFUSED at the round cap; owner review
APPROVED 2026-11-12, one commit `13b:`).

Split record: ticket 13 was split 2026-11-11 (owner-approved, R9) into 13a
(owner answers + card) and 13b (re-run + freeze record, this file). Criteria
unchanged, only distributed.

## Acceptance criteria

- [x] Working set re-run (three arms, same settings) and re-scored via ticket
      10's mechanics; all ticket 11 gates re-applied; carry-forward record
      updated. Old prompt hash stays in history.
- [x] FREEZE record written at the end: final card hash, final prompt hashes,
      final carry-forward (arm + dial). The 12a freeze refusal is active: any
      card edit after freeze is refused by code until the run closes.
- [x] No round 3 exists. Any request for one goes to the owner as a NEW
      experiment decision, never as an extension of this run.
- [x] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [x] One commit, message starts `13b:`. (owner's word given 2026-11-12)

## 1. Precondition (read-only) — VERIFIED

- Card chain verifier (12a tooling, rehashes every artifact):
  `VERIFIED card chain head: v02`, card sha256 `cb41fb7b…`, prompts arm-a
  `e067de94…`, arm-b `f9068c75…`, arm-c `9991262d…` — all match 13a's record.
- Gate `05-round-2/gate.json`: `status: answered`, `elected: true`,
  `answers.Q1: yes`, `answer_file_sha256: 312bb8ac…` — matches 13a.
- No `freeze.json` (run root or `hitl/`), no `carry_forward.json` anywhere.
- `hitl/round-01/round.json`: status=completed, `next_decision="pending"`,
  `final_carry_forward.status="refused"` (candidate arm-b @ 0.9 kept as
  evidence) — the round-1 record 13a built on.

## 2. Preflight (read-only, zero-send) — PASS

`python scripts/hitl_round.py preflight --round 2 --class concrete_mixer_truck`

```
{
  "class": "concrete_mixer_truck",
  "round": 2,
  "zero_send": true,
  "working_crops": 246,
  "arms": ["arm-a", "arm-b", "arm-c"],
  "planned_pairs": 738,
  "crop_hashes_valid": 246,
  "baseline_card_verified": "v00",
  "current_card_verified": "v02",
  "prompt_manifest": "hitl/cards/v02/prompts.json",
  "prompt_sha256": {
    "arm-a": "e067de94c2196c9b37d2a16d3accd0a6108bea4f779725af5021a256f9ad1929",
    "arm-b": "f9068c753ccf0b8683a887c2713a4ab551a2bf117ffd6465a0fcb643c452cdd0",
    "arm-c": "9991262dc5cf3a2586ccd75c1ef95d102ffeb85995f6005de441608369bfb3b4"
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

One-shot port check before launch: `PORT 9013: refused/closed ->
ConnectionRefusedError` (server stopped, as 13a left it).

## 3. Live re-run (independent fallback, ticket-02 wrapper)

Command (the 12c pattern; the real dir has no orchestrator state):

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/hitl_round.py run --round 2 --class concrete_mixer_truck
```

Lock acquired (pid 27724); server launch GPUs=1,2 port=9013 MAXLEN=8192;
`Server healthy after 106s`. All three arms sent under v02, NO discovery seed,
**one invocation, no incidents**. Final measurement summary:

```
=== MEASUREMENT SUMMARY (no rates — error analysis only) ===
Matrix complete: 738/738 pairs (246 working crops x 3 arms)
Seeded rows: 0; all arms sent under this prompt bundle
Requests this invocation: 738; invalid JSON: 0; downscaled: 0
prompt_tokens max=5737 avg=2359.3; latency avg=1.38s max=22.8487s; all_fit=True
```

`measurement_run.json` (ticket `13b-round-2-rerun`): matrix complete=true,
expected/logged 738, seeded 0, remaining/missing/duplicate 0,
pairs_outside_matrix []; records 738; invalid_json_replies 0; downscaled [];
all_fit true; prompt_tokens_max 5737 avg 2359.3; latency_avg_s 1.38
max 22.8487 (the 22.8 s row is the post-start warmup request); temp 0.1,
max_tokens 512, max_model_len 8192, image_policy max_side=0 native (fixed_by
ticket 08); manifest_sha256 `2c2a477e…`; prompt_sha256 = v02 (above);
`held_back_boxes_never_read: 82`; run span 2026-11-12T08:56:54→09:13:55 UTC
(17 min 01 s incl. 106 s server start). Independent log check: **738 rows =
246/246/246 by arm, 738 distinct (crop_id, arm), 0 duplicates.** No
`measurement-invalid.jsonl` on disk.

## 4. Re-score (ticket-11 seam, local label join) — separation FAILS, carry-forward REFUSED

Mechanical selection changed **arm-b → arm-a**, dial **0.9 → 0.0**. At the
mechanical dial (twins-allowed):

| Metric | Result | Bar | Verdict |
|---|---|---|---|
| touches | 3/246 = 1.22% (Wilson 0.42–3.52%) | ≤30% | PASS |
| false_accept | 1/161 = 0.62% (Wilson 0.11–3.43%) | ≤1% | PASS |
| false_rejects | 1/85 = 1.18% (Wilson 0.21–6.37%) | ≤10% | PASS |
| separation | c0127 at conf 0.85 ≥ dial 0.0 | all raw FAs < dial | **FAIL** |

`gates.separation`: `{ok: false, dial: 0.0, n_false_accepts: 1, violations:
[{crop_id: c0127, confidence: 0.85}]}`; `gates.false_rejects.breach: false`
(crop_ids ["c0023"]); `gates.carry_forward_written: false`; refusals:
`["separation: 1 raw false accept(s) at/above the dial 0.0"]`.
`carry_forward: null`; `carry_forward.json` ABSENT (refused, by design).

**Why the dial is 0.0 (fixed mechanical rule, plan §8):** the dial is the
minimum-touches threshold with FA ≤ 1%. arm-a's single raw false accept is
already 1/161 = 0.62% ≤ 1% at threshold 0, so the dial sits at 0.0 (touches
3/246). The §7 separation rule then requires 100% of raw false accepts
strictly below 0.0 — unsatisfiable with any raw false accept. Reported
as-is; no cherry-picking (full curve committed, `hitl/round-02/curve.csv`,
39 rows incl. strict column and baselines).

Per-arm raw false accepts (twins-allowed), all self-report "concrete mixer truck":
- **arm-a (1, SELECTED):** c0127@0.85 — dial 0.0, touches 3/246=1.22% (PASS).
  c0127 is a partial-occlusion accept ("tilted cylindrical drum … belongs to
  the main vehicle in focus", crop_quality partial, target_fully_in_frame no);
  it was an arm-a FA in round 1 too (@0.9), now the only one.
- **arm-b (2):** c0107@0.95, c0237@0.85 — dial 0.9, touches 17/246=6.91%
  (PASS). Separation FAIL: c0107@0.95 > dial 0.9.
- **arm-c (2):** c0107@0.9, c0237@0.85 — dial 0.9, touches 14/246=5.69%
  (PASS). Separation FAIL: c0107@0.9 = dial 0.9.

C-arm rule: C carries only if ≥5pp fewer touches than B at their own dials;
arm-c 5.69% vs arm-b 6.91% → delta +1.22pp (C better but <5pp) → arm-b stays
the template default for the B/C comparison; the overall mechanical selection
is arm-a (fewest touches among the FA-eligible arms).

**c0107 — the round-2 target — CLEARED in arm-a, persists in arm-b/arm-c.**
Actual v02 replies from the log:
- arm-a: `verdict bad, confidence 0.95, seen_class concrete_pump_truck` —
  "The vehicle in focus is a concrete pump truck, identifiable by the long
  articulated boom arm and hydraulic stabilizer legs; the tilted drum is not
  visible on this vehicle." The card's pump-truck rule worked as intended.
- arm-b: `verdict good, confidence 0.95` — still claims a tilted rotating drum
  on the chassis.
- arm-c: `verdict good, confidence 0.9` — same claim.

Round-2 queue outcomes (4 directives): c0107 cleared in arm-a only; c0237
cleared in arm-a, persists in arm-b/arm-c @0.85 (below their dials — not
violations there); c0243 and c0318 cleared in ALL arms. New cost: c0023 is a
new arm-a false reject (`verdict bad, confidence 0.1`, "too blurry and
low-quality to confirm") — FR 0/85 → 1/85 = 1.18%, still under the 10% ceiling.

**Net effect of card v02:** arm-a raw FAs 4 → 1 (c0030, c0049, c0318 cleared;
c0107 cleared; c0127 persists), arm-b 4 → 2, arm-c 4 → 2; selection moved to
arm-a with the lowest touches yet (1.22%). But the separation gate still
fails — on c0127 in the selected arm-a (dial 0.0 mechanics), and c0107 still
sits at/above the dial in arm-b/arm-c. **Carry-forward REFUSED; the sealed box
stays shut.** Round cap reached: the card freezes at v02 and the final
measurement stands (plan §6); §7: stop and report, no sealed opening.

## 5. Freeze record — WRITTEN (round-cap), refusal active, verify VERIFIED

`hitl/freeze.json` (auto-written by `run --round 2` after completed scoring;
create-once):

```
{
  "schema": 1,
  "class": "concrete_mixer_truck",
  "reason": "round-cap",
  "election_round": 2,
  "last_completed_round": 2,
  "final_card": {"version": "v02", "file": "hitl/cards/v02/card.json",
    "sha256": "cb41fb7b8f66e698eca506c791764988d3f6c183f5a7848c725d41867a4fd73b"},
  "final_prompts": {
    "arm-a": {"sha256": "e067de94c2196c9b37d2a16d3accd0a6108bea4f779725af5021a256f9ad1929"},
    "arm-b": {"sha256": "f9068c753ccf0b8683a887c2713a4ab551a2bf117ffd6465a0fcb643c452cdd0"},
    "arm-c": {"sha256": "9991262dc5cf3a2586ccd75c1ef95d102ffeb85995f6005de441608369bfb3b4"}},
  "card_chain_head": {"file": "hitl/cards/v02/record.json",
    "sha256": "751d35ece98e08bece527685d52949aa90fb4cb4b05dd654569c411de367eca4"},
  "source_scores": {"file": "hitl/round-02/scores.json",
    "sha256": "38649e0bc9b80c448ef72cc4d0581132eb31e47f81edd96c01e7a31692c1843b"},
  "final_carry_forward": {
    "status": "refused", "arm": null, "dial": null,
    "refusals": ["separation: 1 raw false accept(s) at/above the dial 0.0"],
    "candidate_selection": {"arm": "arm-a", "threshold": 0.0,
      "classification": "PASS",
      "touches": {"numerator": 3, "denominator": 246, "rate": 0.012195…},
      "false_accept": {"numerator": 1, "denominator": 161, "rate": 0.006211…}}
  }
}
```

(Full file on disk; candidate kept as evidence, never mislabeled eligible.)

Post-freeze mutation refusal — demonstrated by code, no writes:
- `preflight --round 2` → `ready_to_run: false`, `run_blockers: ["freeze
  record exists"]` (rc=0, read-only).
- `apply-card --round 2` → `FATAL: HITL run is frozen; card mutation is
  forbidden: …/hitl/freeze.json` (rc=1, refused before writing).
- `preflight --round 3` → `error: argument --round: invalid choice: '3'
  (choose from 1, 2)` (rc=2). **No round 3 interface exists.**

`python scripts/hitl_round.py verify --round 2 --class concrete_mixer_truck`

```
{
  "class": "concrete_mixer_truck",
  "round": 2,
  "status": "verified",
  "round_log": ".../hitl/round-02/round.json",
  "round_log_sha256": "f12ddcd4cdb35e2acb06c5a5cd9c2e6b79cd188f63717f91f65d6465eb19ed75",
  "zero_send": true
}
```

`round.json` rebuilds byte-identical. status=completed, card_update v01→v02,
measurement matrix complete 738/738, `final_carry_forward.status="refused"`,
`next_decision="freeze"` (terminal — the round-cap freeze is the recorded
decision; no further election exists).

## 6. Automatic GPU release (R6) — VERIFIED

`gpu_release.json` (run root, written by the wrapper on the completion path):

```
{
  "ts": "2026-11-12T09:14:10+00:00",
  "reason": "completion",
  "inner_rc": 0,
  "released": true,
  "detail": "GPU 1: 4 MiB, GPU 2: 4 MiB",
  "nvidia_smi": "GPU_RELEASE_POLL iterations=1 ok=1\nindex, memory.used [MiB]\n0, 4 MiB\n1, 4 MiB\n2, 4 MiB\n3, 4 MiB\n4, 4 MiB\n5, 3308 MiB\n"
}
```

Wrapper console: `Inner command exited: reason=completion rc=0`,
`GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB`,
`Lock released`. One-shot port check after the run: `PORT 9013:
refused/closed -> ConnectionRefusedError`. GPUs 0/5 are miraz's — untouched
(0 at 4 MiB, 5 at 3308 MiB).

## 7. Tests (no code changed this ticket; environment intact)

```
262 passed in 38.51s
```

**Working-set only (R5):** every input resolved through the 12a `WorkingScope`
allowlist; `held_back_boxes_never_read: 82`; no held-back manifest,
staged_held, or sealed artifact was read or sent. The sealed box stays shut.

## 8. Owner review (human gate) — APPROVED (2026-11-12)

Presented: the re-score (selection arm-a @ dial 0.0, all rate gates PASS,
separation FAIL on c0127; c0107 cleared in arm-a, persists in arm-b/arm-c)
and the terminal round-cap freeze (carry-forward honestly refused, candidate
arm-a @ 0.0 kept as evidence). Per plan §6/§7 the final measurement stands
and there is no sealed opening; ticket 14 does not run on a refused
carry-forward. Any further improvement is a NEW experiment decision for the
owner, never a round 3.

The continuing chat re-verified the disk state read-only before the review:
`freeze.json` and `gpu_release.json` match this ticket, `scores.json` gates
match §4, and `verify --round 2` rebuilt `round.json` byte-identical
(sha256 `f12ddcd4cdb35e2acb06c5a5cd9c2e6b79cd188f63717f91f65d6465eb19ed75`,
zero_send=true).

**Owner's word (2026-11-12, review prompt in chat): "Approve — commit 13b".**
The owner approved the round-2 re-score and the round-cap freeze; this ticket
resolves with one commit. Next: ticket 15 (report + owner review) on the
refused outcome; ticket 14 does not run.
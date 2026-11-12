# 13a — HITL round 2 prep: owner answers + card update (conditional)

**What to do:** the second and FINAL improvement round's owner session, only
if the owner elected it at the end of 12c. NO sends, NO new code (12a tooling).
The sealed side is neither sent nor read.

**Blocked by:** 12c — its log must record the owner electing round 2. If the
owner froze or skipped instead, 13a AND 13b are closed skipped-with-record —
the freeze stands, nothing runs.

**Status:** resolved (2026-11-12 — owner session: election yes, 4 verbatim
directives, owner-approved card v02 published; ZERO sends, NO new code, server
stayed stopped). Commit pending the owner's word.

Split record: ticket 13 was split 2026-11-11 (owner-approved, R9) into 13a
(owner answers + card, this file) and 13b (re-run + freeze record). Criteria
unchanged, only distributed.

## Acceptance criteria

- [x] Precondition verified from 12c's log: the owner elected round 2.
- [x] Same input scoping as round 1 (12a tooling, board rule R5): working-set
      artifacts and the current card only; held-back/sealed paths rejected by
      the tooling itself.
- [x] Owner answers recorded verbatim; card diff + new raw-byte prompt hash
      committed together; old hash stays in history.
- [x] NO SENDS in this ticket; the server stays stopped.
- [ ] One commit, message starts `13a:`. **(pending owner's word)**

**13b inherits:** the re-run, re-score, freeze record, GPU release.

---

## Evidence (2026-11-12, owner session — pasted output)

**Precondition (verified from 12c's record, read-only):** 12c §7 records the
owner's verbatim election "Round 2 (target c0107)". On disk:
`hitl/round-01/round.json` status=completed, `next_decision="pending"`; current
card v01 sha256 `f7061f6acc509110a36837d76c833078fe38a55a3e979675590aef337664423a`;
no `freeze.json`; no `carry_forward.json`. Round 2 was elected, so 13a/13b are
NOT skipped.

**Prepare (already run in the prior chat, 12a tooling, no inference):**
`python scripts/hitl_round.py prepare --round 2 --class concrete_mixer_truck`
built `hitl_round2_queue.csv` (4 arm-b rows from the round-1 selected arm's
twins-allowed raw false accepts: c0107, c0237, c0243, c0318; c0107 marked
`selected_arm_gate_violation=yes`), the card draft (a byte copy of v01), and the
round-2 contact sheet `hitl/round-02/confusions-sheet-02.jpg` (disk-only). The
sheet was displayed and reviewed by the owner. Pre-edit check proved the on-disk
queue equals the deterministic round-2 bytes (no drift):

```
queue == deterministic round-2 bytes (pre-edit): True
```

**ELECTION — gate `05-round-2`** (created via `orch.ensure_gate`, ingested via
`orch.read_gate` — the 12b pattern, no new code). The round-2 contact sheet was
attached (`contact_sheet.jpg`, byte-identical to the source). Persisted
`gate.json`:

```
status: answered | elected: True
answer_file_sha256: 312bb8ac1fe51c62b6db37bb3fec2c77bf29c502b278393d0a017a51b798eb06
answers.Q1: yes
answers.Q2: this is pump truck in focus so verdict bad this is pump truck in focus so verdict bad this is drum alright but one it is partial, two it is vertical not titled, three no truck attached, four size is too small, five partial crop and finally this is a manhole rings might be back part of a truck. this is bad because too zoomed in, no titled solid cylinder, no truck is within view.
```

Q2 is the owner's four confusion statements verbatim (one per line in
`answers.txt`; the orchestrator joins wrapped lines with a space). The per-crop
binding is the queue's `label_directive` column below. The gate folder is
disk-only (gitignored, like `04-round-1`); the owner's words are committed via
`v02/owner-answers.csv`, `v02/owner-answers.json`, and `record.json`.

**QUEUE — 4 verbatim directives** transcribed into `hitl_round2_queue.csv`
(only `label_directive` changed; every other field byte-preserved). `apply-card`
validated the queue against the round-1 evidence (no field drift).

```
non-directive fields byte-preserved: True
queue sha256: 5a354cd04c9d91ec1f6ad43a745e27e77692c44d7c95ae04b7b972cc25f14223
owner-answers.csv byte-identical to queue: True
owner-answers.json round: 2 | directive count: 4 | all non-empty: True
crop_ids: c0107 c0237 c0243 c0318
```

Per-row `label_directive` (verbatim):
- c0107: this is pump truck in focus so verdict bad
- c0237: this is pump truck in focus so verdict bad
- c0243: this is drum alright but one it is partial, two it is vertical not titled, three no truck attached, four size is too small, five partial crop and finally this is a manhole rings
- c0318: might be back part of a truck. this is bad because too zoomed in, no titled solid cylinder, no truck is within view.

**CARD v02 — owner-approved wording.** The agent drafted the model-facing card
from the owner's four directives (targeting c0107); the owner approved it
explicitly ("Approve, publish v02") before apply. Changes: `must_have` (drum must
be mounted at a tilt on the vehicle in focus, never vertical, truck must be in
view), `reject` (pump truck in focus = bad even with a background mixer drum; a
background drum sliver is not a mixer; manhole/stacked rings = vertical, no
truck; over-zoomed fragment with no truck = bad), and the `target_part` +
`competing_structure` checklist questions. UNCHANGED: `accept` (protects real
mixers, FR stays 0/85), `confusable` (7 classes), `display_name`, the
`crop_quality` + `target_fully_in_frame` checklist items, and the 19 example
slots.

`python scripts/hitl_round.py apply-card --round 2 --class concrete_mixer_truck`
→ `{"card_version": ".../hitl/cards/v02"}`. `record.json` (hash-chained,
immutable):

```
previous_card_sha256: f7061f6acc509110a36837d76c833078fe38a55a3e979675590aef337664423a  (v01)
card_sha256:          cb41fb7b8f66e698eca506c791764988d3f6c183f5a7848c725d41867a4fd73b  (v02)
prompt arm_a: 6794d98d2b35654e2edef6bbec3cd85d4d2eabfbdf8ee69103ce94775fe35f3c -> e067de94c2196c9b37d2a16d3accd0a6108bea4f779725af5021a256f9ad1929
prompt arm_b: 8ea434cf9bf47bb1e55ddfde9425892aa2be13bcb4a2dcabb3ed78192b02d67d -> f9068c753ccf0b8683a887c2713a4ab551a2bf117ffd6465a0fcb643c452cdd0
prompt arm_c: 336a567cefd4c3aac6c5175aff9855ed6cc3d65846074133b51fd9b2f34cdb5a -> 9991262dc5cf3a2586ccd75c1ef95d102ffeb85995f6005de441608369bfb3b4
example_sha256: 19 slots x01..x19 UNCHANGED (v01 == v02: True)
diff_sha256: 49bf1f22102d1f89841fa88b24f48c043f7564682f3c6e14b8a71e2960a65058
queue_sha256: 5a354cd04c9d91ec1f6ad43a745e27e77692c44d7c95ae04b7b972cc25f14223
answers_sha256: 6a06451b9b737d8c8c070a0b073feddd7282ac7a37f56f9328ee2d2cbc416054
owner_election.gate: 05-round-2 | answers.Q1: yes | answer_file_sha256: 312bb8ac…
```

Chain verifier (read-only, rehashes every artifact):

```
VERIFIED card chain head: v02
example slots unchanged (v01==v02): True | count: 19
all three prompt hashes changed: True
v01 card.json still present: True | v01 card sha: f7061f6a…  (history intact)
```

**Round-2 preflight (read-only, zero-send) — ready for 13b:**

```
{
  "class": "concrete_mixer_truck", "round": 2, "zero_send": true,
  "working_crops": 246, "arms": ["arm-a", "arm-b", "arm-c"],
  "planned_pairs": 738, "crop_hashes_valid": 246,
  "baseline_card_verified": "v00", "current_card_verified": "v02",
  "prompt_manifest": "hitl/cards/v02/prompts.json",
  "prompt_sha256": {
    "arm-a": "e067de94c2196c9b37d2a16d3accd0a6108bea4f779725af5021a256f9ad1929",
    "arm-b": "f9068c753ccf0b8683a887c2713a4ab551a2bf117ffd6465a0fcb643c452cdd0",
    "arm-c": "9991262dc5cf3a2586ccd75c1ef95d102ffeb85995f6005de441608369bfb3b4"
  },
  "settings": {"temperature": 0.1, "max_tokens": 512, "max_model_len": 8192,
               "image_policy": {"max_side": 0, "native": true}},
  "owner_election_verified": true, "ready_to_run": true, "run_blockers": []
}
```

**NO SENDS / server stopped** (one-shot port check, no SSH polling):

```
PORT 9013: refused/closed -> ConnectionRefusedError
```

**Tests** (no code changed this ticket; environment intact):

```
262 passed in 53.60s
```

**Working-set only (R5):** every input resolved through the 12a `WorkingScope`
allowlist; no held-back manifest, staged_held, or sealed artifact was read or
sent. The sealed box stays shut; ticket 14 opens it once (only if carry-forward
becomes eligible after 13b).

**Handoff → 13b** (round-2 re-run + re-score + freeze record + GPU release; NO
new code). After 13b: 14 (sealed, only if carry-forward eligible) → 15 (report).
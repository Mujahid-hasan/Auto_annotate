# 12b — HITL round 1: owner session (election, answers, card update)

**What to do:** the model's confused working-set cases reach the owner; the
owner's answers update the reference card under a new prompt hash. NO sends,
NO new code (tooling built in 12a). The sealed side is neither sent nor read.

**Blocked by:** 12a

**Status:** resolved (2026-11-11 — owner session: election yes, 9 verbatim
directives, card v01 published; ZERO sends, NO new code, server stayed stopped)

Split record: ticket 12 was split 2026-11-11 (owner-approved, R9) into 12a
(tooling build), 12b (owner session, this file), 12c (re-run + re-score).
Criteria unchanged, only distributed.

## Acceptance criteria

- [x] OWNER ELECTION recorded: a round runs only if the owner chooses it after
      seeing ticket 11's results. Skipping is a valid, recorded outcome.
- [x] If the owner SKIPS: record the skip, write the freeze record (card
      unchanged since approval — final card hash, final prompt hashes, final
      carry-forward arm + dial), and close 12c/13a/13b as skipped-with-record.
      Stop here. **(NOT TRIGGERED — owner elected yes; no freeze written.)**
- [x] Confusion queue presented to the owner (HUMAN GATE); answers recorded
      verbatim.
- [x] Card diff + new prompt hash (raw bytes) committed together; old hash
      stays in history.
- [x] Input scoping enforced by the 12a tooling (working-set only, R5).
- [x] NO SENDS in this ticket; the server stays stopped.
- [ ] One commit, message starts `12b:`. **(pending owner's word)**

**12c inherits:** the working-set re-run, re-score, round log, GPU release,
and the owner's round-2-or-freeze decision.

---

## Evidence (2026-11-11, owner session — pasted output)

**Review method (owner-approved tweak):** the contact sheet
`hitl/round-01/confusions-sheet-01.jpg` was displayed in chat first; the owner
reviewed all nine crops from the sheet and wrote a directive for each — no
individual `view_crop.py` opens were needed. The owner then asked the agent to
improve the card wording for model comprehension; the agent drafted it from the
owner's guidance and the owner approved it explicitly ("approve the wording and
give yes for election"). The owner's per-crop words stay verbatim in the queue
and the v01 answer archive; the improved wording is the model-facing card.

**ELECTION — gate `04-round-1`** (created via `orch.ensure_gate`, ingested via
`orch.read_gate` — the ticket-09 pattern, no new code). Persisted `gate.json`:

```
status: answered | elected: True
answer_file_sha256: f9ff7cb4d9224fbef57d62f185663394188cf40ce91923ab9dc82ca0bdd5ffb9
answers.Q1: yes
answers.Q2: one important thing is that when there is a concrete mixer truck there is often a concrete pump truck docked at the back of a mixer truck to pump the concrete. easy to distinguish is that concrete pump truck do not have titled cylinder like drum (this is the most idetifiable part of a concrete mixer truck), the pump truck also have boom arm and hydraulic leg. the chasis is empty(image 1-4, 6 part above wheel is kind of empty) when the arm are extended and full when it is folded.
```

**QUEUE — 9 verbatim directives** transcribed into `hitl_round1_queue.csv`
(only `label_directive` changed; every other field byte-preserved). Rows 2/3
carry the owner's exact words "almost same images as 1 so same case apply."
`apply-card` validated the queue against ticket-11 evidence (no field drift).

```
queue sha256: d79ef92fb4e3635fb3542ef09b0191697ee3a91d85674ee0d7c84cc8fb9609bd
owner-answers.csv byte-identical to queue: True
owner-answers.json round: 1 | directive count: 9 | all non-empty: True
crop_ids: c0030 c0049 c0080 c0107 c0123 c0127 c0237 c0243 c0253
```

**CARD v01 published** — `python scripts/hitl_round.py apply-card --round 1
--class concrete_mixer_truck` → `{"card_version": ".../hitl/cards/v01"}`.
`record.json` (hash-chained, immutable):

```
previous_card_sha256: 944b8c479be062a7c2129f34b1c3ab800939731617b87b57c5f311bdf9aced97  (v00)
card_sha256:          f7061f6acc509110a36837d76c833078fe38a55a3e979675590aef337664423a  (v01)
prompt arm_a: a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af -> 6794d98d2b35654e2edef6bbec3cd85d4d2eabfbdf8ee69103ce94775fe35f3c
prompt arm_b: 6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a -> 8ea434cf9bf47bb1e55ddfde9425892aa2be13bcb4a2dcabb3ed78192b02d67d
prompt arm_c: 2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca -> 336a567cefd4c3aac6c5175aff9855ed6cc3d65846074133b51fd9b2f34cdb5a
example_sha256: 19 slots x01..x19 UNCHANGED (v00 == v01: True)
diff_sha256: 9b92db5d94f9ced2f1e40818d182605ea0bd66c6282417c6831f707117f86d39
owner_election.gate: 04-round-1 | answers.Q1: yes
```

The v00 arm-a hash `a7072c81…` matches the ticket-06 definition lock. The card
diff (`v01/card.diff`) changes `must_have`, `accept`, `reject`, and the
`competing_structure` checklist question; `confusable` and the example slots are
untouched. Chain verifier (read-only, rehashes every artifact):

```
VERIFIED card chain head: v01
record example_sha256 v00==v01: True
arm_a prompt changed: True
```

**NO SENDS / server stopped** (one-shot port check, no SSH polling):

```
PORT 9013: refused/closed -> ConnectionRefusedError
```

**Tests** (no code changed this ticket; environment intact):

```
262 passed in 60.34s (0:01:00)
```

**Working-set only (R5):** every input resolved through the 12a `WorkingScope`
allowlist; no held-back manifest, staged_held, or sealed artifact was read or
sent. The sealed box stays shut; ticket 14 opens it once.
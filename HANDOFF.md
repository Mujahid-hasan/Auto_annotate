# HANDOFF — Phase 0 telehandler

**Written:** 2026-11-08, after ticket 10. **Updated:** 2026-11-09, after the owner's
report review (addendum committed `58606b5`); 2026-11-10, context-window ceiling test
recorded in `docs/verification/CONTEXT-WINDOW-FINDINGS.md` (capacity test only — no
crops sent, Phase 0 verdict unchanged); 2026-11-10, owner moved all dataset folders
into `Datasets/` — scripts and `configs/classes.yaml` (`datasets_root`) updated,
committed run records keep their original paths; 2026-11-10, mixer confirmation
board re-sequenced to option B (conductor first, 15 tickets, R9 short-task rule);
2026-11-10, **owner APPROVED the confirmation plan as drafted, FR ceiling ≤ 10%
— global gate OPEN**; same day, owner direction: orchestrator must run agent-free
(disk-file gates, fixed naming — ticket 03); 2026-11-10, **mixer ticket 01 resolved**
(class-agnostic pipeline prefactor, commit `6bc44a3`: byte-identical Phase 0
re-score, 62 tests pass); 2026-11-10, **mixer ticket 02 resolved** (runner safety:
OS-held single-instance lock, resume, automatic GPU release — commit `175638a`,
90 tests); 2026-11-10, **mixer tickets 03–07 resolved** (orchestrator `610ba08`,
integrity preflight `64f54be`, design screening `abb5cd2`, definition approved +
hash-locked `aab987b`, staging + 75/25 split `2b3d168`; 121 tests pass);
2026-11-11, **mixer ticket 08 resolved** (dry run + token measurement, three
arms — commit `20d63d2`, board marking `9524627`; 48/48 requests fit the 8192
window natively, downscale policy fixed `max_side=0`, owner server go-ahead
recorded, GPUs 1,2 released; 145 tests pass); 2026-11-11, **mixer ticket 09
resolved** (discovery pass, arm A — commit `adde854`: 246/246 working crops
sent exactly once, 0 invalid JSON, 0 overflow; analysis found 9 false
accepts, all one `seen_class` cluster "concrete mixer truck", no confusable
class claimed; owner gates `03b` yes / `03c` **proceed** recorded verbatim;
GPUs 1,2 released and pasted; 160 tests);
2026-11-11, **owner approved the R9 split
of the heavy tickets** — 10 → 10a/10b, 12 → 12a/12b/12c, 13 → 13a/13b
(build/run separated; 09/11/14/15 stay whole); board + ticket files
restructured, no acceptance criterion changed; same day, **mixer ticket 10a
resolved** (measurement build, ZERO sends — commit `f856e1f`: `scripts/
run_measurement.py` seeds arm A VERBATIM from the 246 discovery records with
hash equality proven by code and sends arms B/C exactly once per crop;
fail-closed invalid-JSON quarantine, overflow, resume; orchestrator stage
`measurement` wired; 185 tests green; read-only real-dir preflight proved
the matrix: 246 crops × 3 arms = 738 pairs = 246 seeded + 492 to send; launch
decision recorded: independent fallback); 2026-11-11, **mixer ticket 10b
resolved** (measurement live run — commit `d05e110`: complete matrix 738/738
= 246 arm-A seed VERBATIM + 492 sent, each pair exactly once, 0 invalid JSON,
0 duplicates, all_fit; GPUs 1,2 released, port 9013 refused; no quarantine
file; no rates reported — counts only until ticket 11);
2026-11-11, **mixer ticket 11 resolved** (score, curves, arm selection —
commits `bc5167b`, `462be5e`: arm-c selected at dial 0.9, touches 13/246 =
5.28%, FA 1/161 = 0.62%, FR 0/85 = 0%; **SEPARATION GATE FAILED** — c0107
falsely accepted at conf 0.9 = the dial — so carry-forward is REFUSED and the
sealed box may NOT open until a HITL round fixes it; full curve + scores
committed, no carry_forward.json);
2026-11-11, **mixer ticket 12a resolved** (HITL round tooling build, ZERO
sends — commit `39e3171`: `scripts/hitl_round.py` + `view_crop.py`, runner/
scorer seams, orchestrator round stages + owner-skip freeze delegation; 262
tests green; baseline re-score byte-identical; real-dir prepare/preflight
proven, apply-card/run/verify refuse fail-closed before the election; port
9013 refused); 2026-11-11, **mixer ticket 12b resolved** (round-1 owner
session, ZERO sends — commit `47dfb65`: election at gate `04-round-1` answered
yes verbatim, 9 verbatim `label_directive`s from the contact-sheet review,
owner-approved agent-improved card; `apply-card` published immutable v01, card
`944b8c47…`→`f7061f6a…`, all three prompt hashes changed, 19 example slots
unchanged, chain head v01 verified; no new code, server stayed stopped; 262
tests); 2026-11-12, **mixer ticket 12c resolved** (round-1 re-run + re-score —
all three arms re-sent on 246 working crops under card v01, 738/738 pairs, no
discovery seed; selection changed arm-c → **arm-b** at dial 0.9, touches
14/246 = 5.69% PASS, FA 1/161 = 0.62%, FR 0/85 = 0%; **SEPARATION STILL FAILS**
— c0107 at conf 0.9 = the dial in arm-b, 0.95 in arm-c — carry-forward REFUSED
again, sealed box stays shut; card v01 cleared 5 of 9 arm-a confusions incl.
c0107 in arm-a, but c0107 persists in arm-b/arm-c at each dial; GPU release
VERIFIED, round.json byte-identical verify sha256 `aa1b36fb…`; two incidents
recorded — PC-restart orphaned server stopped via the wrapper, NULL crash-tail
repaired data-only with 737 rows preserved + 1 pair re-sent; **owner elected
round 2** verbatim "Round 2 (target c0107)"); 2026-11-12, **mixer ticket 13a
resolved** (round-2 owner session, ZERO sends — gate `05-round-2` answered yes
verbatim, 4 verbatim `label_directive`s from the round-2 contact-sheet review,
owner-approved agent-improved card targeting c0107; `apply-card --round 2`
published immutable v02, card `f7061f6a…`→`cb41fb7b…`, all three prompt hashes
changed, 19 example slots unchanged, `accept`/`confusable` untouched, chain head
v02 verified; round-2 preflight ready_to_run=true; no new code, server stayed
stopped; 262 tests); 2026-11-12, **mixer ticket 13b resolved** (round-2 re-run
+ re-score + round-cap freeze — commit `a1b2e3d`: 738/738 pairs under card v02,
NO discovery seed, one invocation, no incidents; selection arm-b → **arm-a**,
dial 0.9 → **0.0**, touches 3/246 = 1.22%, FA 1/161 = 0.62%, FR 1/85 = 1.18% —
all rate gates PASS; **SEPARATION FAILS on c0127@0.85 vs dial 0.0** (the dial
collapsed to 0.0 because raw FA is already ≤1% at threshold 0 — fixed plan-§8
mechanics); c0107 CLEARED in arm-a, persists in arm-b/arm-c; carry-forward
REFUSED at the round cap, terminal `freeze.json` written, card frozen at v02,
post-freeze mutation refusal active; GPU release VERIFIED; **owner approved
the re-score + freeze verbatim "Approve — commit 13b"**; the default plan-§7
consequence was stop-and-report with no sealed opening);
2026-11-12, **owner authorized a ONE-TIME DIAGNOSTIC sealed opening** — a
conscious plan-§7 override ("the 82 are expendable", abundant unannotated data,
the next card validates on fresh data; the verdict stays REFUSED, the sealed
number is informational; score the refused CANDIDATE arm-a @ dial 0.0 from
`hitl/freeze.json`, no `carry_forward.json`); ticket 14 split **14a/14b** (R9,
build/run separated); same day, **mixer ticket 14a resolved** (sealed-opening
BUILD, ZERO sends — commit `981f49e`: `scripts/run_sealed_confirmation.py` on
the `run_measurement.run_matrix` seam, arm-a only @ dial 0.0, temp 0.1, native
bytes, MAXLEN 8192, held `manifest_held.jsonl`, log `sealed.jsonl`; identity
re-derived from split seed 20261110 with a byte-equal working-mapping proof,
labels join LOCALLY hash-verified; downgrade rules verbatim, twins-allowed AND
strict; `box_opened.json` create-once after 82/82, re-open FATAL, marker-only
recovery; orchestrator `sealed-open` wired + `--dry`; `run_matrix` generalized
via defaulted fields, working callers byte-identical; 296 tests pass (22 new),
Phase 0 re-score byte-identical PASSED, real-dir preflight FATAL exit 1 at the
unanswered `06-sealed-go` gate; `scripts/run_sealed.py` Phase 0 untouched);
same day, **mixer ticket 14b resolved** (sealed-opening RUN, NO new code — the
box is now OPEN and never
re-opens: gate `06-sealed-go` recorded verbatim before any send, answer sha256
`d4e634a9…`; 82/82 pairs, arm-a exactly once, 0 invalid JSON, 0 downscaled,
all_fit, `sealed.jsonl` 84081 bytes sha256 `5ed0f2b5…`; `box_opened.json`
written; labels joined LOCALLY hash-verified, identity re-derived from seed
20261110; diagnostic at dial 0.0 twins-allowed — sealed FA 1/57 = 1.75%, FR
1/25 = 4.00%, flag 1/82, coverage 81/82, touches 2/82 = 2.44%, raw bar FAIL,
0 downgrade triggers → final classification PASS (provisional, informational),
strict FA 1/51 / FR 0/20 / touches 2/71; **verdict stays REFUSED**; live
re-open FATAL rc 1, zero sends, log bytes unchanged; GPU release VERIFIED on
both paths, GPUs 1,2 at 4 MiB, port 9013 refused).
**Phase 0 is complete and reviewed.**
**Resume point:** mixer confirmation ticket **15** (report + owner review — the
LAST ticket; fresh chat). 14b is resolved (commit `14b:`, above): the sealed 82
are OPEN and can never re-open, the diagnostic is scored, the verdict stays
REFUSED. Ticket 15 adds the sealed diagnostic section to
`reports/confirmation/concrete_mixer_truck/REPORT.md` and records the
owner-review addendum (owner pastes approved wording), then refreshes HANDOFF.
Precondition: 14b resolved. Board `.scratch/confirmation-mixer/index.md`;
ticket file `.scratch/confirmation-mixer/issues/15-report-review.md`. One
ticket per fresh chat (R9). Nothing may be re-run or re-tuned: the frozen card
v02 is terminal, no round 3 exists, and the sealed number is informational
(never a promotion).
**Repo:** git, branch `main`. Latest ticket commit `4738006` (mixer 14b).
Phase 0 report `a642620`, review addendum `58606b5`.
Working tree at handoff: clean apart from untracked `.opencode/`, `.planning/`,
`docs/verification/AGENT-FREE-RUNBOOK.md` (do not add); gitignored
scratch/dry/staged/gates dirs exist on disk only.

> **Phase 0 telehandler:** the sealed box is OPEN (2026-11-08T16:58:04Z) and scored.
> It is never opened again: `stage_held_back.py` refuses to re-stage, `run_sealed.py`
> refuses to re-send a complete `sealed_run.json`. Nothing may be re-tuned.
>
> **Mixer confirmation (separate box, separate script):** the sealed 82 were OPENED
> ONCE in ticket 14b (2026-11-12) as an owner-authorized DIAGNOSTIC (plan-§7 override;
> the verdict stays REFUSED, the number is informational, never a promotion) and are
> closed forever — `run_sealed_confirmation.py` refuses any re-open (FATAL, zero sends,
> tested live). The frozen card v02 is never edited; no round 3. The inference server is
> STOPPED (GPUs released automatically after 14b on both the completion and the refusal
> path, GPUs 1,2 at 4 MiB, port 9013 refused); ticket 15 needs no server.

---

## 1. Read these first, in this order

| Order | File | Why |
|---|---|---|
| 1 | `docs/verification/PHASE-0-PLAN.md` | **authoritative.** §12 report structure, §11 bar, §11.1 sealed-box rules |
| 2 | `.scratch/phase0-telehandler/index.md` | ticket board, dependency graph, status vocabulary |
| 3 | `reports/phase0/telehandler/REPORT.md` | **the deliverable** — verdict, full curve, limits, integrity |
| 4 | `.scratch/phase0-telehandler/issues/10-report.md` | how the report was assembled |
| 5 | `reports/phase0/telehandler/sealed_scores.json` | sealed vs working at t=0.9, Wilson both sides, downgrade rules, strict check |
| 6 | `reports/phase0/telehandler/scores.json` | working-set rates, the curve recommendation, `carry_forward_dial` |
| 7 | `.scratch/phase0-telehandler/issues/08-score-and-curve.md` | dial derivation, console output, **owner addendum: the FA cluster is misidentification, not usability** |
| 8 | `reports/phase0/telehandler/curve.csv` | all 36 rows — the report shows the full curve, no cherry-picking |
| 9 | `reports/phase0/telehandler/sealed_run.json` | run metadata incl. `invocation_history` (the double-send incident and its resolution) |
| 10 | `docs/verification/telehandler-decision-bar.md` | the dated bar; downgrade rules live in plan §11.1 |

`CONTEXT.md` has the dataset schema. `FINDINGS.md` and `DESIGN.md` are historical; the plan wins.
`docs/verification/CONTEXT-WINDOW-FINDINGS.md` (2026-11-10) records the verified window
ceiling (131,072 tokens on GPUs 1,2) and the preserved arm-B prompt/example bundle.

---

## 2. State at handoff

| Ticket | Status | Commit |
|---|---|---|
| 01 Fix the decision bar | resolved | `7e554c6` |
| 02 One crop, end to end | resolved | `7e554c6` |
| 03 Integrity preflight | resolved | `de49f85` |
| 04 Definition, checked against 35 crops | resolved, approved | `e2ce7bc` |
| 05 Staged set, split, label-free manifests | resolved | `cfee121` |
| 06 Dry run and token measurement | resolved | `f922235` |
| 07 Discovery + full run, both arms | resolved | `0d6c341` |
| 08 Score and curve | resolved | `a0c8a2b` (addendum `c9bca31`) |
| 09 Open the sealed box, once | resolved | `d273c68` |
| 10 Report | resolved | `a642620` |

Mixer confirmation (board `.scratch/confirmation-mixer/index.md`): tickets
01–14b resolved — 01 `6bc44a3`, 02 `175638a`, 03 `610ba08`,
04 `64f54be`, 05 `abb5cd2`, 06 `aab987b` (definition approved + hash-locked,
arm A `a7072c81…`), 07 `2b3d168`, 08 `20d63d2`, 09 `adde854` (2026-11-11),
10a `f856e1f` (2026-11-11, measurement build, zero sends), 10b `d05e110`
(2026-11-11, measurement live run: matrix complete 738/738), 11 `bc5167b` +
`462be5e` (2026-11-11, score/curves/arm selection: arm-c at dial 0.9, touches
5.28%, FA 0.62%, FR 0%; **separation FAILED on c0107 → carry-forward
refused, no sealed opening**), 12a `39e3171` (2026-11-11, HITL round tooling
build, zero sends, 262 tests), 12b `47dfb65` (2026-11-11, round-1 owner
session: election yes, 9 verbatim directives, card v01 published, zero sends),
12c (2026-11-12, round-1 re-run + re-score: 738/738 under v01, selection
arm-c → arm-b at dial 0.9, touches 5.69%, FA 0.62%, FR 0%; **separation STILL
FAILED on c0107 → carry-forward refused again**; owner elected round 2),
13a (2026-11-12, round-2 owner session: election yes, 4 verbatim directives,
card v02 published, zero sends),
13b `a1b2e3d` (2026-11-12, round-2 re-run + re-score + round-cap freeze:
738/738 under v02, selection arm-a @ dial 0.0, touches 1.22%, FA 0.62%,
FR 1.18% — all rate gates PASS; **separation FAILS on c0127@0.85 vs dial
0.0 → carry-forward REFUSED at the round cap**, card frozen at v02, owner
approved "Approve — commit 13b"),
14a `981f49e` (2026-11-12, sealed-opening BUILD, ZERO sends: mixer runner +
local scorer on the `run_matrix` seam, arm-a @ dial 0.0, orchestrator
`sealed-open` wired; 296 tests, Phase 0 re-score byte-identical; owner
authorized a ONE-TIME DIAGNOSTIC opening — conscious plan-§7 override, verdict
stays REFUSED, the sealed number is informational),
14b `4738006` (2026-11-12, sealed-opening RUN, NO new code: gate `06-sealed-go`
recorded verbatim before any send, box opened once — 82/82 arm-a pairs, 0
invalid JSON, `sealed.jsonl` 84081 bytes sha256 `5ed0f2b5…`; diagnostic sealed
FA 1/57 = 1.75%, FR 1/25 = 4.00%, touches 2/82 = 2.44% (raw bar FAIL, 0
downgrade triggers → final classification PASS provisional/informational,
strict FA 1/51 / FR 0/20 / touches 2/71); **verdict stays REFUSED**; live
re-open FATAL zero sends; GPU release VERIFIED both paths);
frontier is the LAST ticket, 15 (report + owner review: sealed diagnostic
section + owner-review addendum). The sealed 82 are now OPEN and never re-open.
The default plan-§7 consequence (no sealed opening on separation failure) was
consciously OVERRIDDEN by the owner on 2026-11-12: the 82 are expendable, the
next card validates on fresh data. Ticket 14 split 14a/14b —
owner-approved R9 split 2026-11-11 (build and run live in separate chats;
each lettered ticket = one fresh chat, one commit). The Phase 0 table above is history — nothing in it
may be re-run or re-tuned. Ticket 07 in one line: `scripts/stage_split.py`
staged the 328-crop pool (386 eligible − 58 spent) as 246 working / 124 images
and 82 held / 47 images — exactly 75/25 by image, seed `20261110`, colliding
basenames kept on one side; the held side is label-free with NO mapping file
(ticket 14 re-derives identity from the seed); spent-set lock re-recorded with
owner approval (`1dad02b3…`, canonical LF bytes); 22-check independent verify.
Ticket 08 in one line: `scripts/dry_run.py` (prepare/measure) sent 16 working
crops (round(386 × 2%) = 8 largest + 8 median) through arms A/B/C — 48/48 fit
the 8192 window on native bytes (prompt max A 2746 / B 3725 / C 5345; worst
row 5857 incl. 512 completion, 2335 headroom); **downscale policy fixed:
native, `max_side=0`, binding on every later mixer run**, per-row
downscaled/reencoded flags, fail-closed overflow FATAL; B = 10 examples
(+979 tokens vs A), C = 19 (+1620 vs B), hashes in the definition doc; owner
server go-ahead recorded verbatim in gate `03-server-go` and count-free
examples wording chosen (arm A lock untouched); orchestrator stages
`dry-run-prepare` → gate `03-server-go` → `dry-run` wired with full `--dry`
proof; GPU release verified (GPUs 1,2 at 4 MiB). Full-run projection:
738 requests ≈ 23 min.
Ticket 09 (mixer) in one paragraph (2026-11-11, live): gate `03b-discovery-go`
sheeted by the fallback command before any server contact, owner "Yes —
launch" recorded verbatim (disk channel); the live pass under the ticket-02
wrapper sent all 246 working crops through arm A only — each exactly once,
246 requests, 0 invalid JSON, 0 downscaled, all fit the 8192 window
(prompt max 2746, avg 774.7; latency avg 1.35 s, max 23.23 s warmup; run
5 min 52 s incl. 106 s server start); `discovery_run.json` carries the owner
decision verbatim. Analysis (local-only label join): 0 unparseable replies,
9 false accepts — every one self-reports "Concrete Mixer Truck" (conf
0.85–0.95), NONE of the seven confusable classes claimed; 8 of 9 are
partial-occlusion accepts citing a visible drum, c0123 is the clear outlier
("large cylindrical tank"). No rate computed anywhere (ticket 11 reports
numbers). Gate `03c-discovery-decision`: owner chose **proceed** with no
special instruction — arm-A records seed the measurement verbatim (ticket
10a/10b). Mechanical note: the 03c gate sheet was created by invoking
`orch.ensure_gate` (the orchestrator's own gate-step function, same call the
tests make) because `record-decision` reads but does not create the gate
folder; 10a did not need to fold it in — the measurement runner reads gate
`03-server-go` directly by path (never creates or re-ingests a gate sheet).
GPU release verified and pasted (GPUs 1,2 at 4 MiB; `gpu_release.json`
released=true). Committed `adde854` (runner, analysis, orchestrator plug-in,
tests, 246-row log, run metadata, false-accept details, ticket + board).
Ticket 10a (mixer) in one paragraph (2026-11-11, build, ZERO sends): the
runner is `scripts/run_measurement.py` with two subcommands — `measurement`
(seed arm A, send B/C, prove the complete matrix, write
`measurement_run.json` only on completeness) and `preflight` (strictly
read-only zero-send precondition check; the real-dir dry proof — a test pins
byte-for-byte dir equality across it). Preconditions checked BY CODE before
any send: gate `03-server-go` answered + elected, discovery decision
`proceed`, `rd.locked_arm_a_prompt` (ticket-06 definition lock), arm-B/C
hashes from `prompts.json`, `rd.verify_fixed_policy` (ticket-08 binding).
Arm A seeds VERBATIM: `validate_seed` proves discovery's manifest/prompt
hashes against current bytes, record count, crop set and per-row policy/
temp/window/validity, then a single `"w"` write appends the exact discovery
dicts (no added fields; a test asserts exact list equality vs
discovery.jsonl and that a resume invocation sends zero requests). Arms B/C
sent exactly once per crop; invalid JSON → `measurement_invalid.jsonl` +
FATAL (never logged complete); request failure FATAL rc 1, resumable;
overflow row logged + FATAL; resume refusals: duplicates, unknown arms,
mixed policy, tampered seed rows, hash drift. `dry_run.py` got a
behavior-preserving refactor (`load_prompt_texts`/`load_locked_examples`
extracted); orchestrator `STAGES["measurement"]` wired to this script
(ticket `10a`, produces `measurement_run.json`); run metadata's ticket field
is `10b-measurement` (the live run belongs to 10b). 24 new tests red-first;
**185 pass**. Real-dir preflight output (pasted in the ticket): gate
answered/elected, proceed, three prompt hashes (`a7072c81…` matches
discovery), 246 working crops, 738 pairs, 246 seeded, 492 to send, ZERO
SENDS. **Launch decision recorded: independent fallback** — the real dir has
no orchestrator state (tickets 04–09 ran via fallback), a fresh orchestrator
run would replay the settled gates, `--frozen-setup` would skip the round
elections the plan keeps (R6/R7); both paths invoke the same committed
script. **Gate situation for the 10b sends (recorded, no new gate needed):**
every setting is owner-locked at `03-server-go` (arms A/B/C, temp 0.1,
max_side=0, 8192 window, GPUs 1,2), and gate `03c-discovery-decision` IS the
measurement authorization — its proceed option reads "the arm-A discovery
records seed the measurement verbatim", and its Q2 ("Any instruction for the
measurement stage") was answered "none"; the board's global gate already
lists the remaining human gates as round elections + owner review only.
The runner checks all three recorded decisions by code, fail-closed, before
the first send. Committed `f856e1f`.
Ticket 10b (mixer) in one paragraph (2026-11-11, live run, NO new code):
launched by 10a's recorded independent-fallback command under the ticket-02
wrapper (lock pid 27136; server healthy after 105 s, GPUs=1,2 port=9013
MAXLEN=8192); arm A seeded VERBATIM from the 246 discovery records with zero
arm-A requests, arms B/C = 492 requests, each exactly once; inner rc=0.
MEASUREMENT SUMMARY: matrix complete 738/738; invalid JSON 0; downscaled 0;
all_fit (prompt tokens max 5345 avg 1967.3; latency avg 1.35 s, max 23.23 s
warmup; sending window 06:33:53→06:45:10 UTC, 11 min 17 s); metadata matrix
remaining/missing/duplicate all 0, complete true. Independent verification:
738 rows = 246/246/246 by arm, 738 distinct (crop_id, arm); no
`measurement_invalid.jsonl` on disk; gates dir unchanged (no new gates);
nothing held-back sent or read (`held_back_boxes_never_read: 82`).
Automatic GPU release pasted (GPUs 1,2 at 4 MiB; `gpu_release.json`
released=true, inner_rc=0, reason completion; port 9013 refused on a one-shot
check — the wrapper verdict is fail-closed on the port, so VERIFIED implies
closed). No rates computed anywhere — counts only until ticket 11. Committed
`d05e110` (`measurement.jsonl` 738 rows, `measurement_run.json`,
`gpu_release.json`, ticket + board).
Ticket 11 (mixer) in one paragraph (2026-11-11, local label join, NO sends):
`scripts/score_measurement.py` joined labels locally (hash-verified), built
the full curve (all rows committed `curve.csv`, twins-allowed + strict),
the mechanical dial per arm, and the pre-registered selection. Result:
**arm-c at dial 0.9** — touches 13/246 = 5.28% (PASS band), FA 1/161 = 0.62%
(≤1%), FR 0/85 = 0% (≤10% ceiling). But the **SEPARATION GATE FAILED**: of
arm-c's 5 raw false accepts, c0107 sits at conf 0.9 = the dial (the rule
needs 100% of raw FAs strictly below the dial). Carry-forward REFUSED — no
`carry_forward.json`, no sealed opening; the owner must elect a HITL round.
`carry_forward.json` is absent by design; `scores.json` records
`gates.separation.ok = false`. Committed `bc5167b` (hard gates) + `462be5e`
(verification + curve). Note: the committed CLI `main()` had a path bug
(repo root as working source); 12a's refactor repairs it and a regression
test pins the re-score byte-identical.
Ticket 12a (mixer) in one paragraph (2026-11-11, build, ZERO sends): the
reusable HITL round machinery for 12b–13b. `scripts/hitl_round.py` owns
`WorkingScope` (semantic working-only inputs, allowlist guard before any
read — held/sealed/traversal/unknown-crop all rejected), the deterministic
9-row confusion queue (= ticket-11 arm-A raw FAs, c0107 marked, empty
`label_directive`), the contact sheet, card bootstrap (`v00` reproduces the
locked prompt bytes exactly), hash-chained immutable card versions (atomic
rename), verbatim answer archival, unified card diff, the freeze writer
(create-once, derives all values, refused carry-forward serialized honestly)
+ post-freeze mutation refusal, round preflight/run/verify, and the
deterministic `round.json` projection. `scripts/view_crop.py` opens a
manifest-listed crop by `crop_id` (hash-verified, no path argument). Seams
extracted: `run_measurement.run_matrix` (parameterized arms/seed/dirs;
baseline wrapper unchanged) and `score_measurement.score_run`; the HITL
module copies scorer structures, never recomputes a rate; a post-card round
reruns ALL three arms (no discovery seed). Orchestrator gained
`round-1-prepare`/`round-1`/`round-2-prepare`/`round-2` stages (run stages
manage the server), narrowed gate sheet globs, and owner-skip freeze
delegation. 262 tests green; real-dir prepare/preflight proven (738 planned
pairs, 246/246 crop hashes, v00 verified), apply-card/run/verify refuse
fail-closed before the election; port 9013 refused. HITL artifacts marked
`-text` (rule 18); contact sheets disk-only. Committed `39e3171`.
Ticket 12c (mixer) in one paragraph (2026-11-12, live re-run + re-score, NO new
code): launched by the independent-fallback command under the ticket-02 wrapper
(`run_safety.py run --manage-server -- hitl_round.py run --round 1`); all three
arms re-sent on the 246 working crops under card v01, **738/738 pairs, NO
discovery seed**, 0 invalid JSON, 0 downscaled, all_fit (prompt tokens max 5529
avg 2151.3; latency avg 1.44 s, max 43.91 s warmup). Re-score via the ticket-11
seam (local label join): mechanical selection changed **arm-c → arm-b**, dial
**0.9** — touches 14/246 = 5.69% (PASS), FA 1/161 = 0.62% (≤1%), FR 0/85 = 0%
(≤10%). **SEPARATION GATE STILL FAILS**: c0107 at conf 0.9 = the dial in arm-b
(the other three arm-b raw FAs sit at 0.85, safely below); arm-c also carries
c0107 at 0.95 = its dial. C-arm rule: arm-c 13.82% touches vs arm-b 5.69% →
delta −8.13 pp (C worse), so arm-b selected (template default). Card v01 fixed
5 of the 9 round-1 arm-a confusions (arm-a raw FAs 9 → 4, c0107 cleared in
arm-a), but c0107 persists in arm-b/arm-c exactly at each dial — the whole
blocker is now one crop. Carry-forward REFUSED again (`carry_forward.json`
absent, `carry_forward: null`, refusals ["separation: 1 raw false accept(s)
at/above the dial 0.9"]); sealed box stays shut. GPU release VERIFIED
(completion, GPUs 1,2 at 4 MiB, port 9013 refused); `verify` rebuilds
`round.json` byte-identical (sha256 `aa1b36fb…`), `next_decision` stays
`"pending"` (gate `05-round-2` is 13a's work). **Two incidents** (integrity log
for ticket 15): (A) the owner's PC restarted mid-run after 423/738 pairs — the
local wrapper died, the kernel dropped the OS lock, but the remote vLLM server
was orphaned (port 9013 OPEN); stopped via `run_safety.ServerControl.stop_and_verify`
(single SSH, in-connection nvidia-smi poll, no SSH polling). (B) the restart
left a NULL-padded unterminated partial row (NTFS zero-fill); `read_log` drops
it in memory but doesn't heal the file, so the first resume's append merged the
partial row with c0179 arm-a into one invalid line → `JSONDecodeError`, inner
rc=1, wrapper released GPUs on failure. Repaired **data-only, NO script change**:
backed up the corrupt original outside the repo, atomically dropped the single
corrupt segment preserving 737 valid rows byte-for-byte (temp + fsync +
os.replace), re-sent the one missing pair (c0179 arm-a) → 738/738. Every
committed row is runner-written under v01; no rate or reply hand-edited.
**Owner decision (human gate): round 2**, verbatim "Round 2 (target c0107)" —
the second and FINAL improvement round; 13a/13b NOT skipped. A follow-up
"crash recovery" BUILD ticket (orphaned-server detection + corrupt-tail
truncation) is noted in the ticket, pending the owner's word — new code, so its
own fresh chat per R9, NOT part of run-only 12c.
Ticket 13a (mixer) in one paragraph (2026-11-12, owner session, ZERO sends, NO
new code): precondition verified from 12c §7 (owner elected round 2, "Round 2
(target c0107)"); `hitl/round-01/round.json` next_decision="pending", current
card v01 `f7061f6a…`, no freeze. The round-2 queue (4 arm-b raw false accepts:
c0107, c0237, c0243, c0318; c0107 the selected-arm gate violation) was prepared
in the prior chat and reviewed by the owner from the disk-only contact sheet.
Gate `05-round-2` created via `orch.ensure_gate` (round-2 sheet attached) and
ingested via `orch.read_gate`: Q1 yes (elected=true), Q2 the owner's four
confusion statements verbatim, answer-file sha256 `312bb8ac…`. Four verbatim
`label_directive`s transcribed into `hitl_round2_queue.csv` (only that column
changed; every other field byte-preserved; queue sha256 `5a354cd0…`; validated
against round-1 evidence, no field drift). The agent drafted the model-facing
card targeting c0107 (pump truck in focus = bad even with a background mixer
drum; a background drum sliver is not a mixer; vertical ring stack / no truck /
too small = bad; over-zoomed / no tilted cylinder / no truck in view = bad); the
owner approved the wording explicitly. `apply-card --round 2` published
immutable **v02**: card `f7061f6a…`→`cb41fb7b…`, prompt arm-a
`6794d98d…`→`e067de94…`, arm-b `8ea434cf…`→`f9068c75…`, arm-c
`336a567c…`→`9991262d…`; 19 example slots unchanged; `accept`/`confusable`/
`display_name` untouched; chain head v02 VERIFIED, v01 intact in history.
Round-2 preflight (read-only): ready_to_run=true, zero_send, 738 pairs, 246/246
crop hashes, current_card_verified=v02. Server stayed stopped (port 9013
refused); 262 tests pass. The gate folder + contact sheet are disk-only
(gitignored); the owner's words are committed via v02/owner-answers.* +
record.json.
Ticket 13b (mixer) in one paragraph (2026-11-12, live re-run + re-score +
freeze, NO new code): launched by the independent-fallback command under the
ticket-02 wrapper (`run_safety.py run --manage-server -- hitl_round.py run
--round 2`); all three arms re-sent on the 246 working crops under card v02,
**738/738 pairs, NO discovery seed, one invocation, no incidents**, 0 invalid
JSON, 0 downscaled, all_fit (prompt tokens max 5737 avg 2359.3; latency avg
1.38 s, max 22.85 s warmup; run 17 min 01 s incl. 106 s server start).
Re-score via the ticket-11 seam (local label join): mechanical selection
changed **arm-b → arm-a**, dial **0.9 → 0.0** — touches 3/246 = 1.22% (PASS),
FA 1/161 = 0.62% (≤1%), FR 1/85 = 1.18% (≤10%; c0023 is a new arm-a false
reject). **SEPARATION FAILS**: arm-a's single raw FA c0127@0.85 sits at/above
the dial 0.0 — the dial collapsed to 0.0 because arm-a's raw FA is already
≤1% at threshold 0 (fixed plan-§8 mechanics: minimum-touches dial with FA
≤1%), and no confidence can be strictly below 0.0; reported as-is, full curve
committed (39 rows). **c0107 — the round-2 target — CLEARED in arm-a**
(verdict bad, conf 0.95, seen_class concrete_pump_truck: the card's
pump-truck rule worked); it persists in arm-b @0.95 and arm-c @0.9 = each
dial. c0243/c0318 cleared in all arms; c0237 persists in b/c @0.85 (below
their dials). Net: arm-a raw FAs 4 → 1, arm-b 4 → 2, arm-c 4 → 2.
Carry-forward REFUSED (`carry_forward.json` absent, refusals ["separation:
1 raw false accept(s) at/above the dial 0.0"]); the terminal **freeze.json**
auto-wrote (reason round-cap, final card v02 `cb41fb7b…`, final v02 prompt
hashes, refused carry-forward with candidate arm-a @ 0.0 kept as evidence).
Post-freeze mutation refusal proven by code: preflight blocked ("freeze
record exists"), apply-card FATAL, round 3 rejected by the CLI (choices 1, 2).
`verify --round 2` rebuilds round.json byte-identical (sha256 `f12ddcd4…`,
re-verified in the review chat); round-02 `next_decision="freeze"` (terminal).
GPU release VERIFIED (completion, GPUs 1,2 at 4 MiB, port 9013 refused);
262 tests pass. **Owner review APPROVED 2026-11-12, verbatim "Approve —
commit 13b"** — one commit `a1b2e3d`. The default plan-§7 consequence was no
sealed opening on a refused carry-forward (stop and report); the owner later
consciously OVERRODE this (see 14a below). Any further improvement is a NEW
experiment decision for the owner, never a round 3.
Ticket 14a (mixer) in one paragraph (2026-11-12, BUILD, ZERO sends): the owner
authorized a ONE-TIME DIAGNOSTIC opening of the sealed 82 — a conscious plan-§7
override ("the 82 are expendable", abundant unannotated data, the next card
validates on fresh data; the verdict stays REFUSED, the sealed number is
informational; score the refused CANDIDATE arm-a @ dial 0.0 from
`hitl/freeze.json`, no `carry_forward.json`). Per R9 ticket 14 split 14a
(build) / 14b (run, fresh chat). Built `scripts/run_sealed_confirmation.py`
(subcommands run / preflight / score) on the `run_measurement.run_matrix` seam:
arm-a ONLY at the frozen dial 0.0 (never re-tuned), temp 0.1, native bytes
`max_side=0`, MAXLEN 8192; held `manifest_held.jsonl`, log `sealed.jsonl`
(committed — `raw*.jsonl` is gitignored), meta `sealed_run.json`. Preconditions
fail-closed BY CODE before any send: freeze (round-cap, refused, candidate
arm+dial), gate `06-sealed-go` answered + answer-file hash verified, card v02 +
all three prompt hashes match the freeze, held manifest count/hash vs
`split.json`, fixed-policy proof, no `box_opened.json` marker. Identity is
re-derived from split seed 20261110 (`stage_split.compute_split` +
`allocate_crop_ids`); PROOF = the re-derived working mapping is byte-equal to
committed `mapping_working.json` AND the re-derived held manifest is byte-equal
to `manifest_held.jsonl`; labels join LOCALLY only in the score phase
(per-crop sha256 vs staged bytes; held box_ids ∩ example box_ids = ∅ FATAL) —
the send phase never reads `preflight.json`/spent/design (a test hides
preflight.json and the send still succeeds). Scoring: downgrade rules verbatim
(sealed FA > 2× working AND > 2%; sealed flag > working + 10 points; each
trigger downgrades one level), twins-allowed AND strict columns, Wilson 95%,
uncertain split by cause, FR at dial vs ≤10% ceiling; working comparison =
round-02 arm-a twins-allowed decision_1pct, hash-pinned via
`freeze.source_scores`; verdict REFUSED, headline the working-set number
(provisional), `diagnostic_only=true`. `box_opened.json` is create-once AFTER
82/82 (atomic mkstemp+os.replace); marker+scores → re-open FATAL zero sends;
marker-only → recover the score with zero sends; marker+incomplete log → FATAL.
`run_matrix` was generalized via defaulted `MatrixRunContext` fields
(matrix_arms/manifest_name/split_side/log_name/meta_name/crops_key) — every
working-matrix caller stays byte-identical. Orchestrator `sealed-open` wired
(script, subcommand run, manage_server=True, produces
sealed_run.json/box_opened.json/sealed_scores.json) + `--dry` simulation.
`scripts/run_sealed.py` (Phase 0) untouched. 22 new deterministic-seam tests;
**296 pass**; Phase 0 re-score byte-identical PASSED; seam regression 85;
real-dir read-only preflight FATAL exit 1 at the unanswered `06-sealed-go` gate
(freeze + v02 card hashes verified before it), zero writes. Committed `981f49e`.
Ticket 14b (mixer) in one paragraph (2026-11-12, RUN, NO new code): gate
`06-sealed-go` was recorded verbatim BEFORE any send with the ticket-09
fallback pattern (`orch.ensure_gate` → both `Answer:` slots filled from the
owner's words → `orch.read_gate`), answer-file sha256 `d4e634a9…`, and a
throwaway recorder outside the repo asserted the joined answers equal the
ticket's override block before writing; the read-only preflight then passed
every code check (freeze round-cap/refused/candidate arm-a @ 0.0, card v02,
three prompt hashes, held 82/47). The committed 14a script ran under the
ticket-02 wrapper: **82/82 pairs, arm-a exactly once, 0 invalid JSON, 0
downscaled, all_fit=True**, temp 0.1, native bytes, MAXLEN 8192; `sealed.jsonl`
84081 bytes sha256 `5ed0f2b5…`; `box_opened.json` written after 82/82; labels
joined LOCALLY hash-verified; identity re-derived from seed 20261110 (working
mapping and held manifest byte-equal). Diagnostic at the frozen dial
(twins-allowed): sealed **FA 1/57 = 1.75%** (Wilson [0.31%, 9.29%]), FR 1/25 =
4.00%, flag 1/82, coverage 81/82, **touches 2/82 = 2.44%**; strict (11
example-image crops dropped): FA 1/51, FR 0/20, touches 2/71. Neither
downgrade rule triggered (FA rule needs >2% AND >2× working; flag rule needs
+10 points), so the recorded final classification is **PASS (provisional,
informational)** while the raw sealed bar at the dial reads FAIL because the FA
point estimate is above the 1% line — both facts are reported as-is, and the
**verdict stays REFUSED** (82 crops detect gross overfitting only; they cannot
certify 1%). The live re-open attempt exited FATAL rc 1 with zero sends and
`sealed.jsonl` bytes unchanged; automatic GPU release was VERIFIED on both the
completion and the failure path (`gpu_release.json` keeps the failure-path
record), GPUs 1,2 at 4 MiB, port 9013 refused. No production code was touched;
296 tests pass.
Ticket 02 in one line: `scripts/run_safety.py` holds one
machine-wide OS byte lock (second runner FATAL, even into a different out-dir;
the kernel drops it on process death, so there is no stale-lock reclaim at all),
resumes from the log with zero duplicate sends (at most the one in-flight pair
can repeat; earliest reply per `(crop_id, arm)` wins), and stops the server +
proves GPU 1,2 release **and** a closed port 9013 on completion, failure and
Ctrl-C; every run ticket must paste that proof before resolving.

Ticket 09 in one paragraph: the held-back 274 (166 images) were staged label-free and sent
arm B only at the unchanged prompt (`adfbc102…`), temp 0.1; labels joined locally afterwards.
At the fixed t=0.9: sealed FA **0/64** (Wilson ceiling 5.66%), touches **120/274 = 43.8%** —
3.5 points *below* working (47.3%). Neither §11.1 downgrade rule triggered (FA rule needs
>2% since working FA=0; flag rule needs >57.3%). Strict check drops the 3 twin crops
(c0310, c0311, c0506): same MARGINAL, touches 118/271. Raw t=0 FA was 8/64, all telehandler
self-reports at conf ≤0.85 — the same misidentification cluster as working; the dial defers
every one. **Final verdict: MARGINAL, provisional; the headline stays the working-set
number.** Two incidents are recorded in the ticket and `sealed_run.json → invocation_history`:
(1) two runner instances overlapped, 138 crops got two identical requests; the log was
deduplicated keeping the earliest reply per crop, duplicates quarantined in
`raw_sealed_duplicates.jsonl` (local); 14 crops had differing replies, exactly one action at
t=0.9 differs (c0699, human-good, accept vs flag — no FA either way), verdict unaffected.
(2) the scorer's image-level example check was wrong (twins are legal in the twins-allowed
column, plan §6); corrected to FATAL only on same-box overlap, strict column reported alongside.

Ticket 10 in one paragraph: `REPORT.md` written in plan §12 order from committed artifacts
only — verdict first (MARGINAL, provisional), all 36 curve rows, arms compared (examples
bought 21.3 touch-points for ~938 tokens/crop), twins-vs-strict gap interpreted as
negligible, baselines beaten on the joint bar, FA category = one misidentification cluster
(15/15 working arm-B, 3/3 arm-A, 8/8 sealed raw; per the 08 owner addendum), limits stated
(1% not certifiable: Wilson ceilings 1.88% working / 5.66% sealed), integrity itemized
(63 preflight exclusions, strict drops 7+3, both 09 incidents). No new sends. After the
commit, the vLLM server was stopped via tmux (QUICKSTART §5) and GPU memory verified
released: GPUs 1,2 at 4 MiB each, port 9013 refused. GPU 5 (2646 MiB) is miraz's — untouched.

Report review (2026-11-09): the owner reviewed `REPORT.md` with focus on §6; the
approved addendum was appended and committed `58606b5`. All §6 counts were re-derived
read-only from the local raw logs (labels joined locally; no sends, no re-tuning):
15/15 arm-B, 3/3 arm-A, 8/8 sealed raw FAs are telehandler self-reports, all at
conf ≤ 0.85. The addendum states the evidence boundary (visual confirmation covers
the 17 working crops only; the sealed 8 match by self-report shape) and the
carry-forward lesson for the confirmation class. Verdict unchanged: MARGINAL,
provisional.

**Gitignored run artifacts:** `.gitignore` excludes `reports/**/raw*.jsonl`,
`reports/**/inspect/`, `reports/**/staged/`, `reports/**/staged_held/`, `reports/**/examples/`.
They exist on this machine's disk; do not force-add them. `scores.json`, `curve.csv`,
`sealed_scores.json`, `sealed_run.json`, `box_opened.json`, the manifests, mappings and
console logs ARE committed. **Never re-send the sealed set** — on a fresh clone the committed
`sealed_scores.json` is the record; the box cannot be opened again. If working `raw.jsonl` is
ever missing, rerun `python scripts/run_phase0.py measurement --seed-discovery` (~20 min).

---

## 3. Rules that must survive a context reset

1. **One ticket per run.** Commit each ticket separately with its number in the
   message. Lettered tickets (10a/10b, …) each count as one ticket — one fresh
   chat, one commit.
2. **TDD at deterministic seams:** exclusion arithmetic (Phase 0 ticket 03), scoring math
   (Phase 0 ticket 08 — `tests/test_scoring.py`), class parameterization (mixer ticket 01 —
   `tests/test_pipeline_params.py`, includes the byte-identical Phase 0 regression),
   runner safety (mixer ticket 02 — `tests/test_run_safety.py`), orchestrator gates
   (mixer 03), preflight exclusion (mixer 04), staging/split math (mixer 07 —
   `tests/test_stage_split.py`), and dry-run sample/example/window math (mixer 08 —
   `tests/test_dry_run.py`), discovery runner + gates (mixer 09 —
   `tests/test_discovery.py`), measurement matrix/seed/resume (mixer 10a —
    `tests/test_measurement.py`), scoring/dial/selection/separation/FR (mixer 11 —
    `tests/test_score_measurement.py`, byte-identical re-score regression
    `tests/test_score_seam.py`), HITL scope/queue/card-chain/freeze/round-log
    (mixer 12a — `tests/test_hitl_round.py`, `tests/test_view_crop.py`), sealed
    diagnostic runner/scorer/identity/re-open (mixer 14a —
    `tests/test_sealed_confirmation.py`). 296 pass.
   Do not unit-test model behaviour. All pipeline scripts now take `--class/--experiment`
   via `scripts/pipeline.py`; any future change must keep the Phase 0 re-score byte-identical.
3. **Nothing is written inside any dataset folder.** Phase 0 outputs live in
   `reports/phase0/telehandler/`; mixer outputs go to `reports/confirmation/<class>/`.
4. **Human labels never appear in a prompt, a filename, a directory name, or a server log.**
   The label join happens locally, after the replies exist.
5. **Label source is `annotations.json` / the staged mapping, never a folder name.**
6. **Crop identity is (image path, positional box index)** — in the logs, `crop_id`.
7. **No claim without pasted output behind it.**
8. **Never pool or average across classes.** Telehandler only.
9. **Verdicts are `good` / `bad` / `uncertain`.** `uncertain` is a deferral, never counted
   wrong, split by cause. `unjudged` never scored.
10. **The bar is fixed and dated:** FA ≤ 1% decision line; touches ≤ 30% PASS, 30–50%
    MARGINAL, else FAIL. 2%/3% informational only. Do not move it.
11. **The sealed box is open and never opens again.** No re-tuning after opening. The
    reported headline is the working-set number, labelled *provisional*; ~274 crops
    detect gross overfitting only, they cannot certify 1% (plan §11.1). This is the
    **Phase 0 telehandler** box. The **mixer confirmation** sealed 82 are a SEPARATE
    box: they were OPENED ONCE in ticket 14b (2026-11-12) as an owner-authorized
    DIAGNOSTIC (conscious plan-§7 override — the 82 are expendable, the next card
    validates on fresh data); the verdict stays REFUSED, the sealed number is
    informational and never promotes, and `run_sealed_confirmation.py` refuses any
    re-open (FATAL, zero sends — tested live). **Both boxes are now spent**; any
    further evaluation needs FRESH data and a new owner decision (no round 3).
12. **Owner decisions 2026-11-08 (ticket 07):** temperature 0.1; discovery arm A only,
    seeding measurement; definition not amended. Recorded in run metadata.
13. **Never add `ssh.json` to git.** Check `git status --ignored` before every commit.
14. **Do not reuse the contrast heuristic.** Disproved: agreed with a human read on 8 of 18.
15. **GPUs 1,2 only; 0 and 5 are miraz's — never touch them.** Server is stopped;
    restart only if a future run needs it:
    `GPUS=1,2 PORT=9013 MAXLEN=4096 bash ~/auto-annotate/launch_vl_only.sh`.
    Mixer confirmation runs launch through `run_safety.py --manage-server`
    (MAXLEN=8192 default, plan §8) — never by hand.
    Stop procedure: QUICKSTART §5 (tmux C-c, kill-window, verify with nvidia-smi).
16. **Do not poll SSH.** Port 22 has a connection limiter (~7 then silent timeouts).
17. **httpx needs `trust_env=False`** on this Windows box. The runner already does this.
18. **Prompt hashes are over raw bytes**, never `read_text()`.
19. **`seen_class` is the model's claim, never ground truth** (ticket 08 owner addendum).
    The FA cluster is misidentification on non-target partial/blurry crops, not usability
    write-offs of real telehandlers. Ticket 10's false-accept category must read accordingly.
20. **One runner instance at a time** (ticket 09 incident), now enforced in code: run every
    stage through `python scripts/run_safety.py run --out-dir <out> [--manage-server] -- <cmd>`
    (mixer ticket 02). A second instance exits FATAL; the lock is an OS-held byte lock on
    `<repo>/.runner.lock`, released by the kernel on process death (no PID reclaim, no stale
    file to clear); `gpu_release.json` is the release proof, and `released` must be true.
    For an unmanaged check:
    `Get-CimInstance Win32_Process -Filter "Name like 'python%'"`.
21. **Mixer image policy is fixed: native bytes, `max_side=0`** (ticket 08, decided
    from real measurements — worst arm-C row 5857/8192 tokens). Every later mixer
    run applies it identically; any crop that would overflow the window halts
    FATAL, never a silent downscale or truncation. Orchestrator gates are now
    `01-design-screening`, `02-definition`, `03-server-go` (ticket 08),
    `03b-discovery-go`, `03c-discovery-decision` (ticket 09, committed),
    `04-round-1`, `05-round-2`, `06-sealed-go`, `07-verdict`; a declined
    server-go or discovery-go halts the run, an `amend` choice sets status
    `amend-required`, and `--frozen-setup` still asks the server gate.

---

## 4. The deliverable

`reports/phase0/telehandler/REPORT.md` — one page, plan §12 order, every number backed by
committed output (`scores.json`, `curve.csv`, `sealed_scores.json`, the console logs,
`preflight.json`, the ticket files). Headline: **MARGINAL, provisional** — arm B at t=0.9,
working FA 0/201, touches 47.27%; sealed sanity check FA 0/64, touches 43.80%, no
downgrade. The owner's review is done (2026-11-09): the addendum is appended to the
report itself (commit `58606b5`, the ticket-08 pattern). Nothing in Phase 0 may be
re-run or re-tuned; the sealed box stays closed.

---

## 5. What the human has decided / what remains

The report review is done (2026-11-09, addendum `58606b5`). Owner direction
2026-11-10: the decision gate (re-run telehandler only if grouping/process changes
alter output or speed it up) was evaluated — grouping simulation showed ~zero safe
savings on this data, speed alone doesn't justify re-running a sealed experiment —
so the next run is the **mixer confirmation**. Plan:
`docs/verification/CONFIRMATION-PLAN.md` — **APPROVED as drafted 2026-11-10,
FR ceiling ≤ 10%; global gate OPEN**. Execution breakdown:
`.scratch/confirmation-mixer/index.md` — 15 tickets, option B
(conductor first); heavy tickets split into lettered build/run chats
(owner-approved 2026-11-11: 10a/10b, 12a/12b/12c, 13a/13b; 14a/14b authorized
2026-11-12): orchestrator is ticket 03, later stages plug into it; the
agent acts as supervisor. **Tickets 01–14b are resolved.**
01 class-agnostic pipeline (`6bc44a3`), 02 runner safety (`175638a`),
03 orchestrator (`610ba08`), 04 integrity preflight (`64f54be`), 05 design
screening (`abb5cd2`), 06 definition approved + hash-locked (`aab987b`, arm A
`a7072c81…`), 07 staging + 75/25 split (`2b3d168`), 08 dry run + token
measurement (`20d63d2`, 2026-11-11), 09 discovery pass arm A (`adde854`,
2026-11-11: 246/246 sent exactly once, 0 invalid JSON, 9 false accepts all
one `seen_class` cluster, no confusable claimed, no rate reported), 10a
measurement build (`f856e1f`, 2026-11-11: runner + orchestrator plug-in
built with ZERO sends; arm A seeds verbatim, B/C exactly once per crop,
fail-closed everywhere; 185 tests; real-dir preflight proved 738 pairs =
246 seeded + 492 to send; launch decision = independent fallback), 10b
measurement live run (`d05e110`, 2026-11-11: complete matrix 738/738 =
246 arm-A seed verbatim + 492 sent, each pair exactly once; 0 invalid JSON,
0 duplicates, all_fit; GPUs 1,2 released + port 9013 refused; counts only —
no rates), 11 score/curves/arm selection (`bc5167b` + `462be5e`, 2026-11-11:
arm-c at dial 0.9, touches 13/246 = 5.28%, FA 1/161 = 0.62%, FR 0/85 = 0%;
**SEPARATION FAILED** — c0107 at conf 0.9 = the dial — carry-forward REFUSED,
no sealed opening until a HITL round fixes it), 12a HITL round tooling build
(`39e3171`, 2026-11-11: `hitl_round.py` + `view_crop.py`, runner/scorer seams,
orchestrator round stages + owner-skip freeze delegation; ZERO sends; 262
tests; baseline re-score byte-identical; real-dir prepare/preflight proven,
apply-card/run/verify refuse before the election; port 9013 refused), 12b
round-1 owner session (`47dfb65`, 2026-11-11: election at `04-round-1` answered
yes verbatim, 9 verbatim `label_directive`s from the contact-sheet review,
owner-approved agent-improved card; `apply-card` published immutable v01 — card
`944b8c47…`→`f7061f6a…`, all three prompt hashes changed, 19 example slots
unchanged, chain head v01 verified; ZERO sends, no new code, server stayed
stopped; 262 tests), 12c round-1 re-run + re-score (2026-11-12: 738/738 under
v01, no discovery seed; selection arm-c → arm-b at dial 0.9, touches 14/246 =
5.69%, FA 1/161 = 0.62%, FR 0/85 = 0%; **SEPARATION STILL FAILED** — c0107 at
conf 0.9 = the dial in arm-b, 0.95 in arm-c — carry-forward REFUSED again, no
sealed opening; GPU release VERIFIED, round.json byte-identical verify; two
incidents — PC-restart orphaned server stopped via the wrapper, NULL crash-tail
repaired data-only with 737 rows preserved + 1 pair re-sent; **owner elected
round 2** verbatim "Round 2 (target c0107)"), 13a round-2 owner session
(2026-11-12: election at `05-round-2` answered yes verbatim, 4 verbatim
`label_directive`s, owner-approved agent-improved card targeting c0107;
`apply-card --round 2` published immutable v02 — card `f7061f6a…`→`cb41fb7b…`,
all three prompt hashes changed, 19 example slots unchanged, chain head v02
verified; ZERO sends, no new code, server stayed stopped; 262 tests), 13b
round-2 re-run + re-score + freeze (`a1b2e3d`, 2026-11-12: 738/738 under v02,
no discovery seed, one invocation; selection arm-b → arm-a at dial 0.0,
touches 3/246 = 1.22%, FA 1/161 = 0.62%, FR 1/85 = 1.18% — all rate gates
PASS; **SEPARATION FAILS on c0127@0.85 vs dial 0.0 → carry-forward REFUSED
at the round cap**; c0107 cleared in arm-a, persists in arm-b/arm-c; terminal
freeze.json written, card frozen at v02, mutation refusal active; GPU release
VERIFIED; owner approved verbatim "Approve — commit 13b"; NO new code), 14a
sealed-opening BUILD (`981f49e`, 2026-11-12: `run_sealed_confirmation.py` on the
`run_matrix` seam — arm-a @ dial 0.0, identity re-derived from seed 20261110,
labels join locally hash-verified, downgrade rules verbatim, twins-allowed AND
strict, `box_opened.json` create-once + re-open FATAL; orchestrator `sealed-open`
wired; ZERO sends; 296 tests, Phase 0 re-score byte-identical; real-dir preflight
FATAL at the unanswered `06-sealed-go` gate), 14b sealed-opening RUN
(2026-11-12, NO new code: gate `06-sealed-go` recorded verbatim before any send
(answer sha256 `d4e634a9…`); 82/82 arm-a pairs exactly once, 0 invalid JSON, 0
downscaled, all_fit, `sealed.jsonl` 84081 bytes sha256 `5ed0f2b5…`;
`box_opened.json` written after 82/82; labels joined locally hash-verified;
diagnostic at dial 0.0 twins-allowed — sealed FA 1/57 = 1.75%, FR 1/25 = 4.00%,
flag 1/82, coverage 81/82, touches 2/82 = 2.44%, raw bar FAIL, 0 downgrade
triggers → final classification PASS (provisional, informational), strict FA
1/51 / FR 0/20 / touches 2/71; **verdict stays REFUSED**; live re-open FATAL
rc 1, zero sends, log bytes unchanged; GPU release VERIFIED on both paths).
**The owner authorized a ONE-TIME
DIAGNOSTIC sealed opening** (2026-11-12, conscious plan-§7 override): "the owner
authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, not a certification — they
have abundant unannotated data and will validate the next card on fresh data, so
the 82 are expendable. This consciously overrides plan §7 ('no sealed opening on
separation failure'). The verdict stays REFUSED; the sealed number is
informational. Score the refused CANDIDATE arm-a @ dial 0.0 (kept as evidence in
hitl/freeze.json); there is no carry_forward.json."
**Next chat starts ticket 15 — the LAST ticket** (report + owner review; fresh
chat): add the sealed diagnostic section to
`reports/confirmation/concrete_mixer_truck/REPORT.md` (verdict stays REFUSED, the
sealed number informational, the evidence boundary stated — one site, one
scene, no pooling, and what the 82-crop diagnostic cannot certify), record the
owner-review addendum verbatim, then refresh HANDOFF and commit `15:`. Nothing
is re-run or re-tuned: both sealed boxes are spent.
The
definition-approval human gate is DONE (ticket 06); the server go-ahead for
the first send is DONE (ticket 08, gate `03-server-go`, owner "yes" recorded
verbatim 2026-11-11); the discovery gates are DONE (ticket 09: `03b` yes,
`03c` **proceed**, both recorded verbatim 2026-11-11 — the arm-A discovery
records seed the measurement verbatim, no special instruction). The
measurement itself is DONE (ticket 10b ran under those recorded decisions —
no new gate was needed; the runner re-checked `03-server-go` + `03c`
proceed + the prompt hashes/policy by code, fail-closed, before the first
send). Remaining human gate: the **owner review (ticket 15)** — the sealed-go
recording and the one-time diagnostic opening are DONE (14b, gate
`06-sealed-go` answered verbatim 2026-11-12; the box is open and never
re-opens). The round-1 election
(12b), the round-1 re-run decision (12c: round 2 elected), the round-2 election +
confusions (13a, gate `05-round-2` answered yes), and the round-2 re-score +
freeze review (13b: "Approve — commit 13b") are DONE.
Grouping
(Experiment 01) is parked pending a densely-sampled export. The front-end
loader dataset is a separate experiment, out of scope.

---

## 6. Paste-ready prompt for the next chat

*(The previous prompt — start ticket 14b — is done: 14b ran and is resolved, the
sealed 82 are open and scored. This prompt starts the LAST ticket, 15.)*

> Continuing `G:\Project\Insite\Auto_annotate`. **Phase 0 telehandler is complete
> and reviewed** (verdict MARGINAL, provisional; its sealed box is open, never
> re-opens; server stopped, GPUs 1,2 released). The current experiment is the
> **mixer confirmation**: plan `docs/verification/CONFIRMATION-PLAN.md`
> **APPROVED as drafted 2026-11-10, FR ceiling ≤ 10%**; board
> `.scratch/confirmation-mixer/index.md`, option B (conductor first), agent =
> supervisor, owner decides at the human gates. **Tickets 01–14b are resolved —
> only 15 remains.**
> **The working outcome:** carry-forward is **REFUSED at the round cap** and the card is
> **frozen at v02** (`hitl/freeze.json`, reason round-cap; post-freeze mutation
> refusal active — any card edit is FATAL, no round 3 interface exists). The
> final measurement (13b, commit `a1b2e3d`): 738/738 pairs under v02, selection
> **arm-a at dial 0.0** — touches 3/246 = 1.22%, FA 1/161 = 0.62%, FR 1/85 =
> 1.18%, all rate gates PASS; **separation FAILS** — arm-a's one raw FA
> c0127@0.85 sits at/above the dial 0.0 (the dial collapsed to 0.0 because raw
> FA is already ≤1% at threshold 0 — fixed plan-§8 mechanics, reported as-is).
> c0107 (the round-2 target) is cleared in arm-a, persists in arm-b/arm-c. The
> owner approved the 13b re-score + freeze verbatim "Approve — commit 13b"
> (2026-11-12). **14a is resolved** (sealed-opening BUILD, `981f49e`, zero
> sends); **14b is resolved** (sealed-opening RUN, zero new code, 2026-11-12):
> the owner-authorized ONE-TIME DIAGNOSTIC opening happened under the ticket-02
> wrapper — gate `06-sealed-go` recorded verbatim first (answer sha256
> `d4e634a9…`), 82/82 arm-a pairs exactly once, 0 invalid JSON, 0 downscaled,
> all_fit, `sealed.jsonl` 84081 bytes sha256 `5ed0f2b5…`, `box_opened.json`
> written after 82/82, labels joined LOCALLY hash-verified. **The sealed 82 are
> now OPEN and never re-open** (live re-open test: FATAL rc 1, zero sends, log
> bytes unchanged); automatic GPU release VERIFIED on both paths, GPUs 1,2 at
> 4 MiB, port 9013 refused. Diagnostic at the frozen dial (twins-allowed):
> sealed **FA 1/57 = 1.75%**, FR 1/25 = 4.00%, flag 1/82, coverage 81/82,
> **touches 2/82 = 2.44%**; strict FA 1/51, FR 0/20, touches 2/71; the raw
> sealed bar at the dial reads FAIL (the FA point estimate is above 1%) while
> neither downgrade rule triggered, so the recorded final classification is
> PASS (provisional, informational). **The verdict stays REFUSED** — 82 crops
> detect gross overfitting only; they cannot certify 1%.
>
> **START ticket 15 — REPORT + OWNER REVIEW (the LAST ticket). Fresh chat. NO
> sends, NO new measurement, NO re-tuning, NO round 3 — both sealed boxes are
> spent.** Ticket file (read it first):
> `.scratch/confirmation-mixer/issues/15-report-review.md` (its
> `reports/confirmation/mixer/REPORT.md` path means the class directory,
> `reports/confirmation/concrete_mixer_truck/REPORT.md`). The draft on the
> refused working outcome is already committed there (12 sections, Phase 0 §12
> order) and the report stage is already wired into the orchestrator (`66deacb`,
> `build_report.py`, TDD) — this ticket finalizes the document, it does not
> rebuild the generator.
>
> **The report must CHANGE, not just grow.** Its current text says "the sealed
> box stays shut", the 82 were "never read or sent", and "ticket 14 did not
> run" (§1, §10) — 14b made those statements false. Rewrite them to the facts:
> the 82 were opened ONCE as an owner-authorized DIAGNOSTIC on 2026-11-12
> (conscious plan-§7 override; the verdict stays REFUSED, the number is
> informational and never promotes), and they can never re-open.
>
> Steps:
> 1. **Read** the 15 ticket file, HANDOFF §3 + §5, plan §11.1/§12, the 14b
>    ticket file (full evidence), and the four committed 14b artifacts under
>    `reports/confirmation/concrete_mixer_truck/`: `sealed.jsonl`,
>    `sealed_run.json`, `sealed_scores.json`, `box_opened.json`.
> 2. **Add the sealed-diagnostic section** with the numbers exactly as scored
>    (twins-allowed AND strict columns, Wilson 95%, the two downgrade rules and
>    their triggered=False result, the raw-bar-FA-FAIL vs final-classification-
>    PASS nuance stated plainly, no spin) plus `box_opened.json` identity
>    (opened_at, verbatim owner decision, answer-file sha256 `d4e634a9…`,
>    arm-a @ 0.0, card v02, 82 boxes / 47 images). State the evidence
>    boundary: 82 crops (57 bad / 25 good) detect gross overfitting only; one
>    site, one scene, no pooling.
> 3. **Update** §1 (verdict paragraph — still REFUSED, provisional), §7 (FR at
>    the dial: sealed 1/25 = 4.00% vs the ≤10% ceiling), §10 (what the
>    diagnostic cannot certify — written so nobody can read PASS as a
>    promotion), §11 (integrity: gate answered before the first send, one-shot
>    marker, live re-open refusal, GPU release on both paths), and §12 (at
>    least 5 numbers re-derived read-only from committed artifacts; paste the
>    checks).
> 4. **Verify the server is stopped** and GPUs 1,2 released: one final
>    `nvidia-smi` paste (GPUs 1,2 ~4 MiB, port 9013 refused; GPUs 0/5 are
>    miraz's — never touch). No server start is needed for this ticket.
> 5. **OWNER REVIEW (HUMAN GATE):** present the finished report and the
>    evidence boundary; the owner's approved wording is appended verbatim as
>    the review addendum (Phase 0 pattern: questions, pasted answers, hash).
>    Never invent approval — stop and ask.
> 6. **Commit `15:`** (report + ticket + board), refresh HANDOFF (resume point
>    → experiment closed; both sealed boxes spent, any further evaluation
>    needs fresh data and a new owner decision).
>
> Read, in this order: `HANDOFF.md` (§3 rules, §5), the 15 ticket file, the 14b
> ticket file, `reports/confirmation/concrete_mixer_truck/REPORT.md`, the board
> index (R1–R9), plan §7/§11.1/§12.
>
> Constraints: no sends, no re-tuning, never edit the frozen card v02, no round
> 3; nothing written inside any dataset folder; never add `ssh.json`,
> `.opencode/`, `.planning/`, or `docs/verification/AGENT-FREE-RUNBOOK.md`;
> quote real output for every claim; do not poll SSH; `httpx trust_env=False`;
> commits start `15:`.
>
> Note (separate decision, NOT part of 15): 12c recorded a pending
> owner-requested "crash recovery" BUILD ticket (orphaned-server detection +
> corrupt-tail truncation). It is new code, so per R9 it is its own fresh chat
> — drafted only on the owner's word.

---

## 7. Environment (verify before relying on it)

| Item | Value |
|---|---|
| Dataset location | `G:\Project\Insite\Auto_annotate\Datasets\` (moved 2026-11-10; resolve via `datasets_root` in `configs/classes.yaml`; `dataset_dir` values stay bare names for the split.json integrity checks) |
| Endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| Model name | `qwen3-vl-verification` — Qwen3-VL-30B-A3B-Instruct-AWQ, tp=2 on GPUs 1,2 |
| `max_model_len` / `max_tokens` | launcher default 4096 / 512; all Phase 0 runs used 4096. Mixer run uses `MAXLEN=8192` (plan §8; `run_safety.py` default). Verified 2026-11-10: works up to 131,072; 262,144 fails on KV memory — see `docs/verification/CONTEXT-WINDOW-FINDINGS.md` |
| Temperature used in all runs | 0.1 (owner decision; recorded per row and in run metadata) |
| Local Python | 3.14, Pillow 12.2.0, httpx, openai, pytest 9.0.3 |
| Server state | **Stopped** — released after ticket 10 (2026-11-08), restarted only for the 2026-11-10 window-ceiling test (text-only), the three ticket-02 GPU-release demos, the ticket-08 dry run (2026-11-11, 48 requests), the ticket-09 discovery run (2026-11-11, 246 requests), the ticket-10b measurement run (2026-11-11, 492 requests), the ticket-12c round-1 re-run (2026-11-12, 738 requests across three invocations after a PC-restart recovery), and the ticket-13b round-2 re-run (2026-11-12, 738 requests, ONE invocation, no incidents), stopped and verified after each; tickets 11, 12a, 12b and 13a sent NOTHING (12a/12b/13a re-confirmed port 9013 refused); 13b ended with GPU release VERIFIED (completion, GPUs 1,2 at 4 MiB, port 9013 refused); 14a sent NOTHING (build only — its real-dir preflight is read-only and FATAL'd at the unanswered `06-sealed-go` gate, zero writes); 14b opened the sealed 82 once (2026-11-12, 82 arm-a requests, one invocation) plus one refused re-open attempt that sent NOTHING, and auto-released the server on BOTH paths — `gpu_release.json` holds the failure-path record (`released=true`), final check GPUs 1,2 at 4 MiB and port 9013 refused, so **the server is stopped and ticket 15 needs no server**; GPU 0 and GPU 5 are miraz's (untouched; latest reading 4 MiB / 3308 MiB) |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min (Phase 0); mixer dry run steady-state 1.2–2.4 s/request at 8192 (first request 22.8 s warmup); discovery full pass 246 arm-A requests: avg 1.35 s, max 23.2 s warmup (run 5 min 52 s incl. 106 s server start); measurement full pass 492 arm-B/C requests (10b): avg 1.35 s, max 23.23 s warmup (sending 11 min 17 s + 105 s server start); latency tracks completion tokens, not pixels |
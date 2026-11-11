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
restructured, no acceptance criterion changed.
**Phase 0 is complete and reviewed.**
**Resume point:** mixer confirmation ticket **10a** (measurement build:
runner + orchestrator plug-in, ZERO sends — build chat, no server, no GPU).
Board `.scratch/confirmation-mixer/index.md`; ticket file
`.scratch/confirmation-mixer/issues/10a-measurement-build.md`. One ticket per
fresh chat (R9); 10a must also record the real-dir launch decision
(orchestrator vs independent fallback) for 10b.
**Repo:** git, branch `main`. Latest ticket commit `adde854` (mixer 09);
board marking and handoff in the same history. Phase 0 report `a642620`,
review addendum `58606b5`.
Working tree at handoff: clean apart from untracked `.opencode/` (do not add)
and scratch `reports/confirmation/mixer-dry09/` (dry exercise, disposable).

> The sealed box is OPEN (2026-11-08T16:58:04Z) and scored. It is never opened again:
> `stage_held_back.py` refuses to re-stage, `run_sealed.py` refuses to re-send a complete
> `sealed_run.json`. Nothing may be re-tuned. The inference server is STOPPED (GPUs
> released after ticket 10); restart only if a future run needs it.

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
01–09 resolved — 01 `6bc44a3`, 02 `175638a`, 03 `610ba08`,
04 `64f54be`, 05 `abb5cd2`, 06 `aab987b` (definition approved + hash-locked,
arm A `a7072c81…`), 07 `2b3d168`, 08 `20d63d2`, 09 `adde854` (2026-11-11);
frontier is ticket 10a (measurement build, no sends). After
10a: 10b → 11 → 12a/12b/12c → 13a/13b (conditional) → 14 → 15 —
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
folder; 10a may fold that into `record-decision`-style flows if it wants.
GPU release verified and pasted (GPUs 1,2 at 4 MiB; `gpu_release.json`
released=true). Committed `adde854` (runner, analysis, orchestrator plug-in,
tests, 246-row log, run metadata, false-accept details, ticket + board).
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
   `tests/test_discovery.py`). 160 pass.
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
    detect gross overfitting only, they cannot certify 1% (plan §11.1).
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
(owner-approved 2026-11-11: 10a/10b, 12a/12b/12c, 13a/13b): orchestrator is ticket 03, later stages plug into it; the
agent acts as supervisor. **Tickets 01–09 are resolved.**
01 class-agnostic pipeline (`6bc44a3`), 02 runner safety (`175638a`),
03 orchestrator (`610ba08`), 04 integrity preflight (`64f54be`), 05 design
screening (`abb5cd2`), 06 definition approved + hash-locked (`aab987b`, arm A
`a7072c81…`), 07 staging + 75/25 split (`2b3d168`), 08 dry run + token
measurement (`20d63d2`, 2026-11-11), 09 discovery pass arm A (`adde854`,
2026-11-11: 246/246 sent exactly once, 0 invalid JSON, 9 false accepts all
one `seen_class` cluster, no confusable claimed, no rate reported). **Next
chat starts ticket 10a** (measurement build, ZERO sends). The
definition-approval human gate is DONE (ticket 06); the server go-ahead for
the first send is DONE (ticket 08, gate `03-server-go`, owner "yes" recorded
verbatim 2026-11-11); the discovery gates are DONE (ticket 09: `03b` yes,
`03c` **proceed**, both recorded verbatim 2026-11-11 — the arm-A discovery
records seed the measurement verbatim, no special instruction). Remaining
human gates are inside the run: the measurement launch (ticket 10b, on the
path 10a records — build tickets wire the gates the plan requires),
round elections (tickets 12b–13b), and the owner review (ticket 15).
Grouping
(Experiment 01) is parked pending a densely-sampled export. The front-end
loader dataset is a separate experiment, out of scope.

---

## 6. Paste-ready prompt for the next chat

*(The previous prompt — resume ticket 09 — is void; ticket 09 is resolved and
committed `adde854`.)*

> Continuing `G:\Project\Insite\Auto_annotate`. **Phase 0 telehandler is complete
> and reviewed** (verdict MARGINAL, provisional; sealed box open, never re-opens;
> server stopped, GPUs 1,2 released). The current experiment is the **mixer
> confirmation**: plan `docs/verification/CONFIRMATION-PLAN.md` **APPROVED as
> drafted 2026-11-10, FR ceiling ≤ 10%**; board
> `.scratch/confirmation-mixer/index.md`, option B (conductor first), agent =
> supervisor, owner decides at the human gates. **Tickets 01–09 are resolved.**
> **Board shape (owner-approved split 2026-11-11, R9):** the heavy tickets are
> split build/run — 10a/10b (measurement), 12a/12b/12c (round 1), 13a/13b
> (round 2, conditional); 11, 14, 15 stay whole. Each lettered ticket
> = one fresh chat, one commit (`10a:` etc.). Build tickets never send; run
> tickets write no new code.
>
> **START ticket 10a — measurement build: runner + orchestrator plug-in,
> ZERO sends.** Ticket file (read it first):
> `.scratch/confirmation-mixer/issues/10a-measurement-build.md`. 10a builds
> the measurement runner that will send the complete crop×arm matrix (246
> working crops × arms A/B/C) in ticket 10b, reusing the discovery/dry-run
> machinery — no duplicated math. TDD at the deterministic seams:
> complete-matrix arithmetic (retries/failed/invalid counted, never skipped),
> arm-A seed hash-equality, resume/dedup. **Arm A is seeded VERBATIM from the
> discovery records** (owner decided proceed at gate `03c` 2026-11-11,
> instruction "none") — hash-equality proof, not a re-send. Definition
> approval + prompt hashes are checked BY CODE before the first send
> (ticket 06 gate) and recorded in run metadata; ticket-08 policy is binding
> (temperature 0.1, `max_side=0` native bytes, 8192 window fail-closed).
>
> **Two things 10a must decide and record (its own criteria):** (1) the
> REAL-DIR LAUNCH DECISION — whether 10b launches through the orchestrator or
> the independent fallback (`run_safety.py run --out-dir … --manage-server --
> python …`, the pattern ticket 09 used live). Gates 01/02 were settled in
> tickets 05/06 before the orchestrator existed, and `--frozen-setup` skips
> the round elections the mixer plan keeps, so the real out-dir
> `reports/confirmation/concrete_mixer_truck/` still has no orchestrator
> state. (2) The gate situation for the first measurement send: the FLOW
> currently runs stage `measurement` immediately after gate
> `03c-discovery-decision` with NO gate of its own, and the measurement
> StageSpec still points at `scripts/run_phase0.py` — wire the real stage and
> either add a server-go gate for 10b (the `03b-discovery-go` election
> pattern) or record why the fallback's own gate suffices. Mechanical note
> from 09: `record-decision`-style subcommands read but do not create their
> gate folder — `orch.ensure_gate` is the creating call; fold that into the
> measurement flow if it needs standalone gate sheets.
>
> **NO SENDS in 10a: the server stays stopped and no GPU is touched** — if
> 10a wants a server for anything, it has gone off the rails (nothing started,
> so no GPU-release proof is required). One commit on the owner's word,
> message starts `10a:`. Ticket 10b (next chat) inherits the live run.
>
> Read, in this order: `HANDOFF.md` (§3 rules, §5), the ticket-10a file, the
> confirmation plan, the board index (R1–R9). Keep the work inside this
> chat's context window (R9); if it balloons, stop and split on the board
> first.
>
> Constraints: never pool classes; labels join locally only after replies
> exist; the held-back side stays label-free and UNREAD until ticket 14 (R5);
> never add `ssh.json` or `.opencode/`; quote real output for every claim; the
> bar (FA ≤ 1%, touches ≤ 30% / 30–50%, FR ≤ 10%) is fixed; no reported rates
> anywhere — counts only until ticket 11 reports numbers; GPUs 1,2 only (0 and
> 5 are miraz's — never touch); launch only via `run_safety.py --manage-server`
> (MAXLEN=8192); automatic GPU release on every run exit with pasted nvidia-smi
> proof; do not poll SSH; one runner instance at a time; commit only on the
> owner's word, message starts `10a:`.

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
| Server state | **Stopped** — released after ticket 10 (2026-11-08), restarted only for the 2026-11-10 window-ceiling test (text-only), the three ticket-02 GPU-release demos, the ticket-08 dry run (2026-11-11, 48 requests), and the ticket-09 discovery run (2026-11-11, 246 requests), stopped and verified after each; port 9013 refused, GPUs 1,2 at 4 MiB; GPU 0 (314 MiB) and GPU 5 (3936 MiB) are miraz's (untouched) |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min (Phase 0); mixer dry run steady-state 1.2–2.4 s/request at 8192 (first request 22.8 s warmup); discovery full pass 246 arm-A requests: avg 1.35 s, max 23.2 s warmup (run 5 min 52 s incl. 106 s server start); latency tracks completion tokens, not pixels |
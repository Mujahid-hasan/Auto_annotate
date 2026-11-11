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
IN PROGRESS at a build checkpoint** (owner asked to stop and continue in the
next chat): discovery runner + analysis halt + orchestrator plug-in built,
160 tests pass, full `--dry` cycle complete in scratch `mixer-dry09`; code
UNCOMMITTED, live run NOT started; 2026-11-11, **owner approved the R9 split
of the heavy tickets** — 10 → 10a/10b, 12 → 12a/12b/12c, 13 → 13a/13b
(build/run separated; 09/11/14/15 stay whole); board + ticket files
restructured, no acceptance criterion changed.
**Phase 0 is complete and reviewed.**
**Resume point:** mixer confirmation ticket 09, MID-TICKET — resume at the
owner gate `03b-discovery-go` (discovery arm A only, temp 0.1), then the live
run, analysis, gate `03c-discovery-decision`, GPU release, `09:` commit on the
owner's word. Board `.scratch/confirmation-mixer/index.md`; the ticket file's
"Build checkpoint" section has the details and fallback commands. One ticket
per fresh chat (R9).
**Repo:** git, branch `main`. Latest ticket commit `20d63d2` (mixer 08; board
marking `9524627`); Phase 0 report `a642620`, review addendum `58606b5`.
Working tree at handoff: ticket-09 code UNCOMMITTED — modified
`scripts/orchestrator.py`, `scripts/discovery_analysis.py`,
`tests/test_orchestrator.py`; new `scripts/run_discovery.py`,
`tests/test_discovery.py`. These belong to the future `09:` commit (owner's
word required). Untracked `.opencode/` (do not add) and scratch
`reports/confirmation/mixer-dry09/` (dry exercise, disposable).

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
01–08 resolved — 01 `6bc44a3`, 02 `175638a`, 03 `610ba08`,
04 `64f54be`, 05 `abb5cd2`, 06 `aab987b` (definition approved + hash-locked,
arm A `a7072c81…`), 07 `2b3d168`, 08 `20d63d2` (2026-11-11); frontier is
ticket 09 (discovery pass, arm A — in progress at a build checkpoint). After
09: 10a/10b → 11 → 12a/12b/12c → 13a/13b (conditional) → 14 → 15 —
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
Ticket 09 checkpoint (2026-11-11, UNCOMMITTED, live run not started):
`scripts/run_discovery.py` sends the 246 working crops arm A only under the
ticket-02 lock — arm-A hash verified against `prompts.json` AND the approved
definition doc, ticket-08 policy enforced (`max_side=0`, native, 8192 window,
fail-closed overflow), staged bytes verified against the manifest, invalid
JSON quarantined + FATAL halt (never skipped), `discovery_run.json` carries
the gate-03b owner decision verbatim and no rates. Gate `03c-discovery-decision`
records proceed/amend into the run metadata (`record-decision` subcommand);
amend sets orchestrator status `amend-required` (ticket 06 re-opens).
`discovery_analysis.py` now halts FATAL on any unparseable reply; contact
sheets + `seen_class` clusters unchanged. Orchestrator stages `discovery` /
`discovery-analysis` wired; full `--dry` cycle ran to completion (23/23) in
scratch `reports/confirmation/mixer-dry09/` — the real out-dir
`reports/confirmation/concrete_mixer_truck/` has NO orchestrator state yet.
160 tests pass (12 new discovery + 3 new orchestrator). Next chat: owner gate
03b → live run → analysis → gate 03c → pasted GPU release → `09:` commit.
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
   `tests/test_discovery.py`, uncommitted). 160 pass.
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
    `03b-discovery-go`, `03c-discovery-decision` (ticket 09, uncommitted),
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
agent acts as supervisor. **Tickets 01–08 are resolved.**
01 class-agnostic pipeline (`6bc44a3`), 02 runner safety (`175638a`),
03 orchestrator (`610ba08`), 04 integrity preflight (`64f54be`), 05 design
screening (`abb5cd2`), 06 definition approved + hash-locked (`aab987b`, arm A
`a7072c81…`), 07 staging + 75/25 split (`2b3d168`), 08 dry run + token
measurement (`20d63d2`, 2026-11-11). **Ticket 09 (discovery pass, arm A —
error analysis only) is IN PROGRESS at a build checkpoint** (2026-11-11):
runner + analysis + orchestrator plug-in built, 160 tests green, `--dry`
cycle complete; the live run has NOT started and the code is uncommitted.
**Next chat resumes ticket 09 at the owner gate `03b-discovery-go`.** The
definition-approval human gate is DONE (ticket 06); the server go-ahead for
the first send is DONE (ticket 08, gate `03-server-go`, owner "yes" recorded
verbatim 2026-11-11; the same exchange fixed the count-free examples
wording). Remaining human gates are inside the run: the discovery go-ahead
and amend-or-proceed decision (ticket 09, gates `03b` / `03c`), round
elections (tickets 12b–13b), and the owner review (ticket 15). Grouping
(Experiment 01) is parked pending a densely-sampled export. The front-end
loader dataset is a separate experiment, out of scope.

---

## 6. Paste-ready prompt for the next chat

*(The previous prompt — start ticket 09 — is void; ticket 09 is already in
progress at a build checkpoint.)*

> Continuing `G:\Project\Insite\Auto_annotate`. **Phase 0 telehandler is complete
> and reviewed** (verdict MARGINAL, provisional; sealed box open, never re-opens;
> server stopped, GPUs 1,2 released). The current experiment is the **mixer
> confirmation**: plan `docs/verification/CONFIRMATION-PLAN.md` **APPROVED as
> drafted 2026-11-10, FR ceiling ≤ 10%**; board
> `.scratch/confirmation-mixer/index.md`, option B (conductor first), agent =
> supervisor, owner decides at the human gates. **Tickets 01–08 are resolved.**
> **Board shape (owner-approved split 2026-11-11, R9):** after 09 the heavy
> tickets are split build/run — 10a/10b (measurement), 12a/12b/12c (round 1),
> 13a/13b (round 2, conditional); 11, 14, 15 stay whole. Each lettered ticket
> = one fresh chat, one commit (`10a:` etc.). Build tickets never send; run
> tickets write no new code.
>
> **RESUME ticket 09 (discovery pass, arm A — error analysis only) mid-ticket,
> at the build checkpoint of 2026-11-11** (the owner stopped the previous chat
> here). Already built, UNCOMMITTED, tests green (160 passed), full `--dry`
> cycle proven in scratch `reports/confirmation/mixer-dry09/`:
> `scripts/run_discovery.py` (new), `scripts/discovery_analysis.py` (fail-closed
> invalid-JSON halt), `scripts/orchestrator.py` (stages `discovery` /
> `discovery-analysis`, gates `03b-discovery-go` / `03c-discovery-decision`,
> amend → `amend-required`), `tests/test_discovery.py` (new),
> `tests/test_orchestrator.py`. The live run has NOT started; the real out-dir
> `reports/confirmation/concrete_mixer_truck/` has no orchestrator state and
> only gate `03-server-go` (answered yes). Read the ticket file's "Build
> checkpoint" section first (`.scratch/confirmation-mixer/issues/09-discovery.md`).
>
> **Remaining steps, in order:** (1) verify `python -m pytest tests/ -q` is
> green and `git status` matches the file list above; (2) present gate
> `03b-discovery-go` to the owner — discovery arm A only (locked prompt
> `a7072c81…`), temperature 0.1, native bytes `max_side=0`, 246 working crops
> each exactly once, 8192 window fail-closed, GPUs 1,2 — and record the answer
> before any send (any setting change needs the owner's explicit word);
> (3) run the live pass under the ticket-02 wrapper:
> `python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/run_discovery.py discovery --class concrete_mixer_truck`
> (first invocation pauses at gate 03b and creates the sheet; after the yes is
> recorded, re-run to send; resume skips completed pairs); (4) analysis:
> `python scripts/discovery_analysis.py --class concrete_mixer_truck` — paste
> the contact-sheet/`seen_class` cluster counts (model's claim, never ground
> truth); zero invalid JSON tolerated — any parse failure halts and is
> reported; (5) gate `03c-discovery-decision`: owner chooses proceed (arm-A
> records seed measurement verbatim) or amend (ticket 06 re-opens, re-approves,
> re-hashes); record via
> `python scripts/run_discovery.py record-decision --class concrete_mixer_truck`;
> (6) paste the AUTOMATIC GPU RELEASE proof (server stopped, nvidia-smi GPUs
> 1,2 idle) — the ticket cannot resolve without it; (7) resolve the ticket and
> commit ONLY on the owner's word, message starts `09:` (one commit; check
> `git status --ignored` first). Discovery produces NO reported rate — only
> ticket 11 reports numbers.
>
> Note: the orchestrator's real-dir production launch is still open — gates
> 01/02 were settled in tickets 05/06 before the orchestrator existed, and
> `--frozen-setup` skips the round elections, which the mixer plan keeps.
> Ticket 09 resolves through the independent fallback above (its bar allows
> this); decide the full orchestrated launch with ticket 10a.
>
> Read, in this order: `HANDOFF.md` (§3 rules, §5), the ticket-09 file
> (checkpoint section), the confirmation plan, the board index (R1–R9). Keep
> the work inside this chat's context window (R9); if it balloons, stop and
> split on the board first.
>
> Constraints: never pool classes; labels join locally only after replies
> exist; the held-back side stays label-free and UNREAD until ticket 14 (R5);
> never add `ssh.json` or `.opencode/`; quote real output for every claim; the
> bar (FA ≤ 1%, touches ≤ 30% / 30–50%, FR ≤ 10%) is fixed; GPUs 1,2 only (0 and
> 5 are miraz's — never touch); launch only via `run_safety.py --manage-server`
> (MAXLEN=8192); automatic GPU release on every run exit with pasted nvidia-smi
> proof; do not poll SSH; one runner instance at a time; commit only on the
> owner's word, message starts `09:`.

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
| Server state | **Stopped** — released after ticket 10 (2026-11-08), restarted only for the 2026-11-10 window-ceiling test (text-only), the three ticket-02 GPU-release demos, and the ticket-08 dry run (2026-11-11, 48 requests), stopped and verified after each; port 9013 refused, GPUs 1,2 at 4 MiB; GPU 0 (314 MiB) and GPU 5 (3936 MiB) are miraz's (untouched) |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min (Phase 0); mixer dry run steady-state 1.2–2.4 s/request at 8192 (first request 22.8 s warmup); latency tracks completion tokens, not pixels |
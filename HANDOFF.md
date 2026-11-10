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
90 tests).
**Phase 0 is complete and reviewed.**
**Resume point:** mixer confirmation ticket 03 (one-command orchestrator,
conductor first), board `.scratch/confirmation-mixer/index.md`. One ticket per
fresh chat (R9).
**Repo:** git, branch `main`. Latest ticket commit `175638a` (mixer 02); Phase 0
report `a642620`, review addendum `58606b5`. Working tree clean at handoff time
except untracked `.opencode/` (do not add).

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

Mixer confirmation (board `.scratch/confirmation-mixer/index.md`): ticket 01
resolved `6bc44a3`, ticket 02 resolved `175638a` (2026-11-10); frontier is
ticket 03 (orchestrator). The Phase 0 table above is history — nothing in it may
be re-run or re-tuned. Ticket 02 in one line: `scripts/run_safety.py` holds one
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

1. **One ticket per run.** Commit each ticket separately with its number in the message.
2. **TDD at deterministic seams:** exclusion arithmetic (Phase 0 ticket 03), scoring math
   (Phase 0 ticket 08 — `tests/test_scoring.py`), and class parameterization (mixer ticket 01 —
   `tests/test_pipeline_params.py`, includes the byte-identical Phase 0 regression), and
   runner safety (mixer ticket 02 — `tests/test_run_safety.py`). 90 pass.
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
`.scratch/confirmation-mixer/index.md` — 15 strict tickets, option B
(conductor first): orchestrator is ticket 03, later stages plug into it; the
agent acts as supervisor. **Ticket 01 is resolved (2026-11-10, `6bc44a3`):
pipeline is class-agnostic, Phase 0 re-score byte-identical. Ticket 02 is
resolved (`175638a`): runner safety — OS-held lock, resume, automatic GPU
release. Next:
ticket 03 (one-command orchestrator), in a fresh chat.** Remaining
human gates are inside the run: definition approval (ticket 06) and server
go-ahead before the first send (ticket 08). Grouping (Experiment 01) is parked
pending a densely-sampled export. The front-end loader dataset is a separate
experiment, out of scope.

---

## 6. Paste-ready prompt for the next chat

> Continuing `G:\Project\Insite\Auto_annotate`. **Phase 0 telehandler is complete
> and reviewed** (verdict MARGINAL, provisional; sealed box open, never re-opens;
> server stopped, GPUs 1,2 released). The next experiment is the **mixer
> confirmation**: plan `docs/verification/CONFIRMATION-PLAN.md`
> **APPROVED as drafted 2026-11-10, FR ceiling ≤ 10%** — and the 15-ticket
> strict board `.scratch/confirmation-mixer/index.md`, **option B
> (conductor first)**: orchestrator = ticket 03, stages plug in as they land,
> agent = supervisor, owner decides at the human gates.
>
> **GLOBAL GATE OPEN. Ticket 01 is resolved (`6bc44a3`: class-agnostic pipeline,
> byte-identical Phase 0 re-score). Ticket 02 is resolved (`175638a`: runner
> safety — machine-wide OS lock, resume, automatic GPU release; 28 new tests,
> 90 total). Start ticket 03 (one-command orchestrator, conductor first) in this
> chat — one ticket per fresh chat (R9).** Build the orchestrator so it runs
> **agent-free**: every stage goes through `scripts/run_safety.py run
> --out-dir <out> [--manage-server] -- <stage>`, gates pause to disk
> (`reports/confirmation/<class>/gates/NN-name/` with `contact_sheet.jpg`,
> `answers.txt`, `gate.json`), and `--resume` ingests the owner's plain-language
> answers; supervised chat mode records into the same files. Remaining human
> gates stay inside the run: definition approval (ticket 06) and server go-ahead
> before the first send (ticket 08). Do not re-send anything from Phase 0.
> Every run ticket (08–14) resolves only with its pasted GPU-release proof.
>
> **Ticket 03's bar is disk-file proof, not sends:** a `--dry` gate pause/resume
> cycle driven purely from files on disk (write `answers.txt` by hand, run
> `--resume`, paste the output), missing stages failing with the ticket number
> named, and no stage logic reimplemented — it invokes the committed scripts.
> The coherent end-to-end run is the mixer run itself, so no dataset crops are
> sent in this ticket.
>
> Read, in this order: `HANDOFF.md` (§3 rules, §5), the confirmation plan,
> `.scratch/confirmation-mixer/index.md` (rules R1–R9), then ticket 03's file.
> Keep the ticket short enough to fit this chat's context window (R9); if it
> balloons, stop and split it on the board first.
>
> Constraints: never pool classes; labels join locally only; never add
> `ssh.json`; quote real output for every claim; the bar (FA ≤ 1%, touches
> ≤ 30% / 30–50%) is fixed; GPUs 1,2 only (0 and 5 are miraz's — never touch);
> automatic GPU release on every run exit, with pasted nvidia-smi proof; do not
> poll SSH; one runner instance at a time; commit only on the owner's word.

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
| Server state | **Stopped** — released after ticket 10 (2026-11-08), restarted only for the 2026-11-10 window-ceiling test (text-only) and for the three ticket-02 GPU-release demos, stopped and verified after each; port 9013 refused, GPUs 1,2 at 4 MiB; GPU 0 (314 MiB) and GPU 5 (3936 MiB) are miraz's (untouched) |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min; latency tracks completion tokens, not pixels |
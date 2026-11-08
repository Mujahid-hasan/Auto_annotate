# HANDOFF — Phase 0 telehandler

**Written:** 2026-11-08, after ticket 08 resolved and committed.
**Resume point:** ticket 09 (Open the sealed box, once). Tickets 01–08 all resolved.
**Repo:** git, branch `main`. Latest ticket commit `a0c8a2b`. Working tree clean at handoff time.

> Ticket 09 needs the human present: the sealed box opens once, at the fixed dial, on
> arm B only. Do not start it unattended.

---

## 1. Read these first, in this order

| Order | File | Why |
|---|---|---|
| 1 | `docs/verification/PHASE-0-PLAN.md` | **authoritative.** §11 bar, §11.1 sealed-box rules |
| 2 | `.scratch/phase0-telehandler/index.md` | ticket board, dependency graph, status vocabulary |
| 3 | `.scratch/phase0-telehandler/issues/09-open-the-sealed-box.md` | the next ticket; fixed dial recorded in its header |
| 4 | `reports/phase0/telehandler/scores.json` | all working-set rates, the curve recommendation, `carry_forward_dial` |
| 5 | `.scratch/phase0-telehandler/issues/08-score-and-curve.md` | how the dial was derived, console output |
| 6 | `reports/phase0/telehandler/split.json` | the 75/25 image split; the sealed side's manifest |
| 7 | `reports/phase0/telehandler/mapping_working.json` | label-join pattern (LOCAL ONLY) — the held-back mapping is built the same way |
| 8 | `docs/verification/telehandler-decision-bar.md` | the dated bar; downgrade rules live in plan §11.1 |
| 9 | `scripts/score_phase0.py`, `scripts/scoring.py` | the scoring math (tested); reuse for the sealed side |

`CONTEXT.md` has the dataset schema. `FINDINGS.md` and `DESIGN.md` are historical; the plan wins.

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
| 08 Score and curve | resolved | `a0c8a2b` |
| 09 Open the sealed box, once | ready-for-agent — **next, needs human present** | — |
| 10 Report | blocked by 09 | — |

Ticket 08 in one paragraph: scored all 1646 measurement records per arm in twins-allowed
and strict columns (strict drops 7 crops from example images → 816). Every rate carries
numerator/denominator/Wilson 95%; `uncertain` split by cause (arm A: 90/90 unusable crop,
arm B never defers); trivial baselines included; full dial sweep in `curve.csv` (36 rows).
The mechanical rule — minimum touches among thresholds with FA ≤ 1% — lands on **t=0.9 in
all four cells**. Arm B: FA 0/201 (Wilson ceiling 1.88%), touches 389/823 = 47.3% →
**MARGINAL, provisional**. Arm A: touches 68.5% → FAIL. All 15 arm-B false accepts are
`telehandler` self-reports on partial/blurry crops at conf ≤ 0.85 (12 at exactly 0.85) —
the same cluster discovery found; the dial defers every one, so no definition amend.
Twins-vs-strict gap is negligible (47.27% vs 47.43% touches). Scoring math is TDD'd:
`scripts/scoring.py` + 24 tests in `tests/test_scoring.py` (43 total pass).

**The fixed dial for ticket 09:** arm B, twins-allowed, confidence threshold **0.9**,
recorded in `scores.json → carry_forward_dial` and in the ticket 09 header. Apply it
unchanged; no re-tuning after the box opens.

**Gitignored run artifacts:** `.gitignore` excludes `reports/**/raw*.jsonl`,
`reports/**/inspect/`, `reports/**/staged/`, `reports/**/examples/`. They exist on this
machine's disk; do not force-add them. `scores.json`, `curve.csv`, `review_queue.csv`,
`false_accepts_by_category.csv` ARE committed. If `raw.jsonl` is ever missing (fresh
clone), rerun `python scripts/run_phase0.py measurement --seed-discovery` (~20 min).

---

## 3. Rules that must survive a context reset

1. **One ticket per run.** Commit each ticket separately with its number in the message.
2. **TDD only at two seams:** exclusion arithmetic (03, done) and scoring math (08, done —
   `tests/test_scoring.py`). Do not unit-test model behaviour. Reuse `scripts/scoring.py`
   for the sealed side; extend tests only if new math is added.
3. **Nothing is written inside either dataset folder.** Outputs go to `reports/phase0/telehandler/`.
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
11. **The sealed 274 open ONCE, at t=0.9, on arm B only.** Downgrade rules (plan §11.1):
    sealed FA > 2× working AND > 2% → downgrade one level; sealed flag rate > working
    + 10 points → downgrade one level. Working FA at the dial is 0, so any sealed FA
    above 2% triggers the first rule; working flag rate is 389/823 = 47.3%.
12. **Owner decisions 2026-11-08 (ticket 07):** temperature 0.1; discovery arm A only,
    seeding measurement; definition not amended. Recorded in run metadata.
13. **Never add `ssh.json` to git.** Check `git status --ignored` before every commit.
14. **Do not reuse the contrast heuristic.** Disproved: agreed with a human read on 8 of 18.
15. **GPUs 1,2 only.** Server launch:
    `GPUS=1,2 PORT=9013 MAXLEN=4096 bash ~/auto-annotate/launch_vl_only.sh`.
16. **Do not poll SSH.** Port 22 has a connection limiter (~7 then silent timeouts).
17. **httpx needs `trust_env=False`** on this Windows box. The runner already does this.
18. **Prompt hashes are over raw bytes**, never `read_text()`.

---

## 4. What ticket 09 has to produce

From the ticket file and plan §11.1, with the human present:

- Reveal the held-back quarter for the first time: stage its crops label-free, send
  **arm B only** at the unchanged prompt (hash `adfbc102…` in `measurement_run.json`),
  temperature 0.1. ~274 requests ≈ 6 min serial.
- Apply **exactly t=0.9** from `carry_forward_dial`. Join labels locally afterwards.
- Report working vs held-back with numerator/denominator/Wilson on both sides.
- Apply the bar mechanically; apply the downgrade rules if triggered; record the box
  as opened with a timestamp. Never open it again.
- The reported headline stays the working-set number, labelled *provisional*;
  ~274 crops cannot certify 1% — they detect gross overfitting only.

Ticket 09 needs the server (arm B sends) but no GPU changes; re-check `/v1/models` first.

---

## 5. Still waiting on the human

Ticket 09 itself: the human must be present when the sealed box opens. Everything else
is settled (bar 01, definition 04, server go-ahead, owner decisions 07, dial 08).

---

## 6. Paste-ready prompt for the next chat

> Continuing `G:\Project\Insite\Auto_annotate`, Phase 0 telehandler. Ticket 08 resolved
> (commit `a0c8a2b`); ticket 09 (Open the sealed box, once) is ready-for-agent.
> **The human is present for this run** — confirm before opening the box.
>
> Read, in this order: `HANDOFF.md`, `docs/verification/PHASE-0-PLAN.md` (§11–§11.1),
> `.scratch/phase0-telehandler/index.md`, then the ticket 09 file.
>
> Do ticket 09 only: open the sealed 274 once, arm B only, at the fixed dial t=0.9
> from `scores.json → carry_forward_dial` — unchanged. Stage label-free, send, join
> labels locally, compare working vs sealed with intervals on both sides, apply the
> bar and the downgrade rules mechanically, timestamp the opening. Commit with the
> ticket number, then refresh `HANDOFF.md` and commit the handoff.
>
> Constraints: one ticket per run; never pool classes; labels join locally only; crop
> identity is crop_id/(image, box index); never add `ssh.json`; quote real output for
> every claim; the bar (FA ≤ 1%, touches ≤ 30% / 30–50%) is fixed; no re-tuning after
> the box opens; GPUs 1,2 only; do not poll SSH.

---

## 7. Environment (verify before relying on it)

| Item | Value |
|---|---|
| Endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| Model name | `qwen3-vl-verification` — Qwen3-VL-30B-A3B-Instruct-AWQ, tp=2 on GPUs 1,2 |
| `max_model_len` / `max_tokens` | 4096 / 512 |
| Temperature used in all runs | 0.1 (owner decision; recorded per row and in run metadata) |
| Local Python | 3.14, Pillow 12.2.0, httpx, openai, pytest 9.0.3 |
| Server state | Up during ticket 07 (2026-11-08); re-check `/v1/models` before ticket 09 |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min; latency tracks completion tokens, not pixels |
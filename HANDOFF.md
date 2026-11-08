# HANDOFF — Phase 0 telehandler

**Written:** 2026-11-08, after ticket 07 resolved and committed.
**Resume point:** ticket 08 (Score and curve). Tickets 01–07 all resolved.
**Repo:** git, branch `main`. Latest ticket commit `0d6c341`. Working tree clean at handoff time.

> This file replaces the post-ticket-04 handoff, which is void. Its "waiting on the human"
> list (bar approval, server go-ahead) is fully settled: the bar is recorded in
> `docs/verification/telehandler-decision-bar.md` (ticket 01) and the server ran tickets 02/06/07.

---

## 1. Read these first, in this order

| Order | File | Why |
|---|---|---|
| 1 | `docs/verification/PHASE-0-PLAN.md` | **authoritative.** Pre-registered rules; §9 scoring, §10 dial, §11 bar |
| 2 | `.scratch/phase0-telehandler/index.md` | ticket board, dependency graph, status vocabulary |
| 3 | `.scratch/phase0-telehandler/issues/08-score-and-curve.md` | the next ticket |
| 4 | `reports/phase0/telehandler/raw.jsonl` | **the measurement log — LOCAL ONLY, gitignored.** 1646 rows, one per (crop, arm) |
| 5 | `reports/phase0/telehandler/measurement_run.json` | run metadata: temperature, prompt hashes, decision bar verbatim, counters |
| 6 | `reports/phase0/telehandler/mapping_working.json` | crop_id → image/box/status. **LOCAL ONLY, never sent to the server** |
| 7 | `reports/phase0/telehandler/mapping_examples.json` | which images supplied arm-B examples (needed for the strict column) |
| 8 | `docs/verification/telehandler-decision-bar.md` | the dated bar the dial recommendation must be checked against |
| 9 | `scripts/run_phase0.py`, `scripts/discovery_analysis.py` | how the logs were produced; resumable runner |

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
| 08 Score and curve | ready-for-agent — **next** | — |
| 09 Open the sealed box, once | blocked by 08 | — |
| 10 Report | blocked by 09 | — |

Ticket 07 in one paragraph: discovery ran arm A on all 823 working crops (0 retries,
0 failures). It found **3 false accepts** (c0469, c0513, c0537), one cluster — the model
claims `telehandler` itself on partial/blurry crops at conf 0.85. No rejection category was
missing, so the definition was **not amended**; the decision is recorded in the ticket 07
file. Measurement then seeded arm A verbatim from discovery (not re-sent) and sent arm B:
`raw.jsonl` = 1646 rows, 823 per arm, 0 retries, 0 failures, 0 invalid JSON. Temperature 0.1
and the dated decision bar are recorded in both run metadata files. Contact sheet:
`reports/phase0/telehandler/inspect/discovery-fa/sheet-01.jpg` (local, gitignored).

**Gitignored run artifacts:** `.gitignore` excludes `reports/**/raw*.jsonl`,
`reports/**/inspect/`, `reports/**/staged/`, `reports/**/examples/`. They exist on this
machine disk; do not force-add them. If `raw.jsonl` is ever missing (fresh clone), rerun
`python scripts/run_phase0.py measurement --seed-discovery` — discovery.jsonl IS committed,
so arm A re-seeds and only arm B is re-sent (~20 min). `discovery.jsonl` is committed.

---

## 3. Rules that must survive a context reset

1. **One ticket per run.** Commit each ticket separately with its number in the message.
2. **TDD only at two seams:** exclusion arithmetic (ticket 03, done) and **scoring math
   (ticket 08 — this is the next one)**. Do not unit-test model behaviour.
3. **Nothing is written inside either dataset folder.** Outputs go to `reports/phase0/telehandler/`.
4. **Human labels never appear in a prompt, a filename, a directory name, or a server log.**
   The label join for scoring happens locally, after the replies exist.
5. **Label source is `annotations.json` / the staged mapping, never a folder name.**
6. **Crop identity is (image path, positional box index)** — in the logs, `crop_id`.
7. **No claim without pasted output behind it.**
8. **Never pool or average across classes.** Telehandler only.
9. **Verdicts are `good` / `bad` / `uncertain`.** `uncertain` is a deferral, never counted
   wrong, split by cause (unusable crop vs class ambiguity). `unjudged` never scored.
10. **The bar is fixed and dated:** false accept ≤ 1% is the decision line; touches ≤ 30%
    PASS, 30–50% MARGINAL, else FAIL. 2%/3% false accept informational only. Record:
    `docs/verification/telehandler-decision-bar.md`, 2026-11-08. Do not move it.
11. **Split 75/25 by image; the sealed 274 opens once, at the fixed dial, on arm B only.**
    Nothing in ticket 08 may read or send the held-back side.
12. **Owner decisions 2026-11-08 (ticket 07):** temperature **0.1** (plan §7 says 0.0; owner
    chose consistency with tickets 02/06); discovery = **arm A only**, seeding measurement
    when no cluster forces an amend. Both are recorded in the run metadata.
13. **Never add `ssh.json` to git.** Check `git status --ignored` before every commit.
14. **Do not reuse the contrast heuristic.** Disproved: agreed with a human read on 8 of 18.
15. **GPUs 1,2 only.** 0 and 5 belong to another user. Server launch:
    `GPUS=1,2 PORT=9013 MAXLEN=4096 bash ~/auto-annotate/launch_vl_only.sh`.
16. **Do not poll SSH.** Port 22 has a connection limiter (~7 then silent timeouts).
17. **httpx needs `trust_env=False`** on this Windows box — a bare `::1` in NO_PROXY crashes
    it otherwise. The runner already does this.
18. **Prompt hashes are over raw bytes**, never `read_text()` (newline translation breaks them).

---

## 4. What ticket 08 has to produce

From the ticket file and plan §9–§10, per arm, in **two columns** (twins allowed / no shared
images — strict drops every working image that supplied an arm-B example, per
`mapping_examples.json`):

- False accept, false reject, flag rate, coverage, touches — each with numerator,
  denominator and a Wilson 95% interval. `touches` = flag rate + wrong auto-accepts ÷ all crops.
- `uncertain` split by cause; trivial baselines (always good / bad / uncertain) as rows.
- Full confidence-threshold sweep → `curve.csv`; the dial recommendation derived
  **mechanically** from the curve against the dated bar, not chosen by eye.
- Outputs per plan §8: `scores.json`, `curve.csv`, `review_queue.csv`,
  `false_accepts_by_category.csv`, contact sheets in `inspect/` (every measurement false
  accept plus a sample of `uncertain`).
- Inputs: `raw.jsonl` (replies), `mapping_working.json` (labels, local), decision bar.
  The 3 discovery false accepts are inside the arm-A measurement rows; they are dial
  material (conf 0.85), not a definition problem.

Ticket 08 needs **no server and no GPU** — it scores existing replies. Safe in a fresh chat.

---

## 5. Still waiting on the human

Nothing. Bar approved (01), definition approved (04), server go-ahead given and used
(02/06/07), ticket 07 owner decisions recorded. Ticket 09 will need the human present when
the sealed box opens — once, after the dial is fixed.

---

## 6. Paste-ready prompt for the next chat

> Continuing `G:\Project\Insite\Auto_annotate`, Phase 0 telehandler. Ticket 07 resolved
> (commit `0d6c341`); ticket 08 (Score and curve) is ready-for-agent and unclaimed.
>
> Read, in this order: `HANDOFF.md`, `docs/verification/PHASE-0-PLAN.md`,
> `.scratch/phase0-telehandler/index.md`, then the ticket 08 file.
>
> Do ticket 08 only: score `reports/phase0/telehandler/raw.jsonl` (local, gitignored — read
> from disk, never force-add) per arm, twins-allowed and strict columns, every rate with
> numerator/denominator/Wilson 95%, uncertain split by cause, trivial baselines, full dial
> sweep with a mechanical recommendation against the dated bar. TDD at the scoring-math
> seam. No server, no GPU, no held-back reads, no dataset writes. Commit with the ticket
> number, then refresh `HANDOFF.md` and commit the handoff.
>
> Constraints: one ticket per run; never pool classes; labels join locally only; crop
> identity is crop_id/(image, box index); never add `ssh.json`; quote real output for every
> claim; the bar (FA ≤ 1%, touches ≤ 30% / 30–50%) is fixed — do not move it.

---

## 7. Environment (verify before relying on it)

| Item | Value |
|---|---|
| Endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| Model name | `qwen3-vl-verification` — Qwen3-VL-30B-A3B-Instruct-AWQ, tp=2 on GPUs 1,2 |
| `max_model_len` / `max_tokens` | 4096 / 512 |
| Temperature used in all runs | 0.1 (owner decision; recorded per row and in run metadata) |
| Local Python | 3.14, Pillow 12.2.0, httpx, openai, pytest 9.0.3 |
| Server state | Up and serving throughout ticket 07 (2026-11-08); re-check `/v1/models` before relying on it |
| Measured speed | ~1.25 s/crop serial, ~48 crops/min; latency tracks completion tokens, not pixels |
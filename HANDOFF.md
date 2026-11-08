# HANDOFF — Phase 0 telehandler

**Written:** 2026-11-08, after ticket 04 was approved and committed.
**Resume point:** ticket 05. Tickets 03 and 04 are resolved.
**Repo:** git, branch `main`. Latest commit `e2ce7bc`. Working tree clean at handoff time.

> This file replaces the 2026-11-07 handoff, which is void. That version said the project was
> not a git repo, that no code had been run, and that `DESIGN.md` was the plan. All three are
> now false. Do not follow it.

---

## 1. Read these first, in this order

| Order | File | Why |
|---|---|---|
| 1 | `docs/verification/PHASE-0-PLAN.md` | **authoritative.** The pre-registered rules. Supersedes `DESIGN.md` |
| 2 | `.scratch/phase0-telehandler/index.md` | ticket board, dependency graph, status vocabulary |
| 3 | `.scratch/phase0-telehandler/issues/05-staged-set-and-split.md` | the next ticket |
| 4 | `docs/verification/telehandler-definition.md` | approved class definition — do not edit without asking |
| 5 | `reports/phase0/telehandler/preflight.json` | the eligible pool, measured |
| 6 | `scripts/preflight.py`, `tests/test_preflight.py` | the exclusion arithmetic and its 17 tests |
| 7 | `docs/verification/telehandler-design-set.json` | the 35 spent crops — must stay excluded |

`CONTEXT.md` has the dataset schema. `docs/verification/FINDINGS.md` and `DESIGN.md` are
historical; where they disagree with `PHASE-0-PLAN.md`, the plan wins.

---

## 2. State at handoff

| Ticket | Status | Commit |
|---|---|---|
| 01 Fix the decision bar | ready-for-agent — needs a **human** decision | — |
| 02 One crop, end to end | ready-for-agent — waits for **server go-ahead** | — |
| 03 Integrity preflight | resolved | `de49f85` |
| 04 Telehandler definition, checked against 35 crops | resolved, approved 2026-11-08 | `e2ce7bc` |
| 05 Staged set, split, label-free manifests | ready-for-agent — **next** | — |
| 06–10 | blocked in sequence | — |

Measured pool: 1,160 boxes → 63 excluded (18 collision, 10 unjudged, 35 design set) →
**1,097 eligible (832 good / 265 bad)**. `preflight.py` reports 0 unclaimed crop files.

---

## 3. Rules that must survive a context reset

These are not preferences. Each one exists because something already went wrong.

1. **One ticket per run.** Commit each ticket separately with its number in the message.
   Never batch tickets.
2. **TDD only at two seams:** exclusion arithmetic (ticket 03) and scoring math (ticket 08).
   Do not unit-test model behaviour.
3. **Nothing is written inside either dataset folder.** Outputs go to `reports/phase0/telehandler/`.
4. **Human labels never appear in a prompt, a filename, a directory name, or a server log.**
   Crops leave as bare tile numbers; the tile → crop mapping stays local.
5. **Label source is `annotations.json`, never a folder name.** The same crop filename exists
   under `good/` and `unjudged/` as two different images.
6. **Crop identity is (image path, positional box index).** Never the `key` suffix — `#N` is
   `#0` for all 1,160 boxes.
7. **No claim without pasted output behind it.** No expected numbers.
8. **Never pool or average across classes.** Telehandler only in this phase.
9. **Verdicts are `good` / `bad` / `uncertain`.** `uncertain` is a deferral, split by cause.
   `unjudged` is a human state, not a verdict, and is never scored.
10. **The bar is fixed before results:** false accept ≤ 1%, touches ≤ 30% = pass,
    30–50% = marginal, worse = fail. **Not yet approved by the human.**
11. **Split 75/25 by image**, sealed side opened once, after the dial is fixed.
12. **No GPU work, no server action, no image upload** until the bar is fixed and the
    definition is approved. The definition is approved; the bar is not.
13. **Never add `ssh.json` to git.** Check `git status --ignored` before every commit.
14. **Do not reuse the contrast heuristic.** It was measured and disproved: it agreed with a
    human read on only 18 of 30 crops. It is kept only as the thing that produced its own
    disproof.
15. **GPUs 1,2 only.** 0 and 5 belong to another user. Launch with
    `GPUS=1,2 PORT=9013 MAXLEN=4096 bash ~/auto-annotate/launch_vl_only.sh`.
16. **Do not poll SSH.** Port 22 has a connection limiter (~7 then silent timeouts).

---

## 4. What ticket 05 has to produce

From `.scratch/phase0-telehandler/issues/05-staged-set-and-split.md`:

- Split by image — every crop of one image lands on the same side.
- Images whose basenames collide stay together on one side.
- No label in any staged identifier, filename or directory name.
- Print working and held-back sizes; they must match expectation.
- Render both prompts (arm A = definition only, arm B = definition + 10 examples) and record
  their hashes.
- The held-back set produces no readable manifest yet — only its size is known.

Also carried over from ticket 04: `configs/classes.yaml` has no `telehandler` entry and still
uses `flag` where the plan says `uncertain`. Wiring the approved definition into the runner is
ticket 05's job, not 04's.

Ticket 05 needs **no server and no GPU**. It is safe to do in a fresh chat.

---

## 5. Still waiting on the human

| Item | Blocks |
|---|---|
| Approve the bar (false accept ≤ 1%, touches ≤ 30% / 30–50%) | 01, and the verdict of the whole phase |
| Server go-ahead for vLLM on GPUs 1,2 | 02, 06, 07 |
| Nothing else — the definition is approved | — |

---

## 6. Paste-ready prompt for the next chat

> Continuing `G:\Project\Insite\Auto_annotate`, Phase 0 telehandler. Tickets 03 and 04 are
> resolved (commits `de49f85`, `e2ce7bc`); ticket 05 is next.
>
> Read, in this order: `HANDOFF.md`, `docs/verification/PHASE-0-PLAN.md`,
> `.scratch/phase0-telehandler/index.md`, then the ticket 05 file.
>
> Do ticket 05 only: split the 1,097 eligible boxes 75/25 by image, opaque label-free
> identifiers, both prompts rendered and hashed, held-back side gets a size and nothing else.
> No server, no GPU, no dataset writes, no labels in any identifier. Commit with the ticket
> number.
>
> Constraints: one ticket per run; never pool classes; `annotations.json` is the only label
> source; crop identity is (image path, box index); never add `ssh.json`; quote real output
> for every claim.

---

## 7. Environment (verify before relying on it)

| Item | Value |
|---|---|
| Endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| Model name | `qwen3-vl-verification` — Qwen3-VL-30B-A3B-Instruct-AWQ |
| `max_model_len` | 4096 |
| Local Python | 3.14, pytest 9.0.3, Pillow 12.2.0, PyYAML |
| Server venv | `~/auto-annotate/venv`, Python 3.12 |

**Server state was not checked at handoff time.** Both servers were stopped as of 2026-11-07.
Check `:9013/health` before claiming anything about it.

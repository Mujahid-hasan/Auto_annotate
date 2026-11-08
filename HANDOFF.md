# HANDOFF — Crop Verification with Qwen3-VL

**Written:** 2026-11-07 (session 2)
**Resume point:** design is written down and awaiting review. **No verification run has
been executed for the new design, and no training has been started.**

> ## ⚠️ The old instruction is superseded
>
> The previous version of this file said: "the server is up, run the full 419-crop
> `verify_crops.py` now." **Do not do that.** That instruction is void because:
>
> 1. Both servers are **stopped** (`:9013` and `:9412` refuse connections).
> 2. `scripts/verify_crops.py` has three known defects for the next run: a mixer-specific
>    prompt baked into the code, no `unjudged` handling, and a forced 1024-px re-encode.
> 3. 32 of the 418 crops were already used to develop the prompt, so a naive full run
>    mixes tuning data into the score.
> 4. The user explicitly deferred the run and any training.

---

## 1. Read these first, in this order

| Order | File | Why |
|---|---|---|
| 1 | `docs/verification/FINDINGS.md` | every number here was measured; do not re-derive |
| 2 | `docs/verification/DESIGN.md` | proposed pipeline, prompt v2, metric definitions, open decisions |
| 3 | `docs/verification/RUNBOOK.md` | start/stop/upload/cleanup commands + SSH rules |
| 4 | `configs/classes.yaml` | the per-class spec and the exact prompt template |
| 5 | `docs/verification/contaminated-crops.txt` | the 32 crops that must not be scored |

`CONTEXT.md` holds the dataset schema (updated: telehandler + `unjudged`).
`FINAL_STATUS.md` holds server history; the current state is its last section.

---

## 2. What the job actually is

The user's real workflow:

1. Humans annotate a few frames per class → training / validation / test data for a
   **custom detector** (not vLLM).
2. The custom detector auto-annotates the rest of each day's frames, emitting crops and
   a class claim per box.
3. **Qwen3-VL audits the claim** on each crop → `good` / `bad` / `flag`.
4. A human looks only at the `flag` queue.
5. `good` / `bad` flow into the dataset without a human looking.

So the model is an **auditor of detector claims**, not a general classifier. The error
that matters is a **false accept**: a non-mixer called `good`, which then teaches the
detector the wrong thing. A false reject only loses one crop.

**Metric priority:** false-accept rate first, then `good` precision, coverage, flag rate,
and confident-wrong count. Raw accuracy is a headline, not a decision input — "always
say good" already scores 74% on telehandler and 33% on mixer.

---

## 3. Decisions already agreed (do not quietly reverse these)

| # | Decision |
|---|---|
| D1 | Default prompt asks only "does this crop clearly show a `<class>`?" — no detector claim, no detector confidence. A second "claim" mode exists only for a one-time comparison |
| D2 | Three-way verdict `good` / `bad` / `flag`, plus `lean` when flagged |
| D3 | **Never bulk-resize.** Send original bytes. Resize a single crop only if it would overrun the context, and record it |
| D4 | `unjudged` is a real label state: verdicts are produced, **not scored** |
| D5 | Per-class definition file (`configs/classes.yaml`), prompt generated from it. Mixer only for now; other classes are added as entries, not code edits |
| D6 | Upload happens in a **separate step the user triggers**; it prints the file list, size and exact `scp` line, then waits |
| D7 | Only crops are uploaded. `annotations.json`, `labels/`, `images/`, and the key never leave the local machine |
| D8 | The server-side job has no labels and no key file |
| D9 | Report both all-419 and the 386-crop clean subset (already-used crops excluded) |
| D10 | The server dataset copy (749 MB, contains labels) should be deleted — **not yet done**, needs confirmation |
| D11 | No group split for a single frozen-prompt run. Revisit only when tuning or few-shot starts |
| D12 | `ask.py` / `ask.bat` deferred until tuning + verification are finished |

---

## 4. Next steps, in order

Nobody has run these yet. Do not report any of them as working before running it.

1. **Review the docs.** The user said they will read and edit `FINDINGS.md`,
   `DESIGN.md`, `RUNBOOK.md` and `configs/classes.yaml`. Wait for that before writing
   code; the class definitions and thresholds are theirs to set.
2. **Start the VL server** (one SSH connection):
   `bash ~/auto-annotate/launch_vl_only.sh`, then check `:9013/health`.
3. **Measure, do not estimate.** Send the p50 crop and the largest crop through
   `verify_crops.py`-style code and record `usage.prompt_tokens` for each. FINDINGS §3
   gives the estimate (measured p50 area 61,766 px² ≈ 79 tokens, worst crop 2.29 MP
   ≈ 2,920 tokens at `max_model_len` 4096; the prompt text itself is ~610 tokens) —
   replace
   it with the measured value.
4. **Write the four scripts** described in DESIGN §4: `stage.py`, `send_staged.ps1`,
   `staged_verify.py`, `score.py`.
5. **Dry run on ~20 uncontaminated crops** end to end (stage → upload → verify → score)
   before any full run.
6. **Only then** decide on the full run and the telehandler run.

---

## 5. Environment facts (unchanged, still true)

| Item | Value |
|---|---|
| Endpoint | `http://192.168.55.23:9013/v1` (Windows) / `http://127.0.0.1:9013/v1` (server) |
| Model name | `qwen3-vl-verification` — Qwen3-VL-30B-A3B-Instruct-AWQ |
| `max_model_len` | 4096 |
| Coder endpoint | `http://192.168.55.23:9412/v1`, model `qwen2.5-coder` (not needed for this task) |
| Local Python | 3.14, `openai` 2.47.0, Pillow present |
| Server venv | `~/auto-annotate/venv`, Python 3.12, `openai` + `Pillow` |
| Project root | `G:\Project\Insite\Auto_annotate` — **not a git repo**, nothing to commit or diff |

### GPU ownership (measured 2026-11-07, both models stopped)

| GPU | Owner | Rule |
|---|---|---|
| 0 | `miraz`, 356 MiB | **never touch** |
| 1–4 | free (4 MiB) | ours when a model runs |
| 5 | `miraz`, 7,224 MiB | **never touch** |

---

## 6. Guardrails

- **Never** switch back to `--lenient`. Its clause "if it's a vehicle but wrong class,
  mark as good" is exactly wrong here: nearly every human-`bad` crop is a *different
  construction vehicle*. It scored 1/6 on human-`bad` crops and produced 0.85-confidence
  false positives.
- **Do not poll SSH.** Port 22 has a per-connection limiter: about 7 connections succeed,
  then everything silently times out until the port sits idle for minutes. One attempt,
  then wait. HTTP ports are unaffected.
- **Never** `pkill -f 'vllm serve'` inline over SSH — the remote wrapper's own command
  line matches and it kills your session. Kill by port or by tmux window.
- Long server jobs go under `tmux` / `nohup`.
- Never upload labels, `annotations.json`, `labels/`, `images/`, or the key file.
- Do not claim a script works without running it. This project already documented
  `verify_crops.py` as ready while it raised `SyntaxError`.
- `ssh.json` in the project root may hold credentials. Do not print or publish it.

---

## 7. Files

| Path | What it is |
|---|---|
| `docs/verification/FINDINGS.md` | measured facts: datasets, crop sizes, contamination, server state |
| `docs/verification/DESIGN.md` | proposed pipeline, prompt v2, metrics, open decisions |
| `docs/verification/RUNBOOK.md` | commands: start/stop, upload, cleanup |
| `docs/verification/contaminated-crops.txt` | 32-crop exclusion list (probe20 + promptcmp12) |
| `configs/classes.yaml` | per-class spec + prompt template (mixer only) |
| `scripts/verify_crops.py` | historical baseline — **do not extend it**; has the 1024-px cap and the mixer-only prompt |
| `scripts/test_one_crop.py` | single-crop test (`--auto`, `--strict`) |
| `scripts/probe_batch.py` | small accuracy probe; also the source of the 6+6 prompt-comparison crop set |
| `verifications_test.json` | the saved 20-crop run (17 good / 3 bad, 95.00%) |
| `FINAL_STATUS.md` | server setup, SSH limiter analysis, current machine state |
| `CONTEXT.md` | dataset schema for both classes |
| `EXPERIMENT.md` | original success criteria and review-queue plan |

Datasets:

| Directory | Boxes | Labels |
|---|---|---|
| `concrete_mixer_truck_all_all_20261103_172908/` | 419 | good 140 / bad 279 |
| `telehandler_all_all_20261107_122637/` | 1160 | good 855 / bad 295 / unjudged 10 |

---

## 8. Context for the next agent (paste-ready)

> Continuing in `G:\Project\Insite\Auto_annotate`. Read `docs/verification/FINDINGS.md`,
> `DESIGN.md`, `RUNBOOK.md` and `configs/classes.yaml` first — they are current and
> replace the old HANDOFF instruction.
>
> The 419-crop run from the previous handoff is **cancelled**: both vLLM servers are
> stopped, `verify_crops.py` cannot handle a second class or `unjudged`, it force-resizes
> crops to 1024 px, and 32 of the 418 crops were already used to develop the prompt.
>
> Current task: the user reviews the design docs, then we implement `stage.py`,
> `send_staged.ps1`, `staged_verify.py`, `score.py`, measure real prompt tokens, and do a
> 20-crop dry run. No training. No upload until the user triggers it.
>
> Constraints: never `--lenient`; never bulk-resize; labels never reach the server or the
> prompt; do not poll SSH (port-22 limiter); GPUs 0 and 5 belong to `miraz`; quote real
> output, never an expected number.

---

## 9. Suggested skills

- `verification-before-completion` — required before claiming any run works. Quote console
  output.
- `systematic-debugging` — if agreement is poor or one vehicle type dominates the errors.
- `writing-plans` — when turning DESIGN.md into implementable tickets.
- `task-observer` — this is a task-oriented session; append to
  `G:\Software\IDE\OpenCode\opencode-config\skills\task-observer\observations\log.md`
  (check the highest existing observation number first).

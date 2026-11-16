# Agent-Free Confirmation Runbook

How a human runs a crop-verification confirmation from start to finish with **no AI
agent** — just Python, a text editor, an image viewer, and the vLLM server. The
orchestrator does the mechanical work and pauses at human gates; you make the
judgment calls. The shell shows live stage output and tells you what to do next.

> **Status of this draft.** This documents the flow that works TODAY: the
> orchestrator pauses at a gate, you write answers in a text file, then `resume`.
> The shell already streams live progress and prints the next step. The one thing
> it does not yet do is collect your answers *inline* in the shell (you edit
> `answers.txt` in a separate window). An interactive PowerShell stepper that
> prompts inline so you never leave the shell is **ticket 16**, a follow-up build.
> The judgment and rules below are identical either way.

---

## 0. What you need

- This repo, Python 3.14 (Pillow, httpx, openai, pytest installed).
- The vLLM server on **GPUs 1,2** (port 9013). The safety wrapper starts and stops
  it; you never start it by hand. **GPUs 0 and 5 are miraz's — never touch them.**
- A class configured in `configs/classes.yaml` plus its dataset folder under
  `Datasets/`.
- A text editor (Notepad is fine) and an image viewer for the contact sheets.

## 1. The mental model (read once)

- **Working set (~75%) = practice.** You tune the definition/card on it. Once you
  have seen its answers and tuned to them, it is "burned" as test material.
- **Sealed set (~25%) = the real test.** Unseen, opened **once** at the end, and
  only if the working set passes. Never tune to it.
- **You are the designer.** The model is frozen; improvement lives in the card
  (definition + examples), never in the weights. No fine-tuning.
- **General lessons transfer; specific test answers must not.** Knowing "pump
  trucks fool the model" is an advantage you carry into every future run. Knowing
  the specific answer to a test photo, then grading a card on that same photo, is
  what invalidates a test. For a clean future experiment, use **fresh** unannotated
  data as the test.

## 2. Set up a class

A class is one entry in `configs/classes.yaml`: `dataset_dir`, `display_name`,
`must_have` / `accept` / `reject` / `confusable`, and a `checklist`. To add a class:
add an entry and put its dataset under `Datasets/`. The orchestrator refuses a
`--dataset` that does not match the config, so every stage reads the same folder.

## 3. The run loop

```powershell
python scripts/orchestrator.py run --class <name> --dataset <dir>
```

It runs mechanical stages and **pauses at each human gate**. When paused it prints:

```
PAUSED at gate <id>: <what it needs>
  Fill in: reports/confirmation/<class>/gates/<id>/answers.txt
  Then:    python scripts/orchestrator.py resume --class <name>
```

Open that folder. There is a `contact_sheet.jpg` (the pictures) and `answers.txt`
(the questions). Look at the pictures, write your answers in `answers.txt` (plain
words after each `Answer:` line), save, then run `resume`. Repeat until
`Orchestrator complete`.

```powershell
python scripts/orchestrator.py status --class <name>   # where am I?
python scripts/orchestrator.py run --class <name> --dataset <dir> --dry   # simulate, no sends
```

`--frozen-setup` skips the design/definition/round gates for a transfer run whose
definition, examples and dial are already approved (the server gate still applies).

## 4. The gates, in order — and the judgment each needs

| Gate | What you do |
|---|---|
| `01-design-screening` | Look at the screened crops. Confirm the pool is complete; list any crop to add/drop (or "none"). |
| `02-definition` | Approve the definition (must-have / accept / reject / confusable) or describe the change. The most important judgment — see §5. |
| `03-server-go` | Authorize starting the server + dry run. `yes`/`no`. |
| `03b-discovery-go` | Authorize the discovery pass (arm A, temp 0.1, native bytes). `yes`/`no`. |
| `03c-discovery-decision` | Look at the false-accept contact sheet. `proceed` (seed measurement) or `amend` (re-open the definition). |
| `04-round-1` | Run improvement round 1? `yes`/`no`. If yes, label the confusion crops (§6). |
| `05-round-2` | Run the final round 2? `yes`/`no`. If yes, label confusions. Cap is 2 rounds. |
| `06-sealed-go` | Authorize opening the sealed box ONCE — only if the working set passed and a config carries forward. |
| `07-verdict` | Record your read of the verdict in plain words. |

Elections: Q1 must start with `yes` or `no`. Choices: Q1 must start with `proceed`
or `amend`. Everything you write is recorded verbatim. No gate is ever
auto-approved; nothing advances until you answer.

## 5. How to write a good definition (the core judgment)

- **must_have**: the ONE defining feature (mixer = a rotating mixing drum on a
  truck chassis).
- **accept**: the variations that still count (partial view, occluded, rear
  opening, small/blurry but recognizable).
- **reject**: the look-alikes that must NOT count (pump truck = boom arm +
  pipeline, no drum; dump truck; flatbed; tanker; etc.). Be specific.
- **confusable**: the classes the model mixes up.
- Write reject clauses from **real crops you have seen**, not guesses. A weakness
  you found (e.g. pump-vs-mixer at high confidence) is exactly what a sharp reject
  clause fixes.

## 6. How to label a confusion contact sheet

The sheet shows numbered crops the model got wrong or is unsure about. For each
number:

- Decide: **good** (it IS the target), **bad** (it is NOT), or **uncertain** (can't
  tell from this crop).
- Write **why**: *"2 is bad — it's a pump truck: boom arm and pipeline, no rotating
  drum."*
- Your reasons become the card's reject/accept wording (recorded verbatim). Name
  the specific visual cue.

This is the human labeling the model cannot do for itself. Take your time; it is
what makes the experiment work.

## 7. When it halts (fail-closed)

Nothing advances on an error. Read the `FATAL` line — it names the problem and the
ticket that owns it. Fix it, then `resume` (it retries the step). Common halts:

- A gate needs a contact sheet that does not exist yet → run the stage that
  produces it first.
- Window overflow / invalid JSON → the runner quarantines and halts; inspect,
  never ignore.
- Mode mismatch → you changed `--dry` / `--frozen-setup` mid-run; the orchestrator
  refuses to change mode mid-run.

## 8. Crash recovery (the one manual edge case)

If the PC restarts mid-run, the local wrapper dies but the remote vLLM server may
be **orphaned** (port 9013 still open), and the log may have a corrupt partial
tail. BEFORE resuming:

1. Stop the orphaned server and verify GPUs 1,2 released
   (`run_safety.ServerControl.stop_and_verify`).
2. Inspect the log tail. If a partial/NULL row exists: back up the original outside
   the repo, drop the corrupt segment preserving every valid row byte-for-byte,
   then re-send the one missing pair.

A build ticket is pending to make this restart-proof automatically.

## 9. GPU + server rules (never break)

- **GPUs 1,2 only.** 0 and 5 are miraz's.
- Every run goes through the safety wrapper (one instance, OS lock):
  `python scripts/run_safety.py run --out-dir <out> [--manage-server] -- <cmd>`.
  It auto-stops the server and proves GPU release on completion, failure, and
  Ctrl-C.
- Verify release: `nvidia-smi` shows GPUs 1,2 at idle (~4 MiB); port 9013 refused.
- **Do not poll SSH** (port-22 connection limiter). httpx needs `trust_env=False`
  (the runner already sets this).

## 10. Rules that never change

- One class per run; never pool or average across classes.
- Human labels never appear in a prompt, filename, directory name, or server log.
  Labels join locally AFTER replies exist.
- The bar is fixed: FA ≤ 1%; touches ≤ 30% PASS, 30–50% MARGINAL, else FAIL;
  FR ≤ 10%.
- Verdicts are `good` / `bad` / `uncertain`. `uncertain` is a deferral, never a
  third class.
- `seen_class` is the model's claim, never ground truth.
- Prompt hashes are over raw bytes. The sealed box opens once, never again.

## 11. Monitoring (PowerShell)

```powershell
python scripts/orchestrator.py status --class <name>          # progress
Get-Content reports/confirmation/<class>/<log>.jsonl -Wait -Tail 20   # tail a log
nvidia-smi                                                     # GPU state
Get-CimInstance Win32_Process -Filter "Name like 'python%'"    # running runners
```

## 12. Handoff note

The working set is burned as test material (you have seen its answers). For a clean
future experiment, use **fresh** unannotated data as the test; your general lessons
carry over and help. If you open the sealed box, it is spent — do not re-grade a
new card on it expecting an unbiased number.
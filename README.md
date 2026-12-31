# Auto-Annotation — VLM crop verification

Can a self-hosted vision-language model (Qwen3-VL-30B-A3B-Instruct-AWQ on 2 GPUs) label
object-detection crops well enough to take human annotation out of the pipeline? This repo is
that experiment: class definitions, prompts, run records and scoring, for `telehandler`
(Phase 0) and `concrete_mixer_truck` (confirmation).

## Start here

1. `docs/handoffs/2026-12-31-full-image-annotation-handoff.md` — **current handoff (2026-12-31):**
   the whole full-image annotation process in simple terms, why the experiments fell short,
   the golden rules, and the ordered next steps (P0–P6). Start here.
2. `.planning/.continue-here.md` — the live thread, the next action, machine-readable.
3. `docs/handoffs/HANDOFF-ANNOTATION.md` — the full handoff for the earlier whole-frame annotation thread.
3. `CONTEXT.md` — the vocabulary (proposal, claim, candidate, adjudication, detection vs
   naming, feature question, rescue, box expansion).
4. `docs/adr/` and `docs/superpowers/specs/` — why the pipeline is shaped this way.
5. `docs/REMOTE_SERVERS.md` — SSH access, rate-limit rules, and what code lives on the
   two on-prem machines (HSS and megabeast). Passwords are not stored in git.

## Two threads, two handoffs

| thread | handoff | state |
|---|---|---|
| whole-frame annotation (telehandler) | `docs/handoffs/HANDOFF-ANNOTATION.md` | 680-frame scale run **resumed 2026-11-17, 132/680 rows, GPU up** |
| mixer confirmation (ticket 15) | `docs/handoffs/HANDOFF.md` | separate, still open |

Historical status and session notes are in `docs/archive/`. Internship-report writing lives in
`G:\Material\Intership` — `reports/latest/` holds the verified chapters.

## Machine rules that bite

- **GPUs 0 and 5 belong to `miraz` — never touch them.** 1–4 are ours. Use
  `scripts/launch_gpu.ps1` and `scripts/release_gpu.ps1`; the box is `192.168.55.23`.
- `configs/**/prompts/*.txt` and `reports/**/hitl/**` are hash-locked over raw bytes
  (`.gitattributes` disables newline conversion) — do not rewrite them.
- Labels never leave the local machine. Frames may go to our own on-prem box.

## Not in git (by design)

`Datasets/` (the labelled source data), raw run output (`reports/**/raw*.jsonl`), staged crop
bytes, `reports/**/inspect/`, gates, orchestrator state, HITL contact sheets, `.scratch/`.
Regenerate crops with `scripts/stage.py`; the manifests and scores are tracked.

## Tests

```bash
python -m pytest tests/ -q
```

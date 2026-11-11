# 08 — Dry run + token measurement, three arms

**What to build:** real token measurements for arms A/B/C on the largest and
median mixer crops before any full run, with the downscale policy fixed for
mixer's big crops (max side up to ~2,500 px) — and the GPUs returned afterwards,
automatically.

**Blocked by:** 02, 03, 07

**Status:** in-progress — all criteria met, evidence pasted; awaiting owner's commit word

- [x] OWNER SERVER GO-AHEAD recorded before launch (HUMAN GATE). Launch per
      QUICKSTART §2: `GPUS=1,2 PORT=9013 MAXLEN=8192 bash ~/auto-annotate/launch_vl_only.sh`.
      GPUs 0 and 5 never touched.
- [x] Sample = largest ~2% of staged working crops + a ~2% median sample
      (arithmetic pasted), sent through all three arms; real `usage.prompt_tokens`
      recorded per request.
- [x] Downscale policy decided from the measurements, written down, and applied
      identically to all later runs; any downscaled crop flagged per row.
- [x] FAIL-CLOSED: any arm over the window → FATAL stop and report; never silently
      truncate.
- [x] Example counts for B (~2.5% of pool) and C (~5%) rendered and token-measured;
      the C-arm decision rule (≥5 touch-points at FA ≤1%) restated in the ticket
      log so ticket 11 applies it verbatim.
- [x] AUTOMATIC GPU RELEASE (ticket 02 wrapper): server stopped, nvidia-smi shows
      GPUs 1,2 at idle baseline; output pasted. Ticket cannot resolve without it.
- [x] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `08:`.

## Ticket log

### 2026-11-11 — build, gate, launch

**Implementation.** `scripts/dry_run.py` rewritten for three arms (prepare /
measure, gate check, fail-closed window). TDD at deterministic seams only:
`tests/test_dry_run.py` (sample math, selection, example composition, window
boundary, encode policy, prepare drift/idempotence, gate pause/decline, resume,
overflow FATAL, mixed-policy refusal). Full suite: **145 passed** (one transient
`test_stage_split` flake on first run; green in isolation and on three
consecutive full-suite re-runs).

**Orchestrator plug-in (ticket 03 state machine).** New gate `03-server-go`
(ticket 08, election); gates renumbered 04-round-1 / 05-round-2 / 06-sealed-go /
07-verdict. New stage `dry-run-prepare` (`scripts/dry_run.py --prepare-only`,
produces `dry_run_prep.json`, no server) and `dry-run` (same script,
`--manage-server`, produces `dry_run_summary.json`), both wired=True. FLOW:
staging-split → dry-run-prepare → gate 03-server-go → dry-run. A declined
go-ahead halts the run (status `declined`, resume refuses EXIT_CONFIG);
`--frozen-setup` still asks the server gate. No math duplicated: the stage
invokes this ticket's committed script under the ticket-02 wrapper.

**--dry proof** (scratch out-dir `.scratch/confirmation-mixer/dry08`, full
20-step cycle, no sends):

```
DRY: stage staging-split simulated (ticket 07; no sends)
DRY: stage dry-run-prepare simulated (ticket 08; no sends)
PAUSED at gate 03-server-go (ticket 08): answers.txt is unchanged ...
Gate 03-server-go: answers ingested verbatim.
DRY: stage dry-run simulated (ticket 08; no sends)
...
Election recorded at 04-round-1: no round; skipping 05-round-2, round-1, round-2.
...
Orchestrator complete: all steps are done or recorded as skipped.
status=complete step=20/20
  dry-run-prepare      simulated
  03-server-go         answered
  dry-run              simulated
```

**Prepare (local only, no server).** `python scripts/dry_run.py --class
concrete_mixer_truck --prepare-only` → rc=0:

```
Prepared concrete_mixer_truck: sample 16 crops (round(386 x 2.0%) = 8 largest + 8 median, deduplicated), B 10 / C 19 examples
```

Sample arithmetic (base = eligible pool 386, plan §2): round(386 × 2.0%) = 8
largest + 8 median = 16 crops, no overlap. Largest working crop 1963×885 px
(ticket estimated ~2,500; actual max side 1963), working median max side 362 px.
Sample crop ids: c0135 c0282 c0316 c0100 c0097 c0317 c0123 c0140 (largest),
c0313 c0047 c0205 c0199 c0076 c0078 c0134 c0307 (median).
Examples: B = round(386 × 2.5%) = 10 (5 good + 5 bad), C = round(386 × 5%) = 19
(5 good + 14 bad), from the 20 kept design crops in tile order; slots x01–x19
staged byte-identical, sha256 recorded in `mapping_examples.json` (LOCAL ONLY).

**Prompt hashes.** Arm A `a7072c81…f6af` matches the locked definition doc
exactly. Owner decision at the gate (2026-11-11, chat): the examples line is
count-free — "Labelled examples were used to check this definition and are not
scored." — because "Ten labelled examples" was wrong for C (19). Template
edited, prep artifacts regenerated; arm A hash unchanged. New B/C hashes
recorded in `docs/verification/concrete_mixer_truck-definition.md`:
B `6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a`,
C `2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca`.

**OWNER SERVER GO-AHEAD (HUMAN GATE).** Gate sheet created by the fallback
command before any server contact (`python scripts/dry_run.py --class
concrete_mixer_truck` → `PAUSED at gate 03-server-go`, rc=3, no GPU touched).
Owner answered in chat 2026-11-11: **"Yes — launch"**; recorded verbatim as
`Answer: yes` in `gates/03-server-go/answers.txt` (disk channel). Wording
decision in the same exchange: count-free (above).

**Launch (fallback command, independent of the orchestrator).**

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/dry_run.py --class concrete_mixer_truck
```

Wrapper starts the server per QUICKSTART §2 (GPUs 1,2 only, port 9013,
MAXLEN=8192), verifies the live `/models` window, and stops + proves GPU
release on every exit path. First pass sends native bytes (`max_side=0`);
the downscale policy is decided from the measured tokens.

**C-arm decision rule (restated verbatim for ticket 11).** C carries forward
only if, at its own FA ≤ 1% dial, it reduces touches by ≥ 5 percentage points
vs B (CONFIRMATION-PLAN.md section 4, pre-registered; ticket 11 applies this
verbatim).

### 2026-11-11 — measurement results (run completed, rc=0)

Wrapper output (server lifecycle + all 48 requests):

```
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 2216)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 106s
  1/16 c0135 arm-a: prompt=2746 completion=110 latency=22.8421s fits
  1/16 c0135 arm-b: prompt=3725 completion=99 latency=2.0547s fits
  1/16 c0135 arm-c: prompt=5345 completion=99 latency=2.3748s fits
  ... (48 rows total, all "fits") ...
 16/16 c0307 arm-c: prompt=3293 completion=114 latency=1.3792s fits
Inner command exited: reason=completion rc=0
```

Per-arm stats from `dry_run_summary.json` (real `usage.prompt_tokens`,
window 8192, max_tokens 512, temp 0.1):

| arm | n | prompt max | prompt avg | latency avg | latency max | all fit |
|---|---|---|---|---|---|---|
| A | 16 | 2746 | 1240.2 | 2.71 s | 22.84 s (warmup) | yes |
| B | 16 | 3725 | 2219.2 | 1.31 s | 2.05 s | yes |
| C | 16 | 5345 | 3839.2 | 1.48 s | 2.37 s | yes |

Example overhead (paired, same crop): B = +979.0 tokens vs A; C = +1620.0
tokens vs B. Full-run projection: 738 requests (246 × 3), ~22.6 min at avg
latency (worst case ~281 min is the warmup-inflated bound).

**Downscale policy — decided: NATIVE, no downscale (`max_side=0`).** Worst
measured row: arm C on the largest working crop (c0135, 1897×1147; largest
max side in the working set is c0282 at 1963 px) = 5345 prompt + 512 completion
= 5857 ≤ 8192 → 2335 tokens headroom (28.5%). Every one of the 48 rows was sent
as native file bytes: `image_max_side=0`, `downscaled=false`, `reencoded=false`
(per-row flags verified across the whole log). Policy recorded in
`dry_run_summary.json:downscale_policy` — applies identically to every later
confirmation run for this class (discovery, measurement, rounds, sealed). The
fail-closed per-request window check stays armed: any later crop that would
overflow halts FATAL, never a silent downscale or truncation.

**FAIL-CLOSED proof.** Deterministic test (`test_dry_run.py`): an over-window
reply logs the row with `fits_context=false`, prints FATAL, returns rc=1 and
writes NO summary; mixed image-policy resume and a non-8192 window are refused.
Live run: all 48 rows `fits_context=true`; no overflow occurred.

**AUTOMATIC GPU RELEASE (pasted, ticket 02 wrapper):**

```
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB

GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: G:\Project\Insite\Auto_annotate\.runner.lock
```

`gpu_release.json`: `released=true`, reason=completion, inner_rc=0. GPUs 0 and
5 (miraz's) untouched.

**Artifacts:** `dry_run.jsonl` (48 rows, 48 unique (crop, arm) pairs),
`dry_run_summary.json`, `dry_run_prep.json`, `prompts.json`,
`mapping_examples.json` (LOCAL ONLY), `prompts/arm-{a,b,c}-*.txt`, staged
`examples/x01–x19.jpg` (gitignored bytes, hashes in the mapping).
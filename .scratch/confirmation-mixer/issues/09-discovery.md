# 09 — Discovery pass (arm A), error analysis only

**What to build:** the working set through arm A to find which rejection categories
the mixer definition misses — contact sheets and `seen_class` clusters, no reported
numbers. Ends with a recorded decision: amend (back to 06) or proceed.

**Blocked by:** 08

**Status:** resolved (2026-11-11)

## Acceptance criteria

- [x] OWNER DECISION RECORDED BEFORE SENDING: discovery arm A only (Phase 0
      pattern); temperature 0.1. Gate `03b-discovery-go` answered in chat
      2026-11-11 ("Yes — launch"), recorded verbatim as `Answer: yes` (disk
      channel) before any server contact; embedded verbatim in
      `discovery_run.json:owner_decision` with answer-file sha256.
- [x] EVERY WORKING CROP SENT EXACTLY ONCE (lock held, ticket 02); complete-record
      count pasted; zero invalid JSON tolerated. 246/246 records, 246 requests
      this invocation, `invalid_json_replies: 0`; duplicates/unknown-crop/
      mixed-policy/invalid-row resume checks all fail-closed in the runner;
      analysis re-verified 246 unique crops, 0 unparseable. Lock acquire/release
      pasted.
- [x] EVERY FALSE ACCEPT RENDERED TO A CONTACT SHEET AND CLUSTERED BY
      `seen_class`; cluster counts pasted. 9 false accepts →
      `inspect/discovery-fa/sheet-01.jpg` (9 tiles, gitignored bytes); single
      cluster `concrete mixer truck: 9` (model self-report, never ground truth).
- [x] DECISION RECORDED IN RUN METADATA: **proceed** — arm-A discovery records
      seed the measurement verbatim (ticket 10). `discovery_run.json:
      discovery_decision.decision = proceed`, verbatim answers `proceed` /
      `none` from gate `03c-discovery-decision` (disk channel, sha256 recorded).
- [x] DISCOVERY PRODUCES NO REPORTED RATE. Runner, analysis, gate sheets and
      this log carry counts only; no ratio was computed or shown anywhere.
      Ticket 11 reports numbers.
- [x] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted (GPU 1: 4 MiB, GPU 2: 4 MiB; GPUs 0 and 5 — miraz's — untouched).
      `gpu_release.json`: released=true, reason=completion, inner_rc=0.
- [x] ORCHESTRATOR PLUG-IN: stages `discovery` / `discovery-analysis` wired to
      the committed scripts in ticket 03's state machine (no duplicated math);
      full `--dry` cycle exercised in scratch dir `mixer-dry09` (23/23 steps);
      the independent fallback commands resolved this ticket's criteria live.
- [x] One commit, message starts `09:`.

## Ticket log

### 2026-11-11 — build checkpoint (owner asked to stop; live run deferred)

Built and green, uncommitted until the live run's word:

- `scripts/run_discovery.py` (new): gate `03b-discovery-go` check, arm-A hash
  lock verified against both `prompts.json` and the approved definition doc,
  ticket-08 policy check (`max_side=0`, native, 8192 window), manifest +
  staged-bytes integrity, send-exactly-once via the ticket-02 log, invalid
  JSON quarantined to `discovery_invalid.jsonl` + FATAL halt (never skipped),
  overflow FATAL, `discovery_run.json` with the owner decision verbatim and
  `discovery_decision: null` until gate `03c-discovery-decision`;
  `record-decision` subcommand writes the amend/proceed decision into the run
  metadata. Reuses `dry_run.py` machinery — no duplicated math. No rates.
- `scripts/discovery_analysis.py`: fail-closed halt on any unparseable reply;
  contact sheets + `seen_class` clusters unchanged (class-agnostic, Phase 0).
- `scripts/orchestrator.py`: stages `discovery` / `discovery-analysis` wired to
  the committed scripts; gates `03b-discovery-go` (election, decline halts)
  and `03c-discovery-decision` (choice proceed/amend; amend → status
  `amend-required`, run refuses to continue until ticket 06 re-opens);
  zero-false-accepts sheet exemption is fail-closed.
- Tests: `tests/test_discovery.py` (new, 12 tests) + 3 new orchestrator tests;
  **160 passed** (was 145).
- `--dry` proof: full 23-step cycle in scratch dir `reports/confirmation/
  mixer-dry09` (real out-dir untouched), gates 03b/03c answered via the
  `answer` subcommand, resume between each pause.

### 2026-11-11 — live run, analysis, decision (proceed)

**Pre-flight.** Full suite re-run: `160 passed in 28.39s`. Split/policy facts
re-verified from artifacts: 246 working crops, arm-A prompt sha
`a7072c81…f6af`, temp 0.1, native `max_side=0`, window 8192.

**GATE 03b-discovery-go (HUMAN GATE).** Gate sheet created by the fallback
command before any server contact (`python scripts/run_discovery.py discovery
--class concrete_mixer_truck` → `PAUSED at gate 03b-discovery-go`, rc=3, no
GPU touched). Owner answered in chat 2026-11-11: **"Yes — launch"**; recorded
verbatim as `Answer: yes` in `gates/03b-discovery-go/answers.txt` (disk
channel). No setting changed.

**Launch (fallback command, independent of the orchestrator).**

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck --manage-server -- python scripts/run_discovery.py discovery --class concrete_mixer_truck
```

Wrapper output (server lifecycle + all 246 sends):

```
Lock acquired: G:\Project\Insite\Auto_annotate\.runner.lock (pid 36796)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 106s
  50/246 sent (latest c0071: prompt=694 latency=1.1552s)
  100/246 sent (latest c0127: prompt=700 latency=1.2272s)
  150/246 sent (latest c0189: prompt=702 latency=1.2242s)
  200/246 sent (latest c0266: prompt=687 latency=1.2431s)

=== DISCOVERY SUMMARY (no rates — error analysis only) ===
Records: 246/246 working crops, arm A only, each sent exactly once
Requests this invocation: 246; invalid JSON: 0; downscaled: 0
prompt_tokens max=2746 avg=774.7; latency avg=1.35s max=23.2291s; all_fit=True
Owner decision recorded verbatim from gate 03b-discovery-go
Metadata: G:\Project\Insite\Auto_annotate\reports\confirmation\concrete_mixer_truck\discovery_run.json
Next: scripts/discovery_analysis.py (contact sheets + seen_class clusters), then gate 03c-discovery-decision (amend or proceed).
Inner command exited: reason=completion rc=0
```

Run duration 02:33:06–02:38:58 UTC (5 min 52 s including 106 s server start;
max latency 23.23 s is the first-request warmup, matching ticket 08's
pattern).

**Analysis (local only, labels never sent to the server).**

```
python scripts/discovery_analysis.py --class concrete_mixer_truck

Discovery records: 246; unparseable replies: 0 []
False accepts (human bad, model good): 9
Rendered 9 false accepts -> inspect\discovery-fa\sheet-01.jpg

Definition confusable list: concrete_pump_truck, dump_truck, flatbed_truck, tanker_truck, mobile_crane, road_roller, excavator

False-accept clusters (model self-report, not ground truth):
  concrete mixer truck: 9  [c0030, c0049, c0080, c0107, c0123, c0127, c0237, c0243, c0253]

Details: discovery_false_accepts.json
Categories: discovery_false_accepts_by_category.csv
```

Pattern: every false accept self-reports the target class itself (confidence
0.85–0.95) — none of the seven confusable classes was claimed. 8 of 9 are
partially-occluded crops accepted citing a visible drum (`crop_quality:
partial`, `target_fully_in_frame: no`); c0123 is the outlier (clear, fully in
frame, conf 0.95) whose reason describes "a large cylindrical tank mounted on
the chassis". No rate computed anywhere.

**GATE 03c-discovery-decision (HUMAN GATE).** Contact sheet attached to the
gate folder (`gates/03c-discovery-decision/contact_sheet.jpg`, copied from
`inspect/discovery-fa/sheet-01.jpg`). Mechanical note: the gate sheet was
created by invoking the orchestrator's own gate-step function
(`orch.ensure_gate` — the same call the orchestrator's gate step and the test
harness make) because `record-decision` reads the gate but does not create its
folder; no new code was written in this run ticket. Owner answered in chat
2026-11-11: **"Proceed"** and instruction **"None"**; recorded verbatim as
`Answer: proceed` / `Answer: none` (disk channel). Then:

```
python scripts/run_discovery.py record-decision --class concrete_mixer_truck
Discovery decision recorded: proceed (gate 03c-discovery-decision, verbatim answers in discovery_run.json)
```

`discovery_run.json:discovery_decision` = `{decision: proceed, answers:
{Q1: proceed, Q2: none}, answer_file_sha256: 8598e569…cc45, meaning: proceed
→ arm-A discovery records seed the measurement verbatim (ticket 10)}`.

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

`gpu_release.json`: released=true, reason=completion, inner_rc=0. GPUs 0 and
5 (miraz's) untouched.

**Artifacts:** `discovery.jsonl` (246 rows, 246 unique (crop, arm) pairs, all
`reply_json_ok`, all `fits_context`), `discovery_run.json` (owner decision
verbatim + proceed decision), `discovery_false_accepts.json` +
`discovery_false_accepts_by_category.csv` (local-only label join),
`inspect/discovery-fa/sheet-01.jpg` (gitignored bytes, 9 tiles),
`gates/03b-discovery-go/` + `gates/03c-discovery-decision/` (gitignored owner
sheets), `gpu_release.json` (updated).

**Next:** ticket 10a (measurement build: runner + plug-in, no sends).

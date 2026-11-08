# 07 — Discovery pass, then full run, both arms

**What to build:** First a discovery pass whose only job is to surface rejection categories the
definition is missing, then the measurement run that produces the reported numbers. Both send one
crop per request and write every raw reply to disk.

The discovery pass reports no number. If its false accepts show no cluster, discovery and
measurement are the same run and nothing is repeated.

**Blocked by:** 01 (Fix the decision bar), 06 (Dry run and token measurement).

**Status:** resolved (2026-11-08; discovery = arm A only, temperature 0.1 — owner decisions)

- [x] The discovery pass runs on the working set and renders every false accept with the model's
      own account of what it saw
- [x] False accepts are clustered into categories and the counts are printed
- [x] If a category is missing from the definition, the definition is amended before measuring
- [x] Every working crop has exactly one record per arm in the measurement run
- [x] Raw replies are stored verbatim with prompt hash, arm, crop identity and token usage
- [x] Failures are retried and counted; a non-zero count is reported, never hidden
- [x] Requests are sent at a fixed temperature and the setting is recorded
- [x] The run records the dated decision bar from ticket 01
- [x] The held-back set is never read during any of these passes

## Discovery outcome (2026-11-08, before measurement)

823/823 arm-A records, 0 retries, 0 failures, 0 unparseable replies
(`discovery.jsonl`, `discovery_run.json`). False accepts: **3** (c0469, c0513, c0537),
rendered with the model's own account on `inspect/discovery-fa/sheet-01.jpg` and clustered
in `discovery_false_accepts_by_category.csv`: a single cluster, `telehandler` — the model
claims the target itself on partial/blurry crops (all conf 0.85, crop_quality partial).
That is a perception error at the confidence dial, not a rejection category the definition
misses; every plausible confusable is already named. **No category missing → definition
not amended.** Discovery arm-A records therefore seed the measurement run unchanged
(`run_phase0.py measurement --seed-discovery`); only arm B is sent.

## Results (2026-11-08)

Runners: `scripts/run_phase0.py` (resumable, 3-attempt retries, per-crop byte-hash check),
`scripts/discovery_analysis.py` (local label join, contact sheets, clustering).

| pass | records | retries | failed pairs | invalid JSON | latency avg |
|---|---|---|---|---|---|
| discovery (arm A) | 823/823 | 0 | 0 | 0 | 1.26 s |
| measurement arm A | 823 (verbatim seed from discovery, not re-sent) | — | — | 0 | 1.26 s |
| measurement arm B | 823/823 sent | 0 | 0 | 0 | 1.24 s |

- `raw.jsonl`: 1646 rows, exactly one per (crop, arm); crop sets equal the working manifest
  on both arms; every row carries verbatim `raw`, `prompt_sha256` (verified against
  prompts.json), arm, crop identity, token usage, temperature 0.1, response id, timestamp.
- Prompt tokens: arm A max 1556 / avg 944; arm B max 2494 / avg 1882 — all fit 4096.
  One crop downscaled and reported: c0919 (1335x665 -> 1024x510).
- Failures: none; no failures log exists. Retry/failure counters are in both run metadata
  files and would be reported non-zero if any had occurred.
- Decision bar: `discovery_run.json` and `measurement_run.json` embed the full dated record
  from `docs/verification/telehandler-decision-bar.md` (2026-11-08) with its sha256
  (6aaf84ae883a...), verified against the file at audit time.
- Held-back: runners read only `manifest_working.jsonl` (823 entries, checked against
  split.json) and the staged files it names; labels joined only locally from
  `mapping_working.json` for discovery analysis, never sent. Log crop ids are a subset of
  the working manifest; the 274 held-back boxes were never read or sent.
- Audit: all checks above re-verified mechanically after the run (pair uniqueness, set
  equality, field presence, hash equality, arm-A rows byte-identical to discovery rows,
  decision-bar hash, empty missing-pairs lists).

Console evidence: `discovery_console.log`, `measurement_console.log` in the same directory.
Next: ticket 08 scores `raw.jsonl`; discovery's 3 false accepts are arm-A perception errors
at conf 0.85 and belong to the dial analysis, not to a definition change.

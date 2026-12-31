# Project status — Auto_annotate

_Last updated: 2026-12-31. Source of truth for the annotation programme:
`docs/handoffs/2026-12-31-full-image-annotation-handoff.md` (process, sealed
results, golden rules, next steps P0–P6). This file is only a snapshot; when the
two disagree, the handoff and the artifacts it cites win._

## Whole-frame auto-annotation (main thread)

- **Sealed experiment complete — no deployment.** Best sealed run A4+merge:
  micro-F1 0.735 vs bar 0.82, 244 TP / 34 FP / 142 FN against 386 sealed gold
  boxes (source: `reports/experiments/DECISION-A4-merge.md`; matching: greedy
  one-to-one per class at IoU ≥ 0.5). Person recall 0.629 (bar ≥ 0.85),
  telehandler recall 0.500 (bar ≥ 0.90), mixer precision 0.647 (bar ≥ 0.80),
  tightness in range 0.857 (bar ≥ 0.900).
- **Owner site/context rules** (people-in-groups vicinity search, ground-vs-upper-floor,
  pump-at-mixer-rear, sky-tile exclusion, work-area identification, temporal dedupe;
  incl. rescue/promotion **struck** 2026-12-05): registry `docs/verification/site-and-context-rules.md`.
- **Next, in order:** P0 per-box ledger + pinned verify → P1 verify vote/cache
  fixes → P2+P4 keep all 12 raw detector classes → P3 measure tile recovery for
  missed small persons → P5 class-aware merge → P6 region-wise find-all last.
  Detail and proof criteria: `reports/experiments/improvement-plan.md`.
- **Telehandler 680-frame VLM scale run:** last recorded state is 307 rows on
  disk in `reports/annotation/telehandler/raw_propose_full.jsonl`, last modified
  2026-11-18. Current running state is **not recorded** — check the server/file
  before claiming it is running or finished.
- A0 (VLM-only) sealed and A5 (tracking) sealed were not run. Field use has not started.

## Other threads (not the focus of the 2026-12-31 handoff)

- **Classifier comparison (binary yes/no):** earlier ranking-based run was
  discarded by the owner; the yes/no redesign is planned in
  `docs/superpowers/plans/2026-12-09-classifier-comparison-yes-no.md`. Status of
  its tickets was not re-verified for this snapshot.
- **Dashboard:** decision-first redesign and experiment pages (port 8123) are
  implemented (see `docs/dashboard-*.md` slices and the experiment plan Tasks 6.x).
  GPU telemetry over HTTP: `docs/superpowers/plans/2026-12-10-gpu-telemetry-http-agent.md`,
  `docs/dashboard-gpu-telemetry-slice6b.md`.
- **Qwen3.6 big-model pilot:** local-only folder `docs/verification/qwen36-pilot/`
  (not pushed in the 2026-12-31 commit); plan:
  `docs/superpowers/plans/2026-12-30-qwen36-big-model-pilot.md` (also local-only).

## Repo housekeeping

- Datasets live under `Datasets/` and are **never committed**. `ssh.json` and
  other credentials are gitignored. Raw run output (`reports/**/raw*.jsonl`,
  `inspect/`) stays local; scored artifacts and reports are the record.
- Internship-report writing lives in `G:\Material\Intership`
  (`reports/latest/` holds the verified chapters).

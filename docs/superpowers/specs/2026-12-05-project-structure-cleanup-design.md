# Project structure cleanup — design

**Date:** 2026-12-05
**Owner approval:** Scope is docs structure + repo hygiene with a recoverable backup; superseded
docs are archived under `docs/archive/`; writing moves out to `G:\Material\Intership`; the safety
net is a snapshot branch **plus** a dated external copy of untracked files. All four decisions were
approved in conversation on 2026-12-05.
**Branch:** `main`. Named `git add` / `git commit -- <path>` only. No push, PR, force or stash.
The local branch is already 80 commits ahead of `origin/main`; nothing in this spec pushes.

---

## 1. Problem and evidence

- **37 root-level `.md` files, ~767 KB.** The largest are `session-01a1a17e-vllm-setup.md`
  (92 KB), `HANDOFF.md` (64 KB), `HANDOFF-ANNOTATION.md` (41 KB), and seven
  `DEEP_RESEARCH_*.md` files (38–49 KB each). These are what inflate agent context whenever the
  repository root is read.
- **93 untracked paths, 35 of them `.md`** — a mix of genuine work (configs, scripts, tests,
  figures, handoffs, reports) and scratch/runtime artifacts that were never classified.
- **Duplicate writing sets at the root:** chapters 2, 3 and 5 each exist in an original and a
  `REVISED`/`REWRITTEN` variant; `CHAPTER4` exists as both `.md` and `.docx`.
- **Disk size is not the problem.** `Datasets/` is 94,876 files / 78 GB and `.scratch/` is
  84,908 files / 1.8 GB, but both are already gitignored. Document sprawl, not data volume, is
  what makes tasks confusing and slow.
- **The mess is already acknowledged:** `README.md` calls `STATUS.md`, `FINAL_STATUS.md`,
  `SESSION_LOG.md` and `EXPERIMENT.md` historical and says the handoffs supersede them.
- **The canonical report project already exists:** `G:\Material\Intership\reports\latest\` holds
  verified chapters `01`–`07`, with versioned history in `reports/final/clean/` and a documented
  `reports/archive/`. Its `technical/` folder holds `annotation-technical-log.md` and
  `internship-context.md`. No copy of the seven `DEEP_RESEARCH_*` files exists there.

---

## 2. Scope

**In scope:** a one-time safety snapshot; reorganising root-level documents into the existing
`docs/` structure; removing redundant writing copies from this repository and moving the research
to the canonical report project; classifying the 93 untracked paths into commits, ignores and one
deletion; updating `README.md` / `CLAUDE.md` navigation and stale active references.

**Out of scope:** any change to the report project's canonical chapters in `reports/latest/` or
`reports/final/clean/`; any change to dataset bytes or `Datasets/` layout; deletion of raw run
output or gates; redesigning the dashboard or classifier; rewriting the content of archived
documents; adding new features; push, PR, force, rebase or stash; any network or GPU call.

---

## 3. Backup requirements (must complete before any move)

1. **Snapshot branch.** From current `main`, create `pre-cleanup-snapshot-2026-12-05` and commit
   the current tracked modifications plus all untracked work with `git add -A`. Ignored files
   (`Datasets/`, `.scratch/`, `ssh.json`, `.env*`, `*.pem`, `*.key`) stay out by rule. Stage check:
   `git status --short` must show no `ssh.json`, `.env`, `.pem` or `.key` before committing.
   Push this branch to `origin` (`git push -u origin pre-cleanup-snapshot-2026-12-05`) as the
   off-site recovery point. It is never merged back, and remote `main` is not touched.
2. **Dated external copy.** Create `G:\Project\Insite\Auto_annotate_backup_2026-12-05\` and copy
   the files listed by `git status --porcelain` (modified + untracked) with their relative paths
   intact. Exclude credential files; leave the originals in place untouched. This preserves the
   files that have never been in git.
3. **Return to `main`.** All subsequent changes are small atomic commits, each individually
   revertable with `git revert`.
4. **Recovery test:** before the first reorganisation commit, verify the external copy contains
   the 93 untracked paths, the snapshot branch exists locally (`git branch --list
   pre-cleanup-snapshot-2026-12-05`), and it exists on the remote (`git ls-remote --heads origin
   pre-cleanup-snapshot-2026-12-05`). Stop if any check fails.

---

## 4. Target structure

```
Auto_annotate/
├─ README.md, CLAUDE.md, CONTEXT.md        # entrypoints only
├─ .planning/.continue-here.md              # live thread
├─ configs/                                 # class defs, prompts, discriminator YAML
├─ scripts/                                 # code; root admin *.ps1 → scripts/admin/
├─ tests/
├─ dashboard/  design/  reports/
├─ docs/
│  ├─ adr/ agents/ specs/ handoffs/ verification/ figures/ presentations/
│  └─ archive/                              # superseded repo documents
└─ Datasets/  .scratch/  .opencode/  ...     # gitignored, untouched
```

Writing lives at `G:\Material\Intership`; `README.md` carries a one-line pointer.

---

## 5. File disposition

### 5.1 Writing — removed from this repository

| Files | Action and destination |
|---|---|
| `CHAPTER1-introduction.md`, `CHAPTER2-*.md` (both), `CHAPTER3-*.md` (both), `CHAPTER4-*.md` + `.docx`, `CHAPTER5-*.md` (both), `CHAPTER6-recommendations.md` | Delete from repo. Canonical verified copies already exist at `G:\Material\Intership\reports\latest\`; versioned history in `reports/final/clean/`. The snapshot branch and external copy retain our older copies. |
| Seven `DEEP_RESEARCH_*.md` files | Move to `G:\Material\Intership\technical\research\` (create the folder; no copy exists there today). |
| `ANNOTATION_REPORT_FOR_MANAGEMENT.md` | Move to `G:\Material\Intership\reports\handover\`, renamed `2026-11-17-annotation-quality-brief.md` to match that folder's date-prefix convention. |
| `presentation.md`, `PRODUCT.md`, `UI_REDESIGN_BRIEF.md`, `VLM_FINDINGS_PLAIN.md`, `to-questionnaire-crop-class-ambiguity.md`, `table.md`, `scripts/build_chapter4_docx.py` | Move to `G:\Material\Intership\technical\` with filenames preserved. Verify no same-name file exists at the destination before each move. |

### 5.2 In-repository reorganisation

| Files | Destination |
|---|---|
| `HANDOFF.md`, `HANDOFF-ANNOTATION.md` | `docs/handoffs/` (active documents, not historical) |
| `STATUS.md`, `FINAL_STATUS.md`, `SESSION_LOG.md`, `session-01a1a17e-vllm-setup.md`, `CUDA_ISSUE.md`, `VLLM_SETUP_SUMMARY.md`, `EXPERIMENT.md`, `EXPERIMENT-person-crop-verification.md` | `docs/archive/` |
| `check_ssh.ps1`, `delete_ssh_json.ps1`, `fix_permissions.ps1`, `read_ssh_config.ps1` | `scripts/admin/` |

### 5.3 Untracked work — commit in logical groups

- `configs/` — `discriminators_mixer.yaml`, `discriminators_person.yaml`,
  `discriminators_three_class.yaml`, `person-crop-definition.md`, `prompts/`
- `scripts/` — `annotation/build_references.py`, `dedupe_verify.py`, `merge_verify.py`,
  `select_gold_frames.py`, `split_gold_export.py`, `scripts/stress/`
- `tests/` — `test_annotation_build_references.py`, `test_annotation_call_vlm_retry.py`,
  `test_annotation_dedupe_verify.py`, `test_annotation_merge_verify.py`,
  `test_annotation_verify_crop_cache.py`, `test_annotation_verify_features.py`,
  `test_three_class_context_probe.py`, `test_vllm_context_probe.py`
- `docs/` — `adr/0003-primary-and-secondary-result-tables.md`, `agents/triage-labels.md`,
  `figures/`, `handoffs/2026-11-26-*`, `handoffs/2026-11-27-*`,
  `handoffs/2026-12-05-*`, `superpowers/specs/2026-11-25-*`,
  `superpowers/specs/2026-11-28-workbench-*`, `verification/MULTICLASS-EVAL-RESEARCH.md`,
  `verification/RELATED-WORK-METRICS.md`
- `reports/` — `annotation/gold_set/`, `annotation/telehandler/`, `annotation/three_class/`,
  `annotation/three_class_references.json`, `figures/`, `model_comparison/`, `stress/`
- `design/` — commit as-is

### 5.4 Ignore or delete

- Add to `.gitignore`: `.impeccable/`, `.superpowers/`, `dashboard/events.jsonl`,
  `verifications_test.json`, `~$*`.
- Delete `~$APTER4-internship-experience-and-contribution.docx` (stale Office lock file).
- Leave untouched: `Datasets/`, `.scratch/`, `ssh.json`, `.runner.lock`.

---

## 6. Commit sequence (on `main`, after the snapshot)

1. `docs: archive superseded root documents`
2. `docs: move report writing to canonical internship project`
3. `refactor: relocate active handoffs and admin scripts`
4. `chore: commit annotation configs and scripts` (paths from 5.3, split by area if large)
5. `chore: commit tests, docs and report records`
6. `chore: ignore agent state and runtime artifacts` (+ lock-file deletion)
7. `docs: update README/CLAUDE pointers and fix active stale links`

A reference check precedes each commit: `git grep -n <old-path>` for the files being moved.
Historical source attributions inside `docs/presentations/*.html` and comments in
`scripts/stage.py` / `docs/verification/contaminated-crops.txt` are quotes naming old filenames
and stay as-is — the files they cite remain readable under `docs/archive/`. Only active
navigation in `README.md`, `CLAUDE.md`, `CONTEXT.md` and `.planning/` is rewritten.

---

## 7. Verification gates

All must pass before the cleanup is declared done:

1. `git status --short` is clean apart from intentionally ignored paths.
2. `git check-ignore -v Datasets .scratch ssh.json dashboard/events.jsonl verifications_test.json`
   confirms each is still ignored.
3. `git grep -n` for `CHAPTER[1-6]`, `DEEP_RESEARCH_`, root-level `HANDOFF.md` and
   `SESSION_LOG.md` finds no active reference outside archived/deck material.
4. `python -m pytest tests/ -q` passes with the newly committed tests.
5. `git ls-files` contains no `ssh.json`, `.env`, `*.pem` or `*.key`.
6. `G:\Material\Intership\reports\latest\` still holds all verified chapters;
   `G:\Material\Intership\technical\research\` holds the seven research files.
7. `git log --oneline -10` shows the seven atomic commits in order; the snapshot branch exists
   locally and on `origin`, and the external copy still exists.

---

## 8. Risks and mitigations

- **Overwriting verified writing at the destination.** Mitigation: chapters are deleted here, not
  copied; every other move first checks that the destination filename is absent.
- **Breaking a path referenced by code.** Mitigation: `git grep` before each move; the only
  references found so far are historical text and comments, not executable path dependencies.
- **Losing an untracked file.** Mitigation: snapshot branch + external copy completed and verified
  before the first reorganisation commit; each later commit is individually revertable.
- **Committing a secret.** Mitigation: credentials are already gitignored; explicit staged-file
  check in requirement 3 and the `git ls-files` gate in section 7.
- **Scope creep into a context-discipline redesign.** Mitigation: `CLAUDE.md`/`README.md` edits are
  limited to fixing pointers broken by these moves; no new conventions are introduced.

---

## 9. Amendment — verification gate §7.4 waived (2026-12-07)

Gate 4 of section 7 (`python -m pytest tests/ -q` passes) is **waived by the owner** for this
cleanup. Evidence:

- `tests/test_dashboard_ui_contract.py` and every `dashboard/` file are byte-identical between
  the implementation base `f9770c8` and final `3bbcd1f` — the cleanup changed neither.
- Running the same test file against a clean archive of `f9770c8` produces the same five failures
  (`test_required_panels_and_labels`, `test_classifier_legend_is_derived_from_payload`,
  `test_phase2_classifier_feed_contract`, `test_phase2_renderers_and_labels`,
  `test_spec_4_6_classifier_chart_sections`): 5 failed, 7 passed in that file; full suite 5 failed,
  779 passed both before and after the cleanup.
- The failures are stale assertions against the dashboard redesigned earlier in commits `0ec4cf0`,
  `6c3d994` and `27de237`; they are not a regression from this work.

**Follow-up (separate work, not in scope here):** update `tests/test_dashboard_ui_contract.py`
expectations to the current `dashboard/static/index.html`, `js/pages/results.js`,
`js/pages/analysis.js` and `js/app.js`. All other gates in section 7 remain mandatory and passed.

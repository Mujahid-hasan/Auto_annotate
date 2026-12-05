# Project Structure Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `Auto_annotate` a lean code/config/data repository by archiving superseded root documents, moving report writing to its canonical project, committing the untracked work, and leaving a fully recoverable pre-cleanup snapshot.

**Architecture:** Eight sequential tasks on `main`. Task 0 creates the safety net (external copy + snapshot branch pushed to `origin`); Tasks 1–7 are seven atomic, individually revertable commits; Task 8 runs verification gates. The spec is `docs/superpowers/specs/2026-12-05-project-structure-cleanup-design.md`.

**Tech Stack:** Git + PowerShell on Windows; `gh` CLI (authenticated as Mujahid-hasan); pytest for the final test gate. No network calls except the one branch push in Task 0.

---

### Task 0: Safety snapshot — external copy, snapshot branch, push

**Files:**
- Create: `G:\Project\Insite\Auto_annotate_backup_2026-12-05\` (outside the repo)
- Create remote branch: `pre-cleanup-snapshot-2026-12-05`

- [ ] **Step 1: Confirm preconditions**

```powershell
git branch --show-current
git rev-list --count origin/main..HEAD
git ls-remote --heads origin pre-cleanup-snapshot-2026-12-05
```

Expected: `main`; a number (81 at planning time); no output for the remote branch (it must not already exist). Stop if the branch already exists.

- [ ] **Step 2: Copy every modified/untracked file to the dated external folder (before staging anything)**

```powershell
$dest = 'G:\Project\Insite\Auto_annotate_backup_2026-12-05'
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$paths = git status --porcelain -uall | ForEach-Object { $_.Substring(3) }
foreach ($p in $paths) {
  if ($p -match '^(ssh\.json|\.env|.*\.(pem|key))$') { continue }
  $target = Join-Path $dest $p
  $parent = Split-Path $target -Parent
  if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
  Copy-Item -LiteralPath $p -Destination $target -Recurse -Force
}
(Get-ChildItem -LiteralPath $dest -Recurse -File | Measure-Object).Count
```

Expected: a count well over 100 (the 93 untracked paths include directories expanded by `-uall`). Credentials (`ssh.json`, `.env*`, `*.pem`, `*.key`) are skipped; originals are untouched.

- [ ] **Step 3: Create the snapshot branch and commit everything currently in the tree**

```powershell
git switch -c pre-cleanup-snapshot-2026-12-05
git add -A
git status --short | Select-String -Pattern 'ssh\.json|\.env|\.pem|\.key'
```

Expected: `Switched to a new branch 'pre-cleanup-snapshot-2026-12-05'`; **no output** from the secret check. If anything matches, unstage it with `git restore --staged -- <path>` and stop to investigate.

```powershell
git commit -m "chore: snapshot working tree before structure cleanup"
git push -u origin pre-cleanup-snapshot-2026-12-05
git ls-remote --heads origin pre-cleanup-snapshot-2026-12-05
```

Expected: one commit; branch created on `origin`; `ls-remote` prints a SHA and the branch name.

- [ ] **Step 4: Verify recovery and return to main**

```powershell
git branch --list pre-cleanup-snapshot-2026-12-05
Test-Path 'G:\Project\Insite\Auto_annotate_backup_2026-12-05'
git switch main
```

Expected: branch listed; `True`; `Switched to branch 'main'`. Stop if any check fails. The snapshot branch is never merged back and `origin/main` is never moved by this plan.

---

### Task 1: Archive superseded root documents (commit 1)

**Files:**
- Create: `docs/archive/` (new directory)
- Move: `STATUS.md`, `FINAL_STATUS.md`, `SESSION_LOG.md`, `session-01a1a17e-vllm-setup.md`, `CUDA_ISSUE.md`, `VLLM_SETUP_SUMMARY.md`, `EXPERIMENT.md`, `EXPERIMENT-person-crop-verification.md`

- [ ] **Step 1: Create the archive directory and move the eight files**

```powershell
New-Item -ItemType Directory -Force -Path docs/archive | Out-Null
git mv -- STATUS.md docs/archive/STATUS.md
git mv -- FINAL_STATUS.md docs/archive/FINAL_STATUS.md
git mv -- SESSION_LOG.md docs/archive/SESSION_LOG.md
git mv -- session-01a1a17e-vllm-setup.md docs/archive/session-01a1a17e-vllm-setup.md
git mv -- CUDA_ISSUE.md docs/archive/CUDA_ISSUE.md
git mv -- VLLM_SETUP_SUMMARY.md docs/archive/VLLM_SETUP_SUMMARY.md
git mv -- EXPERIMENT.md docs/archive/EXPERIMENT.md
Move-Item -LiteralPath EXPERIMENT-person-crop-verification.md -Destination docs/archive/EXPERIMENT-person-crop-verification.md
git add -- docs/archive/EXPERIMENT-person-crop-verification.md
```

`git mv` is correct for the seven tracked files; the eighth was untracked, so it is moved on disk and then added.

- [ ] **Step 2: Verify and commit**

```powershell
git status --short
Get-ChildItem docs/archive -File | Measure-Object | Select-Object -ExpandProperty Count
git commit -m "docs: archive superseded root documents"
```

Expected: eight entries under `docs/archive/`; no other paths staged.

---

### Task 2: Move report writing to the canonical internship project (commit 2)

**Files:**
- Delete from repo: `CHAPTER1-introduction.md`, `CHAPTER2-digitalization-of-construction-project-monitoring.md`, `CHAPTER2-digitalization-of-construction-project-monitoring-REVISED.md`, `CHAPTER3-insite-cam-and-its-business-context.md`, `CHAPTER3-insite-cam-and-its-business-context-REVISED.md`, `CHAPTER4-internship-experience-and-contribution.md`, `CHAPTER4-internship-experience-and-contribution.docx`, `CHAPTER5-analysis-of-digital-project-monitoring.md`, `CHAPTER5-analysis-of-digital-project-monitoring-REWRITTEN.md`, `CHAPTER6-recommendations.md`
- Move: seven `DEEP_RESEARCH_*.md`, `ANNOTATION_REPORT_FOR_MANAGEMENT.md`, `presentation.md`, `PRODUCT.md`, `UI_REDESIGN_BRIEF.md`, `VLM_FINDINGS_PLAIN.md`, `to-questionnaire-crop-class-ambiguity.md`, `table.md`, `scripts/build_chapter4_docx.py`

- [ ] **Step 1: Verify the canonical destination before deleting anything**

```powershell
Get-ChildItem 'G:\Material\Intership\reports\latest' -File -Filter '*.md' | Select-Object -ExpandProperty Name
Test-Path 'G:\Material\Intership\reports\final\clean'
```

Expected: at least `01-introduction.md`, `02-digitalisation.md`, `03-company-context.md`, `04-experience.md`, `05-analysis.md`, `06-recommendations.md`, `07-conclusion*.md`; `True`. Stop if the canonical chapters are missing.

- [ ] **Step 2: Delete the redundant chapter copies from this repo (they were untracked)**

```powershell
$chapters = @(
  'CHAPTER1-introduction.md',
  'CHAPTER2-digitalization-of-construction-project-monitoring.md',
  'CHAPTER2-digitalization-of-construction-project-monitoring-REVISED.md',
  'CHAPTER3-insite-cam-and-its-business-context.md',
  'CHAPTER3-insite-cam-and-its-business-context-REVISED.md',
  'CHAPTER4-internship-experience-and-contribution.md',
  'CHAPTER4-internship-experience-and-contribution.docx',
  'CHAPTER5-analysis-of-digital-project-monitoring.md',
  'CHAPTER5-analysis-of-digital-project-monitoring-REWRITTEN.md',
  'CHAPTER6-recommendations.md'
)
foreach ($f in $chapters) { Remove-Item -LiteralPath $f }
```

The originals remain in the Task 0 external copy; the report project holds the verified versions.

- [ ] **Step 3: Move the seven research files to the report project**

```powershell
$research = 'G:\Material\Intership\technical\research'
New-Item -ItemType Directory -Force -Path $research | Out-Null
Get-ChildItem -File -Filter 'DEEP_RESEARCH_*.md' | ForEach-Object {
  $target = Join-Path $research $_.Name
  if (Test-Path $target) { throw "Destination already exists: $target" }
  Move-Item -LiteralPath $_.FullName -Destination $target
}
(Get-ChildItem $research -File -Filter 'DEEP_RESEARCH_*.md' | Measure-Object).Count
```

Expected: `7`.

- [ ] **Step 4: Check all destination filenames, then move the remaining writing/brief files**

```powershell
$targets = @(
  'G:\Material\Intership\reports\handover\2026-11-17-annotation-quality-brief.md',
  'G:\Material\Intership\technical\PRODUCT.md',
  'G:\Material\Intership\technical\UI_REDESIGN_BRIEF.md',
  'G:\Material\Intership\technical\VLM_FINDINGS_PLAIN.md',
  'G:\Material\Intership\technical\to-questionnaire-crop-class-ambiguity.md',
  'G:\Material\Intership\technical\table.md',
  'G:\Material\Intership\technical\build_chapter4_docx.py'
)
$targets | Where-Object { Test-Path -LiteralPath $_ }
```

Expected: **no output** — every destination is free. If any path prints, stop and choose a different destination name before moving.

```powershell
Get-ChildItem -File -Filter 'DEEP_RESEARCH_*.md' | Measure-Object   # expect 0 — confirm they left
Move-Item -LiteralPath 'ANNOTATION_REPORT_FOR_MANAGEMENT.md' -Destination 'G:\Material\Intership\reports\handover\2026-11-17-annotation-quality-brief.md'
git rm -- presentation.md
Move-Item -LiteralPath 'PRODUCT.md' -Destination 'G:\Material\Intership\technical\PRODUCT.md'
Move-Item -LiteralPath 'UI_REDESIGN_BRIEF.md' -Destination 'G:\Material\Intership\technical\UI_REDESIGN_BRIEF.md'
Move-Item -LiteralPath 'VLM_FINDINGS_PLAIN.md' -Destination 'G:\Material\Intership\technical\VLM_FINDINGS_PLAIN.md'
Move-Item -LiteralPath 'to-questionnaire-crop-class-ambiguity.md' -Destination 'G:\Material\Intership\technical\to-questionnaire-crop-class-ambiguity.md'
Move-Item -LiteralPath 'table.md' -Destination 'G:\Material\Intership\technical\table.md'
Move-Item -LiteralPath 'scripts/build_chapter4_docx.py' -Destination 'G:\Material\Intership\technical\build_chapter4_docx.py'
```

The destination clash check at the start of this step covers every `Move-Item` below.

- [ ] **Step 5: Verify and commit the repo-side deletions**

```powershell
Get-ChildItem -File -Filter 'CHAPTER*.md' | Measure-Object
Get-ChildItem -File -Filter 'DEEP_RESEARCH*.md' | Measure-Object
git status --short
git commit -m "docs: move report writing to canonical internship project"
```

Expected: both counts `0`; `git status` shows only the staged `presentation.md` deletion plus the untracked moves now gone from the working tree. Untracked files moved out of the repo need no staging.

---

### Task 3: Relocate active handoffs and admin scripts (commit 3)

**Files:**
- Move: `HANDOFF.md`, `HANDOFF-ANNOTATION.md` → `docs/handoffs/`
- Move: `check_ssh.ps1`, `delete_ssh_json.ps1`, `fix_permissions.ps1`, `read_ssh_config.ps1` → `scripts/admin/`

- [ ] **Step 1: Move with git mv (all four are tracked)**

```powershell
git mv -- HANDOFF.md docs/handoffs/HANDOFF.md
git mv -- HANDOFF-ANNOTATION.md docs/handoffs/HANDOFF-ANNOTATION.md
New-Item -ItemType Directory -Force -Path scripts/admin | Out-Null
git mv -- check_ssh.ps1 scripts/admin/check_ssh.ps1
git mv -- delete_ssh_json.ps1 scripts/admin/delete_ssh_json.ps1
git mv -- fix_permissions.ps1 scripts/admin/fix_permissions.ps1
git mv -- read_ssh_config.ps1 scripts/admin/read_ssh_config.ps1
```

- [ ] **Step 2: Verify and commit**

```powershell
git status --short
Get-ChildItem docs/handoffs -File | Select-Object -ExpandProperty Name
Get-ChildItem scripts/admin -File | Select-Object -ExpandProperty Name
git commit -m "refactor: relocate active handoffs and admin scripts"
```

Expected: two handoffs and four admin scripts at their new paths; no other staged paths.

---

### Task 4: Commit annotation configs and scripts (commit 4)

**Files:** `configs/`, `scripts/annotation/{build_references,dedupe_verify,merge_verify,select_gold_frames,split_gold_export}.py`, `scripts/stress/`, plus the pre-existing modified `scripts/annotation/{score_three_class,verify,vlm}.py`, `scripts/run_safety.py`, `scripts/verify_crops.py`.

- [ ] **Step 1: Stage the config/script group explicitly**

```powershell
git add -- configs scripts/annotation/build_references.py scripts/annotation/dedupe_verify.py scripts/annotation/merge_verify.py scripts/annotation/select_gold_frames.py scripts/annotation/split_gold_export.py scripts/annotation/score_three_class.py scripts/annotation/verify.py scripts/annotation/vlm.py scripts/stress scripts/run_safety.py scripts/verify_crops.py
git diff --cached --name-only
```

Expected: only config, annotation-script, stress-script and the two root script paths. Stop if anything else is staged.

- [ ] **Step 2: Verify no secret is staged and commit**

```powershell
git diff --cached --name-only | Select-String -Pattern 'ssh\.json|\.env|\.pem|\.key'
git commit -m "chore: commit annotation configs and scripts"
```

Expected: no output from the secret check.

---

### Task 5: Commit tests, docs, report records and design (commit 5)

**Files:** `tests/` (8 new + 2 pre-existing modified), `docs/adr/0003-*.md`, `docs/agents/{triage-labels,domain,issue-tracker}.md`, `docs/figures/`, `docs/handoffs/2026-11-{26,27}-*`, `docs/handoffs/2026-12-05-*`, `docs/superpowers/specs/2026-11-25-*`, `docs/superpowers/specs/2026-11-28-workbench-*`, `docs/superpowers/specs/2026-11-16-*-design.md`, `docs/superpowers/specs/2026-11-28-classifier-payload-compaction-design.md`, `docs/verification/{MULTICLASS-EVAL-RESEARCH,RELATED-WORK-METRICS}.md`, `reports/annotation/`, `reports/figures/`, `reports/model_comparison/`, `reports/stress/`, `design/`, `.planning/.continue-here.md`.

- [ ] **Step 1: Stage the group explicitly**

```powershell
git add -- tests/ docs/adr/0003-primary-and-secondary-result-tables.md docs/agents/triage-labels.md docs/agents/domain.md docs/agents/issue-tracker.md docs/figures docs/handoffs docs/superpowers/specs docs/verification reports/annotation reports/figures reports/model_comparison reports/stress design .planning/.continue-here.md
git diff --cached --stat
git diff --cached --name-only | Select-String -Pattern 'ssh\.json|\.env|\.pem|\.key'
```

Expected: a long but bounded list confined to those directories; no secret matches. `docs/handoffs` re-stages nothing new because Task 3 already committed those two renames.

- [ ] **Step 2: Commit**

```powershell
git commit -m "chore: commit tests, docs and report records"
```

Expected: one commit; the staged files are gone from `git status`.

---

### Task 6: Ignore agent/runtime artifacts and delete the stale lock file (commit 6)

**Files:** Modify `.gitignore`; remove tracked `verifications_test.json` from the index; delete `~$APTER4-internship-experience-and-contribution.docx` from disk.

- [ ] **Step 1: Append the ignore rules**

```powershell
Add-Content -Path .gitignore -Value @'

# ---- agent state and runtime artifacts (structure cleanup 2026-12-05) ----
.impeccable/
.superpowers/
dashboard/events.jsonl
verifications_test.json
~$*
'@
Get-Content .gitignore -Tail 8
```

Expected: the six new lines at the end of `.gitignore`.

- [ ] **Step 2: Untrack (but keep) the runtime result file, delete the Office lock file**

```powershell
git rm --cached -- verifications_test.json
Remove-Item -LiteralPath '~$APTER4-internship-experience-and-contribution.docx'
Test-Path verifications_test.json
```

Expected: deletion staged; `True` — the JSON stays on disk locally but becomes ignored.

- [ ] **Step 3: Verify and commit**

```powershell
git add -- .gitignore
git check-ignore -v dashboard/events.jsonl verifications_test.json .impeccable .superpowers
git commit -m "chore: ignore agent state and runtime artifacts"
```

Expected: `check-ignore` prints matching rules for all four paths; one commit.

---

### Task 7: Update active navigation pointers (commit 7)

**Files:** Modify `README.md`, `.planning/.continue-here.md`. `CLAUDE.md` needs no edit — it only references `CONTEXT.md`, `docs/adr/` and `docs/agents/*`, all unchanged.

- [ ] **Step 1: Update `README.md`**

Replace `HANDOFF-ANNOTATION.md` → `docs/handoffs/HANDOFF-ANNOTATION.md` and `HANDOFF.md` → `docs/handoffs/HANDOFF.md` in the "Start here" list and the two-thread table. Replace the historical note with:

```markdown
Historical status and session notes are in `docs/archive/`. Internship-report writing lives in
`G:\Material\Intership` — `reports/latest/` holds the verified chapters.
```

- [ ] **Step 2: Update `.planning/.continue-here.md`**

Replace `HANDOFF-ANNOTATION.md` → `docs/handoffs/HANDOFF-ANNOTATION.md` and `HANDOFF.md` → `docs/handoffs/HANDOFF.md` everywhere, including the sentence that says "at the repo root first" (drop that phrase).

- [ ] **Step 3: Verify and commit**

```powershell
git grep -n -E '(^|[^/])HANDOFF(-ANNOTATION)?\.md' -- README.md .planning/.continue-here.md CLAUDE.md CONTEXT.md
git diff -- README.md .planning/.continue-here.md
git add -- README.md .planning/.continue-here.md CLAUDE.md CONTEXT.md
git commit -m "docs: update README/CLAUDE pointers and fix active stale links"
```

Expected: the only remaining matches are prefixed with `docs/handoffs/`; `git diff` shows just the path replacements and the new pointer line. Any modified `CONTEXT.md`/`CLAUDE.md` content from before the cleanup is included here because those files were already modified when planning started.

---

### Task 8: Final verification gates

- [ ] **Step 1: Working tree and ignore rules**

```powershell
git status --short
git check-ignore -v Datasets .scratch ssh.json dashboard/events.jsonl verifications_test.json
```

Expected: no output from `git status`; `check-ignore` prints a rule for each path.

- [ ] **Step 2: Stale references**

```powershell
git grep -n -E 'CHAPTER[1-6]|DEEP_RESEARCH_|(^|[^/])HANDOFF\.md|SESSION_LOG\.md' -- ':!docs/archive/**' ':!docs/presentations/**'
```

Expected: no active references. Matches inside `docs/archive/` and the historical deck are acceptable source attributions.

- [ ] **Step 3: Tests**

```powershell
python -m pytest tests/ -q
```

Expected: all tests pass, including the eight newly committed test files.

- [ ] **Step 4: Secrets**

```powershell
git ls-files | Select-String -Pattern '(^|/)\.env|ssh\.json|\.pem$|\.key$'
```

Expected: no output.

- [ ] **Step 5: Destination and history**

```powershell
(Get-ChildItem 'G:\Material\Intership\reports\latest' -File -Filter '*.md' | Measure-Object).Count
(Get-ChildItem 'G:\Material\Intership\technical\research' -File -Filter 'DEEP_RESEARCH_*.md' | Measure-Object).Count
git branch --list pre-cleanup-snapshot-2026-12-05
git ls-remote --heads origin pre-cleanup-snapshot-2026-12-05
Test-Path 'G:\Project\Insite\Auto_annotate_backup_2026-12-05'
git log --oneline -9
```

Expected: chapter count ≥ 10; research count `7`; branch listed locally and on `origin`; external copy `True`; the seven cleanup commits in order above the spec commit.

# Plan B — Workflow controls, annotation port, and durable gold-set progress

**Date:** 2026-11-27
**Owner approval:** Sections 1–4 approved, plus the gold-set durability requirement added by the owner.
**Parent spec:** `docs/superpowers/specs/2026-11-26-dashboard-redesign-design.md` (binding; this document
extends it, does not replace it).
**Foundation plan:** `docs/superpowers/plans/2026-11-26-dashboard-foundation-plan.md` (Plan A of three;
"Plan B adds workflow settings/run controls, Plan C adds inference and export").
**Branch:** `main`. No push, no PR. Named `git add` only.

---

## 1. Scope and decomposition

Plan A is complete and committed (`167a39f`). This spec covers **Plan B**, split into two sequential
implementation plans so each stays reviewable:

- **B1 — Backend and utility pages.** `dashboard/settings.py`, `dashboard/workflows.py`, the four
  settings/workflow endpoints from §7.1 of the parent spec, the full §7.2 safety contract, and the
  real Crop Verification and Controls pages. Hermetic endpoint tests.
- **B2 — Annotation page.** Replace the `/annotation` stub with a two-tab page: a **Run** tab carrying
  the parent spec's `propose.py` settings/progress/results contract, and a **Gold set** tab carrying a
  port of the standalone `reports/annotation/gold_set/annotate.html` tool in dashboard tokens.
  B2 also adds the two durability endpoints in §3 for gold-set progress.

**Retained and untouched:** the standalone `/gold` static mount (`dashboard/app.py`) and the files in
`reports/annotation/gold_set/`. The owner is actively annotating at
`http://127.0.0.1:8766/reports/annotation/gold_set/annotate.html`; implementation of this spec must not
restart, stop, modify, or otherwise interfere with that server, its files, or the browser's existing
`localStorage`. All work is additive and lands in the dashboard at `127.0.0.1:8123`.

**Out of scope, unchanged:** Plan C (single-image inference, export, their four endpoints and pages),
self-hosted fonts (blocked on assets; the reported system-stack deviation stands), and the five legacy
failures in `tests/test_dashboard_ui_contract.py` (owner elected to leave them).

---

## 2. Backend modules

### 2.1 `dashboard/settings.py`

- Allowlisted settings store at `dashboard/settings.json` — a dashboard-local store. It must never
  rewrite `config.py`, CLI configs, or any file outside that path.
- Workflows: `crop-verification`, `annotation`, `classifier`, `inference`. Unknown workflow → 400.
- Fields are allowlisted per workflow and validated against explicit choices derived from `config.py`
  and the real CLI flags. Defaults come from config, never from the client. Unknown field → 400.
- `GET` is read-only and returns only allowlisted fields. The read-only
  `GET /api/settings/classifier` added in the Plan A drift fix migrates here with its response shape
  and allowlist preserved (`score_files`, `curve_files`, `metric_columns`, `baseline_label`).

### 2.2 `dashboard/workflows.py`

- Server-side registry mapping action names to argv builders. The client sends an action name and
  allowlisted option values only — never a command, path outside the allowlist, or shell fragment.
- `preview` returns the exact resolved argv, the guardrail checks, and a SHA-256 of the request.
- `execute` requires the matching hash **and** `confirm: true`; hash mismatch or missing confirm fails
  closed. The GPU-owner guard from `dashboard/app.py` is reused for anything that can touch the GPU box.
- Audit events are appended for preview, refusal, and execution.
- Blocking work runs via `asyncio.to_thread`; there is no SSH on the request path.

### 2.3 `dashboard/annotation_progress.py` (B2, new)

Durable store for the gold-set annotation state, required because the standalone tool keeps its state
only in a single browser `localStorage` key and that state became unreachable in practice.

- File: `dashboard/annotation_gold.json`, inside the repo-rooted `dashboard/` allowlisted subtree.
  It is runtime data, excluded from commits; the implementation adds an ignore rule.
- Payload schema: `{ schema: 1, saved_at: <ISO-8601 UTC>, frames: { <frame id>: { boxes: [...],
  none: {<class>: bool}, done: bool } } }`. Anything else is refused with 400 before touching disk.
- Writes are atomic: serialise to a temp file in the same directory, then `os.replace`. Keep the last
  five prior versions in `dashboard/annotation_gold.backups/` so a bad write is recoverable.
- Load returns `{status: "not_found"}` when no store exists. Never invent or reconstruct rows.

---

## 3. Endpoint surface

The four §7.1 endpoints, plus two additive B2 endpoints for durability:

| Method + path | Purpose | Backing |
|---|---|---|
| `GET /api/settings/{workflow}` | Read allowlisted settings | `settings.py` |
| `POST /api/settings/{workflow}` | Validate and persist allowlisted fields | `settings.py` |
| `POST /api/workflows/{name}/preview` | Echo exact argv, checks and SHA-256 | `workflows.py` |
| `POST /api/workflows/{name}/execute` | Run after hash match and `confirm: true` | `workflows.py` |
| `GET /api/annotation/gold/progress` | Read the durable gold-set state, or `not_found` | `annotation_progress.py` |
| `POST /api/annotation/gold/progress` | Schema-validate and atomically persist state with backups | `annotation_progress.py` |

`GET /api/settings/classifier` (committed in Plan A) is preserved as a read-only specialisation of the
first row. The two new endpoints inherit the full §7.2 contract: allowlisted path under `dashboard/`,
no client-supplied destination, schema refusal with 400, audit event on write.

---

## 4. Safety contract (inherited from parent §7.2, binding)

- No client-supplied commands. Path options resolve under repo-rooted allowlisted subtrees
  (`Datasets/`, `reports/`, `configs/`, `dashboard/`); traversal and absolute client paths refused with
  400 before filesystem access.
- Value allowlists for URL, model, class, stage, gate, prompt mode, box rule, discriminator wording.
- Preview → hash + `confirm: true` → execute; GPU-owner guard reused; audit on preview/refusal/execute.
- Inference honesty: no fabricated values; unmeasured fields `null` with `status: not_measured`;
  a failed backend shows a state chip, never a plausible answer. Verdict chips stay neutral with shape.
- Existing API contracts and fail-closed behaviour are unchanged.

---

## 5. Pages

### 5.1 Crop Verification (`crop_verification.js`)

Settings column mapped one-to-one to real `verify_crops.py` flags: annotations path, crops directory,
vLLM URL, model, classes (multi-select from `config.CLASSES`), strict/lenient, prompt template,
manifest, limit, output name. Preview → confirm echoes exact argv, allowlist checks and SHA-256.
Results column: per-crop verdict table, agreement rate, prompt SHA-256, provenance, and in-flight state.
The browser never fetches an arbitrary image path — only server-rooted, allowlisted paths.

### 5.2 Controls (`controls.js`)

Stage selection, allowlisted actions from `dashboard/actions.py` `COMMANDS` (`launch_gpu`,
`release_gpu`, `gpu_status`, `start_annotate`, `stop_annotate`, `cancel`, `resume_last_frame`;
`open_gate` display-only), preview → confirm modal echoing the exact command, one-shot GPU refresh,
gate paths (display-only), and the audit trail. No new action capability is introduced.

### 5.3 Annotation (`annotation.js`, two tabs inside `.canvas`)

- **Run tab:** parent §4 contract — `propose.py` settings (dataset, frames/explicit images, workers,
  tile size, overlap, upscale, resample, max tokens, discriminator wording, box rule, box expand,
  selection arguments), preview → confirm run, live proposal progress, and the resulting box/label
  rows with coordinates, label, prompt and discriminator hashes.
- **Gold set tab:** the ported standalone tool in dashboard tokens — frame list (30 frames: 15 shared
  + 15 person, 3 classes), image viewport with pan/zoom and box draw/move/resize, class buttons and
  **None** meaning *verified absent*, and the existing Export / Import progress controls. The shell
  shows a progress chip from the current state.
- Both tabs fetch only their §4 endpoints; the shell keeps the single SSE connection.

---

## 6. Gold-set durability (owner requirement)

The failure mode to prevent: state existed only in `localStorage["gold_annotation_v1"]` for one origin
(`127.0.0.1:8766`). When that server stopped, opening the tool on another origin (`127.0.0.1:8123`)
showed an empty tool, and there was no server-side copy. The owner requires that this not recur.

1. **Dual write.** Every `save()` in the ported tool writes both the browser key and a debounced
   (500 ms) `POST /api/annotation/gold/progress`. A failed POST surfaces a visible warning chip; the
   UI must never claim "saved" on a failed server write. The browser copy remains a cache until the
   POST succeeds.
2. **Load precedence.** On tab load, compare `saved_at`: the newer copy wins, with the server winning
   on a tie. If the browser copy is newer (a prior POST failed), show it and immediately POST it. If
   the server reports `not_found`, fall back to the browser copy. While the GET is pending, show the
   browser copy but do not label the state "saved".
3. **Backups and atomicity.** Per §2.3 — atomic replace and five rolling backups.
4. **Manual export unchanged.** The browser-downloaded `gold_annotation.json` remains supported and
   is the portable escape hatch.
5. **Opt-in migration.** Existing standalone progress is migrated by the owner exporting from the
   8766 tool and clicking **Import progress** in the dashboard tab. There is no automatic cross-origin
   read and no change to the running standalone session.
6. **No interference.** This spec's implementation never stops, restarts, rewrites, or clears the
   standalone server, its files, or its browser storage.

---

## 7. Data flow, honesty and UI checks

- Shell owns the single `EventSource('/api/stream')`; each page fetches only its own endpoints.
- Settings `POST` and workflow `execute` happen only through preview → hash match → `confirm: true`.
- Unmeasured fields render `null` with `status: not_measured`; no plausible invented numbers.
- New UI tests assert rendered behaviour (tab switching, controls present, canvas containment,
  warning chip on failed save), not source strings. The source-string tests that let earlier drift
  through are not extended.
- Hermetic pytest only: unknown workflow/action/format refusal, path-traversal refusal, preview-hash
  and confirm enforcement, GPU-guard reuse, audit events, durability schema refusal and backup
  rotation. Subprocesses and HTTP are mocked; no real GPU, SSH, network, or browser-profile writes.

---

## 8. Verification gate

1. `python -m pytest tests -q -k dashboard`, then `python -m pytest tests -q` (five known legacy
   failures remain by owner decision; no new failures).
2. `node --check` on `js/shell.js` and every `js/pages/*.js`.
3. Contrast check for both token sets; every state marker has a distinct shape.
4. Browser check: ten routes × two themes, plus new Gold set tab assertions; wait on rendered
   selectors, never `networkidle`.
5. Durability tests: failed POST shows the warning; atomic rewrite leaves a readable backup; invalid
   schema refused with 400 and no file write.

---

## 9. Risks and trade-offs

- Two persistence layers (browser cache + server store) need a clear precedence rule (§6.2) to avoid
  overwriting newer server state with a stale cache.
- The autosave file is dashboard-local runtime data, not a database; five backups are a pragmatic
  recovery floor, not a full audit log.
- Porting the standalone tool is the largest B2 task; its proven box-drawing and export logic is
  retained rather than re-invented.
- The standalone 8766 server remains a separate origin until the owner chooses to retire it; the
  dashboard tab is the canonical future home but is not forced on the current workflow.

---

## 10. Next step

After the owner reviews this file, invoke `writing-plans` to produce the B1 and B2 implementation plans.
No product code, no `frontend-design`, no push/PR until those plans exist and are approved.

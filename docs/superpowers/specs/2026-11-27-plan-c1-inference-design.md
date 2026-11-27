# Plan C1 — Single-image Inference page

**Date:** 2026-11-27
**Owner approval:** architecture, components, data flow, error handling and test strategy approved in
brainstorming; build order, backend approach and persistence decisions recorded below.
**Parent specs (binding):** `docs/superpowers/specs/2026-11-26-dashboard-redesign-design.md`
(§4 page contract, §7.1 endpoint surface, §7.2 safety contract) and
`docs/superpowers/specs/2026-11-27-plan-b-workflows-and-annotation-design.md` (§1: Plan C is
explicitly out of Plan B scope).
**Branch:** `main`. No push, no PR. Named `git add`/`git commit -- <path>` only.

---

## 1. Scope and decomposition

Plan C is the third and final part of the dashboard redesign: two independent pages,
**05 Single-image Inference** and **08 Export**, with separate backend modules. This spec covers
only **C1 — Inference**. Export is a separate follow-up spec/plan.

Decisions made with the owner during brainstorming:

| Decision | Choice | Reason |
|---|---|---|
| Build order | Inference first | It produces the infer events that Export will later read. |
| VLM calls | Real adapter to the configured endpoint; every test mocks HTTP | The parent spec requires real ad-hoc inference; live verification waits until the GPU box is confirmed reachable. |
| Result persistence | Reuse `dashboard/events.jsonl` via `append_event` | No new store; Export can filter `infer` events later. |
| Backend shape | Thin endpoints + one shared adapter module | Keeps existing contracts byte-compatible and tests hermetic. |

**In scope:** `dashboard/inference.py`, the `inference` block of `dashboard/settings.py`,
`dashboard/static/inference.html`, `dashboard/static/js/pages/inference.js`, the `/inference` row of
`tests/dashboard_browser_check.py`, and new hermetic tests.

**Out of scope, unchanged:** `dashboard/exporters.py`, `/export`, every existing endpoint and its
fail-closed semantics, the `/gold` static mount, `reports/annotation/gold_set/*`, both servers
(8123, 8766), the owner's browser localStorage, and all owner/deferred UI work (§7).

---

## 2. Requirements

1. The `/inference` page renders two tabs — **Crop** and **Full image** — with a settings column
   and a results column, replacing the current `future-panel` placeholder.
2. **Crop tab:** choose a server-rooted crop image, one allowlisted class, strict or lenient prompt,
   and an optional detector score. The VLM returns validity (`good`/`bad`), predicted class,
   confidence and reason (the `scripts/test_one_crop.py` contract).
3. **Full-image tab:** choose a server-rooted image, one/several/all allowlisted classes, box rule
   and discriminator wording. The VLM returns `bbox_2d` + label rows and optional per-box crops
   (the `scripts/annotation/propose.py` single-image form).
4. Every result carries model, endpoint and prompt/discriminator SHA-256 provenance. Verdicts use a
   neutral chip with check/cross shape and the words `GOOD`/`BAD` — never emerald/rose (§5.2).
5. No fabricated measurement: an unreachable/failed backend yields `null` fields with
   `status: not_measured` and a state chip, never a plausible answer.
6. No new automatic work: inference runs only on an explicit operator action; no polling, no
   background runs, no SSH, no GPU launch/release.

---

## 3. Architecture

### 3.1 `dashboard/inference.py` (new)

- `POST /api/infer/crop` and `POST /api/infer/full`.
- Request shape: `{"options": {…allowlisted fields…}, "confirm": true}`. The page computes and
  displays a preview first; the server refuses (400) unless `confirm` is exactly `true`. No separate
  preview endpoint is added — the parent §7.1 lists only these two inference endpoints.
- Both handlers:
  1. validate `options` through `settings.effective("inference", options)` — unknown keys, unknown
     values and non-allowlisted paths raise `ValueError` → 400;
  2. resolve image paths with `settings.resolve_path()` (repo-rooted allowlisted subtrees only);
  3. compute prompt/discriminator SHA-256 from the server-side wording, never from client text;
  4. call the OpenAI-compatible vLLM endpoint in `asyncio.to_thread` with a short timeout;
  5. parse the reply into structured rows, attach provenance, append exactly one `infer` event to
     `dashboard/events.jsonl` with `append_event`, and return the response.
- A shared adapter owns the HTTP client and the response parser. Both tabs use it; neither tab
  embeds a second client.

### 3.2 `dashboard/settings.py` (extend the existing `inference` workflow)

Existing keys `image`, `model`, `max_tokens` stay. Add, all from existing config-derived allowlists:

| Field | Kind | Default | Allowlist |
|---|---|---|---|
| `image` | path | `""` | `settings.ALLOWED_ROOTS` |
| `vllm_url` | choice | `VLLM_URLS[0]` | `VLLM_URLS` (derived from `config.SERVER_URL + "/v1"`) |
| `model` | choice | `MODELS[0]` | `MODELS` |
| `classes` | list | `config.CLASSES` | `config.CLASSES` |
| `prompt_mode` | choice | `"strict"` | `PROMPT_MODES` |
| `score` | float, nullable | `null` | 0.0–1.0 |
| `box_rule` | choice | `"whole"` | `BOX_RULES` |
| `discriminators` | choice | `"sharpened"` | `DISCRIMINATORS` |
| `max_tokens` | int | 512 | 1–100000 |

No client-supplied URL, command, model name or class is ever accepted without an allowlist hit.
`save_crops` is a request-only option handled by `/api/infer/full`; it is not a persisted setting.

### 3.3 Frontend

- `dashboard/static/inference.html`: real content in `<div id="page-panels">`; page id
  `inference-panel`; loads `js/pages/inference.js` after `js/shell.js`. The `future-panel` text is
  removed.
- `dashboard/static/js/pages/inference.js`: two tabs via the established `annot-tab` pattern;
  settings/results split using existing CSS (`.settings-results`, `.chip`, `.empty-state`);
  an in-page preview listing resolved inputs and prompt hash; Run disabled until `confirm` is
  checked; results rendered with `Dash.chip` and `GOOD`/`BAD` shapes; infer history read from
  `/api/events` and filtered client-side to `action === "infer"`. No iframe.
- `tests/dashboard_browser_check.py`: the `/inference` row changes from `future-panel` /
  "planned for a later" to `inference-panel` / `crop` (case-insensitive; the Crop tab label is
  rendered in that panel). This is the one deliberate change to that harness; it supersedes the
  Plan B "byte-identical" rule for this page only. No other row or assertion changes.

---

## 4. Contracts

### 4.1 `POST /api/infer/crop`

- options: `image`, `vllm_url`, `model`, `classes` (exactly one), `prompt_mode`, `score`, `max_tokens`.
- response:
  `{"status": "ok"|"backend_error", "rows": [{"validity", "predicted_class", "confidence", "reason",
  "status", "model", "endpoint", "prompt_sha256"}], "warning": null|string}`.

### 4.2 `POST /api/infer/full`

- options: `image`, `vllm_url`, `model`, `classes` (1..all), `box_rule`, `discriminators`,
  `max_tokens`, `save_crops` (bool, default false).
- response: same envelope; rows carry `bbox_2d`, `label`, `status` and full provenance. Optional crops
  are written only under `reports/annotation/inference_crops/` and returned as repo-relative paths.

### 4.3 Events

One `infer` event per executed request: `{"action": "infer", "target": "crop"|"full", "status",
"model", "endpoint", "prompt_sha256", "rows": <count>}`. Refusals append a `workflow_execute`-style
refusal event via the existing event helper.

---

## 5. Data flow, errors and testing

**Flow:** operator selects inputs → page previews resolved values and prompt SHA → explicit Run
sends `confirm: true` → server re-validates and resolves paths → one vLLM call in a worker thread →
structured rows with provenance → result chips + one audit event.

**Errors:** unknown field/value/path escape → 400 and a refusal event; backend down, timeout or bad
JSON → `status: backend_error`, unmeasured fields `null` with `status: not_measured`, a state chip;
never a plausible verdict. All blocking I/O stays off the ASGI event loop.

**Tests (hermetic):** `TestClient` endpoint tests for allowlist refusal, path traversal refusal,
provenance on every row, backend-failure chips, and exactly-one event append; HTTP adapter mocked —
no real network, GPU, SSH, browser profile or server writes. Page-module source-contract tests,
`node --check`, and the updated browser check over loopback 8123 only. Live verification against the
real GPU box is deferred until the owner confirms it is reachable.

---

## 6. Hard rules carried forward

Named `git add`/`git commit -- <path>` only; no `-A`, `.`, `-a`, `-am`; no push/PR/force. Never
start, stop or modify the servers on 8123 or 8766. No automatic cross-origin reads. Do not touch
owner files, `reports/annotation/gold_set/*`, CONTEXT.md, CLAUDE.md, docs/agents/*, chapter/report
markdown, `.planning/*`, `.scratch/*`, or localStorage. The five legacy
`tests/test_dashboard_ui_contract.py` failures remain owner-accepted. Do not use frontend-design.

---

## 7. Deferred owner requirements (recorded, NOT in this spec)

The owner restated two requirements on 2026-11-27 and explicitly said not to implement them now:

1. **The annotate page must be a full version, not an inline iframe version.** The dashboard
   currently contains no iframe, so "full version" needs clarification before any future work. The
   shipped B2 gold-set tab is a ported page module (historical brainstorm option B); options A/C
   were iframe-based. Recorded verbatim; no change here.
2. **The sidebar must support hide/collapse/show and mouse click-and-drag resizing.** New UI
   capability; not part of Plan C1.

Both are logged in the task-observer observation log and the Plan C tracker. They are scope
boundaries, not defects in this work.

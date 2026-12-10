# Slice 6 - Workflow forms: Full-image Annotation, Crop Verification, Single-image Inference

Slice 6 of `docs/dashboard-ux-review.md` §11 (item 6: "Forms (Annotation, Crop
Verification, Inference) with 3 visible decisions + Advanced"), implementing
§2 pages 03/04/05 and §5.5. Branch `feat/whole-frame-auto-annotation`, HEAD
`4109a2e`. Slices 1 (shell, GPU strip, Compute), 2 (Overview), 3 (Progress),
4 (Compute detail) and 5 (Runs) are accepted at HEAD and are not redone.

## The problem being solved

The review measured three forms as dumps of backend internals:

| Page | Measured today | Why it fails the user |
|---|---|---|
| Crop Verification | 10 ungrouped fields; results read `NO RUN`, `Agreement rate: null status: not_measured`, `Prompt SHA-256: null`, `Provenance: not_measured` | No grouping, units, defaults or help; the results column is 100% placeholder text; `output (allowlisted path)` leaks a security concept into a label |
| Full-image Annotation | 13 ungrouped fields; zero defaults; a raw AUDIT TAIL table on the page | The title says Annotation but the action is `propose.py`; the audit log is surface, not history |
| Single-image Inference | 6 fields, empty result table, typed path only | No image is ever shown; no way to know what will be sent; history is a raw table |

## The design rule

Each form answers one question - *"what will I run, and what will it touch?"* -
in this order:

1. **Three decisions that matter**, grouped, with a one-line plain-language
   help each, the real default shown and explained, and a unit on every number.
2. **What will run**, in plain words, built from the existing preview payload
   before the confirm step. The exact argv and the allowlist checks stay
   available behind a disclosure (they are evidence, not the surface).
3. **A result panel** that is never a placeholder: either a teaching empty
   state (what this result is, why it is empty, the one action that fills it)
   or a real summary of the last/fresh result with links to what exists.

The two-step **preview → confirm** safety pattern is kept exactly: preview still
creates the server-side SHA-256 record, confirm still requires that record, and
the server still re-validates the hash before executing. No backend action
semantics change.

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Server-built form model (`dashboard/forms.py`) | add | all | The client-side `FIELDS`/`LABELS` maps and ad-hoc rendering in each page module |
| B | Three grouped decisions per form, each with legend + one-line help | change | "What do I actually have to decide?" | 10-13 flat `<label>control</label>` dumps |
| C | "Advanced" disclosure, collapsed, grouped | add | "Where did the other settings go?" | Every field visible at once |
| D | Defaults shown and explained, tagged only when the effective value *is* the real default | add | "What happens if I touch nothing?" | Zero defaults; empty inputs with no meaning |
| E | Units on every numeric field, from the real CLI semantics | add | "20 what? 0.2 of what?" | Bare numbers (`frames`, `size`, `overlap`, `limit`, ...) |
| F | Plain-language labels, no allowlist jargon | change | "What is this field?" | `output (allowlisted path)`, `manifest`, `vLLM URL`, snake_case |
| G | "What will run" summary from the preview payload, in plain words | add | "What am I about to start?" | A raw argv blob as the only description |
| H | Exact argv + allowlist checks behind a disclosure | change | "Can I check the details?" | Arguments as the primary surface; checks as a JSON dump |
| I | Two-step preview → confirm kept | unchanged | "Can I stop before it runs?" | - (preserved exactly) |
| J | Result panel: teaching empty state or real last/fresh result | change | "What did it produce?" | `NO RUN`, `null`, `not_measured`, an empty table with headers |
| K | Last-result summary with links to outputs the dashboard can actually serve | add | "Where did the last run leave its files?" | Nothing; the output path was buried in the form |
| L | History behind a disclosure (annotation audit tail), clickable inference rows | change | "What happened before?" | The raw audit table on the Annotation surface |
| M | Inference input image preview when an existing mount can serve the path | add | "Is this the image I meant?" | A typed path and no image, ever |
| N | Distinct loading / empty / error (Retry) / data states per panel | add | "Is it broken or just empty?" | An eternal `Loading ...` / a silent blank |
| O | No `null` / `not_measured` / `NaN` / `undefined` rendered in any state | change | "Can I trust what I read?" | Literal enum names printed as values |
| P | Form/result layout styles | add | all | Unstyled stacked hosts |

## Per-page decisions

### Crop Verification (`/crop-verification`)

- **Decisions:** (1) *What to verify* - annotations file + crops folder;
  (2) *Which classes* - one checkbox per allowlisted class; (3) *How strictly to
  judge* - prompt mode strict / lenient / own prompt file.
- **Advanced:** model server URL, model, prompt file (only used in file mode),
  manifest, limit, results file.
- **Result panel:** agreement as a percentage with the scored-crop count when
  the backend measured one; otherwise a teaching empty state. Per-crop rows
  print only known cells. The dataset detail stays an optional disclosure and
  only exists when a measured run returned rows.
- **Limitations:** the backend only records a verifications JSON file and a
  stdout prompt hash. No run is stored until one is executed, so the real page
  starts empty - and says so.

### Full-image Annotation (`/annotation`)

- **Decisions:** (1) *Dataset*; (2) *How many frames* (0 = every frame);
  (3) *Output file*.
- **Advanced groups:** frame selection (explicit images), tiling (tile size px,
  overlap fraction, upscale x, resample), throughput (workers, max tokens),
  detector wording (discriminators, box rule, box expand fraction).
- **Result panel:** live progress and last result as server-formatted values;
  a run summary with the output file link when the file exists; the audit tail
  moves behind a History disclosure with plain-word rows and run-report links.
- **Limitations:** the execute endpoint returns stdout/provenance, not proposal
  rows; the page never invents rows. No output path exists for control runs.

### Single-image Inference (`/inference`)

- **Decisions per mode:** crop - image, class, prompt mode; full image - image,
  classes, detector wording (box rule + discriminators).
- **Advanced:** model, detector score floor (crop), max tokens, save per-box
  crops (full).
- **What will run:** a read-only preview endpoint validates the same allowlisted
  options and returns the prompt fingerprint, the classes, the model and - when
  the path is served by an existing mount (`/Datasets`, `/gold`) - the input
  image itself. Then the existing POST sends the request.
- **History:** inference rows from the audit log are expandable and link to the
  run report. No result rows are stored per inference, so a row can only show
  what the event recorded.
- **Limitations:** images outside the mounted roots cannot be previewed; the
  page says so instead of pretending.

## Where the logic lives

`dashboard/forms.py` is the single formatting/decision module for all three
forms: labels, help, units, groups, defaults, the preview summary, the result
view, history rows and every state string. It is pure over plain dicts (the
settings payload, the preview payload, the execute record, derived runs) and is
unit-tested function by function. The page modules only build DOM from the
payload and marshal form values back; they format nothing.

## Evidence

### Files touched in this slice

New:

- `dashboard/forms.py` - the form model (labels, help, units, groups, defaults),
  the preview summary, result views, inference request summary and rows, history
  rows and last-result view; every display string on the three pages.
- `dashboard/static/js/form_ui.js` - the shared thin renderer (maps the server
  payload to DOM, marshals values back, formats nothing).
- `tests/dashboard/test_forms.py` - 49 unit tests for every pure function.
- `tests/test_dashboard_forms_endpoints.py` - 14 API contract tests.
- `tests/test_dashboard_forms_contract.py` - UI contracts for the three pages.
- `tests/dashboard_forms_check.py` - reusable Playwright evidence check.
- `docs/dashboard-forms-slice6.md` - this rationale and evidence.
- `reports/figures/dashboard-forms/` - before/after screenshots and measurements.

Modified:

- `dashboard/app.py` - `GET /api/forms/{workflow}`, `POST /api/infer/{target}/preview`,
  display-only `summary` / `view` keys on the existing preview/execute/infer
  responses, and the image mounts passed to the preview.
- `dashboard/workflows.py` - an injected `view_builder` for the preview summary
  (part of the hashed payload, so the confirmed execute still validates it).
- `dashboard/inference.py` - `validate()` extracted from `prepare()` so the
  preview reuses the exact allowlist checks without auditing or calling the model;
  `prepare()` keeps its exact behaviour and refusal audit.
- `dashboard/static/annotation.html` - the Run tab hosts; "Run propose.py" -> "Annotate".
- `dashboard/static/inference.html`, `dashboard/static/crop-verification.html` -
  load the shared renderer.
- `dashboard/static/js/pages/annotation.js` - renders the server form, preview,
  result, live progress and history; the raw audit tail and the second
  `/api/operator/job` polling path are gone.
- `dashboard/static/js/pages/crop-verification.js`, `dashboard/static/js/pages/inference.js` -
  rewritten as renderers of the server view.
- `dashboard/static/css/shell.css` - the form/result layout only (no shell or
  token restyle).
- `dashboard/README.md` - the workflow-form endpoints documented.
- `tests/test_dashboard_inference_contract.py` - the stale pre-slice-6 contract
  rewritten with equivalent-or-stronger assertions.
- `tests/dashboard_browser_check.py` - the route sweep's stale expectations for
  the three pages updated to the new surface (equivalent-or-stronger).

Deliberately untouched: `shell.js`, `operator.js`, `tokens.css`, `routes.py`,
`annotation_frames.js`, `annotation_gold.js`, the Gold tab markup, every other
page, `docs/dashboard-ux-review.md`, `.env`. Runtime state (`dashboard/events.jsonl`,
`gpu_history.jsonl`, `operator_state.json`) is not committed. The other entries in
`git status` are the session's pre-existing work and are not part of this commit.

### Method notes

- Baseline was captured on the running dashboard (port 8123) at HEAD before any
  slice-6 edit: 13 / 10 / 6 flat controls, no grouping, no Advanced, and the
  measured placeholders below.
- `/after` was captured after restarting uvicorn so the new Python modules are
  loaded (static JS/CSS need no restart).
- The chrlauncher Chromium path in the global environment is stale on this
  machine, so the check falls back to the installed ungoogled-chromium build
  (`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`),
  exactly as `tests/dashboard_browser_check.py` already does.
- Every preview/execute POST in the browser check is fulfilled in the browser
  only, with payloads built by the real `dashboard/forms.py`; nothing reaches
  the action gateway and no event is written.
- Controlled history states are built by the real `dashboard/runs.py` from
  synthetic events (the same derivation the server uses), fulfilled in the
  browser only; `/api/stream` is blocked so a live snapshot cannot overwrite a
  fixture.
- Light and dark themes were both driven; dark passed with the same counts
  (`--theme dark`, not committed as a separate figure set, following slices 3-5).

### Before / after measurements (real state, light theme)

| Measure | Annotation before | Annotation after | Crop Verification before | Crop Verification after | Inference before | Inference after |
|---|---|---|---|---|---|---|
| Visible form controls on first paint | 13 | **3** (+10 in Advanced) | 10 | **5** (+6 in Advanced) | 6 | **3** (+4 in Advanced) |
| Grouped decisions | 0 | **3** | 0 | **3** | 0 | **3** per mode |
| Advanced disclosure | none | **collapsed by default, opens** | none | **collapsed by default, opens** | none | **collapsed by default, opens** |
| Defaults shown (tagged as default) | 0 | **3** | 0 | **4** | 0 | **3** |
| Units on every visible numeric field | none | **yes** (and 6/6 after opening Advanced) | none | **yes** (1/1 after opening) | none | **yes** (2/2 after opening) |
| One-line help per decision | 0 | **3** | 0 | **3** | 0 | **3** per mode |
| `null` occurrences in page text | 0 | **0** | 2 | **0** | 1 | **0** |
| `not_measured` in page text | no | **no** | **yes** | **no** | no | **no** |
| `NO RUN` placeholder | no | **no** | **yes** | **no** | **yes** | **no** |
| Raw audit tail on the page surface | **yes** (table) | **no** (History disclosure) | - | - | - | - |
| Result panel | idle text | **teaching empty state** | placeholder column | **teaching empty state** | empty table | **teaching empty state** |
| Page height @1905x945 | 1097 | **970** | 1001 | 1065 | 945 | 1009 |
| Page height @760x900 | 2191 | **1833** | 1945 | **1915** | 1682 | 1834 |
| `scrollWidth / clientWidth` @1905x945 | 1905 / 1905 | 1905 / 1905 | 1905 / 1905 | 1905 / 1905 | 1905 / 1905 | 1905 / 1905 |
| `scrollWidth / clientWidth` @760x900 | 760 / 760 | 760 / 760 | 760 / 760 | 760 / 760 | 760 / 760 | 760 / 760 |
| Horizontal overflow | none | none | none | none | none | none |
| Minimum measured text contrast (light) | 16.34 | **6.93** | 13.80 | **6.44** | 16.34 | **6.44** |
| Minimum measured text contrast (dark) | - | **8.79** | - | **7.36** | - | **7.36** |

Reading the table: the field dump becomes three named decisions with the rest
behind a closed Advanced block; every visible numeric field now carries its real
unit, and the Advanced ones do too once opened; every page prints a default with
its meaning; the placeholder enum text is gone in every measured state. The
Annotation page got *shorter* at both widths because the audit table left the
surface. Crop Verification and Inference got slightly taller because they now
carry help lines, a teaching empty state and a History disclosure - height is
not the goal, overflow is what must not happen, and it does not. Contrast
selectors now include form labels and help text that did not exist before;
every one is still >= 4.5:1 in both themes.

### Controlled states (browser-only fixtures, real server views)

| State | Asserted rendering |
|---|---|
| Real pages (no workflow runs in the audit log) | 3 decisions, Advanced closed, defaults/help/units, teaching empty state, History teaches, 0 banned strings |
| Advanced opened | closed by default; opening reveals the grouped settings; every revealed numeric field has its unit |
| Preview -> confirm, all three pages | confirm disabled before preview; the preview shows a plain-word headline + facts (and for inference the input image from `/Datasets`, the prompt fingerprint and the prompt text); confirm sends the previewed payload (`preview_sha256` for workflows, `confirm: true` for inference); the fresh result renders server text |
| History (controlled runs) | Annotation's History disclosure opens to run rows; Inference rows expand to the recorded event detail and a run-report link; Crop Verification's history appears after a run |
| Error / retry | Aborting `/api/forms/{workflow}` shows a plain error with Retry; Retry recovers against the real server; no console errors after recovery |

### Screenshots

- Before: `reports/figures/dashboard-forms/before/before-{annotation,crop-verification,inference}-{desktop,narrow}.png`
  and `before-measurements.json`
- After: `reports/figures/dashboard-forms/after/after-{annotation,crop-verification,inference}-{desktop,narrow}.png`,
  `after-state-{annotation,crop-verification,inference}-run-desktop.png`,
  `after-state-history-{annotation,inference}-desktop.png` and `after-measurements.json`
- Dark theme verification (not committed): `reports/figures/dashboard-forms/after-dark/`

### Test output

```
python -m pytest tests -k dashboard -q
711 passed, 1 skipped, 1131 deselected, 1 warning in 11.61s

python -m pytest tests/dashboard -q
323 passed, 1 skipped, 1 warning in 4.25s

python -m pytest tests -q
1839 passed, 4 skipped, 2 warnings in 130.28s (0:02:10)
```

```
python tests/dashboard_forms_check.py --label after --expect-slice6
[after/annotation/desktop] status=200 overflow=False w=1905/1905 h=970 decisions=3 advanced=0(before-open) defaults=3 units=1/1 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after/annotation/narrow] status=200 overflow=False w=760/760 h=1833 decisions=3 advanced=0(before-open) defaults=3 units=1/1 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after/crop-verification/desktop] status=200 overflow=False w=1905/1905 h=1065 decisions=3 advanced=0(before-open) defaults=4 units=0/0 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after/crop-verification/narrow] status=200 overflow=False w=760/760 h=1915 decisions=3 advanced=0(before-open) defaults=4 units=0/0 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after/inference/desktop] status=200 overflow=False w=1905/1905 h=1009 decisions=3 advanced=0(before-open) defaults=3 units=0/0 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after/inference/narrow] status=200 overflow=False w=760/760 h=1834 decisions=3 advanced=0(before-open) defaults=3 units=0/0 teaching=1 banned={'null': 0, 'not_measured': False, 'NaN': False, 'undefined': False, 'NO_RUN': False}
[after] annotation preview->confirm OK: 'Annotate 20 frames of ds with the vision model.', 12 facts
[after] annotation error/retry OK: failure teaches, Retry recovers from the real server
[after] annotation history OK
[after] crop-verification preview->confirm OK: 'Verify telehandler crops against the model.', 7 facts
[after] crop-verification error/retry OK: failure teaches, Retry recovers from the real server
[after] crop-verification history OK
[after] inference preview->confirm OK: 'Ask the model to judge this crop.', 5 facts
[after] inference error/retry OK: failure teaches, Retry recovers from the real server
[after] inference history OK
wrote reports\figures\dashboard-forms\after\after-measurements.json
```

```
python tests/dashboard_browser_check.py --routes-only
...
checking route /controls
browser check OK: 12 routes x 2 themes
```

### Decisions made against the data (reported, not silently dropped)

- **Inference had no preview machinery.** To satisfy "what will run before the
  confirm step" without formatting in JS, `POST /api/infer/{target}/preview` was
  added: it runs the *same* allowlist validation as the request (extracted as
  `inference.validate`, reused by `prepare`), never calls the model and writes
  no audit row. The actual send remains the existing confirmed POST.
- **The input image can only be shown where an existing mount serves it**
  (`/Datasets`, the gold-set folder). `forms.image_preview` checks the path
  against the real mounts and the server's file check; every other path gets a
  note instead of a broken image or a new file-serving endpoint.
- **Inference history rows can only show what the log records.** No result rows
  are stored per inference, so an expanded row shows model, server, target, row
  count, prompt fingerprint, status/reason and the run-report link.
- **No output link is invented.** Last-run links are the run report plus the
  artifacts the run named and that still exist, served by the existing
  `/api/runs/{id}/artifacts/{artifact}` endpoint. Annotation control runs and
  inference do not name an output file, so those rows say so.
- **`frames = 0` means every frame**, `limit = 0` means no limit, `overlap` and
  `expand` are fractions - the units come from the real `propose.py` /
  `verify_crops.py` semantics, not from decoration.
- **"Default" means the effective value equals the built-in default.** A saved
  setting that happens to equal the default cannot be told apart from an
  untouched one, so it is labelled default too; no other default is claimed.
- **Inference crop class is one select, not a multi-select.** The backend always
  required exactly one class for crop inference; the form now says so instead of
  letting the user pick several and be refused.
- **`vllm_url` is now editable in Advanced for inference.** It was always in the
  allowlist but had no control; exposing it loses nothing.
- **The annotation page no longer polls `/api/operator/job` separately.** The
  SSE progress view already carries the server-formatted live values, and the
  review flagged duplicate data paths. The Gold tab is untouched.
- **Crop Verification and Inference are slightly taller at 1905×945** (1001 ->
  1065 and 945 -> 1009): help lines, the teaching result and the History
  disclosure cost height. Nothing overflows at either width.

### Acceptance checklist

- [x] Three (at most) visible decisions per form, grouped, each with a one-line plain-language help.
- [x] Every other allowlisted setting under a collapsed, grouped Advanced disclosure - nothing removed.
- [x] Real defaults shown and explained; UI-only values are never presented as backend defaults.
- [x] Units on every numeric field (visible and Advanced), from the real CLI semantics.
- [x] Plain-language labels; `output (allowlisted path)` is now "Results file" with the allowlist still enforced server-side.
- [x] What-will-run summary in plain words from the preview payload; exact argv/checks behind a disclosure.
- [x] Two-step preview -> confirm preserved (same endpoints, same SHA-256 re-validation; summary is inside the hashed payload and a tampered summary is refused).
- [x] Results panels: no `null` / `not_measured` / `NO RUN`; teaching empty state or real last/fresh result with artifact links where they exist.
- [x] Annotation audit tail moved behind a History disclosure.
- [x] Inference: form first, image preview when servable, expandable history rows.
- [x] Distinct loading / empty / error (Retry) / data states on every page.
- [x] Pure logic in `dashboard/forms.py`, fully unit-tested; the renderers format nothing.
- [x] Both required pytest gates green (711 passed / 323 passed); full suite green (1839 passed).
- [x] Real-browser DOM assertions at 1905×945 and 760×900: no horizontal overflow, key-text contrast >= 4.5:1, no banned strings, both themes.
- [x] The 12-route x 2-theme sweep of untouched routes passes.

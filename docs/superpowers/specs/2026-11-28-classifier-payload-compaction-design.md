# Classifier payload compaction — design

**Date:** 2026-11-28
**Owner approval:** Approach A ("Normalize + cap curves") selected 2026-11-28; the larger shell,
workflow, results-tab and classifier-table requests were captured separately in
`docs/handoffs/2026-11-28-dashboard-shell-and-results-requirements.md` and are explicitly out of scope.
**Branch:** `main`. Named `git add` / `git commit -- <path>` only. No push, PR, force or stash.

---

## 1. Problem and evidence

- `GET /api/classifier` returns **89,767,036 bytes**. `pr_curves` alone is **82,218,486 bytes** of
  that response, measured with the server's compact JSON separators. (An earlier estimate using
  `json.dumps` defaults was inflated by added whitespace and was discarded.)
- There are **141 curves** holding **1,338,786 points**; median 11,684 points per curve, maximum
  16,131. A 200-point cap keeps **26,498 points (1.98%)**, taking the response to roughly **9 MB** —
  the remaining ~7.5 MB is scored/aggregated rows, which this spec does not touch.
- Both classifier pages render, but only after **13.4–14.1 s** in both themes: the network fetch
  itself is 13.0–13.7 s. The dashboard browser harness waits 15 s, so cold runs show
  `Loading results…` / `Loading analysis…`. This is why the pages looked empty even though the
  classification had completed.
- Classification **has** run: `reports/model_comparison/excavator/results.json` (89,714,029 bytes,
  2026-11-27) has `status: complete`, 141 scored rows (117 primary, 24 secondary),
  `source_sha256: 4c969221…`.
- The real `pr_curves` payload is a **list of `{precision, recall, threshold}` objects**, while
  `dashboard/static/js/pages/analysis.js:23` reads `entry.payload.points`. Consequently the Analysis
  page prints `no chart data recorded` despite the curves existing. The fixtures in
  `tests/test_dashboard_classifier.py` already use the `{points: [...]}` shape, so the code and its
  tests agree with each other and disagree with the real data.

### Out-of-band finding (fixed by the approved server restart)

`POST /api/export/preview` returns **404** on the live server. PID 8808 was started 2026-11-27
11:27 with `python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123`, before the Plan C2
routes were committed on 2026-11-28. Static files are read from disk and are current; the in-memory
API is stale. One restart with the same command is approved and will be performed after the code
change so both fixes load together.

---

## 2. Scope

**In scope:** `dashboard/classifier.py` (new private helper + one use in `classifier_payload`),
`tests/test_dashboard_classifier.py` (additive hermetic tests), one approved restart of the 8123
server, browser verification.

**Out of scope:** every page module (`results.js`, `analysis.js`, `shell.js`, all HTML),
`dashboard/app.py`, `dashboard/exporters.py`, the dashboard browser harness and its 15 s timeout,
`reports/model_comparison/excavator/results.json` and all result data, classifier engine scripts,
the deferred sidebar/annotate-page requirements, and the new shell/workflow/results requirements in
the handoff doc. No cross-origin reads, no localStorage writes, no GPU/SSH/network-to-remote calls.

---

## 3. Requirements

1. In `classifier_payload`, a **bare-list** `pr_curves` payload (the real data shape) is normalized
   to `{"points": [[precision, recall], ...]}` — the shape `analysis.js` and the existing tests
   expect. A payload that is already a dict with a `points` list keeps its shape and values unchanged
   (only an oversized point list may be capped), so the verbatim assertions at
   `tests/test_dashboard_classifier.py:445-449`, `:474-475` and `:498` remain valid.
2. Curves with more than **200** points are reduced deterministically: keep the first and last
   points and sample `round(i * (n - 1) / 199)` for `i` in `0..199`. Curves with 200 or fewer points
   are unchanged in order and value (small fixtures stay byte-identical).
3. A bare-list payload accepts point objects with `precision`/`recall` and `[precision, recall]`
   pairs; non-numeric or malformed points are skipped (they are never counted toward the 200-point
   cap). A payload that is neither a list nor a dict with a `points` list is preserved verbatim —
   the existing `"not-a-list"` fixture is honest malformed data, and `analysis.js` treats it as no
   chart data. No exception escapes the helper.
4. No exception escapes the helper; other `CHART_FIELDS` (`confusion_matrices`, `latency`, `vram`)
   and all other payload fields are untouched.
5. `GET /api/classifier` drops to roughly 9 MB and both classifier pages render in under 2 s in a
   fresh browser context. No test or harness assertion is weakened to achieve this.
6. Add hermetic tests in `tests/test_dashboard_classifier.py` for list-shape normalisation, the
   200-point cap (first/last preserved, deterministic spacing), small payloads unchanged, and
   malformed points. All pre-existing tests pass unmodified.

---

## 4. Architecture and data flow

```
results.json -> load_results() -> normalise_chart_data()
             -> _compact_curve_payload()   [pr_curves only]
             -> classifier_payload() -> /api/classifier -> results.js / analysis.js / exporters
```

The helper is private to `dashboard/classifier.py`, has one input (`payload`), one output (dict),
and depends on nothing outside the stdlib. `classifier_payload` applies it only to the `pr_curves`
field after `normalise_chart_data`, so `source_sha256` (computed from the raw file bytes in
`load_results`) and all scored rows remain unaffected.

---

## 5. Error handling and honesty

- A curve whose points cannot be parsed yields an empty `points` list — never invented values and
  never a fabricated curve.
- The full PR-curve data remains in the source file; compaction is a presentation-layer reduction,
  not a mutation of results.json or of any metric.
- If the 8123 restart fails or the port is not listening, stop and report; do not start a second
  server or modify the existing process configuration.

---

## 6. Verification gate

1. `python -m pytest tests/test_dashboard_classifier.py -q` — all pass, including new cases.
2. `python -m pytest -k dashboard tests -q` — only the five owner-accepted legacy failures in
   `tests/test_dashboard_ui_contract.py`; no new failures.
3. `node --check` is unaffected (no JS change).
4. Restart 8123 once with the recorded command; verify `GET /api/classifier` is ~2 MB and
   `POST /api/export/preview` returns 200 with a 64-hex hash and writes no file.
5. Browser check: all 10 routes × 2 themes render with no console errors; confirm the two classifier
   pages now render in a few seconds and that Analysis shows PR-curve tiles.
6. Confirm no forbidden file changed, no push/PR/force, and the owner's uncommitted work untouched.

---

## 7. Deferred / not in this spec

The sidebar widening/collapse, icon theme toggle, four-workflow model, per-workflow results tabs,
merged classifier table with run version, selectable chart views and model selector are recorded in
the 2026-11-28 handoff and require their own design and plan. The annotate-page "full version, not
an inline iframe version" item remains deferred and ambiguous.

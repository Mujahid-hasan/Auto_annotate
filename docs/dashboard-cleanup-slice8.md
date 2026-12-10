# Slice 8 - Cleanup: dead files, the /api/state probe, favicon, one formatting layer

Slice 8 (the final slice) of `docs/dashboard-ux-review.md` §11 (item 8:
"Cleanup: delete dead files, fix `/api/state` probe, favicon, formatting layer"),
implementing §8 (code review), §9 item 1 and §11 item 8. Branch
`feat/whole-frame-auto-annotation`. Slices 1-7 are accepted at HEAD and are not
redone.

## The problem being solved

The review measured four leftovers that keep costing on every page load:

| Finding | Measured today | Why it matters |
|---|---|---|
| `/api/state` latency | ~4.2 s per call when the vLLM host is unreachable (`server_snapshot` -> `urlopen(f"{url}/health", timeout=3)`; the SSE loop calls `snapshot()` every 2 s) | Every page load and every SSE tick pays the full timeout when vLLM is down |
| Dead monolith files | `static/app.js` (29,999 B) and `static/styles.css` (10,181 B), referenced by no HTML or JS | Two copies of the UI that can drift from the modules pages actually load |
| Favicon | `GET /favicon.ico` -> 404 on every route | A console error on every page load |
| Duplicated formatting | `overview.format_count/rate/eta/age` re-implement `format.fmt_count`/`fmt_eta`/`fmt_age`; `progress._rate` repeats the tok/s formatter; `_parse_ts` exists in three modules | The same number can be formatted differently on two pages |

## Element ledger

| # | Element | Add / change / remove | User question | Replaces / removes |
|---|---|---|---|---|
| A | Cached, background-refreshed server probe (`state.ServerProbe`) | change | "Is the model server up?" | A blocking 3 s HTTP probe on every snapshot |
| B | Server snapshot carries `checked_at`, `age_s`, `stale` | add | "How old is that answer?" | A bare boolean that could be arbitrarily stale |
| C | Dead monolith files deleted | remove | - | `static/app.js`, `static/styles.css` |
| D | Favicon asset referenced by every page, plus a `/favicon.ico` route | add | "Which tool is this tab?" | A 404 on every load |
| E | One formatting layer (`dashboard/format.py`): shared tok/s, axis-percent, axis-seconds and timestamp parsing; the overview duplicates deleted | change | "Why do two pages format the same number differently?" | `overview.format_*`, `progress._rate`, three `_parse_ts` copies |
| F | Tests: probe cache/age contract, `/api/state` fields, dead files gone, formatting parity | add | - | Probe behaviour with no test of its own |

## A. The probe is cached and refreshed in the background

- **Why this element:** `/api/state` is read on every page load and every SSE
  tick (2 s). The only slow part is the network probe of the vLLM `/health`
  endpoint with a 3 s timeout. An operator console must not go blind because a
  model server is down - the answer "down" is cheap to remember; re-asking it
  every two seconds is not.
- **Design:** `ServerProbe` keeps one answer per URL. A read returns the last
  answer immediately and, when the answer is older than the TTL (15 s), starts
  at most one probe on a daemon thread. The probe itself is bounded
  (`_http_ok(..., timeout=0.25)`): a hung host cannot hold a thread for long.
  Before the first answer the snapshot says `healthy: null` - it never guesses.
- **Why not "on demand only":** the status is useful on every page (the shell
  publishes the snapshot), and an on-demand-only probe would just move the
  3 s to whoever clicks. Cache + background refresh keeps the answer warm at
  the cost of one bounded probe per TTL.
- **Why not a longer timeout:** a healthy vLLM answers `/health` in
  milliseconds; 250 ms is generous for a reachable host and caps a
  black-holed one.

## B. The snapshot says how old it is

- **Why this element:** a cached answer that is not labelled is a lie of
  omission - the review's own complaint about "no timestamped samples yet ·
  updated 36.3s ago". `checked_at` (ISO), `age_s` (seconds since the check)
  and `stale` (older than the TTL) let any surface print "down, checked 42 s
  ago" instead of pretending it just checked.
- **Contract:** `healthy` stays the boolean answer (null before the first
  answer), `url` and `port` are unchanged, and the three new fields are always
  present so a consumer never has to guess.

## C. The dead monolith files

- **Why remove:** they duplicate the per-page modules and nothing loads them;
  a future reader cannot tell which copy is real. Re-verified by grep before
  deletion (only negative test assertions and historical docs mention them).
- **Test:** the files no longer exist and no HTML/JS references them, so a
  reintroduction fails the suite.

## D. Favicon

- **Why:** a 404 in every page's console is noise that hides real errors.
- **Design:** one local `static/favicon.svg` in the Editorial Grid language
  (ink square, paper glyph), linked from every page's `<head>`, plus a
  `/favicon.ico` route that serves the same image for clients that request the
  conventional path anyway. No external asset, no CDN.

## E. One formatting layer

- **Why:** `format.py` is documented as "the single source of truth for
  display strings", but Overview re-implemented four of its functions and
  Progress re-implemented the rate formatter. Two implementations of the same
  number is exactly how `0.274161` and `0.274` end up on neighbouring pages.
- **Design:** the genuinely duplicated helpers move to (or are already in)
  `format.py` and every module imports them:
  - `overview.format_count/eta/age` delete -> `format.fmt_count/fmt_eta/fmt_age`;
  - the tok/s formatter becomes `format.fmt_tokens_per_s` (used by Overview
    and Progress);
  - the Progress axis helpers move verbatim as `format.fmt_pct_short` and
    `format.fmt_seconds` (same strings, one layer);
  - timestamp parsing becomes `format.parse_ts`, used by `fmt_age`, Overview,
    Results and `state`.
- **No behaviour change:** each moved function keeps its exact output; the
  existing assertions move with it and a parity test pins the exact strings.

## F. Tests

- Unit (`tests/dashboard/test_state_probe.py` or the state suite): cache hit,
  TTL expiry starts exactly one refresh, stale flag and age, failed probe,
  URL isolation, no answer before the first probe.
- API contract (`tests/test_dashboard_app.py`): `/api/state` carries the six
  server fields with age semantics (fresh vs stale), through the real
  `server_snapshot` with only the network probe faked.
- Contract (`tests/test_dashboard_ui_contract.py`): the dead files are gone
  and unreferenced; every page links a favicon that the app serves.
- Formatting parity (`tests/dashboard/test_format.py`): the moved helpers
  produce the exact strings the old module-local copies produced, case by
  case.

## Non-goals

- No new feature, no restyle, no page redesign.
- `dashboard/operators.py`, `dashboard/static/js/pages/compute.js`,
  `dashboard/config.py` and `scripts/gpu_agent*` belong to the GPU telemetry
  session and are not touched.
- The optional SSE-size trim is evaluated against the measured payload and
  skipped if it would change the live Progress view.

## Evidence

### Files touched in this slice

New:

- `dashboard/static/favicon.svg` - the Editorial Grid icon (ink square, paper
  "A", accent baseline), 388 B, no external asset.
- `tests/dashboard_cleanup_check.py` - the slice-8 browser evidence check.
- `docs/dashboard-cleanup-slice8.md` - this rationale and evidence.
- `reports/figures/dashboard-cleanup/after/` - screenshots and measurements.

Deleted:

- `dashboard/static/app.js` (29,999 B) and `dashboard/static/styles.css`
  (10,181 B) - re-verified unreferenced by grep (`dashboard/`, `tests/`): only
  negative test assertions and historical docs name them.

Modified:

- `dashboard/state.py` - `ServerProbe` (TTL cache, one bounded background probe
  at a time, per-URL answers, age/stale reporting), `_http_ok` timeout
  3 s -> `PROBE_TIMEOUT_S` (0.25 s), `server_snapshot` returns the age fields,
  and timestamp parsing now uses `format.parse_ts`.
- `dashboard/app.py` - one `/favicon.ico` route (serves the SVG).
- `dashboard/format.py` - `fmt_tokens_per_s`, `fmt_pct_short`, `fmt_seconds`
  and `parse_ts` added; `fmt_age` uses `parse_ts`.
- `dashboard/overview.py` - the four duplicate formatters and `_parse_ts`
  removed; the module imports `dashboard.format`.
- `dashboard/progress.py` - `_rate`, `_pct`, `_seconds` removed in favour of
  the shared formatters (the rate keeps its numeric coercion, so output is
  identical).
- `dashboard/results.py` - `_parse_ts` removed in favour of `format.parse_ts`.
- All 12 page HTML files - one `<link rel="icon" ...>` line each.
- `tests/dashboard/test_format.py` - parity tests for the moved helpers plus a
  contract test that no module re-grows a local copy.
- `tests/dashboard/test_overview.py` - the formatter assertions moved to
  `test_format.py` (every case kept, `test_percent` stays).
- `tests/test_dashboard_state.py` - 8 unit tests for `ServerProbe` / the
  snapshot.
- `tests/test_dashboard_app.py` - the fixture fakes only the network probe (the
  real `server_snapshot` is now under test), the `/api/state` server contract
  (fresh, stale, never-guessed), and the favicon contract.
- `tests/test_dashboard_ui_contract.py` - the dead files are gone and
  unreferenced.
- `tests/test_dashboard_shell_contract.py` - the page-route override case now
  uses a real static file (`js/shell.js`) instead of the deleted `app.js`.
- `tests/dashboard_browser_check.py` - the stale `/favicon.ico` request swallow
  and its "no favicon" comment removed.

Deliberately untouched: `dashboard/operators.py`, `dashboard/static/js/pages/
compute.js`, `dashboard/config.py`, `scripts/gpu_agent*` (the GPU telemetry
session owns them; `operators._parse_ts` therefore keeps its local copy for
now), and every other dirty file in `git status`.

### Method notes

- Baseline was captured on the running dashboard (port 8123) at HEAD
  `61a7d12`, before any slice-8 edit. vLLM was reachable at that moment
  (`healthy: true`), so the "down" states were produced with a silent local TCP
  socket that accepts connections and never answers - exactly the timeout case
  an unreachable vLLM host produces.
- The latency harness runs the real app in-process (`TestClient`) with only
  `config.SERVER_URL` pointed at that socket, so the measured request is the
  real `/api/state` snapshot.
- The dashboard on 8123 was restarted (same uvicorn command) so the new Python
  modules are loaded; static HTML/SVG need no restart.

### Probe latency, before / after (vLLM unreachable)

| Measure | Before | After |
|---|---|---|
| One probe against an unreachable host | **3.10 s** (`timeout=3`) | **0.27 s** (`timeout=0.25`), and it runs off the request thread |
| `/api/state`, call 1 | 4.248 s | 1.169 s |
| `/api/state`, call 2 | 4.199 s | 1.136 s |
| `/api/state`, after the TTL | 4.184 s | 1.152 s (served stale, refresh in background) |
| `/api/state` on the warm rerun | - | **0.10 / 0.08 / 0.09 s** |
| `/api/state`, vLLM up, real server | 483 ms | 200 ms (probe cached) |

The vLLM probe now costs **zero** in the request path: at most one 250 ms check
runs in the background per 15 s TTL. The remainder of the harness time is the
rest of the snapshot (scheduled-task queries, progress read, serialization),
not the probe - it varies with machine load, which is why the same harness
measured 1.14 s once and 0.09 s on a warm rerun. The status stays truthful:
`healthy` is `null` until the first answer, then the real boolean with
`checked_at`, `age_s` and `stale` (observed: `age_s` 1.5 -> 18.6 -> 1.5,
`stale` false -> true -> false).

### Dead files, before / after

| Measure | Before | After |
|---|---|---|
| `static/app.js` | present, 29,999 B, referenced by nothing | **deleted** |
| `static/styles.css` | present, 10,181 B, referenced by nothing | **deleted** |
| References in HTML/JS | none | none (guarded by a test) |

### Favicon, before / after

| Measure | Before | After |
|---|---|---|
| `GET /favicon.ico` on every route | **404** | **200 `image/svg+xml`** |
| `GET /static/favicon.svg` | - | **200**, 388 B |
| Pages linking an icon | 0 of 12 | **12 of 12** |

### Formatting layer, before / after

| Measure | Before | After |
|---|---|---|
| tok/s formatters | 2 (`overview.format_rate`, `progress._rate`) | **1** (`format.fmt_tokens_per_s`) |
| count / ETA / age formatters | 2 copies each | **1** (`format.fmt_count/fmt_eta/fmt_age`) |
| timestamp parsers | 3 in scope (`overview`, `results`, `state`) + 1 inside `fmt_age` | **1** (`format.parse_ts`) |
| axis helpers | local to `progress` | `format.fmt_pct_short` / `fmt_seconds` (same strings) |
| Output strings | - | unchanged: the parity tests assert the exact old strings |

### Optional SSE trim - evaluated, skipped

Measured on the live `/api/state`: 20,958 B compact. The Progress view is
20,025 B of it and the errors chart alone is 19,037 B - one point per processed
frame, each with its server-built tooltip text. Trimming it means either
downsampling the live chart (a real behaviour change in slice 3's accepted
view) or moving tooltip formatting into JS (breaking the server-formats-
everything contract). Per the task rule ("skip it if it risks the live view")
it is skipped and recorded here.

### Test output

```
python -m pytest tests -k dashboard -q
786 passed, 1 skipped, 1153 deselected, 1 warning in 7.44s

python -m pytest tests/dashboard -q
371 passed, 1 skipped, 1 warning in 4.14s

python -m pytest tests -q
1936 passed, 4 skipped, 2 warnings in 113.74s (0:01:53)
```

### Browser evidence

```
python tests/dashboard_cleanup_check.py --label after
[after///desktop] overflow=False w=1905/1905 h=945 errors=0 bad=0
[after//runs/desktop] overflow=False w=1905/1905 h=945 errors=0 bad=0
[after//progress/desktop] overflow=False w=1905/1905 h=1338 errors=0 bad=0
[after//crop-verification/desktop] overflow=False w=1905/1905 h=1065 errors=0 bad=0
[after//annotation/desktop] overflow=False w=1905/1905 h=970 errors=0 bad=0
[after//inference/desktop] overflow=False w=1905/1905 h=1009 errors=0 bad=0
[after//classifier/results/desktop] overflow=False w=1905/1905 h=945 errors=0 bad=0
[after//classifier/analysis/desktop] overflow=False w=1905/1905 h=1044 errors=0 bad=0
[after//export/desktop] overflow=False w=1905/1905 h=945 errors=0 bad=0
[after//compute/desktop] overflow=False w=1905/1905 h=1324 errors=0 bad=0
[after//logs/desktop] overflow=False w=1905/1905 h=955 errors=0 bad=0
[after//controls/desktop] overflow=False w=1905/1905 h=945 errors=0 bad=0
[after///narrow] overflow=False w=760/760 h=1288 errors=0 bad=0
[after//runs/narrow] overflow=False w=760/760 h=1398 errors=0 bad=0
[after//progress/narrow] overflow=False w=760/760 h=2460 errors=0 bad=0
[after//crop-verification/narrow] overflow=False w=760/760 h=1915 errors=0 bad=0
[after//annotation/narrow] overflow=False w=760/760 h=1889 errors=0 bad=0
[after//inference/narrow] overflow=False w=760/760 h=1834 errors=0 bad=0
[after//classifier/results/narrow] overflow=False w=760/760 h=4161 errors=0 bad=0
[after//classifier/analysis/narrow] overflow=False w=760/760 h=1866 errors=0 bad=0
[after//export/narrow] overflow=False w=760/760 h=1784 errors=0 bad=0
[after//compute/narrow] overflow=False w=760/760 h=2812 errors=0 bad=0
[after//logs/narrow] overflow=False w=760/760 h=1598 errors=0 bad=0
[after//controls/narrow] overflow=False w=760/760 h=1664 errors=0 bad=0
wrote G:\Project\Insite\Auto_annotate\reports\figures\dashboard-cleanup\after\after-measurements.json
```

No console error and no response >= 400 on any of the 24 route/viewport loads,
and the favicon link resolves on every page. The narrow heights match the
slice-7 recorded measurements exactly where they overlap (analysis 1866,
results 4161, export 1784, logs 1598, controls 1664), evidence that the cleanup
changed no layout.

```
python tests/dashboard_browser_check.py --routes-only
...
browser check OK: 12 routes x 2 themes
```

### Screenshots

- `reports/figures/dashboard-cleanup/after/after-{overview,progress,annotation,
  classifier-results,compute,logs,controls}-{desktop,narrow}.png`
- `reports/figures/dashboard-cleanup/after/after-measurements.json`

### Acceptance checklist

- [x] Dead files deleted only after a grep re-verification; nothing live referenced them.
- [x] `/api/state` never blocks on a down vLLM: cached answer, one bounded background probe per TTL, measured 4.2 s -> 1.14 s at measurement time and 0.09 s warm.
- [x] vLLM status stays truthful: `healthy` is null until measured, then the real boolean with `checked_at`, `age_s` and `stale`.
- [x] Favicon served at `/favicon.ico` and `/static/favicon.svg` (200) and linked from all 12 pages; no 404 on any route.
- [x] One formatting layer: duplicates removed, exact output strings pinned by parity tests, and a contract test against reintroduction.
- [x] Optional SSE trim evaluated (20,958 B, 19,037 B of it the errors chart) and skipped because it would change the live view.
- [x] Both required pytest gates green (786 passed / 371 passed) and the full suite green (1936 passed).
- [x] All 12 routes at 1905x945 and 760x900: no overflow, no console error, no failed request; the 12-route x 2-theme sweep passes.

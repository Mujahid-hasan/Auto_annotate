# Dashboard redesign — session handoff (2026-11-26)

## Repository state (verified this session)
- Branch `main`; `HEAD` = `origin/main` = `64ab135`. Phase 2 of the dashboard control panel is **COMPLETE and pushed**. Do not restart Phase 2.
- Working tree has extensive unrelated user work (modified `CLAUDE.md`, `CONTEXT.md`, chapter markdown, etc.). Leave it alone.
- Verification re-run and green: `python -m pytest tests -q -k dashboard` → 121 passed, 355 deselected, 1 warning; `python -m pytest tests -q` → 476 passed, 1 warning; `node --check dashboard/static/app.js` → exit 0.

## Owner's framing of the goal (verbatim intent)
> The purpose of the dashboard is to conduct any task, see progress, performance compare and check previous result. In a nutshell, do anything possible with my current workflow on the web.

Current home page stacks 8 sections (status, GPU, KPIs, progress, dial chart, logs, controls, and a model-comparison panel containing 2 tables + PR curves + confusion matrices + latency + VRAM). Owner: **too congested, especially the charts**; not all charts belong on the home page.

## Decisions locked in this session (owner-approved)
1. **Home page direction = Option B ("one pulse chart")**: shared status + GPU strip, 4 KPIs (stage, frames %, tok/s, ETA), one compact throughput sparkline, one progress bar, navigation cards. No logs, controls or classifier on home.
2. **Six-page map (approved as design section 1):**
   | Page | Route | Contents |
   |---|---|---|
   | Overview | `/` | as above |
   | Progress | `/progress` | full live progress (frames, tokens, latency, errors/quarantine, tile accounting, last frame/write), progress bars, dial curve + Wilson band |
   | Classifier Results | `/classifier/results` | primary/secondary tables, pinned baseline, in-flight rows, run progress (seeds/epochs), provenance, caveats |
   | Classifier Analysis | `/classifier/analysis` | PR curves, pooled/per-site confusion, latency, peak vs reserved VRAM |
   | Logs | `/logs` | filterable tailed logs + run history |
   | Controls | `/controls` | stage selection, allowlisted actions, preview→confirm modal, GPU refresh, gate paths, audit trail |
   Shared shell on every page: one `/api/stream` connection updates status/GPU; each page module fetches only its own endpoints. Backend contracts and fail-closed behavior unchanged.
3. **Scope = C: split + visual redesign.** Visual polish of panels is in scope, not just navigation.
4. **Technical approach = A: static multi-page + shared JS modules.** Six HTML files under `dashboard/static/`, six FastAPI routes, shared shell script for status/GPU/SSE, one small JS module per page. No client-side router, no Jinja2.
5. **Mockups must be used, via the `impeccable` skill.** Owner explicitly asked for this.

## Mockups (provided by owner)
`G:\Project\Insite\Auto_annotate\design\dashboard\stitch_auto_annotate_operator_console_ui_proposal\`
- `nexus_ai_studio_multi_screen_system_specification.md` — 5-screen spec and design system (read it; it is the visual brief).
- `nexus_ai_studio_training_pipeline_high_density_instrument_cockpit_with_live_log/` — `code.html`, `screen.png` (telemetry cockpit, SSE log terminal, loss/throughput charts).
- `cluster_telemetry_node_engine/` — `code.html`, `screen.png` (GPU/fabric telemetry; maps to shared status/GPU strip).
- `job_queue_quota_manager/` — `code.html`, `screen.png` (queue tables, quotas, progress).
- `model_benchmarks_artifact_registry_with_archive_compression.tar.gz.zip/` — `code.html`, `screen.png` (score matrix, baseline comparisons; maps to Classifier Results/Analysis).
- `cli_orchestrator_run_launcher/` — `code.html`, `screen.png` (command generator, dry-run; maps to Controls).
- `obsidian_telemetry/DESIGN.md` — design tokens.

**Design system in the mockups:** "Obsidian Telemetry" — surface `#0c141e`, container `#141c26`, bright `#323a45`, cyan accent `#00d2ff`, success `#00e676`, queued `#ffb300`, warn `#ff5252`; Space Grotesk for UI/display, JetBrains Mono/monospace for metrics/hashes/code; high-density tabular layout with persistent sidebar nav and live status badges. Current dashboard uses a similar dark instrument palette (`#0a0f14`, cyan `#4cc9f0`) — treat mockups as the target world, current CSS as incumbent evidence.

## Exact resume point in the brainstorming workflow
Skill in use: `brainstorming` (HARD-GATE: no implementation, no other implementation skill, until a design is presented and approved).
Completed: explore context → visual companion offered/accepted → clarifying Q1 (home=B), Q2 (scope=C), Q3 (approach=A) → design section 1 (page map, approved).
**Next:** design section 2 — the visual direction, using the mockups and the `impeccable` skill. Present it in the browser companion, get owner approval; then write the spec to `docs/superpowers/specs/2026-11-26-dashboard-redesign-design.md`, self-review it, commit it, ask the owner to review the written spec, then invoke `writing-plans`. Do **not** invoke `frontend-design` or write UI code yet.

### Impeccable setup (required in the new session)
The `impeccable` skill was loaded but its per-session setup was intentionally deferred. In the new session, run once:
`node C:\Users\Hasan\.config\opencode\skills\impeccable\scripts\context.mjs --target <path-or-route>`
with cwd at the project root. Follow its directives; do not rerun it. This is a replacement visual world (new-work), so load `reference/new-work.md`, inspect the mockups and `dashboard/static/styles.css` as incumbent truth, then load `reference/craft-floor.md` immediately before editing UI. Mode = **Operate** (dashboard).

### Visual companion
Session dir: `G:\Project\Insite\Auto_annotate\.superpowers\brainstorm\session-20261126-123501\content` (state at sibling `state/`). Server was restarted on port 52341 (`http://localhost:52341`); it auto-exits after 30 min idle, so restart if unreachable:
```
$env:BRAINSTORM_DIR='G:\Project\Insite\Auto_annotate\.superpowers\brainstorm\session-20261126-123501'
$env:BRAINSTORM_PORT='52341'; $env:BRAINSTORM_HOST='127.0.0.1'; $env:BRAINSTORM_URL_HOST='localhost'
node 'C:\Users\Hasan\.config\opencode\skills\brainstorming\scripts\server.cjs'
```
Write new content fragments (no DOCTYPE) with fresh filenames. `.superpowers/` is untracked; consider adding it to `.gitignore` (owner decision).

## Hard rules (still binding)
- **File-scoped commits only**: `git add <named files>`; never `-A`, `.`, `-a`, `-am` — the tree has unrelated user work.
- Do NOT touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `docs/superpowers/specs/*` (except creating the new design spec), `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*` (except reading), or the classifier harness.
- No real GPU/server/SSH actions in tests — always mock subprocess. Bind `127.0.0.1` only. No git worktree (`.runner.lock` is machine-wide).
- On Windows PowerShell the glob `tests/test_dashboard_*.py` does not expand — use `python -m pytest tests -q -k dashboard`.
- Browser check: restart uvicorn on port 8123, then `python tests/dashboard_browser_check.py`. `/api/stream` is endless SSE — never `wait_until='networkidle'`; wait on rendered selectors. Chromium: `D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`.
- Get explicit owner approval before any push/PR.
- At session start, invoke `task-observer` and check the log for OPEN observations tagged to skills being loaded. Observation #94 was applied to `subagent-driven-development` this session; #95 remains OPEN (TDD static RED/GREEN fallback).

## Task-observer note
When loading any skill in the next session, check `G:\Software\IDE\OpenCode\opencode-config\skills\task-observer\observations\log.md` for OPEN observations tagged to it. Observations already applied to current work: #53 (locate by symbol), #54/#55 (assertions match layer), #56/#57 (verify snippets/selectors), #73 (real ASGI app one port), #82 (bound SSE generators), #84 (import real functions before autouse patches), and brainstorming notes on comparing needs-vs-existing and treating example lists as seeds.

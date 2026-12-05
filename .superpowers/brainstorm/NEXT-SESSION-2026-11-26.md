# Next-session handoff — Auto_annotate dashboard redesign (2026-11-26)

## State
- Repo: `G:/Project/Insite/Auto_annotate`, branch `main`. HEAD = `a2aa698` (spec revision); previous `8e487f3` (original spec). Working tree has extensive unrelated user work — leave it alone.
- No push/PR without explicit owner approval. Commits file-scoped (`git add <named files>`) only.
- Do not touch: `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*` (except reading), classifier harness.

## Locked decisions (do not reopen without asking)
1. Six pages: `/`, `/progress`, `/classifier/results`, `/classifier/analysis`, `/logs`, `/controls`.
2. Home = Option B: status+GPU strip, 4 KPIs (stage, frames %, tok/s, ETA), ONE sparkline, ONE progress bar, nav as a details table. No logs/controls/classifier charts on home.
3. Scope = split + visual redesign. Technical = static multi-page HTML + shared JS modules, no router, no Jinja2, ONE `/api/stream`, per-page fetches, backend contracts and fail-closed behaviour unchanged.
4. Visual direction was reopened and finally approved: variant A **Editorial Grid** — #5 light editorial language fused with #3 table-first details table, in **both light and dark** modes with a shell toggle.
5. Accent is **teal**: light `#0e7490`, dark `#2dd4bf`. Blue `#0369a1` and indigo `#4338ca` were explicitly rejected.
6. The critique's seven hard requirements bind in both modes: ≥3:1 UI boundaries, shape+hue+word markers, one meaning per hue, real violet `--baseline`, restrained accent, visible legend, chart axes ≥11px.
7. Stitch mockups are reference only — do not copy their HTML.

## Artifacts
- Spec (committed, self-reviewed, **awaiting owner review**): `docs/superpowers/specs/2026-11-26-dashboard-redesign-design.md`.
- PRODUCT.md: `PRODUCT.md`. Critique 17/40: `.impeccable/critique/2026-11-26T08-34-51Z__dashboard-static-index-html.md`.
- Companion session: `G:/Project/Insite/Auto_annotate/.superpowers/brainstorm/session-20261126-123501`; server `http://localhost:52341` (auto-exits after idle). Restart:
  ```
  $env:BRAINSTORM_DIR='G:\Project\Insite\Auto_annotate\.superpowers\brainstorm\session-20261126-123501'
  $env:BRAINSTORM_PORT='52341'; $env:BRAINSTORM_HOST='127.0.0.1'; $env:BRAINSTORM_URL_HOST='localhost'
  node 'C:\Users\Hasan\.config\opencode\skills\brainstorming\scripts\server.cjs'
  ```
- Chosen mockups: `content/narrow-1-editorial-grid.html` (light) and `content/dark-1-editorial-grid.html` (dark). Comparison/tweaks: `content/narrowing-3.html`.

## Task-observer
At session start invoke `task-observer` and read `G:\Software\IDE\OpenCode\opencode-config\skills\task-observer\observations\log.md` for OPEN observations tagged to skills loaded. Applied so far: #108 (present real artefacts), #109 (implemented tokens over prose), #110 (reference-only mockups need a designed direction), #114 (a wide net of recolours is not a wide net of designs — never repeat).

## OPEN owner question (unanswered — answer this first)
> "do you think this dashboard will enable us to do crop verification with appropriate option, customization and settings; full image annotation with appropriate option, customization and settings; classifier comparison with appropriate option, customization and settings; all of this with proper charts, stat, performance metrics, with export option; as well as live progress, stats etc. Also we should build an inference where we can test single image: crop → choose appropriate class → VLM says whether it belongs; or full image → vLLM chooses selected (all or multi class) and shows bbox or cropped result."

Quick code check already done:
- `dashboard/actions.py` allowlist: `launch_gpu`, `release_gpu`, `gpu_status`, `start_annotate`, `stop_annotate`, `cancel`, `resume_last_frame`, `open_gate` (display only). No crop-verification run, no classifier run, no export.
- `scripts/test_one_crop.py` already implements single-crop VLM good/bad (strict + lenient prompts, `qwen3-vl-verification`, `http://192.168.55.23:9013/v1`, default class `concrete_mixer_truck`). `scripts/verify_crops.py` is the batch version. `scripts/export_session.py` exists.
- Honest answer: the approved spec covers **viewing results + live status + a small allowlisted control set**. It does NOT provide per-workflow settings/customization, an export UI, or any inference page. Full-image multi-class bbox inference is new work requiring backend endpoints.
- This needs an owner scope decision: (a) park crop/full-image inference and per-workflow settings/export as a follow-up milestone, or (b) expand the spec now (reopens the locked six-page map and the "backend contracts unchanged" constraint). Ask via `openchamber_render` with `ui` + `awaitAnswer`; do not decide silently.

## Next steps
1. Answer the owner's capability question honestly (covered / partial / missing table), citing the code above.
2. Ask the scope decision; record their answer.
3. If the owner approves the current spec: invoke `writing-plans` (brainstorming's terminal state). If they choose expansion: update the spec first, self-review, file-scoped commit, then `writing-plans`.
4. No product UI code, no `frontend-design`, no push until the spec is reviewed and the plan is written.

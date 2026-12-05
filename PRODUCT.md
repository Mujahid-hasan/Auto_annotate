# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

A single primary operator (the owner) running local auto-annotation and model-training jobs from one machine. The operator starts and monitors runs, inspects GPU state, reads logs, compares classifier configurations, and retrieves past results. No secondary audience has been confirmed.

## Product Purpose

The dashboard is the operator's single web surface for the current workflow: conduct any task, see live progress and performance, compare runs, and check previous results. Success means a task can be started, tracked, compared, and retrieved without leaving this surface or consulting a separate tool.

## Positioning

One local, instrument-style control panel that keeps the entire annotation workflow — live status, GPU telemetry, progress, logs, controls, classifier results and analysis — coherent in a single navigation shell, instead of scattering those views across pages or burying them under chart clutter.

## Operating Context

Local development machine; FastAPI backend serving static HTML/CSS/JS from `dashboard/static/`. An endless `/api/stream` SSE feed supplies status and GPU state; each page module fetches only its own endpoints. The classifier harness produces the results the dashboard presents. Browser verification is a manual Playwright check against a local server bound to `127.0.0.1`.

## Capabilities and Constraints

- Six pages: Overview `/`, Progress `/progress`, Classifier Results `/classifier/results`, Classifier Analysis `/classifier/analysis`, Logs `/logs`, Controls `/controls`.
- Static multi-page HTML with shared JS modules; no client-side router and no Jinja2 templates.
- One shared `/api/stream` connection updates status/GPU on every page.
- Backend contracts and fail-closed behavior are unchanged by the redesign.
- Tests never perform real GPU, server, or SSH actions; subprocesses are mocked. Dev servers bind loopback only.
- The working tree contains unrelated user work; commits are file-scoped.

## Brand Commitments

The owner pinned the provided mockup design system (Obsidian Telemetry) as binding for this redesign. Recorded here as a constraint only; it is expanded in DESIGN.md, not in this product record.

## Evidence on Hand

- Owner's six-page map and approved home-page direction (Option B), 2026-11-26: `docs/handoffs/2026-11-26-dashboard-redesign-context.md`.
- Mockup system spec and token file: `design/dashboard/stitch_auto_annotate_operator_console_ui_proposal/nexus_ai_studio_multi_screen_system_specification.md` and `.../obsidian_telemetry/DESIGN.md`.
- Five mockup screens and their HTML in the same directory; incumbent implementation in `dashboard/static/index.html`, `styles.css`, `app.js`.
- No user research, analytics, or second operator has been supplied; do not invent them.

## Product Principles

1. One job per screen: the Overview is a pulse, not an inventory of every panel.
2. Product truth outranks visual invention: contracts, fail-closed behavior, and real data labels stay intact.
3. In an Operate surface, scanability and consistent affordances beat expression.
4. Shared shell, page-scoped fetches: one stream, no duplicated plumbing.
5. Verification stays hermetic — mocked subprocesses, loopback-only servers.

## Accessibility & Inclusion

No formal standard was established. Preserve the incumbent's non-colour-only status cues and visible focus rings; keep metric text tabular and legible at dense sizes.

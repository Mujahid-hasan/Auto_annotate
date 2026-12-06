---
name: Obsidian Telemetry
colors:
  surface: '#0c141e'
  surface-dim: '#0c141e'
  surface-bright: '#323a45'
  surface-container-lowest: '#070f18'
  surface-container-low: '#141c26'
  surface-container: '#18202a'
  surface-container-high: '#232b35'
  surface-container-highest: '#2d3540'
  on-surface: '#dbe3f1'
  on-surface-variant: '#bbc9cf'
  inverse-surface: '#dbe3f1'
  inverse-on-surface: '#29313c'
  outline: '#859399'
  outline-variant: '#3c494e'
  surface-tint: '#47d6ff'
  primary: '#a5e7ff'
  on-primary: '#003543'
  primary-container: '#00d2ff'
  on-primary-container: '#00566a'
  inverse-primary: '#00677f'
  secondary: '#bdc2ff'
  on-secondary: '#131e8c'
  secondary-container: '#2f3aa3'
  on-secondary-container: '#a8afff'
  tertiary: '#69f6b9'
  on-tertiary: '#003824'
  tertiary-container: '#48d99e'
  on-tertiary-container: '#005b3d'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#b6ebff'
  primary-fixed-dim: '#47d6ff'
  on-primary-fixed: '#001f28'
  on-primary-fixed-variant: '#004e60'
  secondary-fixed: '#e0e0ff'
  secondary-fixed-dim: '#bdc2ff'
  on-secondary-fixed: '#000767'
  on-secondary-fixed-variant: '#2f3aa3'
  tertiary-fixed: '#6ffbbe'
  tertiary-fixed-dim: '#4edea3'
  on-tertiary-fixed: '#002113'
  on-tertiary-fixed-variant: '#005236'
  background: '#0c141e'
  on-background: '#dbe3f1'
  surface-variant: '#2d3540'
typography:
  headline-xl:
    fontFamily: Space Grotesk
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Space Grotesk
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Space Grotesk
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 26px
    letterSpacing: 0em
  headline-sm:
    fontFamily: Space Grotesk
    fontSize: 15px
    fontWeight: '600'
    lineHeight: 22px
    letterSpacing: 0.01em
  body-lg:
    fontFamily: Geist
    fontSize: 15px
    fontWeight: '400'
    lineHeight: 24px
  body-md:
    fontFamily: Geist
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
  body-sm:
    fontFamily: Geist
    fontSize: 11px
    fontWeight: '400'
    lineHeight: 16px
  label-md:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.02em
  label-sm:
    fontFamily: JetBrains Mono
    fontSize: 10px
    fontWeight: '500'
    lineHeight: 14px
    letterSpacing: 0.04em
  data-display:
    fontFamily: JetBrains Mono
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.02em
  data-metric:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
rounded:
  sm: 0.125rem
  DEFAULT: 0.25rem
  md: 0.375rem
  lg: 0.5rem
  xl: 0.75rem
  full: 9999px
spacing:
  gutter: 0.75rem
  gutter-compact: 0.375rem
  margin: 1rem
  margin-edge: 0.5rem
  space-xs: 0.25rem
  space-sm: 0.375rem
  space-md: 0.75rem
  space-lg: 1.25rem
  space-xl: 1.75rem
---

## Brand & Style
The design system establishes a high-performance, dark-mode mission control environment for deep learning researchers, ML engineers, and data curation specialists. The visual language blends the clinical precision of mission-critical aerospace telemetry with the hyper-focused clarity of an elite developer IDE.

Key design attributes:
- **Clinical Sci-Fi Functionalism:** Unapologetically dense, razor-sharp structural delineation, and uncompromising utility. Visual flourishes are strictly tied to real-time data status and spatial navigation.
- **Instrument-Grade Information Radiance:** Deep obsidian and slate surfaces serve as an absorbing canvas, allowing active computational states, tensor flow routes, and hardware metrics to project with laser-like luminosity.
- **Target Audience:** ML operations leads, data engineering teams managing petabyte-scale annotation workflows, distributed model training architects, and inference optimization engineers.

## Colors
The palette leverages a layered obsidian foundation punctuated by functional chromatic beacons:

- **Surface System:**
  - Base Canvas (`#090D12`): Absolute background absorbing deep viewport space.
  - Layer 1 Container (`#0E1620`): Panel background for workbench modules, side rails, and diagram stages.
  - Layer 2 Container (`#152232`): Table header rows, interactive cards, input slots, and inactive node bodies.
  - Elevated Popovers / Modals (`#1C2B3F`): Floating telemetry inspection heads and modal dialogs.
  - Structural Reticles & Dividers (`#1F3044` base outline, `#2A4360` focused or hovered edge).

- **Telemetry & Functional Accents:**
  - Primary / Flow Cyan (`#00D2FF`): Directed graph connections, active tensor routes, selected states, and real-time processing indicators. Soft glow variants utilize `rgba(0, 210, 255, 0.15)`.
  - Neural Indigo (`#818CF8`): Architecture graph layers, weight matrix inspection, gradient descent traces, and loss curves.
  - Telemetry Emerald (`#10B981`): Converged loss bounds, model health OK, valid annotation consensus, and cluster green states.
  - Operational Amber (`#F59E0B`): Active gradient descent, warm checkpoint creation, pending verification tasks, and cluster thermal throttle warnings.
  - Incident Crimson (`#EF4444`): Loss explosion, out-of-memory (OOM) anomalies, GPU node drops, and annotation rejection flags.

## Typography
The system enforces a dual-engine typographic hierarchy:
- **Headings (Space Grotesk):** Provides sharp structural orientation with technical character, geometric terminals, and subtle neo-grotesque authority.
- **Body & Prose (Geist):** Handles high-density metadata strings, configuration documentation, and audit trails without visual fatigue.
- **Telemetry & Numerical Data (JetBrains Mono):** Mandated for all parameter counts, GPU compute metrics, confidence intervals, loss values, epoch progress, and hexadecimal hash IDs. Strict tabular alignment ensures tabular data does not jitter during real-time streaming updates.

## Layout & Spacing
A dense viewport architecture ensures maximum computational visibility without pagination:
- **Grid Architecture:** Multi-pane tiled layout anchored by fixed collapsible utility rails (280px left workbench rail, 320px right contextual telemetry inspector) with a fluid center canvas supporting custom split-view arrangements (50/50, 70/30, 4-way quadrants).
- **Internal Spacing Discipline:** Tight 4px/6px base units (`space-xs`, `space-sm`) drive dense component padding, preserving maximum screen real estate for deep loss charts, multi-head attention visualizations, and parallel dataset rows.
- **Responsive Adaptations:**
  - *Ultra-wide / Multi-monitor (1920px+):* Dynamic 4-column workbench with simultaneous graph canvas, real-time node metrics, and data curation queues.
  - *Standard Desktop (1280px - 1919px):* Collapses telemetry rail into a synchronized sliding flyout drawer; preserves central graph pipeline integrity.
  - *Compact Screen (below 1280px):* Switches tiled quadrants into an indexed multi-tab workbench, prioritising individual sub-monitors (Node Topology, Tensor Board, Annotation Queue).

## Elevation & Depth
Depth in the platform is achieved through planar wireframe nesting, micro-surfaces, and chromatic glow rather than heavy drop shadows:

- **Level 0 (Stage):** `#090D12` base canvas with an optional sub-pixel coordinate matrix grid (`rgba(31, 48, 68, 0.35)` spaced at 16px intervals).
- **Level 1 (Panels & Shells):** Solid `#0E1620` surrounded by a 1px razor perimeter (`#1F3044`). Zero shadow.
- **Level 2 (Active Nodes & Cards):** `#152232` elevated using an interior 1px top highlight (`rgba(255, 255, 255, 0.04)`) and an exterior rim of `#2A4360`.
- **Level 3 (Interactive Overlays & Node HUDs):** Solid `#1C2B3F` bounded by primary flow cyan (`#00D2FF`) with a diffused 12px telemetry aura: `box-shadow: 0 0 20px -4px rgba(0, 210, 255, 0.25)`.
- **State Radiation:** Pulsing node glows denote training compute bottlenecks:
  - Bottleneck/Warning: `0 0 16px -2px rgba(245, 158, 11, 0.3)`
  - Critical OOM/Failure: `0 0 20px -2px rgba(239, 68, 68, 0.4)`

## Shapes
The design utilizes a strict, low-radius geometric system (`roundedness: 1`, 4px default) to communicate rugged industrial utility and instrument modularity.

- **Standard Containers & Cards:** 4px border radius (`rounded`), creating compact precision corners that snap neatly across dense layouts.
- **Pills & Status Badges:** 2px or 4px micro-radii; circular/capsule pills are prohibited to maintain the architectural, high-tech instrument aesthetic.
- **Terminal Nodes in Canvas:** 4px radius with optional 45-degree chamfered corner tags for execution input/output anchor pins.
- **Input Controls:** 4px radius with crisp 1px borders.

## Components

### Buttons & Trigger Controls
- **Primary Telemetry Trigger (e.g., Deploy Run, Fork Pipeline):** Solid `#00D2FF` fill with pure `#090D12` Space Grotesk bold text. Hover shifts to `#38BDF8` with a tight 8px cyan ambient glow.
- **Secondary Action:** `#152232` background, 1px border `#2A4360`, typography in `#E2E8F0`. Hover triggers border transition to `#00D2FF` with zero layout shift.
- **Destructive/Halt Action:** Deep maroon surface (`rgba(239, 68, 68, 0.1)`), 1px border `#EF4444`, red monospace readout.

### Dense Data Tables (Annotation & Dataset Curation)
- **Geometry & Rhythm:** Compact 32px row heights, strict 1px horizontal dividers (`#1F3044`), alternating row striping (`#0E1620` and `#0B1119`).
- **Cells & Numeric Fields:** Monospace numerals (`JetBrains Mono`), right-aligned for batch sizes, confidence percentages, latency values, and loss scores.
- **Inline Metrics:** Wilson score confidence intervals rendered as micro-horizontal range bars with high-contrast indicator ticks within the cell.

### Interactive Pipeline Nodes (Graph Canvas)
- **Node Exterior:** 1px border `#2A4360` over `#0E1620` backplane. Header stripe indicates stage type (Cyan for tokenizers/transforms, Indigo for model layers, Emerald for evaluation checkpoints).
- **Pin Connectors:** 6px square anchor points protruding from panel edges; line connections drawn as 1.5px orthogonal vectors with animated glowing dash arrays during active backpropagation.

### GPU Telemetry Gauges & Live Sparks
- **VRAM / Thermal Indicators:** Modular linear strip gauges using segmented 2px tick marks. Color transitions dynamically from Emerald (`< 70%`) to Amber (`70–89%`) to Crimson (`>= 90%`).
- **Loss Traces:** Real-time canvas-rendered vector lines with gradient fills underneath (`linear-gradient(to bottom, rgba(129, 140, 248, 0.25), transparent)`).

### Form Controls & Filter Chips
- **Inputs:** `#090D12` background, 1px `#1F3044` border, monospaced placeholder text in `#64748B`. Focus transitions border to `#00D2FF` with an inner shadow.
- **Telemetry Filter Chips:** Micro-badges with key-value syntax (`split:train`, `gpu:a100`, `status:converged`) rendered in `label-sm` font with dark tinted surfaces (`#152232`) and status-coded indicator dots.
# Primary and secondary result tables are separate experiments

For the model-comparison path we publish two tables. The primary table applies one
frozen production recipe to every backbone and is the only basis for choosing a winner;
the secondary table applies tuned recipes to the shortlist only and shows each
shortlisted model's achievable ceiling. A shared recipe is required for a fair rank and
makes a winner transferable to production, but it can understate a backbone — the same
ResNet-50 moves from 75.2–79.5% to 80.4% with a better recipe — while a tuned recipe
turns the ranking into a recipe comparison rather than an architecture comparison.

## Considered options

- **Primary only** — rejected: hides what a shortlisted model could achieve with a better
  recipe, which matters when deciding whether to invest in one.
- **Secondary only, tune every model** — rejected: the rank becomes a comparison of
  recipes, the compute is unbounded, and a per-model tuned score cannot be attributed to
  the backbone.
- **Both, explicitly separated** — chosen: fair rank from the primary table, ceilings
  from the secondary, never merged in one column or chart.

## Consequences

- Every row carries its table label; the dashboard reader must never merge the two
  rankings. The winner is chosen from the primary table within the measured
  latency/VRAM budget.
- Changing the primary recipe invalidates earlier comparisons, so it is frozen and any
  change becomes a new experiment.
- The baseline row is the observed ResNet-18 (one 512→2 head), not ResNet-50; paired
  deltas are against it.

# Dashboard shell, workflows and results — owner requirements (2026-11-28)

**Status:** REQUESTED — not designed, not implemented. Capture only.
**Source:** Owner response to the classifier-payload design review, verbatim below.
**Relationship to prior scope:** Supersedes the "deferred, not implemented" markers for the sidebar
item in `docs/superpowers/specs/2026-11-28-plan-c2-export-design.md` §7 and task-observer observation 146.
The annotate-page "full version, not an inline iframe version" item from §7 was **not** restated and
remains deferred/ambiguous — do not design it without clarification.

## Verbatim owner text

> So first of all I would like to make the dash left sidebar bit wider also I specifically asked for
> collapsible sidebar so I could collapse or expand it also another thing rather than toggle light dark
> mode let's just use an icon to toggle and the workflow think of it like this I have I could have four
> workflow one is crop verification another is full image annotation another is classifier comparison
> where I will compare between different classifier model on a single data set single or multi-class
> data set and another one is single image inference okay that is there
> On the result tab I feel like, there should be tab for all the workflow except the single image
> inference. for example i would like to know details about the dataset that i have used for the crop
> verification, how many for each class, how many good or bad, how many used as reference, various stage
> etc. also the classifier analysis should have table(merge result and analysis into single result
> table) along with the run version, below the table there should be graph with selectable option to
> choose which one to choose along with preconfigured option show important few, detailed (necessary
> for making decision bit more than important few), show all etc, on the classifier i think there
> should be option to choose model as well rather than showing all at once

## Captured items (verbatim intent, no design yet)

1. Left sidebar: make it a bit wider.
2. Left sidebar: collapsible — collapse/expand. Owner says this was specifically requested before.
3. Theme control: replace the text toggle with an icon toggle.
4. Workflow model: four workflows — crop verification; full-image annotation; classifier comparison
   (compare classifier models on a single dataset, single- or multi-class); single-image inference
   (already present).
5. A results tab for every workflow **except** single-image inference. Example content for crop
   verification: dataset details, counts per class, good/bad counts, reference counts, stages, etc.
6. Classifier: merge results and analysis into a single result table, include the run version.
7. Classifier: below that table, a graph with a selectable view — preconfigured "important few",
   "detailed" (more than important few, enough for a decision), "show all", etc.
8. Classifier: a model selector rather than displaying all models at once.

## Clarification flags (ask before designing)

- Sidebar: is mouse click-and-drag resize also wanted, or only collapse/expand? (The earlier deferred
  requirement said "hide/collapse/show + mouse click-and-drag resize".)
- Where do the per-workflow results tabs live — a new top-level Results page, tabs inside each
  workflow page, or a second tab row in the existing shell?
- "Run version" — which identifier exactly (timestamp, config hash, results.json SHA-256, run label)?
- "Various stages" for crop verification — the pipeline stages already in config (`propose`, `verify`,
  `score`) or something else?
- Does a model selector replace the current all-at-once table, or filter it client-side?
- Sequencing: this request arrived while a 200-point PR-curve payload fix was already designed and
  approved. Confirm whether to land that fix first or fold it into the larger redesign.

## Guardrails carried forward

No push/PR/force. No server changes beyond the approved single restart of port 8123. Named
`git add`/`git commit -- <paths>` only. No cross-origin reads, no localStorage writes in new code.
Do not touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, chapter/report markdown, `.planning/*`,
`.scratch/*`, `reports/annotation/gold_set/*`, classifier harness, `scripts/annotation/*`,
`inference.py`, or any C1 file. Five owner-accepted legacy failures remain accepted.

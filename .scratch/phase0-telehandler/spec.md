# Phase 0 — Telehandler VLM verification

**Status:** planning complete, implementation not started
**Plan:** `docs/verification/PHASE-0-PLAN.md` (authoritative for detail)
**Tracker:** local markdown, per `docs/agents/issue-tracker.md`

## What this is

Measure Qwen3-VL on 1,097 human-labelled telehandler crops to answer one question: if the
model sorts crops into `good` / `bad` / `uncertain` and a human reviews only `uncertain`, is
that a large net saving with false accepts rare enough to be safe?

35 crops are spent up front building the definition — 5 good, 30 bad — so the reject list names
confusions that actually occur. The bad-crop pool for measuring false accept is therefore 265,
which caps the claimable false-accept rate at about 1.13%.

## Non-negotiables

- One class per run. No pooling or averaging across classes, ever.
- Human labels are the answer key. They never enter a prompt, a filename, or a server log.
- `uncertain` is a deferral, not a class. It is never counted as wrong.
- The dial is found from the data. The bar is fixed before any result exists.
- The sealed set opens once.
- Nothing is written inside either dataset folder.
- No claim without pasted output behind it.

## Domain vocabulary

| term | meaning |
|---|---|
| box | one detector output, one row in `annotations.json` |
| crop | the image cut out for one box |
| `good` / `bad` | human judgement; the answer key |
| `uncertain` | model deferral to a human |
| `unjudged` | human has not decided yet; not a verdict |
| dial | the confidence cut-off, found from data |
| bar | the pass/fail rule, fixed in advance |
| working set | the 75% used to draw the curve and set the dial |
| sealed set | the 25% opened once as an overfit check |
| arm A / arm B | prompt without examples / with 10 examples |
| twins allowed | test crops may share an image with the examples |
| strict | any image that supplied an example is dropped from scoring |

## Out of scope

Grouping and label propagation (Experiment 01), Phase 2 execution, the mixer class, any training
or fine-tuning, and the Phase 1 workload features (lean-first review, group review).

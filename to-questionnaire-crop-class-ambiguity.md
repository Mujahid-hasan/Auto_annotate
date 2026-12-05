# Questionnaire: Where the class boundaries are genuinely ambiguous

**Purpose:** To decide whether the crop-verification pipeline should change before the next experiment — keep the current prompt-based VLM verifier, or move to a feature-based check and/or a trained classifier. The decision riding on this is what counts as "correct" in the next test, and whether the current checker is measuring the right thing at all.

**From:** Hasan — **To:** Senior annotator / domain expert (owner of labelling standards) — **How your answers will be used:** They will be written into the next experiment's class definitions and acceptance rules, and will decide which cases are scored, which are deferred to a human, and whether the automated accept is trusted.

## Context

We built a checker that receives one tight crop and decides whether it shows a given construction-equipment class. Two formal tests produced numbers, but the model misnames some machines, and we now suspect the human reference may itself be inconsistent. Before the next run we need to separate *real ambiguity* — cases where reasonable experts disagree — from *clear error*. That distinction decides whether we fix the model, clean the labels, or change the approach entirely. You hold the knowledge of how the labels were actually made and where the boundaries are genuinely fuzzy; that is the gap this questionnaire closes.

## How to answer

Please answer before the next experiment is launched — that is the gate. Allow roughly 20–30 minutes. Partial answers and "I don't know" are useful: mark anything you are unsure of rather than skipping it. Where you can, name a specific crop or frame instead of describing a case in general; a concrete example is worth more than a rule of thumb.

## The hard cases

### Which two machine types are most often confused when you see only a tight crop?

>

### Which pair is second most often confused?

>

### For a concrete mixer truck, is a cement mixer truck the same class or a different one?

_Why this matters: it is listed as a confusable in one class definition but not the other._

>

### When a pump truck has a folded boom that resembles a drum, what should decide the label?

>

### For a telehandler, what one sentence separates it from a boom lift?

>

### What one sentence separates a telehandler from a skid steer or wheel loader?

>

### What one sentence separates a telehandler from a mobile crane?

>

### If only part of a machine is visible in the crop, does it still count as the class?

>

### Does a machine with its boom raised count differently from the same machine with its boom lowered?

>

### Can you name the crops or frames where you would expect a second expert to disagree with your label?

>

## What the labels actually mean

### When a crop is marked `bad`, what is the most common reason — wrong class, not a machine, poor crop quality, or genuinely unclear?

>

### What does `unjudged` mean in practice — never looked at, or looked at and left undecided?

>

### Are there boxes whose label was decided from the surrounding scene rather than from the machine visible in the crop?

_Why this matters: the verifier only sees the tight crop, so such a label is unlearnable for it._

>

### Do two people ever check the same crop? If so, how often do they disagree?

>

## What this changes

### How often is a tight crop genuinely not enough to decide the class — rarely, sometimes, or often?

>

### Would seeing the machine with some surrounding area be enough, or do you need the whole frame?

>

### Are the current labels consistent enough to train a small classifier on as they stand?

_Why this matters: a trained classifier is one of the options being considered._

>

### Are there classes where you would not allow an automatic accept at all?

>

## Capacity for the next test

### How many ambiguous crops could you adjudicate in one sitting?

>

### Can you mark a set of crops as "ambiguous — do not score" for the next run?

>

## Anything else?

### Is there anything we should have asked that we did not?

>

### Who else holds knowledge of these edge cases that we should ask?

>

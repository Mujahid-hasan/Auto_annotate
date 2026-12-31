# Site & context rules — owner rules registry for full-image annotation

**Created:** 2026-12-31 · **Purpose:** one organised place for every owner rule
about *where things are* on a construction site — the rules that were discussed
in chats, noted in decks/handoffs, or stated again on 2026-12-31, but were
scattered across files or not implemented. If a rule is not in this file and not
in a class definition (`configs/classes.yaml`), it does not exist yet: propose
it here first, with a way to prove it.

**How to read the status column**

| Status | Meaning |
|---|---|
| `IMPLEMENTED + MEASURED` | In code/prompts and measured on a named test set (source cited). |
| `DOCUMENTED, NOT IMPLEMENTED` | Written down earlier; no code uses it yet. |
| `OWNER SUGGESTION 2026-12-31` | Stated by the owner in this session; **not implemented, not yet validated**. Treat as a hypothesis to measure, never as a hard filter. |
| `STRUCK` | Owner cancelled it. Do not use, do not quote its numbers. |
| `OPEN` | Owner suggested it; meaning/decision not yet confirmed. |

Golden rule for all context rules below: a context rule may **prioritise,
search harder, or route to a human** — it may not delete a box or invent one
until it has been measured on the gold set (frame-complete human boxes,
`reports/annotation/gold_set/`). Evidence beats intuition, always.

## Index

| # | Rule (short) | Status | Pipeline stage it belongs to |
|---|---|---|---|
| S1 | People work in groups — search the vicinity after finding a person | DOCUMENTED (CONTEXT), NOT IMPLEMENTED; owner restated 2026-12-31 | After propose: neighbourhood second look |
| S2 | Apparent size follows camera distance | DOCUMENTED, NOT IMPLEMENTED | Propose/score priors |
| S3 | Machinery sits on the ground; on an upper floor expect only forklift / scissor lift | OWNER SUGGESTION 2026-12-31 | Verify (soft flag) |
| S4 | Concrete pump truck is docked at the rear of a mixer truck | DOCUMENTED in deck + definitions, NOT IMPLEMENTED as a context rule | Verify + find-all context |
| S5 | Exclude sky-only tiles | OWNER SUGGESTION 2026-12-31 | Tile (before propose) |
| S6 | Identify the work area; process there first (precision + efficiency) | OWNER SUGGESTION / PLANNED 2026-12-31, not designed yet | Before tile |
| S7 | Static camera: dedupe repeated objects across frames by position | IMPLEMENTED + MEASURED (VLM thread; not in sealed runner) | Between frames / verify load |
| S8 | Boom rule: an arm is a machine only attached to a visible vehicle | IMPLEMENTED + MEASURED (VLM prompt) | Propose prompt |
| S9 | Tip rule + feature questions (verdict computed from observed features) | IMPLEMENTED + MEASURED (curated test set) | Verify |
| S10 | Padded crop beats tight crop; two views, disagreement → human | IMPLEMENTED + MEASURED | Verify |
| S11 | Boxes run ~8% small; measured +3%/side expansion | IMPLEMENTED + MEASURED | After NMS |
| S12 | Rescue / promotion of wrongly-named boxes | **STRUCK 2026-12-05** | — (do not use) |
| S13 | Tip not visible → optional check / fallback rule | OPEN (owner suggested, unconfirmed) | Verify |
| S14 | Person class is deliberately permissive (head/helmet/hand/leg counts; vest alone does not) | IMPLEMENTED (definition) | Definition / verify |
| S15 | Crop that is mostly ground/sky/background is not the target | IMPLEMENTED (class definitions, crop level) | Verify (audit job) |

---

## S1. People work in groups — look around after finding one

- **Owner words (2026-12-31):** people work in a group, so if the model finds a
  person it should look around to find more people in the vicinity.
- **Earlier record:** `CONTEXT.md` → "Site context": "people tend to appear in
  small groups, so one person raises the expectation of others nearby. Held for
  later use; it is not part of the current bars."
- **Status:** DOCUMENTED, NOT IMPLEMENTED in any runner.
- **How it should work (sketch, to design):** when a person candidate is kept,
  run a second-look search in its neighbourhood (same depth band ⇒ similar
  expected size, see S2) at a lower threshold; every extra candidate still goes
  through the normal verify step. The rule *raises search effort*; it never
  creates a box by itself.
- **How to prove it:** on the gold set, count gold persons by distance to their
  nearest other gold person (denominator: all 356 sealed gold persons), and
  count how many of the 132 sealed person FNs sit near a found person. Only
  adopt if the recovery is real and the extra FP cost is measured.
- **Warning (owner, 2026-12-31): you can still miss people in a group.** A
  vicinity second look does not guarantee finding the rest of the group —
  members can be occluded behind machines or too small/far to see, and
  "nobody else found nearby" is never proof that nobody else is there. The
  second look lowers the search threshold near a found person; it does not
  cap the search, and it must never be used to *remove* a person candidate
  elsewhere in the frame.

## S2. Apparent size follows distance, the specific site/camera, and viewing angle

- **Record:** `CONTEXT.md` → "Site context" (size follows camera distance);
  **owner correction 2026-12-31:** size also depends on the specific site —
  some sites have a wider point of view, some narrower — and on the viewing
  angle, so the same vehicle appears bigger or smaller from site to site and
  angle to angle.
- **Status:** DOCUMENTED, NOT IMPLEMENTED.
- **Use:** expected-size priors when searching (S1) or judging an implausible
  box. **Never** use one global pixel-size range for a class: measure the size
  distribution **per site/camera** (and per depth band within it), and expect
  the same machine to change apparent size and aspect ratio with angle
  (front vs three-quarter vs side view). A size prior learned on one site does
  not transfer to another site with a different field of view.

## S3. Machinery is on the ground; upper floors → only forklift / scissor lift expected

- **Owner words (2026-12-31):** most machinery will work on the ground; if there
  is a floor, only a few vehicles such as a forklift or scissor lift will be
  there, but other vehicles will not be on top of the floor.
- **Status:** OWNER SUGGESTION 2026-12-31 — **not implemented, not validated**.
- **Interpretation recorded here (owner to confirm):** "floor" = an elevated
  slab/deck of a building under construction. A heavy-vehicle claim
  (excavator, telehandler, mixer, crane…) located on an upper floor is
  *suspicious* and should be routed to verification/human review; light
  vehicles (forklift, scissor lift) on a floor are plausible.
- **Caution:** real sites do place some machines on decks, and a 2D image can
  mislead about which level an object is on. Therefore: soft flag only, never
  an auto-delete, until measured.
- **How to prove it:** on gold frames, tag each gold box's level (ground /
  upper floor) and class; if the owner's pattern holds in data, it becomes a
  measured prior with a named exception list. If gold shows heavy vehicles on
  floors, the rule is downgraded to "not recorded as a rule" with the counts.

## S4. Concrete pump truck docks at the rear of a mixer truck

- **Owner words (recorded in the 2026-11-16 deck, `docs/presentations/2026-11-16-vlm-verification-brief-v2.html`):**
  "concrete pump truck docked at the back of a mixer truck to pump the concrete"
  and "concrete pump trucks do not have [a] tilted cylinder like [a] drum (this
  is the most identifiable part of a concrete mixer truck)".
- **Already in definitions:** mixer reject list — "a concrete pump truck: boom
  arm and pipeline, no rotating drum" (`configs/classes.yaml`,
  `docs/verification/concrete_mixer_truck-definition.md`). The deck also records
  one crop manually reasoned as "concrete pump truck (docked with mixer)".
- **Status:** DOCUMENTED (deck + definitions), NOT IMPLEMENTED as a *context*
  rule in the annotation runner.
- **Use:** (a) verify — a drum-less boom vehicle touching the rear of a mixer is
  evidence *for pump truck*, i.e. reject as mixer; (b) search — when a mixer is
  found, expect a pump adjacent at its rear (find-all context), and vice versa.
- **How to prove it:** on gold/frames with both classes, measure spatial
  adjacency (pump box within a named distance of a mixer box, at its rear).

## S5. Exclude sky-only tiles

- **Owner words (2026-12-31):** we could exclude sky tiles because there will
  be nothing relevant there.
- **Status:** OWNER SUGGESTION 2026-12-31 — NOT IMPLEMENTED anywhere (searched
  2026-12-31: no sky-tile skipping exists in tiling code or configs).
- **Why:** pure efficiency — every skipped empty tile saves detector/VLM tokens
  (the sealed run cost 238 wall s/frame; see `DECISION-A4-merge.md`).
- **Caution:** a crane jib, telehandler boom tip or tower-crane part can reach
  into sky. "Sky-only" must mean *no structure/machine pixels at all*, with a
  safety margin row/column kept around non-sky content.
- **How to prove it:** on the 20 sealed gold frames, count tiles that are
  sky-only under the chosen detector and count gold boxes intersecting them —
  required result **0 gold boxes** before adoption — plus tokens/seconds saved.

## S6. Identify the work area first (planned stage, before tiling)

- **Owner words (2026-12-31):** "we have also planned to do something to
  identify [the] work area to be more precise and more efficient."
- **Status:** PLANNED, NOT DESIGNED YET. No work-area mask, polygon or
  per-camera region exists in code or configs today.
- **Intent:** process the active work area of the frame first/only — skip sky,
  outside-site and dead background (this generalises S5 from tiles to regions),
  which both saves compute and reduces false proposals from irrelevant areas.
- **Sketch to design:** cameras here are static per site, so a per-camera
  work-area polygon/mask is feasible; keep a declared safety margin; a
  per-frame sanity check must still run (activity outside the mask ⇒ fall back
  to full frame).
- **How to prove it:** gold boxes inside the mask must be **all** gold boxes
  (denominator named per frame set), then measure wall s/frame and FP change
  on the same frames. Enter the plan as task P7 only after P0–P3 measurements
  exist (see handoff §5) — work-area skipping changes what the detector sees,
  so it must be judged with the ledger in place, like every other change.

## S7. Static camera — dedupe by position across frames (measured, VLM thread)

- **Record:** `docs/handoffs/HANDOFF-ANNOTATION.md` §6: consecutive `api`
  frames differ by dHash Hamming 5 of 256 bits; same-object box-centre gap
  p50 = 6 px. Position-keyed collapse: 47.9% of mixer and 79.9% of telehandler
  boxes are stationary repeats ⇒ 1.9× / 5.0× fewer verifications.
- **Hard negative result:** crop-image hashing does **not** work for identity
  (nearest-neighbour Hamming p50 = 403 of 992 bits). Key by box position.
- **Status:** IMPLEMENTED + MEASURED in the VLM annotation thread; not used by
  the sealed A4 runner. Reuse the position-key method if verification load is
  the bottleneck; measure again per camera before trusting the percentages.

## S8. Boom rule (implemented + measured)

"A boom, arm or jib is a machine only when it is attached to a visible vehicle"
(owner rule, 2026-11-15; `CONTEXT.md` → Boom rule). In the VLM proposal prompt
it cut sliver candidates (aspect ≥ 3) from 32% to 5.3% while recall rose
(`HANDOFF-ANNOTATION.md` §5.1). Keep verbatim in every proposer prompt.

## S9. Tip rule + feature questions (implemented + measured, with caveat)

Ask what the model can *see* (chassis visible? boom attached? what is at the
tip?) and compute the class by rule. Measured on the curated adjudicated set:
false accept 0/23 (bar ≤ 2%) vs 30.4% for the old two-view forced-choice rule
(`HANDOFF-ANNOTATION.md` §5.11). Caveat from 2026-12-05 (`docs/handoffs/2026-12-05-full-image-annotation-refinement.md` §4):
that 0/23 was scored on a known-wrong set the rule was shaped against — it is
**not** the precision of everything the system accepts in the field.

## S10. Padded crops and two views (implemented + measured)

Tight crops lose context (production crop/box ratio 1.00 on all 1,160
telehandler crops); +50% padding kept true positives and roughly halved
false accepts in the A/B; 4× zoom adds pixels, not information.
(`HANDOFF-ANNOTATION.md` §5.2.)

## S11. Measured +3% box expansion (implemented + measured)

Model boxes averaged area ratio 0.92 vs human boxes; the prompt rule did not
move it, +3% per side gave p50 1.03, coverage 0.89 → 0.96 (`CONTEXT.md` →
Box expansion). Fixed constants must come from measurement like this, per class.

## S12. Rescue / promotion — STRUCK by the owner (2026-12-05)

- **What it was:** promoting a box the proposer named as another class (often
  `other`) to the target class because verification agreed.
- **Owner verdict (2026-12-05):** the owner inspected the 40 promoted boxes;
  essentially none were telehandlers (one partial). The first stage had called
  them skid steer 19, excavator 15, boom lift 5, forklift 1 — zero telehandler.
- **Consequence:** "44/47 named correctly" (which depended on promotion) is
  **struck — do not quote it**. Honest no-promotion result on that test:
  42/47 named, 47/47 detected, 50/50 accepted checked real (source:
  `2026-12-05-full-image-annotation-refinement.md` §5).
- **Still open (owner has not answered):** remove promotion entirely, or
  restrict it to boxes first-named `other`. Until answered: **no promotion**.
- The 127 promoted boxes on never-looked-at objects remain category-C unknowns
  needing human adjudication either way; they are not evidence for the rule.

## S13. Tip not always visible — fallback (OPEN)

Owner (2026-12-05): the tip is not always visible, so the tip check may need
to be optional, with fallback to other observations and then to a human.
Measured limit: at a generous crop the tip was "not visible" on 3/41 real
telehandlers and 7/23 wrong objects — that answer alone cannot separate them.
Owner has not confirmed the fallback design. Do not implement until confirmed;
it can be scored offline on saved replies with no GPU run.

## S14. Person definition is deliberately permissive (implemented)

A visible human counts with an identifiable feature — head, clearly visible
helmet, hand or leg; a high-vis vest alone does not count; partial figures
count (`CONTEXT.md` → Person (class), owner-approved definition in
`configs/discriminators_three_class.yaml`). Rationale recorded there: later
stages remove false accepts, so the proposer should err permissive.

## S15. Mostly ground/sky/background crop ≠ target (implemented, crop level)

Both approved class definitions reject a crop that is only ground/gravel/sky/
background, or where the crop cuts off the defining part (`configs/classes.yaml`
telehandler + mixer entries). This is the crop-verification ancestor of S5
(sky tiles) — but note S5 is about *tiles before proposing*, which does not
exist yet; do not confuse the two.

---

## Maintenance rule for this file

When a rule changes status, edit its row **and** its section in the same commit,
with the source artifact. When the owner states a new rule in chat, add it here
the same day with today's date and status `OWNER SUGGESTION` until measured.
Numbers quoted from `HANDOFF-ANNOTATION.md` describe the 20-frame telehandler
VLM test unless stated otherwise; sealed-experiment numbers live in
`reports/experiments/DECISION-A4-merge.md` and `improvement-plan.md`.

# Class discrimination happens at proposal time, not on the crop

The model that labels a frame must **choose** a class from the class's own
confusable set, in the tile where the object is largest — instead of affirming
one class in a tight crop afterwards. Measured on the same 20 telehandler
frames: the crop-scale forced choice had a **56–69% false accept**, while the
proposal-stage 12-label choice cut the boxes that need checking from **17.9 to
5.0 per frame** and raised their precision from **12% to 40.4%**, for 6.4 points
of recall. The design rule this produced: *the discrimination must happen where
the object is biggest.*

## Considered options

- **Keep crop verification as the gate** — rejected. It cannot reach the
  retention bar (38/40 = **95%** against B3's 98%), and it is where the
  mixer's 11.2% false accept came from.
- **Zoom the crop before verifying** — rejected. 4× NEAREST changes 16% of the
  answers, loses 2–3 true positives, and does **not** reduce the false accepts.
  Zoom adds pixels, not information: 4× of the same 88 px crop is the same
  blurry photo, bigger.
- **Crop with margin before verifying** — the lever that is left. Production
  crops are **tight** (crop max-side / box max-side = 1.00 on all 1,160
  telehandler crops), so the verifier has never seen a machine's surroundings.
  Measured separately; the crop source is what the verifier is given.

## Consequences

- **The verifier can no longer reject a box on its own for a small class.** It
  may only *route* to a human. A wrong "good" poisons the training set, but a
  wrong "bad" throws away a crop — and the crop is the training data.
- **Bar B2 (false accept ≤ 2%) must be scored against adjudicated ground
  truth**, not against the dataset. The dataset says what is *not* the class
  (the `bad` boxes); it never says what a `bad` crop actually is, because there
  is no `bad_type` field. And a box that nobody ever looked at is not a
  negative at all.
- **The class menu and its discriminators become model-facing text.** They must
  be drafted by an agent, approved by the owner, and hash-locked with the run —
  because the mixer measurement showed the model parrots discriminator text
  back, so a vague discriminator buys a wrong answer rather than a right one.
- **The annotator's prompt carries domain rules, not just a class name.** The
  boom rule (an arm is a machine only when attached to a visible vehicle) was
  already in the telehandler's approved definition but not in the prompt, and
  it was the single largest source of wrong proposals: 19 of 59 unconfirmed
  candidates were poles and slivers, against 0 of 40 confirmed.
- **Detection and naming are separate failures, and they are fixed separately.**
  Measured on the 20 test frames: the annotator put a box on **47 of 47**
  human-good telehandlers but named only **40** correctly — the other 7 became
  `other` ×4, `skid_steer`, `wheel_loader`, `mobile_crane`. The same confusion
  runs the other way (7 wrong-class objects named `telehandler`). So for this
  class the discriminators and the verification stage are the work, not the
  detection, and a metric that lumps the two together ("recall") hides it.
- **What the verifier is given matters more than how big it is.** Production
  crops are tight (crop max-side ÷ box max-side = 1.00 on all 1,160 telehandler
  crops), so the verifier has never seen a machine's surroundings. Padding the
  crop by 50% keeps the true positives and cuts the false accepts; zooming does
  not, and costs true positives.

## Amendment, 2026-11-15 — the verifier asks what it can SEE, and the pipeline computes the class

This ADR said the discrimination must happen where the object is biggest, and
put the forced choice at the proposal stage. That was right about the
*proposal* stage and wrong about the *verifier*: the proposal tile gives the
object 4.8 visual tokens, but the verification crop gives it **native pixels
with margin**, and a native padded crop is a better picture of a 74 px
machine than an upscaled tile is.

Measured on the same 20 telehandler frames, same 76 candidates, scored on the
owner's 35-item adjudication key:

| the question the verifier is asked | true kept | human-`good` kept | **false accept** |
|---|---|---|---|
| 12-label forced choice, the class's own wording, +50% pad | 11/12 | 39/41 | 9/23 = 39.1% |
| 12-label forced choice, the sharpened discriminators, +50% pad | 12/12 | 39/41 | 6/23 = 26.1% |
| **the feature question +150% pad, verdict computed from the answers** | **11/12** | **41/41** | **0/23 = 0.0%** |

The amendment: **the verifier reports observable features, and the pipeline
computes the class from them.** A menu of 12 labels asks the model to make the
same hard discrimination it already failed at the proposal stage, on a smaller
picture. A checklist of observable features splits one hard question into six
easy ones — and the decision rule, which is where the owner's domain
knowledge actually lives, is applied to the answers instead of being asked
for.

**The tip is the signal.** The 23 adjudicated false accepts are mostly boom
lifts (15 of 23 answered `railed platform for people`); the 41 human-`good`
boxes answered `forks` 36 times and `railed platform for people` **zero**
times. That is the owner's own distinction — *"a race platform has also a boom
arm but it has a platform with railing and so on"* — and it is what the
padded view sees and the tight view does not.

### Further consequences

- **Sharper discriminators help and are not enough.** Written as an ordered
  decision procedure from the owner's own wording, they take the forced choice
  from 39.1% to 26.1% and the two-view rule from 30.4% to 13.0%. The bar is
  2%. Wording alone cannot close it.
- **A box that cuts the machine is fixed by measurement, not by a prompt
  rule.** Adding *"the box must enclose the WHOLE machine"* to the proposal
  prompt moved nothing (area ratio p50 0.92 → 0.91). The geometry shows a
  *uniform* 8% linear deficit, not a part that was dropped, so the fix is an
  expansion step calibrated against the human's boxes: **+3% per side**
  brings the median model box onto the median human box (area ratio 1.03,
  coverage 0.96) and costs nothing.
- **A proposal that claims the wrong class can be rescued.** A real
  telehandler the Annotator called `other` never becomes a candidate, so the
  naming error would be permanent. Verifying *every* proposal and promoting
  the ones the feature verdict confirms lifts the naming from 42/47 to 44/47 —
  and adds 140 accepted boxes on objects nobody has looked at. Those are
  category C, not negatives, and they need a human.
- **The human queue is the price of a 0% false accept.** 2.05 boxes per
  frame, against 0.90 under the old rule that accepted 7 wrong objects. Bar
  B5 is not met by either configuration on this class; the verifier is doing
  what it was told to do — it routes, it never rejects.


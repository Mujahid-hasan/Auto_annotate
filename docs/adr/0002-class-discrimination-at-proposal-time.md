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

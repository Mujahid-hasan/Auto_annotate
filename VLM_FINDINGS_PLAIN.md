# Should the big AI model replace our detector?

**Read this one.** The other file (`DEEP_RESEARCH_...md`) is the evidence — every
number there has a source. This file is the answer.

Written 2026-11-17. 59 sources, checked twice.

---

## The words I will use, and nothing else

I will not swap these around. One word = one thing, start to finish.

| Word | Means |
|---|---|
| **photo** | one picture of the site. Yours are about 85 megapixels — roughly 40× a phone photo. |
| **box** | the rectangle drawn around a machine or a person. |
| **the fast model** | YOLO / RT-DETR. The thing that draws boxes. Milliseconds. |
| **the slow model** | the VLM (Qwen3-VL). The thing that looks at a picture and talks about it. Seconds. |
| **tile** | one square piece cut out of the giant photo, because the slow model can't read a whole one. |
| **miss** | a real machine with no box on it. |
| **false alarm** | a box on something that isn't the thing. |
| **sweep** | looking at a photo to find what's there, with no boxes drawn yet. |
| **check** | looking at one already-drawn box and saying yes or no. |

That is the whole vocabulary. If I use another word later, it's in this table.

---

## 1. The answer, in one page

**Don't let the slow model draw the boxes. Let it do the one job the fast model
cannot do: look for what nobody boxed.**

Why not let it draw the boxes:

- **It is about 600× slower.** The fast model takes **2.5 milliseconds** to look at
  one tile. The slow model takes about **1.5 seconds** for the same tile.
- **It costs 200–1,000× more** per 1,000 photos.
- **It is worse at it.** The best of 46 different slow models (they ran the same test
  on all 46 — see §3) scored **0.584**. A plain YOLO on construction photos scored
  **0.81**. Higher is better.
- **It gives different answers on different days.** Run the same photo twice, get
  slightly different boxes. That breaks any promise like "this label set is what we
  produced on Tuesday".

Why the slow model is still worth keeping — and this is the useful part:

> **Our scores can only judge boxes somebody already drew.**

If a machine in a photo has no box, it does not appear in our answer key at all. So
every score we compute says "great" while the machine sits there unlabelled. That is
not a bug in the fast model. It is a blind spot in *how we measure*.

The slow model can look at a photo cold, with no boxes, and say "there's a machine
there". That is the only way to find something nobody ever looked for.

So: **fast model on every photo. Slow model on a small sample, overnight.**

---

## 2. Your two numbers, explained

You asked what these are. Here they are, plainly.

### "47/47"

There were **47 machines in the test photos that really were telehandlers.**
The system drew a box on **all 47.**

It missed none. Detection: perfect on those 20 photos.

### "0/23"

There were **23 boxes that were NOT telehandlers** (an excavator, a crane, a person —
things that looked close enough that we had to check by hand).

The system said "not a telehandler" for **all 23.**

So it made **zero false alarms**. Nothing got waved through as a telehandler that
wasn't one.

### But here is the honest catch

"0 out of 23" does not mean "0%". It means **"somewhere up to 12 in 100"**.

Think of it like this. You flip a coin 23 times and get zero tails. Do you now know
the coin never lands tails? No. You only know it's not an obviously loaded coin.

Same with us. 23 is a small number. To *prove* the false-alarm rate is under 2%, with
95% confidence and zero failures, you need:

> **149 checks, all correct.**

You have 23. That's why the report says **≤ 12.2%** instead of 0%.
This is the cheapest thing you can fix, and it's on the to-do list (§6, task 1).

---

## 3. "Best of 46 slow models" — what that means

Somebody took **46 different slow models** — Qwen, Gemini, Grounding DINO, OWLv2,
Florence, and 41 more — and gave **all of them the same test**: draw boxes on 36
different picture sets. Then they ranked them.

**The winner scored 0.584.** That is the *best any of them could do.* Not a bad run.
Not a bad prompt. The ceiling.

For comparison, a plain old YOLO on construction photos scores **0.81**.

So the headline is not "one slow model had a bad day". It is: **the best slow model
in the world is still behind a normal detector at this job.**

---

## 4. "635 unparsable vs 85 parsable" — what that means

They showed a slow model photos with **more than 10 objects** in them, and asked it to
find them.

The model got stuck in a thinking loop. It rambled. It never stopped.

Out of 720 answers it gave, only **85 could be read as an actual box.**
The other **635 were garbage.**

Read that as: **roughly 9 times out of 10 it burned the electricity and handed back
nothing you could use.**

**Why this matters to you — and why it probably won't happen to you.**

You cut photos into tiles. A tile of a construction site holds a handful of machines,
not forty. The failure starts around **10+ objects in one picture** and gets worse
from there.

So your tiling saves you. You chose tiles because the slow model can't read an 85
megapixel photo — and you accidentally dodged this failure too.

**But it's a live tripwire.** If you ever shrink your tiles, or pack more into each
one, you walk straight into it. That's the warning, not a prediction of doom.

---

## 5. "5–10% of photos, plus every photo where the detector found nothing"

You asked what this even means. Here it is with no jargon.

Two separate jobs. Run both. They answer different questions.

### Job A — check a *sample* of photos

Take **1 in 10 to 1 in 20 photos at random**, and run the slow model on those with no
boxes drawn. Look at whatever it finds that the fast model didn't.

Why a sample and not all 680:

- You don't need every photo to *find* a problem. You need enough photos to *measure*
  how often it happens.
- 1 in 10 of 680 = **68 photos**. At ~65 seconds each that's about **75 minutes
  overnight.** All 680 would be **12–14 hours.**

Think of a health inspector. They don't inspect every restaurant every day. They
inspect a random sample, and that's enough to know whether the city has a problem.

### Job B — check *every* photo where the detector drew zero boxes

This is the important one, and it's cheap.

If the fast model says "this photo has nothing in it", there are only two
possibilities:

1. **It's really empty.** Confirming that is fast and boring.
2. **There's something there and the detector missed it.** That is *exactly* the
   thing you're hunting.

Those photos are where a miss is most likely **by definition**. So you check 100% of
them, and you check them first.

### One line

> **Random sample for "how often do we miss?", every empty photo for "where do we
> miss?"**

---

## 6. What to actually do

### Six things, in order

| # | Task | Why | Cost |
|---|---|---|---|
| **1** | Check **149 non-telehandler boxes** by hand | turns "0 out of 23" into a real "under 2%" claim | ~2 hours of a person |
| **2** | Change `max_model_len` from 65536 to **8192** | the huge setting buys nothing here and steals speed | 1 line, minutes |
| **3** | Split the `other` label into **`unknown_machine`** and **`not_a_machine`** | today both mean the same thing, so unknown machines silently vanish | 1 line, minutes |
| **4** | Re-run the 6 known-wrong photos at **bigger tiles** (1536, 2048) | the SANY telehandler was too small to see — was it *only* too small? | 20 photos |
| **5** | Try **example pictures** in the prompt (not just a description) | your code already has this built and never measured it | 35 boxes |
| **6** | Cluster the leftover "unknown" crops and name the 10 biggest groups | tells you what classes you're missing before you need them | ~1 hour |

Do **1** and **2** today. They cost nothing and change what you're allowed to claim.

### The build, in a picture

```
A NEW PHOTO ARRIVES
│
├─ FAST MODEL · every photo · 2.5 ms per tile
│     YOLO + tiles → boxes, class, confidence
│     The slow model never touches this.
│
├─ SLOW MODEL · overnight · ~65 s per photo
│     On 1-in-10 random photos, and on every photo the fast model found empty.
│     → boxes the fast model missed        (the miss report)
│     → low-confidence leftovers           (the unknown pile)
│
└─ PER BOX · ~1–2 s
      Your existing checker, plus:
      · SAM to tighten the box      (~50 ms per box)
      · an embedding match as a second opinion that isn't the same brain
```

### One thing worth knowing about SAM

Your boxes currently run about **8% too small** (area ratio 0.92), and you fix that
with a hand-tuned **+3% expansion**. That's a magic number.

SAM, asked once per box at ~50 ms, replaces the magic number with the actual edge of
the object — computed per object, not globally.

**Don't** use SAM's "find everything" mode. It fires 1,024 questions per photo at
~50 ms each, which measures **5.6 to 27.5 seconds per photo**. Use it per box, after
something has already found the box.

---

## 7. Where I was wrong, and what doesn't apply to you

You pushed back on three things. Two of them I got wrong. One needs a sharper
version. Here they are straight.

### "Humans rarely miss — bad boxes are blurry or partial crops"

**You're right, and my number was misapplied.**

The "20–30% human error" figure I quoted is from **inspecting products on a factory
line for defects**. It is not "annotators get 20–30% of boxes wrong". Those are
different jobs and I slid one into the other.

Your own observation is more precise than my claim: bad boxes in your set are mostly
**crop quality** problems — blurry, cut off, partial. That's a *picture* problem. It
is a different axis from "did you put the box on the right object".

So: **ignore that number for checking boxes.** It does not describe your people.

The only human-number that survives is a different question — "when someone *sweeps* a
photo for things, do they find them?" — and see below, because even that is smaller
for you than the research implies.

### "Why do we care about rare or unknown objects? We annotate a few known objects."

**Fair. I aimed that at the wrong target.**

I kept saying "unknown machine". You don't have an unknown-machine problem. You have a
**known-class list that will grow later** — and that's a different thing.

Here is the honest sizing:

- Your candidate queue is roughly **half real, half junk**. 47 good boxes out of about
  91 candidates. So when a person sits down to check boxes, about every other one is a
  genuine telehandler.
- The scary research number — humans waving things through — applies at **1% real**.
  You are at **~50% real.**

**So this risk is small for you today.** I over-weighted it. It becomes real in exactly
one situation: **when you sweep a whole photo looking for a class that appears in only
a handful of frames.** That's when people get bored and stop looking.

And that situation is coming — because you said more classes get added later. When you
add a class, you have no detector for it yet. That gap is where the slow model earns
its keep: it can label a new class on a small sample **before** you have trained
anything. That is the real use case for you, not "unknown machines".

### "More classes will be added later"

Good — the design already handles that. Adding a class is **one config entry plus one
folder of crops**, not a code change. The plan above assumes the list grows. Nothing
in it needs rewriting when class number 13 arrives.

---

## 8. What we still don't know

Being clear about the holes, so you don't mistake confidence for proof.

- **Nobody has published this exact test.** I found **no** paper that benchmarks
  Qwen3-VL against YOLO on construction photos. Every accuracy claim here is an
  inference from a *nearby* benchmark, not a direct measurement on your task.
- **We can't score our own detector yet.** You said you don't have access. So the
  projection comes from published numbers plus your own measured speed — which
  matched the prediction almost exactly (predicted 70–420 s/photo, measured 63–73).
  That match is a good sign the model of the system is right.
- **The "give it an example picture" idea is untested.** Your code has the machinery,
  but I found no controlled study of it for this job. Treat task 5 as an experiment,
  not a known win.
- **Cost figures are arithmetic, not bills.** The $19–120 per 1,000 photos comes from
  your measured tokens and a ~$1/hour GPU assumption. Your real numbers will differ.

---

## 9. The one-line answer

**The slow model is a terrible box-drawer and a decent second pair of eyes. Keep the
fast model on the front line, and spend the slow model's time on the photos where
nobody has looked.**

---

## Where the evidence lives

`DEEP_RESEARCH_vlm-vs-detector-for-site-annotation.md` — same conclusions, full
sources, 59 references, and the eight highest-impact numbers independently re-checked
against the original papers. Read that one when you want to argue with someone about a
specific figure.

---

## Glossary of every technical word I used, once

| Word | Plain meaning |
|---|---|
| **mAP** | A single score for "how good is this at drawing boxes". Higher is better. 0.81 beats 0.584. |
| **mAP50** | Same score, but it only counts a box as correct if it overlaps the true box by at least half. |
| **tile** | A square cut out of the giant photo. |
| **SAHI** | The name for the cut-into-tiles trick. Stands for nothing useful. |
| **embedding** | A list of numbers that summarises what a picture looks like, so you can ask "is this the same kind of thing as that one?" |
| **kNN** | "Find the most similar things I've already labelled, and see what they were." |
| **SAM** | A model that outlines an object precisely, pixel by pixel, once you point at it. |
| **DINOv3** | A model that produces those "what does this look like" numbers. It cannot draw boxes. |
| **DINO-X** | A *different* model, from a different company, that *can* draw boxes. The names are confusingly similar and people mix them up constantly. |
| **OOD / novelty** | "This thing is not like anything I know." |
| **prevalence** | How common something is. 1% prevalence = 1 real one in 100 looks. |
| **confidence interval** | The honest range around a measurement. "0 out of 23" really means "up to 12 in 100". |
| **max_model_len** | A server setting for how long an answer is allowed to be. Set too high, it wastes memory on room you never use. |

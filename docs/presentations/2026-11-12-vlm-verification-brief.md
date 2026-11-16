# Vision-Model Verification of Detection Crops — Manager Brief

**Date:** 12 November 2026 · **Scope:** Phase 0 (telehandler) + Confirmation (concrete mixer truck)
**Model:** Qwen3-VL-30B-A3B-Instruct-AWQ, self-hosted on 2 GPUs · **Calls made:** 4,134 · **Machine time:** ≈1.5 h

> Every figure below is read from committed run records (`scores.json`, `curve.csv`, `freeze.json`).
> Only the forward-looking projection in §7 is an estimate, and it is labelled.

---

## 1. The problem

A detector proposes boxes on site footage; a human then opens **every** crop and grades it.
That is the bottleneck — it scales linearly with footage and with the 21 vehicle classes planned,
and a wrong "good" label is not a wasted minute: it enters the training set and teaches the
detector the wrong thing.

| Today, for two classes | |
|---|---|
| Crops reviewed by hand | **1,579** (419 mixer + 1,160 telehandler) |
| Classes on the roadmap | **21** → ≈24,400 crops per annotation cycle |
| Human hours per cycle | **≈20.3 h** (at a deliberately slow 20 crops/min) |

## 2. What we proposed

A vision model that **audits the detector's claims**. It sees the crop image and a written
definition of the class — *not* the detector's claim or confidence score, because an early probe
showed that showing it anchors the model into agreeing.

It answers **good** (auto-accept), **bad** (auto-discard) or **uncertain** (escalate to a human).
Humans review only the uncertain queue.

## 3. The pipeline

```mermaid
flowchart TD
  A["Camera footage<br/>site monitoring + batch dumps"] --> B["Detector proposes boxes<br/>box + class claim + confidence"]
  B --> C["Crops cut<br/>one image per detection"]
  C --> D["Vision model verifies<br/>crop image + class definition only<br/>(no detector claim, no score)"]
  D -->|"good + above dial"| E["Auto-accept<br/>enters positive training set"]
  D -->|"bad"| F["Auto-discard<br/>kept as negative example"]
  D -->|"uncertain / below dial"| G["Human review queue<br/>the ONLY human step"]
  G -->|"grader explains why"| H["Class definition updated<br/>(hash-chained version)"]
  H --> D
  E --> I["Verified dataset<br/>positives + negatives"]
  F --> I
  I --> J["Detector retrained"]
  J --> K["Fewer bad proposals<br/>loop closes"]
  K --> B
```

## 4. The bar, fixed before any result existed (8 Nov 2026)

| Metric | Definition | Bar |
|---|---|---|
| **False accept** | bad crop auto-accepted ÷ all bad crops | **≤ 1%** (decision line) |
| **False reject** | good crop discarded ÷ all good crops | ≤ 10% (owner ceiling) |
| **Touches** | crops a human still decides ÷ all crops | ≤30% PASS · 30–50% MARGINAL · >50% FAIL |

False accept is the strict one on purpose: a false reject costs one crop, a false accept
corrupts the training set. Safeguards: 25% sealed set opened once · labels blind to the model ·
threshold derived mechanically from the data, never hand-picked · hash-chained prompt versions ·
every rate carries numerator, denominator and a 95% Wilson interval · trivial baselines published.

## 5. Results

### Phase 0 — telehandler (823 working / 274 sealed, threshold 0.9)

| | Working (823) | Sealed (274) |
|---|---|---|
| False accept | **0/201 = 0.00%** [0.00, 1.88] | **0/64 = 0.00%** [0.00, 5.66] |
| False reject | 68/622 = 10.93% [8.72, 13.63] | 19/210 = 9.05% [5.87, 13.70] |
| Touches | 389/823 = 47.27% [43.88, 50.68] | 120/274 = 43.80% [38.05, 49.72] |

**Verdict: MARGINAL (provisional).** The sealed quarter confirmed the working set — no downgrade
rule triggered. The key finding: all 25 wrong-but-confident answers arrived at confidence ≤ 0.85,
so a single threshold contained every one of them. The confidence number is untrustworthy on its
own, but usable as a dial.

### Confirmation — concrete mixer truck (246 working / 82 sealed, arm A, threshold 0.0)

| Metric | Value | Bar | Result |
|---|---|---|---|
| Touches | 3/246 = 1.22% [0.42, 3.52] | ≤30% | **PASS** |
| False accept | 1/161 = 0.62% [0.11, 3.43] | ≤1% | **PASS** |
| False reject | 1/85 = 1.18% [0.21, 6.37] | ≤10% | **PASS** |
| Confidence-separation gate | 1 wrong accept at/above the dial | 0 | **FAIL** |

**Verdict: REFUSED.** All three rate bars passed — the best result in the programme — but crop
`c0127` (a pump truck accepted as "good" at confidence 0.85) sat above the derived threshold, so
the threshold was not a genuine safety boundary. We did **not** re-tune the threshold to make the
gate pass; that rule exists precisely for the inconvenient case. The 82 sealed crops were never
opened, so this class has no independent confirmation.

### The correction loop worked

Raw wrongly-accepted bad crops, plain-definition arm: **9 → 4 → 1** across three measurement rounds,
driven by short definition edits written from the grader's own explanation ("a pump truck does not
have a tilted cylinder like a drum"). The plain definition ended up both more accurate and cheaper
than either example-based prompt.

### Combined

| | Crops scored | Cleared automatically | Left for a human | Wrongly accepted |
|---|---|---|---|---|
| Telehandler (sealed, confirmed) | 1,097 | 588 (53.6%) | 509 (46.4%) | 0 |
| Mixer truck (not sealed) | 246 | 243 (98.8%) | 3 (1.2%) | 1 |
| **Total** | **1,343** | **831 (61.9%)** | **512 (38.1%)** | **1** |

> The one wrongly-accepted crop out of 426 bad crops is the crop our own safety gate caught (§5,
> "Confirmation"). It is not in production.

## 6. Speed and scale

~1.3 s per crop on two GPUs (~48 crops/min) · 4,134 calls for the whole programme · 0 malformed
replies ever · one class (≈1,160 crops) ≈ 25 min of machine time · all 21 classes ≈ 8.8 h ·
requests can be parallelised for an estimated 3–4× throughput, not yet used.

## 7. Business case — ESTIMATE

One full cycle, 21 classes × ≈1,160 crops:

| | Today | Conservative (telehandler) | Optimistic (mixer) |
|---|---|---|---|
| Crops a human judges | 24,400 (100%) | 9,272 (38%) | 300 (1.2%) |
| Human hours @ 20 crops/min | ≈20.3 h | ≈7.7 h | ≈0.3 h |
| Machine time, 2 GPUs | — | ≈8.8 h | ≈8.8 h |

Assumptions stated: 21 classes at ~1,160 crops each; a deliberately slow 20 crops/min review rate;
per-class human load from our own measurements. **Not converted to money** — we have no verified
internal cost per annotation hour and would rather show workload than invent a saving.

## 8. What it is worth — the one number you have to supply

The workload figures below are **measured**. The only thing we cannot supply is what an hour of
annotation costs you, so we have not invented one.

| Per annotation cycle (21 classes × ≈1,160 crops) | Today | Conservative (telehandler) | Optimistic (mixer) |
|---|---|---|---|
| Crops a human judges | 24,400 (100%) | 9,272 (38%) | 300 (1.2%) |
| Human hours @ 20 crops/min | ≈20.3 h | ≈7.7 h | ≈0.3 h |
| **Hours returned per cycle** | — | **12.6** | **20.1** |

| Cost per annotation hour | Conservative, per cycle | Optimistic, per cycle |
|---|---|---|
| $25 | $315 | $502 |
| $50 | $630 | $1,004 |
| $100 | $1,260 | $2,008 |

Multiply by your number of cycles per year. The slide deck has a live version of this: type your
hourly rate and cycle count in, and it recalculates.

**Why we do not quote a single figure:** we have no verified internal cost per annotation hour;
the saving depends on whether the freed hours are reabsorbed into more footage (cash saving
smaller, coverage gain real either way); and the spread between our two classes is almost 40×,
so any single number now would be false precision.

## 9. What this does not prove

- **1% is not certified.** Best claim is 0 in 265 bad crops — the 95% ceiling is 1.88%. One crop
  either way moves the headline.
- **Two classes, one site, one scene.** Nothing transfers without its own definition, threshold and run.
- **The mixer's sealed quarter was never opened.**
- **Replies are not perfectly repeatable** (14 of 138 double-sent crops differed; 1 changed a decision).
- **It does not make the detector better.** It cleans up what the detector already produced; recall is
  untouched. **No model was trained** — this is prompting and thresholds.

## 10. Decisions requested

1. **The open safety question.** Candidate (a): raise the mixer threshold to 0.9 — defers the
   failure, false accepts 0/161, human load 19.5%, still PASS, but is the re-tuning we refused to do
   silently and needs explicit approval. Candidate (b): a second-opinion rule above 0.8 confidence —
   structural, generalises better, costs extra calls. *Recommend (b), validated by (a).*
2. **Open the mixer's sealed 82 crops.** ≈2 min of machine time for the independent confirmation the
   class currently lacks. *Recommend yes.*
3. **Choose a third class — deliberately a visually hard one** — and measure it before committing to
   the 21-class rollout. The 1.2% vs 46% spread between our two classes is why.

---

### Sources

`reports/phase0/telehandler/REPORT.md` · `reports/confirmation/concrete_mixer_truck/REPORT.md`
· `reports/.../hitl/freeze.json` · `docs/verification/PHASE-0-PLAN.md` · `docs/verification/CONFIRMATION-PLAN.md`
· Full deck (25 slides, printable to PDF): `docs/presentations/2026-11-12-vlm-verification-brief.html`

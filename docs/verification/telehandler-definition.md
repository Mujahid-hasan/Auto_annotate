# Telehandler — class definition

Status: **approved** by the project owner on 2026-11-08, before any scored run.
Drafted from general knowledge of the class before any crop was viewed, then checked
against thirty-five crops: five good and thirty bad, all spent afterwards.
Ticket: `.scratch/phase0-telehandler/issues/04-telehandler-definition.md`

Not yet wired into `configs/classes.yaml`. That file still holds `concrete_mixer_truck`
only and still uses `flag` where this plan says `uncertain`; both are ticket 05's job,
not this ticket's.

```yaml
telehandler:
  display_name: Telehandler
  label_aliases: [telehandler, Telehandler]
  dataset_dir: telehandler_all_all_20261107_122637
  crop_glob: crops/<status>/<class>/<image-stem>__<box-index>.jpg
  exclusion_file: docs/verification/telehandler-design-set.json   # the 35 spent crops

  must_have: >
    a telescopic boom — one long arm that slides in and out — pivoted low at the rear of a
    self-propelled wheeled chassis, normally carrying forks or a lifting attachment at its tip

  accept: |
    - the boom is visible extended or retracted, from the side, front or a three-quarter view
    - the machine is lifting a load, with forks, a bucket, a winch or a hook at the boom tip
    - the boom is partly occluded by a wall, another vehicle or the crop edge, but its
      telescoping form and the chassis are still identifiable
    - the boom is fully retracted and the machine reads as a compact telehandler rather than a
      forklift
    - the crop is small or slightly soft but the boom and chassis are still recognizable

  reject: |
    # nothing there — 20 of the 30 crops read by a human
    - the crop is only ground, gravel, sky, water or background texture, with no machine
    - the crop is too blurred or too small to identify any object at all

    # a machine is there, but not this one — 10 of the 30 crops read
    - an excavator, or nothing but the boom of one — a boom in frame with no chassis
      is not enough to accept. This is the single most common confusion here: five
      crops, three of them a bare boom
    - a skid steer or bobcat: short wheelbase, a bucket on two arms, no telescopic boom
    - a cement mixer truck: a truck chassis carrying a rotating drum. This class exists
      separately in this repository, so the overlap is real, not hypothetical
    - a water truck or other tanker
    - a utility vehicle, pickup or van
    - a counterbalance forklift: a vertical mast directly ahead of the operator, no boom
    - a wheel loader: a bucket on a short front linkage, not a long telescopic boom

    # kept although not seen in these thirty crops: a false reject is cheap, a false accept is not
    - a boom lift or cherry picker: a boom carrying a basket or platform for a person
    - a mobile crane: a lattice or telescopic jib on a truck chassis, usually much larger
    - a reach stacker or container handler
    - a person, an animal, or a structure with no machine

    # the right machine, but the crop cannot carry the decision
    - the machine is there but the crop cuts off both the boom and the chassis

  confusable: [skid_steer, excavator, cement_mixer_truck, water_truck, utility_vehicle,
               forklift, wheel_loader, boom_lift, mobile_crane, reach_stacker]

  notes: |
    A fully retracted boom is the hardest case — it looks like a forklift. The distinguishing cue
    is the boom pivot low at the rear of the chassis, rather than a mast standing directly ahead
    of the operator. Forks plus a boom tip with no chassis visible is not enough to accept: any
    forklift could produce that.

    The same rule catches the most dangerous crops in this set: an excavator boom with no chassis
    (tiles 7, 12 and 17 — three separate crops). A long arm crossing the frame is not evidence of
    a telehandler. The chassis and the boom pivot have to be in the crop, or the answer is
    uncertain, not good.

    Nothing in the labels records what a `bad` crop actually is, so any "confused with X"
    breakdown is the model's self-report, not ground truth. The list above comes from a human
    read of the thirty-five design crops, not from the labels.

  checklist:
    - key: boom_visible
      question: is a telescopic boom visible — one long arm that slides out, pivoted low at the back of the machine?
    - key: competing_structure
      question: is a vertical forklift mast, a front bucket, a crane jib or a person-basket visible instead?
    - key: chassis_visible
      question: is the wheeled chassis visible enough to identify a self-propelled machine?
    - key: crop_quality
      question: is the crop clear, partial, or unrecognizable?
      options: [clear, partial, unrecognizable]

  checklist_aliases:
    target_part: boom_visible
```

## What the thirty-five crops showed

Two attempts. The first failed and is recorded so it is not repeated.

**Attempt 1 — pixel contrast. Failed as a proxy.** The five good crops set a
contrast floor of 27.0, and 16 of 30 bad crops fell below it, which looked like a
clean "contains no object" signal. It is not. Checked against a human read of 18
crops, the contrast class agreed on object-versus-no-object for only **8 of 18**.
Busy gravel and blurred texture carry as much contrast as a machine: tile 30 has the
highest contrast of any bad crop and is ground, and tile 13 is blurred and
high-contrast. Contrast is therefore not used to classify anything, and the counts
it produced are withdrawn.

**Attempt 2 — a human read of the crops that contained something.** Recorded tile by
tile in `docs/verification/telehandler-crop-reads.json`.

| what the crop actually contains | tiles | count |
|---|---|---|
| nothing — ground, gravel, sky, texture | 6, 8, 16, 19, 21, 22, 23, 24, 26, 27, 29, 31, 32, 34, 35 | 15 |
| ground or blur, cannot tell which | 28, 30 | 2 |
| blurred beyond identification | 13, 15, 20 | 3 |
| skid steer / bobcat | 9, 14 | 2 |
| excavator, including three where only the boom is in frame | 7, 10, 12, 17, 33 | 5 |
| water truck | 11 | 1 |
| utility vehicle | 18 | 1 |
| cement mixer truck | 25 | 1 |

Of the thirty crops, **ten contain a machine that is not a telehandler** and twenty contain
nothing identifiable. The wrong-machine cases are not a rare minority: one bad crop in three
shows a different machine.

**Excavator is the single biggest confusion, five of thirty, and three of those five are a bare
boom with no chassis** — tiles 7, 12 and 17. That is the finding that changes the definition. A
long arm crossing the frame is exactly what a "must have a telescopic boom" rule accepts, and
three separate crops in this set would be waved through as good on that rule alone.

**Cement mixer truck** is worth naming outside this class too: it is a class already present in
this repository, so the telehandler/mixer overlap is real rather than hypothetical.

## What the thirty-five crops did not settle

Nothing about the bad side is now unread. What remains unsettled is the accept side: all five
good crops were easy, and no hard positive was tested.

## Deliberate omissions

**No `target_fully_in_frame` item.** The mixer has one. For a telehandler the boom is usually
extended past the crop edge, so that question would be answered "no" most of the time and would
manufacture spurious deferrals. Dropped on purpose.

## What is a guess

| reject case | basis |
|---|---|
| nothing there — ground, sky, blur | **observed**, 20 of 30 crops read |
| excavator, including a bare boom | **observed**, 5 crops: 7, 10, 12, 17, 33 |
| skid steer / bobcat | **observed**, tiles 9 and 14 |
| water truck / tanker | **observed**, tile 11 |
| utility vehicle / pickup | **observed**, tile 18 |
| cement mixer truck | **observed**, tile 25 — and it is a class of its own in this repository |
| forklift | assumption — the classic confusion, not seen in these 30 crops |
| wheel loader | assumption — not seen in these 30 crops |
| boom lift / cherry picker | assumption — not seen |
| mobile crane | assumption — not seen |
| reach stacker / container handler | assumption — not seen, may never appear |

The assumption rows stay because a false reject is cheap and a false accept is not. They
cost a line of prompt, nothing else. They are marked so nobody later mistakes them for
findings.

## Known weakness

All thirty bad crops have now been read, so the reject list matches what this sample
contains. Thirty is still a sample of 265, and a confusion absent here can appear in the
rest.

Ten of thirty contain a machine that is not a telehandler. That is enough to build a
taxonomy from, but not enough to call it complete.

The five good crops are all that was checked on the accept side, and all five were easy.
A definition that accepts five crops has not been tested against a hard positive.




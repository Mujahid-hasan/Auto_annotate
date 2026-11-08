# Telehandler — class definition DRAFT

Status: awaiting approval. Not yet in `configs/classes.yaml`.
Written from general knowledge of the class. No dataset crop has been viewed.
Ticket: `.scratch/phase0-telehandler/issues/04-telehandler-definition.md`

```yaml
telehandler:
  display_name: Telehandler
  label_aliases: [telehandler, Telehandler]
  dataset_dir: telehandler_all_all_20261107_122637
  crop_glob: crops/<status>/<class>/<image-stem>__<box-index>.jpg
  exclusion_file: none   # no crops used in prompt development for this class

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
    - a counterbalance forklift: a vertical mast and lifting carriage directly ahead of the
      operator, no telescopic boom
    - a boom lift or cherry picker: a boom carrying a basket or platform for a person
    - a wheel loader or skid steer: a bucket or forks on a short front linkage, not a long boom
    - a mobile crane: a lattice or telescopic crane jib on a truck chassis, usually much larger
    - a reach stacker or container handler
    - an excavator, backhoe loader, road roller, dumper or concrete pump
    - a person, an animal, or a structure with no machine
    - an unrecognizable fragment, or a crop that is mostly ground, sky or background
    - the machine is there but the crop cuts off both the boom and the chassis

  confusable: [forklift, boom_lift, wheel_loader, skid_steer, mobile_crane, reach_stacker, excavator]

  notes: |
    A fully retracted boom is the hardest case — it looks like a forklift. The distinguishing cue
    is the boom pivot low at the rear of the chassis, rather than a mast standing directly ahead
    of the operator. Forks plus a boom tip with no chassis visible is not enough to accept: any
    forklift could produce that. Nothing in the labels records what a `bad` crop actually is, so
    any "confused with X" breakdown is the model's self-report, not ground truth.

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

## Deliberate omissions

**No `target_fully_in_frame` item.** The mixer has one. For a telehandler the boom is usually
extended past the crop edge, so that question would be answered "no" most of the time and would
manufacture spurious deferrals. Dropped on purpose.

## What is a guess

| reject case | confidence |
|---|---|
| forklift | high — the classic confusion |
| boom lift / cherry picker | high — same silhouette, different tip |
| wheel loader, skid steer | high — common on the same sites |
| excavator, backhoe, dumper | high — the labels call these `bad` in the mixer set |
| mobile crane | medium — depends on site |
| reach stacker / container handler | low — port equipment, may never appear |

The low-confidence ones stay in the list because a false reject is cheap and a false accept is
not. They cost a line of prompt, nothing else.

## Known weakness

Five bad crops is a weak check on a 295-crop bad set. The 10-crop review will confirm the wording
reads sensibly; it will not prove the reject list is complete. The real test is the false-accept
error analysis after the run — if a whole confusion category is missing, it will show up there as
a cluster, and the definition gets amended before the next class.

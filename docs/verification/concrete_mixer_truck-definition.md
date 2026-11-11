# Concrete Mixer Truck — class definition

Status: **approved** by the project owner on 2026-11-10, before any scored run.
Drafted from the 20 design crops the owner kept (screened from a 63-crop
screening pool drawn from the 386-box eligible pool). The reject list is
grounded in the "because X" reasons recorded during screening.

## Definition (as in configs/classes.yaml)

must_have: a large rotating mixing drum mounted on the truck chassis, usually
behind the cab, carried at an angle and often with a ladder, chute or visible
rear opening

accept:
- the drum is visible from the front, side or rear, including a partial view
- a rear view that shows the drum's opening, chute or discharge funnel
- the drum is partly occluded (by a wall, another vehicle, the frame edge) but
  its shape and mounting are still identifiable
- the crop is small or slightly blurry but the drum is still recognizable

reject:
- a concrete pump truck: boom arm and pipeline, no rotating drum
- a dump/tipper truck: open box body that tilts
- a flatbed, chassis cab, tanker, box van or trailer
- a mobile crane, excavator, loader, roller or forklift
- a person, an animal, or a structure with no vehicle
- an unrecognizable fragment, or a crop that is mostly ground / sky / background
- the vehicle is there but the crop cuts off the drum entirely

confusable: [concrete_pump_truck, dump_truck, flatbed_truck, tanker_truck,
mobile_crane, road_roller, excavator]

## What the 20 kept design crops showed

Kept crops split into two groups (corrected 2026-11-10 against
`design_set.json`; the original paragraph miscounted and mixed in
screened-but-not-kept tiles):
- 5 good: concrete mixer trucks with a rotating drum visible.
- 15 bad: all concrete pump trucks (boom arm, no drum) — the dominant
  confusion, one of them docked with a mixer's rear.

Concrete pump truck is by far the main confusion (the boom arm reads as a drum
at a glance). The reject list names it first. The other reject entries (dump
truck, excavator, crane, loader, utility vehicles, ground/blur/background) are
grounded in the owner's "because X" reasons on the screened-but-not-kept tiles,
not in the kept set itself.

Screening record note: the owner marked 25 tiles "yes" on the sheet; 5 of them
(tiles 1, 2, 4, 10, 14) were contaminated crops already excluded by the
ticket-04 preflight, so they could not be kept and are not in the spent set
(they are excluded from scoring via the contaminated list instead). The
screening pool tool drew from a partition that did not apply the contaminated
list — recorded here so the 63-vs-58 spent arithmetic is auditable.

## Deliberate omissions

No `target_fully_in_frame` checklist item beyond the existing one — the drum is
usually the largest feature and cropping it is common; a hard in-frame rule
would over-defer. (Mixer keeps `target_fully_in_frame` in its checklist for
the dial; see classes.yaml.)

Confusable note (owner decision 2026-11-10): `flatbed_truck`, `tanker_truck`
and `road_roller` appear in no recorded screening reason — they are
precautionary entries. The owner reviewed this and chose to keep the list and
the definition exactly as locked; the prompt hash is unchanged.

## Prompt hash (arm A, definition only, raw bytes)

`a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af`

Rendered from `configs/classes.yaml` (concrete_mixer_truck entry) via
`scripts/stage.py:render_prompt(cfg, templates, None)`, hashed over UTF-8
bytes. Arm B/C hashes are recorded once their example sets are staged.

## Prompt hashes (arms B/C, staged 2026-11-11, ticket 08)

- arm B (definition + 10 examples, slots x01-x10):
  `6ebb61539deb635fefaaef4e0d638ff1ccce6236255b8e3e7899b322f4a62b3a`
- arm C (definition + 19 examples, slots x01-x19):
  `2eaa47102a70e7b96ce1f0e292dd33fcd1605027b0643baac0bf1ef5199b96ca`

Examples: B = round(386 x 2.5%) = 10 (5 good + 5 bad), C = round(386 x 5%) = 19
(5 good + 14 bad), drawn from the 20 kept design crops in tile order. Owner
decision 2026-11-11 (gate 03-server-go chat): the examples line is count-free
("Labelled examples were used to check this definition and are not scored.")
so it is accurate for both arms; arm A's locked hash is unaffected.

## Approval

Approved by the project owner on 2026-11-10, before any scored run. Prompt
hash (arm A) recorded above; arm B/C hashes recorded above once their example
sets were staged (ticket 08, 2026-11-11).
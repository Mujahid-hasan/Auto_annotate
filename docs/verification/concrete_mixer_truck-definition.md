# Concrete Mixer Truck — class definition

Status: **approved** by the project owner on 2026-11-10, before any scored run.
design crops (screened from a 63-crop screening pool drawn from the 386-box
eligible pool). Confusable list comes from the "because X" reasons recorded
during screening, not from guesses.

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

Kept crops split into two groups:
- 7 good: concrete mixer trucks with a rotating drum visible.
- 13 bad: concrete pump trucks (boom arm, no drum) — the dominant confusion,
  often docked with a mixer's rear; also dump trucks, excavators, a vacuum
  truck, a Franna crane, a Bobcat, utility vehicles, a vacuum truck, ground,
  blur, and background.

Concrete pump truck is by far the main confusion (the boom arm reads as a drum
at a glance). The reject list names it first.

## Deliberate omissions

No `target_fully_in_frame` checklist item beyond the existing one — the drum is
usually the largest feature and cropping it is common; a hard in-frame rule
would over-defer. (Mixer keeps `target_fully_in_frame` in its checklist for
the dial; see classes.yaml.)

## Prompt hash (arm A, definition only, raw bytes)

`a7072c812db915a96d1a928be82cd74566663dbe3735abe53ec4a6c2594bf6af`

Rendered from `configs/classes.yaml` (concrete_mixer_truck entry) via
`scripts/stage.py:render_prompt(cfg, templates, None)`, hashed over UTF-8
bytes. Arm B/C hashes are recorded once their example sets are staged.

## Approval

Approved by the project owner on 2026-11-10, before any scored run. Prompt
hash (arm A) recorded above; arm B/C hashes follow once their example sets
are staged (ticket 07).
"
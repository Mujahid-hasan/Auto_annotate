# Person crop definition — APPROVED 2026-11-25

**Status:** approved by the owner on 2026-11-25. Prompt hash-locked below. No run may use a prompt whose `prompt_sha256` differs from this value.

**Scope:** crop verification only (path 1). The model receives one tight crop and decides whether it is `good` or `bad` for the class `person`. It does not draw boxes and does not see the full frame.

## Definition

A **person** is a human being visible in the crop and clearly identifiable as human.

- `good` when any of these hold:
  - head and shoulders are visible;
  - around half the body is visible, even if partly occluded;
  - only the top part is visible, but a clear distinctive human feature (for example a hat or helmet with head and shoulders) makes the person unmistakable;
  - the person is squatting, crouching or in another posture, provided enough of the body is visible;
  - a worker is mostly hidden by a machine, provided a good portion (head, arm and/or torso) is visible and clearly identifies a human.
- `bad` when no person is visible, or the crop shows only a machine, a sign, a shadow, a printed/photographed person, or a tiny fragment with no distinct human feature.

## Boundaries resolved by the owner

1. Occlusion: around half the body is the working threshold; a distinct identifying feature (e.g. a clear hat on a visible top half) is enough when the body is hidden.
2. Head-and-shoulders-only crops count as `good`.
3. A mostly hidden worker counts as `good` when a good portion is visible and clearly human.
4. Squatting and crouching postures count; posture alone never makes a crop `bad`.

## Prompt

`configs/prompts/person-crop-verification.txt` — blind: no detector claim and no detector confidence are shown to the model (design rule D1). JSON braces are doubled so the template can be rendered with `.format()`.

**`prompt_sha256`: `d3e6f780f1d5b0a7340754a99fdbb99006886184e4db8dd98781f88597c35c8a`**

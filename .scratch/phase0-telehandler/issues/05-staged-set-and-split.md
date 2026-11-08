# 05 — Staged set, split and label-free manifests

**What to build:** Turn the eligible boxes into two disjoint image-level sets — roughly 75%
working and 25% held back — with opaque identifiers, and render both prompts. Delivers a manifest
a runner can consume without ever seeing a human label.

**Blocked by:** 03 (Integrity preflight), 04 (Telehandler definition).

**Status:** resolved

- [x] The split is by image; every crop of one image lands on the same side
- [x] Images whose basenames collide stay together on one side
- [x] No label appears in any staged identifier, filename or directory name
- [x] Working and held-back sizes are printed and match expectation
- [x] Both prompts render and their hashes are recorded
- [x] The held-back set produces no readable manifest yet — only its size is known

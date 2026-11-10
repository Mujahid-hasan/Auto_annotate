# 05 — Design-set screening tooling + owner session

**What to build:** a contact sheet of ~15% of the eligible pool for the owner to
screen; the most confusing ~8% kept for the definition/reject list; every screened
crop recorded as spent. The "because X" behind each bad crop is captured here —
labels alone never carry it.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Screening pool size computed as ~15% of ticket 04's measured eligible pool;
      the arithmetic (pool × 15% → count) pasted. Composition ~15% good / ~85% bad,
      spread across groups and time — selection rule written down before looking.
- [ ] Contact sheet rendered outside the dataset folder; owner screens it
      (HUMAN GATE — ticket cannot resolve without the owner's recorded selections).
- [ ] Kept set = most confusing ~8% of the pool (arithmetic pasted); ALL screened
      crops, kept or not, written to the spent/exclusion file with box ids.
- [ ] For each kept bad crop, the owner's "because X" reason recorded — this feeds
      the reject list in ticket 06.
- [ ] Label-hygiene scan: zero label tokens (`good`/`bad`/`unjudged` as label
      values) in any generated filename or manifest record. Paste the scan output.
- [ ] Spent-set sha256 recorded; it is an input to ticket 07's split.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `05:`.
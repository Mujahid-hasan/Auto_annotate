# 14 — Open the sealed box, once (separation of duties)

**What to build:** the held-back quarter through the winning arm at the fixed dial,
scored mechanically against pre-registered downgrade rules — by a session that did
no tuning. The box opens once and never again.

**Blocked by:** 11, 13b (13 resolved OR skipped-with-record)

**Status:** ready-for-agent

- [ ] HUMAN PRESENT at opening (Phase 0 pattern). Preconditions checked BY CODE
      before any send: separation gate passed (ticket 11), card frozen (ticket 13),
      carry-forward prompt hashes match the frozen definition, no `box_opened`
      marker exists. Any failure → FATAL, zero sends.
- [ ] SEPARATION OF DUTIES (inherent, board rule R5): this ticket runs in its own
      fresh session like every ticket — it reads the carry-forward record, the
      pre-registered rules, and the staged held-back set, and makes no tuning
      decisions. Scoring is the committed script applying fixed rules.
- [ ] Held-back staged label-free; winning arm only; fixed dial; temperature 0.1;
      complete-record count pasted; zero invalid JSON.
- [ ] Labels joined LOCALLY after replies exist; join hash-verified.
- [ ] Downgrade rules applied verbatim (sealed FA > 2× working AND > 2%; flag rate
      > working + 10 points); twins-allowed AND strict columns; console output
      pasted.
- [ ] `box_opened.json` written with timestamp; re-open refusal TESTED: a second
      attempt exits FATAL (paste the refusal output).
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted. Ticket cannot resolve without it.
- [ ] ORCHESTRATOR PLUG-IN: this step wired into ticket 03's state machine
      as a named stage invoking this ticket's committed script (no duplicated
      math); `--dry` exercise covers the stage; the independent fallback
      command still resolves this ticket's criteria.
- [ ] One commit, message starts `14:`.
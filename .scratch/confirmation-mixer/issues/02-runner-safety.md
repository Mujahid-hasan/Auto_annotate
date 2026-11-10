# 02 — Runner safety: single-instance lock, resume, automatic GPU release

**What to build:** the run wrapper makes the ticket-09 double-send incident
impossible, survives interruption without re-sending, and ALWAYS returns the GPUs:
server stopped and memory verified released on completion AND on failure.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Lock: while one runner holds the lock, a second instance exits FATAL with a
      clear message. Demonstrate with two real concurrent processes; paste both
      console outputs.
- [ ] Resume: interrupt a run mid-flight, restart, prove zero duplicate sends
      (completed-crop count before/after, pasted). Reuse Phase 0's
      earliest-reply-per-crop rule if any overlap is ever detected.
- [ ] Automatic shutdown in a finally-style path: run completion, run failure, and
      Ctrl-C all stop the server (QUICKSTART §5 procedure: tmux C-c, kill-window)
      and then verify release with
      `nvidia-smi --query-gpu=index,memory.used --format=csv` — GPUs 1,2 at idle
      baseline (~4 MiB). Demonstrate all three paths; paste the nvidia-smi output
      for each. GPU 5 (miraz's) must be untouched in every output.
- [ ] A run ticket may not be marked resolved without its pasted GPU-release
      output — this rule is referenced by tickets 07, 08, 09, 11, 12, 13.
- [ ] Lock/resume logic covered by tests where deterministic; process-level demos
      for the rest. Paste test summary.
- [ ] No sends of dataset crops in this ticket (use a stub or the smallest possible
      probe); no dataset writes.
- [ ] One commit, message starts `02:`.
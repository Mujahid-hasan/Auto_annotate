# 14b — Sealed opening RUN: 82 × arm-a once, diagnostic score (no new code)

Split from 14 (owner-authorized 2026-11-12, R9): 14a BUILT, this chat RUNS.
No acceptance criterion changed — criteria were only distributed. Fresh
session, separation of duties inherent (R5): no tuning decisions, no new code.

**Owner override (verbatim — record at gate `06-sealed-go`):**
"the owner authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, not a
certification — they have abundant unannotated data and will validate the next
card on fresh data, so the 82 are expendable. This consciously overrides plan
§7 ('no sealed opening on separation failure'). The verdict stays REFUSED; the
sealed number is informational. Score the refused CANDIDATE arm-a @ dial 0.0
(kept as evidence in hitl/freeze.json); there is no carry_forward.json."

Gate answer mapping (both verbatim substrings of the owner decision — never
paraphrase): Q1 (authorise opening once, winning arm + fixed dial) = the
authorization + override + "verdict stays REFUSED; sealed number is
informational" sentences; Q2 (confirm dial and arm) = "Score the refused
CANDIDATE arm-a @ dial 0.0 (kept as evidence in hitl/freeze.json); there is no
carry_forward.json."

**Blocked by:** 14a

**Status:** blocked

- [ ] HUMAN PRESENT at opening (Phase 0 pattern). Gate `06-sealed-go` recorded
      verbatim (owner words above) BEFORE any send; preconditions re-checked
      by the committed script (14a) — any failure → FATAL, zero sends.
- [ ] Server via `run_safety.py --manage-server` (GPUs 1,2 only, port 9013);
      82 held crops × arm-a EXACTLY ONCE; complete-record count pasted; zero
      invalid JSON; temp 0.1, native bytes, MAXLEN 8192.
- [ ] Labels joined LOCALLY after replies exist, hash-verified (script does
      it; paste the console output). Downgrade rules verbatim; twins-allowed
      AND strict columns; console output pasted. Verdict stays REFUSED — the
      sealed number is informational, never a promotion.
- [ ] `box_opened.json` written with timestamp; re-open refusal TESTED live:
      a second attempt exits FATAL (paste the refusal output).
- [ ] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted (GPUs 1,2). Ticket cannot resolve without it.
- [ ] Independent fallback command still resolves the criteria (orchestrator
      stage + `--dry` proof were done in 14a).
- [ ] Resolve: paste all outputs here, board rows 14a/14b → resolved, one
      commit `14b:`, HANDOFF refresh → ticket 15 finalization (sealed section
      + owner-review addendum). Never edit the frozen card; no round 3.

---

## Procedure (independent fallback — no new code)

The real dir has no orchestrator state (tickets 04–13b ran via fallback), so
the `orchestrator.py answer` CLI cannot be used (it requires a waiting gate in
state). Record the gate the same way ticket 09 recorded `03c`: call the
orchestrator's own gate functions directly, then run the committed 14a script
under the ticket-02 wrapper. Both the orchestrator stage and this fallback
invoke the identical committed runner.

**1. Record gate `06-sealed-go` verbatim BEFORE any send.** `ensure_gate`
creates the blank sheet; fill the two `Answer:` slots with the owner words
below (never paraphrase); `read_gate` ingests → `gate.json` status `answered`,
`answer_file_sha256` = sha256 of the filled `answers.txt` bytes. The runner
reads `gate.json` by path and re-verifies that hash fail-closed.

```python
import pipeline, orchestrator as orch
ctx = pipeline.resolve("concrete_mixer_truck")
spec = orch.GATES["06-sealed-go"]
orch.ensure_gate(ctx.out_dir, spec, "concrete_mixer_truck", dry=False)
p = ctx.out_dir / "gates" / "06-sealed-go" / "answers.txt"
q1 = ("the owner authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, not a "
      "certification — they have abundant unannotated data and will validate "
      "the next card on fresh data, so the 82 are expendable. This consciously "
      "overrides plan §7 ('no sealed opening on separation failure'). The "
      "verdict stays REFUSED; the sealed number is informational.")
q2 = ("Score the refused CANDIDATE arm-a @ dial 0.0 (kept as evidence in "
      "hitl/freeze.json); there is no carry_forward.json.")
text = p.read_text(encoding="utf-8")
text = text.replace("\nAnswer:\n", f"\nAnswer: {q1}\n", 1)
text = text.replace("\nAnswer:\n", f"\nAnswer: {q2}\n", 1)
p.write_bytes(text.encode("utf-8"))
gr = orch.read_gate(ctx.out_dir, spec)
assert gr.status == "answered", gr
```

**2. Live opening — 82 held crops × arm-a exactly once** (server auto-managed,
GPUs 1,2 only, port 9013; ~105 s start + ~2–4 min send). The runner re-checks
every precondition by code, sends, writes `box_opened.json` AFTER 82/82, then
joins labels LOCALLY (hash-verified) and writes `sealed_scores.json`:

```
python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck \
  --manage-server -- python scripts/run_sealed_confirmation.py run --class concrete_mixer_truck
```

Paste: complete-record count (82/82), zero invalid JSON, the downgrade-rule
console (twins-allowed AND strict), verdict REFUSED, headline provisional.

**3. Re-open refusal — TEST LIVE.** Run the identical command again; it must
exit FATAL rc 1 (marker + scores present), zero sends, `sealed.jsonl` bytes
unchanged. Paste the refusal output.

**4. Automatic GPU release proof.** Paste `gpu_release.json` (`released=true`,
`inner_rc=0`), `nvidia-smi` GPUs 1,2 at idle baseline (~4 MiB), and port 9013
refused on a one-shot check. Ticket cannot resolve without it.

Never edit the frozen card; no round 3; nothing written inside any dataset
folder; `ssh.json` / `.opencode/` / `.planning/` never added; no SSH polling;
`httpx trust_env=False`.
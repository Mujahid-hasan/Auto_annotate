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

**Status:** resolved

- [x] HUMAN PRESENT at opening (Phase 0 pattern). Gate `06-sealed-go` recorded
      verbatim (owner words above) BEFORE any send; preconditions re-checked
      by the committed script (14a) — any failure → FATAL, zero sends.
- [x] Server via `run_safety.py --manage-server` (GPUs 1,2 only, port 9013);
      82 held crops × arm-a EXACTLY ONCE; complete-record count pasted; zero
      invalid JSON; temp 0.1, native bytes, MAXLEN 8192.
- [x] Labels joined LOCALLY after replies exist, hash-verified (script does
      it; paste the console output). Downgrade rules verbatim; twins-allowed
      AND strict columns; console output pasted. Verdict stays REFUSED — the
      sealed number is informational, never a promotion.
- [x] `box_opened.json` written with timestamp; re-open refusal TESTED live:
      a second attempt exits FATAL (paste the refusal output).
- [x] AUTOMATIC GPU RELEASE: server stopped, nvidia-smi idle-baseline output
      pasted (GPUs 1,2). Ticket cannot resolve without it.
- [x] Independent fallback command still resolves the criteria (orchestrator
      stage + `--dry` proof were done in 14a).
- [x] Resolve: paste all outputs here, board rows 14a/14b → resolved, one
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

---

## Evidence (pasted, 2026-11-12)

**Environment before any send:** port 9013 refused; `nvidia-smi` on the server
host showed GPUs 1,2 at 4 MiB (GPU 0 and 5 untouched: 4 MiB / 3308 MiB — miraz's);
no repo runner process running. The read-only preflight correctly FATAL'd at the
missing gate first, proving the fail-closed path:

```
$ python scripts/run_sealed_confirmation.py preflight --class concrete_mixer_truck
FATAL: missing ...\gates\06-sealed-go\gate.json; the owner's sealed-go override
(gate 06-sealed-go) is a precondition for opening
exit=1
```

**Gate `06-sealed-go` recorded verbatim BEFORE any send** using the ticket-09
fallback pattern (`orch.ensure_gate` → fill both `Answer:` slots →
`orch.read_gate`). A one-off recording script (kept outside the repo, deleted
after use) asserted that the joined two answers equal the ticket's owner-override
block after whitespace normalisation, so no paraphrase was possible; the stored
bytes were re-read and checked for the real characters (em dash U+2014, section
sign U+00A7). No new repo code.

```
Verbatim check PASSED against 14b-sealed-run.md
Gate 06-sealed-go: status = answered
answer_file_sha256 = d4e634a99cd16c2965d6b7f99b0b34a622a07c1ca34f7764a5a48b4980559291
answered           = 2026-11-12T14:52:16+00:00
Q1 = the owner authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, not a
     certification — they have abundant unannotated data and will validate the
     next card on fresh data, so the 82 are expendable. This consciously overrides
     plan §7 ('no sealed opening on separation failure'). The verdict stays
     REFUSED; the sealed number is informational.
Q2 = Score the refused CANDIDATE arm-a @ dial 0.0 (kept as evidence in
     hitl/freeze.json); there is no carry_forward.json.
```

Preflight with the gate recorded — every precondition green, still zero sends:

```
=== SEALED OPENING PREFLIGHT (ticket 14a build; read-only, zero sends) ===
Freeze: round-cap, carry-forward REFUSED; candidate arm-a @ dial 0.0
(evidence only — there is no carry_forward.json)
Owner override (gate 06-sealed-go, verbatim): {... Q1/Q2 as recorded above}
Card v02 hash-verified against the freeze; prompt hashes over raw bytes:
  arm-a: e067de94c2196c9b37d2a16d3accd0a6108bea4f779725af5021a256f9ad1929
  arm-b: f9068c753ccf0b8683a887c2713a4ab551a2bf117ffd6465a0fcb643c452cdd0
  arm-c: 9991262dc5cf3a2586ccd75c1ef95d102ffeb85995f6005de441608369bfb3b4
Image policy: max_side=0, native bytes; window 8192; temperature 0.1
Held crops to send: 82 (47 images), arm-a only, exactly once each
box_opened.json absent: the box has never been opened.
ZERO SENDS in this ticket; the server stays stopped.
exit=0
```

**The live opening** (ticket-02 wrapper, server auto-managed, GPUs 1,2, port 9013,
MAXLEN 8192; console progress stream was buffered by the terminal — the run
summary and the artifact files below are authoritative):

```
$ python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck \
    --manage-server -- python scripts/run_sealed_confirmation.py run \
    --class concrete_mixer_truck

=== MEASUREMENT SUMMARY (no rates - error analysis only) ===
Matrix complete: 82/82 pairs (82 held crops x 1 arms)
Seeded rows: 0; all arms sent under this prompt bundle
Requests this invocation: 82; invalid JSON: 0; downscaled: 0
prompt_tokens max=3138 avg=1182.0; latency avg=1.61s max=21.6784s; all_fit=True
Owner decisions recorded verbatim (sealed_go override)
Metadata: ...\sealed_run.json
Wrote box_opened.json (create-once): the box is open, exactly once.
Validated: 82 sealed arm-a records; prompt/manifest/freeze hashes match.
Fixed dial applied unchanged: t=0.0 (arm-a, twins-allowed). No sweep, no re-tuning.
Identity re-derived from split seed 20261110: working mapping byte-equal (246
entries), held manifest byte-equal (82 entries). Labels joined locally after
replies, hash-verified.

=== twins-allowed: working vs sealed at t=0.0 (Wilson 95% both sides) ===
 false_accept: working 1/161 = 0.0062 [0.0011, 0.0343] | sealed 1/57 = 0.0175 [0.0031, 0.0929]
 false_reject: working 1/85 = 0.0118 [0.0021, 0.0637] | sealed 1/25 = 0.0400 [0.0071, 0.1954]
         flag: working 2/246 = 0.0081 [0.0022, 0.0292] | sealed 1/82 = 0.0122 [0.0022, 0.0659]
     coverage: working 244/246 = 0.9919 [0.9708, 0.9978] | sealed 81/82 = 0.9878 [0.9341, 0.9978]
      touches: working 3/246 = 0.0122 [0.0042, 0.0352] | sealed 2/82 = 0.0244 [0.0067, 0.0846]
population: working n=246 (good 85 / bad 161) | sealed n=82 (good 25 / bad 57)
bar at the dial: working -> PASS (provisional) | sealed -> FAIL
FA rule  : sealed FA > 2x working FA AND sealed FA > 2% -> triggered=False
flag rule: sealed flag rate > working flag rate + 10 points -> triggered=False
Downgrades: 0; working PASS (provisional) -> final PASS (provisional, informational)
FR at the dial: 1/25 = 0.0400 [0.0071, 0.1954] vs ceiling 0.1 -> breach=False (informational)

=== strict: working vs sealed at t=0.0 (Wilson 95% both sides) ===
Strict column drops 11 crops from example images:
['c0067', 'c0068', 'c0084', 'c0085', 'c0086', 'c0087', 'c0130', 'c0131',
 'c0207', 'c0208', 'c0209']
 false_accept: working 1/156 = 0.0064 [0.0011, 0.0354] | sealed 1/51 = 0.0196 [0.0035, 0.1030]
 false_reject: working 1/78 = 0.0128 [0.0023, 0.0691] | sealed 0/20 = 0.0000 [0.0000, 0.1611]
         flag: working 2/234 = 0.0085 [0.0023, 0.0306] | sealed 1/71 = 0.0141 [0.0025, 0.0756]
     coverage: working 232/234 = 0.9915 [0.9694, 0.9977] | sealed 70/71 = 0.9859 [0.9244, 0.9975]
      touches: working 3/234 = 0.0128 [0.0044, 0.0370] | sealed 2/71 = 0.0282 [0.0078, 0.0970]
population: working n=234 (good 78 / bad 156) | sealed n=71 (good 20 / bad 51)
bar at the dial: working -> PASS (provisional) | sealed -> FAIL
FA rule  : sealed FA > 2x working FA AND sealed FA > 2% -> triggered=False
flag rule: sealed flag rate > working flag rate + 10 points -> triggered=False
Downgrades: 0; working PASS (provisional) -> final PASS (provisional, informational)
FR at the dial: 0/20 = 0.0000 [0.0000, 0.1611] vs ceiling 0.1 -> breach=False (informational)

Verdict: REFUSED (unchanged). Sealed diagnostic final: PASS (provisional, informational).
Wrote sealed_scores.json
Lock acquired: ...\.runner.lock (pid 14112)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 105s
Inner command exited: reason=completion rc=0
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3308 MiB

GPU RELEASE VERIFIED (completion): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: ...\.runner.lock
wrapper_exit=0
```

Reading of the diagnostic (informational only, never a promotion): the frozen
candidate **arm-a @ dial 0.0** returned 2 touches / 82 (2.44%) and 1 raw false
accept / 57 bad crops (1.75%, Wilson [0.31%, 9.29%]) on the sealed 82 — the raw
sealed bar at the dial reads FAIL because that FA point estimate is above the 1%
line; neither downgrade rule triggered, so the recorded final classification is
PASS (provisional, informational), derived from the working classification.
**The verdict is unchanged: REFUSED.** 82 crops detect gross overfitting only;
they cannot certify 1% (plan §5).

**Re-open refusal — TESTED LIVE** (identical command, after the box opened):
`sealed.jsonl` bytes before = after (84081 bytes,
sha256 `5ed0f2b5bd60b59cc01051ec58817a81522bb952ec57b3fb3e9fccbdc808ac5c`),
zero sends:

```
$ python scripts/run_safety.py run --out-dir reports/confirmation/concrete_mixer_truck \
    --manage-server -- python scripts/run_sealed_confirmation.py run \
    --class concrete_mixer_truck
FATAL: the sealed box opens once and never again: box_opened.json and
sealed_scores.json both exist; re-open REFUSED (zero sends)
Lock acquired: ...\.runner.lock (pid 6828)
Server launch issued (GPUs=1,2 port=9013 MAXLEN=8192); waiting for /health over HTTP
Server healthy after 110s
Inner command exited: reason=failure rc=1
Stopping server (QUICKSTART section 5: tmux C-c, kill-window) and verifying GPU release
GPU_RELEASE_POLL iterations=1 ok=1
GPU RELEASE VERIFIED (failure): GPU 1: 4 MiB, GPU 2: 4 MiB
Lock released: ...\.runner.lock
wrapper_exit=1
```

**Automatic GPU release — post-run one-shot proof** (no SSH polling):

```
$ ssh muja@192.168.55.23 "nvidia-smi --query-gpu=index,memory.used --format=csv"
index, memory.used [MiB]
0, 4 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3308 MiB
port9013_open=False
```

`gpu_release.json` holds the **failure-path** record from the re-open refusal
test (the opening's completion record was overwritten by that later run; both
reported `released=true`, and the completion proof is in the console paste
above):

```json
{
  "ts": "2026-11-12T14:59:21+00:00",
  "reason": "failure",
  "inner_rc": 1,
  "released": true,
  "detail": "GPU 1: 4 MiB, GPU 2: 4 MiB",
  "nvidia_smi": "GPU_RELEASE_POLL iterations=1 ok=1\nindex, memory.used [MiB]\n0, 4 MiB\n1, 4 MiB\n2, 4 MiB\n3, 4 MiB\n4, 4 MiB\n5, 3308 MiB\n"
}
```

**Artifact hashes (committed):**

| file | bytes | sha256 |
|---|---|---|
| `sealed.jsonl` | 84081 | `5ed0f2b5bd60b59cc01051ec58817a81522bb952ec57b3fb3e9fccbdc808ac5c` |
| `sealed_run.json` | 2726 | `6e5bd2747d3cb02c4f5c3bf48d83a0ce237b72b9d34e6ad9661b991037c4f037` |
| `sealed_scores.json` | 16685 | `b192a83d74bdbb3c2543e4d417a51d0f1c9f2b1fe63ddf230c165ac6f9207359` |
| `box_opened.json` | 1323 | `452ee1fc0d736651097a011cf723e46e19b20b32640e66229b6a8c18a34f1b8d` |
| `gpu_release.json` | 295 | `37a34842a527acf175d2818481a6df6677a3d26fe31999409e5776879cce2447` |

`sealed_run.json` matrix: `expected_pairs 82`, `seeded_pairs 0`, `to_send_pairs
82`, `logged_pairs 82`, `remaining_pairs 0`, `missing_pairs 0`,
`duplicate_rows 0`, `complete true`. `box_opened.json`: `opened_at`, the verbatim
`owner_decision`, `answer_file_sha256` above, `arm-a` @ `0.0`, `card_version v02`,
`verdict REFUSED`, `held_back_boxes 82`, `held_back_images 47`.
`sealed_scores.json`: `diagnostic_only true`, `retuned false`, `verdict REFUSED`,
identity proof seed `20261110` (246 working / 82 held byte-equal).

**No new code in this ticket** (no production file touched; `git status` shows
only the four new run artifacts, the updated `gpu_release.json`, this ticket,
the board and HANDOFF). The independent fallback command above is the same
committed 14a script the orchestrator `sealed-open` stage invokes. Nothing was
written inside any dataset folder; `ssh.json`, `.opencode/` and `.planning/`
were not added; no SSH polling; `httpx trust_env=False` throughout.
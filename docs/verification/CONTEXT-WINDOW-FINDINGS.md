# Findings — context-window ceiling test, 2026-11-10

Measured on the megabeast server (192.168.55.23) on 2026-11-10. This is a **capacity
test**, not a Phase 0 verification run: every request was text-only, no crops were sent,
no labels were involved, and nothing here changes the Phase 0 verdict
(MARGINAL, provisional). The sealed box is untouched and stays closed.

Facts and recommendations are separated: §1–§4 are measured; §6 is recommendation.

---

## 1. What was tested

Same model and hardware as Phase 0:

| Item | Value |
|---|---|
| Model | QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ, served as `qwen3-vl-verification` |
| GPUs | 1,2 only (tp=2); 0 and 5 are miraz's, untouched |
| Launch settings | `gpu-memory-utilization 0.85`, `max-num-seqs 32`, port 9013 |
| Variable under test | `MAXLEN` env var → `--max-model-len` (launcher default 4096) |

Method: launch at a window size, wait for `/health`, then send one oversized text
request sized to nearly fill the window (`length//10 − 60` repetitions of a fixed
sentence, `max_tokens=20`, temp 0). A `WINDOW OK` reply with the expected
`prompt_tokens` proves the window works end to end. Ladder stops at the first failure.

Script: `.scratch/window_ladder.sh` (local, committed with this record) — uploaded to
the server as `/tmp/window_ladder.sh` and run in tmux session `window-ladder`. One SSH
connection for the whole ladder; progress watched over HTTP only (SSH port-22 limiter).

## 2. Results — the ladder

| Window | Startup | Proof prompt tokens | Proof latency | Reply |
|---|---|---|---|---|
| 6,144 | OK | 4,519 | — | WINDOW OK |
| 8,192 | OK | 7,019 | — | WINDOW OK |
| 16,384 | OK | 15,019 | — | WINDOW OK |
| 32,768 | OK | 32,179 | 15.4 s | WINDOW OK |
| 65,536 | OK | 64,949 | 28.4 s | WINDOW OK |
| 131,072 | OK | 130,489 | 75.4 s | WINDOW OK |
| 262,144 | **FAILED** | — | — | never started |

Pasted server output (`/tmp/window_ladder.log`, final fetch):

```
RESULT 32768 STARTUP_OK
RESULT 32768 PROOF_OK tokens=32179 seconds=15.4 reply='WINDOW OK'
RESULT 65536 STARTUP_OK
RESULT 65536 PROOF_OK tokens=64949 seconds=28.4 reply='WINDOW OK'
RESULT 131072 STARTUP_OK
RESULT 131072 PROOF_OK tokens=130489 seconds=75.4 reply='WINDOW OK'
RESULT 262144 STARTUP_FAILED
LAST_OK 131072
LADDER DONE 2026-11-10T16:10:57+11:00
```

The 6,144 / 8,192 / 16,384 proofs ran earlier the same day (same method, one request
each); recorded `prompt_tokens` were 4,519 / 7,019 / 15,019 with `WINDOW OK` replies.

## 3. Why 262,144 fails — KV cache memory, not the model

vLLM startup error (verbatim from `/tmp/vllm_verification.log`, captured in the ladder log):

```
ValueError: To serve at least one request with the models's max seq len (262144),
(12.00 GiB KV cache is needed, which is larger than the available KV cache memory
(6.38 GiB). Based on the available memory, the estimated maximum model length is
139408. Try increasing `gpu_memory_utilization` or decreasing `max_model_len`
when initializing the engine.
```

- The model's own config allows 262,144 positions; the limit hit here is **GPU memory
  for the KV cache** at util 0.85 on GPUs 1,2 (~16.5 GB usable per card).
- vLLM's own estimate of the max servable length: **139,408**. The largest clean
  power-of-two verified working: **131,072**.
- Practical ceiling on the current 2-GPU setup: **131,072 tokens**. More GPUs (tp>2)
  or higher `gpu-memory-utilization` would raise it; neither was attempted.

## 4. Capacity is not speed

- The 130,489-token proof took **75.4 s** — reading a huge prompt is slow. A bigger
  window does not make normal crops faster.
- Phase 0 measured throughput is unchanged: ~1.25 s/crop serial (~48 crops/min),
  latency tracks completion tokens, not pixels; parallel workers multiply throughput.
- What a bigger window buys: more reference-example images per request, larger input
  images, or multi-image/grouped requests — headroom for future designs.

## 5. Server state after the test

The ladder script performed the standard stop (QUICKSTART §5: tmux C-c, kill-window)
and recorded GPU memory in the same log:

```
index, memory.used [MiB]
0, 314 MiB
1, 4 MiB
2, 4 MiB
3, 4 MiB
4, 4 MiB
5, 3936 MiB
```

GPUs 1,2 released (4 MiB each). GPU 0 (314 MiB) and GPU 5 (3,936 MiB) are miraz's —
untouched. Server **STOPPED**; port 9013 refused. To restart at a chosen window:
`GPUS=1,2 PORT=9013 MAXLEN=8192 bash ~/auto-annotate/launch_vl_only.sh`.

## 6. Recommendations (not facts)

- **Mixer confirmation run:** launch with `MAXLEN=8192`. Phase 0's largest estimated
  crop+prompt was ~4,010 tokens at 4096 (FINDINGS.md §3, estimate); 8192 gives ~2×
  headroom at no measured speed cost for normal-sized requests.
- **Per-class settings:** window size, example count, and the confidence dial should
  be chosen per class, not copied blindly from telehandler.
- **More examples later:** the verified headroom up to 131,072 tokens means testing
  20+ reference examples is feasible on GPUs 1,2; expect slower per-request latency
  as prompt size grows (§4).
- Do not raise `gpu-memory-utilization` above 0.85 without re-testing; 0.85 is the
  setting all Phase 0 evidence was produced under.

## 7. Preserved reference bundle (winning arm B)

The exact prompt + 10 example images used by the winning arm were copied out of the
gitignored run artifacts into a tracked location, with all 12 SHA-256 hashes verified
MATCH against `reports/phase0/telehandler/prompts.json`:

```
configs/verification/telehandler/
├── prompts/arm-a-definition-only.txt          (sha256 32156b3f…)
├── prompts/arm-b-definition-plus-examples.txt (sha256 adfbc102…)
├── examples/x01.jpg … x10.jpg                 (per-image hashes in prompts.json)
├── prompts.json
└── mapping_examples.json
```

- x01–x05: good telehandlers. x06–x10 (bad): no_object, unusable, skid_steer,
  excavator, cement_mixer_truck.
- **`mapping_examples.json` is LOCAL ONLY — never send it to the inference server.**
  It records which example is which; the prompt itself never contains labels.
- Prompt hashes are over raw bytes (rule 18); the bundle preserves byte-exact prompts
  for any future actual run.

## 8. Evidence locations

| What | Where |
|---|---|
| Ladder script | `.scratch/window_ladder.sh` (repo); `/tmp/window_ladder.sh` (server) |
| Ladder log (RESULT lines, KV error, final GPU csv) | server `/tmp/window_ladder.log` |
| vLLM startup log | server `/tmp/vllm_verification.log` |
| Phase 0 prompt hashes | `reports/phase0/telehandler/prompts.json` (committed) |

The server logs live in `/tmp` and may not survive a reboot; the RESULT lines and
error text pasted in §2–§3 are the durable record.
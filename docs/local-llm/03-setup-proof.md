# 03 — Setup proof: Qwen3-Coder-30B-A3B AWQ serving on `megabeast` (192.168.55.23)

**Stage:** 3 (`serve-fix`, attempt 2 / retry). **Date:** 2026-12-29 (server clock `+11:00`; HTTP `:9014` clock UTC).
**Inputs:** `docs/local-llm/01-inventory.md`, `docs/local-llm/02-model-choice.md` (recommendation: `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, vLLM 0.12.0, TP=1, port 9412).
**Evidence tags:** **[observed]** = captured in a recorded command this stage; **[doc]** = read from a repo doc or remote file; **[inferred]** = arithmetic from tagged inputs, not a measurement; **[not recorded]** = not returned by a recorded command. Every number below names its source artifact and rule. Decision (kept/launched) and correctness (returned HTTP 200 / plausible output) are separate columns and are never merged.

---

## Answer first

**Serving, persistently, on one ours-owned GPU.** `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ` is live under vLLM 0.12.0 on **GPU 3 only**, bound to **loopback `127.0.0.1:9412`** (served name `qwen3-coder`, `--max-model-len 32768`), inside tmux session **`qwen3-coder`** so it survives SSH logout — proved after the launching SSH connection and the tunnel test both closed (HTTP `:9014/status` still showed GPU 3 at 19,667 MiB used). Team access is by **SSH tunnel** (safer default chosen over LAN bind; see §6): no token was generated because nothing listens on the LAN.

Measured headline (rule in §5): loopback coding request, 320 completion tokens in 5.802 s wall-clock = **55.157 output tok/s** [observed, measuring script]. Tunneled coding request on the same rule: 27 tokens in 0.896 s = **30.131 tok/s** (small request, includes tunnel overhead) [observed]. These are end-to-end wall-clock rates (prefill + scheduling + generation + transport), **not** decode-only rates.

**This deliberate exception is the deliverable:** unlike a normal one-shot job, the service is **left running** after this stage ends. Stop/restart commands are in §7.

---

## 1. Attempt-1 residue found on resume, and its recorded cause

*Rule:* resume state was established before any new launch — HTTP first (no SSH), then one batched read-only SSH (operation 1, §2).

| Item checked | Result [observed] | Source |
|---|---|---|
| HTTP `GET http://192.168.55.23:9014/status` at `2026-12-29T07:06:45Z` | HTTP 200; GPU used MiB = GPU0 302, GPU1 736, GPU2 4280, GPU3 332, GPU4 4866, GPU5 292 — **no model loaded** | gpu_agent `:9014` JSON |
| Download completeness (denominator = 6 AWQ shards, expected shard sum 16,809,457,184 B [doc, 02 §Answer]) | **6/6 shards present** in snapshot `c58857a7…`; shard sizes 3,000,922,256 / 3,000,967,664 / 3,000,968,496 / 3,000,686,168 / 3,000,966,464 / 1,804,946,136 B; executed-python sum = **16,809,457,184 B exactly**; all-blob total 16,826,079,761 B (difference 16,622,577 B = non-weight files) | op1 `ls`/`find`/`python3` walk of `~/.cache/huggingface/hub/models--QuantTrio--Qwen3-Coder-30B-A3B-Instruct-AWQ/blobs/` |
| Incomplete download residue | **0** `.incomplete` files | op1 `find ~./cache/huggingface -name '*.incomplete'` (returned none) |
| tmux / processes on resume | tmux `qwen3-coder` existed with idle `bash` pane (pid 999974); **no vLLM or download process**; loopback `127.0.0.1:9412` refused (curl HTTP 000) | op1 `tmux`, `ps`, `curl` |
| Disk at resume | 295G avail on `/` (311G at inventory [observed, 01 §2] minus the ~16G download) | op1 `df -h /` |

**Attempt-1 cause (recorded, not speculated):** attempt-1's own remote log `/home/muja/auto-annotate/qwen3_coder.log` [observed in op2] records: download 17:54:41→17:57:29 (`download exit=0`, 18/18 files), `chosen_gpu=3`, launch at 17:57:30, then **`vllm serve: error: argument --kv-cache-dtype: invalid choice: 'fp8_e5m3'` … `vllm exit=2` at 17:57:39, `RUNNER_DONE_NOT_SERVING`**. So attempt 1 downloaded correctly and died on a flag-value rejection before loading anything. No other blocker (no OOM, no credential failure) is recorded for attempt 1.

---

## 2. SSH / HTTP accounting (denominator = each operation below)

*Rule:* one SSH connection maximum per operation, batched, serialised, `BatchMode=yes`, `ConnectionAttempts=1` on every connection this stage. Health polling inside op3 was server-local `curl` to loopback, not SSH polling. HTTP `:9014` checks touch no SSH.

**Table A — Operations in this attempt (retry)**

| # | Operation | Transport | SSH connections | Remote writes | Result (source artifact in this doc) |
|---|---|---|---:|---|---|
| 0 | Resume GPU check before any SSH | HTTP `:9014/status` | 0 | none | No model loaded (§1) |
| 1 | Assess attempt-1 residue | 1 batched SSH (read-only script via stdin) | 1 | none | Download complete 6/6; tmux idle; `:9412` refused (§1) |
| 2 | First relaunch attempt (repeated `fp8_e5m3`) | 1 batched SSH | 1 | launcher script written; tmux send-keys attempt | Process died on same invalid choice; fallback keys failed because the pre-existing tmux pane/session had vanished (`can't find pane`) — recorded failure, corrected in op3 (see §4) |
| 3 | Corrected launch + loopback proof | 1 batched SSH (long-lived; server-local health polling inside) | 1 | launcher rewritten; tmux session recreated; service started | **Health/models/coding/concurrency all pass** (§5) |
| 4 | SSH-tunnel test from this machine | 1 SSH tunnel (`-L 19412:127.0.0.1:9412`), opened only for the test, then closed | 1 | none | Health/models/coding via tunnel all HTTP 200 (§6) |
| — | HTTP `:9014/status` rechecks between/after ops (07:06Z, 07:09Z, 07:12Z, 07:13Z) | HTTP | 0 | none | GPU 3 rises only after op3 (332 → 19,667 MiB); GPUs 0,1,2,4,5 unchanged at every check |
| **Total (this attempt)** | **4 SSH operations** | — | **4** | — | **0 SSH retries, 0 SSH polling loops** |

Attempt 1 (separate denominator, owner's evidence + its remote log): 1 SSH operation that created the tmux download runner. Stage total across both attempts if summed = 5 SSH connections; the per-attempt split above is the auditable figure.

---

## 3. What was launched (exact command)

Launcher file on server: `/home/muja/auto-annotate/run_qwen3_coder_9412.sh` [observed, op3 printed it verbatim]. GPU was selected at launch time as the freest ours-owned GPU (GPUs 1–4 only; GPU 0/5 are `miraz`'s [doc, 01 §2]): free MiB at selection = GPU1 19,285, GPU2 15,741, **GPU3 19,689**, GPU4 15,155 → **GPU3** [observed, op3 `nvidia-smi`]. GPU 3 was not assumed from inventory; it was re-measured in the launching operation and happened to win again.

```bash
#!/usr/bin/env bash
cd /home/muja/auto-annotate || exit 1
source /home/muja/auto-annotate/venv/bin/activate
export PYTORCH_ALLOC_CONF=expandable_segments:True
export CUDA_VISIBLE_DEVICES=3
exec /home/muja/auto-annotate/venv/bin/vllm serve QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ \
  --served-model-name qwen3-coder --tensor-parallel-size 1 --quantization awq_marlin \
  --max-model-len "${MAXLEN:-32768}" --max-num-seqs 4 --kv-cache-dtype fp8_e4m3 \
  --gpu-memory-utilization 0.95 --host 127.0.0.1 --port 9412
```

Run persistently as (op3):

```bash
tmux new-session -d -s qwen3-coder -c /home/muja/auto-annotate \
  "MAXLEN=32768 bash /home/muja/auto-annotate/run_qwen3_coder_9412.sh 2>&1 | tee -a /tmp/vllm_qwen3_coder.log"
```

Server log: `/tmp/vllm_qwen3_coder.log`. Processes after launch [observed, op3]: pane `1002274 bash /home/muja/auto-annotate`; APIServer pid **1002275** (`vllm serve …`, elapsed 03:00 at check); EngineCore pid **1002817** on GPU UUID `GPU-d79e2c9f-…` (= GPU 3) using 19,328 MiB; socket `LISTEN 127.0.0.1:9412 users:(("vllm",pid=1002275,fd=40))`.

Load lines [observed, op3 log grep]: `Loading weights took 10.21 seconds`; `Model loading took 15.7349 GiB memory and 19.181138 seconds`; `Available KV cache memory: 2.21 GiB`; **`GPU KV cache size: 48,208 tokens`**; **`Maximum concurrency for 32,768 tokens per request: 1.47x`**; `init engine … took 127.78 seconds`; `Starting vLLM API server 0 on http://127.0.0.1:9412`. Health first succeeded at poll 36 (server-local 5 s polls ⇒ ≈3 min after launch, including 96.92 s `torch.compile`) [observed, op3].

---

## 4. Flag corrections vs `02-model-choice.md`

*Rule:* every flag was confirmed against the installed binary `/home/muja/auto-annotate/venv/bin/vllm` (0.12.0) via `vllm serve --help=all` (1,188 lines saved server-side as `/tmp/vllm_help_all.txt`) [observed, op2/op3]. Presence counts in that file: `kv-cache-dtype` 1, `max-model-len` 2, `gpu-memory-utilization` 1, `max-num-seqs` 1, `served-model-name` 1, `quantization` 4, `tensor-parallel-size` 1, `enable-expert-parallel` 1, `tool-call-parser` 2, `generation-config` 3, `max-num-batched-tokens` 1.

| Flag (02 recommendation) | Installed 0.12.0 reality [observed] | Correction applied | Measurable from saved data? |
|---|---|---|---|
| `--kv-cache-dtype fp8_e5m3` | Choice list is `{auto,bfloat16,fp8,fp8_ds_mla,fp8_e4m3,fp8_e5m2,fp8_inc}` (`--help=all` line 713); `fp8_e5m3` rejected with exit 2 (attempt-1 log; repeated in op2) | **`fp8_e4m3`** (a listed choice; same 1-byte FP8 KV class as intended) | Yes — help line + both logs |
| `--host 0.0.0.0` | Honoured by binary, but exposes an unauthenticated API on the LAN | **`--host 127.0.0.1`** (loopback + SSH tunnel, §6) per owner's safer-default ruling | Yes — `ss` shows only `127.0.0.1:9412`; LAN direct refused (§6) |
| `vllm serve --help` grep (attempt-1 anomaly) | Default `--help` in 0.12.0 prints only config-group names; flags live under `--help=all` / `--help=<group>` | Used `/home/muja/auto-annotate/venv/bin/vllm serve --help=all` | Yes — op1 full help output |
| All other flags (`--tensor-parallel-size 1`, `--quantization awq_marlin`, `--max-model-len 32768`, `--max-num-seqs 4`, `--gpu-memory-utilization 0.95`, `--served-model-name qwen3-coder`) | Present in `--help=all` (counts above) | Used unchanged | Yes |
| `--enable-expert-parallel` (omitted for TP=1 in 02) | Present in help, but TP=1 launch succeeded without it | Omitted, as `02` prescribed | Yes — op3 serving with it absent |

**Table B — Launch attempts this attempt** (denominator = 3 scheduled attempts across ops 2–3; "kept" = launched, "correct" = reached serving)

| Attempt | maxlen / KV dtype | Launched? (decision) | Reached serving? (correctness) | Cause if not |
|---|---|---|---|---|
| op2-A | 32768 / `fp8_e5m3` | Yes (1) | **No** (0) | Invalid choice, exit 2 — same as attempt 1 |
| op2-B (fallback inside op2) | 16384 / `fp8_e5m3` | **No** (0) — tmux session had vanished, keys could not be sent | Not applicable (never launched) | Session-management defect in op2 script; fixed in op3 by recreating the session per attempt |
| op3-A | 32768 / `fp8_e4m3` | Yes (1) | **Yes** (1) | — (16384 fallback not needed) |
| **Total** | **3 scheduled** | **2 launched** | **1 serving, 1 died pre-load, 1 never launched** | Split: wrong-flag-value removals 1 (measurable: yes), session defect 1 (measurable: yes, op2 output), duplicate/overlap 0, unclassifiable 0 |

---

## 5. End-to-end proof (loopback, inside op3)

*Measurement rule (applies to every tok/s in this doc):* `output tok/s = usage.completion_tokens / wall-clock seconds`, where wall-clock is the measuring script's monotonic timer from just before sending the HTTP request to just after reading the full response body. Elapsed values below are the script's 3-decimal display; tok/s was computed by the script from unrounded elapsed (recomputing from the rounded display differs by ≤0.004 tok/s — rounding only). Requests were non-streaming `POST /v1/chat/completions`, `temperature 0.0`, loopback unless stated. "Matched" here means only "HTTP 200 with a completion returned"; no gold-matching adjudication applies.

**Table C — Chat-completion requests** (denominator = 5 requests: 1 loopback coding + 3 loopback concurrency + 1 tunneled coding)

| # | Request | HTTP | Elapsed [s] | prompt_tokens | completion_tokens | Output tok/s (rule above) | Output (verbatim, truncated only where noted) |
|---|---|---|---:|---:|---:|---:|---|
| 1 | Loopback coding: "Write a Python function merge_intervals(intervals)… docstring, type hints, three examples in comments", `max_tokens 320` | 200 | 5.802 | 44 | 320 | **55.157** | Returned a correctly-shaped `merge_intervals` implementation (sorted sweep merge); **hit the 320-token cap mid-expression** (`max(last_end…`), so the text ends because of the cap, not because the model stopped. Full recorded content length 1,267 chars; server copy `/tmp/smoke_coding.json` [observed, op3] |
| 2–4 | Loopback concurrency ×3 simultaneous (ThreadPoolExecutor, 3 workers): "one-line Python regex to match an IPv4 address", `max_tokens 64` each | 200 ×3 | 0.975 / 0.985 / 0.985 (wall 0.987) | 30 each | 64 each (cap) | not aggregated (concurrent; per-request elapsed only) | All three returned the IPv4 regex `^(?:(?:25[0-5]\|2[0-4][0-9]\|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]\|2[0-4][0-9]\|[01]?[0-9]…` (truncated by the 64-token cap in recording display) [observed, op3] |
| 5 | Tunneled coding via §6 tunnel: `add(a,b)` one-liner, `max_tokens 128` | 200 | 0.896 | 35 | 27 | **30.131** | Complete output, verbatim: ```` ```python def add(a, b): """Return the sum of a and b.""" return a + b ``` ```` (82 chars) [observed, op4] |
| **Total** | **5 requests** | **5/5 HTTP 200** | — | **169** | **539** | — | **0 failures; 0 retries by the measuring scripts** |

Concurrency reading [inferred from observed KV line]: KV pool = 48,208 tokens total [observed]. Three simultaneous *full-length* 32,768-token requests would need 98,304 tokens > 48,208, so they cannot all be resident at full length at once (vLLM reports 1.47× max concurrency at 32,768 tokens/request [observed]); short requests like rows 2–4 run concurrently fine. `--max-num-seqs 4` caps sequences at 4 regardless.

**Health & models (loopback)** [observed, op3]:

- `GET http://127.0.0.1:9412/health` → **HTTP 200**, empty body (both the in-op poll and the explicit check).
- `GET http://127.0.0.1:9412/v1/models` → **HTTP 200**, body:
  `{"object":"list","data":[{"id":"qwen3-coder","object":"model","created":1798528356,"owned_by":"vllm","root":"QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ","parent":null,"max_model_len":32768,…}]}`

**Quality caveat carried from 02:** rows 1–5 are smoke tests, not a benchmark. The quantizer's "significant loss under 4-bit quantization" warning [doc, 02 §Answer] stands; systematic coding quality on this host is **[not recorded]**. Correct output shape on these five prompts is recorded above and nothing more is claimed.

---

## 6. Team access path: loopback + SSH tunnel (chosen), LAN refused

*Decision:* loopback bind + SSH tunnel. *Why:* the host supports it with zero new exposure — the API never listens on the LAN, no token/firewall state is created, and access inherits SSH authentication. The rejected alternative (LAN bind `0.0.0.0:9412`) would have required recording firewall and token handling in this doc; with loopback that handling is unnecessary, so **no token was generated and no token file exists** (nothing to leak; no secret value appears anywhere in this repo).

Tunnel test [observed, op4 — this machine, 1 SSH connection held only for the test]:

```bash
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes -N -L 19412:127.0.0.1:9412 192.168.55.23
# then, from this machine:
GET  http://127.0.0.1:19412/health              -> HTTP 200 (0.98 s)
GET  http://127.0.0.1:19412/v1/models           -> HTTP 200, id=qwen3-coder, root=QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ, max_model_len=32768
POST http://127.0.0.1:19412/v1/chat/completions -> HTTP 200 (Table C row 5)
```

Direct LAN check [observed, HTTP only, no SSH]: `GET http://192.168.55.23:9412/health` → **connection refused** (expected under loopback bind; confirms the port is not LAN-exposed). For team use any free local port works, e.g. `ssh -N -L 9412:127.0.0.1:9412 <megabeast>` then base URL `http://127.0.0.1:9412/v1`, model `qwen3-coder`. Each user needs their own SSH login to the host; per-user onboarding is the usage-guide stage's job [not recorded here].

GPU ownership check [observed]: only GPU 3 was touched. At every `:9014` check, GPU 0 (302 MiB) and GPU 5 (292 MiB) — `miraz`'s — never changed; GPUs 1, 2, 4 also unchanged (736 / 4,280 / 4,866 MiB) throughout.

---

## 7. Persistence, stop and restart

Persistence mechanism [observed]: **tmux session `qwen3-coder`** on megabeast (same pattern as the host's `gpu-agent` session), detached. Proof it survives session end: op3's SSH closed at 18:12:43+11:00 with the service up; the op4 tunnel SSH also closed; `:9014/status` at 07:13:12Z still showed GPU 3 at 19,667 MiB used. This is a deliberate, stated exception to "stop the service when the task ends" — team access *is* the deliverable of this stage.

```bash
# --- run over SSH to muja@megabeast (192.168.55.23), one connection per operation ---
# Status / logs
tmux list-sessions
curl -s http://127.0.0.1:9412/health; echo      # expect HTTP 200, empty body
tail -f /tmp/vllm_qwen3_coder.log

# Stop (releases GPU 3 immediately)
tmux kill-session -t qwen3-coder

# Start again (32768 context; drop MAXLEN to 16384 if a future GPU is busier)
tmux new-session -d -s qwen3-coder -c /home/muja/auto-annotate \
  "MAXLEN=32768 bash /home/muja/auto-annotate/run_qwen3_coder_9412.sh 2>&1 | tee -a /tmp/vllm_qwen3_coder.log"
```

Restart caveats [inferred from op3 behaviour]: the launcher bakes in `CUDA_VISIBLE_DEVICES=3` (the freest ours-owned GPU *at first launch*). Before any restart, re-check free VRAM on GPUs 1–4 (`nvidia-smi`) and edit that line if GPU 3 is no longer free — never use GPUs 0/5. First load after a stop takes ~3 min (127.78 s engine init observed) before `/health` answers.

---

## 8. Stage accounting

Stage 3 (`serve-fix`, attempt 2) of the local-LLM goal. **Inputs:** 2 docs (01, 02), 1 recommended model, 4 candidate ours-owned GPUs (1–4), attempt-1 residue (1 tmux session, 1 download log, 6 shards). **Output:** 1 running service + this doc + server-side launcher/log files named in §3/§7. **Removed from consideration this stage:** 2 launch-schedule items (Table B: 1 wrong flag value, 1 session defect — both measurable from saved outputs) and 1 access-path option (LAN bind, rejected on exposure grounds in §6 — decision, not correctness). Requests: 5 chat completions, 5 HTTP 200, 0 failures (Table C). SSH: 4 connections this attempt, 1 per operation, 0 retries (Table A). Remote writes were confined to: the launcher script, `/tmp` logs, the tmux session, and the Hugging Face cache download (attempt 1). No secret values were written to this repo; no token exists to record (§6).

---

## 9. Resume verification (2026-12-29, after server restart of this session)

*Rule:* completed work was not repeated (no re-download, no relaunch). Verification only: 1 HTTP `:9014/status` check (0 SSH) + 1 SSH-tunnel test operation (1 SSH connection, opened for the test then closed, `BatchMode=yes`, `ConnectionAttempts=1`, local `-L 19412:127.0.0.1:9412`). Measurement rule for tok/s below is the §5 rule; elapsed here is the measuring script's stopwatch rounded to 3 decimals, so tok/s from the rounded display is stated to 1 decimal only.

| Check | Result [observed] | Source |
|---|---|---|
| `GET http://192.168.55.23:9014/status` at `2026-12-29T09:13:27Z` | HTTP 200; GPU used MiB GPU0 302, GPU1 736, GPU2 4,280, **GPU3 19,067**, GPU4 4,866, GPU5 312 — a model is still loaded on GPU 3 | gpu_agent `:9014` JSON |
| `GET http://192.168.55.23:9412/health` (direct LAN) | Connection refused (expected under loopback bind) | HTTP, this machine |
| Tunnel `GET /health` | HTTP 200, empty body | tunnel test |
| Tunnel `GET /v1/models` | HTTP 200, `id=qwen3-coder`, `root=QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, `max_model_len=32768` | tunnel test |
| Tunnel coding chat (`reverse_string(s)`, code only, `max_tokens 128`, temp 0.0) | HTTP 200 in 1.520 s wall-clock; prompt 29 tokens, completion 91 tokens → 91/1.520 = **59.9 output tok/s** (wall-clock rule, §5); output `def reverse_string(s): … return s[::-1]` with docstring, `finish_reason=stop` | tunnel test |

**Reconciliation (discrepancy stated, not smoothed over):** §3 above records the attempt-2 launch (`--gpu-memory-utilization 0.95`, no tool-call flags, GPU 3 at 19,667 MiB). The live GPU-3 figure at resume (19,067 MiB) matches the later agentic stage instead (`docs/local-llm/05-agentic-proof.md` R3: util `0.90` plus `--enable-auto-tool-choice --tool-call-parser qwen3_coder`, same loader/tmux/`127.0.0.1:9412`). So the service now running is the 05-stage relaunch of the same model/endpoint, not the byte-identical §3 command. §3/§7 remain the serve-fix launch record; restart after the 05 change must use the launcher as it currently stands on the server (`/home/muja/auto-annotate/run_qwen3_coder_9412.sh`, printed verbatim in 05 §R3). No remote writes were made during this resume verification.

# 05 — Agentic proof: streaming, tool-calling, selectable models, and browser chat on `megabeast` (192.168.55.23)

**Stage:** `agentic-proof` (setup role). **Date:** 2026-12-29 (server clock `+11:00`; HTTP `:9014` clock UTC).
**Inputs:** `docs/local-llm/03-setup-proof.md` (service: `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, vLLM 0.12.0, GPU 3, loopback `127.0.0.1:9412`, launcher `/home/muja/auto-annotate/run_qwen3_coder_9412.sh`, tmux `qwen3-coder`, **no** tool-call parser flags).
**Evidence tags:** **[observed]** = captured in a recorded command this stage; **[doc]** = read from a repo doc or remote file; **[inferred]** = arithmetic from tagged inputs, not a measurement; **[not recorded]** = not returned by a recorded command. Every number names its source artifact and rule. Decision (launched/kept) and correctness (HTTP 200 / correctly parsed) are separate columns everywhere and are never merged.

---

## Answer first

**Streaming works, tool-calling now works, and the browser page works — after one restart sequence that needed three launch attempts.** Before the restart, a forced tool call returned a `tool_calls` envelope whose `arguments` was the model's raw `<tool_call>…<function=get_weather>…` XML markup, which does not JSON-parse (0/1 properly parsed by the rule in §2). After adding `--enable-auto-tool-choice --tool-call-parser qwen3_coder` (both confirmed in the installed vLLM 0.12.0 `--help=all`, §3) and restarting, the same forced call returned `arguments = {"city": "Paris"}` (1/1 properly parsed). One discrepancy remains in both runs: `finish_reason` is `stop`, not `tool_calls` (§2) — recorded, not hidden.

Streaming (`stream=true`) passed in both tunnels: 11 SSE payload chunks plus `data: [DONE]`, content `1\n2\n3\n4\n5` verbatim. The restart cost **886 s** of downtime (stop→health 200, server epochs, §4) because the first two relaunches died at CUDA-graph capture with `CUDA error: out of memory` until `--gpu-memory-utilization` was lowered `0.95 → 0.90` (KV pool 58,000 → 36,640 tokens). The service is **left running** (loopback only, GPU 3) as the deliverable, with the parser flags now in the launcher (§5).

Browser chat: `docs/local-llm/browser-chat.html` (single file, no dependencies, no API key) was opened as `file://` in a real Chromium while the tunnel was up and completed a streaming exchange (log `OK`, status `Done`, 0 console errors). Raw CORS emulation agrees: preflight and POST for both `Origin: null` (file) and `Origin: http://localhost:19412` returned `Access-Control-Allow-Origin: *` (§6). No `--allowed-origins` change was needed.

---

## 1. SSH / HTTP accounting (denominator = each operation below)

*Rule:* **one SSH connection maximum per operation**, batched, serialised, `ssh -o BatchMode=yes -o ConnectionAttempts=1` on every connection this stage (this overrides the `ConnectionAttempts 2` in `~/.ssh/config` [observed locally]). **0 transport retries and 0 SSH polling loops** — a connection that fails is not retried inside an operation; corrective re-runs are separate, separately counted operations below. Health polling inside restart operations was server-local `curl` to `127.0.0.1:9412`, not SSH polling. HTTP `:9014/status` checks (0 SSH) were made before/after operations: `2026-12-29T08:53:33Z`, `09:02:13Z`, `09:09:12Z`, `09:11:19Z`, `09:12:09Z` [observed, gpu_agent JSON] — GPU 3 `used_mib` 19,667 → 19,667 → 332 → 19,065 → 19,067 across those checks, i.e. down only between the stop and the successful relaunch.

**Table A — Operations in this stage** (denominator = 8 operations; "connections" is the SSH count for that operation)

| # | Operation | Transport | SSH connections | Remote writes | Result (source artifact in this doc) |
|---|---|---|---:|---|---|
| T1 | Dual-forward tunnel test 1 (`-L 19412:…:9412 -L 19434:…:11434`, one connection) | 1 SSH tunnel, then closed | 1 | none | §2 Table B: streaming/tool/Ollama all HTTP 200; tool arguments unparsed |
| H1a | Help read, first script | 1 batched SSH (read-only intent) | 1 | none | **Script defect (local CRLF encoding):** help/launcher/GPU sections not read; only tmux/ss/health lines returned (`bash: line 1: $'\r': command not found`). Counted here, corrected as H1b — not a transport retry |
| H1b | Help read, corrected (LF-only bytes) | 1 batched SSH | 1 | `/tmp/vllm_help_all_agentic.txt` (1,188 lines) | Parser choice list + flags in §3; launcher had no tool flags; health 200 once |
| R1 | Restart attempt 1: add parser flags, stop, relaunch | 1 batched SSH (long-lived; server-local health polling inside) | 1 | launcher edited; tmux session killed/recreated | Died at CUDA-graph capture, `out of memory` (§4); poll exhausted, 362 s |
| D1 | Diagnostic: read failure log | 1 batched SSH (read-only) | 1 | none | Root-cause lines in §4 (EngineCore pid 1010872) |
| R2 | Restart attempt 2 on clean GPU 3 | 1 batched SSH (long-lived; server-local polling) | 1 | tmux session recreated (keep-alive pane) | Died at CUDA-graph capture again (§4); launch→poll-end 361 s |
| R3 | Recovery restart: `--gpu-memory-utilization 0.90` | 1 batched SSH (long-lived; server-local polling) | 1 | launcher edited (GPU + util); tmux session recreated | **Health 200, poll 16, 75 s** (§4–§5) |
| T2 | Dual-forward tunnel retest + CORS + browser page | 1 SSH tunnel, then closed | 1 | none | §2 Table C, §6 Tables D–E |
| **Total** | **8 operations** | — | **8** | — | **≤1 SSH connection per operation; 0 transport retries; 0 SSH polling loops** |

GPU ownership [observed, every `:9014` check + in-op `nvidia-smi`]: GPUs 0 (`miraz`, 302 MiB) and 5 (`miraz`, 312 MiB) were **unchanged at every check this stage**. Every launch this stage set `CUDA_VISIBLE_DEVICES=3` (recorded in R1/R2/R3 launcher prints); GPUs 1 (736 MiB baseline), 2 (4,280 MiB) and 4 (4,866 MiB) were not launched on by this stage. GPU 1 transiently showed 11,955 MiB (`09:09:12Z` HTTP) and 19,419 MiB (inside R3) before returning to 736 MiB — that load is **not** this stage's (our launches are GPU 3 only, pids in §4–§5); a parallel squad worker's Strata trial then recorded exactly that GPU 1 placement and rollback (`strata-trial` facts #9/#11, squad knowledge). It is recorded here only so the free-GPU picks in §4 can be reconciled; no attribution beyond the recorded pids is claimed.

---

## 2. Tunnel tests, before and after (T1 and T2)

*Access rule (both tunnels):* one SSH connection from this machine, `ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes -N -L 19412:127.0.0.1:9412 -L 19434:127.0.0.1:11434 192.168.55.23`, opened only for the test, then closed [observed, measuring scripts]. All requests below went through that tunnel to `http://127.0.0.1:19412` (vLLM) or `http://127.0.0.1:19434` (Ollama). No completion was ever sent to Ollama.

*Streaming rule:* count of SSE `data:` payload chunks excluding `data: [DONE]`, parsed by the measuring script; `[DONE]` presence checked verbatim; content = concatenation of `choices[0].delta.content`.

*Tool-parse rule (stated before the verdicts):* **properly parsed** = `message.tool_calls[0].function.name` equals the forced function **and** `function.arguments` JSON-parses (Python `json.loads`) to `{"city": "Paris"}` **and** no tool markup appears in `message.content`. `finish_reason` is reported separately and is not part of the pass rule, because the two runs differ on it in a way the rule must not silently absorb.

Test (b) request (identical in T1 and T2): `POST /v1/chat/completions`, `model qwen3-coder`, user *"What is the weather in Paris? Use the get_weather tool."*, one function `get_weather(city: string, required)`, `tool_choice` forcing `get_weather`, `temperature 0`, `max_tokens 128`, non-streaming.

**Table B — Tunnel test 1, before restart** (denominator = 3 requests: 1 streaming + 1 tool + 1 Ollama models; T1 started `2026-12-29T08:53:55Z` [observed, measuring-script JSON])

| # | Request | Launched? (decision) | HTTP | Elapsed [s] | Correctness (separate from launch) |
|---|---|---|---:|---:|---|
| a | Streaming chat, `stream=true`, "Count from 1 to 5, one number per line. Nothing else.", `max_tokens 64` | Yes (1) | 200 | 0.579 | **Pass:** 11 payload chunks excl. `[DONE]`; `[DONE]` present; content verbatim `1\n2\n3\n4\n5`; final `finish_reason=stop` |
| b | Forced tool call (request above) | Yes (1) | 200 | 0.821 | **Not properly parsed (0):** `tool_calls[0].function.name=get_weather` ✓; `arguments` = raw markup `"<tool_call>\n<function=get_weather>\n<parameter=city>\nParis\n</parameter>\n</function>\n</tool_call>"` — `json.loads` fails ✗; `content=""` (markup is **not** returned as plain text) ✓. `finish_reason=stop`, completion_tokens 22, prompt_tokens 296 |
| c | `GET http://127.0.0.1:19434/v1/models` (names only; no completions sent) | Yes (1) | 200 | 0.470 | **Pass:** 8 model ids listed (§2.1) |
| **Total** | **3 requests** | **3 launched** | **3/3 HTTP 200** | — | **Streaming 1/1 pass; tool properly-parsed 0/1; Ollama list 1/1** |

Reading of (b) before: the envelope existed (id/type/name present, content empty) but the arguments were the model's native XML unconverted — i.e. a third state between "parsed" and "plain text", recorded as such rather than forced into either bucket. A client that `JSON.parse`s `arguments` (the OpenAI client contract) fails on this response. Under the rule above this is **not properly parsed**, which triggered the §3–§4 fix path.

**Table C — Tunnel retest (T2), after restart** (denominator = 3 requests, identical prompts/flags to Table B; T2 started `2026-12-29T09:11:40Z`, finished `09:11:52Z` [observed, measuring-script JSON])

| # | Request | Launched? (decision) | HTTP | Elapsed [s] | Correctness (separate from launch) |
|---|---|---|---:|---:|---|
| a | Streaming chat (same as Table B-a) | Yes (1) | 200 | 3.332 | **Pass:** 11 payload chunks excl. `[DONE]`; `[DONE]` present; content verbatim `1\n2\n3\n4\n5` |
| b | Forced tool call (same as Table B-b) | Yes (1) | 200 | 1.342 | **Properly parsed (1):** `name=get_weather` ✓; `arguments="{\"city\": \"Paris\"}"` → `json.loads` = `{"city": "Paris"}` ✓; `content=""` ✓. completion_tokens 7, prompt_tokens 296. **Discrepancy kept separate:** `finish_reason=stop` (not `tool_calls`) — same as before; whether a given agent client tolerates `stop` with a populated `tool_calls` is **[not recorded]** (no live OpenCode session was driven in this stage) |
| c | `GET …:19434/v1/models` (names only) | Yes (1) | 200 | 0.319 | **Pass:** the same 8 model ids, byte-identical list (§2.1) |
| **Total** | **3 requests** | **3 launched** | **3/3 HTTP 200** | — | **Streaming 1/1 pass; tool properly-parsed 1/1; Ollama list 1/1** |

### 2.1 Multi-model menu facts (exact Ollama model ids, both tunnels)

Rule: `data[].id` values from `GET /v1/models` on Ollama `:11434` via the tunnel, in returned order [observed, T1 and T2 bodies identical]. Denominator = 8 ids per listing; both listings agree 8/8.

| # | Exact model id (Ollama `/v1/models`) |
|---|---|
| 1 | `qwen3:32b` |
| 2 | `mistral-small3.2:latest` |
| 3 | `gemma4:31b` |
| 4 | `gemma4:26b` |
| 5 | `gemma4:latest` |
| 6 | `llama3.2-vision:90b` |
| 7 | `gemma3:12b` |
| 8 | `llama3.2-vision:latest` |

Plus the vLLM served model from §5: `qwen3-coder` (root `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, `max_model_len 32768` [observed, R3 server-local models call]). So the selectable menu through the dual tunnel is **9 named models** (1 vLLM + 8 Ollama) [inferred by counting the two lists above]. **No Ollama completion was sent in this stage** (decision: list-only, to avoid loading any Ollama model — 2 list requests total, T1+T2, 0 Ollama chat requests); whether each Ollama id loads and serves is **[not recorded]**.

---

## 3. Parser flag confirmation (installed vLLM `--help=all`)

*Source artifact:* H1b ran `/home/muja/auto-annotate/venv/bin/vllm serve --help=all` on the server, saved to `/tmp/vllm_help_all_agentic.txt` (1,188 lines); `vllm --version` = **0.12.0** [observed, H1b].

- Line 155 [observed]: `--tool-call-parser {deepseek_v3,deepseek_v31,ernie45,glm45,granite,granite-20b-fc,hermes,hunyuan_a13b,internlm,jamba,kimi_k2,llama3_json,llama4_json,llama4_pythonic,longcat,minimax,minimax_m2,mistral,olmo3,openai,phi4_mini_json,pythonic,qwen3_coder,qwen3_xml,seed_oss,step3,xlam}` — the Qwen3-Coder choice is **`qwen3_coder`** ("Select the tool call parser depending on the model… (default: None)").
- Lines 67–70 [observed]: `--enable-auto-tool-choice` … "Use `--tool-call-parser` to specify which parser to use. (default: False)"; lines 158–159: the parser is "Required for `--enable-auto-tool-choice`".
- Launcher *before* (verbatim, H1b `cat`): single `exec` line ending `--host 127.0.0.1 --port 9412` with **neither** flag present; `CUDA_VISIBLE_DEVICES=3`; `--gpu-memory-utilization 0.95`.

Decision from help text: add **both** `--enable-auto-tool-choice --tool-call-parser qwen3_coder`. No other parser value was tried; `qwen3_xml` (also listed) was not used because the model is Qwen3-**Coder** and its observed native format is the `<function=…><parameter=…>` markup the `qwen3_coder` parser exists to convert [inferred from the choice name + Table B markup; the parse result in Table C is the measurement].

---

## 4. Restart sequence, downtime, and the `--gpu-memory-utilization` change

*Downtime rule:* server `date +%s` epochs recorded inside the operations: stop epoch = the `tmux kill-session` moment in R1; health epoch = first server-local `curl …/health` returning 200 in R3. Health polls were server-local (5 s interval); the poll counts below are those in-op polls, not SSH connections.

**Table D — Launch attempts this stage** (denominator = 3 restart attempts R1–R3; "launched" = tmux session created and process started, "serving" = health 200 reached)

| Attempt | Launcher at launch | Launched? (decision) | Reached serving? (correctness) | Cause / evidence if not |
|---|---|---|---|---|
| R1 (op3) | parser flags added; util `0.95`; GPU picked `3` immediately after stop (GPU 3 still showed 19,667 MiB used at pick time) | Yes (1) | **No** (0) | EngineCore pid 1010872: weights loaded (15.7349 GiB), KV sized **2.66 GiB / 58,000 tokens / 1.77×**, then `torch.AcceleratorError: CUDA error: out of memory` at CUDA-graph capture, log `19:57:02+11` [observed, D1 log tail]. Script poll exhausted at 362 s without detecting the early exit (no keep-alive pane yet) |
| R2 (op5) | parser flags; util `0.95`; GPU `3` rechecked freest (free 19,689 MiB, `used 332`) | Yes (1) | **No** (0) | Same step, clean GPU: KV again **2.66 GiB / 58,000 / 1.77×**, `CUDA error: out of memory` at graph capture, log `20:03:48+11` [observed, R2 log tail]. Poll-end 361 s (keep-alive pane recorded the exit) |
| R3 (op6) | parser flags; util **`0.90`**; GPU `3` rechecked freest among 1–4 (GPU 1 then externally loaded, §1) | Yes (1) | **Yes** (1) | Health 200 at poll 16; KV **1.68 GiB / 36,640 tokens / 1.12×**; `Starting vLLM API server 0 on http://127.0.0.1:9412` `20:10:39+11` [observed, R3] |
| **Total** | **3 attempts** | **3 launched** | **1 serving, 2 died pre-serving** | Removals split: CUDA-graph OOM at util 0.95 = **2** (measurable: yes — both logs); wrong-flag-value = 0 (both flag sets were accepted; engines reached weight-loading); duplicate/overlap = 0; unclassifiable = 0. Plus 1 non-launch script defect (H1a CRLF, measurable: yes) |

Comparison that points at the cause [observed numbers, mechanism **inferred**]: the successful `03` launch sized KV at 2.21 GiB / 48,208 tokens, while both failed relaunches sized 2.66 GiB / 58,000 tokens and then OOMed capturing CUDA graphs. Lowering the memory budget to 0.90 shrank KV to 1.68 GiB / 36,640 and the same capture then succeeded. The inference — the larger KV pool left no headroom for graph capture — is consistent with all three attempts, but the *measured* facts are the KV sizes, the OOM step, and the 0.90 success; no other change was made between R2 and R3 except the utilization value and the (already-clean) GPU state.

**Downtime (stop → health 200):** stop epoch `1798534555` (`2026-12-29T19:55:55+11`) → health epoch `1798535441` (`20:10:41+11`) = **886 s** [observed epochs, R1/R3]. Per-attempt: R3 launch→health = `1798535441 − 1798535366` = **75 s** (launch epoch `1798535366`, poll 16 × 5 s server-local). R1/R2 process deaths were ~67–68 s after their launches by log timestamps (R1 launch `19:55:55+11` → error `19:57:02+11`; R2 launch epoch `1798534961` = `20:02:41+11` → error `20:03:48+11`) [observed log times; subtraction inferred]. A parallel worker independently recorded the R3 service (tmux `qwen3-coder`, pid 1024059) and a health-200 observation at `09:10:58Z` (squad fact #11) — reconciled as their check time vs this stage's server-local first-200 epoch `09:10:41Z`; pid and GPU agree.

Capacity consequence (recorded, not hidden): KV pool is now **36,640 tokens / 1.12× at 32,768 tokens/request** [observed, R3 log], down from `03`'s 48,208 / 1.47×. One full-32k request still fits (36,640 > 32,768); concurrent full-length requests remain impossible beyond ~1.12×, as in `03`.

---

## 5. Final running configuration (supersedes `03 §3` where they differ)

Launcher on server `/home/muja/auto-annotate/run_qwen3_coder_9412.sh`, verbatim as printed in R3 (`bash -n` OK) [observed]:

```bash
#!/usr/bin/env bash
# Persistent launcher for QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ on megabeast.
# Loopback bind 127.0.0.1:9412; team access via SSH tunnel (see docs/local-llm/03-setup-proof.md).
# Override MAXLEN env var, e.g. MAXLEN=16384 bash run_qwen3_coder_9412.sh
cd /home/muja/auto-annotate || exit 1
source /home/muja/auto-annotate/venv/bin/activate
export PYTORCH_ALLOC_CONF=expandable_segments:True
export CUDA_VISIBLE_DEVICES=3
exec /home/muja/auto-annotate/venv/bin/vllm serve QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ --served-model-name qwen3-coder --tensor-parallel-size 1 --quantization awq_marlin --max-model-len "${MAXLEN:-32768}" --max-num-seqs 4 --kv-cache-dtype fp8_e4m3 --gpu-memory-utilization 0.90 --host 127.0.0.1 --port 9412 --enable-auto-tool-choice --tool-call-parser qwen3_coder
```

Changes vs `03 §3` (complete list): **added** `--enable-auto-tool-choice --tool-call-parser qwen3_coder`; **`--gpu-memory-utilization 0.95 → 0.90`** (§4). Everything else — model, served name, TP, quantization, max-len 32768, max-num-seqs 4, KV dtype `fp8_e4m3`, loopback bind, GPU 3 — is unchanged. No token exists (loopback only; nothing added one).

Running state after R3 [observed]: tmux session `qwen3-coder` (created `20:09:26+11`; R3 used a keep-alive wrapper `… | tee -a /tmp/vllm_qwen3_coder.log; echo VLLM_PIPELINE_EXITED; sleep 3600` so a dying process leaves its log in the pane — the launcher file itself is unchanged by this); socket `LISTEN 127.0.0.1:9412` pid **1024059**; EngineCore pid 1024414; GPU 3 used 19,065 MiB at R3 end and via HTTP `:9014` at `09:12:09Z` (19,067 MiB; 2 MiB jitter between reads, both recorded). Server-local `GET /v1/models` once in R3: HTTP 200, `id=qwen3-coder`, `max_model_len=32768`.

Stop/restart (one SSH connection per operation, recheck free VRAM on GPUs 1–4 first, never 0/5, and **wait until the picked GPU's memory is actually released** before relaunching — the R1 lesson):

```bash
tmux kill-session -t qwen3-coder          # stop (releases GPU 3)
# start again (launcher carries the current flags incl. parser + util 0.90):
tmux new-session -d -s qwen3-coder -c /home/muja/auto-annotate \
  "MAXLEN=32768 bash /home/muja/auto-annotate/run_qwen3_coder_9412.sh 2>&1 | tee -a /tmp/vllm_qwen3_coder.log; sleep 3600"
curl -s http://127.0.0.1:9412/health; echo   # expect HTTP 200, empty body (~75 s with warm compile cache)
```

`docs/local-llm/USAGE.md` and `03` still describe the pre-restart flags/KV (48,208 tokens); this section supersedes them on flags and capacity. Updating the guide is the parallel guide stage's job [not recorded here as done].

---

## 6. Browser chat access (page + CORS)

Page: **`docs/local-llm/browser-chat.html`** — single file, dependency-free (no external references [observed: local check found 0 external URLs; extracted script `node --check` exit 0]), monospace/cream styling per project `DESIGN.md`. Top-of-script editable constants (lines marked `EDIT HERE`): `API_BASE = "http://127.0.0.1:19412/v1"`, `MODEL = "qwen3-coder"`; no API key anywhere; optional system-prompt textarea (blank = none); `fetch` + SSE parsing of `delta.content` until `[DONE]`; multi-turn history kept in-page; fetch failures are printed verbatim in the page log with a tunnel/CORS hint. The R3/T2 tunnel command in the page header is the one to open first.

*CORS rule:* raw HTTP emulation of a browser origin — `OPTIONS` preflight with `Access-Control-Request-Method: POST` and `Access-Control-Request-Headers: content-type`, then an actual `POST` chat completion (`max_tokens 16`, "Reply OK only."), each carrying the stated `Origin` header through the T2 tunnel. A real-browser check (below) is the deciding evidence; the raw rows explain *why* the browser was allowed.

**Table E — CORS raw emulation** (denominator = 4 requests: 2 origins × (preflight + POST), through the T2 tunnel; decision = request sent, correctness = ACAO header present on the response)

| # | Request (Origin) | Launched? (decision) | HTTP | `Access-Control-Allow-Origin` [observed] | Other CORS response headers |
|---|---|---|---:|---|---|
| d1 | `OPTIONS /v1/chat/completions`, `Origin: null` (file:// page) | Yes (1) | 200 | `*` | allow-methods `DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT, QUERY`; allow-headers `content-type`; max-age `600`; body `OK` |
| d2 | `POST /v1/chat/completions`, `Origin: null` | Yes (1) | 200 | `*` | content `OK` returned |
| d3 | `OPTIONS …`, `Origin: http://localhost:19412` | Yes (1) | 200 | `*` | same allow-methods/headers/max-age as d1 |
| d4 | `POST …`, `Origin: http://localhost:19412` | Yes (1) | 200 | `*` | content `OK` returned |
| **Total** | **4 requests** | **4 launched** | **4/4 HTTP 200** | **` *` on 4/4** | Header keys arrived lowercase (`access-control-allow-origin`) — the first capture printed `None` on a case-sensitive lookup; the recorded JSON (lowercase keys) is the source artifact |

Why `*`: installed help lines 41–42 [observed, R1 grep of the H1b help file] — `--allowed-origins ALLOWED_ORIGINS … (default: ['*'])`. No `--allowed-origins` change was made or needed. Contingency if a future server config blocks the file origin (not applied, not needed here): serve the page over `http://localhost:<port>` instead of `file://`, or restart vLLM with an explicit `--allowed-origins` value — either is a new, separately recorded change; loopback bind must be kept regardless.

**Table F — Browser page executions** (denominator = 2 page sends: 1 against a local mock server, 1 against the live service; decision = Send clicked, correctness = page reached `Done` with the streamed answer in the log)

| # | Page execution | Launched? (decision) | Outcome (correctness) | Source |
|---|---|---|---|---|
| e1 | Temp copy of the page pointed at a local mock SSE server (`127.0.0.1:19499`, returns chunks `O`+`K`+`[DONE]`, `ACAO: *` from the mock) | Yes (1) | **Pass:** mock saw `OPTIONS` then streaming `POST`, both `Origin: null`; page log `OK`; status `Done…`; 0 console errors | Local mock run (no SSH, no GPU service — page-logic proof only, constants repointed in the temp copy only) |
| e2 | **Real page** `file:///G:/…/docs/local-llm/browser-chat.html` in Chromium (Playwright), tunnel T2 up, "Reply with OK only." → Send | Yes (1) | **Pass:** status `Done. Tunnel: http://127.0.0.1:19412/v1 Model: qwen3-coder`; log verbatim `\n--- you ---\nReply with OK only.\n--- qwen3-coder ---\nOK\n`; console messages **0** | T2 browser run; screenshot captured into the stage report (temp artifact, not a repo file) |
| **Total** | **2 page sends** | **2 launched** | **2/2 Done** | e1 proves page logic vs a mock; e2 proves the live chain file→CORS→tunnel→vLLM→SSE→page |

Browser-environment discrepancy (recorded, not smoothed over): the configured isolated Chromium (`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` → `D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe`) **does not exist on this machine** [observed: env value read, `Path.exists() == False`]; e2 therefore ran on Playwright's bundled Chromium (launch verified locally on `about:blank` first). The CORS/streaming behaviour proved is the web-platform behaviour either way, but "chrlauncher-tested" is **not** claimed.

**Verdict for the owner question:** yes — with the SSH tunnel up, opening `browser-chat.html` from disk works today (e2). If the tunnel is down, the page must fail (fetch error printed in-page); that failure mode was not separately counted, so tunnel-down page behaviour is **[not recorded]** beyond the mock/live passes above.

---

## 7. Stage accounting

**Inputs:** 1 prior doc (`03`), 1 running service (vLLM 0.12.0, GPU 3), 1 installed `--help=all` (1,188 lines), 2 tunnel endpoints forwarded per operation. **Outputs:** 1 running service with parser flags + util 0.90 (§5), this doc, `docs/local-llm/browser-chat.html`, server-side launcher/log/help files named in §3–§5. **Requests:** tunnel core 6 (T1 3 + T2 3, all HTTP 200, Table B/C totals) + CORS raw 4 (Table E) + browser sends 2 (Table F, one of which is against a mock, not the GPU service) + server-local health/models checks inside R-operations (denominators in §4: polls 72/72/16, models 1 in R3). **SSH:** 8 connections, ≤1 per operation, 0 transport retries (Table A). **Launch attempts:** 3 launched, 1 reached serving; removals = 2 CUDA-graph OOM (measurable: yes, logs in §4) + 1 script defect H1a (measurable: yes); duplicate/overlap 0, wrong-object 0, unclassifiable 0. **Changed beyond the assigned parser fix:** exactly one value — `--gpu-memory-utilization 0.95 → 0.90` — with its KV cost (58,000 → 36,640 tokens in the failed→successful comparison; 48,208 in `03`) stated in §4; no other launcher values changed, loopback bind kept, GPUs 0/5 never touched, no secrets written to this repo (no API key/token exists on either the vLLM or browser path).

**Not recorded / owed by later stages:** live OpenCode session driven against this endpoint (incl. tolerance of `finish_reason=stop` with populated `tool_calls`); Ollama model load/serve per id (list-only here); `USAGE.md` refresh to the §5 flags/KV; chrlauncher-Chromium run (binary absent here, §6).

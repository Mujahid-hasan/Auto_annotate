# Using the shared Qwen3-Coder model on `megabeast` (team guide)

**Date:** 2026-12-29. **Sole endpoint source for §1–§8:** `docs/local-llm/03-setup-proof.md` (stage 3 `serve-fix`, attempt 2). Supporting context: `01-inventory.md`, `02-model-choice.md`; §9 additionally cites `04-strata-eval.md`, `05-agentic-proof.md`, `05-strata-trial-proof.md`, `06-opencode-live-session.md`, `06-strata-live-session-proof.md`, `07-strata-live-isolated-proof.md`.

**Answer first:** Open an SSH tunnel to **`192.168.55.23`**, point any OpenAI-compatible client at **`http://localhost:19412/v1`** (proof measured `http://127.0.0.1:19412/v1`), and select model **`qwen3-coder`**. There is **no API token** — the server listens only on `127.0.0.1:9412` and access inherits SSH login. Context is **32,768 tokens**, KV pool **48,208 tokens** (**1.47×** concurrency at 32,768 tokens/request), so send ordinary coding requests, not several full-32k prompts at once.

**Evidence tags used throughout:** **[proved]** = recorded in `03-setup-proof.md`; **[not verified]** = a client/config/command shape not executed in stage 3; **[not recorded]** = no measurement exists. Every command below is either copied verbatim from `03-setup-proof.md` or explicitly labelled.

---

## 1. Quick start — SSH tunnel (the only supported access path)

1. You need your own SSH login to the host `192.168.55.23` (each user needs their own SSH login; per-user account onboarding is **[not recorded]** in `03 §6`).
2. Run the tunnel command below in a terminal and **leave it open** while you use the model. Local port `19412` is the port proved in `03 §6`; any other free local port works (stated in `03 §6`, not separately tested).

Exact command executed and proved in `03 §6` (uses `~/.ssh/config` for the login):

```bash
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes -N -L 19412:127.0.0.1:9412 192.168.55.23
```

Teammate variant with an explicit username placeholder **[not verified]** (no invented username; `03 §6` executed the form above without `user@`):

```bash
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes -N -L 19412:127.0.0.1:9412 <user>@192.168.55.23
```

- Local forwarded endpoint: `http://127.0.0.1:19412` **[proved]**.
- OpenAI-compatible base URL: `http://localhost:19412/v1` — `localhost` and `127.0.0.1` are the same loopback address; the literal hostname `localhost` was **not separately measured** **[not verified]**. `http://127.0.0.1:19412/v1` is the exact form proved.
- No `api_key` / token is required or exists **[proved, `03 §6`]**: use any harmless placeholder string where a client demands one.

**Health and model check** (exact requests proved in `03 §6` / `03 §5`; `curl` wrappers shown as equivalent HTTP calls **[not verified]** as literal shell commands):

```bash
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:19412/health
curl -s http://127.0.0.1:19412/v1/models
```

Expected **[proved]**: `/health` → HTTP 200, empty body (0.98 s in the tunnel test); `/v1/models` → HTTP 200 with `id: "qwen3-coder"`, `root: "QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ"`, `max_model_len: 32768`.

---

## 2. curl example

Non-streaming chat completion through the tunnel. Method, path, model, `temperature 0.0`, `max_tokens 128`, and the `add(a,b)` one-liner task match `03 §5` Table C row 5 (tunneled coding test, HTTP 200) **[proved]**; the exact JSON body text is reconstructed from those recorded parameters, so the literal `curl` command below is **[not verified]** as an executed shell command:

```bash
curl -s -X POST http://127.0.0.1:19412/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-coder",
    "messages": [
      {"role": "user", "content": "Write a Python one-liner function add(a, b) that returns the sum of a and b, with a short docstring."}
    ],
    "temperature": 0.0,
    "max_tokens": 128
  }'
```

Recorded result for that test **[proved, `03 §5` Table C row 5]**: HTTP 200 in 0.896 s, 35 prompt tokens, 27 completion tokens = **30.131 output tok/s** (rule: `usage.completion_tokens / wall-clock seconds`), verbatim output:

````python
def add(a, b):
    """Return the sum of a and b."""
    return a + b
````

Proof also measured a longer loopback coding request (`max_tokens 320`): 320 completion tokens in 5.802 s = **55.157 output tok/s** on the same rule. Both are end-to-end wall-clock rates (prefill + scheduling + generation + transport), **not** decode-only rates.

---

## 3. Python (OpenAI SDK) example

**[not verified]** — the OpenAI Python SDK was neither installed nor called in stage 3; only HTTP requests to `/v1/chat/completions` were proved. The endpoint values (`base_url`, `model`, context limit, no real token) come from `03 §5`/`§6` **[proved]**.

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:19412/v1",
    api_key="unused",  # no token exists on the server; any harmless placeholder works
)

resp = client.chat.completions.create(
    model="qwen3-coder",
    messages=[{"role": "user", "content": "Write a Python function add(a, b) with a docstring."}],
    temperature=0.0,
    max_tokens=128,
)
print(resp.choices[0].message.content)
```

If your client requires a secret-shaped value for `api_key`, use a dummy string — **never** put a real personal key or password into a shared config or this repo.

---

## 4. Editor / agent configuration snippet (OpenCode)

**[not verified]** — no editor/agent configuration was exercised against this endpoint in stage 3. The provider schema below follows the working OpenCode provider block recorded for the *previous* model in `docs/archive/FINAL_STATUS.md` §"OpenCode configuration"; of the endpoint values, only **`baseURL`**, **`model` id**, and the no-token nature are **[proved]** by `03 §5`/`§6`. `timeout` and display `name` are inherited from the archived config, not from stage-3 proof.

Add this inside the `"provider"` object of `~/.config/opencode/opencode.json` (or `.jsonc`), adapt to your client:

```json
"qwen-coder-remote": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Qwen3-Coder (megabeast)",
  "options": {
    "baseURL": "http://localhost:19412/v1",
    "apiKey": "not-needed",
    "timeout": 600000
  },
  "models": { "qwen3-coder": { "name": "Qwen3-Coder-30B-A3B-Instruct-AWQ" } }
}
```

Select model **`qwen-coder-remote/qwen3-coder`** in OpenCode **[not verified]**. For Continue or another OpenAI-compatible editor, use the same three endpoint values — base URL `http://localhost:19412/v1`, model `qwen3-coder`, no real API key — while the tunnel is open **[not verified]**; do not copy other schema fields from this snippet into a different tool.

---

## 5. LAN-direct access — not available

**Do not use a LAN-direct URL.** The server is bound to loopback `127.0.0.1:9412` with no token **[proved, `03 §3`/`§6`]**; direct `GET http://192.168.55.23:9412/health` was **connection refused** **[proved, `03 §6`]**. No LAN-direct variant was enabled by stage 3, so none is documented here. Changing the bind to `0.0.0.0` would expose an unauthenticated API on the LAN and requires an explicit owner decision — **[not verified]** and not authorised by this guide.

---

## 6. Model name, context, and concurrency etiquette

- **Model to select:** `qwen3-coder` **[proved, `03 §5` `/v1/models`]**. Backing weights: `QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ` under vLLM 0.12.0 on GPU 3 only **[proved, `03 §3`]**. Do **not** use `qwen2.5-coder` (old launcher name) or any `-2507` identifier (`02 §2`).
- **Context ceiling:** `--max-model-len 32768` **[proved]** — prompt + completion must stay within 32,768 tokens. Requests above that are rejected by vLLM **[not verified]** (no over-length request was sent in stage 3).
- **Concurrency bar:** KV cache is **48,208 tokens** (2.21 GiB), reported max concurrency **1.47×** at 32,768 tokens/request, with `--max-num-seqs 4` **[proved, `03 §3`/`§5`]**.
  - **Safe [proved]:** 3 simultaneous short requests (64 completion tokens each) all returned HTTP 200, wall 0.987 s.
  - **Do not [inferred from observed KV line, `03 §5`]:** send 3 simultaneous full-32k requests — they would need 98,304 KV tokens > 48,208 available. Keep `max_tokens` modest and serialize long prompts.
- **Output cap:** the model stops at your `max_tokens`; a 320-token cap cut off a `merge_intervals` answer mid-expression **[proved, `03 §5` Table C row 1]**. Raise `max_tokens` only within the remaining context budget.
- **Quality [bounded]:** 5 smoke completions returned HTTP 200 with plausible code **[proved]**. No coding benchmark was run; the quantizer's "significant loss under 4-bit quantization" warning from `02` is unquantified on this host, and systematic quality is **[not recorded]**. Treat this as a shared convenience endpoint, not a verified accuracy baseline.

---

## 7. Start / stop / restart / logs on the server

The service runs persistently in tmux session **`qwen3-coder`**, deliberately left running for team access **[proved, `03 §7`]**. Server-side commands below are copied verbatim from `03 §7`; run them over SSH to the host (`<user>@192.168.55.23`, one connection per operation), not through the forwarded tunnel.

```bash
# --- Status / logs
tmux list-sessions
curl -s http://127.0.0.1:9412/health; echo      # expect HTTP 200, empty body
tail -f /tmp/vllm_qwen3_coder.log

# Stop (releases GPU 3 immediately)
tmux kill-session -t qwen3-coder

# Start again (32768 context; drop MAXLEN to 16384 if a future GPU is busier)
tmux new-session -d -s qwen3-coder -c /home/muja/auto-annotate \
  "MAXLEN=32768 bash /home/muja/auto-annotate/run_qwen3_coder_9412.sh 2>&1 | tee -a /tmp/vllm_qwen3_coder.log"
```

**Restart caveats** (from `03 §3`/`§7`):
- The launcher `/home/muja/auto-annotate/run_qwen3_coder_9412.sh` bakes in `CUDA_VISIBLE_DEVICES=3`. **Before any restart**, re-check free VRAM on GPUs 1–4 with `nvidia-smi` and edit that line if GPU 3 is no longer free. **Never use GPUs 0 or 5** — they belong to `miraz` **[doc, `01 §2`]**.
- First load after a stop takes ~3 min before `/health` answers (`init engine … took 127.78 seconds` observed, including `torch.compile`) **[proved, `03 §3`]**.
- `MAXLEN=16384` is offered as a lever in `03 §7`, but a 16384 launch was **never executed** (attempt op2-B never launched) — **[not verified]**.
- To close *your* SSH tunnel on your own machine, stop the terminal running §1 (`Ctrl-C` or close the window) **[not verified as a recorded command; the proof closed its tunnel after the test, `03 §6`]**. Closing the tunnel does not stop the server.

---

## 8. Troubleshooting

**Table 8a — Symptoms, checks, and fixes.** *Column definitions:* `Symptom` = what the teammate sees; `Likely cause` = condition consistent with `03-setup-proof.md`; `Check / fix` = recorded command or action; `Evidence status` = **[proved]** (recorded in stage 3) vs **[not verified]** / **[not recorded]**. *Denominator:* 6 symptom rows below; HTTP status codes other than 200/connection-refused were **not recorded** (0 observed). *Total:* 6 rows, of which 4 have a proved cause/fix and 2 rely on unverified or unrecorded behaviour.

| # | Symptom | Likely cause | Check / fix | Evidence status |
|---|---|---|---|---|
| 1 | `ssh -L …` exits immediately or local port is not forwarded | Port 19412 already in use locally, or SSH login/forwarding failed | `03 §6` uses `-o ExitOnForwardFailure=yes` so failure is explicit; pick another free local port in `-L <local>:127.0.0.1:9412` and use `http://localhost:<local>/v1` in clients | Local port conflict / other ports **[not verified]**; `ExitOnForwardFailure` form **[proved]** |
| 2 | `Connection refused` on `http://192.168.55.23:9412` | Expected: server binds loopback only, no LAN listener | Use the SSH tunnel from §1; do not bind `0.0.0.0` | **[proved, `03 §6`]** |
| 3 | `Connection refused` or no response on `http://localhost:19412/v1`, or wrong port | Tunnel closed, or local/remote ports mixed up (`19412` is local; `9412` is remote loopback) | Verify `/health` → HTTP 200 and `/v1/models` → `id: "qwen3-coder"`; reopen tunnel from §1 | **[proved, `03 §5`/`§6`]** |
| 4 | Model busy / very slow / request throttled / OOM error | KV pool 48,208 tokens = 1.47× at 32,768 tokens/request; `--max-num-seqs 4`; long concurrent prompts | Reduce `max_tokens` and prompt length, serialize requests, wait and retry; check `tail -f /tmp/vllm_qwen3_coder.log`; if stuck, stop/restart per §7 | KV/seq limits **[proved, `03 §3`/`§5`]**; specific HTTP 429/503 or OOM error strings **[not recorded]** (none occurred in 5 requests) |
| 5 | `/health` does not answer right after a §7 restart | First load takes ~3 min (127.78 s engine init observed); or GPU 3 is no longer free / wrong `CUDA_VISIBLE_DEVICES` | `tmux list-sessions`, `tail -f /tmp/vllm_qwen3_coder.log`, re-check `nvidia-smi` on GPUs 1–4 before relaunch (never 0/5) | **[proved, `03 §3`/`§7`]** |
| 6 | Answer stops mid-expression or mid-code | Hit your `max_tokens` cap | Increase `max_tokens` within the 32,768-token context budget | **[proved, `03 §5` Table C row 1]** |
| **Total** | **6 symptoms** | — | — | **4 fully proved (rows 2, 3, 5, 6); 2 partially proved (row 1 alternate port not verified; row 4 error strings not recorded)** |

---

## Evidence boundaries and stage accounting

Everything in this guide derives from `docs/local-llm/03-setup-proof.md` (5/5 chat completions HTTP 200; health/models/tunnel proved; persistence proved after SSH close via `:9014/status` GPU 3 = 19,667 MiB). Client-library calls, editor config files, explicit `<user>@` SSH form, `localhost` literal, alternate local ports, `MAXLEN=16384`, and over-limit/throttling error responses are explicitly **[not verified]** or **[not recorded]** above.

**Stage 4 (`usage-guide`) accounting:** Inputs: 3 docs (`01-inventory.md`, `02-model-choice.md`, `03-setup-proof.md`). Output: this guide (1 file), no endpoint or server changes. Removed from guidance: 1 access option (LAN-direct variant — refused by proof, `03 §6`; decision, not correctness). Unproven items labelled: 8 (client SDK call, OpenCode config, Continue/other editor config, `<user>@` SSH form, `localhost` literal, alternate tunnel ports, `MAXLEN=16384` launch, over-limit/throttling errors). SSH connections used by this stage: **0**. Remote writes: **none**. Local writes: this file only. No secret values appear in this document; no token exists for this endpoint.

---

## 9. Agentic OpenCode section (sources: `03-setup-proof.md`, `05-agentic-proof.md`, `06-opencode-live-session.md`, verdict from `04-strata-eval.md`)

**Answer first:** With **one** dual-forward SSH tunnel open, OpenCode can be pointed at two proved loopback OpenAI-compatible endpoints: **`http://127.0.0.1:19412/v1`** (`megabeast-vllm`, model **`qwen3-coder`**) and **`http://127.0.0.1:19434/v1`** (`megabeast-ollama`, only the 8 exact ids in `05 §2.1`). Streaming is proved on the vLLM endpoint (11 SSE payload chunks excluding `[DONE]`, `[DONE]` present, content `1\n2\n3\n4\n5`, in both tunnel tests). Tool calling is proved **parseable** only after the final restart added `--enable-auto-tool-choice --tool-call-parser qwen3_coder` (`05 §3/§5`): the forced `get_weather` call went from raw `<tool_call>…` XML arguments (`json.loads` fails) to `arguments = {"city": "Paris"}` (`json.loads` OK).

**Measured 32k-context warning (supersedes the earlier "[not verified]" label on the copy-paste shape below):** on **this machine**, the default-agent + global-config shape in §9.2/§9.3 and `opencode-megabeast.provider.json.txt` **fails before any tool call** — 40,302 input tokens against the 32,768 ceiling, HTTP 400, **2/2 attempts** (S1/S2); adding `OPENCODE_CONFIG_DIR` isolation alone still fails at 33,896 / 33,425 tokens, **2/2 attempts** (S3/S4). A **lean markdown agent + config isolation + `OPENCODE_DISABLE_CLAUDE_CODE=1`** fits at **8,752 first-step tokens** (peak 9,036), completing the forced `write → write → bash` loop **2/2 sessions** (S5 metered, S6 direct; `06` Tables A/B). Copy-paste recipe and measured token tables are in **§9.8**. Client tolerance of `05`'s `finish_reason=stop` with populated `tool_calls` remains **[not recorded]** (never presented to a client; real OpenCode streaming traffic returned `tool_calls` 3/3). Ollama load/serve remains **[not recorded]** (`06` sent 0 requests / 0 loads). The endpoints, model ids, tunnel command and HTTP-level verdicts in §9.1–§9.7 are **[proved]**; picker/reload steps in §9.3 remain **[not verified]**.

**Evidence tags in this section:** **[proved]** = recorded in `03-setup-proof.md` or `05-agentic-proof.md`; **[observed, `06`]** = measured in `06-opencode-live-session.md` (live OpenCode v2.1.4 session); **[measured fail]** = executed on this machine and failed; **[not verified]** = client/config/command shape not executed; **[not recorded]** = no measurement exists. No API key or token exists on either endpoint — use harmless placeholders only.

### 9.1 Exact proved multi-port tunnel command (`05 §2`)

Open **one** SSH connection that forwards both local ports, and leave it open while you work:

```bash
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes -N -L 19412:127.0.0.1:9412 -L 19434:127.0.0.1:11434 192.168.55.23
```

Forwarding map **[proved, `05 §2`]**: local `19412` → server loopback `127.0.0.1:9412` (vLLM `qwen3-coder`); local `19434` → server loopback `127.0.0.1:11434` (Ollama menu). `05` opened this exact command once per tunnel test (T1 and T2, 1 SSH connection each, then closed); `03 §6` proved the first `-L` leg alone (`19412:127.0.0.1:9412`). A `<user>@192.168.55.23` variant is **[not verified]** (no invented username; `03 §6`/`05 §2` used the form above via `~/.ssh/config`); each teammate needs their own SSH login (per-user onboarding **[not recorded]**). Closing the tunnel terminal stops forwarding but does not stop the server (`03 §6`/`§7`); tunnel-down browser-page behaviour is **[not recorded]**.

Proved checks while the tunnel is up: `GET http://127.0.0.1:19412/health` → HTTP 200, empty body (0.98 s in `03 §6`); `GET http://127.0.0.1:19412/v1/models` → HTTP 200, `id="qwen3-coder"`, `root="QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ"`, `max_model_len=32768` (`03 §6`, `05 R3`); `GET http://127.0.0.1:19434/v1/models` → HTTP 200 with the 8 ids in `05 §2.1`, byte-identical in T1 and T2. **0 Ollama completions were sent** in `05`; whether each Ollama id loads and serves is **[not recorded]**.

### 9.2 OpenCode provider blocks and exact model ids

Copy-paste placement file: **`docs/local-llm/opencode-megabeast.provider.json.txt`** (contains the same two blocks plus placement notes; **not** merged into any config file by this guide). Their `baseURL` and model ids are **[proved]** in `03`/`05`, and `apiKey` is a no-key placeholder only. The `megabeast-vllm` block shape is **[observed, `06`]** as an OpenCode v2.1.4 provider block **only with the lean agent in §9.8**; used with the default agent on this machine it is **[measured fail]** (see warning below and §9.8). The `megabeast-ollama` block shape was not driven by a client in `06` **[not verified]**.

> **Warning — snippet as written fails on this machine with the default agent.** Sending the default build agent's first tool-bearing request with these blocks and this machine's global config discovery measured **40,302 input tokens > 32,768 → HTTP 400** (2/2 attempts, S1/S2); with `OPENCODE_CONFIG_DIR` isolation but still the default agent it measured **33,896 / 33,425 tokens → HTTP 400** (2/2 attempts, S3/S4). No tool call ever ran in those four attempts. Use the lean-agent + isolation recipe in **§9.8** — do not stop at merging these provider blocks.

```json
"megabeast-vllm": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Qwen3-Coder (megabeast vLLM)",
  "options": {
    "baseURL": "http://127.0.0.1:19412/v1",
    "apiKey": "not-needed"
  },
  "models": {
    "qwen3-coder": { "name": "Qwen3-Coder-30B-A3B-Instruct-AWQ" }
  }
},
"megabeast-ollama": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Ollama (megabeast)",
  "options": {
    "baseURL": "http://127.0.0.1:19434/v1",
    "apiKey": "not-needed"
  },
  "models": {
    "qwen3:32b": { "name": "qwen3:32b" },
    "mistral-small3.2:latest": { "name": "mistral-small3.2:latest" },
    "gemma4:31b": { "name": "gemma4:31b" },
    "gemma4:26b": { "name": "gemma4:26b" },
    "gemma4:latest": { "name": "gemma4:latest" },
    "llama3.2-vision:90b": { "name": "llama3.2-vision:90b" },
    "gemma3:12b": { "name": "gemma3:12b" },
    "llama3.2-vision:latest": { "name": "llama3.2-vision:latest" }
  }
}
```

**Table 9a — Proved endpoints, exact model ids, and provider keys.** *Column definitions:* `Provider key` = key proposed in the snippet **[not verified]**; `baseURL` = proved local forwarded OpenAI-compatible URL; `Model ids` = exact `data[].id` strings; `Proved requests` = HTTP calls through the proved tunnels; `Decision` = intended use of this guide. *Denominator:* 2 providers, 9 model ids, 6 tunnel-core requests in `05` Tables B/C + 3 tunnel checks in `03 §6`. *Total row:* last row.

| # | Provider key [not verified] | baseURL [proved] | Model ids [proved] | Proved requests (source + rule) | Decision |
|---|---|---|---|---|---|
| 1 | `megabeast-vllm` | `http://127.0.0.1:19412/v1` | `qwen3-coder` (1; `03 §5`, `05 R3`) | `05` T1/T2 rows a,b (4 requests, HTTP 200); `03 §6` `/health`, `/v1/models`, coding chat (3 HTTP 200) | Use for agentic coding (parser flags present) |
| 2 | `megabeast-ollama` | `http://127.0.0.1:19434/v1` | 8 ids below (`05 §2.1`, T1 and T2 agree 8/8) | `05` T1/T2 row c (2 `/v1/models` listings, HTTP 200); **0 completions sent** | Selectable menu only; load/serve **[not recorded]** |
| **Total** | **2 providers** | — | **9 exact ids (1 vLLM + 8 Ollama)** | **6/6 tunnel-core HTTP 200 (`05`); 3/3 additional tunnel checks (`03 §6`); 0 Ollama completions** | **1 agentic proof target; 1 list-only menu** |

Exact Ollama ids, in returned order (`05 §2.1`, T1 and T2 byte-identical; **only** these 8 belong in `megabeast-ollama`): `qwen3:32b`, `mistral-small3.2:latest`, `gemma4:31b`, `gemma4:26b`, `gemma4:latest`, `llama3.2-vision:90b`, `gemma3:12b`, `llama3.2-vision:latest`. Do not add any other Ollama id — none was listed in `05`.

### 9.3 How to pick provider/model in OpenCode **[measured fail as written on this machine; see §9.8 for the working recipe]**

> **Warning — steps 2–4 below describe the default-agent flow that failed on this machine:** 40,302 input tokens (global config, 2/2 HTTP 400) and 33,896 / 33,425 tokens (isolated config dir, 2/2 HTTP 400). For a working session, follow **§9.8** (lean markdown agent via `--agent`, config isolation, `OPENCODE_DISABLE_CLAUDE_CODE=1`). The interactive picker/reload steps themselves remain **[not verified]**.

1. Open the dual tunnel from §9.1 and keep it open for the whole session.
2. Merge the two blocks from §9.2 (or `docs/local-llm/opencode-megabeast.provider.json.txt`) into **your own** `~/.config/opencode/opencode.json` (or `.jsonc`), inside its existing `"provider"` object **[not verified]**. No real key anywhere; `apiKey: "not-needed"` is a placeholder because no token exists. This guide did not edit any global config.
3. In OpenCode's provider/model selector **[not verified]**, choose **`megabeast-vllm` / `qwen3-coder`** (i.e. `megabeast-vllm/qwen3-coder`) for coding agents — that is the endpoint proved in `05` with the tool-call parser; choose **`megabeast-ollama` / `<one of the 8 exact ids above>`** only when you deliberately want a different model (its loading/serving is **[not recorded]**).
4. Reload/restart OpenCode if it does not pick up a newly added provider **[not verified]**. If requests fail, check the tunnel and `GET http://127.0.0.1:19412/health` first (§8 table row 3); the literal key binding or slash-command for the model picker is **[not verified]** and is not asserted here.

### 9.4 Tool-calling and streaming status (exact verdict from `05`, reconciled with `06`)

*Verdict rules (from `05 §2`):* **streaming pass** = 11 SSE `data:` payload chunks excluding `data: [DONE]`, `[DONE]` present, concatenated `choices[0].delta.content` verbatim `1\n2\n3\n4\n5`. **Tool properly parsed** = `message.tool_calls[0].function.name == "get_weather"` **and** `json.loads(function.arguments) == {"city": "Paris"}` **and** no tool markup in `message.content`; `finish_reason` is reported separately, not part of the pass rule.

**Table 9b — Tunnel-core streaming, tool-call and Ollama-list verdicts.** *Column definitions:* `Test` = request in `05` Tables B/C; `Launched? (decision)` = request sent; `HTTP` = status; `Correctness` = result under the rules above, separate from launch decision; `Source`. *Denominator:* 6 requests (T1 3 + T2 3, identical prompts/flags before and after the restart). *Total row:* last row.

| # | Test (identical in T1 and T2) | Launched? (decision) | HTTP | Correctness (`05` rule) | Source |
|---|---|---|---:|---|---|
| 1 | T1-a streaming, `stream=true`, "Count from 1 to 5, one number per line. Nothing else.", `max_tokens 64` | Yes (1) | 200 | **Pass:** 11 payload chunks excl. `[DONE]`; `[DONE]` present; content `1\n2\n3\n4\n5`; `finish_reason=stop` | `05` Table B-a |
| 2 | T1-b forced `get_weather(city)` tool call, `tool_choice` forcing `get_weather`, `temperature 0`, `max_tokens 128` | Yes (1) | 200 | **Not properly parsed (0):** `name=get_weather` ✓; `arguments` = raw `"<tool_call>\n<function=get_weather>\n<parameter=city>\nParis\n</parameter>\n</function>\n</tool_call>"` (`json.loads` fails) ✗; `content=""` ✓; `finish_reason=stop` | `05` Table B-b |
| 3 | T1-c `GET http://127.0.0.1:19434/v1/models` (names only; 0 completions) | Yes (1) | 200 | **Pass:** 8 exact ids listed | `05` Table B-c / §2.1 |
| 4 | T2-a streaming (same as row 1) | Yes (1) | 200 | **Pass:** 11 payload chunks excl. `[DONE]`; `[DONE]` present; content `1\n2\n3\n4\n5` | `05` Table C-a |
| 5 | T2-b forced `get_weather` tool call (same as row 2, after restart) | Yes (1) | 200 | **Properly parsed (1):** `name=get_weather` ✓; `arguments="{\"city\": \"Paris\"}"` → `json.loads` = `{"city": "Paris"}` ✓; `content=""` ✓. **Discrepancy kept separate:** `finish_reason=stop` (not `tool_calls`); live OpenCode tolerance **[not recorded]** | `05` Table C-b |
| 6 | T2-c `GET http://127.0.0.1:19434/v1/models` (names only; 0 completions) | Yes (1) | 200 | **Pass:** same 8 ids, byte-identical to T1 | `05` Table C-c / §2.1 |
| **Total** | **6 requests** | **6 launched** | **6/6 HTTP 200** | **Streaming 2/2 pass; tool properly-parsed 1/2 (0/1 before restart, 1/1 after); Ollama list 2/2 pass; `finish_reason=stop` on both tool runs** | `05` Tables B/C |

**Final parser flag and restart note (`05 §3–§5`, supersedes `03 §3` where they differ):** the running launcher `/home/muja/auto-annotate/run_qwen3_coder_9412.sh` adds **`--enable-auto-tool-choice --tool-call-parser qwen3_coder`** (confirmed in installed vLLM 0.12.0 `--help=all`, `05 §3`) and lowers **`--gpu-memory-utilization 0.95 → 0.90`**. If the service is restarted, use the current launcher on the server (verbatim in `05 §5`), **not** the `03 §3` text: two relaunches at `0.95` died at CUDA-graph capture OOM, the third at `0.90` reached health 200; stop→health downtime **886 s**, R3 launch→health **75 s** (`05 §4` server epochs). Tool-call arguments are parseable only with those parser flags active. Browser chat also works with the single-forward tunnel (`docs/local-llm/browser-chat.html`, real Chromium `file://` pass and CORS `Access-Control-Allow-Origin: *` on 4/4 raw requests, `05 §6`); configured chrlauncher Chromium binary was absent there, so chrlauncher testing is **[not recorded]**.

**`finish_reason` reconciliation with live OpenCode (`06` Tables B/C, §4):** `05`'s raw **non-streaming** forced call returned `finish_reason=stop` with populated JSON `tool_calls`. In `06`'s metered successful OpenCode session (S5, `stream=true`), all **3/3** responses with populated `tool_calls` returned **`finish_reason=tool_calls`**, `json.loads(arguments)` succeeded **3/3**, and OpenCode executed **3/3** (`write calc.py`, `write test_calc.py`, `shell python test_calc.py`), reaching final `TESTS_PASS`; the S6 direct repeat executed **3/3** (unmetered). So the `stop`-with-`tool_calls` anomaly did **not** reproduce in real streaming client traffic; **client tolerance of `finish_reason=stop` with populated `tool_calls` is [not recorded]** because that state was never presented to a client (`06 §4`), and the streaming-vs-non-streaming mechanism is **[not recorded]**. Keep Table 9b above as the raw `05` verdicts; the `06` live-client verdict is reported separately here and in §9.8.

### 9.5 Context and concurrency etiquette carried from `03` (with `05` capacity update)

- **Context ceiling [proved, `03 §5`, `05 §5`; over-limit response observed, `06` Table B]:** `--max-model-len 32768`; prompt + completion must stay within **32,768 tokens**. Four HTTP 400 over-limit error bodies were recorded in `06` (S2 **40,302**, S3 **33,896** and **33,425**, S4 **33,896** and **33,423** input tokens; S1's 400 body **[not recorded]**). See §9.8 for the lean-agent configuration that fits.
- **KV pool / concurrency bar:** `03 §3`/`§5` measured **48,208 KV tokens / 1.47×** at 32,768 tokens/request (util 0.95); after the `05` relaunch at util 0.90 it is **36,640 KV tokens / 1.12×** (`05 §4`) — this is the current bar. One full-32k request still fits (36,640 > 32,768); concurrent full-length requests do not. `--max-num-seqs 4` unchanged (`03 §3`, `05 §5`).
- **Safe [proved, `03 §5` Table C rows 2–4]:** 3 simultaneous short requests (64 completion tokens each) all returned HTTP 200, wall 0.987 s.
- **Do not [inferred from the observed KV line, `03 §5`/`05 §4`]:** send 3 simultaneous full-32k requests (98,304 KV tokens needed > 36,640 available). Keep `max_tokens` modest and serialize long prompts.
- **Output cap [proved, `03 §5` Table C row 1]:** a `max_tokens 320` cap cut a `merge_intervals` answer mid-expression; raise `max_tokens` only within the remaining context budget.
- **Model identity [proved, `03 §5`, `05 R3`]:** `qwen3-coder` (`QuantTrio/Qwen3-Coder-30B-A3B-Instruct-AWQ`, vLLM 0.12.0, GPU 3, loopback only). Never use `qwen2.5-coder` or a `-2507` identifier (`02 §2`).
- **Quality [bounded]:** 5 smoke completions in `03` + 2 streaming and 2 forced-tool calls in `05` returned HTTP 200; no coding benchmark was run, so systematic coding quality is **[not recorded]**. Treat this as a shared convenience endpoint, not an accuracy baseline.

### 9.6 Strata alternative — verdict only (`04-strata-eval.md`)

The single verdict in **`docs/local-llm/04-strata-eval.md`** (Answer first, §8) is **trial-alongside-on-spare-GPU**, not adoption or replacement: Strata Terminal native install under `muja`, first candidate `Qwen3.6-35B-A3B` Unsloth `UD-Q4_K_XL` (`--family qwen36 --model UD-Q4_K_XL`), `--context 32k --parallel 2 --vision off --access local --port 18080`, pinned to one re-measured spare ours-owned RTX 4000 Ada GPU (never 0/5, not GPU 3), loopback + SSH tunnel, with the incumbent vLLM `qwen3-coder` on GPU 3 **left untouched**. At evaluation time Strata correctness on megabeast was **[not recorded]** (0/6 candidates run) and no outside security audit is documented (`04 §10`); the gated first commands are in `04 §8`, and the upstream repository is `https://github.com/niko1221/strata`. No Strata provider block or Strata baseURL is given here — **[not verified]** as an OpenCode endpoint in `03`/`05` (the stage-7 proved Strata local endpoint, isolation bundle and live session are recorded separately in **§9.9**, sourced from `07-strata-live-isolated-proof.md`).

### 9.7 Stage accounting for this append

**Inputs:** 3 docs (`03-setup-proof.md`, `04-strata-eval.md`, `05-agentic-proof.md`). **Output:** this §9 append in `USAGE.md` + 1 new copy-paste snippet file (`docs/local-llm/opencode-megabeast.provider.json.txt`); existing §1–§8 unchanged. **Removed from guidance:** 0 (decision: none; correctness: no endpoint or server change). **Unproved shapes labelled [not verified]:** OpenCode provider schema/config placement, OpenCode model-picker steps and reload, `<user>@` tunnel variant, tunnel-down browser behaviour, any Strata OpenCode endpoint/provider block (plus `[not recorded]` wherever `05` has no measurement: live OpenCode tool-call tolerance of `finish_reason=stop`, Ollama model load/serve, chrlauncher-Chromium run, systematic coding quality). **SSH connections used by this stage: 0. Remote writes: none. Global config edited: none. Local writes: this file (append only) + the snippet file only.** No secret values appear in either file; no API key/token exists on these endpoints.

### 9.8 Live OpenCode 32k-context verification and copy-paste lean-agent recipe (`06-opencode-live-session.md`)

**Answer first:** On this machine, the §9.2/§9.3 default-agent snippet **fails before any tool call**: global-config discovery produced **40,302 input tokens > 32,768 → HTTP 400, 2/2 attempts** (S1/S2); `OPENCODE_CONFIG_DIR` isolation alone still produced **33,896 / 33,425 tokens → HTTP 400, 2/2 attempts** (S3/S4). A **lean markdown agent + config isolation + `OPENCODE_DISABLE_CLAUDE_CODE=1`** dropped the first-step prompt to **8,752 tokens** (peak **9,036** across the loop) and completed the forced `write calc.py → write test_calc.py → shell python test_calc.py` loop **2/2 sessions** — S5 metered via proxy, S6 direct to `19412` — with **3/3 tool calls parsed and executed in each**, final `TESTS_PASS`, and independent re-run of the agent's test exit 0 both times. Use the verbatim configuration below; keep the previously proved endpoints in §9.1–§9.2 unchanged.

**Stage and rules (`06` stage `verify-opencode-live-session`, OpenCode v2.1.4):** measurement chain S1–S5 = `opencode → 127.0.0.1:19413` (byte-forwarding logging proxy) `→ 127.0.0.1:19412` (pre-existing SSH tunnel) `→ 127.0.0.1:9412` (vLLM); S6 removed the proxy and pointed straight at `19412`. **Decision** = harness launched the session / proxy forwarded the request; **Correctness** = HTTP status, then separately `json.loads(arguments)`, completed OpenCode `tool_use` events, and independent test re-run — never merged. Token counts come from the vLLM HTTP 400 error body or the proxy's recorded prompt count (`06` Table B rule). **Denominators:** 6 session attempts (S1–S6) and 14 metered chat requests (S1 2 + S2 2 + S3 3 + S4 3 + S5 4; 5 smoke `GET /health` requests excluded); S6 was unmetered, so its HTTP-level and prompt-token counts are **[not recorded]** and it is reported from OpenCode events only.

**Table 9c — Measured first-tool-bearing request tokens and session outcomes (S1–S6).** *Column definitions:* `Attempt (decision)` = harness-launched attempt; `Config (decision)` = configuration sent; `Input tokens (observed; rule = vLLM HTTP 400 error body or proxy prompt count)`; `Main-request HTTP (correctness tier 1)`; `Tool-loop outcome (correctness tier 2)`; `Source`. *Denominator:* 6 session attempts. *Total row:* last row.

| # | Config (decision) | Input tokens (observed) | Main-request HTTP (correctness) | Tool-loop outcome (correctness) | Source |
|---|---|---|---|---|---|
| S1 | §9.2/§9.3 shape: project provider → proxy; default build agent; global config discovery | **[not recorded]** (proxy v1 stored no error body; 400 cause **[inferred]** from identical config/prompt/shape) | **400** | 0 tools attempted; exit 1 `compaction.unavailable` | `06` Table A S1, Table B S1·2 |
| S2 | S1 + proxy error-body instrumentation | **40,302** (> 32,768) | **400** | 0 tools attempted; exit 1 `compaction.unavailable` | `06` Table A S2, Table B S2·2 |
| S3 | S2 + `OPENCODE_CONFIG_DIR` isolation, `OPENCODE_DISABLE_CLAUDE_CODE=1`, `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1` (default agent) | **33,896** (main), **33,425** (retry) | **400** (2/2) | 0 tools attempted; exit 1 `provider.invalid-request` | `06` Table A S3, Table B S3·2/·4 |
| S4 | S3 + JSON `"agent"`/`"agents"` lean-agent blocks (no markdown agent file) | **33,896** (main), **33,423** (retry) — main count identical to S3, so JSON-only block had no measured effect | **400** (2/2) | 0 tools attempted; exit 1 `provider.invalid-request` | `06` Table A S4, Table B S4·2/·4 |
| S5 | S3 + markdown lean agent `.opencode/agent/verify.md`, run via `--agent verify`; metered via proxy | **8,752** first step; then 8,861 / 8,982 / **9,036 peak** | **200** (4/4 main requests) | **3/3** tools completed (`write`, `write`, `shell`); `TESTS_PASS`; exit 0 | `06` Tables A/B, §3, §5 |
| S6 | S5 config directly at `http://127.0.0.1:19412/v1` (proxy removed) | **[not recorded]** (no meter in path) | **[not recorded]** | **3/3** tools completed; `TESTS_PASS`; exit 0 (8.19 s wall) | `06` Table A S6, §3, §5 |
| **Total** | **6 launched** | **4 failed attempts = 6 HTTP 400 requests (S1 body not recorded; 5 observed error bodies: 40,302 / 33,896 / 33,425 / 33,896 / 33,423); 1 measured success at 8,752–9,036; 1 success unmetered** | **4/6 main attempts HTTP 400 (S1–S4; 6/14 metered chat requests); 1/6 200 for S5 (4/4 main chat requests); 1/6 [not recorded] (S6)** | **2/2 sessions completed the 3-step loop; 6/6 tools executed; 0 in the 4 failed attempts** | `06` Tables A/B |

**Table 9d — Request-level verdicts and explicitly unrecorded states.** *Column definitions:* `Check (rule)`; `Denominator`; `Result (correctness)`; `Decision (launched/kept)`; `Source`. *Denominator:* 14 metered chat requests for rows 1–3 (each stated separately for rows 4–5). *Total row:* last row.

| # | Check (rule) | Denominator | Result (correctness) | Decision (launched/kept) | Source |
|---|---|---|---|---|---|
| 1 | Metered `POST /v1/chat/completions`, `model=qwen3-coder`, `stream=true` (14/14) | 14 chat requests (S1 2 + S2 2 + S3 3 + S4 3 + S5 4; 5 smoke `GET /health` excluded) | **8/14 HTTP 200; 6/14 HTTP 400** (context length) | 14/14 proxy-forwarded | `06` Table B |
| 2 | S5 responses with populated `tool_calls`: `finish_reason=tool_calls`, `json.loads(arguments)` OK, OpenCode executed | 3 (S5·2–S5·4) | **`tool_calls` 3/3; parse OK 3/3; executed 3/3; argument-parse failures 0/3**; SSE `[DONE]` 8/8 on all HTTP 200, SSE JSON parse errors 0/8 | 3/3 kept in loop | `06` Tables B/C, §4 |
| 3 | HTTP-200 responses with no tool call | 5 (S1·3, S2·3, S3·3, S4·3, S5·5) | `finish_reason=stop` 5/5 (auxiliary text-only or final answer) | 5/5 text responses | `06` Table B |
| 4 | Client tolerance of `finish_reason=stop` **with** populated `tool_calls` | 0 driven | **[not recorded]** — never presented to a client; S5 streaming returned `tool_calls` 3/3; streaming-vs-non-streaming mechanism **[not recorded]** | 0 launched | `06` §4 |
| 5 | Ollama completions / loads | 0 | **[not recorded]** — 0 requests sent, 0 loads attempted; local `19434` free at every check (pre-existing tunnel forwarded `19412` only) | 0 launched | `06` §5, Table D |
| **Total** | **5 checks** | **14 metered chat requests + 0 stop-tolerance / 0 Ollama requests** (5 smoke health GETs excluded) | **8/14 HTTP 200, 6/14 HTTP 400; populated tool calls 3/3 parsed + executed; stop-tolerance and Ollama load/serve [not recorded]** | **14/14 forwarded; 0 stop-anomaly / 0 Ollama launched** | `06` Tables B/D, §4–§5 |

**Copy-paste lean-agent configuration — verbatim from `06 §6` (client-side only; no server or global-config change).**

Provider block (`megabeast-vllm`, direct S6 form; S5 used `http://127.0.0.1:19413/v1` only to meter through the proxy — use `19412` for normal use):

```json
"megabeast-vllm": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Qwen3-Coder (megabeast vLLM)",
  "options": { "baseURL": "http://127.0.0.1:19412/v1", "apiKey": "not-needed", "timeout": 600000 },
  "models": { "qwen3-coder": { "name": "Qwen3-Coder-30B-A3B-Instruct-AWQ",
                               "limit": { "context": 32768, "output": 8192 } } }
}
```

Lean agent file `.opencode/agent/verify.md` (verbatim from the measured agent artifact cited in `06 §6`, `%TEMP%\opencode\verify-live\work\.opencode\agent\verify.md`):

```markdown
---
description: Lean coding agent for live-session verification. Creates and edits files and runs bash only.
mode: primary
model: megabeast-vllm/qwen3-coder
tools:
  write: true
  edit: true
  read: true
  bash: true
  glob: true
  grep: true
  list: true
permission:
  edit: allow
  bash: allow
  read: allow
  glob: allow
  grep: allow
  list: allow
  webfetch: deny
  websearch: deny
  task: deny
  todowrite: deny
  todoread: deny
  skill: deny
  lsp: deny
---

You are a concise coding agent. Use the provided tools to create and edit files and to run bash commands. Follow multi-step instructions in order, one step at a time, waiting for each tool result before continuing. When a tool result shows a failure, fix the cause and retry. Keep final replies short.
```

Environment isolation and invocation (`06 §6`, verbatim values): `OPENCODE_CONFIG_DIR=<scratch>\oc-config3`, `OPENCODE_DISABLE_CLAUDE_CODE=1`, `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1`; run as `opencode run --standalone --auto --format json --agent verify -m megabeast-vllm/qwen3-coder "<prompt>"`. Open the tunnel from §9.1 first (or reuse an existing forward to server loopback `127.0.0.1:9412`; `06` reused a pre-existing single-forward tunnel on `19412` and opened **0 SSH connections**).

**Boundaries of this configuration claim:** proved for OpenCode **v2.1.4** on this machine's global-config state, a 4-request session peaking at **9,036 prompt tokens** (`06 §6`, §8). The S4→S5 drop from 33,896 to 8,752 bundled two changes (markdown agent file + plural `"agents"` JSON), so attribution between them is **[not recorded]**; S4 proves the JSON-only form alone had no measured effect. S5 offered 10 tools although the markdown agent allows 7 names; the identities of all 10 offered tools are **[not recorded]**. Per-component token shares of the default prompt (skills list / global `AGENTS.md` / tool schemas) are **[not recorded]**; default-agent usability on a machine without this global prompt baggage is **[not recorded]**. Sustained multi-turn sessions approaching 32,768 and compaction behaviour beyond the 9,036-token peak are **[not recorded]**; systematic coding quality beyond this toy task is **[not recorded]**. **Ollama load/serve per id is [not recorded]** (`06`: 0 requests / 0 loads), and **client tolerance of `finish_reason=stop` with populated `tool_calls` is [not recorded]** (§9.4).

**Stage accounting for this §9.8 update:** **Inputs:** 3 docs (`06-opencode-live-session.md`, current `USAGE.md §9`, `opencode-megabeast.provider.json.txt`), with `03`/`04`/`05` preserved as cited. **Outputs:** revised `USAGE.md §9` (new §9.8, warning callouts in §9/§9.2/§9.3, reconciled §9.4/§9.5) and revised `opencode-megabeast.provider.json.txt`; no endpoint, server or global-config change. **Removed from guidance:** 0 proved endpoints (decision); 4 config attempts S1–S4 were context-length failures in `06` (measurable from saved error bodies: yes for S2–S4, S1 body not recorded so its cause is **[inferred]**; duplicate/overlap = 0, wrong object = 0, unclassifiable = 0 outcomes). **Status reconciliation:** the earlier "`[not verified]` as an OpenCode config shape" label on §9.2 now applies only to the untested `megabeast-ollama` block and picker/reload steps; the `megabeast-vllm` + lean-agent shape is **[observed, `06`]**, while the default-agent shape is **[measured fail]** here. `03 §6`'s "[not recorded]" for over-limit error strings is superseded in §9 by `06`'s recorded 400 bodies (stage-4 §1–§8 accounting remains unchanged). **SSH connections used by this docs stage: 0. Remote writes: none. Global config edited: none. Local writes: `USAGE.md` and `opencode-megabeast.provider.json.txt` only.** No secret values appear in either file; no API key/token exists on these endpoints.

*Repository-rules note for the owner:* CLAUDE.md reporting rules are applied above (source artifact + rule for numbers, table titles/column definitions/denominators/total rows, decision separate from correctness, `[not verified]` / `[not recorded]` stated explicitly). Per the squad brief, the owner arranges the one review — no reviewer was launched by this worker.

---

### 9.9 Strata local section — proved isolated live OpenCode session (`07-strata-live-isolated-proof.md`)

**Answer first:** A real OpenCode multi-step tool loop on Strata **completed** under the isolated config in `07-strata-live-isolated-proof.md` (stage 7, `strata-live-isolated`; `ses_d3edc0f26ffeNvRSlVv8YblOUI`): `opencode v2.1.4`, `--standalone --auto --format json --agent strata --model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none`, **exit 0**, 2/2 tool calls completed (`write` + `shell`), final text answer, harness-independent re-run exit 0 (`All asserts passed!`), wall **22.402 s** [observed, `07 §5`, `strata_iso_tunnel.log` §E]. With `reasoning_effort=none` (variant `none`), the HTTP coding smoke produced **320 completion tokens / 0 reasoning tokens / 1,135 visible chars in 4.318 s = 74.113 visible tok/s** (rule: visible = completion − reasoning; tok/s = tokens / unrounded wall-clock seconds per `03 §5`, `07 Table A` row B). *Decision:* Strata was relaunched on the freest re-measured spare GPU and rolled back; it is **not adopted** by `07` (`07` Answer first, §7). *Correctness:* model load, `/v1/models`, HTTP answering/streaming, visible-content coding answer and the live multi-step OpenCode tool loop are proved at this scope; `--parallel 2` concurrency, longer multi-turn behaviour and quality beyond this toy task remain **[not recorded]** (`07` Answer first, §7).

**Evidence tags for §9.9:** **[observed, `07`]** = captured in a recorded artifact of stage 7 (`strata_iso_*.log`, `:9014/status`, session `ses_d3edc0f26ffeNvRSlVv8YblOUI`); **[inferred, `07`]** = arithmetic from a stated `07` rule (subtraction, tok/s); **[doc, `07`]** = quoted from `04 §8`, `05 §§5.2–5.3/§7`, `06`-strata §C or `06` §6 as cited by `07`; **[not recorded]** = not returned by a recorded command. *Decision* (launch / tunnel / rollback) and *correctness* (answered / tool loop ran) are separate dimensions. Every number names its source artifact and the rule that produced it. No SSH was used by this docs section.

#### 9.9.1 Re-measure, choose the GPU, launch (`07 §1`, `07 §3`; exact flags from `04 §8`)

Selection rule **[observed/inferred, `07 §1`, `§3`]:** `GET http://192.168.55.23:9014/status` (0 SSH), free MiB = `total − used` **[inferred]** from that payload; choose the **freest spare ours-owned GPU among 1/2/4** — **never 0/3/5** (0 and 5 belong to `miraz` [`doc`, `01 §2`]; 3 is the incumbent vLLM). Strata display GPU numbers are **1-based**, while `--gpu` is the **0-based `nvidia-smi` index** (`05 §3`; re-measure + `--gpu` rule restated in `07 §6`).

**Table 9e — Stage-7 GPU memory (MiB) and spare selection.** *Column definitions:* `GPU` = `nvidia-smi` index; `Op0 baseline` = `:9014` used MiB at `2026-12-29T09:26:31Z` **[observed, `07 §1`]**; `Op0 free` = `20,475 − used` **[inferred, `07 §1` rule]**; `After launch` = `:9014` used MiB at `09:31:02Z` **[observed, `07 §3`]**; `Final` = `:9014` used MiB at `09:32:15Z` **[observed, `07 §6`]**. *Denominator:* 6 GPUs + 1 total row. *Total row:* last row. *Decision vs correctness:* selection/launch/rollback are decisions; "only GPU 1 rose, then returned to baseline" is the placement correctness result.

| GPU | Op0 baseline (used) | Op0 free (20,475 − used) | After launch (used) | Final (used) | Note |
|---|---:|---:|---:|---:|---|
| 0 (miraz) | 302 | 20,173 | 302 | 302 | unchanged throughout |
| 1 (spare ours) | 736 | **19,739** | **19,419** (+18,683 vs Op0 **[inferred subtraction, `07 §3`]**) | **736** | freest spare → `--gpu 1`; freed by rollback |
| 2 (ours) | 4,280 | 16,195 | 4,280 | 4,280 | unchanged |
| 3 (incumbent) | 19,257 | 1,218 | 19,257 | 19,257 | untouched by this stage (serving, health 200, `07 §6`) |
| 4 (ours) | 4,866 | 15,609 | 4,866 | 4,866 | unchanged |
| 5 (miraz) | 312 | 20,163 | 312 | 312 | unchanged throughout |
| **Total** | **6 GPUs (29,753 MiB used [inferred sum of the 6 `:9014` used values, `07 §1`])** | **spare ranking 1 > 2 > 4** | **6 GPUs; only GPU 1 rose** | **6 GPUs; all identical to Op0** | **freest-spare rule → GPU 1; placement gate held** |

`07 §3` also measured `nvidia-smi` free field at `2026-12-29T09:28:15Z`: GPU1 **19,285** > GPU2 **15,741** > GPU4 **15,155** MiB **[observed, `07 §3`]** — same ranking as the `:9014` rule; the two GPU1 free measures differ by **454 MiB** **[inferred subtraction, `07 §3`]** (both recorded; selection rule was `:9014` total − used). The launch printed `Loading the model…` ticks at **15 s** and **60 s** (local wall `09:28:12Z→09:30:54Z`, **162 s incl. SSH setup** **[observed, `07 §3`]**). Incumbent `127.0.0.1:9412` LISTEN pid **1024059** was present before launch **[observed, `07 §3`]**.

Launch command — exact flags from `04 §8` / `05 §7`, executed verbatim in `07 §3` with `--gpu 1` **[observed, `07 §3`]**. Re-measure first and substitute the re-measured freest spare for `1` (never `0/3/5`; `07 §1`, `§3`, `§6`):

```bash
ssh muja@192.168.55.23   # one connection per operation, BatchMode=yes, ConnectionAttempts=1
~/.local/bin/strata launch --family qwen36 --model UD-Q4_K_XL --context 32k \
  --parallel 2 --vision off --gpu 1 --access local --port 18080 --yes --no-tui
~/.local/bin/strata launch --status
# Expect verbatim: ud-q4_k_xl-32k: ready at http://127.0.0.1:18080  [observed, 07 §3]
```

Only `--access local` was used; no LAN exposure (`07` Answer first, §3). Strata `0.2.44` / engine `0.1.94` were cached under `muja` (`07` header, `§3`).

#### 9.9.2 Single `-L 18080` tunnel (`07 §4`)

One SSH tunnel for the entire operation — **Strata forward only**, no incumbent `19412` forward this stage **[observed, `07 §4`]**:

```bash
ssh -o BatchMode=yes -o ConnectionAttempts=1 -o ExitOnForwardFailure=yes \
    -N -L 18080:127.0.0.1:18080 muja@192.168.55.23
```

Shape verbatim from `07 §4` (`-N -L 18080:127.0.0.1:18080` **only**, with `BatchMode=yes`, `ConnectionAttempts=1`, `ExitOnForwardFailure=yes`; full user@host line matches `04 §8` Operation 6). Opened `2026-12-29T09:31:14Z`, terminated cleanly; local port 18080 free before and after **[observed, `07 §4`]**. Readiness: `GET /v1/models` attempt 1, **0.3 s to first response** **[observed, `07 Table A` row A]** → HTTP 200, `id=qwen3.6-35b-a3b-ud-q4_k_xl`, `status.value=loaded`, `max_model_len 32768`.

#### 9.9.3 Variant `none`, project provider and isolation bundle (`07 §2`, `07 §5`)

**Workdir shape (`07 §2`):** a fresh scratch dir outside the repo containing only `opencode.json` + `.opencode/agent/strata.md`, plus **empty** isolated `OPENCODE_CONFIG_DIR` and `XDG_CONFIG_HOME` dirs under that scratch tree **[observed, `07 §2`]**.

Project-only provider config: the `05` Op5 `strata connect opencode --check` config (`05 §4` JSON) **verbatim with one recorded change** — `compaction: {"auto": false}` replacing Op5's `auto:true` + `buffer: 13672` **[observed, `07 §2`]**. Key values: provider `strata`, `baseURL: "http://127.0.0.1:18080/v1"`, `apiKey: "strata-local"` (**placeholder, not a secret**), `limit: {context: 32768, input: 28672, output: 4096}`, variants `low` / `none` (`body: {"reasoning_effort": "none"}`) / `budget`, `reasoningField: "reasoning_content"` **[observed, `07 §2`, `05 §4` JSON]**. **Select variant `none` in `--model`:** `strata/qwen3.6-35b-a3b-ud-q4_k_xl#none` **[observed, `07 §5`]** — plain `strata/qwen3.6-35b-a3b-ud-q4_k_xl` without effort spent the entire token budget in reasoning in `05 §5.2` (`07 §2`, `07 §4`).

Lean agent `.opencode/agent/strata.md` — recorded shape **[observed, `07 §2`]**: `mode: primary`, `model: strata/qwen3.6-35b-a3b-ud-q4_k_xl`, tools `write/edit/read/bash/glob/grep/list: true`, permissions allow `edit`/`bash` and deny `webfetch/websearch/task/todowrite/todoread/skill/lsp`, one-paragraph body (the `06 §6` measured shape). Its exact file text is **[not recorded]** in `07`.

**Table 9f — Isolation environment (`07 §2`, `§5`).** *Column definitions:* `Setting` = env var or config field; `Recorded value (decision)` = value set by stage 7; `Source` = artifact/section. *Denominator:* 5 bundle settings (the 2 rejected preflight variants are documented in the prose below, not as table rows). *Total row:* last row (bundle outcome, not per-component proof).

| # | Setting (decision) | Recorded value | Source |
|---|---|---|---|
| 1 | `OPENCODE_CONFIG_DIR` | empty isolated dir under scratch (`…\strata_iso\oc-config` in `debug paths`) | `07 §2`, `§5` |
| 2 | `XDG_CONFIG_HOME` | empty isolated dir under scratch | `07 §2`, `§5` |
| 3 | `OPENCODE_DISABLE_CLAUDE_CODE` | `1` | `07 §2` |
| 4 | `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS` | `1` | `07 §2` |
| 5 | Project `opencode.json` + lean agent | provider `strata` with `compaction: {"auto": false}`; `.opencode/agent/strata.md` | `07 §2` |
| **Total** | **5 setting bundle** | **first-step input 3,902 tokens, reasoning 0 (rule = `step_finish` token counts, `07 §5`)**; **0 compaction / 0 MCP lines** in the 71-line local log window `09:31:24Z–09:32:0xZ` **[observed, `07` Answer first, §5]** | **`07 §2`, `§5`** |

**Explicit bounds on the isolation claim (`07 §2`, `§5`):** `OPENCODE_CONFIG_DIR` redirection does **not** unregister global config documents from the debug source list — `debug config` still listed **9 source documents** including global `~/.config/opencode/opencode.json{.jsonc}` with `mcp.servers`; an explicit `OPENCODE_CONFIG=<work file>` variant produced byte-identical debug output (**28,613 chars**) and was rejected as ineffective; a fake `USERPROFILE`/`HOME` variant redirected `debug paths` but exited **1** with `Managed service port 28894 on 127.0.0.1 is already in use by another process` and was rejected **[observed, `07 §2`]**. Local preflight: **8 `opencode` invocations**, 0 SSH, 0 model requests; `shutil.which("opencode")` → `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD` (bare name fails in Python subprocess, `05 §5.3`); client `opencode v2.1.4` vs Strata vendor-tested `2.2.3` (`05 §4`) — skew recorded, no effect observed in this session (`07 §2`). First-step **3,902** input tokens (`07 §5`) vs the **28,672** input limit (`07 §2`) gives **24,770** tokens of headroom **[inferred subtraction, `07 §5`]**; for contrast, **40,302** (default agent + global config) and **33,896** (config-dir isolation alone) were **HTTP 400** failures in `06`, cited by `07` Answer first (not re-measured in `07`). Per-component attribution among the 5 bundle settings is **[not recorded]** (`07` Answer first, §5); `07` does not claim every part is necessary, only that this exact bundle completed the loop on this machine.

#### 9.9.4 HTTP smokes and streaming through the tunnel (`07 §4`, Table A / §4.1)

**Table 9g — Stage-7 tunnel items.** *Column definitions:* `#`/`Item` = request; `HTTP` = status; `Elapsed` = observed wall time; `Tokens` = `prompt / completion / reasoning` from `usage`; `Visible-content rate` = rule below; `Result (correctness)`. *Measurement rule (`03 §5`, stated in `07 Table A`):* tok/s = tokens / wall-clock seconds (local monotonic timer, rates computed from unrounded elapsed; recomputing from 3-decimal display differs by ≤0.01 tok/s); *visible tokens* = `completion_tokens − completion_tokens_details.reasoning_tokens` where present, else **[not recorded]**. Smoke prompt (identical to `06` rows B/D): *"Write a Python function merge_intervals(intervals)… docstring, type hints, three examples in comments"*, `max_tokens 320`, temperature 0. *Denominator:* 4 tunnel items (1 models GET + 1 coding-smoke POST + 1 streaming POST + 1 live `opencode run` session). *Total row:* last row.

| # | Item | HTTP | Elapsed | Tokens (prompt / completion / reasoning) | Visible-content rate | Result (correctness) |
|---|---|---|---|---|---|---|
| A | `GET /v1/models` (readiness, attempt 1) | 200 | 0.3 s to first response | — | — | `status.value=loaded`, `max_model_len 32768` |
| B | Strata coding smoke, `reasoning_effort: none` | 200 | 4.318 s | 40 / **320** / **0** | **74.113 tok/s** (320 visible; reasoning 0) | **1,135 visible chars**: typed `merge_intervals` with docstring + 3 doctest examples; ends mid-comment (`# Merge'`) at the 320 cap — cap-truncated, not a quality verdict |
| C | Strata streaming, `reasoning_effort: none`, count 1–15, `max_tokens 256` | 200 `text/event-stream` | 1.261 s | 30 / 36 / 0 | first chunk 0.655 s; **first content chunk 0.856 s** | 24 data chunks (21 content, 0 reasoning), `[DONE]`, content `1…15` complete |
| E | Live `opencode run` isolated (§9.9.5) | — (client exit 0) | 22.402 s harness wall | step tokens in §9.9.5 (reasoning 0/0) | — | **2/2 tool calls completed**, final answer, independent re-run exit 0 |
| **Total** | **4 items** | **3/3 HTTP 200 (A–C)** | — | — | visible rate from row B only (`07 Table A` rule) | **Live session correctness: Yes** (§9.9.5) |

**Two streaming levels (`07 §4.1`):** HTTP level = `text/event-stream`, 24 data chunks, first content at 0.856 s, clean `[DONE]` **[observed, `07 Table A` C]**. In-session level = `--format json` events arrived incrementally at harness offsets `10.589, 18.305, 19.156, 20.323, 20.836, 22.037` s; successive gaps **7.716 s** (startup + first generation) then **≤1.201 s** **[observed/inferred from §E offsets, `07 §4.1`]**. Bound: run-mode delivers completed `text` parts (the single final text part spans **1.655 s** server-side); token-by-token TUI rendering and provider `finish_reason` values in run-mode events are **[not recorded]** (`07 §4.1`; client exposed `step_finish reason=tool-calls` instead).

#### 9.9.5 Intervals task shape and live session (`07 §5`)

Command **[observed, `07 §5`]:** resolved `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD`, cwd = the §9.9.3 workdir, env = §9.9.3 isolation env, stdin = DEVNULL:

```bash
opencode run --standalone --auto --format json --agent strata \
  --model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none "<task prompt below>"
```

Task prompt (verbatim, identical to `06 §E` — **the intervals task shape**; `07 §5`):

> *"Create a file intervals.py in the current directory containing a merge_intervals(intervals) function with a docstring and type hints, plus three assert-based self-tests at the bottom that run when the file is executed. Then run the file with python and report in your final message whether all asserts passed, quoting the command output. Do not ask questions."*

**Table 9h — Stage-7 session transcript.** *Column definitions:* `Offset (observed)` = harness wall offset from `strata_iso_tunnel.log` §E; `Event` = OpenCode `--format json` event; `Tokens (rule = step_finish token counts, `07 §5`)`; `Result (correctness)`. *Denominator:* 8 events (`step_start:3, tool_use:2, step_finish:2, text:1`). *Total row:* last row.

| Offset (observed) | Event | Tokens (`input / output / reasoning / cache.read`) | Result (correctness) |
|---|---|---|---|
| +10.589 s | `step_start` | — | started |
| +18.305 s | `tool_use write` completed | — | `Created file successfully: intervals.py` |
| +18.305 s | `step_finish reason=tool-calls` | 3902 / 558 / **0** / 0 | step 1 succeeded |
| +19.156 s | `step_start` | — | started |
| +20.323 s | `tool_use shell` completed | — | `python intervals.py` → `All asserts passed!` (provider exit 0) |
| +20.324 s | `step_finish reason=tool-calls` | 23 / 59 / **0** / 4460 | step 2 succeeded |
| +20.836 s | `step_start` | — | started |
| +22.037 s | `text` | — | final answer quoted `All asserts passed!` and summarised the 3 self-tests |
| **Total** | **8 events; 2/2 tools completed, 0 failed** | **3,925 input / 617 output / 0 reasoning / 4,460 cache.read [inferred sums of the two `step_finish` rows]** | **session exit 0 at 22.402 s harness wall; independent re-run of `intervals.py` exit 0, `All asserts passed!`** |

Agent-created `intervals.py`: **1,653 bytes**, sha256 `3c22a895ef4df6daa3167e97b075ac25b355045d48d9f5b502c541ea16ca98e4`, strict UTF-8 clean **[observed, `07 §5`]**; head: typed `merge_intervals(intervals: List[Tuple[int, int]])`, docstring with 3 doctest examples, sort+merge body, `__main__` block with 3 asserts (overlap / adjacent / contained) then `print("All asserts passed!")`. The final `text` part is quoted in full in `strata_iso_tunnel.log` §E and condensed in `07 §5`.

#### 9.9.6 Rollback and final state (`07 §6`)

```bash
~/.local/bin/strata launch --stop      # rollback: Stopped ud-q4_k_xl-32k. (exit 0)
~/.local/bin/strata launch --status    # Nothing from 'strata launch' is running. (exit 0)
```

Same-connection reads after rollback **[observed, `07 §6`, `strata_iso_rollback.log`]**: incumbent `127.0.0.1:9412` LISTEN pid **1024059**, health **HTTP 200**, tmux `qwen3-coder` created `Tue Dec 29 20:09:26 2026` AEDT (pre-existing — **not** restarted by stage 7). Final `:9014` at `2026-12-29T09:32:15Z`: all 6 GPUs identical to the Op0 baseline in Table 9e (GPU1 **19,419 → 736** MiB **[observed, `07 §6`]**). **Strata is currently stopped**; nothing to stop. To relaunch, repeat §9.9.1–§9.9.5 from a fresh `:9014` measurement; never `0/3/5` (`07 §6`, `05 §7`).

#### 9.9.7 Bounds, unrecorded items and stage accounting (`07 §7`)

- **[not recorded]:** `--parallel 2` concurrency (2-session slot behaviour), longer multi-turn sessions toward the 32,768 input ceiling, systematic answer quality beyond the toy intervals task, per-component attribution of the isolation bundle, token-by-token TUI rendering, provider `finish_reason` in run-mode events (`07` Answer first, §4.1, §5, §7). Same-prompt incumbent comparison was run in `06-strata-live-session-proof.md`, **not** in `07` (`07 §7`).
- **Stage-7 accounting (`07 §7`, Table B):** **Inputs:** 1 approved task brief, 4 input docs (`04 §8`, `05 §§5–7`, `06`-strata §C, `06` §6), 1 candidate service. **Outputs:** 1 relaunched-then-rolled-back Strata service, **3 HTTP requests through one tunnel** (3/3 HTTP 200), **1 completed live session** (2/2 tool calls, final answer, independent re-run pass), `07-strata-live-isolated-proof.md`. **Removed:** **0 failed items of 6 scheduled stage items** (launch, 4 tunnel items, rollback) — split: duplicate/overlap **0**, wrong object **0**, unclassifiable **0**; the §9.9.3 fake-`USERPROFILE` variant was a local preflight rejection counted in `07 §2`, not a stage-item removal. **SSH budget:** **3 SSH operations** (launch / tunnel / rollback), **1 connection per operation**, **3 `:9014` HTTP snapshots** (0 SSH), **0 retries**, **0 polling loops** (`07 §7` Table B).
- **Decision vs correctness (`07 §7`):** *Decision* = Strata remains a trial stack, not adopted; *Correctness* = loading ✓, `/v1/models` ✓, visible-content coding answer under `none` ✓, HTTP streaming ✓, live multi-step OpenCode tool loop ✓, in-session incremental events ✓ (bounded in §9.9.4). No secret values appear above; `strata-local` is the placeholder from the verbatim Op5 config (`05 §4`, `07 §2`).

*Repository-rules note for the owner:* CLAUDE.md reporting rules are applied above (source artifact + rule for every number, table titles/column definitions/denominators/total rows, decision separate from correctness, `[not recorded]` stated explicitly). Per the squad brief the owner arranges the one review — no reviewer was launched by this worker.

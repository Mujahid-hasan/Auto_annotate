# 06 — Live OpenCode session against megabeast `qwen3-coder`: finish_reason, tool-loop, streaming (verification)

**Stage:** `verify-opencode-live-session` (verify role), squad attempt 1. **Date:** 2026-12-29 (UTC; server clock `+11:00` in `05`).
**Inputs:** `docs/local-llm/05-agentic-proof.md` (parser flags `--enable-auto-tool-choice --tool-call-parser qwen3_coder`, util 0.90, KV 36,640; raw non-streaming forced call returned JSON arguments with `finish_reason=stop`, live-client tolerance **[not recorded]**), `docs/local-llm/USAGE.md §9` + `opencode-megabeast.provider.json.txt` (provider blocks, marked **[not verified]** there), running vLLM service on GPU 3 (`127.0.0.1:9412`).
**Evidence tags:** **[observed]** = captured in a recorded artifact this stage; **[doc]** = read from a repo doc; **[inferred]** = arithmetic/label from tagged inputs; **[not recorded]** = not returned by a recorded command. Every number names its source artifact and rule. **Decision** (launched/kept) and **correctness** (HTTP 200 / correctly parsed / executed) are separate columns everywhere.

**Measurement chain (S1–S5):** OpenCode `v2.1.4` → local logging pass-through proxy `127.0.0.1:19413` → pre-existing SSH tunnel leg `127.0.0.1:19412` → vLLM `127.0.0.1:9412`. The proxy forwards bytes verbatim (chunk-wise flush) and meters a copy: per-request HTTP status, timing, SSE payload-chunk count, `[DONE]`, `finish_reason` values, reassembled streamed `tool_calls`, and `json.loads` of each reassembled `arguments`. Source artifact: `proxy.jsonl` per attempt (temp dir `%TEMP%\opencode\verify-live\attemptN\`, outside the repo; derived tables below are computed from those rows by `analyze.py` in the same folder). **S6** repeated the successful config with the proxy removed (provider straight to `19412`); its HTTP-level denominator is **[not recorded]** by design (no meter in path) and it is reported from OpenCode's own events only.

---

## Answer first

**A real OpenCode coding session with `qwen3-coder` completed a forced multi-step tool loop — but only after the client prompt was shrunk. As guided by `USAGE.md §9` (default agent, this machine's global config), the session never reaches a first tool call: vLLM rejects the first request with HTTP 400 because it carries 40,302 input tokens against the 32,768 context ceiling.**

- **Finish_reason verdict (the `05` open question):** in the metered successful session (S5), all 3 tool-bearing responses returned **`finish_reason=tool_calls`** (not `stop`), OpenCode executed all 3 tool calls, and the loop continued to a final text answer. So under OpenCode's actual traffic pattern (`stream=true` on 14/14 metered chat requests), no `stop`-tolerance is needed — the `stop`-with-`tool_calls` seen in `05` did **not** reproduce in streaming client traffic (3/3 `tool_calls`). Why the raw non-streaming probe in `05` returned `stop` is **[not recorded]** (streaming-vs-non-streaming mechanism is inference, §4).
- **Argument parsing:** 3/3 populated `tool_calls` in S5 had `json.loads(arguments)` succeed (proxy-reassembled from streamed deltas); 3/3 were executed by OpenCode (`tool_use … completed` events) and S6 (direct, no proxy) repeated 3/3 executed. **Argument-parse failures in the successful configuration: 0/3.**
- **Default configuration failure:** S1+S2 (guide shape, global config discovery): first tool-bearing request HTTP 400, **40,302 input tokens > 32,768** (S2 error body recorded; S1 same-shape request also 400, body not recorded by the first proxy version). S3+S4 (isolated config dir, default agent): still 400 at 33,896 / 33,425 tokens. Only S5/S6 (lean custom agent, short system prompt) fit: first-step prompt 8,752 tokens.
- **Streaming UX (S5):** first byte 0.55–1.90 s per request, max intra-response wire gap 0.52 s, session wall 11.4 s for 4 requests; OpenCode step events arrived every ~1–2 s. No stall >0.52 s was recorded in S5 (§3).
- **Ollama:** **0 requests sent, 0 loads attempted** this stage (no owner go-ahead for a GPU-state-changing load appears in the assignment inputs, and the pre-existing tunnel forwards only `19412` — `19434` was free throughout; see §5). The 8-id menu remains exactly as recorded in `05 §2.1` **[doc]**; load/serve per id is **[not recorded]**.

---

## 1. Rules stated before verdicts

- **Decision (launched/kept)** = the harness launched the session attempt / the proxy forwarded the request. **Correctness** = HTTP 200, then separately: tool arguments `json.loads`-parse, OpenCode executed the call, independent re-run of the agent's test passed. Never merged.
- **Properly parsed (tool call)** = reassembled `function.name` non-empty **and** `json.loads(function.arguments)` succeeds **and** the call appears as a completed OpenCode `tool_use` event (S5/S6). `finish_reason` reported separately.
- **Finish_reason verdict rule:** "tolerated" requires a driven response with `finish_reason=stop` **and** populated `tool_calls` followed by OpenCode execution. A response with `finish_reason=tool_calls` followed by execution is recorded as "correct finish_reason, executed" — a different, stronger state.
- **Denominators:** chat requests exclude the 1 smoke `GET /health` per attempt (listed separately). Session attempts denominator = 6 (S1–S6).

Prompt driven in every session attempt (identical text, source: harness `PROMPT`, also in each `summary.json`): create `calc.py` (`add`, `mul` with docstrings) → create `test_calc.py` (asserts `add(2,3)==5`, `mul(3,4)==12`, `add(-1,1)==0`, prints `TESTS_PASS`) → run `python test_calc.py` via bash → fix and rerun if failing → final line `TESTS_PASS`/`TESTS_FAIL` only. Scratch workdir started empty (only `opencode.json`) each attempt.

---

## 2. Session attempts (denominator = 6 attempts)

**Table A — Attempts S1–S6.** *Columns:* `Config (decision)` = what the harness launched, changed only where stated; `Session launched?` = decision; `OpenCode exit` = correctness (client exit code from harness `summary.json`); `Tool calls executed` = completed OpenCode `tool_use` events; `Independent check` = harness re-ran the agent's `test_calc.py` afterwards (separate from agent's own bash run).

| # | Config (decision) | Session launched? | OpenCode exit (correctness) | Tool calls executed | Independent check |
|---|---|---:|---:|---:|---|
| S1 | Guide shape: project provider → proxy `19413`; default build agent; global config discovery (this machine: `~/.config/opencode` incl. 347-entry skills dir + 11,823-byte `AGENTS.md` **[observed]**) | Yes (1) | **1** — sole event `error compaction.unavailable "Nothing to compact yet"` at +20.246 s | 0/0 attempted (no tool response ever returned) | Not run (no test file) |
| S2 | S1 + proxy records error bodies/request keys (instrumentation only) | Yes (1) | **1** — same `compaction.unavailable` at +9.41 s | 0 | Not run |
| S3 | S2 + isolated config: `OPENCODE_CONFIG_DIR=<scratch>\oc-config3`, `OPENCODE_DISABLE_CLAUDE_CODE=1`, `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1` | Yes (1) | **1** — `error provider.invalid-request` (context-length body) at +15.353 s | 0 | Not run |
| S4 | S3 + JSON `"agent"`/`"agents"` lean-agent blocks (no markdown file) | Yes (1) | **1** — `provider.invalid-request` at +7.361 s; prompt counts identical to S3 (33,896) ⇒ JSON agent block had no measured effect | 0 | Not run |
| S5 | S3 + markdown lean agent `.opencode/agent/verify.md` (short system prompt; write/edit/read/bash/glob/grep/list allowed, webfetch/websearch/task/todo/skill/lsp denied) run via `--agent verify`; metered via proxy | Yes (1) | **0** | **3/3 completed** (`write`, `write`, `shell`) | **exit 0, stdout `TESTS_PASS`** |
| S6 | S5 config but provider `baseURL=http://127.0.0.1:19412/v1` (proxy removed from path; direct through pre-existing tunnel) | Yes (1) | **0** | **3/3 completed** (`write`, `write`, `shell`) | **exit 0, stdout `TESTS_PASS`** |
| **Total** | **6 attempts** | **6 launched** | **2 exit 0 (S5,S6), 4 exit 1 (S1–S4)** | **6 executed (3+3), 0 in failed attempts** | **2/2 run where files existed, both pass** |

Removals (failed attempts): context-length HTTP 400 on the first tool-bearing request = 4 (S1–S4; measurable: yes for S2–S4 error bodies, S1 body not recorded — cause for S1 labelled **[inferred]** from identical config/prompt/shape); wrong-object = 0; duplicate/overlap = 0 (S4 kept and counted as its own attempt despite near-duplicating S3); unclassifiable = 0 outcomes (all 6 exit codes recorded).

---

## 3. Metered requests S1–S5 (source: `proxy.jsonl` rows; smoke excluded below)

**Table B — Every chat request through the proxy, S1–S5** (denominator = 14 chat requests: S1 2 + S2 2 + S3 3 + S4 3 + S5 4). *Columns:* `Launched?` = decision (proxy forwarded it); `HTTP` = correctness tier 1; `Correctness (tier 2)` = finish/tool/parse outcome, separate. All 14 requests: `POST /v1/chat/completions`, `model=qwen3-coder`, `stream=true` **[observed, proxy request meta]**.

| Attempt·seq | Launched? | HTTP | Elapsed / first byte [s] | Correctness tier 2 (separate) | Source rows |
|---|---:|---:|---|---|---|
| S1·2 (main, 14 tools, 3 msgs) | Yes | **400** | 2.018 / 2.018 | No response body recorded (proxy v1) — cause **[not recorded]** for this row | `attempt1/proxy.jsonl` seq2 |
| S1·3 (aux text-only, 0 tools) | Yes | 200 | 14.465 / 11.359 | `finish=stop`; prompt 31,504 tok; 216 SSE payloads, `[DONE]` ✓; content 987 chars (snippet not recorded in v1) | seq3 |
| S2·2 (main, 14 tools) | Yes | **400** | 0.732 / 0.732 | Error body: *"maximum context length is 32768 … your request has **40302 input tokens**"* | `attempt2` seq2 |
| S2·3 (aux text-only) | Yes | 200 | 4.792 / 0.775 | `finish=stop`; prompt 31,504; 275 SSE; returned content is a session-summary template (`## Objective…`) | seq3 |
| S3·2 (main, 14 tools) | Yes | **400** | 0.621 / 0.621 | Error body: **33,896 input tokens** > 32,768 | `attempt3` seq2 |
| S3·3 (aux text-only) | Yes | 200 | 10.995 / 7.871 | `finish=stop`; prompt 26,641; 220 SSE; summary-template content | seq3 |
| S3·4 (main retry, 14 tools, 2 msgs) | Yes | **400** | 0.658 / 0.658 | Error body: **33,425 input tokens** | seq4 |
| S4·2 (main, 14 tools) | Yes | **400** | 0.472 / 0.472 | Error body: **33,896 input tokens** (identical count to S3·2) | `attempt4` seq2 |
| S4·3 (aux text-only) | Yes | 200 | 3.541 / 0.614 | `finish=stop`; prompt 26,641; 218 SSE; summary-template content | seq3 |
| S4·4 (main retry, 14 tools) | Yes | **400** | 0.586 / 0.585 | Error body: **33,423 input tokens** | seq4 |
| S5·2 (main, 10 tools offered, 2 msgs) | Yes | 200 | 2.993 / 1.895 | **`finish=tool_calls`**; tool `write(calc.py)`; arguments `json.loads` ✓; prompt 8,752 / completion 89 tok; 31 SSE payloads, `[DONE]` ✓, max wire gap 0.300 s | `attempt5` seq2 |
| S5·3 (main, 10 tools, 4 msgs) | Yes | 200 | 1.723 / 0.647 | **`finish=tool_calls`**; tool `write(test_calc.py)`; `json.loads` ✓; prompt 8,861 / 100; 27 SSE, max gap 0.521 s | seq3 |
| S5·4 (main, 10 tools, 6 msgs) | Yes | 200 | 1.049 / 0.643 | **`finish=tool_calls`**; tool `shell("python test_calc.py")`; `json.loads` ✓; prompt 8,982 / 37; 19 SSE, max gap 0.205 s | seq4 |
| S5·5 (main, 10 tools, 8 msgs) | Yes | 200 | 0.705 / 0.552 | `finish=stop` (no tool call — final answer); content `…no fixes were needed.\n\nTESTS_PASS\n`; prompt 9,036 / 20; 21 SSE | seq5 |
| **Total** | **14 launched** | **8/14 HTTP 200** | — | **Populated `tool_calls`: 3 (all S5, all `finish=tool_calls`, 3/3 arguments parse); text-only `stop`: 5/5 HTTP-200 responses without tool calls; SSE `[DONE]` 8/8 on HTTP 200; SSE JSON parse errors 0/8** | — |

Smoke (excluded from the 14): 1× `GET /health` per attempt S1–S5 = **5/5 HTTP 200** through the proxy (seq1 each attempt). S6 chat requests bypassed the proxy: count **[not recorded]**; OpenCode events show the same 3-step structure (3 `tool_use completed`, 3 `step_finish reason=tool-calls`, final text `TESTS_PASS`, exit 0, 8.19 s wall).

**Streaming UX reading (S5 rows only):** first-byte latencies 1.895 / 0.647 / 0.643 / 0.552 s (prefill-dominated first step, then warm); wire chunk gaps never exceeded 0.521 s; OpenCode `--format json` events (harness-received timestamps, pipe-buffering caveat applies) show text/tool/step events at +6.7 s, +8.5 s, +10.4 s, final text +11.1 s with no recorded stall. Auxiliary text-only requests in S1–S4 show the tail risk of this endpoint under a bloated prompt: first bytes up to 11.359 s (S1·3, 31,504-token prompt) — recorded, not smoothed.

---

## 4. `finish_reason` reconciliation with `05` (decision vs correctness kept separate)

**Table C — Same server, two driven shapes.** *Denominator:* `05` raw probes (input doc) vs this stage's metered OpenCode responses with populated `tool_calls`.

| Shape | Responses with populated `tool_calls` | `finish_reason` returned | Client outcome | Source |
|---|---:|---|---|---|
| `05` raw API, non-streaming, forced `get_weather` (after parser restart) | 1 | `stop` | No live client driven — tolerance **[not recorded]** in `05` | `05` Table C-b **[doc]** |
| This stage, OpenCode streaming (`stream=true`, tool parser active), S5 | 3 | **`tool_calls` (3/3)** | Executed 3/3, loop continued, final answer reached | Table B S5·2–4 **[observed]** |

**Verdict:** the `stop`-with-`tool_calls` anomaly from `05` did not occur in real OpenCode traffic (0/3). OpenCode therefore did not need to tolerate it in the driven successful configuration; it received the contract-correct `tool_calls` finish and executed every call. Whether the difference is caused by streaming vs non-streaming handling in vLLM is **[not recorded]** — no non-streaming OpenCode request was driven (OpenCode sent `stream=true` on 14/14 metered requests), and `05`'s pre-restart run also returned `stop`. **Argument-parse failures in real client traffic: 0/3** (S5 metered) + 3/3 executed unmetered (S6). No claim is made about `finish_reason=stop` tolerance by any client, because that state was never presented to a client in this stage.

Turnover note: S5 offered-tool count was 10 (proxy request meta) although the markdown agent allows 7 tool names — the identities of all 10 offered tools are **[not recorded]** (proxy stored the count, not the definitions). The 33,896→8,752 first-step prompt drop (S4→S5) bundles two changes (markdown agent file + plural `"agents"` JSON), so attribution between them is **[not recorded]**; S4 proves the JSON-only form alone had no measured effect.

---

## 5. Transcript (S5, metered — condensed verbatim from `opencode-events.jsonl`, harness timestamps)

```
+5.823s step_start
+6.718s text  "I'll complete these steps systematically.\n\nFirst, I'll create the `calc.py` file…"
+6.759s tool_use write completed  input={path: calc.py, content: "def add(a, b):…return a + b\n\ndef mul(a, b):…return a * b"}  output="Created file successfully: calc.py"
+6.759s step_finish reason=tool-calls tokens={input:8752, output:89}
+7.415s step_start
+8.495s text  "Next, I'll create the `test_calc.py` file…"
+8.538s tool_use write completed input={path: test_calc.py, content: "…assert add(2, 3) == 5…assert mul(3, 4) == 12…assert add(-1, 1) == 0…print(\"TESTS_PASS\")"} output="Created file successfully: test_calc.py"
+8.538s step_finish reason=tool-calls tokens={input:8861, output:100}
+9.187s step_start
+9.601s text  "Now I'll run the test to see if it passes:"
+10.395s tool_use shell completed input={command: "python test_calc.py"} output="TESTS_PASS\r\n"
+10.395s step_finish reason=tool-calls tokens={input:8982, output:37}
+10.954s step_start
+11.116s text  "The tests passed on the first attempt, so no fixes were needed.\n\nTESTS_PASS\n"
(session exit 0 at 11.427 s harness wall; session ses_d3ee57785ffedUFu70V15hcZlV in this run's event stream)
```

Agent-created files (verbatim, also independently executed by the harness — exit 0, `TESTS_PASS`):

```python
# calc.py
def add(a, b):
    """Add two numbers."""
    return a + b

def mul(a, b):
    """Multiply two numbers."""
    return a * b
```
```python
# test_calc.py
from calc import add, mul

assert add(2, 3) == 5
assert mul(3, 4) == 12
assert add(-1, 1) == 0

print("TESTS_PASS")
```

S6 (direct, no proxy) transcript shape: same 3 completed tools (`write` +4.740 s, `write` +6.208 s, `shell` +7.315 s → `TESTS_PASS`), final text `…Let me finalize with the required line:\n\nTESTS_PASS` at +7.899 s, exit 0 (8.19 s wall), independent re-run exit 0 `TESTS_PASS`.

---

## 6. Working configuration (S5/S6) — client-side only, no server change

Provider (direct form as proved in S6; S5 used `http://127.0.0.1:19413/v1` for the proxy hop):

```json
"megabeast-vllm": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Qwen3-Coder (megabeast vLLM)",
  "options": { "baseURL": "http://127.0.0.1:19412/v1", "apiKey": "not-needed", "timeout": 600000 },
  "models": { "qwen3-coder": { "name": "Qwen3-Coder-30B-A3B-Instruct-AWQ",
                               "limit": { "context": 32768, "output": 8192 } } }
}
```

Lean agent `.opencode/agent/verify.md` (frontmatter abbreviated to the measured parts): `mode: primary`, `model: megabeast-vllm/qwen3-coder`, tools `write/edit/read/bash/glob/grep/list: true`, permissions allow those six and deny `webfetch/websearch/task/todowrite/todoread/skill/lsp`; body = the one-paragraph short system prompt in §5's config history (verbatim in temp `work/.opencode/agent/verify.md`). Environment for S3–S6: `OPENCODE_CONFIG_DIR=<scratch>\oc-config3`, `OPENCODE_DISABLE_CLAUDE_CODE=1`, `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1`; run as `opencode run --standalone --auto --format json --agent verify -m megabeast-vllm/qwen3-coder "<prompt>"`.

Boundaries of this configuration claim: proved for OpenCode **v2.1.4** **[observed]**, this machine's global-config state, a 4-request session peaking at 9,036 prompt tokens. The `USAGE.md §9` snippet (default agent, global discovery) is **[not verified]** as usable here — S1/S2 measured it failing at the first request on this machine. Why the default prompt is 33–40k tokens (skills list / global `AGENTS.md` / tool-schema share) is **[not recorded]** per-component; only the totals 40,302 → 33,896 (config isolation) → 8,752 (lean agent) are measured.

---

## 7. SSH / HTTP accounting and Ollama bound

**Table D — Transport this stage.** *Rule:* CLAUDE.md one-SSH-per-operation budget; this stage opened **zero** SSH connections (all requests rode the pre-existing tunnel below).

| Item | Count / state | Source |
|---|---|---|
| SSH connections opened by this stage | **0** (0 operations needed one) | Harness design: no `ssh` invocation; proxy→`19412` only |
| Pre-existing tunnel used | `ssh` pid 20384, started 2026-12-29T08:56:15Z **[observed]**, listening on local `19412` at stage start, mid-checks, and end (09:22:56Z) | `Get-NetTCPConnection` + `Get-Process` |
| Local `19434` (Ollama leg) | **FREE at every check** (09:17Z, 09:22Z) — not forwarded by pid 20384 | Port checks |
| Local `19413` (proxy) after harness exit | FREE (proxy terminated by harness) | Port check 09:22:03Z |
| vLLM health via tunnel | HTTP 200 at 09:17Z (pre), 09:22:03Z, 09:22:56Z (post) | `GET 127.0.0.1:19412/health` |
| Chat requests via proxy (S1–S5) | 14 launched / 8 HTTP 200 (Table B) | `proxy.jsonl` |
| GPU state (`:9014/status`, HTTP, 0 SSH) | 09:17:11Z GPU0 302 / GPU3 19,067 / GPU5 312 MiB; 09:22:56Z GPU0 302 / GPU3 19,257 / GPU5 312 MiB. GPU1 changed 19,419 → 736 MiB between those checks — **external to this stage** (no SSH launched here; not attributed) | `:9014/status` JSON |
| Ollama requests sent / loads attempted | **0 / 0** | Proxy logs (no `:19434` traffic possible) + harness record |

Ollama bound, stated plainly: the assignment permits an Ollama load spot-check "only with owner go-ahead"; no such go-ahead appears in the assignment inputs/owner answer provided to this worker, and loading would change GPU state. Combined with `19434` not being forwarded by the reused tunnel (opening a second simultaneous tunnel was declined under the serialize-SSH rule), **Ollama load/serve remains [not recorded]**, exactly as left by `05`. The tunnel command in `USAGE.md §9.1` (dual-forward, one connection) was **not** the tunnel used here — this stage reused a pre-existing single-forward tunnel for the vLLM leg only.

---

## 8. Stage accounting

**Inputs:** 6 session attempts launched (S1–S6, same prompt); 14 metered chat requests + 5 smoke health GETs (proxy) + 1 unmetered direct session; 1 pre-existing tunnel (pid 20384); 1 running vLLM service (untouched, §7); local docs `03`/`05`/`USAGE §9`. **Outputs:** 2 completed tool-loop sessions (S5 metered, S6 direct; each 3/3 tool calls executed, final `TESTS_PASS`), 2 agent-created files per successful session in scratch (independently re-run pass 2/2), this doc, temp artifacts (`proxy.jsonl`, `opencode-events.jsonl`, `summary.json`, `analyze.py`, `analysis.txt` per attempt under `%TEMP%\opencode\verify-live\`). **Removed:** 4 failed attempts (S1–S4), all context-length 400s on first tool-bearing request — measurable yes (S2–S4 bodies; S1 inferred); no other removals. **SSH:** 0 connections opened. **Remote writes:** none. **Server changes:** none (no restart, no flag change). **Repo writes:** this file only (session workdir was outside the repo).

**Not recorded / owed:** client tolerance of `finish_reason=stop` with populated `tool_calls` (never presented to a client here — real streaming traffic returned `tool_calls` 3/3); default-agent usability at 32,768 on a machine without this global skills/AGENTS baggage; per-component token shares of the default prompt; offered-tool identities beyond the count of 10 (S5) / 14 (S1–S4); Ollama load/serve per id; sustained multi-turn sessions approaching the context ceiling (peak prompt in the successful loop 9,036 tokens — compaction behaviour beyond that is **[not recorded]**); quality beyond this toy task.

*Repository-rules note for the owner:* CLAUDE.md reporting rules applied (source + rule per number, titled tables with denominators and total rows, decision vs correctness separated, `[not recorded]` stated instead of reconstructed). Per the squad brief, the owner arranges the one review — no reviewer was launched by this worker. Suggested guide follow-up (owner/stage decision, not done here): `USAGE.md §9` should carry the lean-agent + config-isolation requirement for 32k-context use on machines with large global prompts, since the snippet as written measured 0/2 at the first request here.

# 07 — Strata live-session proof, isolated config (stage 7, `strata-live-isolated`): megabeast (192.168.55.23)

**Stage:** 7 (`strata-live-isolated`). **Date:** 2026-12-29 (server clock AEDT `+11:00`; `:9014` clock UTC).
**Inputs:** `04-strata-eval.md` §8 (exact flags), `05-strata-trial-proof.md` §§5.2–5.3 + §7 (reasoning `none` variant; relaunch/stop commands), `06-strata-live-session-proof.md` §C (pre-tool `compaction.failed` under global config; retest needs isolated config), `06-opencode-live-session.md` §6 (proved lean-agent + config-isolation recipe, first prompt 8,752 tokens).
**What ran:** Strata (`0.2.44`/engine `0.1.94`, cached) relaunched with the §8 flags on the re-measured freest spare GPU; **one** SSH tunnel (Strata forward only) carried (a) a coding smoke + streaming test under `reasoning_effort=none` and (b) a real `opencode run` — resolved `opencode.CMD`, `--standalone --auto --format json --agent strata --model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none` — in a fresh temp workdir under an **isolated config** (empty `OPENCODE_CONFIG_DIR`, empty `XDG_CONFIG_HOME`, project-only provider config with `compaction.auto:false`, lean markdown agent); then rolled back. GPUs 0/5 never used; `--access local` only; no writes to the incumbent service; no incumbent forward this stage.
**Evidence tags:** **[observed]** = captured in a recorded artifact this stage; **[doc]** = read from a repo doc; **[inferred]** = arithmetic/labelled hypothesis from tagged inputs, not a measurement; **[not recorded]** = not returned by a recorded command — never silently reconstructed. Every number names its source artifact. *Decision* (launched/rolled back) and *correctness* (answered/tool-loop ran) are separate columns, never merged.
**Local artifacts (ephemeral):** `strata_iso_preflight.log`, `strata_iso_preflight2.log`, `strata_iso_debugconfig.json`, `strata_iso_op1.log`, `strata_iso_tunnel.log`, `strata_iso_rollback.log` and runner scripts `strata_iso_*.py` under `C:\Users\Hasan\AppData\Local\Temp\opencode\strata_iso\` [observed]. This doc is the durable record.

---

## Answer first

**The live OpenCode multi-step tool loop on Strata completed under the isolated config: exit 0, write + shell tools executed 2/2, final answer reached, independent re-run passed; rollback verified.** Session `ses_d3edc0f26ffeNvRSlVv8YblOUI`, wall 22.402 s (`strata_iso_tunnel.log` §E): step 1 returned `tokens={input:3902, output:558, reasoning:0}` with `write` completed; step 2 `shell("python intervals.py")` completed exit 0 with output `All asserts passed!`; final text quoted the output and confirmed the asserts. The harness then re-ran the agent's `intervals.py` independently: exit 0, `All asserts passed!` — correctness tiers kept separate throughout.

With `reasoning_effort=none`, the HTTP coding smoke returned **320 completion tokens, 0 reasoning tokens, 1,135 visible chars in 4.318 s = 74.113 visible tok/s** (rule: visible = completion − reasoning; tok/s = tokens / wall-clock seconds from the measuring script's unrounded elapsed, `strata_iso_tunnel.log` §B). HTTP streaming under `none`: 21 content chunks, first content chunk at 0.856 s, `[DONE]` (§C).

This closes the `06` §C gap under the owner-approved isolation recipe (details and honest bounds in §3): first-step input **3,902 tokens** here versus **40,302** (default agent + this machine's global config, 2/2 HTTP 400 in `06`) and **33,896** (config-dir isolation alone, still HTTP 400 in `06`); zero compaction lines and zero MCP lines in this session's window of the local OpenCode log (71 lines, `2026-12-29T09:31:*Z`–`09:32:0*Z` [observed]). *Decision:* trial relaunched and rolled back as approved; Strata is **not** adopted by this stage. *Correctness:* Strata loading, HTTP answering/streaming, visible-content coding answers, **and** a multi-step live OpenCode tool loop are now proved at this scope; concurrency, longer multi-turn behaviour, and answer quality beyond this toy task remain **[not recorded]**.

---

## 1. Operation 0 — baseline `:9014` snapshot (0 SSH)

`GET http://192.168.55.23:9014/status` at `2026-12-29T09:26:31Z` → HTTP 200 [observed]. Used MiB (total 20,475 each): GPU0 302, GPU1 **736**, GPU2 4,280, GPU3 19,257, GPU4 4,866, GPU5 312. Free (rule: total − used [inferred] from the same payload) among spares 1/2/4: **GPU1 19,739** > GPU2 16,195 > GPU4 15,609 → **freest spare = GPU 1** (never 0/3/5). Strata was stopped at handoff (GPU1 at its idle 736 MiB). Context, stated once: temp artifacts of an earlier same-day attempt (`strata_live2_op1.log`, launch 09:13:45Z) predate stage 6's rollback (09:17:29Z, `06` §5); the exact actor sequence across those two workers is **[not recorded]** and is not needed here — this stage's Op0 measured the stopped state directly.

## 2. Local preflight — isolation built and measured before any SSH (0 SSH)

Workdir (fresh, outside the repo): `…\Temp\opencode\strata_iso\work\` containing only `opencode.json` + `.opencode/agent/strata.md` [observed, tunnel §E listing]. Config: the `05` Op5 provider shape verbatim (provider `strata`, baseURL `http://127.0.0.1:18080/v1`, `apiKey: "strata-local"`, limits context 32768 / input 28672 / output 4096, variants `low`/`none`/`budget`) with **one recorded change**: `compaction: {"auto": false}` (owner trial suggestion; Op5 shape carries `auto:true` + buffer) [observed, `strata_iso_preflight.log`]. Lean agent `strata.md`: `mode: primary`, model `strata/qwen3.6-35b-a3b-ud-q4_k_xl`, tools `write/edit/read/bash/glob/grep/list: true`, permissions allow edit/bash and deny `webfetch/websearch/task/todowrite/todoread/skill/lsp`, one-paragraph body — the `06` §6 measured shape [observed file; §6 doc].

Isolation measurements [observed, `strata_iso_preflight.log` + `strata_iso_preflight2.log` + `strata_iso_debugconfig.json`]:
- `shutil.which("opencode")` → `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD`; client `opencode v2.1.4` (Strata vendor-tested `2.2.3` per `05` §4 — skew recorded, effect here: none observed, session completed).
- `debug paths` with the trial env: `config = …\strata_iso\oc-config` (the empty isolated dir) ✓; `opencode run --help` exit 0 confirms `--standalone`, `--agent`, `--auto`, `--format`, `--model` all present.
- `debug config` (exit 0, 9 source documents): my work config resolves to `model={providerID:strata, model:qwen3.6-35b-a3b-ud-q4_k_xl}`, `compaction={auto:false}` ✓. **Bound, stated plainly:** the global documents (`~/.config/opencode/opencode.json{.jsonc}`, each carrying `mcp.servers`) still appear in the *source list* — `OPENCODE_CONFIG_DIR` redirection alone does not unregister them (an explicit `OPENCODE_CONFIG=<work file>` variant produced byte-identical debug output, 28,613 chars, same counts — measured, rejected as ineffective). The isolation that *measured* is therefore: config-dir redirect + `OPENCODE_DISABLE_CLAUDE_CODE=1` + `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1` + lean-agent tool restriction + `compaction.auto:false`. Its effect is proved by the session itself (§4: 3,902-token first step; 0 compaction / 0 MCP lines in the session window), not by the debug source list.
- Rejected variant, recorded: a fake `USERPROFILE`/`HOME` redirects `debug paths` correctly but `debug config` then exits 1 — `Managed service port 28894 on 127.0.0.1 is already in use by another process` (verbatim, `strata_iso_preflight2.log`) — not used.
- Local port 18080 free before the tunnel [observed]. Local preflight total: 8 `opencode` invocations (2× `--version`/help-class + debug paths/config variants), 0 SSH, 0 model requests.

## 3. Operation 1 — launch (1 SSH, first attempt)

Single batched SSH, LF-only script bytes via stdin (`bash -s`, `BatchMode=yes`, `ConnectionAttempts=1`), exit 0 [observed, `strata_iso_op1.log`]. Server time `2026-12-29T09:28:15Z`: `nvidia-smi` free field GPU1 **19,285** MiB > GPU2 15,741 > GPU4 15,155 (same ranking as the `:9014` rule; the two free measures differ by 454 MiB on GPU1 — both recorded, selection rule was `:9014` total−used); incumbent `127.0.0.1:9412` LISTEN pid **1024059** present before launch. Launch verbatim flags: `--family qwen36 --model UD-Q4_K_XL --context 32k --parallel 2 --vision off --gpu 1 --access local --port 18080 --yes --no-tui` → `Loading the model… 15 s … 60 s`, `The model is loaded and answering. Ready: http://127.0.0.1:18080`, `launch_exit=0`; `--status` → `ud-q4_k_xl-32k: ready at http://127.0.0.1:18080`, `status_exit=0`. Local wall 09:28:12Z→09:30:54Z (162 s incl. SSH setup) [observed].

After-launch `:9014` at `2026-12-29T09:31:02Z` (0 SSH) [observed]: GPU0 302, GPU1 **19,419** (+18,683 vs Op0 [inferred subtraction]), GPU2 4,280, GPU3 19,257, GPU4 4,866, GPU5 312 — only GPU1 rose; placement gate holds.

## 4. Operation 2 — single tunnel: smokes, streaming, live session (1 SSH tunnel)

One tunnel for the whole operation: `-N -L 18080:127.0.0.1:18080` only (`BatchMode=yes`, `ConnectionAttempts=1`, `ExitOnForwardFailure=yes`), opened `2026-12-29T09:31:14Z`, terminated cleanly; local 18080 free before and after [observed, `strata_iso_tunnel.log`]. Readiness: first `GET /v1/models` (attempt 1, 0.3 s) → HTTP 200, `qwen3.6-35b-a3b-ud-q4_k_xl`, `status.value=loaded`.

**Table A — Items through the tunnel** (denominator = 4 items: 1 models GET + 1 coding-smoke POST + 1 streaming POST + 1 live `opencode run` session). *Measurement rule (`03` §5):* tok/s = tokens / wall-clock seconds (local monotonic timer; rates from unrounded elapsed — recomputing from the 3-decimal display differs by ≤0.01 tok/s); *visible tokens* = `completion_tokens − completion_tokens_details.reasoning_tokens` where present, else **[not recorded]**. Smoke prompt (identical to `06` rows B/D): "Write a Python function merge_intervals(intervals)… docstring, type hints, three examples in comments", `max_tokens 320`, temperature 0.

| # | Item | HTTP | Elapsed | prompt / completion / reasoning tokens | Visible-content rate | Result |
|---|---|---|---|---|---|---|
| A | `GET /v1/models` (readiness, attempt 1) | 200 | 0.3 s to first response | — | — | `status.value=loaded`, `max_model_len 32768` |
| B | Strata coding smoke, `reasoning_effort: none` | 200 | 4.318 s | 40 / **320** / **0** | **74.113 tok/s** (320 visible; reasoning 0) | Content 1,135 chars: typed `merge_intervals` with docstring + 3 doctest examples; ends mid-comment (`# Merge'`) at the 320 cap — visible answer, truncated by cap (same shape as `06` row B) |
| C | Strata streaming, `reasoning_effort: none`, count 1–15, `max_tokens 256` | 200 `text/event-stream` | 1.261 s | 30 / 36 / 0 | first chunk 0.655 s; **first content chunk 0.856 s** | 24 data chunks (21 content, 0 reasoning), `[DONE]`, content `1…15` complete |
| E | Live `opencode run` isolated (§5) | — (client exit 0) | 22.402 s harness wall | step tokens in §5 (reasoning 0/0) | — | **2/2 tool calls completed**, final answer reached, independent re-run exit 0 |
| **Total** | **4 items** | **3/3 HTTP 200** (A–C) | — | — | visible rate from row B only | **Live session: correctness Yes** (§5) |

### 4.1 Streaming — recorded at two levels
HTTP level: `text/event-stream`, 24 data chunks, first content at 0.856 s, clean `[DONE]` [observed, row C]. In-session level: `--format json` events arrived incrementally at harness offsets `10.589, 18.305, 19.156, 20.323, 20.836, 22.037` s — gaps 7.716 s (startup + first generation), then ≤1.201 s [observed, §E offsets]. Bound: run-mode delivers completed `text` parts (the single final text part spans 1.655 s server-side); token-by-token TUI rendering was not used and is **[not recorded]**. Provider `finish_reason` values are **[not recorded]** in run-mode events (client exposes `step_finish reason=tool-calls` instead, recorded in §5).

## 5. Live session — transcript (structure verbatim, harness offsets)

Command [observed, tunnel §E; also local log line `cli starting … args="run --standalone --auto --format json --agent strata --model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none …"` at `2026-12-29T09:31:24.491Z`]: resolved `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD`, cwd = the §2 workdir, env = §2 isolation env (config dir + XDG empty dirs under `…\strata_iso\`), stdin = DEVNULL. Task prompt (verbatim, identical to the `06` §E task): *"Create a file intervals.py in the current directory containing a merge_intervals(intervals) function with a docstring and type hints, plus three assert-based self-tests at the bottom that run when the file is executed. Then run the file with python and report in your final message whether all asserts passed, quoting the command output. Do not ask questions."*

Transcript (8 events; condensed verbatim from `strata_iso_tunnel.log` §E):

```
+10.589s step_start
+18.305s tool_use write completed  input={content: "def merge_intervals(intervals: List[Tuple[int,int]])…3 asserts…print(…)"}  output="Created file successfully: intervals.py"
+18.305s step_finish reason=tool-calls tokens={input:3902, output:558, reasoning:0, cache.read:0}
+19.156s step_start
+20.323s tool_use shell completed input={command: "python intervals.py"} output="All asserts passed!\r\n" (provider exit 0)
+20.324s step_finish reason=tool-calls tokens={input:23, output:59, reasoning:0, cache.read:4460}
+20.836s step_start
+22.037s text "All asserts passed! The command output was:\n\n```\nAll asserts passed!\n```\n\nThe intervals.py file contains: … Three assert-based self-tests … All three tests passed successfully when run with python intervals.py"
(session exit 0 at 22.402 s harness wall; session ses_d3edc0f26ffeNvRSlVv8YblOUI)
```

Event-type counts `{step_start:3, tool_use:2, step_finish:2, text:1}`; tool calls **2 launched / 2 completed / 0 failed**; final `text` part present (above). Agent-created `intervals.py`: 1,653 bytes, sha256 `3c22a895ef4df6daa3167e97b075ac25b355045d48d9f5b502c541ea16ca98e4`, strict UTF-8 decodes clean [observed, local check 0 SSH]; harness independent re-run after the session: **exit 0**, output `All asserts passed!` [observed, §E verify]. File content (head): typed `merge_intervals(intervals: List[Tuple[int, int]])` with docstring (3 doctest examples), sort+merge body, `__main__` block with 3 asserts (overlap / adjacent / contained) then `print("All asserts passed!")` — full text in `strata_iso_tunnel.log` §E.

*Why `06` failed and this did not (measured here, labelled):* first-step input 3,902 tokens [observed step tokens] vs the 28,672 input limit — headroom 24,770 tokens [inferred subtraction]. The session-window search of `~/.local/share/opencode/log/opencode.log` (71 lines, 09:31:24Z–09:32:0xZ) shows the isolated dirs being watched (`oc-config`, `work\.opencode`) and contains **0 compaction lines and 0 MCP lines** [observed] — contrast `06` §C (global config merged, MCP servers connected, `compaction.failed` at t+4.099 s pre-tool). Attribution among the bundle's parts (config-dir redirect vs lean agent vs `auto:false`) is **[not recorded]** per-component; only the bundle and its 3,902-token outcome are measured. No claim is made that the same bundle is *necessary* in every part — only that this exact bundle, on this machine (opencode v2.1.4), completed the loop.

## 6. Rollback (1 SSH) and final state

`strata launch --stop` → `Stopped ud-q4_k_xl-32k.` exit 0; `--status` → `Nothing from 'strata launch' is running.` exit 0; same-connection reads: incumbent `127.0.0.1:9412` LISTEN pid **1024059**, health HTTP **200**, tmux `qwen3-coder` created `Tue Dec 29 20:09:26 2026` AEDT (pre-existing — **not** restarted by this stage) [observed, `strata_iso_rollback.log`]. Final `:9014` at `2026-12-29T09:32:15Z` (0 SSH) [observed]:

| GPU | Op0 baseline (09:26:31Z) | After launch (09:31:02Z) | Final (09:32:15Z) | Note |
|---|---:|---:|---:|---|
| 0 (miraz) | 302 | 302 | 302 | unchanged throughout |
| 1 (spare ours) | 736 | **19,419** | **736** | Strata window; freed by rollback ✓ |
| 2 (ours) | 4,280 | 4,280 | 4,280 | unchanged |
| 3 (incumbent) | 19,257 | 19,257 | 19,257 | untouched by this stage (serving, health 200) |
| 4 (ours) | 4,866 | 4,866 | 4,866 | unchanged |
| 5 (miraz) | 312 | 312 | 312 | unchanged throughout |
| **Total** | **6 GPUs** | **6 GPUs** | **6 GPUs** | only GPU1's rise is attributable to this stage |

**Stop/start (owner-visible):** Strata is currently **stopped**; nothing to stop. Relaunch/stop commands are unchanged from `05` §7 (re-measure GPUs 1/2/4 first; `--gpu` is the 0-based nvidia-smi index). For a live isolated session, reuse §2+§4 verbatim: §8 launch flags, single `-L 18080` tunnel, variant `none`, isolated env + lean agent + `compaction.auto:false`.

## 7. Stage accounting (decision ≠ correctness)

**Table B — Operations** (denominator = 3 SSH operations + 3 `:9014` HTTP snapshots; 1 connection per operation, single attempt each, **0 retries**, 0 SSH polling loops — readiness was 1 local HTTP GET through the held tunnel, loaded on attempt 1):

| # | Operation | Transport | SSH connections | Remote writes | Result |
|---|---|---|---:|---|---|
| 0 | Baseline snapshot | HTTP `:9014` | 0 | none | freest spare GPU1 (§1) |
| P | Local preflight (build workdir, debug config/paths, rejected-variant tests) | local only | 0 | none | §2 (8 local invocations) |
| 1 | Launch + status (+ same-connection GPU/port reads) | 1 SSH | 1 | launch state on GPU1 | ready, exit 0 first attempt (§3) |
| 1b | After-launch snapshot | HTTP `:9014` | 0 | none | only GPU1 rose (§3) |
| 2 | Tunnel: readiness, smoke B, streaming C, live session E | 1 tunnel SSH | 1 | none remote (temp workdir local) | Table A (§4–§5) |
| R | Rollback `--stop` + status + incumbent reads | 1 SSH | 1 | launch state stopped | verified (§6) |
| F | Final snapshot | HTTP `:9014` | 0 | none | GPU1 freed, all else identical (§6) |
| **Total** | **3 SSH operations** | — | **3** | — | **1/op; 0 retries; 0 deviations** |

*Stage totals:* **Input:** 1 approved task brief, 4 input docs (`04` §8, `05` §§5–7, `06`-strata §C, `06`-live §6), 1 candidate service. **Output:** 1 relaunched-then-rolled-back Strata service, 3 HTTP requests through one tunnel (3/3 HTTP 200), 1 completed live session (2/2 tool calls, final answer, independent re-run pass), this doc. **Removed:** 0 failed items of 6 scheduled stage items (launch, 4 tunnel items, rollback) — split: duplicate/overlap **0**, wrong object **0**, unclassifiable **0** (all outcomes recorded). The §2 fake-`USERPROFILE` variant was a local preflight experiment rejected on recorded evidence (exit 1, port conflict) — counted in §2, not as a stage-item removal. *Correctness (separate from launch/rollback decision):* Strata loaded ✓, models ✓, visible-content coding answer under `none` ✓ (320 visible tok, 0 reasoning, cap-truncated), HTTP streaming ✓ (21 content chunks), **live multi-step OpenCode tool loop ✓ (2/2 executed, exit 0)**, in-session incremental events ✓ (bounded in §4.1), incumbent comparison — not run this stage by task scope ([not recorded] here; recorded in `06` row D). *Decision:* Strata remains a trial stack, not adopted by this stage; the live-session evidence item that `06` left outstanding is now recorded under the §2 isolation bundle. Outstanding if adoption is considered: `--parallel 2` concurrency, longer multi-turn sessions toward the input ceiling, and quality beyond this toy task — all **[not recorded]**.

Repository-rules note for the owner: per the squad brief the owner arranges the one review of this stage — no reviewer was launched by this worker. No secret values in this doc (`strata-local` placeholder is from the verbatim Op5 config in `05`).

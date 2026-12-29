# 06 — Strata live-session proof (stage 6, `strata-live-session`): megabeast (192.168.55.23)

**Stage:** 6 (`strata-live-session`). **Date:** 2026-12-29 (server clock AEDT `+11:00`; `:9014` clock UTC).
**Inputs:** `04-strata-eval.md` §5.2/§5.3/§8 (trial shape + follow-up), `03-setup-proof.md` §5 (measurement rule), `05-strata-trial-proof.md` §§5.2–5.3 (reasoning-to-cap caveat; live-session shim defect to fix), squad facts 13–21 (incumbent relaunched at `--gpu-memory-utilization 0.90` by `agentic-proof`).
**What ran:** Strata (`0.2.44`/engine `0.1.94`, cached) relaunched with the `04` §8 flags on the re-measured freest spare GPU, one SSH tunnel carrying (a) a same-prompt coding smoke + streaming test with the `reasoning_effort=none` variant shape, (b) the same-prompt incumbent smoke gated on health 200, and (c) a real `opencode run` (resolved `opencode.CMD`, `--model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none`) multi-step write-and-run task in a temp workdir; then rolled back. GPUs 0/5 never used; `--access local` only; no writes to the incumbent service.
**Evidence tags:** **[observed]** = captured in a recorded command this stage; **[doc]** = read from a repo doc; **[inferred]** = arithmetic/labelled hypothesis from tagged inputs, not a measurement; **[not recorded]** = not returned by a recorded command — never silently reconstructed. Every number names its source artifact. *Decision* (launched/rolled back) and *correctness* (answered/tool-loop ran) are separate columns, never merged.
**Local artifacts (ephemeral):** `strata_live_op0.log`, `strata_live_op1.log`, `strata_live_op1b.log`, `strata_live_preflight.log`, `strata_live_tunnel.log`, `strata_live_rollback.log` under `C:\Users\Hasan\AppData\Local\Temp\opencode\` [observed]. This doc is the durable record.

---

## Answer first

**Both same-prompt coding smokes recorded with visible content; the live OpenCode multi-step session failed pre-tool on a recorded client error; rollback verified.** With `reasoning_effort=none`, Strata's coding smoke returned **320 completion tokens, 0 reasoning tokens, 1,135 visible chars in 4.198 s = 76.234 visible tok/s** (rule: visible tokens = completion − reasoning, `strata_live_tunnel.log` §B) — the `05` §5.2 empty-answer defect does not occur under the `none` variant. The incumbent (health gate HTTP 200 through the same tunnel) answered the same prompt in 3.481 s at 91.630 total tok/s with a complete 1,245-char function (§B, row D). HTTP streaming under `none` delivered 21 content chunks, first content at 0.865 s (§B, row C).

The live session (`opencode run …#none`, write `intervals.py` then run it) produced **exactly one event**: `compaction.failed` at t+4.099 s, exit 1, **0 tool calls, `intervals.py` missing** (§C). Tool-loop transcript and in-session streaming are therefore **[not recorded]** for that attempt, with the verbatim cause recorded. *Decision:* trial relaunched and rolled back as approved; Strata is **not** adopted by this stage. *Correctness:* Strata loading, HTTP answering/streaming, and visible-content coding answers are proved at HTTP level; a multi-step live OpenCode tool loop on Strata remains **[not recorded]**.

---

## 1. Operation 0 — baseline `:9014` snapshot (0 SSH)

`GET http://192.168.55.23:9014/status` at `2026-12-29T09:14:02Z` → HTTP 200 [observed, `strata_live_op0.log`]. Used MiB (total 20,475 each): GPU0 302, GPU1 **736**, GPU2 4,280, GPU3 19,067, GPU4 4,866, GPU5 312. Free (rule: total − used [inferred] from the same payload) among spares 1/2/4: **GPU1 19,739** > GPU2 16,195 > GPU4 15,609 → **freest spare = GPU 1** (never 0/3/5).

**Local preflight (0 SSH)** [observed, `strata_live_preflight.log`]: `shutil.which("opencode")` → `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD` (client `opencode v2.1.4`; Strata vendor-tested `2.2.3` per `05` §4 — skew recorded, effect **[not recorded]**); config extracted from the `05` Op5 JSON carries variants `low`/`none`/`budget` (`none` body = `reasoning_effort: none`); `opencode run --help` confirms `--model provider/model#variant`; `debug config` in the temp workdir (exit 0) lists the workdir `opencode.json` document with provider `strata` present. Local port 18080 free; local **19412 busy** (pre-existing listener pid 20384 [observed, `netstat`] — not this stage's process, left untouched), so the incumbent forward in Op2 uses local **29412**.

## 2. Operation 1 — launch (1 SSH per attempt; two attempts, disclosed)

| Attempt | Transport | Launched? (decision) | Reached ready? (correctness) | Cause / evidence |
|---|---|---|---|---|
| Op1a | 1 SSH, `bash -s` | Yes — command sent | **No** | CRLF in the stdin script corrupted flags (`'--no-tui\r' is not a strata launch option`), `launch_exit=2`, no listener, **0 remote writes** [observed, `strata_live_op1.log`]. Local defect in this worker's runner, corrected before Op1b. |
| Op1b | 1 SSH, LF-only script bytes | Yes | **Yes** | Same §8 flags: `--family qwen36 --model UD-Q4_K_XL --context 32k --parallel 2 --vision off --gpu 1 --access local --port 18080 --yes --no-tui`. Returned `launch_exit=6` with `The model is still loading … nothing was started or restarted` and `--status` → `starting at http://127.0.0.1:18080`; `:9014` at 09:16:09Z showed GPU1 736 → **10,657 MiB** (loading; other GPUs unchanged: 302/4,280/19,067/4,866/312) [observed, `strata_live_op1b.log`, `:9014` snapshot]. Full-load GPU1 MiB this stage: **[not recorded]** (no snapshot between ready and rollback). |

*Accounting note (deviation disclosed):* the brief's "relaunch (1 SSH)" was consumed by two connections (Op1a+Op1b) because of Op1a's CRLF defect. They are numbered as separate operations following the `03` precedent (op2 failed attempt → op3 corrected launch, each 1 connection, Table A); under a strict reading this is a deviation from the brief, recorded here rather than smoothed over. No blind retry loop was run; the correction changed the script encoding, not the command.

## 3. Operation 2 — single tunnel: smokes, streaming, incumbent gate, live session (1 SSH tunnel)

One tunnel for the whole operation: `-N -L 18080:127.0.0.1:18080 -L 29412:127.0.0.1:9412` (`BatchMode=yes`, `ConnectionAttempts=1`, `ExitOnForwardFailure=yes`), opened 09:16:28Z, terminated cleanly; local 18080/29412 free before and after [observed, `strata_live_tunnel.log`]. A local HTTP wait inside the same connection confirmed `/v1/models` HTTP 200, model `qwen3.6-35b-a3b-ud-q4_k_xl`, `status.value=loaded` on the first attempt.

**Table A — Requests through the tunnel** (denominator = 5 HTTP requests + 1 live `opencode run` session = 6 items). *Measurement rule (`03` §5):* tok/s = tokens / wall-clock seconds (local monotonic timer around the HTTP request; rates computed by the measuring script from unrounded elapsed — recomputing from the 3-decimal display differs by ≤0.01 tok/s, rounding only); *visible tokens* = `completion_tokens − completion_tokens_details.reasoning_tokens` where that field is present, else **[not recorded]**. Prompt (rows B/D, identical both stacks): "Write a Python function merge_intervals(intervals)… docstring, type hints, three examples in comments", `max_tokens 320`, temperature 0.

| # | Request | HTTP | Elapsed | prompt / completion / reasoning tokens | Visible-content rate | Result |
|---|---|---|---|---|---|---|
| A | `GET incumbent /health` via 29412 (gate) | **200**, empty body | — | — | — | Gate passed → row D run |
| B | Strata coding smoke, `reasoning_effort: none` | 200 | 4.198 s | 40 / **320** / **0** | **76.234 tok/s** (320 visible; reasoning 0) | Content 1,135 chars: typed `merge_intervals` with docstring + 3 doctest examples; ends mid-body (`# Merge'`) because the 320 cap was hit — visible answer, not empty (contrast `05` §5.2) |
| C | Strata streaming, `reasoning_effort: none`, count 1–15, `max_tokens 256` | 200 `text/event-stream` | 1.223 s | usage: 30 / 36 / 0 | first chunk 0.668 s; **first content chunk 0.865 s** | 24 data chunks (21 content, 0 reasoning), `[DONE]`, content = `1…15` complete |
| D | Incumbent same-prompt smoke (`qwen3-coder`) | 200 | 3.481 s | 36 / 319 / reasoning_tokens field **absent** [observed usage JSON] | total **91.630 tok/s**; visible split **[not recorded]** (no reasoning field returned) | Content 1,245 chars: complete function, closing fence present (finished at 319 < 320 cap) |
| E | Live `opencode run --model strata/…#none --format json --auto` (write + run `intervals.py` task) | — (client exit 1) | 4.130 s | [not recorded] (no model step ran) | — | 1 event only: `compaction.failed` (§C); 0 tool calls |
| **Total** | **6 items** | **4/4 HTTP requests 200** (A–D; ready-wait models GET also 200) | — | — | Strata visible rate from row B only | **Live session: correctness No** (see §C) |

Reading (bounded): on this single same-prompt pair, the incumbent finished under the cap (319 tokens, complete) while Strata hit the cap mid-function (320 visible tokens, content correct-so-far); rates are one request each at temperature 0 through different servers — a smoke comparison, not a benchmark. Coding quality beyond these two outputs: **[not recorded]**.

## 4. §C — Live session: transcript recorded is the failure event; tool loop [not recorded]

Command (verbatim shape) [observed, `strata_live_tunnel.log` §E]: resolved `C:\Users\Hasan\AppData\Roaming\npm\opencode.CMD`, `run --model strata/qwen3.6-35b-a3b-ud-q4_k_xl#none --format json --auto "<write intervals.py with asserts, then run it and report>"`, cwd = fresh temp workdir containing only the Op5-verbatim `opencode.json` (baseURL `http://127.0.0.1:18080/v1`).

Transcript (complete stdout, 1 line) [observed]:

```json
{"type":"error","timestamp":1798535805614,"sessionID":"ses_d3ee99499ffeGOUnfn9xe8a4kd","error":{"type":"compaction.failed","message":"The compaction request cannot be reduced further without losing the latest exchange or checkpoint"}}
```

Exit 1 at t+4.130 s; event-type counts `{error: 1}`; tool parts 0; workdir contained only `opencode.json`; `intervals.py` missing (independent verify: `MISSING`) [observed]. Local OpenCode log (`~/.local/share/opencode/log/opencode.log`, searched 0 SSH) records for this session: `Session.StepFailedError: The compaction request cannot be reduced further…` at `SessionRunner.runStep`, timestamp `2026-12-29T09:16:45.614Z` [observed]. No token counts for the failed step were found in the searched log lines — the underlying token arithmetic is **[not recorded]**.

*Recorded context, labelled:* the session loaded this machine's **global** config (project config merges over `~/.config/opencode`), whose enabled MCP servers connected in the workdir session (log lines: context7, firecrawl 41 tools, chrome-devtools 38, browse 26, playwright 25, filesystem 14, sequential-thinking, mcp-awesome-design [observed]) — far beyond the stock toolset behind the Op5 config's "~7.4K tokens" note [doc, `05` §4]. [Inferred, unmeasured:] that inflated tool/system load plausibly triggered compaction against `limit.input 28672` at the first step; this stage did not measure the prompt token count, so the mechanism is **not** claimed as measured. Version skew (local 2.1.4 vs vendor-tested 2.2.3 [observed]) is likewise recorded with effect **[not recorded]**. The tunnel operation's 1-connection budget was spent, so no second tunnel was opened to retest with an isolated config — that retest needs a new owner-approved operation (§6).

## 5. Rollback (1 SSH) and final state

`strata launch --stop` → `Stopped ud-q4_k_xl-32k.` exit 0; `--status` → `Nothing from 'strata launch' is running.` exit 0; same-connection server-local reads: incumbent `127.0.0.1:9412` LISTEN pid **1024059**, health HTTP 200, tmux `qwen3-coder` created `Tue Dec 29 20:09:26 2026` AEDT (the pre-existing session from `05` §6 / `agentic-proof` — **not** restarted by this stage) [observed, `strata_live_rollback.log`]. Final `:9014` at `2026-12-29T09:17:29Z` (0 SSH) [observed]:

| GPU | Op0 baseline (09:14:02Z) | Mid-loading (09:16:09Z) | Final (09:17:29Z) | Note |
|---|---:|---:|---:|---|
| 0 (miraz) | 302 | 302 | 302 | unchanged throughout |
| 1 (spare ours) | 736 | 10,657 | **736** | Strata load window; freed by rollback ✓ |
| 2 (ours) | 4,280 | 4,280 | 4,280 | unchanged |
| 3 (incumbent) | 19,067 | 19,067 | 19,067 | untouched by this stage (serving, health 200) |
| 4 (ours) | 4,866 | 4,866 | 4,866 | unchanged |
| 5 (miraz) | 312 | 312 | 312 | unchanged throughout |
| **Total** | **6 GPUs** | **6 GPUs** | **6 GPUs** | only GPU1's rise is attributable to this stage |

**Stop/start (owner-visible):** Strata is currently **stopped**; nothing to stop. Relaunch/stop commands are unchanged from `05` §7 (re-measure GPUs 1/2/4 first; `--gpu` is the 0-based nvidia-smi index).

## 6. Stage accounting (decision ≠ correctness)

**Table B — Operations** (denominator = 4 SSH operations + 4 `:9014` HTTP snapshots; 1 connection per operation, single attempt each, 0 blind retries, 0 SSH polling loops — the readiness wait in Op2 was local HTTP through the held tunnel):

| # | Operation | Transport | SSH connections | Remote writes | Result |
|---|---|---|---:|---|---|
| 0 | Baseline snapshot | HTTP `:9014` | 0 | none | freest spare GPU1 (§1) |
| 1a | Launch attempt (CRLF defect) | 1 SSH | 1 | none (flag parse error) | §2 |
| 1b | Corrected launch + status | 1 SSH | 1 | launch state on GPU1 | loading → ready via Op2 models GET (§2) |
| 1c | Mid-loading snapshot | HTTP `:9014` | 0 | none | GPU1 10,657 MiB (§2) |
| 2 | Tunnel: ready-wait, health gate, smokes B–D, live session E | 1 tunnel SSH | 1 | none remote (temp workdir local) | Table A (§3–§4) |
| R | Rollback `--stop` + status + incumbent reads | 1 SSH | 1 | launch state stopped | verified (§5) |
| F | Final snapshot | HTTP `:9014` | 0 | none | GPU1 freed (§5) |
| **Total** | **4 SSH operations** | — | **4** | — | **1/op; launch deviation disclosed in §2** |

*Stage totals:* **Input:** 1 approved task brief, 3 input docs (`03` §5 rule, `04` §8 flags, `05` §§5–6 + Op5 config JSON), 1 candidate service. **Output:** 1 relaunched-then-rolled-back Strata service, 5 HTTP requests through one tunnel (5/5 HTTP 200 incl. ready-wait), 1 live-session attempt, this doc. **Removed:** 2 failed items of 7 scheduled attempts (Op1a launch attempt — wrong script encoding, measurable: yes, `strata_live_op1.log` stderr; live session E — client compaction failure before any tool call, measurable: yes, §C transcript + server log) — split: duplicate/overlap **0**, wrong object **0**, unclassifiable **0** (both measurable from saved artifacts). *Correctness (separate from the launch/rollback decision):* Strata loaded ✓, models ✓, visible-content coding answer under `none` ✓ (320 visible tok, 0 reasoning), HTTP streaming ✓ (21 content chunks), incumbent same-prompt ✓ (health-gated), live multi-step OpenCode tool loop **[not recorded]** (failed pre-step, §C), in-session streaming **[not recorded]**. *Decision:* Strata remains a trial stack, not adopted; the outstanding evidence item is a live-session retest under an isolated OpenCode config (no global MCP merge; new owner-approved tunnel operation) — proposed as the follow-up, not run here.

Repository-rules note for the owner: per the squad brief the owner arranges the one review of this stage — no reviewer was launched by this worker. No secret values in this doc (`strata-local` placeholder is from the verbatim Op5 config in `05`).

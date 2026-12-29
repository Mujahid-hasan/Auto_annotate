# 05 — Strata trial proof (stage 5, `strata-trial`): trial-alongside run on `megabeast` (192.168.55.23)

**Stage:** 5 (`strata-trial`). **Date:** 2026-12-29 (server clock AEDT `+11:00`; `:9014` clock UTC).
**Inputs:** `docs/local-llm/04-strata-eval.md` §8 (exact gated operations 0–6 + rollback), `03-setup-proof.md` (incumbent state + §5 measurement rule), `REMOTE_SERVERS.md` (access/ownership).
**What ran:** Strata Terminal native install as `muja`, `Qwen3.6-35B-A3B UD-Q4_K_XL` (`--family qwen36 --model UD-Q4_K_XL`, `--context 32k --parallel 2 --vision off --access local --port 18080`) pinned to the re-measured freest spare ours GPU, served on loopback, then **rolled back** (`strata launch --stop` verified). GPUs 0/5 never used by Strata; no `--access lan`; no MCP servers enabled; the GPU 3 vLLM service was never stopped or restarted by this stage (see §6 for its independent state changes).
**Evidence tags:** **[observed]** = captured in a recorded command this stage; **[doc]** = read from a repo/upstream doc; **[inferred]** = arithmetic from tagged inputs, rule stated; **[not recorded]** = not returned by a recorded command — never silently reconstructed. Every number names its source artifact. *Decision* (trial kept/rolled back) and *correctness* (loaded/answered/tool-called) are separate columns, never merged.
**Local artifacts (ephemeral):** per-operation runner logs `strata_op1.log … strata_op6.log`, `strata_rollback.log` under `C:\Users\Hasan\AppData\Local\Temp\opencode\` [observed]. This doc is the durable record; verbatim essentials are reproduced inline.

---

## Answer first

**Trial executed end-to-end through Op5; Op6 live OpenCode session [not recorded] for a stated local reason; rollback verified, GPU 1 released.** Strata `0.2.44` (build `0.1.96`) downloaded engine `0.1.94 linux-x86_64-cuda-cuda13` (628 MB) + model (22.9 GB), loaded on **nvidia-smi GPU 1 only** (`:9014` GPU 1: 736 → 19,419 MiB used; no other GPU rose because of the launch), and answered on loopback `127.0.0.1:18080`. `strata connect opencode --check --output json` returned **`"ok": true`, exit 0** (prompt 2.9 s, tool call 2.3 s) [observed, §4]. HTTP streaming over the tunnel measured 258 SSE chunks with first chunk at 0.721 s [observed, §5].

Two bounded gaps, stated plainly:

1. **Live `opencode run` multi-step tool-loop session: [not recorded].** The Op6 attempt failed *before any model request* on a local client defect (python could not resolve the `opencode` `.ps1` shim; fix since identified, §5.3). Op6's single allowed tunnel connection had already been spent on the §5 HTTP measurements, so under the 1-connection-per-operation / 0-retry gate no second tunnel was opened. This is a correctness gap in the proof, not a Strata failure: no request reached the model in that attempt.
2. **Incumbent vLLM was already not serving at trial baseline, then was relaunched by another actor mid-trial** (§6 timeline, all timestamps recorded). This stage issued **zero writes** to it. Same-prompt incumbent-vs-Strata comparison: Strata half recorded (with a reasoning caveat, §5.2); incumbent half **[not recorded]** (API refused at Op2/Op6 checks; later relaunch was not this stage's to test).

*Decision:* the bounded trial was run exactly as pre-registered in `04` §8, then rolled back; Strata is **not** adopted by this stage and the incumbent remains the production coder. *Correctness:* Strata loaded, answered, streamed (HTTP), and passed the OpenCode-shaped `--check` on this host; multi-step live-session behaviour and coding-answer content quality are **[not recorded]** (reasoning-to-cap produced empty visible content in the §5 smokes, §5.2).

---

## 1. Operation 0 — baseline `:9014` snapshot (0 SSH)

`GET http://192.168.55.23:9014/status` at `2026-12-29T08:56:16Z` → HTTP 200 [observed]. Used MiB: GPU0 **302**, GPU1 **736**, GPU2 **4,280**, GPU3 **16,675**, GPU4 **4,866**, GPU5 **312**. GPU 3 memory indicated the incumbent loaded (compare `03`: 19,667 MiB at its proof; the difference is recorded, cause **[not recorded]** — see §6).

## 2. Operation 1 — re-measure, disk/RAM/port, fetch + read installer (1 SSH)

Single batched SSH (`BatchMode=yes`, `ConnectionAttempts=1`), script via stdin, exit 0 [observed, `strata_op1.log`]. Server time `2026-12-29T08:56:32Z`.

| Item | Result [observed] | Source |
|---|---|---|
| Free MiB (nvidia-smi) | GPU1 **19,285** (freest spare ours), GPU2 15,741, GPU4 15,155; GPU3 2,960 (incumbent), GPU0 19,719 / GPU5 19,709 (miraz — never candidates) | op1 `nvidia-smi --query-gpu` |
| GPU occupants | `miraz` python pid 630313 on all GPUs (GPU1 726 MiB, GPU2 4,270, GPU4 4,856, GPU3 322 + on GPU0/5); `VLLM::EngineCore` pid 1010872 = **16,724 MiB on GPU 3's UUID** `GPU-d79e2c9f-…` | op1 `--query-compute-apps` |
| `<FREEST-OURS>` selection | **GPU 1** (19,285 MiB free; rule: max free among ours spares 1/2/4, never 0/3/5) | [inferred] from rows above |
| Disk / RAM | `/` 295G avail (92% used, 3.6T); RAM 184 Gi total, **144 Gi available** | op1 `df -h /`, `free -h` |
| Port 18080 | **Free** (`ss` no `:18080` listener). Note: the same grep matched no `:9412` line either — later explained in §6 (nothing was listening) | op1 `ss -ltnp` |
| Pre-existing Strata | None (`~/.local/bin/strata` absent, not on PATH) | op1 `ls`/`command -v` |

**Installer gate.** `curl -fsSLO …/releases/latest/download/install.sh` **saved, not piped** (exit 0): 13,170 B, 200 lines, sha256 `78dcd25f3263436f9af8b0cd19734859097610f586d0557b7b489f56e74a61dc` [observed]. Read in full against `SECURITY.md` documented behaviour [doc, `04` §3.1]: platform detect (display-only GPU naming); fetch `install-manifest.txt`; download Terminal archive + **SHA-256 check vs manifest**; unpack to `${XDG_DATA_HOME:-~/.local/share}/strata/terminal/<version>` (home folder, no admin); verify signed feed via the just-unpacked `strata update --check --no-engine` (**removes unpacked files and stops on failure**); symlink `current` + `~/.local/bin/strata` (moves a pre-existing non-Strata `strata` aside, never overwrites); temp workdir under `/tmp` cleaned by trap. No `sudo`, no service install, no GPU use, no writes outside home — **matches documented behaviour; gate passed**. (Optional `STRATA_INSTALL_TEST_TRUST` test-feed path exists in the script; not used.)

## 3. Operations 2–3 — install, version, plans (1 SSH each)

**Op2** (exit 0) [observed, `strata_op2.log`]: `sh install.sh` → `Terminal 0.1.96 (92 MB)`, `Checksum ok.`, `Signature ok.`, `Installed.` Version verbatim:

```
strata 0.2.44 (build 0.1.96; python 3.12.15 at /home/muja/.local/share/strata/terminal/0.1.96/python/bin/python3)
```

`--help` for `launch`/`connect` captured same-connection: every §8 flag exists in this build (`--context`, `--vision off|on|gpu|cpu`, `--parallel`, `--gpu LIST`, `--access`, `--port`, `--yes`, `--no-tui`, `--plan`, `--status`, `--stop`, `--output {human,json}`) [observed].

**Op3 plans** (1 SSH, exit 0) [observed, `strata_op3.log`]. Plan 1 (minimal, §8 first command) verbatim essentials: `'UD-Q4_K_XL 128K'`, model 23 GB, context 128K, pictures on (cpu), parallel fit, port 8080, `Nothing was changed.`, exit 0. Plan 2 (trial flags, `--gpu 1`) verbatim:

```
Plan for 'UD-Q4_K_XL 32K':
  model     Qwen3.6-35B-A3B UD-Q4_K_XL, 23 GB
  context   32K    pictures off    parallel 2
  download  About 22.9 GB to download: the model (22.9 GB). 316 GB are free where it goes (/home/muja/.local/share/strata/Strata-data). The engine for your graphics card is downloaded first (from the update source; its size is shown when it starts).
  drafting  MTP
  tuning    skip    access This computer only, port 18080
  cards     Main: GPU 2 (--gpu 1) RTX 4000 Ada Generation. Off: GPU 1 (--gpu 0) …, GPU 3 (--gpu 2) …, GPU 4 (--gpu 3) …, GPU 5 (--gpu 4) …, GPU 6 (--gpu 5) ….
  same as   strata launch --model ud-q4_k_xl --family qwen36 --context 32k --vision off --parallel 2 --tune skip --access local --port 18080 --gpu 1
Nothing was changed.   (exit 0)
```

**GPU-numbering translation (load-bearing):** Strata's *display* numbers are 1-based; the `--gpu` argument is the 0-based `nvidia-smi` index. Proof: the Off/Main lists enumerate all 6 cards exactly once, with Main shown as `GPU 2 (--gpu 1)` and display `GPU 4 (--gpu 3)` — the incumbent's nvidia-smi GPU 3 — Off [observed]. So `--gpu 1` = nvidia-smi GPU 1 = `<FREEST-OURS>`. **Gates:** (a) only `--gpu 1` active, 0/3/5 Off ✓; (b) download ≈22.9 GB model (+ engine, sized at start; actual 628 MB, §4) ≪ 100 GB trial abort threshold ✓ (plan's "316 GB free" vs op1 `df` 295G avail: both recorded verbatim, discrepancy cause **[not recorded]**, both ≫ download); (c) no "does not fit" refusal at 32k/parallel 2, exit 0 ✓.

## 4. Operation 4 — launch + status; Operation 5 — `connect --check` (1 SSH each)

**Op4** (exit 0, ~7m45s wall incl. downloads) [observed, `strata_op4.log`]: engine `0.1.94 linux-x86_64-cuda-cuda13` downloaded (**628 MB**), signature-checked, test-started, switched; model downloaded (22.9 GB, resumable), checked, tokenizer prepared; `Loading the model… The model is loaded and answering. Ready: http://127.0.0.1:18080`. Then `--status` verbatim: `ud-q4_k_xl-32k: ready at http://127.0.0.1:18080` (exit 0). Total download this trial [inferred sum of printed sizes]: 92 MB (Terminal, op2) + 628 MB (engine) + 22.9 GB (model) ≈ **23.6 GB**.

**`:9014` after-check** (0 SSH) at `2026-12-29T09:09:26Z` [observed]: GPU0 302, GPU1 **19,419**, GPU2 4,280, GPU3 **332**, GPU4 4,866, GPU5 312. Versus Op0: only GPU 1 *rose* due to the launch (+18,683 MiB [inferred subtraction]); GPU3 *fell* (16,675 → 332) because the incumbent EngineCore had already exited before launch — full reconciliation in §6. Strata placement gate (memory only on the spare GPU) holds.

**Op5** (1 SSH, exit 0) [observed, `strata_op5.log`]: `strata connect opencode --check --url http://127.0.0.1:18080 --output json` → **`"ok": true`, exit 0**; checks: prompt (`"It answered: 'pong'."`, 2.9 s) and tool call (`It called get_weather with {"city": "Paris"}.`, 2.3 s). JSON verbatim:

```json
{"schema_version": 1, "ok": true, "harness": "opencode", "title": "OpenCode", "speaks": "chat + tools", "status": "tested (opencode 2.2.3)", "env": {}, "limits": ["The setup needs limit.input (strata connect sets it to 28672); without it OpenCode never compacts its conversation.", "Its first start downloads a plug-in from npm (internet needed once; the first run can take over a minute).", "In a script or over ssh, run it as: opencode run \"...\" < /dev/null (it waits for typing otherwise).", "Its system prompt and tools take about 7.4K tokens of the window."], "run": "opencode run \"your task\"", "install": "npm i -g opencode-ai", "tested": "opencode 2.2.3", "files": [{"path": "~/.config/opencode/opencode.json", "kind": "json", "merge": true, "text": "{\n  \"$schema\": \"https://opencode.ai/config.json\",\n  \"model\": \"strata/qwen3.6-35b-a3b-ud-q4_k_xl\",\n  \"compaction\": {\n    \"auto\": true,\n    \"buffer\": 13672\n  },\n  \"share\": \"disabled\",\n  \"providers\": {\n    \"strata\": {\n      \"package\": \"@opencode/ai/providers/openai-compatible\",\n      \"name\": \"Strata (local)\",\n      \"settings\": {\n        \"baseURL\": \"http://127.0.0.1:18080/v1\",\n        \"apiKey\": \"strata-local\"\n      },\n      \"models\": {\n        \"qwen3.6-35b-a3b-ud-q4_k_xl\": {\n          \"name\": \"Qwen3.6-35B-A3B (Strata, local)\",\n          \"type\": \"chat\",\n          \"capabilities\": {\n            \"tools\": true,\n            \"input\": [\n              \"text\"\n            ],\n            \"output\": [\n              \"text\"\n            ],\n            \"reasoning\": {\n              \"supported\": true,\n              \"effort\": [\n                \"low\",\n                \"medium\",\n                \"high\"\n              ],\n              \"toggle\": true\n            }\n          },\n          \"compatibility\": {\n            \"reasoningField\": \"reasoning_content\"\n          },\n          \"variants\": [\n            {\n              \"id\": \"low\",\n              \"settings\": {\n                \"reasoningEffort\": \"low\"\n              },\n              \"body\": {\n                \"reasoning_budget_tokens\": 2048\n              }\n            },\n            {\n              \"id\": \"none\",\n              \"body\": {\n                \"reasoning_effort\": \"none\"\n              }\n            },\n            {\n              \"id\": \"budget\",\n              \"body\": {\n                \"reasoning_budget_tokens\": 4096\n              }\n            }\n          ],\n          \"limit\": {\n            \"context\": 32768,\n            \"input\": 28672,\n            \"output\": 4096\n          }\n        }\n      }\n    }\n  }\n}"}], "vendor_tested": "opencode 2.2.3", "checks": [{"name": "prompt", "ok": true, "detail": "It answered: 'pong'.", "seconds": 2.9}, {"name": "tool call", "ok": true, "detail": "It called get_weather with {\"city\": \"Paris\"}.", "seconds": 2.3}], "checked_server": "http://127.0.0.1:18080"}
```

Per `04` §7, this proves one OpenCode-shaped prompt + one tool call on this server/model/context; it does **not** by itself prove streaming, multi-turn loops, or coding quality — §5 records what else was and was not observed.

## 5. Operation 6 — tunnel, HTTP measurements, live-session attempt (1 SSH tunnel)

One client SSH tunnel for the whole operation: `-N -L 18080:127.0.0.1:18080 -L 19412:127.0.0.1:9412` (`ExitOnForwardFailure=yes`), opened 09:10:10Z, terminated cleanly after the tests; local 18080 free before and after [observed, `strata_op6.log`]. Config *print* (`--write` never run): the full OpenCode config text is `files[0].text` in the Op5 JSON above (provider `strata`, baseURL `http://127.0.0.1:18080/v1`, `apiKey: "strata-local"`, model `strata/qwen3.6-35b-a3b-ud-q4_k_xl`, limit input 28672) [observed]. The tunnel tests below used that exact config shape (extracted programmatically into a temp workdir; the real `~/.config/opencode` was not written).

**Table C — Requests through the tunnel** (denominator = 4 requests: 1 models GET + 1 incumbent-health GET + 1 streaming POST + 1 coding-smoke POST). *Measurement rule (from `03` §5, applies to tok/s):* `output tok/s = usage.completion_tokens / wall-clock seconds`, wall-clock = local monotonic timer around the HTTP request.

| # | Request | HTTP | Elapsed | Tokens | Result (verbatim essentials) |
|---|---|---|---|---|---|
| A | `GET /v1/models` | 200 | — | — | `[{"id":"qwen3.6-35b-a3b-ud-q4_k_xl",…,"status":{"value":"loaded"},"max_model_len":32768,…}]` |
| B | `GET http://127.0.0.1:19412/health` (incumbent via tunnel) | **connection reset** | — | — | Nothing listening on 9412 at this time (§6) |
| C | `POST /v1/chat/completions` **stream=true** ("Count slowly from 1 to 15…") | 200 `text/event-stream` | 3.520 s; **first chunk 0.721 s** | 256 completion = **256 reasoning** | **258 data chunks**, `[DONE]` seen; visible `content` concatenated = **empty** (see §5.2) |
| D | Coding smoke, non-streaming (03 Table C row-1 shape: `merge_intervals` + docstring + type hints + examples in comments; `max_tokens 320`, temp 0) | 200 | 4.294 s | 320 completion (cap) | **74.531 tok/s** by the rule above; visible content = **empty** (0 chars; §5.2) |
| **Total** | **4 requests** | **3× HTTP 200, 1 connection failure (incumbent, not Strata)** | — | — | Strata-side correctness: A/C/D answered; B is an incumbent-baseline result, not a Strata result |

### 5.1 Streaming — recorded (HTTP level)
Server-sent-event streaming is proved at the HTTP layer: `text/event-stream`, 258 chunks, first byte-chunk at 0.721 s, clean `[DONE]` [observed]. Whether a live OpenCode TUI renders it token-by-token is the §5.3 item — **[not recorded]**.

### 5.2 Reasoning-to-cap caveat (recorded behaviour, not hidden)
In C, `usage.completion_tokens_details.reasoning_tokens = 256` of 256 total, and delta `content` stayed empty: with no reasoning-effort setting sent, the model spent the entire token budget in `reasoning_content` before emitting visible content [observed]. D likewise returned HTTP 200 at the 320 cap with 0 visible chars (its reasoning split **[not recorded]** — only total completion tokens captured). So D's 74.531 tok/s measures reasoning-token production, **not** answer-token production, and no coding-answer quality claim is made from it. The Op5 `--check` config carries `reasoningEffort` variants (`low`/`none`/`budget`) [observed, §4 JSON] — a live session would need one selected; that configuration was not exercised this stage.

### 5.3 Live OpenCode session — [not recorded], exact cause
Attempt: `opencode run --model strata/qwen3.6-35b-a3b-ud-q4_k_xl --format json` (multi-step write-file-then-run task) in the temp workdir [observed, `strata_op6.log`]. It failed **before any model request**: python `FileNotFoundError [WinError 2]` resolving bare `opencode` (local install is the npm shim `opencode.ps1` / `opencode.CMD` under `%APPDATA%\npm`; `shutil.which('opencode')` → `…\opencode.CMD` [observed, 0 SSH]). Zero requests reached Strata in this attempt; no tool loop ran. Because Op6's one permitted tunnel connection was already consumed by A–D and the gate allows **0 retries**, no second tunnel was opened. Local client is `opencode v2.1.4`; Strata's vendor-tested version in the Op5 JSON is `opencode 2.2.3` [observed] — version skew recorded, effect **[not recorded]**. Follow-up (owner-approved new operation): resolve via `shutil.which`/`cmd /c`, select the `none`/`low` reasoning variant per §5.2, re-run the same temp-workdir task.

## 6. Incumbent GPU 3 timeline — reconciled (this stage: 0 writes to it)

| When (UTC, 2026-12-29) | Observation [observed] | Source |
|---|---|---|
| 07:13:12Z (`03` proof) | vLLM serving, GPU3 19,667 MiB, tunnel chat HTTP 200 | `03` §5–§6 |
| 08:56:16Z (Op0) | `:9014` GPU3 = 16,675 MiB | §1 |
| 08:56:32Z (Op1) | nvidia-smi GPU3 used 17,061 MiB; compute-apps still lists `VLLM::EngineCore` pid 1010872 (16,724 MiB) | §2 |
| 08:56:45Z (Op2 pre-check, server-local) | `127.0.0.1:9412/health` → HTTP 000, curl exit 7; no 9412 listener | `strata_op2.log` |
| ~08:57Z (Op3 reads) | tmux `qwen3-coder` **absent** (sessions: auto-annotate, gpu-agent, gpu-idle-release); `ps` grep: no vLLM lines; `/tmp/vllm_qwen3_coder.log` tail ends `RuntimeError: Engine core initialization failed` (APIServer pid 1010591 in traceback) | `strata_op3.log` |
| 09:09:26Z | `:9014` GPU3 = **332 MiB** (miraz residue only; cf. `03` §1 pre-load value) | §4 |
| 09:10:36Z | `:9014` GPU3 = **19,065 MiB** again | §7 snapshot |
| 09:10:58Z (rollback reads) | `127.0.0.1:9412` LISTEN pid 1024059; health **HTTP 200**; tmux `qwen3-coder` created **20:09:26 AEDT = 09:09:26Z** | `strata_rollback.log` |

*Reconciliation:* the incumbent's API server died between `03`'s proof and Op2 (EngineCore lingered minutes longer, then exited; death cause beyond the log-tail traceback **[not recorded]** — no budget was spent investigating another operator's service). At 09:09:26Z an **unidentified actor relaunched** it (tmux creation timestamp; this stage's only actions in that minute were the read-only Op5 `--check` and client-side tunnel tests — remote writes to the incumbent: **0**). At rollback read it was serving again (health 200). Therefore "GPU3 unchanged by the Strata launch" is **false as a byte-identical statement and true as a causal one**: Strata placed memory only on GPU 1 (§4); GPU3's changes sandwich the launch and are attributable to the incumbent's own exit/relaunch cycle, recorded here rather than smoothed over. The same-prompt incumbent comparison owed by `04` §8 could not be run against a then-dead API and was not run against the relaunched one (not this stage's service to test; no tunnel budget remained) — **[not recorded]**.

## 7. Rollback (1 SSH) and final state

`strata launch --stop` → `Stopped ud-q4_k_xl-32k.` exit 0; `--status` → `Nothing from 'strata launch' is running.` exit 0 [observed, `strata_rollback.log`]. Final `:9014` at `2026-12-29T09:11:03Z` (0 SSH) [observed]:

| GPU | Op0 baseline | After launch (09:09:26Z) | Final (09:11:03Z) | Note |
|---|---:|---:|---:|---|
| 0 (miraz) | 302 | 302 | 302 | unchanged throughout |
| 1 (spare ours) | 736 | **19,419** | **736** | Strata trial window; freed by rollback ✓ |
| 2 (ours) | 4,280 | 4,280 | 4,280 | unchanged (miraz python) |
| 3 (incumbent) | 16,675 | 332 | 19,065 | incumbent's own exit + third-party relaunch, §6 |
| 4 (ours) | 4,866 | 4,866 | 4,866 | unchanged (miraz python) |
| 5 (miraz) | 312 | 312 | 312 | unchanged throughout |
| **Total** | **6 GPUs** | **6 GPUs** | **6 GPUs** | only GPU1's rise is attributable to this trial |

**Stop/start (owner-visible):** Strata is currently **stopped**; nothing to stop. Relaunch (downloads cached under `muja`; load took ~60 s of `Loading the model` ticks in Op4, first-ever start incl. downloads ~7m45s):

```bash
ssh muja@192.168.55.23   # one connection per operation, BatchMode/ConnectionAttempts=1
~/.local/bin/strata launch --family qwen36 --model UD-Q4_K_XL --context 32k --parallel 2 \
  --vision off --gpu 1 --access local --port 18080 --yes --no-tui
~/.local/bin/strata launch --status    # expect: ud-q4_k_xl-32k: ready at http://127.0.0.1:18080
~/.local/bin/strata launch --stop      # rollback: Stopped ud-q4_k_xl-32k.
```

Re-measure free MiB on GPUs 1/2/4 before any relaunch and adjust `--gpu`; never 0/3/5 (Strata display numbering is 1-based, §3).

## 8. Stage accounting (decision ≠ correctness)

**Table A — Operations** (denominator = 7 SSH operations + 4 HTTP snapshots; 1 connection max per operation, single attempt each, 0 retries, 0 polling loops — server-local health waits inside Op4 were the launched command's own output, not SSH polls):

| # | Operation | Transport | SSH | Remote writes | Result |
|---|---|---|---:|---|---|
| 0 | Baseline GPU snapshot | HTTP `:9014` | 0 | none | §1 |
| 1 | Re-measure + installer fetch/read | 1 SSH | 1 | `~/install.sh` (saved) | freest GPU1; installer gate pass (§2) |
| 2 | Install + version + help | 1 SSH | 1 | `~/.local/share/strata/…`, `~/.local/bin/strata` link | `0.2.44 (build 0.1.96)` (§3) |
| 3 | Plans (minimal + trial flags) | 1 SSH | 1 | none (plan) | gates pass (§3) |
| 4 | Launch + status | 1 SSH | 1 | engine+model downloads (~23.5 GB), launch state | ready on 127.0.0.1:18080 (§4) |
| 4b | After-launch GPU snapshot | HTTP `:9014` | 0 | none | only GPU1 rose (§4) |
| 5 | `connect opencode --check` JSON | 1 SSH | 1 | none | `ok:true`, exit 0 (§4) |
| 6 | Tunnel + HTTP A–D + live-session attempt | 1 tunnel SSH | 1 | none remote (temp workdir local) | A/C/D HTTP 200; live session not recorded (§5) |
| 6b | Mid snapshots ×2 | HTTP `:9014` | 0 | none | §6/§7 |
| R | Rollback `--stop` + status | 1 SSH | 1 | launch state stopped | verified stopped; GPU1 freed (§7) |
| **Total** | **7 SSH operations** | — | **7** | — | **0 retries; 4 `:9014` snapshots at 0 SSH** |

*Correctness (separate from the decision to trial/rollback):* Strata on megabeast — loaded ✓, `/v1/models` ✓, prompt ✓ (`pong`), one tool call ✓ (`get_weather`), HTTP streaming ✓ (258 chunks), coding-smoke HTTP ✓ but visible answer content ✗ empty (reasoning-to-cap), live OpenCode multi-step loop **[not recorded]**, incumbent comparison **[not recorded]**, speed on Ada = §5.2 tok/s on reasoning tokens only (no answer-token rate recorded). *Decision:* trial-alongside executed and rolled back as pre-registered; adoption remains the owner's call after review, with the live-session + reasoning-variant follow-up (§5.3) as the outstanding evidence item. Removals this stage: 0 candidates removed (single pre-registered candidate); failed items: 1 live-session attempt (local launcher defect, measurable: yes — §5.3), 1 incumbent-comparison item (measurable: baseline-dead API, §6), duplicate/overlap 0, unclassifiable 0. No secrets in this doc (local-access mode; the config's `strata-local` placeholder is in the verbatim Op5 JSON). Repository-rules note for the owner: per the squad brief the owner arranges the one review of this stage.

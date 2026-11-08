# vLLM / OpenCode Local Model — Status

**Last updated:** 2026-11-07 (verification-design session — both models are now
**stopped**; see the session note at the end)

> Sections below dated 2026-11-06 describe state at that time: both servers running.
> They are kept as history. The **current** state is in §“Session 2026-11-07 (2)”.

---

## ✅ BOTH SERVERS RUN AT THE SAME TIME

Verified simultaneously, with real inference:

| Server | Model | GPUs | Port | Health | Test result |
|---|---|---|---|---|---|
| Coding | Qwen2.5-Coder-32B-Instruct-AWQ | 2,3 | 9412 | 200 | `s[::-1]` |
| Verification | Qwen3-VL-30B-A3B-Instruct-AWQ | 0,1 | 9013 | 200 | *(vision)* "A yellow circle is in the center of the image." |

GPU memory in use: 0 → 16.9 GiB, 1 → 16.6 GiB, 2 → 18.1 GiB, 3 → 18.1 GiB.
GPUs 4 and 5 are untouched (GPU 5 belongs to another user).

The vision test was a 607-byte PNG (blue background, yellow circle) posted from the
Windows machine as a `data:image/png;base64,...` URL — the model described it correctly.

---

## ✅ WORKING: Qwen2.5-Coder-32B as an OpenCode model

The coder model is running on the GPU server and is wired into OpenCode.

| Item | Value |
|------|-------|
| Model | `Qwen/Qwen2.5-Coder-32B-Instruct-AWQ` |
| Served name | `qwen2.5-coder` |
| Endpoint | `http://192.168.55.23:9412/v1` |
| GPUs | 2 + 3 (tensor parallel = 2), ~18.1 GiB each |
| Context | 8192 tokens |
| Launcher | `~/auto-annotate/launch_coder_only.sh` (root, not `scripts/`) |
| Smoke test | `scripts/test_coder.sh` |

Verified end to end:
- `GET /v1/models` → `qwen2.5-coder`
- `POST /v1/chat/completions` → valid completion
- Reachable from the Windows machine over the WireGuard tunnel
- `opencode models` lists `qwen-coder-remote/qwen2.5-coder`

### OpenCode configuration
Added provider `qwen-coder-remote` to **both** `~/.config/opencode/opencode.json`
and `~/.config/opencode/opencode.jsonc`:

```json
"qwen-coder-remote": {
  "npm": "@ai-sdk/openai-compatible",
  "name": "Qwen2.5-Coder (megabeast)",
  "options": {
    "baseURL": "http://192.168.55.23:9412/v1",
    "apiKey": "not-needed",
    "timeout": 600000
  },
  "models": { "qwen2.5-coder": { "name": "Qwen2.5-Coder-32B-Instruct" } }
}
```

Select model **`qwen-coder-remote/qwen2.5-coder`** in OpenCode.

### Relaunching the servers
```bash
# coding model (GPUs 2,3 -> port 9412)
ssh muja@192.168.55.23 "cd ~/auto-annotate && bash launch_coder_only.sh"

# verification model (GPUs 0,1 -> port 9013)
ssh muja@192.168.55.23 "cd ~/auto-annotate && bash launch_vl_only.sh"

# smoke-test either one
ssh muja@192.168.55.23 "cd ~/auto-annotate && PORT=9013 MODEL=qwen3-vl-verification bash test_coder.sh"
```
Both launchers accept overrides:
```bash
MODEL=... GPUS=2 PORT=9412 MAXLEN=8192 NAME=qwen2.5-coder UTIL=0.85 bash launch_coder_only.sh
```
They run inside tmux session `auto-annotate` (windows `coding` / `verification`), so they
survive SSH disconnects. Logs: `/tmp/vllm_coding.log`, `/tmp/vllm_verification.log`.

---

## 🔧 Why the 32B model needed special flags

The RTX 4000 Ada cards have **20 GiB each**. Qwen2.5-Coder-32B-AWQ weights are **18.16 GiB**, so:

- **TP=1 OOMs** — `ValueError: No available memory for the cache blocks` (no room for KV cache).
- **TP=2 hangs** at NCCL/custom-all-reduce on this PCIe topology.

Working combination (now in `launch_coder_only.sh`):

```
NCCL_P2P_DISABLE=1
NCCL_IB_DISABLE=1
PYTORCH_ALLOC_CONF=expandable_segments:True
--tensor-parallel-size 2
--disable-custom-all-reduce      # <-- the critical flag
--quantization awq_marlin
```

**`--disable-custom-all-reduce` was the fix.** Without it the run hangs after
`custom_all_reduce.py: Registering 3870 cuda graph addresses`, with all TP workers
pegged at 100% CPU indefinitely. Also note `SymmMemCommunicator` is unavailable on
Ada (sm_89), so vLLM falls back to custom all-reduce — which is what deadlocked.

---

## 🔍 SSH flakiness — root cause found

The intermittent "Connection timed out" failures are **not** a crashed server and
**not** GPU load. Evidence:

| Observation | Result |
|---|---|
| Server uptime | 71 days, never rebooted |
| OOM kills | none |
| Load average | ~0.5 (idle) |
| ICMP ping | 100% success, ~152 ms RTT |
| Port 8090 (another user's app) | 20/20 connections OK |
| Port 9412 | OK |
| Port 22, 20 rapid connections | **7 OK, then 13 silent TIMEOUTs** |
| `TcpExtListenDrops` | 0 (never incremented in 71 days) |
| `TcpExtTCPReqQFullDrop` | 0 |
| `TcpExtSyncookiesSent` | 0 |
| fail2ban / sshguard / firewalld | not installed/running |
| ufw systemd service | "active" but `/etc/ufw/ufw.conf` → `ENABLED=no` (firewall off) |

**Conclusion:** there is a deterministic **per-connection limit on port 22 only**.
The first handful of connections succeed, then every new one is silently dropped
(timeout, not "refused"), and it recovers after the port is left completely idle
for a few minutes. During a test there were already 6 established `:22` sockets
before the burst, and at the 7th connection the server reset the existing session.

Because `ListenDrops` is 0, the packets are dropped **before** the kernel socket
queue — i.e. by a firewall rule (iptables/nftables) or by sshd's `MaxStartups`
(`10:30:100`, default, uncommented in `/etc/ssh/sshd_config`).

**This cannot be fixed from the `muja` account.** Verified:

```
uid=1006(muja) gid=1006(muja) groups=1006(muja),1004(miraz)
```

`muja` is **not in the `sudo`/`admin` group**, passwordless sudo is unavailable, and
`/etc/ufw/user.rules` is `root:root 0640`. So no account password would help — it
needs the machine's root/admin, or the `miraz` account owner to ask their admin.

### The self-inflicted part
Two of our own habits made it much worse:

1. **`pkill -f 'vllm serve'` run inline over SSH killed the session.**
   The remote wrapper shell's own command line contains `vllm serve`, so `pkill`
   matched and killed it → "authenticates, then exits silently with code 1".
   *Never do this.* The launcher kills by `--port 9412` instead.

2. **Retry loops against port 22.** A lockout is **self-refreshing** — each new
   attempt re-triggers the limiter, and each failed attempt costs a full timeout.
   A 10-attempt loop with 3 s timeouts keeps the port blocked for minutes.

### Practical rules
- Do **not** poll SSH in a tight loop. One attempt, then wait a minute.
- Keep the client keepalives that are already in `~/.ssh/config`:
  ```
  ServerAliveInterval 10
  ServerAliveCountMax 3
  TCPKeepAlive yes
  ConnectTimeout 30
  ConnectionAttempts 2   # consider 1 — 2 doubles the connection count
  ```
- Run long jobs inside `tmux` on the server so a dropped SSH session is harmless.
- To fix it properly, the machine's root/admin needs to either remove the port-22
  limit (`sudo ufw status numbered`, `sudo iptables -S`) or raise sshd limits
  (`MaxStartups 30:30:200`, `PerSourceMaxStartups 20` in `/etc/ssh/sshd_config`).
  Not doable from `muja` — no sudo rights.

---

## 📊 Other state

- Both models were cached and **running** at 2026-11-06: coder (19 GB) on GPUs 2,3; Qwen3-VL (17 GB) on GPUs 0,1. Both were stopped on 2026-11-07 (see below).
- Disk: 527 GB free.
- venv: `~/auto-annotate/venv` (vLLM 0.12.0, PyTorch 2.9.0, CUDA 12.8,
  transformers 4.57.6).
- All launch scripts use `--gpu-memory-utilization 0.85` (reduced from 0.9).
- GPUs 4 and 5 are free/not ours (GPU 5 has another user's 7.2 GB job).

## 📁 Scripts

**The launchers live at the root of `~/auto-annotate` on the server**, not in
`scripts/`. `scripts/` holds the Windows-side copies. `bash scripts/launch_vl_only.sh`
fails with "No such file or directory" — use `bash ~/auto-annotate/launch_vl_only.sh`.

| Script (server: `~/auto-annotate/`) | Purpose |
|---|---|
| `launch_coder_only.sh` | **Main launcher** for the coder model (GPUs 2,3 → port 9412) |
| `launch_vl_only.sh` | **Main launcher** for Qwen3-VL (GPUs 0,1 → port 9013) |
| `test_coder.sh` | `/v1/models` + chat smoke test (works for either server via `PORT`/`MODEL`) |
| `wait_coder.sh` | Polls `/health` until ready |
| `launch_all.sh` | Both servers, staggered |
| `setup_venv.sh` | Rebuilds `~/auto-annotate/venv` |
| `launch_manual.sh` | Foreground/debug launch |
| `diag.sh`, `diag2.sh` | Server diagnostics |
| `Test-PortRateLimit.ps1` | ⚠️ Windows-side; reproduces the port-22 limiter — **will lock out SSH for minutes** |

Legacy launchers (`launch_verification_server.sh`, `launch_coding_server.sh`) exist only
in the Windows `scripts/` copy and are superseded by the two above.

## 🧪 First live crop test (2026-11-07)

Server `qwen3-vl-verification` at `http://192.168.55.23:9013/v1` is up
(`max_model_len` 4096). Ran a single-crop smoke test against real crops.

| Prompt | good crops correct | bad crops correct |
|---|---|---|
| Original (`verify_crops.py`) | 6/6 | **1/6** |
| Strict (reject other vehicle types) | 6/6 | 6/6 |

The original prompt ends with *"If it's a vehicle but wrong class, mark as
good with correct class"*. On this dataset that is exactly wrong: almost all
human-`bad` crops are **other construction vehicles** (concrete pump trucks
with booms, road rollers, cranes) that the detector boxed as
`concrete_mixer_truck`. The model therefore called them `good` with 0.85
confidence — a dangerous false-positive bias for auto-annotation.

The strict prompt fixes this: it requires a visible rotating mixing drum and
explicitly rejects booms / flat beds / tipping bodies. Result was 12/12
agreement on the small probe sample.

Scripts:
- `scripts/test_one_crop.py` — single-crop test (`--auto` = one good + one bad,
  `--strict` for the corrected prompt)
- `scripts/probe_batch.py` — small batch accuracy probe against human labels

Also fixed a `SyntaxError` in `scripts/verify_crops.py`
(`metadata['score'] is not None`) — that script had never been runnable.

**Crop name mapping (verified 2026-11-07):** crops are
`crops/<status>/<class>/<image-stem>__<box-index>.jpg`, where `<image-stem>` is
the annotation image filename without its extension and `<box-index>` is the
position of the box in that image's `boxes` array. This was checked against
every box in `annotations.json`: **419/419 boxes resolve to an existing crop,
0 orphans** (one crop file is shared because the same frame exists byte-for-byte
in both `dump/api/...` and `inf/cv2`).

`verify_crops.py` now builds exactly that path and works end-to-end.

**Files:**
- `scripts/test_one_crop.py` — single-crop test (`--auto` = one good + one bad,
  `--strict` for the corrected prompt)
- `scripts/probe_batch.py` — small batch accuracy probe against human labels
- `scripts/verify_crops.py` — fixed: `SyntaxError`, crop path mapping, prompt,
  and accuracy scoring; run with `--limit N` for a quick check

**Known data issue:** 419 boxes but 418 unique crop files, because
`20260907_011241__3391834.jpg` exists identically in `dump/api/p46_...` and
`inf/cv2`. Harmless today (same bytes, both `good`), but any future export
should key crops by group + filename, not filename alone.

## 📋 Next steps

> **Superseded 2026-11-07** — the full run was deferred; see “Session 2026-11-07 (2)”
> at the end of this file. Kept as the state on 2026-11-06.

1. Select `qwen-coder-remote/qwen2.5-coder` in OpenCode and try a prompt.
2. `scripts/verify_crops.py` now runs end-to-end against the live server.
   20-crop smoke run: **95.00% validity accuracy**, 0 missing, 0 parse errors.
   Run the full 419-crop set to get the real number:
   `python scripts/verify_crops.py --annotations ... --crops-dir ... --output verifications_full.json`
3. Keep the strict prompt as the default (the old lenient prompt scored 1/6 on
   human-`bad` crops).
4. Ask the machine's admin to lift the port-22 connection limit (optional — workarounds above suffice).

---

## Session 2026-11-07 (2) — verification design; both models stopped

**No inference and no training was run in this session.** Documentation and dataset
analysis only. The user explicitly deferred the 419-crop run.

### Current machine state (measured)

| Item | State |
|---|---|
| `:9013` Qwen3-VL | **stopped** — connection refused |
| `:9412` Qwen2.5-Coder | **stopped** — connection refused |
| GPU 0 | 356 MiB — PID 1863204, `/home/miraz/ai-research/.venv/bin/python` — **not ours** |
| GPU 1 | 4 MiB — free |
| GPU 2 | 4 MiB — free |
| GPU 3 | 4 MiB — free |
| GPU 4 | 4 MiB — free |
| GPU 5 | 7,224 MiB — same `miraz` process — **not ours** |
| Disk `/` | 522 GB free |
| Server venv | `~/auto-annotate/venv`, Python 3.12, `openai` + `Pillow` installed |

Relaunch:

```bash
bash ~/auto-annotate/launch_vl_only.sh
bash ~/auto-annotate/launch_coder_only.sh
```

### Launcher path bug — confirmed

`~/auto-annotate/scripts` **does** exist on the server, but it does not contain the
launchers, which is why `bash scripts/launch_vl_only.sh` reports "No such file or
directory" while the launcher is present one level up. The Scripts table above was
corrected.

### Server dataset copy holds the answer key

```
~/auto-annotate/dataset/concrete_mixer_truck_all_all_20261103_172908/   749 MB
  annotations.json        <-- status: good/bad  (labels)
  crops/good/..., crops/bad/...
  images/                 <-- large full-resolution frames
```

The new design never needs it (crops only, and labels stay local). **The proposed
deletion was not performed** — it needs explicit confirmation. Commands and rationale:
`docs/verification/RUNBOOK.md` §6. Do not delete `venv` (14 GB, holds vLLM).

### Dataset audit (both classes measured box-by-box)

| | concrete_mixer_truck | telehandler |
|---|---|---|
| Dataset folder | `..._all_all_20261103_172908` | `..._all_all_20261107_122637` |
| Images / boxes | 218 / 419 | 680 / 1160 |
| Boxes good / bad / unjudged | 140 / 279 / 0 | 855 / 295 / 10 |
| Crop files | 418 | 1151 |
| Crop bytes on disk | 18.7 MB | 13.0 MB |
| Crop max-side p50 / max | 349 px / 2467 px | 201 px / 1335 px |
| Crops > 1024 px | 18 | 1 |
| Boxes → crop path resolve | 419/419 | 1160/1160 |

### Two corrections to earlier conclusions

1. **"95.00% validity accuracy" is weak evidence, not a result.** The sample was
   17 good / 3 bad. The single error was `good → bad` — the *safe* direction. The
   dangerous direction (a non-mixer accepted as `good`) was barely tested. Quote that
   number only together with its composition.
2. **The 1024-px re-encode in `verify_crops.py` is not free.** 18 mixer crops exceed
   1024 px and 2 exceed 2048 px. Decision: send original file bytes — no decode, no
   re-encode. Resize only a single crop that would overrun `max_model_len`, and log it.

### Prompt-development contamination (measured; exact list on disk)

32 of the 418 crop files were already used while developing the prompt:

- 20 from `verifications_test.json` (17 good / 3 bad)
- 12 from the 6+6 prompt comparison (`scripts/probe_batch.py`: first 6 sorted files per
  label directory)
- overlap between the two groups: **0**

Clean remainder = **386 files (116 good / 270 bad; 293 inf / 93 dump)**.
Exact list: `docs/verification/contaminated-crops.txt`.

Those 32 crops touch **26 distinct source frames**. Excluding whole frames instead of
single crops removes 6 more siblings → **380 files (115 good / 265 bad)**. That is the
strictest honest set; 386 matches "exclude the crops we already looked at".

### Written this session

| File | Content |
|---|---|
| `docs/verification/FINDINGS.md` | measured dataset / crop / contamination / server facts |
| `docs/verification/DESIGN.md` | proposed pipeline, prompt v2, metrics, open decisions |
| `docs/verification/RUNBOOK.md` | start/stop/upload/cleanup commands, SSH rules |
| `docs/verification/contaminated-crops.txt` | the 32-crop exclusion list |
| `configs/classes.yaml` | per-class spec, mixer only, prompt template |

### Not done (deliberately)

- no 419-crop run
- no new pipeline scripts (`stage.py`, `staged_verify.py`, `score.py`, `send_staged.ps1`)
- no upload to the server
- no training, no fine-tuning
- `ask.py` / `ask.bat` deferred until tuning + verification are finished

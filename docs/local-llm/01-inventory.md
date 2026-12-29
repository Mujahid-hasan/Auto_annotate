# 01 — Read-only inventory: local LLM on `megabeast` (192.168.55.23)

**Inventory timestamp:** 2026-12-29T17:47:57+11:00 (remote `date -Is`), HTTP status probe 2026-12-29T06:46:57Z.
**Access:** one (1) SSH connection total, read-only; key `~/.ssh/id_ed25519` for `muja@192.168.55.23` per `~/.ssh/config`, `BatchMode=yes`, `ConnectionAttempts=1`, script piped to `bash -s`. Zero retries, zero polls, zero remote writes. HTTP probes do not touch port 22.
**Evidence tags:** **[observed]** = captured during this inventory; **[doc]** = read from a file in this repo or in `docs/REMOTE_SERVERS.md`; **[inferred]** = arithmetic/derivation from tagged inputs, not a measurement; **[not recorded]** = not returned by the recorded commands.

---

## Answer first

`megabeast` has **6 × NVIDIA RTX 4000 Ada Generation, 20,475 MiB (20.00 GiB) each** and **184 GiB RAM**. **No vLLM coding model is serving right now**: `:9412` (the configured coder port) and `:9013` (the configured VLM port) both refuse connections on the host and over LAN. The configured coder model in `/home/muja/auto-annotate/launch_coder_only.sh` is **`Qwen/Qwen2.5-Coder-32B-Instruct-AWQ`** (TP=2 on GPUs 2,3, port 9412, `qwen2.5-coder`), **not a 35B model**; no 35B identifier appears in the launcher or this repo's docs. The only answering LLM endpoint is Ollama `0.23.2` on `127.0.0.1:11434` (loopback only, 8 GGUF Q4_K_M models), so it is **not reachable by SSH/LAN users**. Exact on-disk weight file paths for the Hugging Face cache are **[not recorded]** (see §6 for the exact cause and the one command needed).

Under the stated 2.0 GiB headroom assumption, a **4-bit ~32B or ~35B model is the only class that fits one 20 GiB GPU**; BF16 and Q8 do not, and Q5 does not. Existing repo documentation records that the 32B AWQ weights measured **18.16 GiB**, so TP=1 OOMs on an idle card — consistent with the fit table below.

---

## 1. Inventory coverage (denominator = 10 required fields)

*Rule:* "named" means a value with a source command is present in this document; **[not recorded]** means the recorded command did not return it.

| # | Required field | Status | Value / reason |
|---|---|---|---|
| 1 | Hostname / OS | named [observed] | `megabeast`, Ubuntu 24.04.5 LTS |
| 2 | CPU / RAM | named [observed] | AMD EPYC 7702P 64-Core, 128 CPUs; 184 GiB RAM |
| 3 | Disk free per mount | named [observed] | 4 mounts; root ext4 311G avail of 3.6T |
| 4 | GPU model + VRAM + driver | named [observed] | 6 × RTX 4000 Ada, 20475 MiB each, driver 595.112.07 |
| 5 | Runtimes installed | named [observed] | Ollama 0.23.2, Docker 29.9.3, vLLM 0.12.0 (venv), nvidia-container-toolkit |
| 6 | Listening ports + LLM processes | named [observed] | 14 listening sockets; Ollama + 3 miraz Python apps + dockerd |
| 7 | Exact current model file(s) on disk | **not recorded** | HF cache symlink blobs not traversed; see §6 |
| 8 | Current LLM endpoint health / models | named [observed] | `:11434` 200 local (8 models); `:9013`/`:9412` down |
| 9 | Serving port (configured) | named [observed] | `:9412` coder, `:9013` VLM (from root launchers) |
| 10 | Service manager status | named [observed] | `ollama.service`, `docker.service` running; no vLLM unit |
| **Total** | **10 required fields** | **9 named, 1 not recorded** | **Named rate 9/10 [observed arithmetic]** |

---

## 2. Host hardware

*Column definitions:* `Measured value` = literal command output; `Source command` = command in the single batched SSH script; `Rule` = how the number is obtained or derived; no matching/gold adjudication applies to hardware facts.

**Table 2a — Identity, CPU and memory** (denominator = 1 host)

| Item | Measured value | Source command | Rule |
|---|---|---|---|
| Hostname / user | `megabeast` / `muja` | `hostname; whoami` | literal |
| OS / kernel | Ubuntu 24.04.5 LTS; `6.8.0-155-generic` x86_64 | `/etc/os-release`; `uname -a` | `PRETTY_NAME` / literal |
| CPU | AMD EPYC 7702P 64-Core; 64 cores, 2 threads/core, 1 socket, 128 CPUs | `lscpu \| grep -E ...` | `CPU(s)` = 64 × 2 × 1 |
| RAM total / available | 184 GiB / 147 GiB (used 37 GiB; free 12 GiB; buff/cache 135 GiB; shared 219 Mi) | `free -h` | literal |
| Swap total / used | 31 GiB / 9.2 Mi | `free -h` | literal |
| **Total** | **1 host, 128 logical CPUs, 184 GiB RAM** | **same commands** | **sum over the single host** |

**Table 2b — GPUs** (denominator = 6 GPUs reported by `nvidia-smi`)

| GPU | Model | Driver | Total [MiB] | Used [MiB] | Free [MiB] | Unaccounted [MiB] |
|---|---|---|---:|---:|---:|---:|
| 0 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 302 | 19719 | 454 |
| 1 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 736 | 19285 | 454 |
| 2 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 4280 | 15741 | 454 |
| 3 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 332 | 19689 | 454 |
| 4 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 4866 | 15155 | 454 |
| 5 | NVIDIA RTX 4000 Ada Generation | 595.112.07 | 20475 | 292 | 19729 | 454 |
| **Total** | **6 GPUs** | **CUDA 13.2 header** | **122850 (119.97 GiB)** | **10808** | **109318** | **2724** |

*Source / rule [observed]:* `nvidia-smi --query-gpu=index,name,driver_version,memory.total,memory.used,memory.free --format=csv`; `nvidia-smi | head -n 5` for driver/CUDA header. `Unaccounted = total − used − free`; 454 MiB per GPU (2724 MiB total) is a measured gap, its cause **not recorded** (not independently verified). Ownership rule **[doc]** (`docs/REMOTE_SERVERS.md` §2, `docs/verification/RUNBOOK.md` §2): GPU 0 and GPU 5 belong to `miraz` — never touch them; GPUs 1–4 are ours.

**Table 2c — Disk mounts** (denominator = 4 mounts returned by `df -hT -x tmpfs -x devtmpfs`)

| Mount | Filesystem | Type | Size | Used | Avail | Use% |
|---|---|---|---:|---:|---:|---:|
| `/` | `/dev/nvme0n1p2` | ext4 | 3.6T | 3.1T | 311G | 92% |
| `/boot/efi` | `/dev/nvme0n1p1` | vfat | 1.1G | 6.2M | 1.1G | 1% |
| `/sys/firmware/efi/efivars` | `efivarfs` | efivarfs | 128K | 16K | 108K | 13% |
| *(tmpfs / devtmpfs)* | — | — | *excluded by command* | — | — | — |
| **Total** | **4 listed rows (3 reported + 1 excluded class)** | — | **≈3.6T root + 1.1G EFI (not additive across mounts)** | — | **311G on `/`** | — |

*Rule [observed]:* displayed `df -hT` values; root `/` is the only mount with room for multi-GB model downloads (311G avail, 92% used). Totals across mounts are deliberately not summed into a single free-space figure because they are distinct filesystems.

---

## 3. Runtimes and services

**Table 3a — Runtime presence** (denominator = 10 runtime binaries/packages checked)

| Runtime | Result | Version / path | Source command | Rule |
|---|---|---|---|---|
| `ollama` | found [observed] | `0.23.2`, `/usr/local/bin/ollama` | `command -v`; `ollama --version` | literal |
| `docker` | found [observed] | `29.9.3, build 5457199`, `/usr/bin/docker` | `command -v`; `docker --version` | literal |
| `nvidia-container-toolkit` | found [observed] | `/usr/bin/nvidia-container-toolkit` | `command -v` | literal |
| `vllm` (system PATH) | missing [observed] | — | `command -v vllm` | not on PATH |
| `vllm` (`~/auto-annotate/venv`) | found [observed] | `vllm 0.12.0`, `torch 2.9.0+cu128`, `cuda 12.8` | `venv/bin/python -c "import vllm, torch; ..."` | import version |
| `llama-server` / `llama-cli` | missing [observed] | — | `command -v`; bounded `find` | no binary found |
| `lmstudio` | missing [observed] | — | `command -v`; `ls -d` dirs | no binary/dir found |
| `python3` / `pip3` | found [observed] | `/usr/bin/python3`, `/usr/bin/pip3` | `command -v` | literal |
| **Total** | **10 checks: 6 found, 4 missing** | — | **same commands** | **count of checks, [observed arithmetic]** |

*Note:* `llama.cpp` standalone binaries are **[not recorded]** outside `$HOME` / `/usr/local/bin` at maxdepth 4; Ollama embeds its own runner.

**Table 3b — Service manager and tmux** (denominator = 2 systemd scopes + 3 tmux sessions)

| Scope | Item | State | Source command |
|---|---|---|---|
| system systemd | `ollama.service` | loaded active running | `systemctl list-units --type=service --state=running` |
| system systemd | `docker.service` | loaded active running | same |
| user systemd | `dbus.service` only | 1 loaded unit | `systemctl --user list-units --type=service --state=running` |
| tmux | `auto-annotate` | 1 window (`0: bash*`) | `tmux list-sessions`; `tmux list-windows -t auto-annotate` |
| tmux | `gpu-agent`, `gpu-idle-release` | 1 window each | `tmux list-sessions` |
| **Total** | **2 running system services, 1 user service, 3 tmux sessions** | **no vLLM service/unit/tmux window** | **same commands** |

---

## 4. Listening ports, processes and endpoint health

**Table 4a — Listening TCP sockets** (denominator = 14 socket lines from `ss -ltnp`)

| Local address:port | Process (when shown) |
|---|---|
| `127.0.0.1:11434` | *(no process column shown; owner `ollama` from `ps`)* |
| `127.0.0.53%lo:53`, `127.0.0.54:53` | *(systemd-resolved)* |
| `0.0.0.0:9014` | `python3` pid 167989 (`gpu_agent.py` **[doc]**, `GET /status`) |
| `0.0.0.0:9090`, `[::]:9090` | docker-proxy → container port 9090 |
| `0.0.0.0:9400`, `[::]:9400` | docker-proxy → container port 9400 |
| `0.0.0.0:3000`, `[::]:3000` | docker-proxy → container port 3000 (Grafana **[doc]**/process list) |
| `0.0.0.0:5000` | *(miraz Flask app, pid 928911 from `ps`)* |
| `0.0.0.0:8090` | *(miraz `app.py serve`, pid 630313)* |
| `0.0.0.0:22`, `[::]:22` | *(sshd)* |
| **Total** | **14 listening sockets across 9 distinct port numbers** — `:9013` and `:9412` absent |

*Rule [observed]:* `ss -ltnp` and `ps -eo pid,user,pcpu,pmem,etime,args --width 300 | grep -Ei ...`; process attribution is from the `ss` `users:(...)` field where present, otherwise from the `ps` line. Docker container IPs are deliberately omitted.

**Table 4b — HTTP checks from Windows (LAN path)** (denominator = 10 HTTP requests)

| URL | Result | Rule |
|---|---|---|
| `http://192.168.55.23:9014/status` | HTTP 200, JSON GPU status | `Invoke-WebRequest` |
| `:9013/status`, `:9412/status`, `:80/status` | NO_RESPONSE (TCP connect failed) | `Invoke-WebRequest` |
| `:9013/v1/models`, `:9412/v1/models`, `:9013/health`, `:9412/health`, `:80/`, `:11434/api/tags` | NO_RESPONSE | `Invoke-WebRequest` |
| **Total** | **1 answered, 9 no response (10 checks)** | **[observed arithmetic]** |

**Table 4c — HTTP checks from the host loopback (inside the same SSH command)** (denominator = 9 `curl` calls)

| URL | Result | Rule |
|---|---|---|
| `127.0.0.1:11434/v1/models` | HTTP 200; 8 model IDs | `curl -sS -m 2 -w HTTP:%{http_code}` |
| `127.0.0.1:11434/api/tags` | HTTP 200; 8 models with size/format/quant | same |
| `127.0.0.1:5000/v1/models` | HTTP 404 (Flask app, not OpenAI API) | same |
| `127.0.0.1:8090/v1/models` | HTTP 404 (miraz app, not OpenAI API) | same |
| `127.0.0.1:9013/v1/models`, `:9412/v1/models`, `:8000/v1/models`, `:8080/v1/models`, `:80/v1/models` | `curl: (7) Couldn't connect to server` (HTTP 000) | same |
| **Total** | **4 HTTP responses, 5 connection failures (9 checks)** | **[observed arithmetic]** |

**Table 4d — Ollama models** (denominator = 8 model IDs from `GET /v1/models`; sizes from `GET /api/tags`)

| Model ID | Format / family | Parameter size | Quantization | Size [bytes] | Source |
|---|---|---|---|---:|---|
| `qwen3:32b` | gguf / qwen3 | 32.8B | Q4_K_M | 20201253829 | `/api/tags` |
| `mistral-small3.2:latest` | gguf / mistral3 | 24.0B | Q4_K_M | 15177384862 | `/api/tags` |
| `gemma4:31b` | gguf / gemma4 | 31.3B | Q4_K_M | 19868981791 | `/api/tags` |
| `gemma4:26b` | gguf / gemma4 | 25.8B | Q4_K_M | 17987581215 | `/api/tags` |
| `gemma4:latest` | gguf / gemma4 | not recorded | not recorded | 9608350718 | `/api/tags` |
| `llama3.2-vision:90b` | not recorded | not recorded | not recorded | not recorded | `/v1/models` only (output truncated) |
| `gemma3:12b` | not recorded | not recorded | not recorded | not recorded | `/v1/models` only (output truncated) |
| `llama3.2-vision:latest` | not recorded | not recorded | not recorded | not recorded | `/v1/models` only (output truncated) |
| **Total** | **8 models; 5 with full `/api/tags` records, 3 IDs only** | — | — | **82,843,552,415 (77.15 GiB) for the 5 recorded** | **[observed arithmetic]** |

*Note:* `qwen3:32b` (Q4_K_M, 20.20 GB) is the closest installed coding-capable Ollama model, but Ollama listens on `127.0.0.1` only, so it is **not** an SSH/LAN-serving endpoint as configured.

---

## 5. Configured LLM setup and model files on disk

**Table 5a — Root launchers (observed remote files)** (denominator = 2 launcher scripts)

| Launcher | Default `MODEL` | Default `GPUS` | Default `PORT` | Served `NAME` | Other defaults |
|---|---|---|---|---|---|
| `/home/muja/auto-annotate/launch_coder_only.sh` | `Qwen/Qwen2.5-Coder-32B-Instruct-AWQ` | `2,3` | `9412` | `qwen2.5-coder` | `MAXLEN=8192`, `UTIL=0.85`, `MAXSEQS=64` |
| `/home/muja/auto-annotate/launch_vl_only.sh` | `QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ` | `0,1` | `9013` | `qwen3-vl-verification` | `MAXLEN=4096`, `UTIL=0.85`, `MAXSEQS=32`, `LOG=/tmp/vllm_verification.log` |
| **Total** | **2 configured models, both AWQ 4-bit** | — | **2 ports, both down** | — | **[doc]** `docs/REMOTE_SERVERS.md` §5.2 agrees |

*Source [observed]:* `grep -nE '^(MODEL|GPUS|PORT|MAXLEN|NAME|UTIL|MAXSEQS|LOG|export|vllm serve|dtypes?|quantization)'` on both files. Trap **[doc]** (`docs/REMOTE_SERVERS.md` §5.2): `launch_vl_only.sh` defaults take miraz's GPU 0; always override `GPUS=1,2 MAXLEN=65536`.

**Table 5b — On-disk model artifacts** (denominator = 4 storage locations checked)

| Location | Measured size / contents | Exact LLM weight file paths | Source command | Status |
|---|---|---|---|---|
| `/home/muja/.cache/huggingface` | `35G` | **not recorded** | `du -sh` | cache populated; blobs are extensionless and snapshots are symlinks, so `find -type f -name '*.safetensors'` and `find -type f -name 'config.json'` returned nothing |
| `/home/muja/auto-annotate` | `15G` (includes `venv`) | **not recorded** | `du -sh` | no `.safetensors`/`.gguf`/`.awq`/`.bin` matched at maxdepth 6 |
| `/home/muja/.ollama` | **not recorded** (dir absent for `muja`; daemon runs as user `ollama`) | **not recorded** | `du -sh`, `find ~/.ollama/models/manifests` | served models confirmed via `/api/tags`, paths not recorded |
| `/home/muja` (maxdepth 6 weight search) | 80 files returned, capped by `head -n 80` and dominated by CV `.pt` files (largest `sam3.pt`, 3,450,062,241 B) | **not recorded** | `find "$HOME" -maxdepth 6 -type f \( -name '*.gguf' -o -name '*.safetensors' -o -name '*.awq' -o -name '*.bin' -o -name '*.pt' -o -name '*.onnx' \) -printf '%s %p\n' \| sort -nr \| head -n 80` | search cap + symlink traversal gap |
| **Total** | **4 locations checked; 35G + 15G measured, 2 not recorded** | **0 exact LLM weight files named** | **same commands** | **1/10 inventory fields not recorded** |

**Cause of the gap and exact follow-up needed (no credential is missing — this is a query defect, not `blocked`):** the single batched command used `find -type f` with filename extensions and `head -n 80`, whereas Hugging Face Hub stores blobs by SHA under `models--<org>--<repo>/blobs/` and links them from `snapshots/` (`find -L ... -name '*.safetensors'` or `ls -la ~/.cache/huggingface/hub` is required). One later read-only SSH command, `find -L ~/.cache/huggingface/hub -maxdepth 5 -type f \( -name '*.safetensors' -o -name 'config.json' \) -printf '%s %p\n' | sort -nr | head -n 60`, will name the exact files. **Not executed here to keep the one-connection budget.**

**Discrepancy note:** the goal refers to "current Qwen-Coder-35B setup", while the observed launcher and `CONTEXT.md` line 112 / `docs/archive/FINAL_STATUS.md` line 34 name **`Qwen2.5-Coder-32B-Instruct-AWQ`**. No "35B" string appears in `docs/`. Whether a 35B model exists in the 35G HF cache is **[not recorded]**; do not assume either way.

---

## 6. Preliminary single-GPU fit (assumption to verify later)

*Column definitions:* `Params` = nominal parameter count for the class; `Weight GiB` derived by **[inferred]** rule `params × bits / 8 / 1024³` (1 B = 10⁹ params, 1 GiB = 2³⁰ bytes), **not a measured file size**; `Fits single GPU?` uses `Weight GiB + 2.0 GiB headroom ≤ 19.23 GiB` (measured free VRAM on GPU 3 = 19,689 MiB = 19.23 GiB, the freest ours-owned GPU at inventory time; GPU 1 free = 19,285 MiB = 18.83 GiB is the other ours-owned candidate).
*Headroom assumption to verify later:* **2.0 GiB** for KV cache, activations, CUDA graphs and runtime overhead at the launcher's `MAXLEN=8192`, `UTIL=0.85`. Not measured; must be confirmed by an actual single-GPU load before any serve decision.
*Ownership constraint [doc]:* GPU 0 and GPU 5 are `miraz`'s — excluded even though they are the freest cards.

**Table 6a — Fit by parameter class and quantization** (denominator = 8 configurations: 2 classes × 4 quantization levels)

| Class | Quant | Derived weight GiB | Weight + 2.0 GiB headroom | Fits GPU 3 free (19.23 GiB)? | Fits GPU 1 free (18.83 GiB)? | Source / rule |
|---|---|---:|---:|---|---|---|
| 32B (observed launcher class) | BF16 (16-bit) | 59.60 | 61.60 | No | No | [inferred] derivation |
| 32B | Q8 | 29.80 | 31.80 | No | No | [inferred] derivation |
| 32B | Q5 | 18.63 | 20.63 | No | No | [inferred] derivation |
| 32B | Q4 | 14.90 | 16.90 | Yes | Yes | [inferred] derivation |
| 35B (goal class) | BF16 (16-bit) | 65.19 | 67.19 | No | No | [inferred] derivation |
| 35B | Q8 | 32.59 | 34.59 | No | No | [inferred] derivation |
| 35B | Q5 | 20.37 | 22.37 | No | No | [inferred] derivation (alone > 20.00 GiB card total) |
| 35B | Q4 | 16.30 | 18.30 | Yes | Yes | [inferred] derivation |
| **Total** | **8 configs** | — | — | **2 fit / 6 do not** | **2 fit / 6 do not** | **[inferred arithmetic]** |

**Reconciliation with recorded AWQ measurement:** `docs/archive/FINAL_STATUS.md` line 89 **[doc]** records Qwen2.5-Coder-32B-AWQ weights at **18.16 GiB**, which with the same 2.0 GiB assumption gives **20.16 GiB > 19.23 GiB** — no KV-cache room on one 20 GiB card. That document's line 91 records `TP=1 OOMs — ValueError: No available memory for the cache blocks`, matching the derived result. Its working configuration (lines 94–103) is `TP=2` with `NCCL_P2P_DISABLE=1`, `NCCL_IB_DISABLE=1`, `PYTORCH_ALLOC_CONF=expandable_segments:True`, `--disable-custom-all-reduce`, `--quantization awq_marlin`; `--disable-custom-all-reduce` was required on Ada sm_89. **Any single-GPU serving plan therefore needs a smaller or more aggressively quantized model than the current 32B AWQ**, with the 2.0 GiB headroom verified by a real load.

*Decision vs correctness:* no candidate was kept/dropped in this read-only inventory, and no gold reference exists here; Table 6a reports physical fit only, not model quality or serving correctness.

---

## 7. Method and budget accounting

- **SSH connections used:** **1** (`muja@192.168.55.23`, key `~/.ssh/id_ed25519`, `BatchMode=yes`, `ConnectionAttempts=1`, one batched script via stdin to `bash -s`). No retries, no polling, no burst test. Credentials were present in `~/.ssh/config`; nothing was `blocked`.
- **HTTP requests:** 10 from Windows (`:9014/status` plus 9 probes), 9 `curl` calls from the host inside the same SSH command.
- **Remote writes:** none. All remote commands were reads (`hostname`, `whoami`, `date`, `uname`, `grep`, `lscpu`, `free`, `df`, `nvidia-smi`, `command -v`, `ls`, `find`, `du`, `ss`, `ps`, `curl`, `systemctl`, `tmux`, `grep` on launchers).
- **Local file written:** this document only. No secrets, passwords or container IPs are recorded.

# Quick Start — vLLM Verification (server: megabeast / 192.168.55.23)

> **⚠️ This file was wrong until 2026-11-07 and has been rewritten.**
>
> The previous version pointed at `scripts/launch_verification_server.sh`,
> `scripts/launch_coding_server.sh`, `source ~/.venv/bin/activate`, ports 8001/8002,
> and a dataset path on the server that the new design does not use. None of that was
> correct. It also recommended `pkill -f "vllm.entrypoints.api_server"` — do not run
> that.
>
> Status 2026-11-10: **Phase 0 telehandler is complete and reviewed** (verdict
> MARGINAL, provisional — `reports/phase0/telehandler/REPORT.md`). The server is
> currently STOPPED. A 2026-11-10 text-only capacity test verified context windows up
> to 131,072 tokens on GPUs 1,2 (`docs/verification/CONTEXT-WINDOW-FINDINGS.md`).
> No training has been started. Read `docs/handoffs/HANDOFF.md` before acting.

---

## 1. Connect

```bash
# WireGuard up first, then:
ssh muja@192.168.55.23
```

Port 22 has a per-connection limiter (~7 connections, then silent timeouts for minutes).
One attempt, then wait. See `docs/archive/FINAL_STATUS.md` for the analysis.

## 2. Start a model

The launchers live at the **root** of `~/auto-annotate`, not in `scripts/`:

```bash
GPUS=1,2 PORT=9013 MAXLEN=8192 bash ~/auto-annotate/launch_vl_only.sh   # Qwen3-VL-30B-A3B -> :9013
bash ~/auto-annotate/launch_coder_only.sh   # Qwen2.5-Coder-32B -> GPUs 2,3 -> :9412
```

Always pass `GPUS=1,2` — the launcher's bare default predates the GPU ownership rule.
`MAXLEN` sets `--max-model-len` (default 4096); verified working up to 131072, see
`docs/verification/CONTEXT-WINDOW-FINDINGS.md`.

Each launcher kills a previous instance **by port**, creates a tmux window in session
`auto-annotate`, and streams to a log. Model load takes several minutes.

GPU ownership on this box: **0 and 5 belong to `miraz` — never touch them.** 1–4 are ours.

## 3. Check it

```bash
curl -s http://127.0.0.1:9013/health
curl -s http://127.0.0.1:9013/v1/models
tmux list-windows -t auto-annotate
nvidia-smi --query-gpu=index,memory.used --format=csv
```

From Windows, no SSH needed:

```powershell
Invoke-WebRequest http://192.168.55.23:9013/v1/models -UseBasicParsing
```

Logs: `/tmp/vllm_verification.log`, `/tmp/vllm_coding.log`.

## 4. Test with real crops (local machine)

```powershell
# one crop of each label, strict prompt
python scripts\test_one_crop.py --auto

# 12-crop agreement probe (6 good + 6 bad)
python scripts\probe_batch.py
```

Both default to `http://192.168.55.23:9013/v1` and model `qwen3-vl-verification`.

> These two scripts **define the 6+6 crop set** used during prompt development
> (`sorted(glob('*.jpg'))[:6]` per label). Running them again does not add new
> information; it re-tests the same 12 crops.

## 5. Stop

```bash
tmux send-keys -t auto-annotate:verification C-c   # graceful
tmux kill-window  -t auto-annotate:verification    # if still alive
tmux kill-session -t auto-annotate                 # both models

# last resort, by port only:
pkill -f "port 9013"
```

Then confirm the memory is actually gone:

```bash
nvidia-smi --query-gpu=index,memory.used --format=csv
```

**Never** `pkill -f 'vllm serve'` inline over SSH — the remote wrapper's own command line
matches, so it kills your session. That is how the "authenticates then exits silently"
failures happened.

---

## 6. What a past run actually printed

The only saved run is the 20-crop probe in `verifications_test.json`:

| Fact | Value |
|---|---|
| Crops | 20 (17 good / 3 bad) |
| Agree with human label | **19 / 20 = 95.00 %** |
| Missing crops | 0 |
| Request / parse errors | 0 |
| The one disagreement | `20260907_010940__3391798__0.jpg`, human `good` → model `bad` |

That is a weak result, not a target: only 3 bad crops were tested and the error was in
the safe direction. See `docs/verification/FINDINGS.md` §4.

---

## 7. Server paths

| Path | What |
|---|---|
| `~/auto-annotate/launch_vl_only.sh` | VL launcher (root, not `scripts/`) |
| `~/auto-annotate/launch_coder_only.sh` | coder launcher |
| `~/auto-annotate/venv` | Python 3.12 + vLLM (14 GB — do not delete) |
| `~/auto-annotate/dataset/...` | **stale copy with labels (749 MB)** — slated for deletion, see `RUNBOOK.md` §6 |
| `/tmp/vllm_verification.log` | VL server log |

The new flow uploads **crops only** to `~/verify_jobs/<run_id>/`. Nothing else.

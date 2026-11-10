# Runbook — server, upload, cleanup

Commands only. No run has been executed for the new pipeline yet; anything marked
"planned" has never been run.

---

## 1. SSH rules (learned the hard way)

- Port 22 has a **per-connection limit**: roughly 7 connections succeed, then everything
  silently times out until the port sits idle for minutes.
- **One connection, then wait.** Never retry in a loop; each attempt refreshes the block.
- HTTP `:9013` / `:9412` are unaffected by the limiter.
- Never `pkill -f 'vllm serve'` over SSH — the remote wrapper's own command line matches
  and it kills the session. Kill by tmux window or by port.
- Long jobs go under `tmux` or `nohup` so a dropped SSH does not kill them.

---

## 2. Start / stop the models

Launchers live at the **root** of `~/auto-annotate` (not in `scripts/`).

### Start

```bash
ssh muja@192.168.55.23
cd ~/auto-annotate
bash ~/auto-annotate/launch_vl_only.sh      # Qwen3-VL  -> GPUs 0,1 -> :9013
bash ~/auto-annotate/launch_coder_only.sh   # coder     -> GPUs 2,3 -> :9412
```

Each launcher kills a previous instance **by port**, recreates its tmux window, and
streams to a log. Model load takes minutes.

### Check

```bash
curl -s http://127.0.0.1:9013/health
curl -s http://127.0.0.1:9013/v1/models
tmux list-sessions
tmux list-windows -t auto-annotate
nvidia-smi --query-gpu=index,memory.used --format=csv
```

From Windows (no SSH needed):

```powershell
Invoke-WebRequest http://192.168.55.23:9013/v1/models -UseBasicParsing
```

### Stop

```bash
tmux send-keys -t auto-annotate:verification C-c   # graceful
tmux kill-window  -t auto-annotate:verification    # if still alive
tmux kill-session -t auto-annotate                 # both models
pkill -f "port 9013"                               # last resort, by port only
```

Then confirm memory is actually released:

```bash
nvidia-smi --query-gpu=index,memory.used --format=csv
```

GPU ownership on this box:

| GPU | Owner | Note |
|---|---|---|
| 0 | `miraz` (346 MiB) | not ours — leave alone |
| 1–4 | free | ours when models run |
| 5 | `miraz` (7.2 GiB) | not ours — leave alone |

---

## 3. Logs

| Log | Path |
|---|---|
| Verification server | `/tmp/vllm_verification.log` |
| Coder server | `/tmp/vllm_coding.log` |
| Staged verification job (planned) | `~/verify_jobs/<run_id>/job.log` |

---

## 4. Upload flow (planned — not implemented)

1. Local: `python scripts/stage.py ...` → `runs/<run_id>/staging/` + `key.sealed.json`.
2. Local: `powershell scripts/send_staged.ps1 runs/<run_id>` — prints file count, archive
   size, server target, exact `scp` line, then **waits for Enter**.
3. One `scp` of a single `.tgz`, then one SSH to untar and start
   `nohup python3 staged_verify.py ... > job.log 2>&1 &`.
4. Poll progress by reading the log over a **single** SSH, or better: the script writes
   `predictions.jsonl` continuously, so one `scp` at the end is enough.
5. Download `predictions.jsonl`, run `python scripts/score.py ...` locally.

Never upload: `annotations.json`, `labels/`, `images/`, `key.sealed.json`.

---

## 5. Server job directory (planned)

```
~/verify_jobs/<run_id>/
  staging/<id>.jpg
  staged_verify.py
  predictions.jsonl
  job.log
```

No labels, no key. Delete the whole run dir when the predictions are downloaded:

```bash
rm -rf ~/verify_jobs/<run_id>
```

---

## 6. Server dataset copy — cleanup proposal

Current state (measured 2026-11-07):

```
~/auto-annotate/dataset/concrete_mixer_truck_all_all_20261103_172908/   749 MB
  annotations.json      <-- contains status: good/bad  (labels)
  crops/good/...
  crops/bad/...
  images/...            (large)
```

This copy is **not needed** for the new design: the verifier only needs crops, and the
labels must stay local.

Proposed (needs explicit confirmation before running):

```bash
# 1. confirm it is the copy, and see what would go
du -sh ~/auto-annotate/dataset
find  ~/auto-annotate/dataset -maxdepth 3 -name annotations.json

# 2. delete only the dataset copy
rm -rf ~/auto-annotate/dataset/concrete_mixer_truck_all_all_20261103_172908

# 3. confirm
ls -la ~/auto-annotate/dataset
```

Why it is safe: the originals live on Windows at
`G:\Project\Insite\Auto_annotate\Datasets\concrete_mixer_truck_all_all_20261103_172908\`
(moved into `Datasets/` on 2026-11-10).

Do **not** delete `~/auto-annotate/venv` (14 GB) — it holds vLLM and would take a long
time to rebuild.

---

## 7. Things that are already known to be wrong

- `QUICKSTART.md` refers to `scripts/launch_verification_server.sh` and port 8001/8002;
  both are stale. Use the root launchers and ports 9013 / 9412.
- `QUICKSTART.md` suggests `pkill -f "vllm.entrypoints.api_server"` — do not use it.
- `scripts/verify_crops.py` still has `MAX_SIDE = 1024` and the mixer-specific prompt.
  It is kept as the historical baseline, not as the new pipeline.

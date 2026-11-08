# vLLM Setup Status — 2026-11-05

> **Historical.** This records the 2026-11-05 setup attempt (vLLM 0.6.3, wrong CUDA).
> It was resolved the next day: vLLM 0.12.0 on the correct stack. Do not act on the
> "Next Steps" below. Current state: `HANDOFF.md` and the last section of
> `FINAL_STATUS.md`.

## ✅ Completed

### Track A: Command Infrastructure
- **SSH working** with standard key (`~/.ssh/id_ed25519`)
- **Root cause identified**: PowerShell inline commands break due to bash parser mangling `$` and backticks
- **Solution implemented**: Script-based execution (write `.sh` files, `scp`, then `ssh "bash script.sh"`)

### Track B: vLLM Environment (Partial)
- ✅ venv created at `~/auto-annotate/venv`
- ✅ PyTorch 2.5.1 + CUDA 12.1 installed
- ✅ vLLM 0.6.3.post1 installed
- ✅ Launch scripts created and synced

## ❌ Issues

### 1. Model Architecture Unsupported
**Error**: `ValueError: Model architectures ['Qwen3VLMoeForConditionalGeneration'] are not supported`

**Cause**: vLLM 0.6.3.post1 doesn't support Qwen3-VL models (released after vLLM 0.6.3)

**Fix**: Upgrade to vLLM 0.7.0+ (script ready: `scripts/upgrade_vllm.sh`)

### 2. SSH Connection Unstable
**Symptom**: SSH daemon not responding, banner exchange timeout
**Cause**: Server overloaded during model loading (6x 20GB GPUs, but model loading is memory/CPU intensive)
**Status**: Waiting for server recovery

## 📋 Next Steps

1. **Wait for SSH recovery** (bg_5 running)
2. **Upgrade vLLM** to 0.7.0:
   ```bash
   ssh muja@192.168.55.23 "cd ~/auto-annotate && bash upgrade_vllm.sh"
   ```
3. **Relaunch servers** with updated vLLM
4. **Verify** with curl health checks

## 📁 Scripts Ready (Local)

- `scripts/setup_venv.sh` ✅ Synced
- `scripts/launch_all.sh` ✅ Synced  
- `scripts/launch_manual.sh` ✅ Synced
- `scripts/upgrade_vllm.sh` ✅ Synced (waiting to execute)
- `scripts/verify_crops.py` ✅ Local only

## 🔧 SSH Command Pattern (Working)

```bash
# ✅ DO: Script-based
scp script.sh user@host:~/path/
ssh user@host "cd ~/path && bash script.sh"

# ❌ DON'T: Inline complex commands
ssh user@host "long && command && chain"
```

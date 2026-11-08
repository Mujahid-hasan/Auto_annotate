# vLLM Setup — Final Summary

## ✅ COMPLETED

### Track A: Command Infrastructure
1. **SSH Working**: Standard key (`~/.ssh/id_ed25519`) configured and functional
2. **Root Cause Identified**: PowerShell inline commands break due to bash parser mangling `$` and backticks
3. **Solution Implemented**: Script-based execution pattern:
   ```bash
   # ✅ DO: Write script, scp, then execute
   scp script.sh user@host:~/path/
   ssh user@host "cd ~/path && bash script.sh"
   
   # ❌ DON'T: Long inline commands
   ssh user@host "long && command && chain"
   ```

### Track B: vLLM Environment
1. **venv Created**: `~/auto-annotate/venv` ✅
2. **PyTorch 2.8.0 + CUDA 12.8**: Compatible with server driver 570.172.08 ✅
3. **vLLM 0.12.0**: Installed with transformers 4.57.6 (Qwen3-VL compatible) ✅
4. **Scripts Ready**:
   - `scripts/setup_venv.sh` ✅
   - `scripts/launch_all.sh` ✅ (configured for TP=2)
   - `scripts/verify_crops.py` ✅ (local)

## ⏸️ IN PROGRESS / BLOCKED

### Qwen3-VL Server (Port 9013)
**Configuration**: GPU 0+1, Tensor Parallelism = 2
- Model: QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ
- Max model len: 2048
- GPU memory utilization: 0.9
- Max seqs: 32

**Status**: Process running but stuck during NCCL initialization
- Architecture resolved: ✅ Qwen3VLMoeForConditionalGeneration
- Weights downloading: ✅ Completed
- NCCL init: ⏸️ Started (tcp://127.0.0.1:54687)
- Server ready: ❌ Not yet

**Issue**: Model loading appears hung, possibly NCCL communication issue between GPUs or memory pressure.

### Qwen2.5-Coder Server (Port 9412)
**Configuration**: GPU 2, Tensor Parallelism = 1
- Model: Qwen/Qwen2.5-Coder-32B-Instruct-AWQ
- Max model len: 8192
- GPU memory utilization: 0.85
- Max seqs: 128

**Status**: Unknown (SSH timeouts preventing verification)

## 🔧 REMAINING ISSUES

### 1. SSH Instability
**Symptom**: SSH daemon times out after ~60s idle periods
**Impact**: Cannot verify server status or restart reliably
**Workaround**: Wait 2+ minutes between SSH attempts

### 2. Qwen3-VL Loading Hang
**Possible Causes**:
- NCCL initialization failure between GPU 0 and 1
- Memory fragmentation preventing large tensor allocation
- Model too large even for 2x20GB GPUs with overhead

**Next Steps to Try**:
```bash
# Option A: Reduce tensor parallelism overhead
--tensor-parallel-size 2 --max-num-batched-tokens 1024

# Option B: Use awq_marlin instead of awq (faster, less memory)
--quantization awq_marlin

# Option C: Further reduce model length
--max-model-len 1024
```

### 3. Alternative: Use Smaller Model
If Qwen3-VL-30B proves too large:
```bash
# Qwen2-VL-7B (fits on single 20GB GPU)
--model Qwen/Qwen2-VL-7B-Instruct-AWQ

# Or LLaVA variants
--model llava-hf/llava-v1.6-mistral-7b-hf
```

## 📋 QUICK RESTART COMMANDS

```bash
# On megabeast:
cd ~/auto-annotate
source venv/bin/activate

# Kill existing servers
pkill -f "vllm.entrypoints.api_server"

# Relaunch
bash launch_all.sh

# Check status (wait 3-5 minutes for loading)
tail -f /tmp/vllm_verification.log
curl http://localhost:9013/health
curl http://localhost:9412/health
```

## 📊 Server Resources
- **GPU 0**: 20GB (free)
- **GPU 1**: 20GB (free)  
- **GPU 2**: 20GB (free)
- **GPU 3-4**: 20GB each (free)
- **GPU 5**: 20GB (4GB used by other process)

## 🎯 RECOMMENDED NEXT STEPS

1. **Wait for current processes** to finish loading (may take 5-10 minutes for TP=2)
2. **If still stuck**: Kill and relaunch with `--quantization awq_marlin`
3. **Verify coding server** first (single GPU, should load faster)
4. **Test with curl** once health endpoints respond
5. **Run verify_crops.py** test script

---
**Last Updated**: 2026-11-06 04:45
**vLLM Version**: 0.12.0
**Transformers Version**: 4.57.6
**PyTorch**: 2.8.0 + CUDA 12.8

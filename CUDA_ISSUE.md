# vLLM Setup — Critical Issue

## Problem: CUDA Version Mismatch

**Server GPU Driver:** 570.172.08 (CUDA 12.0)
**vLLM 0.33.0 requires:** CUDA 13 (PyTorch 2.14.0)

### Error
```
RuntimeError: The NVIDIA driver on your system is too old (found version 12080).
```

## Solutions

### Option 1: Upgrade Server Driver (Recommended)
Update NVIDIA driver on megabeast to CUDA 13 compatible version:
- Download from: https://www.nvidia.com/Download/index.aspx
- Required: Driver 550+ for CUDA 13
- Current: 570.172.08 (should support CUDA 12.x, not 13)

### Option 2: Use vLLM 0.11.0 - 0.12.0 (Temporary)
These versions support Qwen3-VL and work with CUDA 12:
```bash
pip install vllm==0.11.0
```

**Note:** vLLM 0.11.0 was the first version with Qwen3-VL support per official docs.

### Option 3: Use Alternative Model
Use a model that vLLM 0.7.0 supports:
- Qwen2-VL (older, but supported)
- LLaVA models

## Next Steps
1. Decide: driver upgrade or vLLM downgrade
2. If downgrade: `pip install vllm==0.11.0`
3. Relaunch servers

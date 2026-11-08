# vLLM Verification Experiment

> **Historical (2026-11-04).** The commands below use stale paths (`scripts/setup_vllm.sh`,
> `~/.venv`, ports 8001/8002) and a `pkill -f "vllm.entrypoints.api_server"` that should
> not be run. The success criteria and the review-queue idea are still worth reading.
> Current plan: `HANDOFF.md`, `docs/verification/DESIGN.md`.

**Goal:** Validate Qwen3-VL-30B can verify construction vehicle crops with >90% accuracy vs human baseline.

---

## Setup (One-Time)

### 1. Connect to megabeast

```bash
# Connect WireGuard first, then:
ssh muja@192.168.55.23
```

### 2. Install vLLM

```bash
# On megabeast
cd ~/auto-annotate
bash scripts/setup_vllm.sh
```

This installs:
- vLLM in `~/.venv`
- Dependencies (torchvision, pillow, transformers)
- Model downloads happen on first launch

### 3. Launch Servers

**Terminal 1 (Verification - GPU 1):**
```bash
source ~/.venv/bin/activate
bash scripts/launch_verification_server.sh
```

**Terminal 2 (Coding - GPU 2):**
```bash
source ~/.venv/bin/activate
bash scripts/launch_coding_server.sh
```

### 4. Verify Servers Running

```bash
# Test verification endpoint
curl http://localhost:8001/v1/models

# Test coding endpoint
curl http://localhost:8002/v1/models
```

Expected output:
```json
{"object":"list","data":[{"id":"qwen3-vl-verification",...}]}
```

---

## Run Experiment

### Option A: Test on Subset (Recommended First)

```bash
# On megabeast, from auto-annotate directory
source ~/.venv/bin/activate

python scripts/verify_crops.py \
  --annotations dataset/concrete_mixer_truck_all_all_20261103_172908/annotations.json \
  --crops-dir dataset/concrete_mixer_truck_all_all_20261103_172908/crops \
  --vllm-url http://localhost:8001/v1 \
  --model qwen3-vl-verification \
  --limit 50 \
  --classes concrete_mixer_truck \
  --output verifications_test.json
```

### Option B: Full Dataset

```bash
python scripts/verify_crops.py \
  --annotations dataset/concrete_mixer_truck_all_all_20261103_172908/annotations.json \
  --crops-dir dataset/concrete_mixer_truck_all_all_20261103_172908/crops \
  --vllm-url http://localhost:8001/v1 \
  --model qwen3-vl-verification \
  --classes concrete_mixer_truck \
  --output verifications_full.json
```

---

## Results

Output file (`verifications_test.json`) contains:

```json
[
  {
    "crop_key": "dump|...|concrete_mixer_truck|...jpg|...#0",
    "success": true,
    "error": null,
    "prediction": {
      "validity": "good",
      "predicted_class": "concrete_mixer_truck",
      "confidence": 0.95,
      "reason": "Clear view of concrete mixer truck with rotating drum"
    },
    "baseline": {
      "status": "good",
      "class": "concrete_mixer_truck",
      ...
    }
  }
]
```

Console output shows accuracy metrics:

```
=== Accuracy Report ===
Total crops: 50
Parse errors: 2
Validity accuracy (good/bad): 94.12%
Class accuracy: 88.24%
Overall agreement rate: 94.12%

✅ Target achieved: >90% accuracy!
```

---

## Success Criteria

| Metric | Target | Meaning |
|--------|--------|---------|
| **Validity accuracy** | >90% | Qwen3-VL agrees with human good/bad labels |
| **Class accuracy** | >85% | Qwen3-VL predicts correct vehicle class |
| **Parse errors** | <5% | JSON responses are well-formed |

If all met: **Proceed to full deployment**  
If not met: **Analyze failures, adjust prompts, or try larger model**

---

## Troubleshooting

### vLLM won't start

```bash
# Check GPU availability
nvidia-smi

# Check if port is free
netstat -tlnp | grep 8001

# Kill existing server
pkill -f "vllm.entrypoints.api_server"
```

### Out of memory

```bash
# Reduce GPU memory utilization in launch script
--gpu-memory-utilization 0.8
```

### Slow inference

- Expected: ~2-5 seconds per crop on single GPU
- Batch processing: Modify script to send multiple crops in parallel
- Quantization: Ensure using 4-bit AWQ model

### Parse errors

- Check Qwen3-VL output format
- Adjust prompt to enforce JSON structure
- Add fallback parsing logic

---

## Next Steps (After Validation)

1. **Scale to full dataset** - Run on all crops
2. **Add 21 classes** - Update `--classes` list
3. **Human review loop** - Route uncertain cases (<0.8 confidence) to manual review
4. **Retrain pipeline** - Use verified crops to fine-tune YOLO models
5. **Deploy to production** - Run vLLM as systemd service

---

## Model Comparison (Optional)

If Qwen3-VL-30B underperforms, test alternatives:

```bash
# Qwen2.5-VL-7B (faster, smaller)
--model Qwen/Qwen2.5-VL-7B-Instruct

# LLaVA-NeXT-34B (similar size)
--model llava-hf/llava-v1.6-34b-hf

# InternVL2-26B (industrial images)
--model OpenGVLab/InternVL2-26B
```

---

## Using Qwen2.5-Coder for Coding

Once launched on GPU 2 (port 8002), use with any OpenAI-compatible client:

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8002/v1",
    api_key="not-needed"
)

response = client.chat.completions.create(
    model="qwen2.5-coder",
    messages=[
        {"role": "user", "content": "Write a Python function to..."}
    ]
)
```

Or configure in your IDE (Cursor, VS Code with Continue.dev, etc.).
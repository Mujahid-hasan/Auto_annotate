#!/bin/bash
# Manual launch of vLLM servers - direct execution for debugging

set -e

VENV_DIR="$HOME/auto-annotate/venv"

echo "=== Manual vLLM Launch ==="
echo "Venv: $VENV_DIR"

# Check venv exists
if [ ! -d "$VENV_DIR" ]; then
    echo "ERROR: Venv not found at $VENV_DIR"
    exit 1
fi

# Test activation
echo "Testing venv..."
source $VENV_DIR/bin/activate
which python

# Launch verification server in background
echo "Starting verification server (GPU 1, Port 9013)..."
CUDA_VISIBLE_DEVICES=1 python -m vllm.entrypoints.api_server \
  --model QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ \
  --quantization awq \
  --tensor-parallel-size 1 \
  --port 9013 \
  --host 0.0.0.0 \
  --max-model-len 4096 \
  --gpu-memory-utilization 0.85 \
  --enforce-eager \
  --served-model-name qwen3-vl-verification \
  > /tmp/vllm_verification.log 2>&1 &
VERIF_PID=$!
echo "Verification server PID: $VERIF_PID"

# Launch coding server in background
echo "Starting coding server (GPU 2, Port 9412)..."
CUDA_VISIBLE_DEVICES=2 python -m vllm.entrypoints.api_server \
  --model Qwen/Qwen2.5-Coder-32B-Instruct-AWQ \
  --quantization awq \
  --tensor-parallel-size 1 \
  --port 9412 \
  --host 0.0.0.0 \
  --max-model-len 8192 \
  --gpu-memory-utilization 0.85 \
  --enforce-eager \
  --served-model-name qwen2.5-coder \
  > /tmp/vllm_coding.log 2>&1 &
CODING_PID=$!
echo "Coding server PID: $CODING_PID"

echo ""
echo "Servers starting..."
echo "Logs: /tmp/vllm_verification.log, /tmp/vllm_coding.log"
echo "Check with: ps aux | grep vllm"

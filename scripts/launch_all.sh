#!/bin/bash
# Launch both vLLM servers for crop verification and coding assistance
# Updated for vLLM 0.11.0 with CUDA 12.8

set -e

SESSION="auto-annotate"
VENV_DIR="$HOME/auto-annotate/venv"

echo "=== Launching vLLM Servers (v0.11.0, CUDA 12.8) ==="
echo "Venv: $VENV_DIR"

# Kill existing vLLM processes
echo "Stopping existing vLLM processes..."
pkill -f "vllm.entrypoints.api_server" || true
sleep 2

# Create tmux session if not exists
if ! tmux has-session -t $SESSION 2>/dev/null; then
    echo "Creating tmux session '$SESSION'..."
    tmux new-session -d -s $SESSION
fi

# ============ Verification Server (GPU 1) ============
WINDOW="verification"
tmux kill-window -t $SESSION:$WINDOW 2>/dev/null || true

echo "Launching Qwen3-VL on GPU 1 (Port 9013)..."
tmux new-window -t $SESSION -n $WINDOW "
source $VENV_DIR/bin/activate && \\
export OMP_NUM_THREADS=1 && \\
CUDA_VISIBLE_DEVICES=0,1 vllm serve QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ \\
  --quantization awq_marlin \\
  --tensor-parallel-size 2 \\
  --port 9013 \\
  --host 0.0.0.0 \\
  --max-model-len 2048 \\
  --gpu-memory-utilization 0.85 \\
  --max-num-seqs 32 \\
  --limit-mm-per-prompt.video 0 \\
  --served-model-name qwen3-vl-verification \\
  2>&1 | tee /tmp/vllm_verification.log
"

# Wait for verification server to stabilize before starting coding server
echo "Waiting 30s for verification server to stabilize..."
sleep 30

# ============ Coding Server (GPU 2) ============
WINDOW="coding"
tmux kill-window -t $SESSION:$WINDOW 2>/dev/null || true

echo "Launching Qwen2.5-Coder on GPU 2 (Port 9412)..."
tmux new-window -t $SESSION -n $WINDOW "
source $VENV_DIR/bin/activate && \\
CUDA_VISIBLE_DEVICES=2 vllm serve Qwen/Qwen2.5-Coder-32B-Instruct-AWQ \\
  --quantization awq \\
  --tensor-parallel-size 1 \\
  --port 9412 \\
  --host 0.0.0.0 \\
  --max-model-len 8192 \\
  --gpu-memory-utilization 0.85 \\
  --max-num-seqs 128 \\
  --served-model-name qwen2.5-coder \\
  2>&1 | tee /tmp/vllm_coding.log
"

echo ""
echo "✅ Both servers launched!"
echo "Logs: /tmp/vllm_verification.log, /tmp/vllm_coding.log"
echo "Attach with: tmux attach -t $SESSION"

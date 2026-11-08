#!/bin/bash
# Launch Qwen3-VL-30B-A3B-Instruct on GPU 1 for crop verification
# Runs inside tmux session 'auto-annotate'

set -e

SESSION="auto-annotate"
WINDOW="verification"

# Check if tmux session exists
if ! tmux has-session -t $SESSION 2>/dev/null; then
    echo "Creating tmux session '$SESSION'..."
    tmux new-session -d -s $SESSION
fi

# Kill existing window if it exists
tmux kill-window -t $SESSION:$WINDOW 2>/dev/null || true

echo "=== Launching Qwen3-VL Verification Server ==="
echo "Session: $SESSION, Window: $WINDOW"
echo "GPU: 1 (20GB)"
echo "Model: Qwen3-VL-30B-A3B-Instruct (4-bit AWQ)"
echo "Port: 9013"

# Create new window with the server
tmux new-window -t $SESSION -n $WINDOW "
source \$HOME/.venv/bin/activate && \\
CUDA_VISIBLE_DEVICES=1 python -m vllm.entrypoints.api_server \\
  --model Qwen/Qwen3-VL-30B-A3B-Instruct-AWQ \\
  --quantization awq \\
  --tensor-parallel-size 1 \\
  --port 9013 \\
  --host 0.0.0.0 \\
  --max-model-len 4096 \\
  --gpu-memory-utilization 0.85 \\
  --enforce-eager \\
  --served-model-name qwen3-vl-verification
"

echo "✅ Server launched in tmux session '$SESSION', window '$WINDOW'"
echo "Attach with: tmux attach -t $SESSION:$WINDOW"
echo "Or switch to it: tmux select-window -t $SESSION:$WINDOW"

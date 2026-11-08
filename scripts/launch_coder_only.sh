#!/bin/bash
# Launch ONLY the coder server for OpenCode local-model use.
# Overridable via env vars:
#   MODEL  (default Qwen/Qwen2.5-Coder-32B-Instruct-AWQ)
#   GPUS   (default 2,3)   TP follows the number of GPUs listed
#   PORT   (default 9412)
#   MAXLEN (default 8192)
#   NAME   (default qwen2.5-coder)
#   UTIL   (default 0.85)
#
# Usage:
#   bash launch_coder_only.sh
#   MODEL=Qwen/Qwen2.5-Coder-14B-Instruct-AWQ GPUS=2 MAXLEN=8192 bash launch_coder_only.sh

SESSION="auto-annotate"
WINDOW="coding"
VENV_DIR="$HOME/auto-annotate/venv"

MODEL="${MODEL:-Qwen/Qwen2.5-Coder-32B-Instruct-AWQ}"
GPUS="${GPUS:-2,3}"
PORT="${PORT:-9412}"
MAXLEN="${MAXLEN:-8192}"
NAME="${NAME:-qwen2.5-coder}"
UTIL="${UTIL:-0.85}"
MAXSEQS="${MAXSEQS:-64}"

# tensor-parallel-size = number of GPUs in the list
TP=$(echo "$GPUS" | awk -F',' '{print NF}')

if [ ! -d "$VENV_DIR" ]; then
  echo "ERROR: venv not found at $VENV_DIR"
  exit 1
fi

# Kill only a previous instance of THIS port
pkill -f "port $PORT" 2>/dev/null || true
tmux kill-window -t "$SESSION:$WINDOW" 2>/dev/null || true
sleep 2

if ! tmux has-session -t "$SESSION" 2>/dev/null; then
  tmux new-session -d -s "$SESSION"
fi

echo "Model : $MODEL"
echo "GPUs  : $GPUS (tp=$TP)"
echo "Port  : $PORT  maxlen=$MAXLEN  util=$UTIL  seqs=$MAXSEQS"
echo "Name  : $NAME"

# Build a single-line command (avoids backslash-continuation pitfalls).
CMD="source $VENV_DIR/bin/activate && export PYTORCH_ALLOC_CONF=expandable_segments:True && "
CMD+="CUDA_VISIBLE_DEVICES=$GPUS vllm serve $MODEL "
CMD+="--quantization awq_marlin --tensor-parallel-size $TP "
CMD+="--port $PORT --host 0.0.0.0 "
CMD+="--max-model-len $MAXLEN --gpu-memory-utilization $UTIL --max-num-seqs $MAXSEQS "
CMD+="--served-model-name $NAME"

if [ "$TP" -gt 1 ]; then
  # Multi-GPU on Ada workstation cards: avoid P2P, and disable custom all-reduce
  # (custom all-reduce deadlocks at graph registration when P2P is disabled).
  CMD+=" --disable-custom-all-reduce"
  printf -v PREFIX 'export NCCL_P2P_DISABLE=1 && export NCCL_IB_DISABLE=1 && export OMP_NUM_THREADS=8 && '
  CMD="$PREFIX$CMD"
fi

echo "Command: $CMD"
tmux new-window -t "$SESSION" -n "$WINDOW" "$CMD 2>&1 | tee /tmp/vllm_coding.log"
echo "Started. Log: /tmp/vllm_coding.log"
echo "Health: curl http://127.0.0.1:$PORT/health"

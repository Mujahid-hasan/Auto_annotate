#!/bin/bash
# Launch ONLY the Qwen3-VL verification server (default GPUs 0,1 / port 9013).
# Same proven flags as the coder launcher:
#   - tensor parallel across 2 GPUs
#   - --disable-custom-all-reduce  (required: deadlocks otherwise on Ada sm_89)
#   - NCCL P2P/IB disabled
#
# Usage:
#   bash launch_vl_only.sh
#   GPUS=0,1 PORT=9013 MAXLEN=4096 bash launch_vl_only.sh

SESSION="auto-annotate"
WINDOW="verification"
VENV_DIR="$HOME/auto-annotate/venv"

MODEL="${MODEL:-QuantTrio/Qwen3-VL-30B-A3B-Instruct-AWQ}"
GPUS="${GPUS:-0,1}"
PORT="${PORT:-9013}"
MAXLEN="${MAXLEN:-4096}"
NAME="${NAME:-qwen3-vl-verification}"
UTIL="${UTIL:-0.85}"
MAXSEQS="${MAXSEQS:-32}"
LOG="${LOG:-/tmp/vllm_verification.log}"

TP=$(echo "$GPUS" | awk -F',' '{print NF}')

if [ ! -d "$VENV_DIR" ]; then
  echo "ERROR: venv not found at $VENV_DIR"
  exit 1
fi

pkill -f "port $PORT" 2>/dev/null || true
tmux kill-window -t "$SESSION:$WINDOW" 2>/dev/null || true
sleep 2

if ! tmux has-session -t "$SESSION" 2>/dev/null; then
  tmux new-session -d -s "$SESSION"
fi

echo "Model : $MODEL"
echo "GPUs  : $GPUS (tp=$TP)"
echo "Port  : $PORT  maxlen=$MAXLEN  util=$UTIL  seqs=$MAXSEQS"

CMD="source $VENV_DIR/bin/activate && export PYTORCH_ALLOC_CONF=expandable_segments:True && "
CMD+="CUDA_VISIBLE_DEVICES=$GPUS vllm serve $MODEL "
CMD+="--quantization awq_marlin --tensor-parallel-size $TP "
CMD+="--port $PORT --host 0.0.0.0 "
CMD+="--max-model-len $MAXLEN --gpu-memory-utilization $UTIL --max-num-seqs $MAXSEQS "
CMD+="--limit-mm-per-prompt '{\"video\":0}' "
CMD+="--served-model-name $NAME"

if [ "$TP" -gt 1 ]; then
  CMD+=" --disable-custom-all-reduce"
  printf -v PREFIX 'export NCCL_P2P_DISABLE=1 && export NCCL_IB_DISABLE=1 && export OMP_NUM_THREADS=8 && '
  CMD="$PREFIX$CMD"
fi

echo "Command: $CMD"
tmux new-window -t "$SESSION" -n "$WINDOW" "$CMD 2>&1 | tee $LOG"
echo "Started. Log: $LOG"
echo "Health: curl http://127.0.0.1:$PORT/health"

#!/bin/bash
# One-shot: report GPU state, then launch the Qwen3-VL server sized for
# whole-frame grounding (16,384 image tokens + prompt + output).
# Runs on the megabeast. Prints everything so one SSH round trip suffices.

echo "=== GPU STATE ==="
nvidia-smi --query-gpu=index,name,memory.used,memory.total --format=csv,noheader
echo
echo "=== DISK ==="
df -h / | tail -1

GPUS="1,2"
for g in ${GPUS//,/ }; do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i $g)
  if [ "$used" -gt 2000 ]; then
    echo "ABORT: GPU $g busy (${used} MiB used) - pick different GPUs"
    exit 1
  fi
done
echo "GPUs $GPUS look free"

MAXLEN="${MAXLEN:-65536}"
echo
echo "=== LAUNCHING (maxlen=$MAXLEN, port=9013) ==="
GPUS=$GPUS PORT=9013 MAXLEN=$MAXLEN bash ~/auto-annotate/launch_vl_only.sh
echo
echo "=== done; poll http://127.0.0.1:9013/health ==="

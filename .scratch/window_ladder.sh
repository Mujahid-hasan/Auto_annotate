#!/bin/bash
# Context-window ceiling ladder: launch, health-check, proof request, next size.
# Stops at first failure, then shuts the server down and records GPU state.
LOG=/tmp/window_ladder.log
: > "$LOG"
echo "LADDER START $(date -Is)" >> "$LOG"
LAST_OK=none
for LEN in 32768 65536 131072 262144; do
  echo "=== LEN $LEN ===" >> "$LOG"
  GPUS=1,2 PORT=9013 MAXLEN=$LEN bash ~/auto-annotate/launch_vl_only.sh >> "$LOG" 2>&1
  UP=0
  for i in $(seq 1 36); do
    if curl -s -m 3 http://127.0.0.1:9013/health >/dev/null 2>&1; then UP=1; break; fi
    DEAD=$(tmux list-panes -t auto-annotate:verification -F '#{pane_dead}' 2>/dev/null)
    if [ "$DEAD" = "1" ]; then break; fi
    sleep 10
  done
  if [ "$UP" != "1" ]; then
    echo "RESULT $LEN STARTUP_FAILED" >> "$LOG"
    grep -iE "error|valueerror|memory" /tmp/vllm_verification.log | tail -5 >> "$LOG"
    break
  fi
  echo "RESULT $LEN STARTUP_OK" >> "$LOG"
  LEN=$LEN ~/auto-annotate/venv/bin/python - >> "$LOG" 2>&1 <<'PY'
import os, time, httpx
length = int(os.environ['LEN'])
reps = length // 10 - 60
prompt = ('The quick brown fox jumps over the lazy dog. ' * reps) + 'Ignore the text above. Reply with exactly: WINDOW OK'
t0 = time.time()
try:
    r = httpx.post('http://127.0.0.1:9013/v1/chat/completions',
                   json={'model': 'qwen3-vl-verification',
                         'messages': [{'role': 'user', 'content': prompt}],
                         'max_tokens': 20, 'temperature': 0}, timeout=600)
    d = r.json()
    dt = time.time() - t0
    if 'choices' in d:
        print(f"RESULT {length} PROOF_OK tokens={d['usage']['prompt_tokens']} seconds={dt:.1f} reply={d['choices'][0]['message']['content']!r}")
    else:
        print(f"RESULT {length} PROOF_FAILED {str(d)[:300]}")
        raise SystemExit(1)
except SystemExit:
    raise
except Exception as e:
    print(f"RESULT {length} PROOF_FAILED {e}")
    raise SystemExit(1)
PY
  if [ $? -ne 0 ]; then break; fi
  LAST_OK=$LEN
done
echo "LAST_OK $LAST_OK" >> "$LOG"
tmux send-keys -t auto-annotate:verification C-c 2>/dev/null
sleep 8
tmux kill-window -t auto-annotate:verification 2>/dev/null
sleep 3
nvidia-smi --query-gpu=index,memory.used --format=csv >> "$LOG"
echo "LADDER DONE $(date -Is)" >> "$LOG"
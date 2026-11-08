#!/bin/bash
# Smoke-test any local vLLM endpoint.
#   PORT=9412 MODEL=qwen2.5-coder PROMPT="..." bash test_coder.sh
PORT="${PORT:-9412}"
MODEL="${MODEL:-qwen2.5-coder}"
PROMPT="${PROMPT:-Write a Python one-liner that reverses a string. Reply with only the code.}"
BASE="http://127.0.0.1:$PORT"

echo "=== $BASE /v1/models ==="
curl -s "$BASE/v1/models" | head -c 300
echo
echo "=== chat completion (model=$MODEL) ==="
python3 - "$MODEL" "$PROMPT" > /tmp/_req.json <<'PY'
import json, sys
model, prompt = sys.argv[1], sys.argv[2]
print(json.dumps({
    "model": model,
    "messages": [{"role": "user", "content": prompt}],
    "max_tokens": 64,
    "temperature": 0,
}))
PY
curl -s -m 180 "$BASE/v1/chat/completions" \
  -H "Content-Type: application/json" -d @/tmp/_req.json \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["choices"][0]["message"]["content"]) if "choices" in d else print(d)'
echo

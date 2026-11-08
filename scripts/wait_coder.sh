#!/bin/bash
# Wait for the coding server to become healthy
for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:9412/health 2>/dev/null || echo 000)
  echo "attempt $i: /health -> $code"
  if [ "$code" = "200" ]; then
    echo "=== READY ==="
    curl -s http://127.0.0.1:9412/v1/models
    echo
    exit 0
  fi
  sleep 10
done
echo "=== TIMEOUT - last 30 log lines ==="
tail -30 /tmp/vllm_coding.log
exit 1

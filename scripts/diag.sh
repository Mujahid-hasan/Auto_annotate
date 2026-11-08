#!/bin/bash
echo "=== load average ==="
cat /proc/loadavg
echo "=== CPU count ==="
nproc
echo "=== vllm logs ==="
ls -la /tmp/vllm_*.log 2>/dev/null || echo "(no logs found)"
for f in /tmp/vllm_verification.log /tmp/vllm_coding.log; do
  if [ -f "$f" ]; then
    echo "--- $f ($(wc -l < "$f") lines) ---"
    tail -15 "$f"
  fi
done
echo "=== sshd auth failures recent ==="
sudo journalctl -u ssh --since '24 hours ago' --no-pager 2>/dev/null | grep -iE 'timeout|error|refus|disconnect' | tail -15 || echo "(no journal access or no matches)"
echo "=== firewall (nft) ==="
sudo nft list ruleset 2>/dev/null | head -20 || echo "(no nft access)"

#!/bin/bash
echo "=== HF cache: Qwen coder ==="
ls -d ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-32B-Instruct-AWQ 2>/dev/null && du -sh ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-32B-Instruct-AWQ 2>/dev/null || echo "NOT CACHED"
echo "=== HF cache: Qwen3-VL ==="
ls -d ~/.cache/huggingface/hub/models--QuantTrio--Qwen3-VL-30B-A3B-Instruct-AWQ 2>/dev/null && du -sh ~/.cache/huggingface/hub/models--QuantTrio--Qwen3-VL-30B-A3B-Instruct-AWQ 2>/dev/null || echo "NOT CACHED"
echo "=== All cached models ==="
ls ~/.cache/huggingface/hub 2>/dev/null | grep models-- | head -20
echo "=== Disk free ==="
df -h ~ | tail -1
echo "=== venv python ==="
ls -l ~/auto-annotate/venv/bin/python 2>/dev/null || echo "VENV MISSING"
echo "=== tmux sessions ==="
tmux ls 2>/dev/null || echo "no tmux sessions"

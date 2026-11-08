#!/bin/bash
# Upgrade vLLM to 0.11.0+ for Qwen3-VL support

set -e

VENV_DIR="$HOME/auto-annotate/venv"

echo "=== Upgrading vLLM to 0.11.0+ ==="
echo "Venv: $VENV_DIR"

# Kill existing vLLM processes
echo "Stopping existing vLLM processes..."
pkill -f "vllm.entrypoints.api_server" || true

# Activate venv
source $VENV_DIR/bin/activate

# Upgrade to latest vLLM
echo "Upgrading vLLM to latest (0.11.0+)..."
pip install --upgrade vllm

echo "=== Upgrade Complete ==="
python -c "import vllm; print(f'vLLM version: {vllm.__version__}')"
#!/bin/bash
# Upgrade vLLM to support Qwen3 models

set -e

VENV_DIR="$HOME/auto-annotate/venv"

echo "=== Upgrading vLLM ==="
echo "Venv: $VENV_DIR"

# Kill existing vLLM processes
echo "Stopping existing vLLM processes..."
pkill -f "vllm.entrypoints.api_server" || true

# Activate venv
source $VENV_DIR/bin/activate

# Upgrade vLLM to latest version that supports Qwen3
echo "Upgrading vLLM to 0.7.0..."
pip install --upgrade vllm==0.7.0

echo "=== Upgrade Complete ==="
echo "Check version:"
python -c "import vllm; print(f'vLLM version: {vllm.__version__}')"

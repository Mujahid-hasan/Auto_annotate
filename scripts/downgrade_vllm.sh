#!/bin/bash
# Downgrade vLLM to 0.11.0 for CUDA 12 compatibility

set -e

VENV_DIR="$HOME/auto-annotate/venv"

echo "=== Downgrading vLLM to 0.11.0 (CUDA 12 compatible) ==="
echo "Venv: $VENV_DIR"

# Kill existing vLLM processes
echo "Stopping existing vLLM processes..."
pkill -f "vllm.entrypoints.api_server" || true

# Activate venv
source $VENV_DIR/bin/activate

# Downgrade to vLLM 0.11.0 - use default index (not CUDA-specific)
echo "Installing vLLM 0.11.0..."
pip install vllm==0.11.0

echo "=== Downgrade Complete ==="
python -c "import vllm; print(f'vLLM version: {vllm.__version__}')"
python -c "import torch; print(f'PyTorch: {torch.__version__}, CUDA: {torch.version.cuda}')"
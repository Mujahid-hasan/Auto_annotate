#!/bin/bash
# vLLM Setup for Auto-Annotate Verification System
# Run on megabeast (192.168.55.23) after connecting WireGuard

set -e

echo "=== vLLM Setup Script ==="
echo "GPU 1: Qwen3-VL-30B-A3B-Instruct (verification)"
echo "GPU 2: Qwen2.5-Coder-32B (coding assistance)"

# Check Python environment
if [ ! -d "$HOME/.venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv $HOME/.venv
fi

source $HOME/.venv/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install vLLM (with CUDA support)
echo "Installing vLLM..."
pip install vllm

# Install OpenAI compatibility (included in vLLM)
# Install additional deps for Qwen3-VL
echo "Installing vision dependencies..."
pip install torchvision pillow transformers

# Download Qwen3-VL-30B-A3B-Instruct (4-bit AWQ)
echo "Downloading Qwen3-VL-30B-A3B-Instruct (4-bit)..."
# Note: Model will be cached in ~/.cache/huggingface
# Download happens on first vLLM launch

# Download Qwen2.5-Coder-32B (4-bit AWQ)
echo "Downloading Qwen2.5-Coder-32B-Instruct (4-bit)..."

echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "1. Launch Qwen3-VL on GPU 1:"
echo "   CUDA_VISIBLE_DEVICES=1 python -m vllm.entrypoints.api_server \\"
echo "     --model Qwen/Qwen3-VL-30B-A3B-Instruct-AWQ \\"
echo "     --port 8001 \\"
echo "     --quantization awq"
echo ""
echo "2. Launch Qwen2.5-Coder on GPU 2:"
echo "   CUDA_VISIBLE_DEVICES=2 python -m vllm.entrypoints.api_server \\"
echo "     --model Qwen/Qwen2.5-Coder-32B-Instruct-AWQ \\"
echo "     --port 8002 \\"
echo "     --quantization awq"
echo ""
echo "3. Test endpoints:"
echo "   curl http://localhost:8001/v1/models"
echo "   curl http://localhost:8002/v1/models"

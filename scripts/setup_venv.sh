#!/bin/bash
set -e

echo "=== Setting up vLLM Environment ==="

# Navigate to auto-annotate directory
cd ~/auto-annotate || { echo "auto-annotate dir not found"; exit 1; }

# Remove old venv if exists
if [ -d "venv" ]; then
    echo "Removing old venv..."
    rm -rf venv
fi

# Create fresh venv
echo "Creating venv..."
python3 -m venv venv
source venv/bin/activate

# Install PyTorch with CUDA 12.1 support
echo "Installing PyTorch (CUDA 12.1)..."
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121

# Verify CUDA
echo "Verifying CUDA..."
python -c "import torch; print(f'CUDA available: {torch.cuda.is_available()}'); print(f'GPUs: {torch.cuda.device_count()}')"

# Install vLLM
echo "Installing vLLM 0.6.3.post1..."
pip install vllm==0.6.3.post1

echo "=== Setup Complete ==="
echo "Activate with: source venv/bin/activate"
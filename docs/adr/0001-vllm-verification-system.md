# vLLM-Based Verification System

We will use vLLM to host Qwen3-VL-30B-A3B-Instruct for automated crop verification, with the goal of achieving >90% accuracy against human baseline labels while minimizing manual review.

## Considered Options

- **vLLM with Qwen3-VL-30B** (selected)
- API-based verification (GPT-4o, Claude)
- Manual verification only
- Traditional classifier (ResNet, EfficientNet)

## Decision Details

**GPU Allocation:**
- GPU 1: Qwen3-VL-30B-A3B-Instruct (verification)
- GPU 2: Qwen2.5-Coder-32B (coding assistance)
- Quantization: 4-bit AWQ/GPTQ (~18GB VRAM per model)

**Rationale:**
- Local inference keeps data on-premises
- 30B model capacity needed for 21-class vehicle verification with subtle distinctions
- vLLM provides OpenAI-compatible API for easy integration
- Dual-model setup enables both verification and coding workflows

**Validation Strategy:**
- Use existing manually verified crops as human baseline
- Measure Qwen3-VL accuracy against `good`/`bad` labels
- Target: >90% agreement before scaling to full dataset

## Consequences

- Requires vLLM setup and model download (~20GB)
- Initial experiment on subset before full deployment
- If accuracy <90%, will need fallback to human review or model upgrade

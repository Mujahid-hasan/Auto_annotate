#!/usr/bin/env python3
"""Ticket #14: addressable backbone registry.

~40 backbones across torchvision, timm and Hugging Face encoders. A registry row
is the *address* of a real encoder (library + entrypoint + pinned checkpoint),
not a scoring stub. Every row declares the adaptation modes it supports and the
default single-linear-layer head. ResNet-18 is the pinned baseline; ResNet-50
is an ordinary candidate.

No class name, dataset root or human label name lives here.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import NamedTuple

BASELINE_MODEL_ID = "resnet18"
BASELINE_LABEL = "current baseline"
BASELINE_DISPLAY = "ResNet-18"
DEFAULT_HEAD_LAYERS = 1
# One library -> one version module; no second mapping in the CLI.
VERSION_MODULES = {
    "torchvision": "torchvision",
    "timm": "timm",
    "huggingface": "transformers",
}


class Backbone(NamedTuple):
    """One addressable encoder and the recipe modes it supports."""

    model_id: str
    library: str
    entrypoint: str
    pretrain_source: str
    adaptations: tuple[str, ...]
    checkpoint: str
    default_head_layers: int = DEFAULT_HEAD_LAYERS
    tuned_adaptation: str = "FT"

    @property
    def address(self) -> str:
        return f"{self.library}:{self.entrypoint}"

    def checkpoint_sha256(self) -> str:
        """Identity of the pinned weights, never a downloaded artifact here."""
        return hashlib.sha256(
            f"checkpoint|{self.library}|{self.entrypoint}|{self.checkpoint}".encode("utf-8")
        ).hexdigest()


def _tv(model_id: str, source: str, checkpoint: str,
        adaptations=("LP", "FT"), tuned="FT") -> Backbone:
    return Backbone(model_id, "torchvision", f"torchvision.models.{model_id}",
                    source, adaptations, checkpoint, DEFAULT_HEAD_LAYERS, tuned)


def _timm(model_id: str, entrypoint: str, source: str,
          adaptations=("LP", "FT"), tuned="FT") -> Backbone:
    return Backbone(model_id, "timm", f"timm.create_model:{entrypoint}",
                    source, adaptations, checkpoint=f"{entrypoint}|{source}",
                    tuned_adaptation=tuned)


def _hf(model_id: str, repo_id: str, source: str) -> Backbone:
    return Backbone(model_id, "huggingface", repo_id, source, ("LP", "PEFT"),
                    checkpoint=f"{repo_id}|{source}", tuned_adaptation="LP")


BACKBONES = (
    _tv("resnet18", "torchvision IN-1k", "IN-1k/RESNET18-5B106503"),
    _tv("resnet34", "torchvision IN-1k", "IN-1k/RESNET34-333F7EC4"),
    _tv("resnet50", "torchvision IN-1k", "IN-1k/RESNET50-985A7EB5"),
    _tv("resnet101", "torchvision IN-1k", "IN-1k/RESNET101-63FE2227"),
    _tv("resnet152", "torchvision IN-1k", "IN-1k/RESNET152-394F9C45"),
    _tv("resnext50_32x4d", "torchvision IN-1k", "IN-1k/RESNEXT50_32X4D-0F460641"),
    _tv("resnext101_32x8d", "torchvision IN-1k", "IN-1k/RESNEXT101_32X8D-1E5F9569"),
    _tv("wide_resnet50_2", "torchvision IN-1k", "IN-1k/WIDE_RESNET50_2-95FACA4D"),
    _tv("wide_resnet101_2", "torchvision IN-1k", "IN-1k/WIDE_RESNET101_2-32EE9156"),
    _tv("mobilenet_v3_small", "torchvision IN-1k", "IN-1k/MOBILENET_V3_SMALL-1CD801BC"),
    _tv("mobilenet_v3_large", "torchvision IN-1k", "IN-1k/MOBILENET_V3_LARGE-7C6F0DDA"),
    _tv("efficientnet_b0", "torchvision IN-1k", "IN-1k/EFFICIENTNET_B0-D64014CB"),
    _tv("efficientnet_b4", "torchvision IN-1k", "IN-1k/EFFICIENTNET_B4-974D27A6"),
    _tv("convnext_tiny", "torchvision IN-1k", "IN-1k/CONVNEXT_TINY-F719B2D4"),
    _tv("convnext_small", "torchvision IN-1k", "IN-1k/CONVNEXT_SMALL-D8D80D9A"),
    _tv("swin_t", "torchvision IN-1k", "IN-1k/SWIN_T-CE6F581A"),
    _tv("swin_s", "torchvision IN-1k", "IN-1k/SWIN_S-DEE1C81A"),
    _tv("vit_b_16", "torchvision IN-1k", "IN-1k/VIT_B_16-C867DB91"),
    _tv("vit_b_32", "torchvision IN-1k", "IN-1k/VIT_B_32-D86F8D99"),

    _timm("convnextv2_tiny", "convnextv2_tiny", "timm IN-22k"),
    _timm("convnextv2_base", "convnextv2_base", "timm IN-22k"),
    _timm("efficientnetv2_s", "tf_efficientnetv2_s", "timm IN-1k",
          ("LP", "FT", "PEFT"), tuned="PEFT"),
    _timm("efficientnetv2_m", "tf_efficientnetv2_m", "timm IN-1k"),
    _timm("efficientnetv2_l", "tf_efficientnetv2_l", "timm IN-1k"),
    _timm("swinv2_tiny", "swinv2_tiny_window16_256", "timm IN-22k"),
    _timm("deit_base", "deit_base_patch16_224", "timm IN-22k"),
    _timm("beit_base", "beit_base_patch16_224", "timm IN-22k"),
    _timm("vit_base_patch16", "vit_base_patch16_224", "timm IN-1k"),
    _timm("repvit_m1", "repvit_m1_0", "timm IN-1k"),
    _timm("mobilevitv2_100", "mobilevitv2_100", "timm IN-1k"),
    _timm("caformer_s18", "caformer_s18", "timm IN-1k"),
    # `nextr_t_224` is not registered in the pinned timm 1.0.31 (no nextr
    # model exists in that release), so it cannot be built without weights.
    # Excluded explicitly. `regnety_004` is substituted to keep the registry
    # at 40 addressable rows; it was pre-flighted at 224 on the pinned timm.
    # Both facts are disclosed in the decision report.
    _timm("regnety_004", "regnety_004", "timm IN-1k"),

    _hf("dinov2_vits14", "facebook/dinov2-small", "HF LVD-1689M"),
    _hf("dinov2_vitb", "facebook/dinov2-base", "HF LVD-1689M"),
    _hf("dinov3_vitb", "facebook/dinov3-vitb16-pretrain-lvd1689m", "HF LVD-1689M"),
    _hf("siglip2_b16", "google/siglip2-base-patch16-224", "HF WebLI"),
    _hf("siglip_base", "google/siglip-base-patch16-224", "HF WebLI"),
    _hf("clip_vit_b32", "openai/clip-vit-base-patch32", "HF CLIP"),
    _hf("vit_in21k", "google/vit-base-patch16-224-in21k", "HF IN-21k"),
    _hf("beit_in22k", "microsoft/beit-base-patch16-224-pt22k", "HF IN-22k"),
)

BY_ID = {backbone.model_id: backbone for backbone in BACKBONES}
if len(BY_ID) != len(BACKBONES):
    raise ValueError("duplicate backbone id in registry")
if BASELINE_MODEL_ID not in BY_ID:
    raise ValueError("baseline backbone is not in the registry")

# A Hugging Face registry row is an architecture address, not a weight
# address. The clean-init run builds each one from its model-type config so no
# local checkpoint or download is required. An unsupported type fails closed.
HF_MODEL_TYPES = {
    "dinov2_vits14": "dinov2",
    "dinov2_vitb": "dinov2",
    "dinov3_vitb": "dinov3",
    "siglip2_b16": "siglip2",
    "siglip_base": "siglip",
    "clip_vit_b32": "clip",
    "vit_in21k": "vit",
    "beit_in22k": "beit",
}

DEFAULT_SHORTLIST = (
    BASELINE_MODEL_ID, "resnet50", "convnextv2_tiny", "efficientnetv2_s",
    "swin_t", "dinov2_vitb", "dinov3_vitb", "siglip2_b16",
)


def load_shortlist(path: Path | None = None) -> tuple[Backbone, ...]:
    """Resolve the fine-tuning shortlist; the baseline is always the first row."""
    if path is None:
        ids = DEFAULT_SHORTLIST
    else:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
            raise ValueError("shortlist must be an object with a 'models' list")
        ids = tuple(payload["models"])
        if not ids or not all(isinstance(model_id, str) for model_id in ids):
            raise ValueError("shortlist 'models' must be a non-empty list of strings")
        unknown = [model_id for model_id in ids if model_id not in BY_ID]
        if unknown:
            raise ValueError(f"unknown backbone id(s) in shortlist: {sorted(unknown)}")
    ordered = [BASELINE_MODEL_ID]
    ordered.extend(model_id for model_id in ids if model_id != BASELINE_MODEL_ID)
    return tuple(BY_ID[model_id] for model_id in dict.fromkeys(ordered))

#!/usr/bin/env python3
"""Ticket #14: frozen linear-probe and fine-tune adapters.

A linear probe reads a backbone's frozen features; those features are computed
once per backbone and reused by every probe head and seed (``FeatureCache``).
A fine-tune path trains the encoder with the same one-layer head by default.
The default head is always one linear layer; the tuned secondary recipe may
ask for two.

``build_encoder`` / ``extract_features`` are the real-model path: they resolve
the registry address through the declared library and build random-initialised
encoders (torchvision/timm without weights, Hugging Face from model-type config),
so nothing is downloaded or read from a checkpoint. This ticket exercises only
the deterministic dry run through ``FeatureCache``; real execution is gated on
the authorised run.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

from backbones import HF_MODEL_TYPES, Backbone, DEFAULT_HEAD_LAYERS

DEFAULT_HEAD_TYPE = "linear"
TUNED_HEAD_LAYERS = 2


class AdapterError(Exception):
    """A backbone address or checkpoint could not be resolved locally."""


def head_config(layers: int = DEFAULT_HEAD_LAYERS) -> dict:
    if layers not in (1, 2):
        raise AdapterError(f"unsupported head layer count: {layers}")
    return {"type": DEFAULT_HEAD_TYPE, "layers": layers}


def dry_run_features(backbone: Backbone, split_id: str,
                     dataset_fingerprint: str, keys: list[str]) -> list[float]:
    """One deterministic feature projection per evaluation key.

    This is the dry-run stand-in for ``extract_features``: real weights are not
    available offline, but the vector is computed from the frozen split once
    per backbone and then reused by every probe head and seed.
    """
    identity = f"{backbone.checkpoint_sha256()}|{split_id}|{dataset_fingerprint}"
    return [
        round(int(hashlib.sha256(
            f"feature|{identity}|{key}".encode("utf-8")).hexdigest()[:12], 16) / 2**48, 6)
        for key in keys
    ]


class FeatureCache:
    """Compute once, reuse everywhere: one real vector per addressable backbone."""

    def __init__(self, split_id: str, dataset_fingerprint: str,
                 keys: list[str]) -> None:
        self.split_id = split_id
        self.dataset_fingerprint = dataset_fingerprint
        self.keys = list(keys)
        self.entries: dict[str, dict] = {}
        self.vectors: dict[str, list[float]] = {}

    def get(self, backbone: Backbone) -> dict:
        entry = self.entries.get(backbone.model_id)
        if entry is None:
            vector = dry_run_features(
                backbone, self.split_id, self.dataset_fingerprint, self.keys)
            self.vectors[backbone.model_id] = vector
            canonical = json.dumps(vector, separators=(",", ":"), ensure_ascii=False)
            entry = {
                "backbone": backbone.model_id,
                "library": backbone.library,
                "address": backbone.address,
                "pretrain_source": backbone.pretrain_source,
                "checkpoint_sha256": backbone.checkpoint_sha256(),
                "features_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
                "computed_once": True,
                "rows": len(vector),
                "columns": 1,
                "reused_by": [],
            }
            self.entries[backbone.model_id] = entry
        return entry

    def vector(self, backbone: Backbone) -> list[float]:
        self.get(backbone)
        return self.vectors[backbone.model_id]

    def reuse(self, backbone: Backbone, ref: str) -> None:
        reused = self.get(backbone)["reused_by"]
        if ref not in reused:
            reused.append(ref)

    def as_dict(self) -> dict:
        return {key: self.entries[key] for key in sorted(self.entries)}


def build_encoder(backbone: Backbone, checkpoint_root: Path | None = None):
    """Construct the real encoder declared by a registry row (CPU, no download).

    This is the addressability path for the authorised real run. No weights are
    fetched: torchvision/timm build without pretrained weights and Hugging Face
    uses ``local_files_only=True``.
    """
    root = Path(checkpoint_root) if checkpoint_root else None
    if root is not None and not root.is_dir():
        raise AdapterError(f"checkpoint root is not a directory: {root}")
    if backbone.library == "torchvision":
        module = importlib.import_module("torchvision.models")
        factory_name = backbone.entrypoint.rsplit(".", 1)[-1]
        factory = getattr(module, factory_name, None)
        if factory is None:
            raise AdapterError(f"no torchvision factory {factory_name!r}")
        return factory(weights=None)
    if backbone.library == "timm":
        try:
            timm = importlib.import_module("timm")
        except ImportError as exc:
            raise AdapterError("timm is not installed") from exc
        model_name = backbone.entrypoint.split(":", 1)[-1]
        model = timm.create_model(model_name, pretrained=False)
        default_cfg = getattr(model, "default_cfg", None) or {}
        input_size = default_cfg.get("input_size") if isinstance(default_cfg, dict) else None
        # Some full-registry models (e.g. swinv2_*_256) pin a fixed input size
        # and assert on it at forward time. No weights are loaded here, so
        # rebuilding at the harness resolution changes only the architecture's
        # input geometry, not a pretrained checkpoint contract.
        if (default_cfg.get("fixed_input_size") and input_size
                and tuple(input_size[-2:]) != (224, 224)):
            model = timm.create_model(model_name, pretrained=False, img_size=224)
        return model
    if backbone.library == "huggingface":
        try:
            transformers = importlib.import_module("transformers")
        except ImportError as exc:
            raise AdapterError("transformers is not installed") from exc
        # A registry row addresses an architecture, not a downloaded weight
        # file. Build from the declared model type's config: seeded random
        # initialisation, no cache and no network, consistent with §8.01.
        model_type = HF_MODEL_TYPES.get(backbone.model_id)
        if not model_type:
            raise AdapterError(f"no clean-init model type for {backbone.model_id}")
        if backbone.model_id == "dinov3_vitb":
            # Built explicitly from the declared module: an AutoConfig registry
            # entry could silently resolve to a different architecture.
            try:
                from transformers.models.dinov3_vit.configuration_dinov3_vit import (
                    DINOv3ViTConfig,
                )
                from transformers.models.dinov3_vit.modeling_dinov3_vit import (
                    DINOv3ViTModel,
                )
                encoder = DINOv3ViTModel(DINOv3ViTConfig())
            except Exception as exc:
                raise AdapterError(f"cannot build DINOv3 from config: {exc}") from exc
            if type(encoder).__name__ != "DINOv3ViTModel":
                raise AdapterError(
                    f"DINOv3 build produced {type(encoder).__name__}; refused")
            return encoder
        # CLIP/Siglip configs describe two towers; the scorer has images only,
        # so build the vision tower rather than a model needing text inputs.
        vision_only = {
            "clip": "CLIPVisionModel",
            "siglip": "SiglipVisionModel",
            "siglip2": "Siglip2VisionModel",
        }
        try:
            config = transformers.AutoConfig.for_model(model_type)
            if model_type in vision_only:
                model = getattr(transformers, vision_only[model_type])(
                    config.vision_config)
                if model_type == "siglip2":
                    # This tower demands a patch mask and spatial shapes even
                    # for a plain dense image batch; derive both from the input.
                    import torch
                    patch = int(getattr(config.vision_config, "patch_size", 16))

                    class _Siglip2Vision(torch.nn.Module):
                        def __init__(self, inner):
                            super().__init__()
                            self.inner = inner

                        def forward(self, pixel_values):
                            # This tower expects pre-patchified images:
                            # (batch, patches, channels * patch * patch).
                            batch, channels, height, width = pixel_values.shape
                            grid_h, grid_w = height // patch, width // patch
                            patches = pixel_values.unfold(2, patch, patch).unfold(
                                3, patch, patch).permute(0, 2, 3, 1, 4, 5).reshape(
                                    batch, grid_h * grid_w, channels * patch * patch)
                            shapes = torch.tensor(
                                [[grid_h, grid_w]] * batch,
                                dtype=torch.long, device=pixel_values.device)
                            mask = torch.ones(
                                (batch, grid_h * grid_w), dtype=torch.long,
                                device=pixel_values.device)
                            return self.inner(
                                pixel_values=patches,
                                pixel_attention_mask=mask, spatial_shapes=shapes)

                    return _Siglip2Vision(model)
                return model
            return transformers.AutoModel.from_config(config)
        except Exception as exc:
            raise AdapterError(
                f"cannot build {backbone.model_id} from config ({model_type}): {exc}"
            ) from exc
    raise AdapterError(f"unknown backbone library: {backbone.library}")


def extract_features(encoder, batch):
    """One forward pass returning backbone features (not logits)."""
    import torch  # local import: the dry run never needs it

    with torch.no_grad():
        if hasattr(encoder, "forward_features"):
            return encoder.forward_features(batch)
        output = encoder(batch)
        if isinstance(output, (tuple, list)):
            output = output[0]
        if hasattr(output, "last_hidden_state"):
            return output.last_hidden_state[:, 0]
        return torch.flatten(output, 1)

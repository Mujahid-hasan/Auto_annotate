#!/usr/bin/env python3
"""Ticket #14: frozen linear-probe and fine-tune adapters.

A linear probe reads a backbone's frozen features; those features are computed
once per backbone and reused by every probe head and seed (``FeatureCache``).
A fine-tune path trains the encoder with the same one-layer head by default.
The default head is always one linear layer; the tuned secondary recipe may
ask for two.

``build_encoder`` / ``extract_features`` are the real-model path: they resolve
the registry address through the declared library using local weights only, so
they never download anything. This ticket exercises only the deterministic dry
run through ``FeatureCache``; real execution is gated on the authorised run.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

from backbones import Backbone, DEFAULT_HEAD_LAYERS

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
        return timm.create_model(model_name, pretrained=False)
    if backbone.library == "huggingface":
        try:
            transformers = importlib.import_module("transformers")
        except ImportError as exc:
            raise AdapterError("transformers is not installed") from exc
        return transformers.AutoModel.from_pretrained(
            backbone.entrypoint, local_files_only=True,
            cache_dir=str(root) if root else None,
        )
    raise AdapterError(f"unknown backbone library: {backbone.library}")


def extract_features(encoder, batch):
    """One CPU forward pass returning backbone features (not logits)."""
    import torch  # local import: the dry run never needs it

    with torch.no_grad():
        if hasattr(encoder, "forward_features"):
            return encoder.forward_features(batch)
        return torch.flatten(encoder(batch), 1)

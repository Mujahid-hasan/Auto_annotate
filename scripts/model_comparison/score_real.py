#!/usr/bin/env python3
"""Ticket #18 — real dataset-side scoring seam.

Turns frozen crop evidence into validation-fixed decisions and test scores:

    crops -> backbone features -> seeded linear probe -> val temperature/threshold
          -> test probabilities in the exact frozen partition order

Two extractors exist. ``real`` uses the declared backbone on CUDA and requires
a matching launch decision; it never downloads weights and never invents a
value. ``fixture`` is a CPU-only test seam that derives deterministic features
from crop bytes so the JSON contract can be exercised as a subprocess without a
GPU. Its output is explicitly labelled as NOT a real model run.

A missing crop is an integrity failure: no scores are written, and a machine
readable audit names the offending keys. That keeps the frozen split honest
when crop files are fewer than the judged boxes.

Exit 2 with a message on stderr on any failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from backbones import BACKBONES
from run_benchmark import validate_launch_decision

SCHEMA_VERSION = 1
SEEDS = (1337, 1338, 1339)
SPLITS = ("train", "val", "test")
FEATURE_DIM = 8
PROBE_EPOCHS = 20
PROBE_LR = 0.1
IMAGE_SIZE = 224


class ScoringError(Exception):
    """Integrity failure in frozen inputs, crops or arguments."""


def now_iso() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def atomic_write_json(path: Path, data: dict) -> None:
    """Publish valid JSON by temp-file + os.replace, never a partial rewrite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_json(path: Path) -> dict:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ScoringError(f"cannot read {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ScoringError(f"{path} must hold a JSON object")
    return payload


def load_frozen(frozen_dir: Path, cls: str) -> tuple[dict, list[dict]]:
    manifest = load_json(Path(frozen_dir) / "split_manifest.json")
    negatives = load_json(Path(frozen_dir) / "negative_set.json")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ScoringError("unsupported frozen schema_version")
    if manifest.get("class") != cls or negatives.get("class") != cls:
        raise ScoringError("frozen artifacts are for another class")
    boxes = negatives.get("boxes")
    if not isinstance(boxes, list):
        raise ScoringError("negative_set.json has no box list")
    return manifest, boxes


def build_crop_index(dataset_root: Path) -> dict[str, Path]:
    """Map every judged box key to its crop file.

    Real exports flatten crops as ``<image stem>__<global box index>.jpg`` while
    box keys carry a per-class index. Indexing crops by annotation order for each
    (class, status, image stem) resolves that mismatch. Fixture exports put the
    crop filename in the key itself; that direct form is preferred when it
    resolves. An unresolved key is reported as missing, never guessed from a
    digest.
    """
    if not dataset_root.is_dir():
        raise ScoringError(f"dataset root is not a directory: {dataset_root}")
    index: dict[str, Path] = {}
    for folder in sorted(p for p in dataset_root.iterdir() if p.is_dir()):
        annotations = folder / "annotations.json"
        if not annotations.is_file():
            continue
        try:
            entries = json.loads(annotations.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ScoringError(f"cannot read {annotations}: {exc}") from exc
        grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
        for entry in entries:
            stem = Path(entry.get("image", "unknown")).stem
            for box in entry.get("boxes", []):
                if box.get("status") in ("good", "bad"):
                    grouped[(box["status"], stem)].append(box["key"])
        for (status, stem), keys in grouped.items():
            crop_dir = folder / "crops" / status
            crops = sorted(crop_dir.glob(stem + "__*.jpg")) if crop_dir.is_dir() else []
            for position, key in enumerate(keys):
                tail = key.rsplit("|", 1)[-1]
                if tail.endswith(".jpg"):
                    direct = crop_dir / tail
                    if direct.is_file():
                        index[key] = direct
                        continue
                if position < len(crops):
                    index[key] = crops[position]
    return index


def build_partitions(manifest: dict, negative_boxes: list[dict],
                     crop_index: dict[str, Path], cls: str,
                     dataset_root: Path) -> tuple[dict, list[dict]]:
    """Rebuild train/val/test in frozen order: positives first, then negatives."""
    try:
        annotations = json.loads(
            (dataset_root / cls / "annotations.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ScoringError(f"cannot read target-class annotations.json: {exc}") from exc
    if not isinstance(annotations, list):
        raise ScoringError("target-class annotations.json must be a list")
    key_group = {box["key"]: entry.get("group", "unknown")
                 for entry in annotations for box in entry.get("boxes", [])}

    partitions: dict[str, dict] = {}
    missing: list[dict] = []
    for split in SPLITS:
        declared = manifest.get("splits", {}).get(split)
        if not isinstance(declared, dict):
            raise ScoringError(f"frozen manifest has no {split} partition")
        groups = set(declared.get("groups") or [])
        pos_keys = [box["key"] for entry in annotations
                    if entry.get("group") in groups
                    for box in entry.get("boxes", [])
                    if box.get("class") == cls and box.get("status") == "good"]
        neg_boxes = [box for box in negative_boxes if box.get("split") == split]
        if len(pos_keys) != declared.get("positives"):
            raise ScoringError(
                f"{split} has {len(pos_keys)} positive crops but the frozen manifest "
                f"declares {declared.get('positives')}")
        expected = declared.get("bad", 0) + declared.get("other_class_negatives", 0)
        if len(neg_boxes) != expected:
            raise ScoringError(
                f"{split} has {len(neg_boxes)} negative boxes but the frozen manifest "
                f"declares {expected}")
        keys = pos_keys + [box["key"] for box in neg_boxes]
        labels = [1] * len(pos_keys) + [0] * len(neg_boxes)
        sites = [key_group.get(key, "unknown") for key in pos_keys] + [
            box.get("group", "unknown") for box in neg_boxes]
        absent = [key for key in keys if key not in crop_index]
        missing.extend({"split": split, "key": key} for key in absent)
        partitions[split] = {
            "labels": labels, "keys": keys, "sites": sites,
            "n": len(labels), "groups": sorted(groups),
        }
    return partitions, missing


def fixture_features(paths: list[Path]) -> list[list[float]]:
    """Deterministic CPU features from crop bytes — a test seam, not a model."""
    return [[round(int(hashlib.sha256(path.read_bytes()).hexdigest()[i:i + 8], 16) / 2**32, 6)
             for i in range(0, FEATURE_DIM * 8, 8)] for path in paths]


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1 / (1 + math.exp(-min(value, 50)))
    z = math.exp(max(value, -50))
    return z / (1 + z)


def fixture_probe(train_features: list[list[float]], train_labels: list[int],
                  seed: int) -> tuple[list[float], float]:
    """A genuine seeded linear probe trained by SGD on the fixture features."""
    rng = random.Random(seed)
    weights = [rng.uniform(-0.5, 0.5) for _ in range(FEATURE_DIM)]
    bias = rng.uniform(-0.5, 0.5)
    for _ in range(PROBE_EPOCHS):
        for vector, label in zip(train_features, train_labels):
            error = _sigmoid(sum(w * x for w, x in zip(weights, vector)) + bias) - label
            for i, value in enumerate(vector):
                weights[i] -= PROBE_LR * error * value
            bias -= PROBE_LR * error
    return weights, bias


def fixture_predict(features: list[list[float]],
                    model: tuple[list[float], float]) -> list[float]:
    weights, bias = model
    return [round(_sigmoid(sum(w * x for w, x in zip(weights, vector)) + bias), 6)
            for vector in features]


class RealSession:
    """One device session: shared tensors, one feature cache per backbone."""

    def __init__(self, args, decision: dict, partitions: dict, crop_index: dict):
        try:
            import torch
            from PIL import Image
            from torchvision import transforms
        except ImportError as exc:
            raise ScoringError(f"a real extractor dependency is missing: {exc}") from exc
        self.torch = torch
        self.args = args
        self.device = args.device
        index = int(self.device.rsplit(":", 1)[-1]) if ":" in self.device else 0
        if index not in (decision.get("gpu_ids") or []):
            raise ScoringError(
                f"device {self.device} is outside the authorised GPUs {decision.get('gpu_ids')}")
        if not torch.cuda.is_available():
            raise ScoringError("CUDA is unavailable; no real scores can be produced")
        transform = transforms.Compose([
            transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ])
        # Do not materialise all ~31k images as one GPU tensor (tens of GB):
        # the encoded batch is streamed through the encoder in features().
        self.Image = Image
        self.transform = transform
        self.paths = {
            split: [crop_index[key] for key in partitions[split]["keys"]]
            for split in SPLITS
        }
        self.labels = {
            split: torch.tensor([float(v) for v in partitions[split]["labels"]],
                                device=self.device)
            for split in SPLITS
        }
        self._features: dict[str, dict] = {}

    def features(self, backbone) -> dict:
        """Extract and cache one backbone's features for all three partitions."""
        if backbone.model_id in self._features:
            return self._features[backbone.model_id]
        from adapters import build_encoder, extract_features
        torch = self.torch
        torch.manual_seed(1337)
        encoder = build_encoder(backbone)
        encoder.to(self.device)
        encoder.eval()
        computed = {}
        batch_size = max(1, int(getattr(self.args, "batch_size", 32)))
        with torch.no_grad():
            for split in SPLITS:
                chunks = []
                paths = self.paths[split]
                for start in range(0, len(paths), batch_size):
                    images = [self.transform(self.Image.open(path).convert("RGB"))
                              for path in paths[start:start + batch_size]]
                    batch = torch.stack(images).to(self.device)
                    raw = extract_features(encoder, batch)
                    chunks.append(torch.nn.functional.normalize(
                        raw.float().flatten(1), dim=1).cpu())
                computed[split] = torch.cat(chunks, dim=0).to(self.device)
        del encoder
        torch.cuda.empty_cache()
        self._features[backbone.model_id] = computed
        return computed

    def release(self, model_id: str) -> None:
        """Drop one backbone's cached features once all its seeds are scored.

        Features for all ~42 backbones cannot coexist on one 24 GiB card; the
        first real run exhausted VRAM partway through feature extraction. The
        caller releases each backbone as soon as its seeds finish, so only one
        backbone's features occupy device memory at a time.
        """
        self._features.pop(model_id, None)
        self.torch.cuda.empty_cache()

    def probe(self, backbone, features: dict, seed: int,
              epochs: int) -> tuple[list[float], list[float], dict]:
        """Train one seeded linear probe on train only; predict val and test."""
        torch = self.torch
        torch.manual_seed(seed)
        dim = features["train"].shape[1]
        head = torch.nn.Linear(dim, 1).to(self.device)
        optimizer = torch.optim.AdamW(head.parameters(), lr=1e-3)
        criterion = torch.nn.BCEWithLogitsLoss()
        head.train()
        for _ in range(epochs):
            optimizer.zero_grad()
            logits = head(features["train"]).squeeze(1)
            loss = criterion(logits, self.labels["train"])
            loss.backward()
            optimizer.step()
        head.eval()
        with torch.no_grad():
            val = torch.sigmoid(head(features["val"]).squeeze(1))
            test = torch.sigmoid(head(features["test"]).squeeze(1))
        return ([round(float(v), 6) for v in val.cpu()],
                [round(float(v), 6) for v in test.cpu()],
                {"dim": int(dim), "epochs": epochs, "device": self.device,
                 "loss": "BCEWithLogitsLoss", "optimizer": "AdamW"})


def score(args) -> int:
    cls = args.class_name
    decision = None
    if args.extractor == "fixture" and not args.dry_run:
        raise ScoringError(
            "the fixture extractor is a test-only CPU seam and requires --dry-run; "
            "use --extractor real with a launch decision for a real run")
    if args.extractor == "real":
        if args.dry_run:
            raise ScoringError(
                "the real extractor cannot run under --dry-run; use --extractor fixture")
        if not args.decision:
            raise ScoringError(
                "real scoring is gated on a launch decision; no launch decision was supplied")
        try:
            decision = validate_launch_decision(args.decision, cls)
        except Exception as exc:
            raise ScoringError(f"real scoring is gated on a launch decision: {exc}") from exc

    manifest, negative_boxes = load_frozen(args.frozen_dir, cls)
    crop_index = build_crop_index(args.dataset_root)
    partitions, missing = build_partitions(
        manifest, negative_boxes, crop_index, cls, args.dataset_root)
    audit = {
        "status": "incomplete" if missing else "complete",
        "generated_at": now_iso(),
        "class": cls,
        "split_id": manifest.get("split_id"),
        "dataset_fingerprint": manifest.get("dataset_fingerprint"),
        "crops_indexed": len(crop_index),
        "boxes_required": sum(part["n"] for part in partitions.values()),
        "missing_crops": missing,
    }
    audit_path = Path(args.audit_out) if args.audit_out else Path(args.out).with_name(
        "scores_audit.json")
    if missing:
        atomic_write_json(audit_path, audit)
        raise ScoringError(
            f"{len(missing)} frozen boxes have no crop; no scores were written "
            f"(audit: {audit_path})")

    seeds = [int(part) for part in args.seeds.split(",") if part.strip()]
    if not seeds:
        raise ScoringError("no seeds selected")
    session = None
    if args.extractor == "real":
        session = RealSession(args, decision, partitions, crop_index)
    features = {}
    if args.extractor == "fixture":
        for split in SPLITS:
            features[split] = fixture_features(
                [crop_index[key] for key in partitions[split]["keys"]])

    scores: dict[str, dict[str, dict]] = {}
    provenance: dict[str, dict[str, dict]] = {}
    for backbone in BACKBONES:
        model_id = backbone.model_id
        scores[model_id] = {}
        provenance[model_id] = {}
        real_features = session.features(backbone) if session is not None else None
        for seed in seeds:
            if session is None:
                model = fixture_probe(features["train"],
                                      partitions["train"]["labels"], seed)
                val_scores = fixture_predict(features["val"], model)
                test_scores = fixture_predict(features["test"], model)
                info = {"dim": FEATURE_DIM, "epochs": PROBE_EPOCHS,
                        "init": "seeded random (CPU fixture seam)"}
                feature_source = "crop bytes (test-only, NOT a model)"
                init_source = "seeded random linear probe (CPU fixture seam)"
            else:
                val_scores, test_scores, info = session.probe(
                    backbone, real_features, seed, args.epochs)
                feature_source = "real backbone features on the frozen crops"
                init_source = "seeded random linear probe"
            scores[model_id][str(seed)] = {"val": val_scores, "test": test_scores}
            provenance[model_id][str(seed)] = {
                "init_seed": seed,
                "init_source": init_source,
                "feature_sha256": hashlib.sha256(json.dumps(
                    (features["train"][:1] if session is None
                     else real_features["train"][:1].cpu().tolist()),
                    separators=(",", ":")).encode()).hexdigest(),
                "feature_source": feature_source,
                "probe": info,
                "n_train": partitions["train"]["n"],
                "n_val": partitions["val"]["n"],
                "n_test": partitions["test"]["n"],
            }
        if session is not None:
            session.release(model_id)
            real_features = None

    payload = {
        "schema_version": SCHEMA_VERSION,
        "class": cls,
        "split_id": manifest.get("split_id"),
        "dataset_fingerprint": manifest.get("dataset_fingerprint"),
        "extractor": args.extractor,
        "device": args.device if session is not None else "cpu (fixture)",
        "generated_at": now_iso(),
        "seeds": seeds,
        "scores_origin": (
            "real backbone features and seeded linear probe on the frozen crops"
            if session is not None
            else "deterministic CPU features from crop bytes; NOT a real model run"),
        **{split: {key: partitions[split][key]
                   for key in ("labels", "keys", "sites", "n", "groups")}
           for split in SPLITS},
        "scores": scores,
        "provenance": provenance,
        "audit": audit,
        "partition_amendment": manifest.get("amendment"),
    }
    atomic_write_json(Path(args.out), payload)
    atomic_write_json(audit_path, audit)
    print(f"scored {len(BACKBONES)} backbones x {len(seeds)} seeds; "
          f"train={partitions['train']['n']} val={partitions['val']['n']} "
          f"test={partitions['test']['n']}")
    if session is None:
        print("[fixture] deterministic CPU seam; NOT a real model run")
    print(f"wrote {args.out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", dest="class_name", required=True)
    parser.add_argument("--frozen-dir", required=True, type=Path)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--audit-out", default=None, type=Path)
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--seeds", default=",".join(map(str, SEEDS)))
    parser.add_argument("--epochs", type=int, default=PROBE_EPOCHS)
    parser.add_argument("--batch-size", type=int, default=32,
                        help="images per feature-extraction batch (bounds GPU memory)")
    parser.add_argument("--extractor", choices=("real", "fixture"), default="real")
    parser.add_argument("--decision", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return score(args)
    except (ScoringError, KeyError, OSError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

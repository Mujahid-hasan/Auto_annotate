"""Per-run target and discriminator config selection.

The whole-frame annotation recipe is one pipeline for every target class. A run
picks its target and its hash-locked discriminator config on the command line;
no source constant is edited to switch class.

Resolution order:

    --config <path>       explicit per-class discriminator config
    configs/classes.yaml  classes.<target>.annotation.discriminator_config

Fail closed: an unknown target, a missing config file, a config missing a
required key, a config without `meta.class`, or a config whose `meta.class`
disagrees with the selected target all raise ValueError before any model call
is made. When `--config` is given, that config's `meta.class` is the authority
for which class it describes.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import yaml

from vlm import ROOT, sha256_file

CLASSES_FILE = Path(ROOT) / "configs" / "classes.yaml"
DEFAULT_TARGET = "telehandler"
REQUIRED_KEYS = ("labels", "feature_question", "feature_rule")


def plural(target: str) -> str:
    """Report label for a target class in the scorer's per-class tables."""
    return target + "s"


@dataclass(frozen=True)
class Selection:
    """One run's resolved target, config, hash and per-target paths."""

    target: str
    config_path: Path
    spec: dict
    answer_key: Path | None = None

    @property
    def discriminator_hash(self) -> str:
        return sha256_file(self.config_path)

    @property
    def inspect_dir(self) -> Path:
        return Path(ROOT) / "reports" / "annotation" / self.target / "inspect"

    @property
    def answer_key_dir(self) -> Path:
        return self.answer_key or self.inspect_dir / "adjudicate_v3"

    @property
    def plural(self) -> str:
        return plural(self.target)

    def wording(self, key: str) -> str:
        """A named block of model-facing text (e.g. `current`, `sharpened`)."""
        value = self.spec.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                "%s has no wording block %r" % (self.config_path, key)
            )
        return value


def _default_config(target: str, classes_file: Path) -> Path:
    data = yaml.safe_load(classes_file.read_text(encoding="utf-8")) or {}
    cfg = (data.get("classes") or {}).get(target)
    if cfg is None:
        raise ValueError("unknown annotation target: %s" % target)
    rel = (cfg.get("annotation") or {}).get("discriminator_config")
    if not rel:
        raise ValueError(
            "%s has no annotation.discriminator_config for %s"
            % (classes_file, target)
        )
    return Path(ROOT) / rel


def resolve(target: str = DEFAULT_TARGET,
            config: str | Path | None = None,
            answer_key: str | Path | None = None) -> Selection:
    path = Path(config) if config else _default_config(target, CLASSES_FILE)
    if not path.is_file():
        raise ValueError("discriminator config not found: %s" % path)
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError("discriminator config is not a mapping: %s" % path)
    missing = [k for k in REQUIRED_KEYS if k not in spec]
    if missing:
        raise ValueError(
            "discriminator config %s is missing %s" % (path, ", ".join(missing)))
    meta_class = (spec.get("meta") or {}).get("class")
    if not meta_class:
        raise ValueError("discriminator config %s has no meta.class" % path)
    if meta_class != target:
        raise ValueError(
            "target %s does not match discriminator config class %s (%s)"
            % (target, meta_class, path))
    return Selection(target=target, config_path=path, spec=spec,
                     answer_key=Path(answer_key) if answer_key else None)


def add_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--target", default=DEFAULT_TARGET,
        help="target class for this run (default: %s)" % DEFAULT_TARGET)
    parser.add_argument(
        "--config", type=Path, default=None,
        help="per-class discriminator config; default comes from "
             "configs/classes.yaml")
    parser.add_argument(
        "--answer-key", type=Path, default=None,
        help="directory with answers.csv and key.json for the target "
             "(default: reports/annotation/<target>/inspect/adjudicate_v3)")


def from_args(args: argparse.Namespace) -> Selection:
    return resolve(args.target, args.config, args.answer_key)

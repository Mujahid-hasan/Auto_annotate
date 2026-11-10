"""Class-agnostic pipeline context (confirmation ticket 01).

Every pipeline script resolves its class, dataset, decision bar and output
location through resolve()/context_from_args() instead of hardcoded values.
Config paths are repo-relative; the repo root is this file's grandparent.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO / "configs" / "classes.yaml"
DEFAULT_EXPERIMENT = "confirmation"


@dataclass(frozen=True)
class PipelineContext:
    class_name: str
    experiment: str
    repo: Path
    config: dict
    cfg: dict
    dataset_dir: Path
    decision_bar: Path
    definition_file: Path
    out_dir: Path
    expected_counts: dict

    @property
    def decision_bar_rel(self) -> str:
        return self.cfg.get(
            "decision_bar", f"docs/verification/{self.class_name}-decision-bar.md"
        )

    @property
    def example_spec_file(self) -> Path:
        return self.repo / self.cfg.get(
            "example_spec_file",
            f"docs/verification/{self.class_name}-arm-b-examples.json",
        )

    @property
    def design_set_file(self) -> Path:
        return self.repo / self.cfg.get(
            "design_set_file", f"docs/verification/{self.class_name}-design-set.json"
        )


def resolve(class_name: str, experiment: str = DEFAULT_EXPERIMENT,
            config: Path | None = None) -> PipelineContext:
    config_path = Path(config) if config else DEFAULT_CONFIG
    full = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if class_name not in full.get("classes", {}):
        raise ValueError(f"config has no class entry: {class_name!r}")
    cfg = full["classes"][class_name]
    return PipelineContext(
        class_name=class_name,
        experiment=experiment,
        repo=REPO,
        config=full,
        cfg=cfg,
        dataset_dir=REPO / full.get("datasets_root", "") / cfg["dataset_dir"],
        decision_bar=REPO / cfg.get(
            "decision_bar", f"docs/verification/{class_name}-decision-bar.md"),
        definition_file=REPO / cfg.get(
            "definition_file", f"docs/verification/{class_name}-definition.md"),
        out_dir=REPO / "reports" / experiment / class_name,
        expected_counts=cfg.get("expected_counts", {}),
    )


def add_class_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--class", dest="class_name", required=True,
                        help="class key in configs/classes.yaml")
    parser.add_argument("--experiment", default=DEFAULT_EXPERIMENT,
                        help="output namespace under reports/ (default: confirmation)")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--out-dir", type=Path, default=None,
                        help="override reports/<experiment>/<class>")


def context_from_args(args: argparse.Namespace) -> PipelineContext:
    ctx = resolve(args.class_name, args.experiment, args.config)
    if args.out_dir is not None:
        ctx = replace(ctx, out_dir=args.out_dir)
    return ctx
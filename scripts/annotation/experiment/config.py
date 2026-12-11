"""Arm experiment config schema and validation.

An arm is a named pipeline configuration: the ordered stages it runs, the
service each stage talks to, and per-stage parameters. ``validate_arm_config``
turns the raw JSON object into a typed ``ArmConfig`` and rejects structurally
invalid arms early, naming the offending key and value in every error.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

# The only valid stage names, in pipeline order.
STAGES = ("tile", "detect", "nms", "tighten", "verify", "find_all", "track",
          "merge", "fuse")

# Terminal stage every arm must end with.
TERMINAL_STAGE = "fuse"

# Top-level keys an arm config may contain.
ALLOWED_KEYS = ("arm", "name", "seed", "stages", "thresholds")

# Keys one stage entry may contain.
ALLOWED_STAGE_KEYS = ("stage", "service", "params")

# Stages that talk to a service. Every other stage must not name one:
# tile/nms/track/fuse have no service client (track takes a warper
# collaborator instead, which is not a service).
SERVICE_STAGES = frozenset({"detect", "tighten", "verify", "find_all"})


@dataclass(frozen=True)
class StageConfig:
    """One stage of the pipeline: its name, optional service, and parameters."""

    stage: str
    service: str | None = None
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ArmConfig:
    """A validated experiment arm."""

    arm: str
    name: str
    seed: int
    stages: list[StageConfig]
    thresholds: dict = field(default_factory=dict)


def _require_text(raw: dict, key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key}: expected a non-empty string, got {value!r}")
    return value


def _validate_params(where: str, params: dict) -> None:
    """Check the parameters this schema knows about.

    Only the score thresholds are checked here - ``conf`` (detect) and
    ``min_score`` (find_all); the per-stage allow-list and every other
    parameter are enforced by the registry that binds them.
    """
    if "conf" in params:
        conf = params["conf"]
        if (isinstance(conf, bool) or not isinstance(conf, (int, float))
                or not 0.0 <= conf <= 1.0):
            raise ValueError(
                f"{where}.conf: expected a number in [0, 1], got {conf!r}")
    if "min_score" in params:
        min_score = params["min_score"]
        if (isinstance(min_score, bool)
                or not isinstance(min_score, (int, float))
                or not math.isfinite(min_score)
                or not 0.0 <= min_score <= 1.0):
            raise ValueError(
                f"{where}.min_score: expected a number in [0, 1], "
                f"got {min_score!r}")


def _validate_stage(index: int, raw: object, arm: str) -> StageConfig:
    where = f"stages[{index}]"
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: expected an object, got {raw!r}")
    unknown = sorted(set(raw) - set(ALLOWED_STAGE_KEYS))
    if unknown:
        key = unknown[0]
        raise ValueError(
            f"arm {arm}: {where}.{key}: unknown stage key "
            f"(value {raw[key]!r}); allowed: {', '.join(ALLOWED_STAGE_KEYS)}")
    stage = raw.get("stage")
    if stage not in STAGES:
        raise ValueError(
            f"{where}.stage: unknown stage {stage!r}; expected one of "
            + ", ".join(STAGES))
    service = raw.get("service")
    if service is not None and (not isinstance(service, str) or not service):
        raise ValueError(
            f"{where}.service: expected a non-empty string, got {service!r}")
    if service is not None and stage not in SERVICE_STAGES:
        raise ValueError(
            f"arm {arm}: {where}.service: stage {stage!r} does not use a "
            f"service, got {service!r}")
    params = raw.get("params", {})
    if not isinstance(params, dict):
        raise ValueError(f"{where}.params: expected an object, got {params!r}")
    _validate_params(f"{where}.params", params)
    return StageConfig(stage=stage, service=service, params=dict(params))


def validate_arm_config(raw: dict) -> ArmConfig:
    """Validate a raw arm config object and return an ``ArmConfig``."""
    if not isinstance(raw, dict):
        raise ValueError(f"config: expected an object, got {raw!r}")

    unknown = sorted(set(raw) - set(ALLOWED_KEYS))
    if unknown:
        key = unknown[0]
        raise ValueError(
            f"{key}: unknown config key (value {raw[key]!r}); "
            + f"allowed: {', '.join(ALLOWED_KEYS)}")

    arm = _require_text(raw, "arm")
    name = _require_text(raw, "name")
    if "seed" not in raw:
        raise ValueError("seed: missing required integer")
    seed = raw["seed"]
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"seed: expected an integer, got {seed!r}")

    stages_raw = raw.get("stages")
    if not isinstance(stages_raw, list):
        raise ValueError(f"stages: expected a list, got {stages_raw!r}")

    stages: list[StageConfig] = []
    seen: set[str] = set()
    for index, stage_raw in enumerate(stages_raw):
        stage = _validate_stage(index, stage_raw, arm)
        if stage.stage in seen:
            raise ValueError(
                f"stages[{index}].stage: duplicate stage {stage.stage!r}")
        seen.add(stage.stage)
        stages.append(stage)
    if not stages or stages[-1].stage != TERMINAL_STAGE:
        raise ValueError(
            f"stages: the terminal stage must be {TERMINAL_STAGE!r}, got "
            f"{stages[-1].stage if stages else None!r}")

    thresholds = raw.get("thresholds", {})
    if not isinstance(thresholds, dict):
        raise ValueError(f"thresholds: expected an object, got {thresholds!r}")

    return ArmConfig(
        arm=arm, name=name, seed=seed, stages=stages,
        thresholds=dict(thresholds))


def apply_thresholds(config: ArmConfig, variant: str) -> ArmConfig:
    """The arm config with one pre-declared threshold variant applied.

    ``config.thresholds`` maps a variant name to ``{stage: params}``
    overrides (plan 5.3: at most two variants are pre-declared per arm).
    The returned config merges each override into that stage's params and
    keeps the variant map, so it still records where it came from.

    Structural errors are rejected here - an unknown variant, a stage the
    arm does not have, a non-mapping override. Parameter names and values
    are validated by the registry that binds them: rebuild it from the
    applied config before running (a typo or an out-of-range value fails
    there, never silently).
    """
    if variant not in config.thresholds:
        raise ValueError(
            f"thresholds: unknown variant {variant!r}; declared: "
            + (", ".join(config.thresholds) or "none"))
    overrides = config.thresholds[variant]
    if not isinstance(overrides, dict) or not overrides:
        raise ValueError(
            f"thresholds[{variant!r}]: expected a non-empty object of "
            f"stage -> params, got {overrides!r}")
    stages = {stage.stage: stage for stage in config.stages}
    merged = {name: dict(stage.params) for name, stage in stages.items()}
    for stage_name, params in overrides.items():
        if stage_name not in stages:
            raise ValueError(
                f"thresholds[{variant!r}]: stage {stage_name!r} is not in "
                f"arm {config.arm}")
        if not isinstance(params, dict) or not params:
            raise ValueError(
                f"thresholds[{variant!r}].{stage_name}: expected a non-empty "
                f"object, got {params!r}")
        merged[stage_name].update(params)
    return ArmConfig(
        arm=config.arm, name=config.name, seed=config.seed,
        stages=[
            StageConfig(stage=stage.stage, service=stage.service,
                        params=merged[stage.stage])
            for stage in config.stages
        ],
        thresholds=dict(config.thresholds))

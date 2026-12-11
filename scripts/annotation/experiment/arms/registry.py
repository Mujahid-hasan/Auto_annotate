"""Build the per-run stage registry from one arm config and its services.

``build_registry(config, services)`` is the composition root of the stage
DAG: for every stage the arm config lists, it builds the stage callable,
binding that stage's parameters and clients once per run.

Per-run is a correctness requirement, not a convenience: ``track`` keeps
one frame of state in its stage object, so a registry shared between runs
would leak the previous run's last frame into the next one. Nothing is
module-level here, and every call returns fresh stage instances.

The service bundle
------------------
``services`` is a mapping (or None) from a name to the object behind it:

* the arm config's own ``service`` names - e.g. ``"yolo11l"`` - each
  resolved to its client (detector, SAM3, VLM...). A stage whose config
  names a service the bundle does not offer is refused at build time,
  naming the stage, the arm and the service: a missing client is never a
  silent None.
* ``"cropper"``: the ``detect`` stage's tile cropper,
  ``cropper(frame_path, tile) -> Path`` (a tile is not a Box, so tiling
  lives inside detect; see ``stages.tile``).
* ``"frame_cropper"``: optional; the ``verify`` stage's padded box cropper,
  ``cropper(frame_path, box, pad) -> str`` returning an encoded JPEG
  payload, defaulting to the real PIL crop (``stages.verify.crop_frame``).
* ``"warper"``: optional; the ``track`` stage's frame-warp estimator,
  defaulting to the ECC warp. Pass None to disable warping.

Stage parameters come from the stage's own config entry: ``tile``'s tile
size/overlap configure ``detect`` (the ``tile`` entry itself is an
explicit passthrough - see :func:`_tile_stage`); ``detect.conf`` is the
detector score floor; ``nms.iou``, ``merge.rule``/``merge.threshold``,
``fuse.rule``/``fuse.iou``, ``track.iou``/``track.min_cc``/``track.require_anchor``,
``verify.pad``/``verify.specs`` and ``find_all.concepts``/``max_new``/
``find_all.min_score`` bind the rest. ``STAGE_PARAMS`` is the complete allow-list per stage: an
arm config is the pre-registered contract, so a key no builder consumes
(a typo like ``ioul``) is rejected here instead of silently falling back
to a default.
"""
from __future__ import annotations

from pathlib import Path
from typing import Mapping

from ..config import ArmConfig, StageConfig
from ..services.detector import CANONICAL_MAP
from ..stages import Box, FrameContext, Stage
from ..stages.detect import DEFAULT_CONF, make_detect
from ..stages.find_all import DEFAULT_MIN_SCORE, make_find_all
from ..stages.fuse import DEFAULT_IOU as FUSE_IOU
from ..stages.fuse import make_fuse
from ..stages.merge import DEFAULT_THRESHOLD as MERGE_THRESHOLD
from ..stages.merge import make_merge
from ..stages.nms import DEFAULT_IOU as NMS_IOU
from ..stages.nms import make_nms
from ..stages.tighten import make_tighten
from ..stages.tile import tile_windows
from ..stages.track import DEFAULT_IOU as TRACK_IOU
from ..stages.track import DEFAULT_MIN_CC, ecc_warper, make_track
from ..stages.verify import (
    DEFAULT_PROTECT_SCORE, DiscriminatorSpec, crop_frame,
    load_discriminator_spec, make_verify)

Services = Mapping[str, object]

# A1's tile geometry, used when an arm has no tile entry.
DEFAULT_TILE = 1024
DEFAULT_TILE_OVERLAP = 0.2

# Bundle keys that are local adapters, not external services.
CROPPER = "cropper"
FRAME_CROPPER = "frame_cropper"
WARPER = "warper"

# The parameters each stage builder actually binds. This is the arm config's
# parameter contract: anything outside it is a typo or a parameter nothing
# consumes, and silently defaulting would corrupt the pre-registration.
STAGE_PARAMS: dict[str, frozenset[str]] = {
    "tile": frozenset({"tile", "overlap"}),
    "detect": frozenset({"conf"}),
    "nms": frozenset({"iou"}),
    "merge": frozenset({"rule", "threshold"}),
    "tighten": frozenset(),
    "verify": frozenset({"specs", "pad", "protect_score"}),
    "find_all": frozenset({"concepts", "max_new", "min_score"}),
    "track": frozenset({"iou", "min_cc", "require_anchor"}),
    "fuse": frozenset({"rule", "iou"}),
}


def _tile_stage() -> Stage:
    """The config's ``tile`` entry as a stage: an explicit passthrough.

    A tile is not a ``Box`` (``Box.cls`` is one of the canonical
    classes), so the ``tile`` entry has no box operation of its own: its
    tile size/overlap are read by :func:`build_registry` when it builds
    ``detect``, and this callable only keeps the DAG entry honest -
    ``run_frame`` iterates every config stage and looks each one up.
    """

    def tile_stage(ctx: FrameContext, boxes: list[Box]) -> list[Box]:
        return boxes

    return tile_stage


def _tile_params(config: ArmConfig) -> tuple[int, float]:
    """Tile size/overlap from the arm's ``tile`` entry (A1's by default)."""
    entry = next(
        (stage for stage in config.stages if stage.stage == "tile"), None)
    if entry is None:
        return DEFAULT_TILE, DEFAULT_TILE_OVERLAP
    size = entry.params.get("tile", DEFAULT_TILE)
    overlap = entry.params.get("overlap", DEFAULT_TILE_OVERLAP)
    # tile_windows owns the validation detect applies every frame; a 1x1
    # frame exercises it now, so a bad tile entry fails at build time.
    tile_windows((1, 1), size, overlap)
    return size, overlap


def _service(stage: StageConfig, services: Services, arm: str) -> object:
    """The client for a stage's configured service, or a clear error."""
    if stage.service is None:
        raise ValueError(
            f"arm {arm}: stage {stage.stage!r} needs a service name in its "
            "config")
    client = services.get(stage.service)
    if client is None:
        offered = ", ".join(sorted(services)) or "nothing"
        raise ValueError(
            f"arm {arm}: stage {stage.stage!r} needs service "
            f"{stage.service!r}, but the service bundle offers {offered}")
    return client


def _collaborator(
        services: Services, key: str, stage: str, arm: str) -> object:
    """A non-service adapter (cropper...) a stage cannot run without."""
    value = services.get(key)
    if value is None:
        raise ValueError(
            f"arm {arm}: stage {stage!r} needs {key!r} in the service bundle")
    return value


def _canonical_class(name: str) -> str:
    """The canonical class for a config key or a yaml ``meta.class``.

    The discriminator yamls name classes in the dataset vocabulary
    (``concrete_mixer_truck``) while the experiment's boxes use the
    canonical names (``mixer``). ``services.detector.CANONICAL_MAP`` is the
    one place that raw -> canonical translation is written down, so it is
    reused here rather than copied.
    """
    key = name.strip().lower()
    return CANONICAL_MAP.get(key, key)


def _verify_specs(
        stage: StageConfig, arm: str) -> dict[str, DiscriminatorSpec]:
    """Load ``params.specs``: box class -> discriminator yaml path.

    A yaml's ``meta.class`` may use the dataset vocabulary; both sides are
    canonicalized before they are compared (see :func:`_canonical_class`),
    and the spec is stored under the canonical class the stage looks up.
    Two entries for one canonical class are rejected: only one could ever
    be used.
    """
    raw = stage.params.get("specs")
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            f"arm {arm}: stage 'verify' needs params.specs, a mapping of "
            "box class -> discriminator yaml path")
    specs: dict[str, DiscriminatorSpec] = {}
    for cls, path in raw.items():
        if not isinstance(cls, str) or not cls.strip():
            raise ValueError(
                f"arm {arm}: verify spec class is not a name: {cls!r}")
        if not isinstance(path, (str, Path)):
            raise ValueError(
                f"arm {arm}: verify spec for class {cls!r} is not a path: "
                f"{path!r}")
        spec = load_discriminator_spec(path)
        canonical = _canonical_class(cls)
        if _canonical_class(spec.cls) != canonical:
            raise ValueError(
                f"arm {arm}: verify spec for class {cls!r} is for "
                f"{spec.cls!r} ({path})")
        if canonical in specs:
            raise ValueError(
                f"arm {arm}: verify specs name class {canonical!r} twice "
                f"({path})")
        specs[canonical] = spec
    return specs


def _build_stage(stage: StageConfig, config: ArmConfig,
                 services: Services, tile: tuple[int, float]) -> Stage:
    """Build one config stage, binding its params and clients."""
    name = stage.stage
    arm = config.arm
    params = stage.params
    allowed = STAGE_PARAMS.get(name)
    if allowed is not None:
        unknown = sorted(set(params) - allowed)
        if unknown:
            key = unknown[0]
            raise ValueError(
                f"arm {arm}: stage {name!r}: unknown parameter {key!r} "
                f"(value {params[key]!r}); bound parameters: "
                + (", ".join(sorted(allowed)) or "none"))
    if name == "tile":
        return _tile_stage()
    if name == "detect":
        return make_detect(
            _service(stage, services, arm),
            _collaborator(services, CROPPER, name, arm),
            tile_size=tile[0], overlap=tile[1],
            conf=params.get("conf", DEFAULT_CONF))
    if name == "nms":
        return make_nms(params.get("iou", NMS_IOU))
    if name == "merge":
        return make_merge(
            params.get("rule", "containment"),
            threshold=params.get("threshold", MERGE_THRESHOLD))
    if name == "tighten":
        return make_tighten(_service(stage, services, arm))
    if name == "verify":
        return make_verify(
            _service(stage, services, arm), _verify_specs(stage, arm),
            cropper=services.get(FRAME_CROPPER, crop_frame),
            pad=params.get("pad", 0.0),
            protect_score=params.get("protect_score", DEFAULT_PROTECT_SCORE))
    if name == "find_all":
        for key in ("concepts", "max_new"):
            if key not in params:
                raise ValueError(
                    f"arm {arm}: stage 'find_all' needs params.{key}")
        return make_find_all(
            _service(stage, services, arm), params["concepts"],
            max_new=params["max_new"],
            min_score=params.get("min_score", DEFAULT_MIN_SCORE))
    if name == "track":
        warper = services[WARPER] if WARPER in services else ecc_warper
        return make_track(
            warper, iou_threshold=params.get("iou", TRACK_IOU),
            min_cc=params.get("min_cc", DEFAULT_MIN_CC),
            require_anchor=params.get("require_anchor", False))
    if name == "fuse":
        return make_fuse(
            params.get("rule", "all"),
            iou_threshold=params.get("iou", FUSE_IOU))
    raise ValueError(
        f"arm {arm}: stage {name!r} is not implemented by the registry")


def build_registry(
        config: ArmConfig,
        services: Services | None = None) -> dict[str, Stage]:
    """Build one fresh registry for one run of ``config``.

    Returns stage name -> callable in config order. Every stage is built
    anew (stateful stages included), and a stage the registry does not
    implement, a stage without its service, or a duplicate stage is
    refused with an error naming the arm and the stage.
    """
    if services is None:
        services = {}
    if not isinstance(services, Mapping):
        raise ValueError(
            "services: expected a mapping of name -> client, got "
            f"{type(services).__name__}")
    tile = _tile_params(config)
    registry: dict[str, Stage] = {}
    for stage in config.stages:
        if stage.stage in registry:
            raise ValueError(
                f"arm {config.arm}: duplicate stage {stage.stage!r}")
        registry[stage.stage] = _build_stage(stage, config, services, tile)
    return registry

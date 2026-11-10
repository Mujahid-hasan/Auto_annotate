#!/usr/bin/env python3
"""Stage a class scoring set: split, opaque ids, prompts.

Read-only against the dataset. Everything it writes lives under the
experiment output base (``reports/<experiment>/<class>/``, outside both
dataset folders):

  split.json                  counts, seed, algorithm; held-back side has sizes only
  manifest_working.jsonl      the runner's input: crop id + bytes metadata, no labels
  mapping_working.json        local id -> (image path, box index); never sent out
  mapping_examples.json       local example slot -> design tile; never sent out
  prompts/arm-a-definition-only.txt
  prompts/arm-b-definition-plus-examples.txt
  prompts.json                sha256 of both rendered prompts (+ example image hashes)
  staged/<crop-id>.jpg        working-set crop bytes, opaque names (gitignored)
  examples/<slot>.jpg         arm-B example bytes, opaque names (gitignored)

Rules enforced here, from docs/verification/PHASE-0-PLAN.md and HANDOFF.md:

  * identity is (image path, positional box index) -- never ``key``, never the
    crop filename;
  * status comes from annotations.json, never from a folder name;
  * the split unit is the image, and images sharing a basename stem are one unit;
  * no human label appears in a staged identifier, filename or directory name;
  * the held-back side gets counts, never a manifest -- ticket 09 re-derives it
    from the recorded seed and algorithm;
  * the working manifest is label-free, so a runner cannot read a label even by
    accident. The id -> crop mapping stays local.

Exit code 1 and a loud message on any integrity failure. No server, no GPU.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

import yaml
from PIL import Image

import pipeline
from preflight import (
    IntegrityError,
    assert_unique_crop_paths,
    load_boxes,
    load_spent,
    partition_boxes,
)

DEFAULT_SEED = "20261108"
TARGET_HELD_BACK_FRACTION = 0.25

LABEL_TOKENS = ("good", "bad", "unjudged")
MANIFEST_KEYS = {"crop_id", "file", "sha256", "bytes", "width", "height"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IntegrityError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 with LF endings so the file hash equals the text hash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def write_json(path: Path, payload: dict) -> None:
    write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Split units and the deterministic split
# ---------------------------------------------------------------------------


def split_units(boxes) -> list[tuple[str, list[str]]]:
    """Group every image by basename stem; a stem is one split unit.

    Two images with the same basename can never be separated. The unit key is
    the lexicographically first image path, so ordering does not depend on
    annotations file order.
    """
    by_stem: dict[str, set[str]] = defaultdict(set)
    for box in boxes:
        by_stem[PurePosixPath(box.image).stem].add(box.image)
    units = [(stem, sorted(images)) for stem, images in by_stem.items()]
    units.sort(key=lambda unit: unit[1][0])
    return units


def split_by_image(eligible, units, seed: str) -> tuple[set[str], set[str]]:
    """Return (working images, held-back images).

    Deterministic pseudo-shuffle: sort units by sha256("<seed>|<first image>").
    Then walk that order and put a unit on the held-back side when doing so
    moves the held-back box count closer to the 25% target. No RNG, so the same
    seed reproduces the same sealed set on any Python version.
    """
    boxes_per_image: dict[str, int] = defaultdict(int)
    for box in eligible:
        boxes_per_image[box.image] += 1

    eligible_images = set(boxes_per_image)
    target = round(len(eligible) * TARGET_HELD_BACK_FRACTION)

    ordered = sorted(
        units,
        key=lambda unit: sha256_text(f"{seed}|{unit[1][0]}"),
    )

    held_back: set[str] = set()
    held_boxes = 0
    for _stem, images in ordered:
        live = [image for image in images if image in eligible_images]
        if not live:
            continue
        size = sum(boxes_per_image[image] for image in live)
        if abs(held_boxes + size - target) < abs(held_boxes - target):
            held_back.update(live)
            held_boxes += size

    working = eligible_images - held_back
    return working, held_back


def assert_split(eligible, units, working: set[str], held_back: set[str]) -> None:
    eligible_ids = {box.box_id for box in eligible}
    working_ids = {b.box_id for b in eligible if b.image in working}
    held_ids = {b.box_id for b in eligible if b.image in held_back}

    require(not (working & held_back), "an image is on both sides of the split")
    require(
        working_ids | held_ids == eligible_ids,
        "the split dropped or invented eligible boxes",
    )
    require(len(working_ids) + len(held_ids) == len(eligible), "boxes double-counted")

    for stem, images in units:
        live = {image for image in images if image in working or image in held_back}
        if len(live) > 1:
            require(
                live <= working or live <= held_back,
                f"basename unit {stem!r} was split across sides: {sorted(live)}",
            )


# ---------------------------------------------------------------------------
# Opaque identifiers
# ---------------------------------------------------------------------------


def allocate_crop_ids(eligible) -> dict[str, str]:
    """c0001.. in (image path, box index) order. Label-independent by design."""
    ordered = sorted(eligible, key=lambda box: (box.image, box.index))
    return {
        box.box_id: f"c{number:04d}"
        for number, box in enumerate(ordered, start=1)
    }


def assert_label_free(names: list[str], records: list[dict]) -> None:
    """Fail if a staged name or a non-hash manifest value carries a label."""
    violations: list[str] = []
    for name in names:
        lowered = name.lower()
        for token in LABEL_TOKENS:
            if token in lowered:
                violations.append(f"name {name!r} contains {token!r}")
    for record in records:
        for key, value in record.items():
            if key == "sha256" or not isinstance(value, str):
                continue
            lowered = value.lower()
            for token in LABEL_TOKENS:
                if token in lowered:
                    violations.append(f"{key}={value!r} contains {token!r}")
    require(not violations, "label leaked into the staged set: " + "; ".join(violations[:5]))


# ---------------------------------------------------------------------------
# Staging files
# ---------------------------------------------------------------------------


def image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def stage_file(source: Path, destination: Path) -> tuple[str, int]:
    """Copy bytes unchanged, then prove the copy is byte-identical."""
    require(source.is_file(), f"missing crop file: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    source_bytes = source.read_bytes()
    copied_bytes = destination.read_bytes()
    require(
        source_bytes == copied_bytes,
        f"staged copy differs from source: {source} -> {destination}",
    )
    return sha256_bytes(copied_bytes), len(copied_bytes)


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------


def fold(text: str) -> str:
    return " ".join(text.split())


def block(text: str) -> str:
    """Dedent-free block cleanup: drop provenance comments and blank runs."""
    kept: list[str] = []
    for line in text.strip().splitlines():
        line = line.rstrip()
        if line.lstrip().startswith("#"):
            continue
        if line == "" and (not kept or kept[-1] == ""):
            continue
        kept.append(line)
    while kept and kept[-1] == "":
        kept.pop()
    return "\n".join(kept)


def checklist_parts(checklist: list[dict]) -> tuple[str, str]:
    block_lines: list[str] = []
    schema_parts: list[str] = []
    for item in checklist:
        options = item.get("options") or ["yes", "no", "unsure"]
        block_lines.append(
            f"- {item['key']} ({' / '.join(options)}): {item['question']}"
        )
        schema_parts.append(f'"{item["key"]}": "' + " | ".join(options) + '"')
    return "\n".join(block_lines), "{" + ", ".join(schema_parts) + "}"


def normalise(text: str) -> str:
    lines = [line.rstrip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line == "" and out and out[-1] == "":
            continue
        out.append(line)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + "\n"


def render_prompt(cfg: dict, templates: dict, examples: list[dict] | None) -> str:
    checklist_block, checklist_schema = checklist_parts(cfg["checklist"])

    examples_section = ""
    if examples is not None:
        examples_block = "\n".join(
            f'Example {item["slot"]} — verdict "{item["status"]}".'
            for item in examples
        )
        section = templates["examples_section"].format(
            examples_block=examples_block
        )
        examples_section = "\n" + normalise(section).rstrip("\n")

    rendered = templates["verification_prompt"].format(
        display_name=cfg["display_name"],
        must_have=fold(cfg["must_have"]),
        accept=block(cfg["accept"]),
        reject=block(cfg["reject"]),
        confusable=", ".join(cfg["confusable"]),
        examples_section=examples_section,
        checklist_block=checklist_block,
        checklist_schema=checklist_schema,
    )
    return normalise(rendered)


# ---------------------------------------------------------------------------
# Independent check of the written artifacts
# ---------------------------------------------------------------------------


def verify_stage(args, root: Path) -> int:
    """Re-read the artifacts and prove every ticket-05 invariant from them."""
    ctx = pipeline.context_from_args(args)
    cfg = ctx.cfg
    config = ctx.config
    templates = config["templates"]
    out = ctx.out_dir
    pins = ctx.expected_counts
    example_pins = cfg.get("example_counts", {})

    entries = json.loads(
        (ctx.dataset_dir / "annotations.json").read_text(encoding="utf-8")
    )
    boxes = load_boxes(entries)
    spent = load_spent(root / cfg["exclusion_file"])
    eligible = partition_boxes(boxes, spent).eligible
    assert_unique_crop_paths(eligible)

    units = split_units(boxes)
    working, held_back = split_by_image(eligible, units, args.seed)
    assert_split(eligible, units, working, held_back)

    ids = allocate_crop_ids(eligible)
    status_by_id = {box.box_id: box.status for box in eligible}
    working_boxes = [box for box in eligible if box.image in working]
    held_back_boxes = [box for box in eligible if box.image in held_back]

    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    manifest = [
        json.loads(line)
        for line in (out / "manifest_working.jsonl")
        .read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    mapping = json.loads(
        (out / "mapping_working.json").read_text(encoding="utf-8")
    )["entries"]
    example_mapping = json.loads(
        (out / "mapping_examples.json").read_text(encoding="utf-8")
    )["entries"]
    prompts = json.loads((out / "prompts.json").read_text(encoding="utf-8"))

    checks: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        require(condition, f"{label}: {detail}")
        checks.append(f"OK  {label}" + (f" — {detail}" if detail else ""))

    expected_eligible = pins.get("eligible_boxes", split["eligible"]["boxes"])
    check(f"eligible pool matches the recorded count ({expected_eligible} boxes)",
          len(eligible) == expected_eligible
          and len(working_boxes) + len(held_back_boxes) == expected_eligible,
          f"{len(eligible)} boxes / {len({b.image for b in eligible})} images")
    check("seed reproduces the recorded sizes",
          (len(working_boxes), len(held_back_boxes))
          == (split["working"]["boxes"], split["held_back"]["boxes"]),
          f"{len(working_boxes)} working / {len(held_back_boxes)} held back")
    expected_held = pins.get("held_back_boxes", split["held_back"]["boxes"])
    check("held-back size matches the recorded plan", len(held_back_boxes) == expected_held,
          f"{len(held_back_boxes)} boxes")
    checks.append("OK  split units are whole images — assert_split passed")

    # working manifest is label-free and complete
    staged_dir = out / "staged"
    staged_names = sorted(path.name for path in staged_dir.iterdir())
    assert_label_free(staged_names, manifest)
    checks.append(
        f"OK  staged names and manifest carry no label — "
        f"{len(staged_names)} names, {len(manifest)} records"
    )
    check("manifest has one record per working crop",
          len(manifest) == pins.get("working_boxes", split["working"]["boxes"]),
          f"{len(manifest)} records")
    check("manifest is in the label-free schema",
          all(set(record) == MANIFEST_KEYS for record in manifest),
          ", ".join(sorted(MANIFEST_KEYS)))
    check("manifest ids match staged filenames",
          {record["crop_id"] for record in manifest}
          == {name[:-4] for name in staged_names},
          f"{len(manifest)} ids")

    bad_bytes = []
    for record in manifest:
        path = out / record["file"]
        data = path.read_bytes()
        if (sha256_bytes(data) != record["sha256"]
                or len(data) != record["bytes"]
                or image_size(path) != (record["width"], record["height"])):
            bad_bytes.append(record["crop_id"])
    check("staged bytes, hashes and sizes match the manifest", not bad_bytes,
          f"{len(manifest)} files")

    # local mapping: every working crop exactly once, nothing else
    check("mapping covers the working set exactly once",
          len(mapping) == len(manifest)
          and {entry["crop_id"] for entry in mapping}
          == {record["crop_id"] for record in manifest},
          f"{len(mapping)} entries")
    check("mapping images are exactly the working images",
          {entry["image"] for entry in mapping} == working,
          f"{len(working)} images")
    check("mapping identity is (image path, box index)",
          all(status_by_id.get(entry["box_id"]) == entry["status"]
              and entry["box_id"] == f"{entry['image']}::{entry['box_index']}"
              for entry in mapping),
          "box_id == image::box_index for all entries")
    missing_sources = [
        entry["crop_id"] for entry in mapping
        if not (ctx.dataset_dir / entry["source_crop"]).is_file()
    ]
    check("mapping source crops resolve on disk", not missing_sources,
          f"{len(mapping)} paths")

    # held-back side: sizes only
    held_ids = {ids[box.box_id] for box in held_back_boxes}
    manifest_ids = {record["crop_id"] for record in manifest}
    check("no held-back crop id in the manifest", not (held_ids & manifest_ids),
          f"{len(held_ids)} held-back ids")
    check("no held-back crop id in the local mapping",
          not (held_ids & {entry["crop_id"] for entry in mapping}))
    check("no held-back crop was staged",
          not any((staged_dir / f"{crop_id}.jpg").exists() for crop_id in held_ids))
    check("no held-back manifest exists",
          not any((out / name).exists() for name in (
              "manifest_held_back.jsonl", "mapping_held_back.json",
              "held_back.json",
          )),
          "only sizes in split.json")

    # arm-B examples
    n_examples = example_pins.get("total", len(example_mapping))
    n_good_examples = example_pins.get("good", n_examples // 2)
    check(f"{n_examples} examples are mapped", len(example_mapping) == n_examples)
    check(f"example slots are x01..x{n_examples:02d}",
          {entry["slot"] for entry in example_mapping}
          == {f"x{number:02d}" for number in range(1, n_examples + 1)})
    check(f"examples are {n_good_examples} good + {n_examples - n_good_examples} bad",
          sum(entry["status"] == "good" for entry in example_mapping) == n_good_examples
          and sum(entry["status"] == "bad" for entry in example_mapping)
          == n_examples - n_good_examples)
    check("every example box is spent",
          all(entry["box_id"] in spent for entry in example_mapping),
          f"{len(example_mapping)} design-set boxes")
    bad_example_bytes = [
        entry["slot"] for entry in example_mapping
        if not (out / entry["staged"]).is_file()
        or sha256_bytes((out / entry["staged"]).read_bytes()) != entry["sha256"]
    ]
    check("example bytes match their hashes", not bad_example_bytes)

    # prompts: re-render from the config, compare to file and to record
    rendered_examples = [
        {"slot": entry["slot"], "status": entry["status"]}
        for entry in sorted(example_mapping, key=lambda entry: entry["slot"])
    ]
    prompt_a = render_prompt(cfg, templates, None)
    prompt_b = render_prompt(cfg, templates, rendered_examples)
    prompt_a_file = out / prompts["arm_a"]["file"]
    prompt_b_file = out / prompts["arm_b"]["file"]
    check("prompt A re-renders to the recorded hash",
          sha256_text(prompt_a) == prompts["arm_a"]["prompt_sha256"],
          prompts["arm_a"]["prompt_sha256"])
    check("prompt B re-renders to the recorded hash",
          sha256_text(prompt_b) == prompts["arm_b"]["prompt_sha256"],
          prompts["arm_b"]["prompt_sha256"])
    check("prompt A file bytes match its hash",
          sha256_bytes(prompt_a_file.read_bytes()) == sha256_text(prompt_a))
    check("prompt B file bytes match its hash",
          sha256_bytes(prompt_b_file.read_bytes()) == sha256_text(prompt_b))
    check("the two arms differ", prompt_a != prompt_b)
    check("arm A carries no examples",
          "Ten labelled examples" not in prompt_a
          and "Example x" not in prompt_a)
    check(f"arm B names {n_examples} example slots",
          sum(prompt_b.count(f"Example x{number:02d}")
              for number in range(1, n_examples + 1)) == n_examples)
    example_hashes = {entry["slot"]: entry["sha256"] for entry in example_mapping}
    check("arm B records every example image hash",
          all(item["sha256"] == example_hashes[item["slot"]]
              for item in prompts["arm_b"]["examples"]),
          f"{len(example_hashes)} images")

    print(f"=== Verify staged {ctx.class_name} set ===")
    for line in checks:
        print(line)
    print(f"\nVERIFY OK: {len(checks)} checks, all real output above.")
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(parser)
    parser.add_argument("--arm-b-examples", type=Path, default=None,
                        help="default: example_spec_file from the class config")
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--verify", action="store_true",
                        help="re-read the written artifacts and prove the "
                             "ticket-05 invariants; writes nothing")
    args = parser.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    args.out_dir = ctx.out_dir
    if args.arm_b_examples is None:
        args.arm_b_examples = ctx.example_spec_file

    if args.verify:
        return verify_stage(args, root)

    cfg = ctx.cfg
    config = ctx.config
    templates = config["templates"]
    pins = ctx.expected_counts
    example_pins = cfg.get("example_counts", {})

    dataset_dir = ctx.dataset_dir
    annotations = dataset_dir / "annotations.json"
    crops_dir = dataset_dir / "crops"
    design_set = root / cfg["exclusion_file"]

    entries = json.loads(annotations.read_text(encoding="utf-8"))
    boxes = load_boxes(entries)
    spent = load_spent(design_set)
    partition = partition_boxes(boxes, spent)
    eligible = partition.eligible
    assert_unique_crop_paths(eligible)

    if "eligible_boxes" in pins:
        require(
            len(eligible) == pins["eligible_boxes"],
            f"eligible pool is {len(eligible)}, expected "
            f"{pins['eligible_boxes']}; re-run the integrity preflight before staging",
        )

    missing = [box for box in eligible if not (crops_dir / box.crop_rel).is_file()]
    require(
        not missing,
        f"{len(missing)} eligible box(es) have no crop file; "
        f"first 5: {[box.box_id for box in missing[:5]]}",
    )

    units = split_units(boxes)
    working, held_back = split_by_image(eligible, units, args.seed)
    assert_split(eligible, units, working, held_back)

    working_boxes = sum(1 for box in eligible if box.image in working)
    held_back_boxes = sum(1 for box in eligible if box.image in held_back)
    for side, count in (("held_back", held_back_boxes), ("working", working_boxes)):
        if side + "_boxes" in pins:
            require(
                count == pins[side + "_boxes"],
                f"{side} side is {count} boxes, expected "
                f"{pins[side + '_boxes']}; the split moved",
            )

    eligible_images = {box.image for box in eligible}
    unit_has_multiple = [stem for stem, images in units if len(images) > 1]
    multi_image_units_in_pool = [
        stem for stem, images in units
        if sum(1 for image in images if image in eligible_images) > 1
    ]

    # -- opaque ids ---------------------------------------------------------
    ids = allocate_crop_ids(eligible)
    require(len(set(ids.values())) == len(eligible), "duplicate crop id")

    # -- stage working crops ------------------------------------------------
    staged_dir = args.out_dir / "staged"
    examples_dir = args.out_dir / "examples"
    for generated in (staged_dir, examples_dir):
        if generated.exists():
            shutil.rmtree(generated)
        generated.mkdir(parents=True)

    manifest: list[dict] = []
    mapping: list[dict] = []
    for box in sorted((b for b in eligible if b.image in working),
                      key=lambda b: ids[b.box_id]):
        crop_id = ids[box.box_id]
        source = crops_dir / box.crop_rel
        staged = staged_dir / f"{crop_id}.jpg"
        digest, size = stage_file(source, staged)
        width, height = image_size(staged)
        manifest.append({
            "crop_id": crop_id,
            "file": f"staged/{crop_id}.jpg",
            "sha256": digest,
            "bytes": size,
            "width": width,
            "height": height,
        })
        mapping.append({
            "crop_id": crop_id,
            "box_id": box.box_id,
            "image": box.image,
            "box_index": box.index,
            "status": box.status,
            "source_crop": box.crop_display,
            "staged": f"staged/{crop_id}.jpg",
            "sha256": digest,
        })

    require(
        len({record["crop_id"] for record in manifest}) == working_boxes,
        "manifest lost or duplicated a working crop",
    )
    require(
        all(set(record) == MANIFEST_KEYS for record in manifest),
        "working manifest grew a field outside the label-free schema",
    )

    # -- stage arm-B examples ----------------------------------------------
    example_spec = json.loads(
        args.arm_b_examples.read_text(encoding="utf-8")
    )["examples"]
    design = json.loads(design_set.read_text(encoding="utf-8"))["crops"]
    design_by_tile = {item["tile"]: item for item in design}

    require(len(example_spec) > 0, "arm B needs at least one example")
    if "total" in example_pins:
        require(len(example_spec) == example_pins["total"],
                f"arm B needs exactly {example_pins['total']} examples")
    n_good = sum(1 for item in example_spec if item["status"] == "good")
    n_bad = sum(1 for item in example_spec if item["status"] == "bad")
    require(n_good + n_bad == len(example_spec),
            "every example must be good or bad")
    if "good" in example_pins:
        require(n_good == example_pins["good"],
                f"arm B must have {example_pins['good']} good + "
                f"{len(example_spec) - example_pins['good']} bad examples")
    require(
        len({item["slot"] for item in example_spec}) == len(example_spec),
        "example slots are not unique",
    )

    examples: list[dict] = []
    example_mapping: list[dict] = []
    for item in example_spec:
        source_entry = design_by_tile.get(item["tile"])
        require(
            source_entry is not None,
            f"example tile {item['tile']} is not in the design set",
        )
        require(
            source_entry["status"] == item["status"],
            f"example tile {item['tile']} status drift: "
            f"{source_entry['status']} != {item['status']}",
        )
        box_id = f"{source_entry['image']}::{source_entry['box_index']}"
        require(box_id in spent, f"example tile {item['tile']} is not spent")
        crop_rel = (
            f"{source_entry['status']}/{ctx.class_name}/"
            f"{PurePosixPath(source_entry['image']).stem}"
            f"__{source_entry['box_index']}.jpg"
        )
        staged = examples_dir / f"{item['slot']}.jpg"
        digest, size = stage_file(crops_dir / crop_rel, staged)
        width, height = image_size(staged)
        examples.append({
            "slot": item["slot"],
            "status": item["status"],
            "sha256": digest,
            "bytes": size,
            "width": width,
            "height": height,
        })
        example_mapping.append({
            "slot": item["slot"],
            "tile": item["tile"],
            "category": item["category"],
            "box_id": box_id,
            "image": source_entry["image"],
            "box_index": source_entry["box_index"],
            "status": source_entry["status"],
            "source_crop": f"crops/{crop_rel}",
            "staged": f"examples/{item['slot']}.jpg",
            "sha256": digest,
        })

    # -- label-free check ---------------------------------------------------
    staged_names = sorted(path.name for path in staged_dir.iterdir())
    example_names = sorted(path.name for path in examples_dir.iterdir())
    assert_label_free(staged_names + example_names, manifest)

    # -- prompts ------------------------------------------------------------
    prompt_a = render_prompt(cfg, templates, None)
    prompt_b = render_prompt(cfg, templates, examples)
    prompt_a_path = args.out_dir / "prompts" / "arm-a-definition-only.txt"
    prompt_b_path = args.out_dir / "prompts" / "arm-b-definition-plus-examples.txt"
    write_text(prompt_a_path, prompt_a)
    write_text(prompt_b_path, prompt_b)

    require(
        sha256_bytes(prompt_a_path.read_bytes()) == sha256_text(prompt_a),
        "prompt A file hash differs from its rendered text hash",
    )
    require(
        sha256_bytes(prompt_b_path.read_bytes()) == sha256_text(prompt_b),
        "prompt B file hash differs from its rendered text hash",
    )
    require(prompt_a != prompt_b, "the two arms rendered the same text")

    prompts = {
        "generated_by": "scripts/stage.py",
        "class": ctx.class_name,
        "definition": cfg.get(
            "definition_file",
            f"docs/verification/{ctx.class_name}-definition.md",
        ),
        "template_source": "configs/classes.yaml",
        "arm_a": {
            "name": "definition_only",
            "file": "prompts/arm-a-definition-only.txt",
            "prompt_sha256": sha256_text(prompt_a),
            "examples": [],
        },
        "arm_b": {
            "name": "definition_plus_examples",
            "file": "prompts/arm-b-definition-plus-examples.txt",
            "prompt_sha256": sha256_text(prompt_b),
            "examples": [
                {"slot": item["slot"], "sha256": item["sha256"]}
                for item in examples
            ],
        },
    }

    # -- writes -------------------------------------------------------------
    write_text(
        args.out_dir / "manifest_working.jsonl",
        "".join(json.dumps(record, sort_keys=True) + "\n" for record in manifest),
    )
    write_json(args.out_dir / "mapping_working.json", {
        "generated_by": "scripts/stage.py",
        "note": "LOCAL ONLY. Never send this file to the inference server.",
        "entries": mapping,
    })
    write_json(args.out_dir / "mapping_examples.json", {
        "generated_by": "scripts/stage.py",
        "note": "LOCAL ONLY. Never send this file to the inference server.",
        "entries": example_mapping,
    })
    write_json(args.out_dir / "prompts.json", prompts)

    eligible_ids = sorted(box.box_id for box in eligible)
    split = {
        "generated_by": "scripts/stage.py",
        "dataset": cfg["dataset_dir"],
        "seed": args.seed,
        "algorithm": (
            "group images by basename stem; sort units by "
            "sha256('<seed>|<lexicographically first image path>'); assign a "
            "unit to the held-back side when it moves that side's box count "
            "closer to 25% of the eligible pool"
        ),
        "target_held_back_fraction": TARGET_HELD_BACK_FRACTION,
        "eligible": {
            "boxes": len(eligible),
            "images": len(eligible_images),
            "boxes_good": sum(1 for box in eligible if box.status == "good"),
            "boxes_bad": sum(1 for box in eligible if box.status == "bad"),
            "box_ids_sha256": sha256_text("\n".join(eligible_ids) + "\n"),
        },
        "working": {
            "boxes": working_boxes,
            "images": len(working),
        },
        "held_back": {
            "boxes": held_back_boxes,
            "images": len(held_back),
        },
        "basename_grouping": {
            "units": len(units),
            "units_with_multiple_images": len(unit_has_multiple),
            "multi_image_units_in_eligible_pool": len(multi_image_units_in_pool),
            "note": cfg.get(
                "basename_grouping_note",
                "Images sharing a basename stem are one split unit by rule and "
                "can never be separated across sides.",
            ),
        },
    }
    write_json(args.out_dir / "split.json", split)

    # -- summary ------------------------------------------------------------
    print(f"=== Stage: {ctx.class_name} ===")
    print(f"config                : {args.config} ({ctx.class_name})")
    print(f"dataset               : {cfg['dataset_dir']}")
    print(f"eligible              : {len(eligible):>5} boxes / "
          f"{len(eligible_images):>3} images "
          f"(good {split['eligible']['boxes_good']} / "
          f"bad {split['eligible']['boxes_bad']})")
    print(f"working               : {working_boxes:>5} boxes / "
          f"{len(working):>3} images")
    print(f"held back             : {held_back_boxes:>5} boxes / "
          f"{len(held_back):>3} images   (sizes only; no manifest)")
    if pins:
        print(f"expected              : {pins.get('working_boxes', working_boxes)} "
              f"working / {pins.get('held_back_boxes', held_back_boxes)} "
              f"held back -> MATCH")
    print(f"basename collision    : {len(multi_image_units_in_pool)} multi-image "
          f"units reach the eligible pool (rule applied to "
          f"{len(unit_has_multiple)} groups)")
    print(f"label tokens          : 0 in {len(staged_names) + len(example_names)} "
          f"staged names and {len(manifest)} manifest records")
    print(f"prompt A sha256       : {prompts['arm_a']['prompt_sha256']}")
    print(f"prompt B sha256       : {prompts['arm_b']['prompt_sha256']}")
    print(f"wrote                 : {args.out_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IntegrityError, ValueError, KeyError) as exc:
        print(f"STAGE FAILURE: {exc}", file=sys.stderr)
        raise SystemExit(1)

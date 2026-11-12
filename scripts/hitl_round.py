#!/usr/bin/env python3
"""Working-only HITL round tooling (ticket 12a).

This module owns the narrow artifact authority used by later HITL rounds.  It
never accepts a held-back manifest, a sealed artifact, an arbitrary crop path,
or a score source chosen by the caller.  Semantic roles resolve to fixed paths
under one run root; crop bytes resolve only through manifest_working.jsonl.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from PIL import Image, ImageDraw, ImageFont

import dry_run
import pipeline
import run_discovery as rd
import run_measurement as rm
import score_measurement as sm
import stage


QUEUE_COLUMNS = (
    "round", "crop_id", "view_command", "source_arm", "confidence",
    "seen_class", "reason", "target_part", "competing_structure",
    "crop_quality", "target_fully_in_frame",
    "selected_arm_gate_violation", "label_directive",
)
ROUND_LIMIT = 2
CARD_FIELDS = (
    "display_name", "must_have", "accept", "reject", "confusable",
    "checklist",
)
ARM_KEYS = ("arm_a", "arm_b", "arm_c")


class ScopeError(RuntimeError):
    """An artifact is outside the structural working-set allowlist."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ScopeError(message)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8")


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScopeError(f"cannot read valid JSON from {path}: {exc}") from exc
    require(isinstance(value, dict), f"expected a JSON object in {path}")
    return value


def read_jsonl(path: Path) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines if line.strip()]
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScopeError(f"cannot read valid JSONL from {path}: {exc}") from exc
    require(all(isinstance(row, dict) for row in rows),
            f"expected JSON objects in {path}")
    return rows


def _safe_manifest_rel(value: object) -> str:
    require(isinstance(value, str) and value,
            "working manifest has a missing crop path")
    rel = PurePosixPath(value)
    require(not rel.is_absolute() and ".." not in rel.parts,
            f"working manifest path traversal is forbidden: {value!r}")
    require(len(rel.parts) == 2 and rel.parts[0] == "staged",
            f"working manifest crop path is outside staged/: {value!r}")
    return rel.as_posix()


@dataclass(frozen=True)
class WorkingScope:
    """Resolve semantic working artifacts and manifest-listed crop bytes only."""

    ctx: object

    def __post_init__(self) -> None:
        root = Path(self.ctx.out_dir).resolve()
        manifest_path = root / "manifest_working.jsonl"
        require(manifest_path.is_file(),
                f"missing working manifest: {manifest_path}")
        manifest = read_jsonl(manifest_path)
        require(bool(manifest), "working manifest is empty")

        by_id: dict[str, dict] = {}
        crop_paths: dict[Path, dict] = {}
        for row in manifest:
            crop_id = row.get("crop_id")
            require(isinstance(crop_id, str) and crop_id,
                    "working manifest has a missing crop_id")
            require(crop_id not in by_id,
                    f"duplicate crop_id in working manifest: {crop_id}")
            rel = _safe_manifest_rel(row.get("file"))
            crop_path = (root / Path(*PurePosixPath(rel).parts)).resolve()
            try:
                crop_path.relative_to(root)
            except ValueError as exc:
                raise ScopeError(
                    f"working manifest crop escapes run root: {rel}") from exc
            require(crop_path not in crop_paths,
                    f"duplicate crop path in working manifest: {rel}")
            digest = row.get("sha256")
            require(isinstance(digest, str) and len(digest) == 64,
                    f"working manifest has invalid sha256 for {crop_id}")
            by_id[crop_id] = row
            crop_paths[crop_path] = row

        semantic = {
            manifest_path.resolve(),
            (root / "mapping_working.json").resolve(),
            (root / "mapping_examples.json").resolve(),
            (root / "measurement.jsonl").resolve(),
            (root / "scores.json").resolve(),
            (root / "prompts.json").resolve(),
            (root / "dry_run_prep.json").resolve(),
            (root / "hitl" / "freeze.json").resolve(),
            (root / "prompts" / "arm-a-definition-only.txt").resolve(),
            (root / "prompts" /
             "arm-b-definition-plus-examples.txt").resolve(),
            (root / "prompts" /
             "arm-c-definition-plus-more-examples.txt").resolve(),
        }
        prompt_rels = (
            Path("prompts") / "arm-a-definition-only.txt",
            Path("prompts") / "arm-b-definition-plus-examples.txt",
            Path("prompts") / "arm-c-definition-plus-more-examples.txt",
        )
        for version in range(ROUND_LIMIT + 1):
            version_dir = root / "hitl" / "cards" / f"v{version:02d}"
            semantic.update({
                (version_dir / "card.json").resolve(),
                (version_dir / "prompts.json").resolve(),
                (version_dir / "record.json").resolve(),
                *((version_dir / rel).resolve() for rel in prompt_rels),
            })
            if version:
                semantic.update({
                    (version_dir / "owner-answers.csv").resolve(),
                    (version_dir / "owner-answers.json").resolve(),
                    (version_dir / "card.diff").resolve(),
                })
        for round_number in range(1, ROUND_LIMIT + 1):
            round_dir = root / "hitl" / f"round-{round_number:02d}"
            gate_id = ("04-round-1" if round_number == 1
                       else "05-round-2")
            semantic.update({
                (round_dir / "measurement.jsonl").resolve(),
                (round_dir / "measurement_run.json").resolve(),
                (round_dir / "measurement_invalid.jsonl").resolve(),
                (round_dir / "scores.json").resolve(),
                (round_dir / "curve.csv").resolve(),
                (round_dir / "carry_forward.json").resolve(),
                (round_dir / "round.json").resolve(),
                (round_dir / "card-draft.json").resolve(),
                (round_dir /
                 f"confusions-sheet-{round_number:02d}.jpg").resolve(),
                (root / f"hitl_round{round_number}_queue.csv").resolve(),
                (root / "gates" / gate_id / "gate.json").resolve(),
                (root / "gates" / gate_id / "answers.txt").resolve(),
            })

        object.__setattr__(self, "root", root)
        object.__setattr__(self, "manifest", tuple(manifest))
        object.__setattr__(self, "_by_crop_id", by_id)
        object.__setattr__(self, "_crop_paths", crop_paths)
        object.__setattr__(self, "_semantic_paths", frozenset(semantic))

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest_working.jsonl"

    @property
    def mapping_path(self) -> Path:
        return self.root / "mapping_working.json"

    @property
    def examples_path(self) -> Path:
        return self.root / "mapping_examples.json"

    @property
    def baseline_prompts_path(self) -> Path:
        return self.root / "prompts.json"

    @property
    def dry_run_prep_path(self) -> Path:
        return self.root / "dry_run_prep.json"

    @property
    def cards_dir(self) -> Path:
        return self.root / "hitl" / "cards"

    def card_version_dir(self, version: int) -> Path:
        require(version in range(ROUND_LIMIT + 1),
                f"card version must be 0..{ROUND_LIMIT}; got {version!r}")
        return self.cards_dir / f"v{version:02d}"

    def round_dir(self, round_number: int) -> Path:
        self._require_round(round_number)
        return self.root / "hitl" / f"round-{round_number:02d}"

    def queue_path(self, round_number: int) -> Path:
        self._require_round(round_number)
        return self.root / f"hitl_round{round_number}_queue.csv"

    def card_draft_path(self, round_number: int) -> Path:
        return self.round_dir(round_number) / "card-draft.json"

    def contact_sheet_path(self, round_number: int) -> Path:
        self._require_round(round_number)
        return self.round_dir(round_number) / \
            f"confusions-sheet-{round_number:02d}.jpg"

    def election_gate_id(self, round_number: int) -> str:
        self._require_round(round_number)
        return "04-round-1" if round_number == 1 else "05-round-2"

    def election_gate_dir(self, round_number: int) -> Path:
        return self.root / "gates" / self.election_gate_id(round_number)

    def score_source(self, round_number: int) -> Path:
        self._require_round(round_number)
        if round_number == 1:
            return self.root / "scores.json"
        return self.round_dir(round_number - 1) / "scores.json"

    def measurement_source(self, round_number: int) -> Path:
        self._require_round(round_number)
        if round_number == 1:
            return self.root / "measurement.jsonl"
        return self.round_dir(round_number - 1) / "measurement.jsonl"

    def assert_allowed(self, candidate: Path) -> Path:
        """Return an exact allowlisted path without opening it."""
        path = Path(candidate)
        require(".." not in path.parts,
                f"path traversal is forbidden by the working allowlist: {path}")
        resolved = path.resolve()
        allowed = (resolved in self._semantic_paths
                   or resolved in self._crop_paths)
        require(allowed, f"path is not in the working allowlist: {path}")
        return resolved

    def resolve_crop(self, crop_id: str) -> Path:
        """Resolve one opaque crop ID and verify its manifest-locked bytes."""
        row = self._by_crop_id.get(crop_id)
        require(row is not None, f"unknown working crop: {crop_id}")
        rel = PurePosixPath(row["file"])
        path = self.assert_allowed(self.root / Path(*rel.parts))
        require(path.is_file(), f"missing working crop: {crop_id} ({path})")
        require(sha256(path) == row["sha256"],
                f"working crop hash drift for {crop_id}")
        return path

    @staticmethod
    def _require_round(round_number: int) -> None:
        require(round_number in (1, 2),
                f"round must be 1 or 2; got {round_number!r}")


# ----------------------------------------------------------- card history


def _card_from_config(scope: WorkingScope) -> dict:
    cfg = scope.ctx.cfg
    missing = [key for key in CARD_FIELDS if key not in cfg]
    require(not missing, f"class configuration is missing card fields: {missing}")
    card = {key: cfg[key] for key in CARD_FIELDS}
    try:
        json_bytes(card)
    except (TypeError, ValueError) as exc:
        raise ScopeError(f"class card is not JSON serializable: {exc}") from exc
    return card


def _example_locks(scope: WorkingScope, prompts: dict, prep: dict):
    mapping = read_json(scope.assert_allowed(scope.examples_path))
    entries = mapping.get("entries")
    require(isinstance(entries, list),
            "mapping_examples.json entries must be a list")
    by_slot = {}
    for entry in entries:
        require(isinstance(entry, dict), "example mapping row must be an object")
        slot = entry.get("slot")
        require(isinstance(slot, str) and slot and slot not in by_slot,
                f"invalid or duplicate example slot: {slot!r}")
        require(entry.get("status") in ("good", "bad"),
                f"invalid example status for {slot}")
        digest = entry.get("sha256")
        require(isinstance(digest, str) and len(digest) == 64,
                f"invalid example hash for {slot}")
        by_slot[slot] = entry

    example_plan = prep.get("examples") or {}
    slots = {
        "arm_a": [],
        "arm_b": example_plan.get("b_slots"),
        "arm_c": example_plan.get("c_slots"),
    }
    for key in ARM_KEYS:
        require(isinstance(slots[key], list)
                and len(set(slots[key])) == len(slots[key]),
                f"invalid {key} example-slot lock")
        require(all(slot in by_slot for slot in slots[key]),
                f"{key} references an unknown example slot")
        expected = [
            {"slot": slot, "sha256": by_slot[slot]["sha256"]}
            for slot in slots[key]
        ]
        require((prompts.get(key) or {}).get("examples") == expected,
                f"{key} example hashes differ from the locked slots")

    rendered = {
        key: [
            {"slot": slot, "status": by_slot[slot]["status"]}
            for slot in slots[key]
        ] if slots[key] else None
        for key in ARM_KEYS
    }
    return rendered, {
        slot: by_slot[slot]["sha256"] for slot in sorted(by_slot)
    }


def _bootstrap_payloads(scope: WorkingScope) -> dict[str, bytes]:
    baseline = read_json(scope.assert_allowed(scope.baseline_prompts_path))
    prep = read_json(scope.assert_allowed(scope.dry_run_prep_path))
    require(baseline.get("class") == scope.ctx.class_name,
            "baseline prompt manifest class differs from the working scope")
    rendered_examples, example_hashes = _example_locks(
        scope, baseline, prep)
    card = _card_from_config(scope)

    prompt_payloads: dict[str, bytes] = {}
    version_manifest = {
        "generated_by": "scripts/hitl_round.py",
        "class": scope.ctx.class_name,
        "definition": baseline.get("definition"),
        "template_source": baseline.get("template_source"),
    }
    prompt_hashes = {}
    for key in ARM_KEYS:
        entry = baseline.get(key)
        require(isinstance(entry, dict),
                f"baseline prompt manifest is missing {key}")
        rel = entry.get("file")
        require(isinstance(rel, str), f"baseline {key} prompt has no file")
        baseline_path = scope.assert_allowed(scope.root / rel)
        require(baseline_path.is_file(), f"missing baseline prompt: {baseline_path}")
        rendered = stage.render_prompt(
            card, scope.ctx.config["templates"], rendered_examples[key])
        payload = rendered.encode("utf-8")
        digest = sha256_bytes(payload)
        require(baseline_path.read_bytes() == payload,
                f"{key} rendered prompt bytes differ from the baseline prompt")
        require(entry.get("prompt_sha256") == digest,
                f"{key} rendered prompt hash differs from prompts.json")
        require((prep.get("prompt_sha256") or {}).get(key) == digest,
                f"{key} rendered prompt hash differs from dry_run_prep.json")
        prompt_payloads[rel] = payload
        prompt_hashes[key] = digest
        version_manifest[key] = {
            "name": entry.get("name"),
            "file": rel,
            "prompt_sha256": digest,
            "examples": entry.get("examples"),
        }

    card_payload = json_bytes(card)
    manifest_payload = json_bytes(version_manifest)
    record = {
        "version": "v00",
        "round": 0,
        "previous_record_sha256": None,
        "previous_card_sha256": None,
        "previous_prompt_sha256": None,
        "card_file": "card.json",
        "card_sha256": sha256_bytes(card_payload),
        "prompt_manifest_file": "prompts.json",
        "prompt_manifest_sha256": sha256_bytes(manifest_payload),
        "prompt_sha256": prompt_hashes,
        "example_sha256": example_hashes,
    }
    return {
        "card.json": card_payload,
        "prompts.json": manifest_payload,
        **prompt_payloads,
        "record.json": json_bytes(record),
    }


def _read_tree(directory: Path) -> dict[str, bytes]:
    require(directory.is_dir(), f"missing card version directory: {directory}")
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*") if path.is_file()
    }


def _verify_bootstrap_version(directory: Path) -> None:
    record = read_json(directory / "record.json")
    require(record.get("version") == "v00" and record.get("round") == 0,
            "bootstrap card record has the wrong version")
    card = directory / "card.json"
    manifest_path = directory / "prompts.json"
    require(card.is_file() and sha256(card) == record.get("card_sha256"),
            "bootstrap card hash drift")
    require(manifest_path.is_file()
            and sha256(manifest_path) == record.get("prompt_manifest_sha256"),
            "bootstrap prompt manifest hash drift")
    manifest = read_json(manifest_path)
    for key in ARM_KEYS:
        entry = manifest.get(key) or {}
        rel = entry.get("file")
        require(isinstance(rel, str), f"bootstrap {key} prompt file is missing")
        prompt = directory / Path(*PurePosixPath(rel).parts)
        expected = (record.get("prompt_sha256") or {}).get(key)
        require(prompt.is_file() and sha256(prompt) == expected
                == entry.get("prompt_sha256"),
                f"bootstrap {key} prompt hash drift")


def _write_payloads(directory: Path, payloads: dict[str, bytes]) -> None:
    for rel, payload in payloads.items():
        path = directory / Path(*PurePosixPath(rel).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)


def bootstrap_card(scope: WorkingScope) -> Path:
    """Create or re-verify the immutable baseline card version ``v00``."""
    payloads = _bootstrap_payloads(scope)
    target = scope.card_version_dir(0)
    if target.exists():
        _verify_bootstrap_version(target)
        require(_read_tree(target) == payloads,
                "existing bootstrap card bytes differ; refusing overwrite")
        return target

    scope.cards_dir.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".v00-", dir=scope.cards_dir))
    try:
        _write_payloads(temporary, payloads)
        require(_read_tree(temporary) == payloads,
                "temporary bootstrap card write did not verify")
        temporary.rename(target)
    except Exception:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise
    _verify_bootstrap_version(target)
    return target


def _read_card(path: Path) -> tuple[bytes, dict]:
    try:
        payload = path.read_bytes()
        require(b"\r" not in payload, f"card must use LF endings: {path}")
        card = json.loads(payload.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScopeError(f"cannot read valid UTF-8 card JSON from {path}: {exc}") \
            from exc
    require(isinstance(card, dict), f"card must be a JSON object: {path}")
    require(tuple(card) == CARD_FIELDS,
            f"card must contain exactly these ordered fields: {CARD_FIELDS}")
    return payload, card


def _render_card_bundle(scope: WorkingScope, card: dict,
                        source_manifest: dict):
    prep = read_json(scope.assert_allowed(scope.dry_run_prep_path))
    examples, example_hashes = _example_locks(
        scope, source_manifest, prep)
    manifest = {
        "generated_by": "scripts/hitl_round.py",
        "class": scope.ctx.class_name,
        "definition": source_manifest.get("definition"),
        "template_source": source_manifest.get("template_source"),
    }
    prompt_payloads = {}
    prompt_hashes = {}
    for key in ARM_KEYS:
        source = source_manifest.get(key) or {}
        rel = source.get("file")
        require(isinstance(rel, str), f"current {key} prompt has no file")
        rendered = stage.render_prompt(
            card, scope.ctx.config["templates"], examples[key])
        payload = rendered.encode("utf-8")
        digest = sha256_bytes(payload)
        prompt_payloads[rel] = payload
        prompt_hashes[key] = digest
        manifest[key] = {
            "name": source.get("name"),
            "file": rel,
            "prompt_sha256": digest,
            "examples": source.get("examples"),
        }
    return manifest, prompt_payloads, prompt_hashes, example_hashes


def _version_numbers(scope: WorkingScope) -> list[int]:
    if not scope.cards_dir.exists():
        return []
    numbers = []
    for path in scope.cards_dir.iterdir():
        match = re.fullmatch(r"v(\d{2})", path.name)
        if match and path.is_dir():
            numbers.append(int(match.group(1)))
    numbers.sort()
    require(numbers == list(range(len(numbers))),
            f"card history must be consecutive from v00; found {numbers}")
    require(len(numbers) <= ROUND_LIMIT + 1,
            f"card history exceeds the {ROUND_LIMIT}-round limit")
    return numbers


def _relative_file(scope: WorkingScope, value: object) -> Path:
    require(isinstance(value, str) and value,
            "card record references a missing file")
    rel = PurePosixPath(value)
    require(not rel.is_absolute() and ".." not in rel.parts,
            f"card record path traversal is forbidden: {value!r}")
    return scope.root / Path(*rel.parts)


def _read_answer_archive(path: Path) -> tuple[bytes, list[dict]]:
    try:
        payload = path.read_bytes()
        text = payload.decode("utf-8")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        require(reader.fieldnames == list(QUEUE_COLUMNS),
                "owner answer archive has the wrong columns")
        rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ScopeError(f"cannot read owner answer CSV {path}: {exc}") from exc
    seen = set()
    answers = []
    for row in rows:
        crop_id = row.get("crop_id")
        require(isinstance(crop_id, str) and crop_id not in seen,
                f"duplicate crop_id in owner answers: {crop_id}")
        seen.add(crop_id)
        directive = row.get("label_directive")
        require(isinstance(directive, str) and directive.strip(),
                f"blank label_directive for {crop_id}")
        answers.append({
            "crop_id": crop_id,
            "label_directive": directive,
        })
    return payload, answers


def _validate_owner_queue(scope: WorkingScope, round_number: int):
    queue = scope.assert_allowed(scope.queue_path(round_number))
    require(queue.is_file(), f"missing owner queue: {queue}")
    payload, answers = _read_answer_archive(queue)

    expected_reader = csv.DictReader(io.StringIO(
        _queue_bytes(scope, round_number).decode("utf-8"), newline=""))
    expected = {row["crop_id"]: row for row in expected_reader}
    require(len(answers) == len(expected),
            f"owner queue has {len(answers)} rows, expected {len(expected)}")
    with io.StringIO(payload.decode("utf-8"), newline="") as stream:
        actual_rows = list(csv.DictReader(stream))
    actual = {row["crop_id"]: row for row in actual_rows}
    require(set(actual) == set(expected),
            "owner queue crop IDs differ from the expected confusion queue")
    for crop_id, row in actual.items():
        for field in QUEUE_COLUMNS[:-1]:
            require(row.get(field) == expected[crop_id].get(field),
                    f"owner queue field drift for {crop_id}: {field}")
    answers.sort(key=lambda item: item["crop_id"])
    return payload, answers


def _election(scope: WorkingScope, round_number: int) -> dict:
    gate_id = scope.election_gate_id(round_number)
    gate_dir = scope.election_gate_dir(round_number)
    gate_path = scope.assert_allowed(gate_dir / "gate.json")
    answers_path = scope.assert_allowed(gate_dir / "answers.txt")
    require(gate_path.is_file() and answers_path.is_file(),
            f"missing owner-election gate files for {gate_id}")
    gate = read_json(gate_path)
    raw = answers_path.read_bytes()
    digest = sha256_bytes(raw)
    require(gate.get("gate") == gate_id
            and gate.get("class") == scope.ctx.class_name,
            f"owner-election gate identity differs for {gate_id}")
    require(gate.get("status") == "answered" and gate.get("elected") is True,
            f"owner-election gate {gate_id} is not answered yes/elected")
    require(gate.get("answer_file_sha256") == digest,
            f"owner-election answer-file hash drift for {gate_id}")
    answers = gate.get("answers")
    require(isinstance(answers, dict),
            f"owner-election gate {gate_id} has invalid answers")
    return {
        "gate": gate_id,
        "answers": answers,
        "answer_file": answers_path.relative_to(scope.root).as_posix(),
        "answer_file_sha256": digest,
    }


def _card_diff(previous: bytes, current: bytes,
               previous_version: str, current_version: str) -> bytes:
    try:
        before = previous.decode("utf-8").splitlines(keepends=True)
        after = current.decode("utf-8").splitlines(keepends=True)
    except UnicodeError as exc:
        raise ScopeError(f"card diff input is not UTF-8: {exc}") from exc
    text = "".join(difflib.unified_diff(
        before, after,
        fromfile=f"{previous_version}/card.json",
        tofile=f"{current_version}/card.json",
    ))
    return text.encode("utf-8")


def _verify_nonbootstrap_version(scope: WorkingScope, directory: Path,
                                 version: int, previous: Path) -> None:
    record = read_json(directory / "record.json")
    version_name = f"v{version:02d}"
    previous_name = f"v{version - 1:02d}"
    require(record.get("version") == version_name
            and record.get("round") == version,
            f"card record has the wrong version for {version_name}")

    previous_record = read_json(previous / "record.json")
    previous_manifest = read_json(previous / "prompts.json")
    require(record.get("previous_record_sha256") == sha256(
                previous / "record.json"),
            f"previous record hash drift at {version_name}")
    require(record.get("previous_card_sha256") == sha256(
                previous / "card.json"),
            f"previous card hash drift at {version_name}")
    require(record.get("previous_prompt_sha256") == {
                key: previous_manifest[key]["prompt_sha256"]
                for key in ARM_KEYS
            }, f"previous prompt hashes drift at {version_name}")
    require(record.get("example_sha256") ==
            previous_record.get("example_sha256"),
            f"example hashes changed at {version_name}")

    card_path = directory / "card.json"
    card_payload, card = _read_card(card_path)
    require(record.get("card_sha256") == sha256_bytes(card_payload),
            f"card hash drift at {version_name}")
    manifest_path = directory / "prompts.json"
    require(record.get("prompt_manifest_sha256") == sha256(manifest_path),
            f"prompt manifest hash drift at {version_name}")
    manifest = read_json(manifest_path)
    expected_manifest, expected_prompts, expected_hashes, example_hashes = \
        _render_card_bundle(scope, card, previous_manifest)
    require(manifest == expected_manifest,
            f"prompt manifest bytes/fields drift at {version_name}")
    require(record.get("prompt_sha256") == expected_hashes,
            f"prompt hashes drift at {version_name}")
    require(record.get("example_sha256") == example_hashes,
            f"example lock drift at {version_name}")
    for rel, payload in expected_prompts.items():
        path = directory / Path(*PurePosixPath(rel).parts)
        require(path.is_file() and path.read_bytes() == payload,
                f"prompt bytes/hash drift at {version_name}: {rel}")

    csv_path = directory / "owner-answers.csv"
    csv_payload, csv_answers = _read_answer_archive(csv_path)
    answers_path = directory / "owner-answers.json"
    answers = read_json(answers_path)
    require(answers == {"round": version, "answers": csv_answers},
            f"owner answer logical archive drift at {version_name}")
    require(record.get("queue_sha256") == sha256_bytes(csv_payload),
            f"queue hash drift at {version_name}")
    require(record.get("answers_sha256") == sha256(answers_path),
            f"answer hash drift at {version_name}")

    diff_path = directory / "card.diff"
    expected_diff = _card_diff(
        (previous / "card.json").read_bytes(), card_payload,
        previous_name, version_name)
    require(diff_path.is_file() and diff_path.read_bytes() == expected_diff,
            f"card diff bytes drift at {version_name}")
    require(record.get("diff_sha256") == sha256_bytes(expected_diff),
            f"card diff hash drift at {version_name}")

    election = record.get("owner_election") or {}
    expected_gate = scope.election_gate_id(version)
    require(election.get("gate") == expected_gate,
            f"owner-election gate drift at {version_name}")
    gate = _election(scope, version)
    require(election == gate,
            f"owner-election answers/hash drift at {version_name}")


def verify_card_chain(scope: WorkingScope) -> Path:
    """Rehash every card-history artifact and return the verified head."""
    numbers = _version_numbers(scope)
    require(bool(numbers), "card history is missing v00")
    v00 = scope.card_version_dir(0)
    _verify_bootstrap_version(v00)
    require(_read_tree(v00) == _bootstrap_payloads(scope),
            "bootstrap card history bytes differ from the approved baseline")
    previous = v00
    for version in numbers[1:]:
        current = scope.card_version_dir(version)
        _verify_nonbootstrap_version(scope, current, version, previous)
        previous = current
    return previous


def _assert_not_frozen(scope: WorkingScope) -> None:
    freeze = scope.root / "hitl" / "freeze.json"
    require(not freeze.exists(),
            f"HITL run is frozen; card mutation is forbidden: {freeze}")


def prepare_card_draft(scope: WorkingScope, round_number: int) -> Path:
    """Copy the verified current card to the round's one fixed draft path."""
    scope._require_round(round_number)
    _assert_not_frozen(scope)
    if not scope.card_version_dir(0).exists():
        bootstrap_card(scope)
    current = verify_card_chain(scope)
    expected_version = round_number - 1
    require(current == scope.card_version_dir(expected_version),
            f"round {round_number} does not follow current card version "
            f"{current.name}")
    source = current / "card.json"
    target = scope.assert_allowed(scope.card_draft_path(round_number))
    payload = source.read_bytes()
    if target.exists():
        require(target.read_bytes() == payload,
                f"existing card draft bytes differ; refusing overwrite: {target}")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return target


def apply_card(scope: WorkingScope, draft_file: Path) -> Path:
    """Validate the fixed round draft and atomically publish its card version."""
    _assert_not_frozen(scope)
    candidate = Path(draft_file)
    resolved = candidate.resolve()
    rounds = [
        number for number in range(1, ROUND_LIMIT + 1)
        if resolved == scope.card_draft_path(number).resolve()
    ]
    require(len(rounds) == 1,
            "apply-card accepts only the fixed card draft for round 1 or 2")
    round_number = rounds[0]
    draft = scope.assert_allowed(candidate)
    require(draft.is_file(), f"missing fixed card draft: {draft}")

    current = verify_card_chain(scope)
    require(current == scope.card_version_dir(round_number - 1),
            f"round {round_number} does not follow current card version "
            f"{current.name}")
    target = scope.card_version_dir(round_number)
    require(not target.exists(),
            f"card version already exists and is immutable: {target}")

    election = _election(scope, round_number)
    queue_payload, owner_answers = _validate_owner_queue(scope, round_number)
    previous_card = (current / "card.json").read_bytes()
    card_payload, card = _read_card(draft)
    require(card_payload != previous_card,
            "card draft is unchanged from the current card")
    previous_manifest = read_json(current / "prompts.json")
    manifest, prompt_payloads, prompt_hashes, example_hashes = \
        _render_card_bundle(scope, card, previous_manifest)
    previous_hashes = {
        key: previous_manifest[key]["prompt_sha256"] for key in ARM_KEYS
    }
    require(any(prompt_hashes[key] != previous_hashes[key] for key in ARM_KEYS),
            "card draft changes no rendered prompt hash")

    version_name = f"v{round_number:02d}"
    previous_name = f"v{round_number - 1:02d}"
    answers_payload = json_bytes({
        "round": round_number,
        "answers": owner_answers,
    })
    diff_payload = _card_diff(
        previous_card, card_payload, previous_name, version_name)
    manifest_payload = json_bytes(manifest)
    record = {
        "version": version_name,
        "round": round_number,
        "previous_record_sha256": sha256(current / "record.json"),
        "previous_card_sha256": sha256(current / "card.json"),
        "previous_prompt_sha256": previous_hashes,
        "card_file": "card.json",
        "card_sha256": sha256_bytes(card_payload),
        "prompt_manifest_file": "prompts.json",
        "prompt_manifest_sha256": sha256_bytes(manifest_payload),
        "prompt_sha256": prompt_hashes,
        "example_sha256": example_hashes,
        "owner_answers_csv_file": "owner-answers.csv",
        "queue_sha256": sha256_bytes(queue_payload),
        "owner_answers_json_file": "owner-answers.json",
        "answers_sha256": sha256_bytes(answers_payload),
        "diff_file": "card.diff",
        "diff_sha256": sha256_bytes(diff_payload),
        "owner_election": election,
    }
    payloads = {
        "card.json": card_payload,
        "prompts.json": manifest_payload,
        **prompt_payloads,
        "owner-answers.csv": queue_payload,
        "owner-answers.json": answers_payload,
        "card.diff": diff_payload,
        "record.json": json_bytes(record),
    }

    scope.cards_dir.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(
        prefix=f".{version_name}-", dir=scope.cards_dir))
    try:
        _write_payloads(temporary, payloads)
        require(_read_tree(temporary) == payloads,
                f"temporary {version_name} card write did not verify")
        _verify_nonbootstrap_version(
            scope, temporary, round_number, current)
        temporary.rename(target)
    except Exception:
        if temporary.exists():
            shutil.rmtree(temporary)
        raise
    require(verify_card_chain(scope) == target,
            f"published card chain head is not {version_name}")
    return target


def _source_arm(scores: dict, round_number: int) -> str:
    if round_number == 1:
        return "arm-a"
    arm = (scores.get("selection") or {}).get("arm")
    require(arm in ("arm-a", "arm-b", "arm-c"),
            "preceding scores have no mechanically selected source arm")
    return arm


def _verified_queue_inputs(scope: WorkingScope, round_number: int):
    score_path = scope.assert_allowed(scope.score_source(round_number))
    measurement_path = scope.assert_allowed(
        scope.measurement_source(round_number))
    require(score_path.is_file(), f"missing score source: {score_path}")
    require(measurement_path.is_file(),
            f"missing measurement source: {measurement_path}")

    scores = read_json(score_path)
    require(scores.get("class") == scope.ctx.class_name,
            "score source class differs from the working scope")
    inputs = scores.get("inputs") or {}
    require(inputs.get("manifest_sha256") == sha256(scope.manifest_path),
            "score source manifest hash differs from the working manifest")
    require(inputs.get("measurement_sha256") == sha256(measurement_path),
            "score source measurement hash differs from the measurement log")

    source_arm = _source_arm(scores, round_number)
    try:
        false_accepts = scores["arms"][source_arm]["twins-allowed"][
            "raw_false_accepts"]
    except (KeyError, TypeError) as exc:
        raise ScopeError(
            f"score source has no {source_arm} twins-allowed raw false accepts") \
            from exc
    require(isinstance(false_accepts, list),
            "raw_false_accepts must be a list")

    rows = read_jsonl(measurement_path)
    pairs: dict[tuple[str, str], dict] = {}
    for row in rows:
        pair = (row.get("crop_id"), row.get("arm"))
        require(pair not in pairs,
                f"duplicate measurement pair in queue source: {pair}")
        pairs[pair] = row

    violations = {
        row.get("crop_id") for row in
        ((scores.get("gates") or {}).get("separation") or {}).get(
            "violations", [])
        if isinstance(row, dict)
    }
    return scores, source_arm, false_accepts, pairs, violations


def _queue_bytes(scope: WorkingScope, round_number: int) -> bytes:
    _scores, source_arm, false_accepts, pairs, violations = \
        _verified_queue_inputs(scope, round_number)
    manifest = scope._by_crop_id
    seen: set[str] = set()
    rows = []
    for scored in false_accepts:
        require(isinstance(scored, dict),
                "raw false-accept entry must be an object")
        crop_id = scored.get("crop_id")
        require(isinstance(crop_id, str) and crop_id in manifest,
                f"raw false accept is outside the working manifest: {crop_id}")
        require(crop_id not in seen,
                f"duplicate raw false accept in score source: {crop_id}")
        seen.add(crop_id)
        measured = pairs.get((crop_id, source_arm))
        require(measured is not None,
                f"missing {source_arm} measurement for queue crop {crop_id}")
        require(measured.get("file") == manifest[crop_id]["file"]
                == scored.get("file"),
                f"file drift for queue crop {crop_id}")
        try:
            reply = json.loads(measured["raw"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ScopeError(
                f"invalid measured reply for queue crop {crop_id}") from exc
        require(isinstance(reply, dict),
                f"measured reply is not an object for queue crop {crop_id}")
        require(reply.get("verdict") == "good",
                f"queue crop {crop_id} is not a raw false accept")
        require(reply.get("confidence") == scored.get("confidence"),
                f"confidence drift for queue crop {crop_id}")
        require(sm.normalize_seen(reply.get("seen_class"))
                == scored.get("seen_class"),
                f"seen_class drift for queue crop {crop_id}")
        checklist = reply.get("checklist") or {}
        require(isinstance(checklist, dict),
                f"invalid checklist for queue crop {crop_id}")
        rows.append({
            "round": round_number,
            "crop_id": crop_id,
            "view_command": (
                "python scripts/view_crop.py --class "
                f"{scope.ctx.class_name} {crop_id}"
            ),
            "source_arm": source_arm,
            "confidence": scored.get("confidence"),
            "seen_class": scored.get("seen_class"),
            "reason": reply.get("reason"),
            "target_part": checklist.get("target_part"),
            "competing_structure": checklist.get("competing_structure"),
            "crop_quality": checklist.get("crop_quality"),
            "target_fully_in_frame": checklist.get(
                "target_fully_in_frame"),
            "selected_arm_gate_violation": (
                "yes" if crop_id in violations else ""),
            "label_directive": "",
        })

    rows.sort(key=lambda row: row["crop_id"])
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=QUEUE_COLUMNS, lineterminator="\n",
        extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def build_queue(scope: WorkingScope, round_number: int) -> Path:
    """Build one immutable, deterministic owner confusion queue."""
    scope._require_round(round_number)
    payload = _queue_bytes(scope, round_number)
    path = scope.queue_path(round_number)
    if path.exists():
        require(path.read_bytes() == payload,
                f"existing queue bytes differ; refusing overwrite: {path}")
        return path
    path.write_bytes(payload)
    return path


# ------------------------------------------------------ round orchestration


SHEET_COLUMNS = 3
SHEET_TILE_WIDTH = 400
SHEET_IMAGE_HEIGHT = 280
SHEET_CAPTION_HEIGHT = 170


def _sheet_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _queue_rows(path: Path) -> list[dict]:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            require(reader.fieldnames == list(QUEUE_COLUMNS),
                    f"owner queue has the wrong columns: {path}")
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ScopeError(f"cannot read owner queue {path}: {exc}") from exc
    crop_ids = [row.get("crop_id") for row in rows]
    require(all(isinstance(crop_id, str) and crop_id for crop_id in crop_ids),
            "owner queue contains a missing crop_id")
    require(len(crop_ids) == len(set(crop_ids)),
            "owner queue contains duplicate crop IDs")
    return rows


def _contact_sheet_bytes(scope: WorkingScope, round_number: int,
                         queue_path: Path) -> bytes:
    rows = _queue_rows(queue_path)
    display_rows = max(1, (len(rows) + SHEET_COLUMNS - 1) // SHEET_COLUMNS)
    tile_height = SHEET_IMAGE_HEIGHT + SHEET_CAPTION_HEIGHT
    sheet = Image.new(
        "RGB", (SHEET_COLUMNS * SHEET_TILE_WIDTH, display_rows * tile_height),
        "white")
    draw = ImageDraw.Draw(sheet)
    small = _sheet_font(15)
    bold = _sheet_font(17)

    if not rows:
        draw.text(
            (20, 20),
            f"Round {round_number}: no raw false accepts in the working queue.",
            fill="black", font=bold)

    for index, row in enumerate(rows):
        x = (index % SHEET_COLUMNS) * SHEET_TILE_WIDTH
        y = (index // SHEET_COLUMNS) * tile_height
        draw.rectangle(
            [x, y, x + SHEET_TILE_WIDTH - 1, y + tile_height - 1],
            outline="black")
        crop_path = scope.resolve_crop(row["crop_id"])
        try:
            with Image.open(crop_path) as source:
                image = source.convert("RGB")
                image.thumbnail(
                    (SHEET_TILE_WIDTH - 12, SHEET_IMAGE_HEIGHT - 12),
                    Image.LANCZOS)
        except (OSError, ValueError) as exc:
            raise ScopeError(
                f"cannot decode working crop {row['crop_id']}: {exc}") from exc
        sheet.paste(
            image,
            (x + (SHEET_TILE_WIDTH - image.width) // 2,
             y + (SHEET_IMAGE_HEIGHT - image.height) // 2))

        text_y = y + SHEET_IMAGE_HEIGHT + 5
        draw.text(
            (x + 7, text_y),
            f"{row['crop_id']}  {row.get('source_arm', '')}  "
            f"conf={row.get('confidence', '')}",
            fill="black", font=bold)
        text_y += 23
        draw.text(
            (x + 7, text_y), f"saw: {row.get('seen_class') or '(none)'}",
            fill="darkred", font=small)
        text_y += 20
        reason = row.get("reason") or "(no reason)"
        for line in textwrap.wrap(str(reason), width=54)[:3]:
            draw.text((x + 7, text_y), line, fill="black", font=small)
            text_y += 18
        checklist = "  ".join(
            f"{key}={row.get(key) or '-'}" for key in (
                "target_part", "competing_structure", "crop_quality",
                "target_fully_in_frame"))
        for line in textwrap.wrap(checklist, width=58)[:2]:
            draw.text((x + 7, text_y), line, fill="gray", font=small)
            text_y += 18
        if row.get("selected_arm_gate_violation"):
            draw.text(
                (x + 7, y + tile_height - 22),
                "SELECTED-ARM SEPARATION VIOLATION",
                fill="darkred", font=bold)

    stream = io.BytesIO()
    sheet.save(stream, format="JPEG", quality=92)
    return stream.getvalue()


def _write_contact_sheet(scope: WorkingScope, round_number: int,
                         queue_path: Path) -> Path:
    target = scope.assert_allowed(scope.contact_sheet_path(round_number))
    payload = _contact_sheet_bytes(scope, round_number, queue_path)
    if target.exists():
        require(target.read_bytes() == payload,
                f"existing contact sheet bytes differ; refusing overwrite: "
                f"{target}")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".confusions-sheet-{round_number:02d}-", suffix=".jpg",
        dir=target.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        temporary.write_bytes(payload)
        require(temporary.read_bytes() == payload,
                "temporary contact sheet write did not verify")
        temporary.rename(target)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
    return target


def prepare_round(scope: WorkingScope, round_number: int) -> dict[str, Path]:
    """Prepare fixed owner artifacts for one round without invoking inference."""
    scope._require_round(round_number)
    _assert_not_frozen(scope)
    if not scope.card_version_dir(0).exists():
        bootstrap_card(scope)
    current = verify_card_chain(scope)
    expected = scope.card_version_dir(round_number - 1)
    require(current == expected,
            f"round {round_number} does not follow current card version "
            f"{current.name}")
    queue = build_queue(scope, round_number)
    draft = prepare_card_draft(scope, round_number)
    contact_sheet = _write_contact_sheet(scope, round_number, queue)
    return {
        "queue": queue,
        "card": current / "card.json",
        "draft": draft,
        "contact_sheet": contact_sheet,
    }


def _verified_round_election(scope: WorkingScope, round_number: int) -> bool:
    gate_path = scope.election_gate_dir(round_number) / "gate.json"
    if not gate_path.is_file():
        return False
    gate = read_json(gate_path)
    if gate.get("status") != "answered" or gate.get("elected") is not True:
        return False
    _election(scope, round_number)
    return True


def preflight_round(scope: WorkingScope, round_number: int) -> dict:
    """Read-only, zero-send proof of the planned round matrix and blockers."""
    scope._require_round(round_number)
    for path, label in (
        (scope.queue_path(round_number), "owner queue"),
        (scope.card_draft_path(round_number), "card draft"),
        (scope.contact_sheet_path(round_number), "contact sheet"),
    ):
        allowed = scope.assert_allowed(path)
        require(allowed.is_file(), f"missing prepared {label}: {allowed}")

    current = verify_card_chain(scope)
    numbers = _version_numbers(scope)
    require(0 in numbers, "card history is missing baseline v00")
    crop_hashes_valid = 0
    for row in scope.manifest:
        scope.resolve_crop(row["crop_id"])
        crop_hashes_valid += 1

    split_path = scope.root / "split.json"
    if split_path.is_file():
        _read_split(scope)
    summary_path = scope.root / "dry_run_summary.json"
    if summary_path.is_file():
        rd.verify_fixed_policy(scope.root)
    prep = read_json(scope.assert_allowed(scope.dry_run_prep_path))
    initial_policy = prep.get("initial_image_policy")
    if initial_policy is not None:
        require(initial_policy == {"max_side": 0, "native": True},
                f"ticket-08 initial image policy drift: {initial_policy}")

    current_version = int(current.name[1:])
    _texts, _prompts, prompt_hashes, prompt_manifest = _card_prompt_inputs(
        scope, current_version)
    expected_card = scope.card_version_dir(round_number)
    blockers = []
    gate_id = scope.election_gate_id(round_number)
    election_verified = _verified_round_election(scope, round_number)
    if not election_verified:
        blockers.append(f"owner election {gate_id} is not answered yes")
    if current != expected_card:
        blockers.append(
            f"card v{round_number:02d} is not the verified current card")
    freeze_path = scope.root / "hitl" / "freeze.json"
    if freeze_path.exists():
        blockers.append("freeze record exists")

    working_crops = len(scope.manifest)
    return {
        "class": scope.ctx.class_name,
        "round": round_number,
        "zero_send": True,
        "working_crops": working_crops,
        "arms": list(dry_run.ARMS),
        "planned_pairs": working_crops * len(dry_run.ARMS),
        "crop_hashes_valid": crop_hashes_valid,
        "baseline_card_verified": "v00",
        "current_card_verified": current.name,
        "prompt_manifest": _relative(scope, prompt_manifest),
        "prompt_sha256": prompt_hashes,
        "settings": {
            "temperature": dry_run.TEMPERATURE,
            "max_tokens": dry_run.MAX_TOKENS,
            "max_model_len": dry_run.DEFAULT_WINDOW,
            "image_policy": {"max_side": 0, "native": True},
        },
        "owner_election_verified": election_verified,
        "ready_to_run": not blockers,
        "run_blockers": blockers,
    }


def verify_round(scope: WorkingScope, round_number: int) -> dict:
    """Rebuild a completed round projection and require byte identity."""
    scope._require_round(round_number)
    round_log = scope.assert_allowed(
        scope.round_dir(round_number) / "round.json")
    require(round_log.is_file(), f"missing completed round log: {round_log}")
    expected = json_bytes(_round_projection(scope, round_number))
    require(round_log.read_bytes() == expected,
            f"completed round log differs from its source projection: "
            f"{round_log}")
    return {
        "class": scope.ctx.class_name,
        "round": round_number,
        "status": "verified",
        "round_log": round_log,
        "round_log_sha256": sha256(round_log),
        "zero_send": True,
    }


def _relative(scope: WorkingScope, path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(scope.root).as_posix()
    except ValueError as exc:
        raise ScopeError(f"artifact is outside the working run: {path}") from exc


def _read_split(scope: WorkingScope) -> dict:
    path = scope.root / "split.json"
    split = read_json(path)
    working = split.get("working") or {}
    held = split.get("held_back") or {}
    require(working.get("boxes") == len(scope.manifest),
            "split working count differs from the working manifest")
    require(isinstance(held.get("boxes"), int) and held["boxes"] >= 0,
            "split held-back count is invalid")
    return split


def _card_prompt_inputs(scope: WorkingScope, version: int):
    version_dir = scope.card_version_dir(version)
    manifest_path = version_dir / "prompts.json"
    prompts = read_json(manifest_path)
    require(prompts.get("class") == scope.ctx.class_name,
            "card prompt manifest class differs from the working scope")
    texts = {}
    prompt_hashes = {}
    for arm in dry_run.ARMS:
        key = dry_run.ARM_KEYS[arm]
        entry = prompts.get(key) or {}
        rel_value = entry.get("file")
        require(isinstance(rel_value, str) and rel_value,
                f"card prompt manifest has no file for {arm}")
        rel = PurePosixPath(rel_value)
        require(not rel.is_absolute() and ".." not in rel.parts,
                f"card prompt path traversal is forbidden: {rel_value!r}")
        path = version_dir / Path(*rel.parts)
        require(path.is_file(), f"missing card prompt for {arm}: {path}")
        payload = path.read_bytes()
        digest = sha256_bytes(payload)
        require(entry.get("prompt_sha256") == digest,
                f"card prompt hash drift for {arm}")
        try:
            texts[arm] = payload.decode("utf-8")
        except UnicodeError as exc:
            raise ScopeError(f"card prompt is not UTF-8 for {arm}: {path}") \
                from exc
        prompt_hashes[arm] = digest
    return texts, prompts, prompt_hashes, manifest_path


def _run_context(scope: WorkingScope, round_number: int) -> rm.MatrixRunContext:
    current = verify_card_chain(scope)
    expected = scope.card_version_dir(round_number)
    require(current == expected,
            f"round {round_number} requires verified card v{round_number:02d}; "
            f"current card is {current.name}")
    election = _election(scope, round_number)
    split = _read_split(scope)
    rd.verify_fixed_policy(scope.root)
    for row in scope.manifest:
        scope.resolve_crop(row["crop_id"])
    texts, prompts, prompt_hashes, _manifest_path = _card_prompt_inputs(
        scope, round_number)
    prep = read_json(scope.dry_run_prep_path)
    ticket = ("12c-round-1-rerun" if round_number == 1
              else "13b-round-2-rerun")
    return rm.MatrixRunContext(
        ctx=scope.ctx,
        working_source_dir=scope.root,
        output_dir=scope.round_dir(round_number),
        manifest=list(scope.manifest),
        split=split,
        manifest_sha256=sha256(scope.manifest_path),
        prompt_sha256=prompt_hashes,
        texts=texts,
        prompts=prompts,
        prep=prep,
        ticket=ticket,
        purpose=(f"HITL round {round_number}: rerun all working crops under "
                 f"card v{round_number:02d}; no discovery seed"),
        owner_decisions={"round_election": election},
        seed_metadata=None,
    )


def _load_completed_score(scope: WorkingScope, round_number: int) -> dict:
    round_dir = scope.round_dir(round_number)
    score_path = round_dir / "scores.json"
    curve_path = round_dir / "curve.csv"
    require(score_path.is_file(), f"missing completed round scores: {score_path}")
    require(curve_path.is_file(), f"missing completed round curve: {curve_path}")
    scores = read_json(score_path)
    require(scores.get("class") == scope.ctx.class_name,
            "round scores class differs from the working scope")
    carry = scores.get("carry_forward")
    carry_path = round_dir / "carry_forward.json"
    if carry is None:
        require(not carry_path.exists(),
                "refused round has a stale carry_forward.json")
    else:
        require(isinstance(carry, dict),
                "round carry-forward evidence must be an object")
        require(carry_path.is_file() and read_json(carry_path) == carry,
                "round carry-forward file differs from scorer evidence")
    return scores


def _final_carry_forward(scope: WorkingScope, score_dir: Path,
                         scores: dict) -> dict:
    carry = scores.get("carry_forward")
    carry_path = score_dir / "carry_forward.json"
    gates = scores.get("gates") or {}
    if carry is not None:
        require(isinstance(carry, dict),
                "eligible scorer carry-forward must be an object")
        require(carry_path.is_file() and read_json(carry_path) == carry,
                "eligible scorer carry-forward file is missing or differs")
        require(isinstance(carry.get("arm"), str)
                and isinstance(carry.get("dial"), dict),
                "eligible scorer carry-forward has no arm/dial")
        return {
            "status": "eligible",
            "arm": carry["arm"],
            "dial": carry["dial"],
            "evidence": carry,
        }

    require(not carry_path.exists(),
            "refused scorer state has a stale carry_forward.json")
    refusals = gates.get("refusals")
    require(isinstance(refusals, list) and bool(refusals),
            "refused scorer state has no refusal evidence")
    selection = scores.get("selection")
    require(isinstance(selection, dict),
            "refused scorer state has no candidate selection evidence")
    return {
        "status": "refused",
        "arm": None,
        "dial": None,
        "refusals": refusals,
        "candidate_selection": selection,
    }


def _round_next_decision(scope: WorkingScope, round_number: int) -> str:
    if round_number == ROUND_LIMIT:
        return "freeze"
    gate_dir = scope.election_gate_dir(2)
    gate_path = gate_dir / "gate.json"
    if gate_path.is_file():
        gate = read_json(gate_path)
        if gate.get("status") == "answered":
            if gate.get("elected") is False:
                return "freeze"
            if gate.get("elected") is True:
                return "round-2"
    if scope.card_version_dir(2).exists():
        return "round-2"
    freeze_path = scope.root / "hitl" / "freeze.json"
    if freeze_path.exists():
        freeze = read_json(freeze_path)
        if freeze.get("last_completed_round", 0) >= round_number:
            return "freeze"
    return "pending"


def _round_projection(scope: WorkingScope, round_number: int) -> dict:
    round_dir = scope.round_dir(round_number)
    version = scope.card_version_dir(round_number)
    previous = scope.card_version_dir(round_number - 1)
    require(verify_card_chain(scope) in (version, scope.card_version_dir(2)),
            f"card history does not include v{round_number:02d}")

    record_path = version / "record.json"
    record = read_json(record_path)
    queue_path = scope.queue_path(round_number)
    archive_path = version / "owner-answers.csv"
    answers_path = version / "owner-answers.json"
    diff_path = version / "card.diff"
    require(queue_path.is_file() and archive_path.is_file(),
            "round queue/answer archive is missing")
    require(queue_path.read_bytes() == archive_path.read_bytes(),
            "round queue differs from its immutable answer archive")
    queue_payload, queue_answers = _read_answer_archive(archive_path)
    answers = read_json(answers_path)
    require(answers == {"round": round_number, "answers": queue_answers},
            "round owner-answer logical archive differs from its CSV")
    require(record.get("queue_sha256") == sha256_bytes(queue_payload)
            and record.get("answers_sha256") == sha256(answers_path),
            "round owner-answer hashes differ from the card record")

    measurement_path = round_dir / "measurement.jsonl"
    metadata_path = round_dir / "measurement_run.json"
    require(measurement_path.is_file() and metadata_path.is_file(),
            "completed round measurement artifacts are missing")
    metadata = read_json(metadata_path)
    matrix = metadata.get("matrix")
    require(isinstance(matrix, dict) and matrix.get("complete") is True,
            "round measurement matrix is incomplete; resume the round")
    require(metadata.get("manifest_sha256") == sha256(scope.manifest_path),
            "round measurement manifest hash differs")

    scores_path = round_dir / "scores.json"
    curve_path = round_dir / "curve.csv"
    scores = _load_completed_score(scope, round_number)
    score_inputs = scores.get("inputs") or {}
    require(score_inputs.get("measurement_sha256") == sha256(measurement_path)
            and score_inputs.get("measurement_run_sha256") == sha256(metadata_path),
            "round scorer input hashes differ from measurement artifacts")
    require(score_inputs.get("manifest_sha256") == sha256(scope.manifest_path),
            "round scorer manifest hash differs")

    previous_manifest = read_json(previous / "prompts.json")
    current_manifest = read_json(version / "prompts.json")
    previous_hashes = {
        key: previous_manifest[key]["prompt_sha256"] for key in ARM_KEYS
    }
    current_hashes = {
        key: current_manifest[key]["prompt_sha256"] for key in ARM_KEYS
    }
    owner_election = record.get("owner_election")
    require(isinstance(owner_election, dict),
            "card record has no owner-election evidence")
    final = _final_carry_forward(scope, round_dir, scores)

    source_hashes = {
        "queue_sha256": sha256(queue_path),
        "owner_answers_csv_sha256": sha256(archive_path),
        "owner_answers_json_sha256": sha256(answers_path),
        "card_record_sha256": sha256(record_path),
        "measurement_sha256": sha256(measurement_path),
        "measurement_run_sha256": sha256(metadata_path),
        "scores_sha256": sha256(scores_path),
        "curve_sha256": sha256(curve_path),
        "carry_forward_sha256": (
            sha256(round_dir / "carry_forward.json")
            if (round_dir / "carry_forward.json").is_file() else None),
    }
    return {
        "schema": 1,
        "class": scope.ctx.class_name,
        "round": round_number,
        "status": "completed",
        "queue": {
            "path": _relative(scope, queue_path),
            "sha256": source_hashes["queue_sha256"],
            "count": len(queue_answers),
            "crop_ids": [row["crop_id"] for row in queue_answers],
        },
        "owner_election": owner_election,
        "owner_answers": {
            "archive_path": _relative(scope, archive_path),
            "archive_sha256": source_hashes["owner_answers_csv_sha256"],
            "logical_path": _relative(scope, answers_path),
            "logical_sha256": source_hashes["owner_answers_json_sha256"],
            "answers": queue_answers,
        },
        "card_update": {
            "from_version": f"v{round_number - 1:02d}",
            "to_version": f"v{round_number:02d}",
            "diff_path": _relative(scope, diff_path),
            "diff_sha256": sha256(diff_path),
            "previous_card_sha256": record["previous_card_sha256"],
            "new_card_sha256": record["card_sha256"],
            "previous_prompt_sha256": previous_hashes,
            "new_prompt_sha256": current_hashes,
            "version_record_sha256": source_hashes["card_record_sha256"],
        },
        "measurement": {
            "log_path": _relative(scope, measurement_path),
            "log_sha256": source_hashes["measurement_sha256"],
            "metadata_path": _relative(scope, metadata_path),
            "metadata_sha256": source_hashes["measurement_run_sha256"],
            "matrix": matrix,
            "settings": {
                "temperature": metadata.get("temperature"),
                "max_tokens": metadata.get("max_tokens"),
                "max_model_len": metadata.get("max_model_len"),
                "image_policy": metadata.get("image_policy"),
            },
        },
        "scores": {
            "scores_path": _relative(scope, scores_path),
            "scores_sha256": source_hashes["scores_sha256"],
            "curve_path": _relative(scope, curve_path),
            "curve_sha256": source_hashes["curve_sha256"],
            "arms": scores.get("arms"),
            "selection": scores.get("selection"),
            "c_arm_rule": scores.get("c_arm_rule"),
            "separation_gate": (scores.get("gates") or {}).get("separation"),
            "false_reject_gate": (scores.get("gates") or {}).get(
                "false_rejects"),
        },
        "final_carry_forward": final,
        "next_decision": _round_next_decision(scope, round_number),
        "source_hashes": source_hashes,
    }


def _publish_round_log(scope: WorkingScope, round_number: int,
                       allow_decision_update: bool = False) -> Path:
    path = scope.round_dir(round_number) / "round.json"
    payload = json_bytes(_round_projection(scope, round_number))
    if path.exists():
        existing = path.read_bytes()
        if existing == payload:
            return path
        require(allow_decision_update,
                f"existing round log bytes differ; refusing overwrite: {path}")
        try:
            before = json.loads(existing.decode("utf-8"))
            after = json.loads(payload.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ScopeError(f"existing round log is invalid: {path}") from exc
        before_decision = before.pop("next_decision", None)
        after_decision = after.pop("next_decision", None)
        require(before == after
                and (before_decision, after_decision) in {
                    ("pending", "round-2"),
                    ("pending", "freeze"),
                    ("round-2", "freeze"),
                }, "round log differs outside the immutable next-decision transition")
    path.write_bytes(payload)
    return path


def run_round(scope: WorkingScope, round_number: int, client=None,
              server_window: int = dry_run.DEFAULT_WINDOW) -> Path:
    """Run/resume all A/B/C pairs, score once, and publish ``round.json``."""
    scope._require_round(round_number)
    _assert_not_frozen(scope)
    run_context = _run_context(scope, round_number)
    round_dir = scope.round_dir(round_number)
    round_log = round_dir / "round.json"
    if round_log.exists():
        path = _publish_round_log(scope, round_number,
                                  allow_decision_update=True)
        if round_number == ROUND_LIMIT:
            freeze_round(scope, round_number, "round-cap")
        return path

    measurement = round_dir / "measurement.jsonl"
    metadata = round_dir / "measurement_run.json"
    if not metadata.exists():
        result = rm.run_matrix(
            run_context,
            send_arms=dry_run.ARMS,
            seed_rows=(),
            client=client,
            server_window=server_window,
        )
        require(result.success,
                "round measurement is incomplete; rerun to resume missing pairs")
    else:
        require(measurement.is_file(),
                "measurement metadata exists without its measurement log")

    scores_path = round_dir / "scores.json"
    if scores_path.exists():
        _load_completed_score(scope, round_number)
    else:
        require(not (round_dir / "curve.csv").exists()
                and not (round_dir / "carry_forward.json").exists(),
                "partial scorer artifacts exist without scores.json; quarantine "
                "them before retrying")
        _texts, _prompts, _hashes, prompt_manifest = _card_prompt_inputs(
            scope, round_number)
        sm.score_run(
            measurement_dir=round_dir,
            working_source_dir=scope.root,
            prompt_manifest=prompt_manifest,
            output_dir=round_dir,
            ticket_metadata={
                "ticket_id": run_context.ticket,
                "class_name": scope.ctx.class_name,
            },
        )
        _load_completed_score(scope, round_number)

    path = _publish_round_log(scope, round_number)
    if round_number == ROUND_LIMIT:
        freeze_round(scope, round_number, "round-cap")
    elif (scope.round_dir(1) / "round.json").is_file():
        _publish_round_log(scope, 1, allow_decision_update=True)
    return path


# --------------------------------------------------------------- freeze state


def _election_state(scope: WorkingScope, round_number: int) -> dict:
    gate_id = scope.election_gate_id(round_number)
    gate_dir = scope.election_gate_dir(round_number)
    gate_path = gate_dir / "gate.json"
    answers_path = gate_dir / "answers.txt"
    require(gate_path.is_file() and answers_path.is_file(),
            f"missing owner-election gate files for {gate_id}")
    gate = read_json(gate_path)
    raw = answers_path.read_bytes()
    digest = sha256_bytes(raw)
    require(gate.get("gate") == gate_id
            and gate.get("class") == scope.ctx.class_name
            and gate.get("status") == "answered",
            f"owner-election gate {gate_id} is not a completed gate")
    require(gate.get("answer_file_sha256") == digest,
            f"owner-election answer-file hash drift for {gate_id}")
    require(gate.get("elected") in (True, False),
            f"owner-election gate {gate_id} has no yes/no decision")
    return gate


def _freeze_source(scope: WorkingScope, round_number: int, reason: str):
    require(reason in ("owner-freeze", "owner-skip", "round-cap"),
            f"unknown freeze reason: {reason!r}")
    if reason == "owner-skip":
        gate = _election_state(scope, round_number)
        require(gate.get("elected") is False,
                "owner-skip requires a declined round election")
        last_completed = round_number - 1
        card_version = last_completed
        score_path = scope.score_source(round_number)
    else:
        require((scope.round_dir(round_number) / "round.json").is_file(),
                f"{reason} requires completed round {round_number}")
        if reason == "round-cap":
            require(round_number == ROUND_LIMIT,
                    "round-cap is valid only after round 2")
        last_completed = round_number
        card_version = round_number
        score_path = scope.round_dir(round_number) / "scores.json"
    return last_completed, card_version, score_path


def _create_once(path: Path, payload: bytes) -> None:
    require(not path.exists(), f"freeze record already exists and is created once: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".freeze-", suffix=".json", dir=path.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        temporary.write_bytes(payload)
        require(temporary.read_bytes() == payload,
                "temporary freeze record write did not verify")
        temporary.rename(path)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise


def freeze_round(scope: WorkingScope, round_number: int, reason: str) -> Path:
    """Derive and create the terminal freeze record exactly once."""
    scope._require_round(round_number)
    target = scope.root / "hitl" / "freeze.json"
    require(not target.exists(),
            f"freeze record already exists and is created once: {target}")
    last_completed, card_version, score_path = _freeze_source(
        scope, round_number, reason)
    current = verify_card_chain(scope)
    expected = scope.card_version_dir(card_version)
    require(current == expected,
            f"freeze requires card {expected.name}; current card is {current.name}")
    require(score_path.is_file(), f"missing freeze score source: {score_path}")
    scores = read_json(score_path)
    require(scores.get("class") == scope.ctx.class_name,
            "freeze score source class differs from the working scope")
    score_dir = score_path.parent
    final = _final_carry_forward(scope, score_dir, scores)

    card_path = current / "card.json"
    record_path = current / "record.json"
    _texts, prompts, prompt_hashes, _manifest_path = _card_prompt_inputs(
        scope, card_version)
    final_prompts = {}
    for arm in dry_run.ARMS:
        entry = prompts[dry_run.ARM_KEYS[arm]]
        prompt_path = current / Path(*PurePosixPath(entry["file"]).parts)
        final_prompts[arm] = {
            "file": _relative(scope, prompt_path),
            "sha256": prompt_hashes[arm],
        }

    payload = {
        "schema": 1,
        "class": scope.ctx.class_name,
        "reason": reason,
        "election_round": round_number,
        "last_completed_round": last_completed,
        "final_card": {
            "version": f"v{card_version:02d}",
            "file": _relative(scope, card_path),
            "sha256": sha256(card_path),
        },
        "final_prompts": final_prompts,
        "card_chain_head": {
            "file": _relative(scope, record_path),
            "sha256": sha256(record_path),
        },
        "source_scores": {
            "file": _relative(scope, score_path),
            "sha256": sha256(score_path),
        },
        "final_carry_forward": final,
    }
    _create_once(target, json_bytes(payload))
    for completed in range(1, last_completed + 1):
        if (scope.round_dir(completed) / "round.json").is_file():
            _publish_round_log(scope, completed, allow_decision_update=True)
    return target


def _json_ready(value):
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


def _print_result(value) -> None:
    print(json.dumps(_json_ready(value), indent=2, ensure_ascii=False))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    for command, help_text in (
        ("prepare", "prepare the fixed queue, card draft, and contact sheet"),
        ("preflight", "read-only, zero-send validation of a prepared round"),
        ("apply-card", "publish the fixed card draft as the next version"),
        ("run", "run/resume all three arms and score the versioned round"),
        ("verify", "read-only verification of a completed round log"),
    ):
        subparser = commands.add_parser(command, help=help_text)
        pipeline.add_class_args(subparser)
        subparser.add_argument("--round", type=int, required=True,
                               choices=range(1, ROUND_LIMIT + 1))

    freeze_parser = commands.add_parser(
        "freeze", help="create the terminal freeze record exactly once")
    pipeline.add_class_args(freeze_parser)
    freeze_parser.add_argument("--round", type=int, required=True,
                               choices=range(1, ROUND_LIMIT + 1))
    freeze_parser.add_argument(
        "--reason", required=True,
        choices=("owner-freeze", "owner-skip", "round-cap"))

    args = parser.parse_args(argv)
    try:
        scope = WorkingScope(pipeline.context_from_args(args))
        if args.command == "prepare":
            result = prepare_round(scope, args.round)
        elif args.command == "preflight":
            result = preflight_round(scope, args.round)
        elif args.command == "apply-card":
            result = {"card_version": apply_card(
                scope, scope.card_draft_path(args.round))}
        elif args.command == "run":
            result = {"round_log": run_round(scope, args.round)}
        elif args.command == "verify":
            result = verify_round(scope, args.round)
        elif args.command == "freeze":
            result = {"freeze": freeze_round(
                scope, args.round, args.reason)}
        else:  # pragma: no cover - argparse requires one known command.
            parser.error(f"unknown command {args.command!r}")
            return 2
    except (ScopeError, rm.MeasurementError, rd.DiscoveryError,
            sm.ScoreError, dry_run.DryRunError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1
    _print_result(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

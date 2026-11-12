"""Ticket 12a - working-only HITL scope and deterministic confusion queues."""

import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

import dry_run
import hitl_round as hr
import pipeline
import run_measurement as rm
import score_measurement as sm
import stage


CLASS = "concrete_mixer_truck"
QUEUE_IDS = (
    "c0030", "c0049", "c0080", "c0107", "c0123",
    "c0127", "c0237", "c0243", "c0253",
)
QUEUE_COLUMNS = [
    "round", "crop_id", "view_command", "source_arm", "confidence",
    "seen_class", "reason", "target_part", "competing_structure",
    "crop_quality", "target_fully_in_frame",
    "selected_arm_gate_violation", "label_directive",
]
CARD_FIELDS = (
    "display_name", "must_have", "accept", "reject", "confusable",
    "checklist",
)
TEMPLATES = {
    "verification_prompt": (
        "Target: {display_name}\n"
        "Definition: {must_have}\n"
        "Accept:\n{accept}\n"
        "Reject:\n{reject}\n"
        "Confusions: {confusable}\n"
        "{examples_section}\n"
        "Checklist:\n{checklist_block}\n"
        "Schema: {checklist_schema}\n"
    ),
    "examples_section": "Examples:\n{examples_block}\n",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def _card() -> dict:
    return {
        "display_name": "Concrete Mixer Truck",
        "must_have": "a rotating drum mounted behind the cab",
        "accept": "- drum visible\n- rear opening visible\n",
        "reject": "- pump boom\n- dump body\n",
        "confusable": ["concrete_pump_truck", "dump_truck"],
        "checklist": [
            {"key": "target_part", "question": "is the drum visible?"},
            {
                "key": "crop_quality",
                "question": "is the crop usable?",
                "options": ["clear", "partial", "unrecognizable"],
            },
        ],
    }


def _example_entries() -> list[dict]:
    return [
        {"slot": "x01", "status": "good", "sha256": "1" * 64},
        {"slot": "x02", "status": "bad", "sha256": "2" * 64},
        {"slot": "x03", "status": "bad", "sha256": "3" * 64},
    ]


def _rendered_prompts(card: dict) -> dict[str, str]:
    examples = _example_entries()
    return {
        "arm_a": stage.render_prompt(card, TEMPLATES, None),
        "arm_b": stage.render_prompt(card, TEMPLATES, [
            {"slot": item["slot"], "status": item["status"]}
            for item in examples[:2]
        ]),
        "arm_c": stage.render_prompt(card, TEMPLATES, [
            {"slot": item["slot"], "status": item["status"]}
            for item in examples
        ]),
    }


def _prompt_manifest(card: dict) -> dict:
    rendered = _rendered_prompts(card)
    examples = _example_entries()
    files = {
        "arm_a": "prompts/arm-a-definition-only.txt",
        "arm_b": "prompts/arm-b-definition-plus-examples.txt",
        "arm_c": "prompts/arm-c-definition-plus-more-examples.txt",
    }
    names = {
        "arm_a": "definition_only",
        "arm_b": "definition_plus_examples",
        "arm_c": "definition_plus_more_examples",
    }
    return {
        "generated_by": "scripts/dry_run.py",
        "class": CLASS,
        "definition": f"docs/verification/{CLASS}-definition.md",
        "template_source": "configs/classes.yaml",
        **{
            key: {
                "name": names[key],
                "file": files[key],
                "prompt_sha256": hashlib.sha256(
                    rendered[key].encode("utf-8")
                ).hexdigest(),
                "examples": (
                    [] if key == "arm_a" else [
                        {"slot": item["slot"], "sha256": item["sha256"]}
                        for item in (
                            examples[:2] if key == "arm_b" else examples
                        )
                    ]
                ),
            }
            for key in files
        },
    }


@pytest.fixture()
def hitl_fixture(tmp_path):
    out = tmp_path / "reports" / "confirmation" / CLASS
    out.mkdir(parents=True)

    manifest = []
    measurement = []
    false_accepts = []
    for index, crop_id in enumerate(reversed(QUEUE_IDS), 1):
        crop_path = out / "staged" / f"{crop_id}.jpg"
        crop_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new(
            "RGB", (40 + index, 30 + index),
            (20 * index, 10 * index, 255 - 15 * index),
        ).save(crop_path, format="JPEG")
        rel = f"staged/{crop_id}.jpg"
        manifest.append({
            "crop_id": crop_id,
            "file": rel,
            "width": 100 + index,
            "height": 80 + index,
            "bytes": crop_path.stat().st_size,
            "sha256": _sha(crop_path),
        })
        confidence = round(0.80 + index / 100, 2)
        reply = {
            "checklist": {
                "target_part": "no",
                "competing_structure": "yes",
                "crop_quality": "clear",
                "target_fully_in_frame": "no",
            },
            "verdict": "good",
            "seen_class": "concrete mixer truck",
            "confidence": confidence,
            "reason": f"confuses structure for target: {crop_id}",
        }
        measurement.append({
            "crop_id": crop_id,
            "file": rel,
            "arm": "arm-a",
            "raw": json.dumps(reply),
        })
        false_accepts.append({
            "crop_id": crop_id,
            "file": rel,
            "confidence": confidence,
            "seen_class": "concrete mixer truck",
            "verdict": "good",
        })

    manifest_path = out / "manifest_working.jsonl"
    measurement_path = out / "measurement.jsonl"
    _write_jsonl(manifest_path, manifest)
    _write_jsonl(measurement_path, measurement)
    _write_json(out / "mapping_working.json", {"entries": []})
    _write_json(out / "mapping_examples.json", {"entries": _example_entries()})

    card = _card()
    prompts = _prompt_manifest(card)
    rendered = _rendered_prompts(card)
    for key in ("arm_a", "arm_b", "arm_c"):
        prompt_path = out / prompts[key]["file"]
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        prompt_path.write_bytes(rendered[key].encode("utf-8"))
    _write_json(out / "prompts.json", prompts)
    _write_json(out / "dry_run_prep.json", {
        "prompt_sha256": {
            key: prompts[key]["prompt_sha256"]
            for key in ("arm_a", "arm_b", "arm_c")
        },
        "examples": {
            "b_slots": ["x01", "x02"],
            "c_slots": ["x01", "x02", "x03"],
        },
    })

    scores = {
        "class": CLASS,
        "inputs": {
            "manifest_sha256": _sha(manifest_path),
            "measurement_sha256": _sha(measurement_path),
        },
        "arms": {
            "arm-a": {
                "twins-allowed": {"raw_false_accepts": false_accepts},
            },
        },
        "selection": {"arm": "arm-c"},
        "gates": {
            "separation": {
                "ok": False,
                "violations": [{"crop_id": "c0107", "confidence": 0.9}],
            },
        },
    }
    _write_json(out / "scores.json", scores)

    ctx = pipeline.PipelineContext(
        class_name=CLASS,
        experiment="confirmation",
        repo=tmp_path,
        config={"templates": TEMPLATES, "runtime": {}},
        cfg=card,
        dataset_dir=tmp_path / "Datasets" / "unused",
        decision_bar=tmp_path / "decision-bar.md",
        definition_file=tmp_path / "definition.md",
        out_dir=out,
        expected_counts={},
    )
    return {
        "ctx": ctx,
        "out": out,
        "manifest": manifest,
        "measurement": measurement,
        "scores": scores,
        "card": card,
        "prompts": prompts,
    }


def _fill_queue(scope: hr.WorkingScope, round_number: int,
                directives: dict[str, str] | None = None) -> Path:
    path = hr.build_queue(scope, round_number)
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    directives = directives or {
        row["crop_id"]: f"directive for {row['crop_id']}" for row in rows
    }
    for row in rows:
        row["label_directive"] = directives[row["crop_id"]]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=QUEUE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def _answer_round_gate(out: Path, round_number: int, elected: bool = True):
    gate_id = "04-round-1" if round_number == 1 else "05-round-2"
    gate_dir = out / "gates" / gate_id
    gate_dir.mkdir(parents=True, exist_ok=True)
    answer = (
        f"# {gate_id}\nQ1. Run round?\n"
        f"Answer: {'yes' if elected else 'no'}\n"
        "Q2. Wording?\nAnswer: keep the owner’s exact words\n"
    ).encode("utf-8")
    (gate_dir / "answers.txt").write_bytes(answer)
    _write_json(gate_dir / "gate.json", {
        "schema": 1,
        "gate": gate_id,
        "class": CLASS,
        "status": "answered",
        "answers": {
            "Q1": "yes — run it" if elected else "no — freeze",
            "Q2": "keep the owner’s exact words",
        },
        "answer_file": "answers.txt",
        "answer_file_sha256": hashlib.sha256(answer).hexdigest(),
        "answer_channel": "disk",
        "elected": elected,
    })
    return gate_dir


def _edit_draft(path: Path, suffix: str = ", never a pump boom") -> bytes:
    card = json.loads(path.read_text(encoding="utf-8"))
    card["must_have"] += suffix
    payload = (json.dumps(card, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8")
    path.write_bytes(payload)
    return payload


def _round_two_sources(hitl_fixture) -> None:
    out = hitl_fixture["out"]
    round_dir = out / "hitl" / "round-01"
    rows = []
    false_accepts = []
    for original in hitl_fixture["measurement"]:
        row = dict(original)
        row["arm"] = "arm-c"
        rows.append(row)
        reply = json.loads(row["raw"])
        false_accepts.append({
            "crop_id": row["crop_id"],
            "file": row["file"],
            "confidence": reply["confidence"],
            "seen_class": reply["seen_class"],
            "verdict": "good",
        })
    measurement = round_dir / "measurement.jsonl"
    _write_jsonl(measurement, rows)
    _write_json(round_dir / "scores.json", {
        "class": CLASS,
        "inputs": {
            "manifest_sha256": _sha(out / "manifest_working.jsonl"),
            "measurement_sha256": _sha(measurement),
        },
        "arms": {
            "arm-c": {
                "twins-allowed": {"raw_false_accepts": false_accepts},
            },
        },
        "selection": {"arm": "arm-c"},
        "gates": {"separation": {"violations": []}},
    })


def _publish_card_for_round(hitl_fixture, round_number: int) -> Path:
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    if round_number == 1:
        hr.bootstrap_card(scope)
    elif not (scope.round_dir(1) / "scores.json").exists():
        _round_two_sources(hitl_fixture)
    draft = hr.prepare_card_draft(scope, round_number)
    _edit_draft(draft, f", round {round_number}")
    _fill_queue(scope, round_number)
    _answer_round_gate(hitl_fixture["out"], round_number)
    return hr.apply_card(scope, draft)


def _seed_round_runtime(hitl_fixture) -> None:
    out = hitl_fixture["out"]
    _write_json(out / "split.json", {
        "working": {"boxes": len(hitl_fixture["manifest"])},
        "held_back": {"boxes": 4},
    })
    _write_json(out / "dry_run_summary.json", {
        "context_window": dry_run.DEFAULT_WINDOW,
        "downscale_policy": {"max_side": 0, "native": True},
    })
    mapping = []
    for index, row in enumerate(hitl_fixture["manifest"]):
        mapping.append({
            "crop_id": row["crop_id"],
            "sha256": row["sha256"],
            "image": f"images/source-{index}.jpg",
            "box_index": index,
            "status": "bad" if index < 2 else "good",
        })
    _write_json(out / "mapping_working.json", {"entries": mapping})


def _runner_metadata(scope: hr.WorkingScope, round_number: int,
                     matrix: dict) -> dict:
    version = scope.card_version_dir(round_number)
    prompts = json.loads((version / "prompts.json").read_text("utf-8"))
    prompt_hashes = {
        arm: prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"]
        for arm in dry_run.ARMS
    }
    return {
        "ticket": f"12{'c' if round_number == 1 else 'd'}-round-{round_number}",
        "class": CLASS,
        "purpose": f"HITL round {round_number}",
        "temperature": dry_run.TEMPERATURE,
        "max_tokens": dry_run.MAX_TOKENS,
        "max_model_len": dry_run.DEFAULT_WINDOW,
        "image_policy": {"max_side": 0, "native": True},
        "owner_decisions": {},
        "arm_a_seed": {"source": None, "records": 0, "resent": True},
        "working_boxes": len(scope.manifest),
        "held_back_boxes_never_read": 4,
        "manifest_sha256": _sha(scope.manifest_path),
        "prompt_sha256": prompt_hashes,
        "matrix": matrix,
        "records": len(scope.manifest) * len(dry_run.ARMS),
        "requests_this_invocation": len(scope.manifest) * len(dry_run.ARMS),
        "invalid_json_replies": 0,
        "downscaled": [],
        "all_fit": True,
        "prompt_tokens_max": 100,
        "prompt_tokens_avg": 90.0,
        "latency_avg_s": 0.1,
        "latency_max_s": 0.2,
        "log": "measurement.jsonl",
    }


def _score_payload(scope: hr.WorkingScope, round_number: int,
                   eligible: bool = True) -> tuple[dict, dict | None]:
    selection = {
        "arm": "arm-b",
        "threshold": 0.8,
        "classification": "qualified",
        "touches": {"numerator": 2, "denominator": 9, "rate": 2 / 9,
                    "wilson95": [0.063, 0.547]},
        "false_accept": {"numerator": 0, "denominator": 2, "rate": 0.0,
                         "wilson95": [0.0, 0.658]},
        "fa_limit": 0.01,
        "eligible": ["arm-b"],
    }
    separation = {
        "ok": eligible,
        "dial": 0.8,
        "n_false_accepts": 1,
        "violations": [] if eligible else [
            {"crop_id": "c0107", "confidence": 0.9}],
    }
    false_rejects = {
        "breach": False,
        "numerator": 0,
        "denominator": 7,
        "rate": 0.0,
        "ceiling": 0.1,
    }
    raw_rate = {
        "numerator": 1,
        "denominator": 2,
        "rate": 0.5,
        "wilson95": [0.095, 0.905],
    }
    scores = {
        "generated_by": "scripts/score_measurement.py",
        "ticket": f"12{'c' if round_number == 1 else 'd'}-round-{round_number}",
        "date": "2026-11-11",
        "class": CLASS,
        "inputs": {
            "measurement_sha256": _sha(scope.round_dir(round_number) /
                                        "measurement.jsonl"),
            "measurement_run_sha256": _sha(scope.round_dir(round_number) /
                                            "measurement_run.json"),
            "manifest_sha256": _sha(scope.manifest_path),
            "mapping_sha256": _sha(scope.mapping_path),
            "examples_sha256": _sha(scope.examples_path),
            "prompts_sha256": _sha(scope.card_version_dir(round_number) /
                                   "prompts.json"),
        },
        "arms": {
            arm: {
                "twins-allowed": {
                    "raw_threshold_0": {"false_accept": raw_rate},
                    "raw_false_accepts": [
                        {
                            "crop_id": item["crop_id"],
                            "file": item["file"],
                            "confidence": 0.9,
                            "seen_class": "concrete mixer truck",
                            "verdict": "good",
                        }
                        for item in list(scope.manifest)[:2]
                    ],
                    "dial": {"decision_1pct": {
                        "threshold": 0.8,
                        "false_accept": raw_rate,
                        "false_reject": false_rejects,
                        "touches": selection["touches"],
                    }},
                },
            }
            for arm in dry_run.ARMS
        },
        "selection": selection,
        "c_arm_rule": {"template_default": "arm-b", "threshold_pp": 5.0},
        "gates": {
            "separation": separation,
            "false_rejects": false_rejects,
            "carry_forward_written": eligible,
            "refusals": [] if eligible else [
                "separation: 1 raw false accept at/above the dial 0.8"],
        },
    }
    carry = None
    if eligible:
        carry = {
            "generated_by": "scripts/score_measurement.py",
            "ticket": scores["ticket"],
            "date": scores["date"],
            "class": CLASS,
            "arm": "arm-b",
            "column": "twins-allowed",
            "dial": {key: selection[key] for key in (
                "threshold", "classification", "touches", "false_accept",
                "fa_limit")},
            "prompt": {"arm": "arm-b", "file": "prompts/arm-b-definition-plus-examples.txt",
                       "sha256": json.loads((scope.card_version_dir(round_number) /
                                             "prompts.json").read_text("utf-8"))[
                                                 "arm_b"]["prompt_sha256"]},
            "gates": {"separation": separation,
                      "false_rejects": false_rejects},
            "source_hashes": scores["inputs"],
            "scope": "the only configuration ticket 14 may send",
        }
        scores["carry_forward"] = carry
    else:
        scores["carry_forward"] = None
    return scores, carry


def _fake_round_seams(monkeypatch, hitl_fixture, eligible: bool = True,
                      first_run_success: bool = True):
    calls = {"runner": [], "scorer": []}

    def fake_runner(run_context, send_arms, seed_rows, client=None,
                    server_window=dry_run.DEFAULT_WINDOW):
        calls["runner"].append((run_context, tuple(send_arms), tuple(seed_rows)))
        if not first_run_success and len(calls["runner"]) == 1:
            run_context.output_dir.mkdir(parents=True, exist_ok=True)
            _write_jsonl(run_context.output_dir / "measurement.jsonl", [{
                "crop_id": run_context.manifest[0]["crop_id"],
                "arm": "arm-a",
            }])
            return rm.RunResult(False, {"complete": False}, 1, None)
        rows = []
        for item in run_context.manifest:
            for arm in dry_run.ARMS:
                rows.append({
                    "crop_id": item["crop_id"],
                    "file": item["file"],
                    "arm": arm,
                    "raw": json.dumps({
                        "checklist": {
                            "target_part": "no",
                            "competing_structure": "yes",
                            "crop_quality": "clear",
                            "target_fully_in_frame": "no",
                        },
                        "verdict": "good",
                        "seen_class": "concrete mixer truck",
                        "confidence": 0.9,
                        "reason": f"round confusion: {item['crop_id']}",
                    }),
                })
        _write_jsonl(run_context.output_dir / "measurement.jsonl", rows)
        matrix = {
            "working_crops": len(run_context.manifest),
            "arms": list(dry_run.ARMS),
            "expected_pairs": len(rows),
            "seeded_pairs": 0,
            "to_send_pairs": len(rows),
            "logged_pairs": len(rows),
            "remaining_pairs": 0,
            "missing_pairs": 0,
            "duplicate_rows": 0,
            "pairs_outside_matrix": [],
            "complete": True,
        }
        meta = _runner_metadata(
            hr.WorkingScope(hitl_fixture["ctx"]),
            int(run_context.output_dir.name.rsplit("-", 1)[1]), matrix)
        _write_json(run_context.output_dir / "measurement_run.json", meta)
        return rm.RunResult(True, matrix, len(rows), meta)

    def fake_scorer(measurement_dir, working_source_dir, prompt_manifest,
                    output_dir, ticket_metadata):
        round_number = int(output_dir.name.rsplit("-", 1)[1])
        scope = hr.WorkingScope(hitl_fixture["ctx"])
        scores, carry = _score_payload(scope, round_number, eligible)
        _write_json(output_dir / "scores.json", scores)
        (output_dir / "curve.csv").write_text(
            "arm,column,threshold\narm-b,twins-allowed,0.8\n",
            encoding="utf-8")
        carry_path = output_dir / "carry_forward.json"
        if carry is None:
            if carry_path.exists():
                carry_path.unlink()
        else:
            _write_json(carry_path, carry)
        calls["scorer"].append({
            "measurement_dir": measurement_dir,
            "working_source_dir": working_source_dir,
            "prompt_manifest": prompt_manifest,
            "output_dir": output_dir,
            "ticket_metadata": ticket_metadata,
        })
        return sm.ScoreResult(
            carry is not None, scores, scores["gates"]["refusals"], carry)

    monkeypatch.setattr(rm, "run_matrix", fake_runner)
    monkeypatch.setattr(sm, "score_run", fake_scorer)
    return calls


# ----------------------------------------------------------- working scope


def test_working_scope_accepts_only_semantic_working_inputs_and_listed_crop(
        hitl_fixture):
    out = hitl_fixture["out"]
    scope = hr.WorkingScope(hitl_fixture["ctx"])

    assert scope.manifest_path == out / "manifest_working.jsonl"
    assert scope.mapping_path == out / "mapping_working.json"
    assert scope.examples_path == out / "mapping_examples.json"
    assert scope.score_source(1) == out / "scores.json"
    assert scope.measurement_source(1) == out / "measurement.jsonl"
    assert scope.resolve_crop("c0107") == out / "staged" / "c0107.jpg"

    allowed = scope.assert_allowed(out / "manifest_working.jsonl")
    assert allowed == (out / "manifest_working.jsonl").resolve()


@pytest.mark.parametrize("candidate", [
    "manifest_held.jsonl",
    "staged_held/c0107.jpg",
    "sealed_run.json",
    "staged/not-in-manifest.jpg",
])
def test_working_scope_rejects_held_sealed_and_unlisted_paths_before_read(
        hitl_fixture, candidate):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    path = hitl_fixture["out"] / candidate
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"must never be read")

    with pytest.raises(hr.ScopeError, match="allowlist"):
        scope.assert_allowed(path)


def test_working_scope_rejects_sibling_and_traversal_paths(hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    out = hitl_fixture["out"]

    with pytest.raises(hr.ScopeError, match="allowlist"):
        scope.assert_allowed(out.parent / "sibling" / "scores.json")
    with pytest.raises(hr.ScopeError, match="traversal"):
        scope.assert_allowed(out / "staged" / ".." / "manifest_working.jsonl")


def test_working_scope_rejects_unknown_crop_and_crop_hash_drift(hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])

    with pytest.raises(hr.ScopeError, match="unknown working crop"):
        scope.resolve_crop("c9999")

    crop = hitl_fixture["out"] / "staged" / "c0107.jpg"
    crop.write_bytes(b"tampered")
    with pytest.raises(hr.ScopeError, match="hash"):
        scope.resolve_crop("c0107")


# ------------------------------------------------------ confusion queue


def test_build_round_one_queue_is_sorted_deterministic_and_marks_c0107(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])

    path = hr.build_queue(scope, 1)
    first_bytes = path.read_bytes()
    assert hr.build_queue(scope, 1).read_bytes() == first_bytes
    assert path == hitl_fixture["out"] / "hitl_round1_queue.csv"
    assert b"\r\n" not in first_bytes

    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        assert reader.fieldnames == QUEUE_COLUMNS

    assert len(rows) == 9
    assert [row["crop_id"] for row in rows] == sorted(QUEUE_IDS)
    assert {row["round"] for row in rows} == {"1"}
    assert {row["source_arm"] for row in rows} == {"arm-a"}
    assert all(row["label_directive"] == "" for row in rows)
    assert all(
        row["view_command"]
        == f"python scripts/view_crop.py --class {CLASS} {row['crop_id']}"
        for row in rows
    )

    marked = [row["crop_id"] for row in rows
              if row["selected_arm_gate_violation"] == "yes"]
    assert marked == ["c0107"]
    c0107 = next(row for row in rows if row["crop_id"] == "c0107")
    assert c0107["reason"] == "confuses structure for target: c0107"
    assert c0107["target_part"] == "no"
    assert c0107["competing_structure"] == "yes"
    assert c0107["crop_quality"] == "clear"
    assert c0107["target_fully_in_frame"] == "no"


def test_build_queue_accepts_the_scorers_normalized_seen_class(hitl_fixture):
    out = hitl_fixture["out"]
    measurement_path = out / "measurement.jsonl"
    measurement = list(hitl_fixture["measurement"])
    target = next(row for row in measurement if row["crop_id"] == "c0030")
    reply = json.loads(target["raw"])
    reply["seen_class"] = "Concrete Mixer Truck"
    target["raw"] = json.dumps(reply)
    _write_jsonl(measurement_path, measurement)

    scores = dict(hitl_fixture["scores"])
    scores["inputs"] = dict(scores["inputs"])
    scores["inputs"]["measurement_sha256"] = _sha(measurement_path)
    _write_json(out / "scores.json", scores)

    queue = hr.build_queue(hr.WorkingScope(hitl_fixture["ctx"]), 1)

    with queue.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    c0030 = next(row for row in rows if row["crop_id"] == "c0030")
    assert c0030["seen_class"] == "concrete mixer truck"


def test_build_queue_refuses_score_source_hash_drift_without_writing(
        hitl_fixture):
    out = hitl_fixture["out"]
    measurement = out / "measurement.jsonl"
    measurement.write_bytes(measurement.read_bytes() + b"{}\n")

    with pytest.raises(hr.ScopeError, match="measurement hash"):
        hr.build_queue(hr.WorkingScope(hitl_fixture["ctx"]), 1)
    assert not (out / "hitl_round1_queue.csv").exists()


# ---------------------------------------------------------- card history


def test_bootstrap_card_writes_deterministic_v00_and_reproduces_prompt_bytes(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    baseline_prompt_bytes = {
        key: (hitl_fixture["out"] / hitl_fixture["prompts"][key]["file"])
        .read_bytes()
        for key in ("arm_a", "arm_b", "arm_c")
    }
    expected_card = (
        json.dumps(
            {key: hitl_fixture["card"][key] for key in CARD_FIELDS},
            indent=2,
            ensure_ascii=False,
        ) + "\n"
    ).encode("utf-8")

    version_dir = hr.bootstrap_card(scope)
    first = {
        path.relative_to(version_dir).as_posix(): path.read_bytes()
        for path in version_dir.rglob("*") if path.is_file()
    }

    assert version_dir == hitl_fixture["out"] / "hitl" / "cards" / "v00"
    assert (version_dir / "card.json").read_bytes() == expected_card
    manifest = json.loads((version_dir / "prompts.json").read_text("utf-8"))
    for key in ("arm_a", "arm_b", "arm_c"):
        prompt = version_dir / manifest[key]["file"]
        assert prompt.read_bytes() == baseline_prompt_bytes[key]
        assert _sha(prompt) == hitl_fixture["prompts"][key]["prompt_sha256"]
        assert manifest[key]["examples"] == hitl_fixture["prompts"][key]["examples"]

    record = json.loads((version_dir / "record.json").read_text("utf-8"))
    assert record["version"] == "v00"
    assert record["round"] == 0
    assert record["previous_record_sha256"] is None
    assert record["previous_card_sha256"] is None
    assert record["previous_prompt_sha256"] is None
    assert record["card_sha256"] == hashlib.sha256(expected_card).hexdigest()
    assert record["prompt_sha256"] == {
        key: hitl_fixture["prompts"][key]["prompt_sha256"]
        for key in ("arm_a", "arm_b", "arm_c")
    }

    assert hr.bootstrap_card(scope) == version_dir
    assert {
        path.relative_to(version_dir).as_posix(): path.read_bytes()
        for path in version_dir.rglob("*") if path.is_file()
    } == first


def test_bootstrap_card_refuses_to_repair_mutated_history(hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    version_dir = hr.bootstrap_card(scope)
    prompt = version_dir / "prompts" / "arm-b-definition-plus-examples.txt"
    prompt.write_bytes(prompt.read_bytes() + b"tampered")

    with pytest.raises(hr.ScopeError, match="prompt.*hash|hash.*prompt"):
        hr.bootstrap_card(scope)

    assert prompt.read_bytes().endswith(b"tampered")


def test_prepare_and_apply_card_preserve_answers_and_publish_hashed_v01(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    v00 = hr.bootstrap_card(scope)
    draft = hr.prepare_card_draft(scope, 1)
    assert draft == hitl_fixture["out"] / "hitl" / "round-01" / \
        "card-draft.json"
    assert draft.read_bytes() == (v00 / "card.json").read_bytes()
    draft_bytes = _edit_draft(draft)

    special = '  keep comma, "quote", café\nsecond line  '
    directives = {
        crop_id: (special if crop_id == "c0030" else f"directive {crop_id}")
        for crop_id in QUEUE_IDS
    }
    queue = _fill_queue(scope, 1, directives)
    queue_bytes = queue.read_bytes()
    gate_dir = _answer_round_gate(hitl_fixture["out"], 1)

    v01 = hr.apply_card(scope, draft)

    assert v01 == hitl_fixture["out"] / "hitl" / "cards" / "v01"
    assert (v01 / "card.json").read_bytes() == draft_bytes
    assert (v01 / "owner-answers.csv").read_bytes() == queue_bytes
    answers = json.loads((v01 / "owner-answers.json").read_text("utf-8"))
    assert answers == {
        "round": 1,
        "answers": [
            {"crop_id": crop_id, "label_directive": directives[crop_id]}
            for crop_id in sorted(QUEUE_IDS)
        ],
    }
    assert answers["answers"][0]["label_directive"] == special

    expected_diff = (
        "--- v00/card.json\n"
        "+++ v01/card.json\n"
        "@@ -1,6 +1,6 @@\n"
        " {\n"
        '   "display_name": "Concrete Mixer Truck",\n'
        '-  "must_have": "a rotating drum mounted behind the cab",\n'
        '+  "must_have": "a rotating drum mounted behind the cab, never a pump boom",\n'
        '   "accept": "- drum visible\\n- rear opening visible\\n",\n'
        '   "reject": "- pump boom\\n- dump body\\n",\n'
        '   "confusable": [\n'
    ).encode("utf-8")
    assert (v01 / "card.diff").read_bytes() == expected_diff

    old_manifest = json.loads((v00 / "prompts.json").read_text("utf-8"))
    new_manifest = json.loads((v01 / "prompts.json").read_text("utf-8"))
    old_hashes = {key: old_manifest[key]["prompt_sha256"] for key in hr.ARM_KEYS}
    new_hashes = {key: new_manifest[key]["prompt_sha256"] for key in hr.ARM_KEYS}
    assert all(new_hashes[key] != old_hashes[key] for key in hr.ARM_KEYS)
    for key in hr.ARM_KEYS:
        prompt = v01 / new_manifest[key]["file"]
        assert _sha(prompt) == new_hashes[key]
        assert new_manifest[key]["examples"] == old_manifest[key]["examples"]

    record = json.loads((v01 / "record.json").read_text("utf-8"))
    assert record["version"] == "v01"
    assert record["round"] == 1
    assert record["previous_record_sha256"] == _sha(v00 / "record.json")
    assert record["previous_card_sha256"] == _sha(v00 / "card.json")
    assert record["card_sha256"] == _sha(v01 / "card.json")
    assert record["previous_prompt_sha256"] == old_hashes
    assert record["prompt_sha256"] == new_hashes
    assert record["queue_sha256"] == hashlib.sha256(queue_bytes).hexdigest()
    assert record["answers_sha256"] == _sha(v01 / "owner-answers.json")
    assert record["diff_sha256"] == hashlib.sha256(expected_diff).hexdigest()
    assert record["example_sha256"] == json.loads(
        (v00 / "record.json").read_text("utf-8"))["example_sha256"]
    gate_bytes = (gate_dir / "answers.txt").read_bytes()
    assert record["owner_election"] == {
        "gate": "04-round-1",
        "answers": {
            "Q1": "yes — run it",
            "Q2": "keep the owner’s exact words",
        },
        "answer_file": "gates/04-round-1/answers.txt",
        "answer_file_sha256": hashlib.sha256(gate_bytes).hexdigest(),
    }
    assert hr.verify_card_chain(scope) == v01


def test_apply_card_refuses_missing_duplicate_blank_or_normalized_answers(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    hr.bootstrap_card(scope)
    draft = hr.prepare_card_draft(scope, 1)
    _edit_draft(draft)
    queue = _fill_queue(scope, 1)
    _answer_round_gate(hitl_fixture["out"], 1)

    with queue.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    rows[-1]["label_directive"] = "   "
    rows.append(dict(rows[0]))
    with queue.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=QUEUE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    with pytest.raises(hr.ScopeError, match="duplicate|blank"):
        hr.apply_card(scope, draft)
    assert not scope.card_version_dir(1).exists()


def test_apply_card_refuses_wrong_draft_path_gate_decline_and_existing_version(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    hr.bootstrap_card(scope)
    draft = hr.prepare_card_draft(scope, 1)
    _edit_draft(draft)
    _fill_queue(scope, 1)
    _answer_round_gate(hitl_fixture["out"], 1, elected=False)

    alternate = hitl_fixture["out"] / "alternate-card.json"
    alternate.write_bytes(draft.read_bytes())
    with pytest.raises(hr.ScopeError, match="fixed card draft"):
        hr.apply_card(scope, alternate)
    with pytest.raises(hr.ScopeError, match="elected|answered yes"):
        hr.apply_card(scope, draft)
    assert not scope.card_version_dir(1).exists()

    _answer_round_gate(hitl_fixture["out"], 1, elected=True)
    v01 = hr.apply_card(scope, draft)
    before = {
        path.relative_to(v01).as_posix(): path.read_bytes()
        for path in v01.rglob("*") if path.is_file()
    }
    with pytest.raises(hr.ScopeError, match="round.*current|version.*exists"):
        hr.apply_card(scope, draft)
    assert {
        path.relative_to(v01).as_posix(): path.read_bytes()
        for path in v01.rglob("*") if path.is_file()
    } == before


@pytest.mark.parametrize("relative", [
    "card.json",
    "prompts/arm-c-definition-plus-more-examples.txt",
    "record.json",
])
def test_apply_card_refuses_prior_history_mutation(hitl_fixture, relative):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    v00 = hr.bootstrap_card(scope)
    draft = hr.prepare_card_draft(scope, 1)
    _edit_draft(draft)
    _fill_queue(scope, 1)
    _answer_round_gate(hitl_fixture["out"], 1)
    target = v00 / relative
    target.write_bytes(target.read_bytes() + b"tampered")

    with pytest.raises(hr.ScopeError, match="hash|bytes|JSON"):
        hr.apply_card(scope, draft)
    assert not scope.card_version_dir(1).exists()


def test_apply_card_publishes_consecutive_v02_and_refuses_history_gap(
        hitl_fixture):
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    hr.bootstrap_card(scope)
    draft1 = hr.prepare_card_draft(scope, 1)
    _edit_draft(draft1, ", round one")
    _fill_queue(scope, 1)
    _answer_round_gate(hitl_fixture["out"], 1)
    v01 = hr.apply_card(scope, draft1)

    _round_two_sources(hitl_fixture)
    draft2 = hr.prepare_card_draft(scope, 2)
    assert draft2.read_bytes() == (v01 / "card.json").read_bytes()
    _edit_draft(draft2, ", round two")
    _fill_queue(scope, 2)
    _answer_round_gate(hitl_fixture["out"], 2)
    v02 = hr.apply_card(scope, draft2)
    assert v02 == scope.card_version_dir(2)
    assert hr.verify_card_chain(scope) == v02

    moved = scope.cards_dir / "v01-missing"
    v01.rename(moved)
    with pytest.raises(hr.ScopeError, match="consecutive|gap|version"):
        hr.verify_card_chain(scope)
    assert v02.is_dir()


# ---------------------------------------------------- prepare / preflight / verify


def test_prepare_round_creates_fixed_owner_artifacts_without_sends(
        hitl_fixture, monkeypatch):
    calls = []
    monkeypatch.setattr(rm, "run_matrix", lambda *args, **kwargs: calls.append(args))

    prepared = hr.prepare_round(hr.WorkingScope(hitl_fixture["ctx"]), 1)

    out = hitl_fixture["out"]
    assert prepared == {
        "queue": out / "hitl_round1_queue.csv",
        "card": out / "hitl" / "cards" / "v00" / "card.json",
        "draft": out / "hitl" / "round-01" / "card-draft.json",
        "contact_sheet": out / "hitl" / "round-01" / "confusions-sheet-01.jpg",
    }
    assert calls == []
    with prepared["queue"].open(newline="", encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 9
    with Image.open(prepared["contact_sheet"]) as sheet:
        assert sheet.format == "JPEG"
        assert sheet.width > 0 and sheet.height > 0


def test_preflight_reports_planned_matrix_and_run_blockers_without_sends(
        hitl_fixture, monkeypatch):
    calls = []
    monkeypatch.setattr(rm, "run_matrix", lambda *args, **kwargs: calls.append(args))
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    hr.prepare_round(scope, 1)

    report = hr.preflight_round(scope, 1)

    assert report["class"] == CLASS
    assert report["round"] == 1
    assert report["zero_send"] is True
    assert report["working_crops"] == 9
    assert report["arms"] == ["arm-a", "arm-b", "arm-c"]
    assert report["planned_pairs"] == 27
    assert report["crop_hashes_valid"] == 9
    assert report["baseline_card_verified"] == "v00"
    assert report["ready_to_run"] is False
    assert set(report["run_blockers"]) == {
        "owner election 04-round-1 is not answered yes",
        "card v01 is not the verified current card",
    }
    assert calls == []


def test_verify_rebuilds_completed_round_projection_without_sends(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    _fake_round_seams(monkeypatch, hitl_fixture)
    round_log = hr.run_round(scope, 1, client=object())
    monkeypatch.setattr(rm, "run_matrix", lambda *args, **kwargs: pytest.fail(
        "verify must not invoke the matrix runner"))

    verified = hr.verify_round(scope, 1)

    assert verified == {
        "class": CLASS,
        "round": 1,
        "status": "verified",
        "round_log": round_log,
        "round_log_sha256": _sha(round_log),
        "zero_send": True,
    }


def test_hitl_cli_prepare_preflight_and_verify_use_configured_scope(
        hitl_fixture, monkeypatch, capsys):
    monkeypatch.setattr(pipeline, "context_from_args",
                        lambda args: hitl_fixture["ctx"])

    assert hr.main(["prepare", "--round", "1", "--class", CLASS]) == 0
    prepared = json.loads(capsys.readouterr().out)
    assert prepared["queue"].endswith("hitl_round1_queue.csv")
    assert prepared["contact_sheet"].endswith(
        "hitl/round-01/confusions-sheet-01.jpg")

    assert hr.main(["preflight", "--round", "1", "--class", CLASS]) == 0
    preflight = json.loads(capsys.readouterr().out)
    assert preflight["zero_send"] is True
    assert preflight["planned_pairs"] == 27

    assert hr.main(["verify", "--round", "1", "--class", CLASS]) == 1
    assert "missing completed round log" in capsys.readouterr().err


# ---------------------------------------------------- round run and freeze


def test_run_round_reuses_all_arm_runner_and_scorer_in_versioned_directory(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    v01 = _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    baseline = {
        name: (scope.root / name).read_bytes()
        for name in ("measurement.jsonl", "scores.json")
    }
    calls = _fake_round_seams(monkeypatch, hitl_fixture)

    round_log = hr.run_round(scope, 1, client=SimpleNamespace(model_name="fake"))

    assert round_log == scope.round_dir(1) / "round.json"
    assert len(calls["runner"]) == 1
    run_context, send_arms, seed_rows = calls["runner"][0]
    assert isinstance(run_context, rm.MatrixRunContext)
    assert run_context.working_source_dir == scope.root
    assert run_context.output_dir == scope.round_dir(1)
    assert send_arms == dry_run.ARMS
    assert seed_rows == ()
    assert run_context.manifest_sha256 == _sha(scope.manifest_path)
    assert run_context.prompt_sha256 == {
        arm: json.loads((v01 / "prompts.json").read_text("utf-8"))[
            dry_run.ARM_KEYS[arm]]["prompt_sha256"]
        for arm in dry_run.ARMS
    }

    assert calls["scorer"] == [{
        "measurement_dir": scope.round_dir(1),
        "working_source_dir": scope.root,
        "prompt_manifest": v01 / "prompts.json",
        "output_dir": scope.round_dir(1),
        "ticket_metadata": {
            "ticket_id": "12c-round-1-rerun",
            "class_name": CLASS,
        },
    }]
    assert {
        name: (scope.root / name).read_bytes()
        for name in baseline
    } == baseline

    logged = json.loads(round_log.read_text("utf-8"))
    scores = json.loads((scope.round_dir(1) / "scores.json").read_text("utf-8"))
    assert logged["schema"] == 1
    assert logged["class"] == CLASS
    assert logged["round"] == 1
    assert logged["status"] == "completed"
    assert logged["queue"]["crop_ids"] == sorted(QUEUE_IDS)
    assert logged["owner_answers"]["answers"][0] == {
        "crop_id": "c0030",
        "label_directive": "directive for c0030",
    }
    assert logged["card_update"]["from_version"] == "v00"
    assert logged["card_update"]["to_version"] == "v01"
    assert logged["measurement"]["matrix"]["expected_pairs"] == 27
    assert logged["measurement"]["settings"] == {
        "temperature": dry_run.TEMPERATURE,
        "max_tokens": dry_run.MAX_TOKENS,
        "max_model_len": dry_run.DEFAULT_WINDOW,
        "image_policy": {"max_side": 0, "native": True},
    }
    assert logged["scores"]["arms"]["arm-b"]["twins-allowed"][
        "raw_threshold_0"]["false_accept"] == scores["arms"]["arm-b"][
            "twins-allowed"]["raw_threshold_0"]["false_accept"]
    assert logged["final_carry_forward"]["status"] == "eligible"
    assert logged["final_carry_forward"]["arm"] == "arm-b"
    assert logged["final_carry_forward"]["dial"] == scores[
        "carry_forward"]["dial"]
    assert logged["next_decision"] == "pending"

    first_bytes = round_log.read_bytes()
    assert hr.run_round(scope, 1, client=object()) == round_log
    assert round_log.read_bytes() == first_bytes
    assert len(calls["runner"]) == 1
    assert len(calls["scorer"]) == 1


def test_run_round_preserves_partial_matrix_and_resumes_before_scoring(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    calls = _fake_round_seams(
        monkeypatch, hitl_fixture, first_run_success=False)

    with pytest.raises(hr.ScopeError, match="incomplete|resume"):
        hr.run_round(scope, 1, client=object())

    partial = scope.round_dir(1) / "measurement.jsonl"
    assert partial.is_file()
    assert not (scope.round_dir(1) / "measurement_run.json").exists()
    assert not (scope.round_dir(1) / "scores.json").exists()
    assert not (scope.round_dir(1) / "round.json").exists()
    assert calls["scorer"] == []

    round_log = hr.run_round(scope, 1, client=object())
    assert round_log.is_file()
    assert len(calls["runner"]) == 2
    assert calls["runner"][0][0].output_dir == calls["runner"][1][0].output_dir
    assert len(calls["scorer"]) == 1


def test_run_round_preserves_refused_scores_without_false_carry_forward(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    _fake_round_seams(monkeypatch, hitl_fixture, eligible=False)

    round_log = hr.run_round(scope, 1, client=object())

    round_dir = scope.round_dir(1)
    assert (round_dir / "scores.json").is_file()
    assert (round_dir / "curve.csv").is_file()
    assert not (round_dir / "carry_forward.json").exists()
    logged = json.loads(round_log.read_text("utf-8"))
    assert logged["status"] == "completed"
    assert logged["final_carry_forward"] == {
        "status": "refused",
        "arm": None,
        "dial": None,
        "refusals": [
            "separation: 1 raw false accept at/above the dial 0.8"],
        "candidate_selection": json.loads(
            (round_dir / "scores.json").read_text("utf-8"))["selection"],
    }


def test_freeze_round_is_create_once_and_blocks_every_round_mutation(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    calls = _fake_round_seams(monkeypatch, hitl_fixture)
    hr.run_round(scope, 1, client=object())

    freeze_path = hr.freeze_round(scope, 1, "owner-freeze")
    freeze_bytes = freeze_path.read_bytes()
    frozen = json.loads(freeze_bytes.decode("utf-8"))
    carry = json.loads(
        (scope.round_dir(1) / "carry_forward.json").read_text("utf-8"))
    assert freeze_path == scope.root / "hitl" / "freeze.json"
    assert frozen["schema"] == 1
    assert frozen["class"] == CLASS
    assert frozen["reason"] == "owner-freeze"
    assert frozen["election_round"] == 1
    assert frozen["last_completed_round"] == 1
    assert frozen["final_card"] == {
        "version": "v01",
        "file": "hitl/cards/v01/card.json",
        "sha256": _sha(scope.card_version_dir(1) / "card.json"),
    }
    assert frozen["card_chain_head"] == {
        "file": "hitl/cards/v01/record.json",
        "sha256": _sha(scope.card_version_dir(1) / "record.json"),
    }
    assert frozen["source_scores"] == {
        "file": "hitl/round-01/scores.json",
        "sha256": _sha(scope.round_dir(1) / "scores.json"),
    }
    assert frozen["final_carry_forward"] == {
        "status": "eligible",
        "arm": "arm-b",
        "dial": carry["dial"],
        "evidence": carry,
    }
    assert set(frozen["final_prompts"]) == set(dry_run.ARMS)
    for arm, prompt in frozen["final_prompts"].items():
        assert _sha(scope.root / prompt["file"]) == prompt["sha256"]

    with pytest.raises(hr.ScopeError, match="already exists|created once|frozen"):
        hr.freeze_round(scope, 1, "owner-freeze")
    assert freeze_path.read_bytes() == freeze_bytes

    with pytest.raises(hr.ScopeError, match="frozen"):
        hr.prepare_card_draft(scope, 2)
    with pytest.raises(hr.ScopeError, match="frozen"):
        hr.apply_card(scope, scope.card_draft_path(1))
    with pytest.raises(hr.ScopeError, match="frozen"):
        hr.run_round(scope, 1, client=object())
    assert len(calls["runner"]) == 1
    with pytest.raises(hr.ScopeError, match="round must be 1 or 2"):
        hr.run_round(scope, 3, client=object())
    assert freeze_path.read_bytes() == freeze_bytes
    assert json.loads((scope.round_dir(1) / "round.json").read_text(
        "utf-8"))["next_decision"] == "freeze"


def test_freeze_round_records_refusal_and_owner_skip_uses_previous_state(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    _fake_round_seams(monkeypatch, hitl_fixture, eligible=False)
    hr.run_round(scope, 1, client=object())

    freeze_path = hr.freeze_round(scope, 1, "owner-freeze")
    frozen = json.loads(freeze_path.read_text("utf-8"))
    scores = json.loads((scope.round_dir(1) / "scores.json").read_text("utf-8"))
    assert frozen["final_carry_forward"] == {
        "status": "refused",
        "arm": None,
        "dial": None,
        "refusals": scores["gates"]["refusals"],
        "candidate_selection": scores["selection"],
    }

    other = hitl_fixture["ctx"].repo / "other"
    other_fixture = dict(hitl_fixture)
    other_fixture["out"] = other
    other.mkdir(parents=True)
    for path in hitl_fixture["out"].iterdir():
        if path.name == "hitl":
            continue
        target = other / path.name
        if path.is_dir():
            import shutil
            shutil.copytree(path, target)
        else:
            target.write_bytes(path.read_bytes())
    other_ctx = pipeline.PipelineContext(
        class_name=CLASS,
        experiment="confirmation",
        repo=hitl_fixture["ctx"].repo,
        config=hitl_fixture["ctx"].config,
        cfg=hitl_fixture["ctx"].cfg,
        dataset_dir=hitl_fixture["ctx"].dataset_dir,
        decision_bar=hitl_fixture["ctx"].decision_bar,
        definition_file=hitl_fixture["ctx"].definition_file,
        out_dir=other,
        expected_counts={},
    )
    other_scope = hr.WorkingScope(other_ctx)
    hr.bootstrap_card(other_scope)
    _answer_round_gate(other, 1, elected=False)
    baseline_scores = dict(hitl_fixture["scores"])
    baseline_scores["selection"] = scores["selection"]
    baseline_scores["gates"] = scores["gates"]
    baseline_scores["carry_forward"] = None
    _write_json(other / "scores.json", baseline_scores)

    skipped = json.loads(hr.freeze_round(
        other_scope, 1, "owner-skip").read_text("utf-8"))
    assert skipped["election_round"] == 1
    assert skipped["last_completed_round"] == 0
    assert skipped["final_card"]["version"] == "v00"
    assert skipped["source_scores"]["file"] == "scores.json"
    assert skipped["final_carry_forward"]["status"] == "refused"


def test_round_two_completion_creates_terminal_round_cap_freeze(
        hitl_fixture, monkeypatch):
    _seed_round_runtime(hitl_fixture)
    _publish_card_for_round(hitl_fixture, 1)
    scope = hr.WorkingScope(hitl_fixture["ctx"])
    _fake_round_seams(monkeypatch, hitl_fixture)
    hr.run_round(scope, 1, client=object())

    _publish_card_for_round(hitl_fixture, 2)
    round_two_log = hr.run_round(scope, 2, client=object())

    freeze = json.loads((scope.root / "hitl" / "freeze.json").read_text("utf-8"))
    assert freeze["reason"] == "round-cap"
    assert freeze["election_round"] == 2
    assert freeze["last_completed_round"] == 2
    assert freeze["final_card"]["version"] == "v02"
    assert freeze["source_scores"]["file"] == "hitl/round-02/scores.json"
    assert json.loads(round_two_log.read_text("utf-8"))[
        "next_decision"] == "freeze"
    assert json.loads((scope.round_dir(1) / "round.json").read_text(
        "utf-8"))["next_decision"] == "round-2"

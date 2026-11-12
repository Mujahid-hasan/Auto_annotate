"""Ticket 11 - score, curves, arm selection and the two hard gates.

Deterministic seams only: the pre-registered arm-selection rule, the confidence
separation gate, false rejects at the dial against the owner's ceiling, the
full-curve/baseline contract, and the fail-closed hash joins from measurement
log to run metadata, manifest and local labels. No sends, no server, no model
behaviour.
"""

import csv
import hashlib
import json
from types import SimpleNamespace

import pytest

import score_measurement as sm
from scoring import fr_at_dial, rate, select_arm, separation_check

CLASS = "concrete_mixer_truck"


def item(status, verdict, confidence, crop_id=None):
    row = {"status": status, "verdict": verdict, "confidence": confidence}
    if crop_id is not None:
        row["crop_id"] = crop_id
    return row


def dial_row(touches, total, fa, n_bad, threshold=0.9, classification="PASS"):
    return {
        "threshold": threshold,
        "classification": classification,
        "touches": rate(touches, total),
        "false_accept": rate(fa, n_bad),
    }


# ------------------------------------------------ arm selection (plan §5)


def test_select_arm_picks_min_touches_among_eligible():
    dials = {
        "arm-a": dial_row(10, 100, 1, 100),
        "arm-b": dial_row(5, 100, 0, 100),
        "arm-c": dial_row(7, 100, 0, 100),
    }
    sel = select_arm(dials, {"arm-a": 900, "arm-b": 950, "arm-c": 990})
    assert sel["arm"] == "arm-b"


def test_select_arm_excludes_arm_over_the_fa_limit():
    dials = {
        "arm-a": dial_row(5, 100, 2, 100),    # cheapest, but 2% FA
        "arm-b": dial_row(20, 100, 1, 100),   # 1% FA -> eligible
    }
    sel = select_arm(dials, {"arm-a": 800, "arm-b": 900})
    assert sel["arm"] == "arm-b"
    assert sel["eligible"] == ["arm-b"]


def test_select_arm_boundary_fa_equal_to_the_limit_is_eligible():
    sel = select_arm({"arm-a": dial_row(5, 100, 1, 100)}, {"arm-a": 900})
    assert sel["arm"] == "arm-a"


def test_select_arm_ties_break_on_lower_prompt_token_cost():
    dials = {
        "arm-a": dial_row(5, 100, 0, 100),
        "arm-b": dial_row(5, 100, 0, 100),
    }
    sel = select_arm(dials, {"arm-a": 1200, "arm-b": 900})
    assert sel["arm"] == "arm-b"


def test_select_arm_final_tie_is_lexicographic_for_determinism():
    dials = {
        "arm-c": dial_row(5, 100, 0, 100),
        "arm-a": dial_row(5, 100, 0, 100),
    }
    sel = select_arm(dials, {"arm-a": 900, "arm-c": 900})
    assert sel["arm"] == "arm-a"


def test_select_arm_none_when_no_arm_meets_the_fa_limit():
    dials = {
        "arm-a": dial_row(5, 100, 2, 100),
        "arm-b": dial_row(5, 100, 3, 100),
    }
    sel = select_arm(dials, {"arm-a": 900, "arm-b": 900})
    assert sel["arm"] is None
    assert sel["eligible"] == []


def test_select_arm_ignores_missing_or_failed_dials():
    dials = {
        "arm-a": None,
        "arm-b": {"threshold": None, "classification": "FAIL"},
        "arm-c": dial_row(9, 100, 0, 100),
    }
    sel = select_arm(dials, {"arm-a": 1, "arm-b": 2, "arm-c": 3})
    assert sel["arm"] == "arm-c"


# -------------------------------------------- separation gate (plan §7)


def test_separation_ok_when_every_false_accept_sits_below_the_dial():
    items = [
        item("bad", "good", 0.3, "fa-1"),
        item("bad", "good", 0.5, "fa-2"),
        item("bad", "bad", 0.9),
        item("good", "good", 0.9),
    ]
    check = separation_check(items, 0.8)
    assert check["ok"] is True
    assert check["n_false_accepts"] == 2
    assert check["violations"] == []


def test_separation_fails_when_a_false_accept_sits_at_the_dial():
    items = [item("bad", "good", 0.8, "fa-at"), item("good", "good", 0.9)]
    check = separation_check(items, 0.8)
    assert check["ok"] is False
    assert [v["crop_id"] for v in check["violations"]] == ["fa-at"]


def test_separation_fails_when_a_false_accept_sits_above_the_dial():
    items = [item("bad", "good", 0.95, "fa-high"), item("good", "good", 0.9)]
    check = separation_check(items, 0.8)
    assert check["ok"] is False
    assert [v["crop_id"] for v in check["violations"]] == ["fa-high"]


def test_separation_ok_with_no_false_accepts():
    items = [item("bad", "bad", 0.9), item("good", "uncertain", 0.95)]
    check = separation_check(items, 0.5)
    assert check["ok"] is True
    assert check["n_false_accepts"] == 0


def test_separation_ok_on_an_empty_population():
    check = separation_check([], 0.5)
    assert check["ok"] is True
    assert check["n_false_accepts"] == 0


def test_separation_ignores_correct_rejects_and_uncertain():
    items = [
        item("bad", "bad", 0.95),
        item("bad", "uncertain", 0.95),
        item("good", "good", 0.95),
    ]
    assert separation_check(items, 0.5)["ok"] is True


def test_separation_requires_a_dial():
    with pytest.raises(ValueError):
        separation_check([], None)


# --------------------------------------- false rejects at the dial (plan §9)


def test_fr_at_dial_counts_good_crops_rejected_at_or_above_the_dial():
    items = [
        item("good", "bad", 0.9, "fr-1"),
        item("good", "bad", 0.6, "fr-2"),
        item("good", "bad", 0.4),           # below the dial: flagged, not rejected
        item("good", "good", 0.9),
        item("good", "uncertain", 0.9),     # uncertain is a deferral, never wrong
        item("bad", "bad", 0.9),
    ]
    fr = fr_at_dial(items, 0.5)
    assert fr["numerator"] == 2
    assert fr["denominator"] == 5
    assert fr["rate"] == pytest.approx(0.4)
    assert fr["wilson95"] is not None
    assert fr["crop_ids"] == ["fr-1", "fr-2"]


def test_fr_at_dial_breach_is_strictly_above_the_ceiling():
    at_ceiling = [item("good", "bad", 0.9) for _ in range(1)] \
        + [item("good", "good", 0.9) for _ in range(9)]
    assert fr_at_dial(at_ceiling, 0.5, ceiling=0.10)["breach"] is False

    above = [item("good", "bad", 0.9) for _ in range(2)] \
        + [item("good", "good", 0.9) for _ in range(8)]
    assert fr_at_dial(above, 0.5, ceiling=0.10)["breach"] is True


def test_fr_at_dial_with_no_good_crops_has_no_rate_and_no_breach():
    fr = fr_at_dial([item("bad", "bad", 0.9)], 0.5)
    assert fr["denominator"] == 0
    assert fr["rate"] is None
    assert fr["wilson95"] is None
    assert fr["breach"] is False


def test_fr_at_dial_requires_a_dial():
    with pytest.raises(ValueError):
        fr_at_dial([], None)


# --------------------------------------- hash-verified joins (labels local)


def _write_json(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def _make_rig(tmp_path, n_good=2, n_bad=4, outcomes=None):
    """Build a synthetic completed measurement run.

    `outcomes` maps (crop_id, arm) -> (verdict, confidence) to override the
    default "correct answer at 0.9" for gate and curve scenarios.
    """
    outcomes = outcomes or {}
    crops = [f"c{i:03d}" for i in range(n_good + n_bad)]
    statuses = {c: ("good" if i < n_good else "bad")
                for i, c in enumerate(crops)}
    arms = ["arm-a", "arm-b", "arm-c"]
    manifest_rows = [
        {"crop_id": c, "file": f"staged/{c}.jpg", "sha256": f"sha-{c}",
         "bytes": 100, "width": 10, "height": 10}
        for c in crops
    ]
    (tmp_path / "manifest_working.jsonl").write_text(
        "\n".join(json.dumps(r) for r in manifest_rows) + "\n",
        encoding="utf-8")
    _write_json(tmp_path / "mapping_working.json", {"entries": [
        {"crop_id": c, "image": f"dump/source/{c}.jpg", "box_index": 0,
         "status": statuses[c], "sha256": f"sha-{c}", "staged": True}
        for c in crops
    ]})
    _write_json(tmp_path / "mapping_examples.json", {"entries": [
        {"image": f"dump/source/{crops[0]}.jpg", "status": "good"}
    ]})
    prompt_sha = {arm: f"prompt-{arm}" for arm in arms}
    _write_json(tmp_path / "prompts.json", {
        "class": CLASS,
        **{
            f"arm_{arm.split('-')[-1]}": {
                "name": f"prompt-{arm}", "file": f"prompts/{arm}.txt",
                "prompt_sha256": prompt_sha[arm], "examples": [],
            }
            for arm in arms
        },
    })
    rows = []
    for crop in crops:
        for arm in arms:
            verdict, confidence = outcomes.get(
                (crop, arm),
                ("good" if statuses[crop] == "good" else "bad", 0.9))
            rows.append({
                "crop_id": crop, "arm": arm, "file": f"staged/{crop}.jpg",
                "prompt_sha256": prompt_sha[arm], "temperature": 0.1,
                "reply_json_ok": True, "fits_context": True,
                "prompt_tokens": {"arm-a": 900, "arm-b": 1000,
                                  "arm-c": 1100}[arm],
                "raw": json.dumps({
                    "verdict": verdict, "confidence": confidence,
                    "seen_class": None, "reason": None, "checklist": {},
                }),
            })
    (tmp_path / "measurement.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    manifest_sha = hashlib.sha256(
        (tmp_path / "manifest_working.jsonl").read_bytes()).hexdigest()

    def write_run():
        _write_json(tmp_path / "measurement_run.json", {
            "class": CLASS, "manifest_sha256": manifest_sha,
            "temperature": 0.1, "working_boxes": len(crops),
            "all_fit": True, "held_back_boxes_never_read": 82,
            "prompt_sha256": prompt_sha,
            "matrix": {"arms": arms, "complete": True,
                       "expected_pairs": len(crops) * len(arms),
                       "working_crops": len(crops)},
            "image_policy": {"max_side": 0, "native": True},
            "model": "test-model", "max_model_len": 8192,
        })

    write_run()
    return tmp_path, write_run


def _load(tmp_path):
    sm.configure(SimpleNamespace(out_dir=tmp_path, class_name=CLASS, cfg={}))
    return sm.load_and_validate(tmp_path, tmp_path, tmp_path / "prompts.json")


def _rewrite_run(tmp_path, write_run, mutate):
    path = tmp_path / "measurement_run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    mutate(run)
    _write_json(path, run)


def _rewrite_rows(tmp_path, mutate):
    path = tmp_path / "measurement.jsonl"
    rows = [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]
    mutate(rows)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                    encoding="utf-8")


def test_loader_joins_labels_locally_and_prices_each_arm(tmp_path):
    _make_rig(tmp_path)
    run, items, example_images, token_costs = _load(tmp_path)

    assert tuple(items) == ("arm-a", "arm-b", "arm-c")
    assert all(len(v) == 6 for v in items.values())
    assert [i["status"] for i in items["arm-a"]] == [
        "good", "good", "bad", "bad", "bad", "bad"]
    assert items["arm-a"][0]["image"].startswith("dump/source/")
    assert example_images == {"dump/source/c000.jpg"}
    assert token_costs == {"arm-a": 900.0, "arm-b": 1000.0, "arm-c": 1100.0}


def test_loader_refuses_manifest_hash_drift(tmp_path):
    _, write_run = _make_rig(tmp_path)
    _rewrite_run(tmp_path, write_run,
                 lambda run: run.update(manifest_sha256="f" * 64))
    with pytest.raises(sm.ScoreError, match="manifest"):
        _load(tmp_path)


def test_loader_refuses_an_incomplete_matrix(tmp_path):
    _, write_run = _make_rig(tmp_path)
    _rewrite_run(tmp_path, write_run,
                 lambda run: run["matrix"].update(complete=False))
    with pytest.raises(sm.ScoreError, match="matrix"):
        _load(tmp_path)


def test_loader_refuses_a_crop_set_mismatch(tmp_path):
    _make_rig(tmp_path)
    _rewrite_rows(tmp_path, lambda rows: rows.pop())
    with pytest.raises(sm.ScoreError, match="crop"):
        _load(tmp_path)


def test_loader_refuses_mapping_manifest_sha_drift(tmp_path):
    _make_rig(tmp_path)
    path = tmp_path / "mapping_working.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["sha256"] = "f" * 64
    _write_json(path, data)
    with pytest.raises(sm.ScoreError, match="sha256"):
        _load(tmp_path)


def test_loader_refuses_per_row_prompt_hash_drift(tmp_path):
    _make_rig(tmp_path)

    def mutate(rows):
        rows[0]["prompt_sha256"] = "f" * 64

    _rewrite_rows(tmp_path, mutate)
    with pytest.raises(sm.ScoreError, match="prompt"):
        _load(tmp_path)


def test_loader_refuses_per_row_temperature_drift(tmp_path):
    _make_rig(tmp_path)

    def mutate(rows):
        rows[0]["temperature"] = 0.7

    _rewrite_rows(tmp_path, mutate)
    with pytest.raises(sm.ScoreError, match="temperature"):
        _load(tmp_path)


def test_loader_refuses_an_unscorable_status(tmp_path):
    _make_rig(tmp_path)
    path = tmp_path / "mapping_working.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["status"] = "uncertain"
    _write_json(path, data)
    with pytest.raises(sm.ScoreError, match="status"):
        _load(tmp_path)


def test_loader_refuses_an_invalid_json_reply(tmp_path):
    _make_rig(tmp_path)

    def mutate(rows):
        rows[0]["reply_json_ok"] = False

    _rewrite_rows(tmp_path, mutate)
    with pytest.raises(sm.ScoreError, match="JSON"):
        _load(tmp_path)


# ------------------------------------------- reusable scorer seam


def test_score_run_writes_versioned_outputs_without_global_configuration(tmp_path):
    _make_rig(tmp_path, outcomes={("c000", "arm-a"): ("uncertain", 0.9)})
    output_dir = tmp_path / "hitl" / "round-01"
    output_dir.mkdir(parents=True)
    sm.CTX = None
    sm.BASE = None

    result = sm.score_run(
        measurement_dir=tmp_path,
        working_source_dir=tmp_path,
        prompt_manifest=tmp_path / "prompts.json",
        output_dir=output_dir,
        ticket_metadata={
            "ticket_id": "12c-round-1-rerun",
            "date": "2026-11-11",
            "class_name": CLASS,
        },
    )

    assert result.success is True
    assert (output_dir / "curve.csv").is_file()
    assert (output_dir / "scores.json").is_file()
    assert (output_dir / "carry_forward.json").is_file()
    scores = json.loads((output_dir / "scores.json").read_text(encoding="utf-8"))
    assert scores["ticket"] == "12c-round-1-rerun"
    assert scores["class"] == CLASS
    assert scores["date"] == "2026-11-11"


def test_score_run_verifies_the_supplied_prompt_manifest(tmp_path):
    _make_rig(tmp_path)
    output_dir = tmp_path / "hitl" / "round-01"
    output_dir.mkdir(parents=True)
    wrong_prompts = tmp_path / "wrong-prompts.json"
    prompt_data = json.loads((tmp_path / "prompts.json").read_text(encoding="utf-8"))
    prompt_data["arm_a"]["prompt_sha256"] = "f" * 64
    _write_json(wrong_prompts, prompt_data)
    sm.configure(SimpleNamespace(out_dir=tmp_path, class_name=CLASS, cfg={}))

    with pytest.raises(sm.ScoreError, match="prompt"):
        sm.score_run(
            measurement_dir=tmp_path,
            working_source_dir=tmp_path,
            prompt_manifest=wrong_prompts,
            output_dir=output_dir,
            ticket_metadata={"class_name": CLASS},
        )


# ------------------------------------------- end-to-end artifacts and gates


def _main(tmp_path, *extra):
    return sm.main(["--class", CLASS, "--out-dir", str(tmp_path), *extra])


def _curve_rows(tmp_path):
    with open(tmp_path / "curve.csv", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _scores(tmp_path):
    return json.loads((tmp_path / "scores.json").read_text(encoding="utf-8"))


def _carry(tmp_path):
    return json.loads((tmp_path / "carry_forward.json").read_text(encoding="utf-8"))


def test_main_writes_curve_scores_and_the_carry_forward_record(tmp_path, capsys):
    _make_rig(tmp_path)
    assert _main(tmp_path) == 0

    rows = _curve_rows(tmp_path)
    assert {r["column"] for r in rows} == {"twins-allowed", "strict"}
    assert {r["arm"] for r in rows} >= {"arm-a", "arm-b", "arm-c"}
    assert all(r["arm"] for r in rows)

    scores = _scores(tmp_path)
    dial = scores["arms"]["arm-a"]["twins-allowed"]["dial"]["decision_1pct"]
    assert dial["threshold"] == 0.9
    assert dial["classification"] == "PASS"
    assert scores["selection"]["arm"] == "arm-a"
    assert scores["gates"]["separation"]["ok"] is True
    assert scores["gates"]["false_rejects"]["breach"] is False
    assert scores["gates"]["carry_forward_written"] is True
    assert scores["c_arm_rule"]["template_default"] == "arm-b"

    carry = _carry(tmp_path)
    assert carry["arm"] == "arm-a"
    assert carry["column"] == "twins-allowed"
    assert carry["dial"]["threshold"] == 0.9
    assert carry["prompt"]["file"] == "prompts/arm-a.txt"
    assert carry["prompt"]["sha256"] == "prompt-arm-a"
    assert carry["gates"]["separation"]["ok"] is True
    assert carry["gates"]["false_rejects"]["breach"] is False
    manifest_sha = hashlib.sha256(
        (tmp_path / "manifest_working.jsonl").read_bytes()).hexdigest()
    assert carry["source_hashes"]["manifest_sha256"] == manifest_sha

    out = capsys.readouterr().out
    assert "Separation gate" in out and "PASS" in out
    assert "carry_forward.json" in out


def test_curve_covers_every_observed_confidence_and_flag_all(tmp_path):
    _make_rig(tmp_path, outcomes={
        ("c001", "arm-a"): ("good", 0.62),
        ("c002", "arm-a"): ("bad", 0.77),
    })
    assert _main(tmp_path) == 0

    rows = _curve_rows(tmp_path)
    for column in ("twins-allowed", "strict"):
        subset = [r for r in rows if r["arm"] == "arm-a" and r["column"] == column]
        assert [float(r["threshold"]) for r in subset] == [0.62, 0.77, 0.9, 1.01]
    assert len(rows) == 4 + 4 + 2 + 2 + 2 + 2 + 6  # arms x columns + baselines


def test_curve_commits_the_three_trivial_baselines_in_every_column(tmp_path):
    _make_rig(tmp_path)
    assert _main(tmp_path) == 0

    rows = _curve_rows(tmp_path)
    baseline = {(r["arm"], r["column"], r["threshold"]) for r in rows
                if r["arm"].startswith("baseline-")}
    expected = {(f"baseline-always-{verdict}", column, "0.0")
                for column in ("twins-allowed", "strict")
                for verdict in ("good", "bad", "uncertain")}
    assert baseline == expected
    scores = _scores(tmp_path)
    assert set(scores["arms"]["arm-a"]["twins-allowed"]["baselines"]) == {
        "always_good", "always_bad", "always_uncertain"}


def test_separation_violation_refuses_the_carry_forward(tmp_path, capsys):
    # 1 false accept in 100 bad crops is exactly the 1% decision line, so the
    # dial stays at 0.9 with a raw false accept sitting on it: plan 7 stops.
    _make_rig(tmp_path, n_good=10, n_bad=100, outcomes={
        ("c050", arm): ("good", 0.9) for arm in ("arm-a", "arm-b", "arm-c")})
    assert _main(tmp_path) == 1

    assert not (tmp_path / "carry_forward.json").exists()
    scores = _scores(tmp_path)
    assert scores["gates"]["separation"]["ok"] is False
    assert [v["crop_id"] for v in scores["gates"]["separation"]["violations"]] == ["c050"]
    assert scores["gates"]["carry_forward_written"] is False
    assert "FATAL" in capsys.readouterr().out


def test_false_reject_breach_refuses_the_carry_forward(tmp_path, capsys):
    # 3 of 20 good crops rejected at the dial is 15%, over the 10% ceiling.
    _make_rig(tmp_path, n_good=20, n_bad=10, outcomes={
        (crop, arm): ("bad", 0.9)
        for crop in ("c000", "c001", "c002")
        for arm in ("arm-a", "arm-b", "arm-c")})
    assert _main(tmp_path) == 1

    assert not (tmp_path / "carry_forward.json").exists()
    scores = _scores(tmp_path)
    fr = scores["gates"]["false_rejects"]
    assert fr["numerator"] == 3 and fr["denominator"] == 20
    assert fr["rate"] == pytest.approx(0.15)
    assert fr["breach"] is True
    assert scores["gates"]["carry_forward_written"] is False
    assert "FATAL" in capsys.readouterr().out


def test_no_eligible_arm_refuses_the_carry_forward(tmp_path, capsys):
    # With no bad crops there is no false-accept denominator at any threshold:
    # no arm can meet the 1% line, so selection refuses rather than guess.
    _make_rig(tmp_path, n_good=2, n_bad=0)
    assert _main(tmp_path) == 1

    assert not (tmp_path / "carry_forward.json").exists()
    scores = _scores(tmp_path)
    assert scores["selection"]["arm"] is None
    assert scores["arms"]["arm-a"]["twins-allowed"]["dial"]["decision_1pct"]["threshold"] is None
    assert scores["gates"]["carry_forward_written"] is False
    assert "FATAL" in capsys.readouterr().out


def test_c_arm_rule_records_a_five_point_template_default(tmp_path):
    # B touched on 1 of 6 crops, C on none: 16.7pp -> C is the template default.
    _make_rig(tmp_path, outcomes={("c002", "arm-b"): ("uncertain", 0.9)})
    assert _main(tmp_path) == 0

    rule = _scores(tmp_path)["c_arm_rule"]
    assert rule["template_default"] == "arm-c"
    assert rule["delta_touches_pp"] == pytest.approx(100.0 / 6.0)
    assert rule["threshold_pp"] == 5.0


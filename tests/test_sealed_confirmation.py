"""Ticket 14a — sealed diagnostic opening BUILD: deterministic seams only.

Covers the run_matrix generalization (single-arm held matrix), fail-closed
preconditions (freeze/card/gate/marker), the create-once marker and re-open
refusal, crash recovery with zero duplicate sends, identity re-derivation
byte-equality, the label firewall (send phase never reads preflight), the
verbatim §11.1 downgrade math, twins/strict columns, and the orchestrator
plug-in. No real sends, no model behaviour, no rates.
"""

import hashlib
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

import dry_run
import orchestrator as orch
import run_measurement as rm
import run_sealed_confirmation as rsc
import scoring
import stage_split
from test_dry_run import CLASS, rig  # noqa: F401
from test_discovery import _prep
from test_measurement import MeasClient

SEED = "20261110"
OWNER_Q1 = ("the owner authorizes opening the sealed 82 ONCE as a DIAGNOSTIC, "
            "not a certification — they have abundant unannotated data and "
            "will validate the next card on fresh data, so the 82 are "
            "expendable. This consciously overrides plan §7 ('no sealed "
            "opening on separation failure'). The verdict stays REFUSED; the "
            "sealed number is informational.")
OWNER_Q2 = ("Score the refused CANDIDATE arm-a @ dial 0.0 (kept as evidence "
            "in hitl/freeze.json); there is no carry_forward.json.")


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _client(raw='{"verdict": "bad", "confidence": 0.9}'):
    return MeasClient(raw=raw)


def _split(out):
    return json.loads((out / "split.json").read_text(encoding="utf-8"))


def _rows(out):
    return [json.loads(line) for line in
            (out / "sealed.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture()
def srig(rig):
    """rig + real two-sided staging + frozen card v02 + answered owner gate."""
    out = rig["out"]
    # real staging on both sides replaces the rig's placeholder working side
    (out / "split.json").unlink()
    (out / "manifest_working.jsonl").unlink()
    shutil.rmtree(out / "staged")
    stage_split.run_stage(out, rig["dataset"], CLASS, "mixer_dataset", SEED)
    _prep(rig)                      # prepare + runtime cfg + fixed-policy proof

    # frozen card v02 bundle: copies of the baseline prompts, hash-pinned
    prompts = json.loads((out / "prompts.json").read_text(encoding="utf-8"))
    vdir = out / "hitl" / "cards" / "v02"
    (vdir / "prompts").mkdir(parents=True)
    card_prompts = {"class": CLASS, "generated_by": "test"}
    for arm in dry_run.ARMS:
        key = dry_run.ARM_KEYS[arm]
        src = out / prompts[key]["file"]
        dst = vdir / "prompts" / src.name
        dst.write_bytes(src.read_bytes())
        entry = dict(prompts[key])
        entry["file"] = f"prompts/{src.name}"
        card_prompts[key] = entry
    (vdir / "prompts.json").write_text(json.dumps(card_prompts), encoding="utf-8")
    (vdir / "card.json").write_text(
        json.dumps({"class": CLASS, "version": "v02"}), encoding="utf-8")
    (vdir / "record.json").write_text(
        json.dumps({"version": "v02"}), encoding="utf-8")

    # working comparison scores (round-02 shape), hash-pinned by the freeze
    witems = ([{"status": "good", "verdict": "good", "confidence": 0.9}] * 10
              + [{"status": "bad", "verdict": "bad", "confidence": 0.9}] * 10)
    wrow = {**scoring.score(witems, 0.0), "classification": "PASS",
            "fa_limit": 0.01}
    scores = {"class": CLASS, "arms": {"arm-a": {
        "twins-allowed": {"dial": {"decision_1pct": wrow}},
        "strict": {"dial": {"decision_1pct": wrow}}}}}
    scores_path = out / "hitl" / "round-02" / "scores.json"
    scores_path.parent.mkdir(parents=True)
    scores_path.write_text(json.dumps(scores), encoding="utf-8")

    freeze = {
        "schema": 1, "class": CLASS, "reason": "round-cap",
        "election_round": 2, "last_completed_round": 2,
        "final_card": {"version": "v02", "file": "hitl/cards/v02/card.json",
                       "sha256": _sha(vdir / "card.json")},
        "final_prompts": {
            arm: {"file": "hitl/cards/v02/"
                          + card_prompts[dry_run.ARM_KEYS[arm]]["file"],
                  "sha256": card_prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"]}
            for arm in dry_run.ARMS},
        "card_chain_head": {"file": "hitl/cards/v02/record.json",
                            "sha256": _sha(vdir / "record.json")},
        "source_scores": {"file": "hitl/round-02/scores.json",
                          "sha256": _sha(scores_path)},
        "final_carry_forward": {
            "status": "refused", "arm": None, "dial": None,
            "refusals": ["separation: 1 raw false accept(s) at/above the dial 0.0"],
            "candidate_selection": {"arm": "arm-a",
                                    "eligible": list(dry_run.ARMS),
                                    "fa_limit": 0.01, "threshold": 0.0,
                                    "classification": "PASS",
                                    "token_cost": 1.0}},
    }
    (out / "hitl" / "freeze.json").write_text(json.dumps(freeze), encoding="utf-8")

    # the owner override, answered verbatim through the real gate seam
    spec = orch.GATES[rsc.SEALED_GO_GATE]
    orch.ensure_gate(out, spec, CLASS, dry=False)
    gd = orch.gate_dir_for(out, rsc.SEALED_GO_GATE)
    text = (gd / "answers.txt").read_text(encoding="utf-8")
    text = text.replace("\nAnswer:\n", f"\nAnswer: {OWNER_Q1}\n", 1)
    text = text.replace("\nAnswer:\n", f"\nAnswer: {OWNER_Q2}\n", 1)
    (gd / "answers.txt").write_text(text, encoding="utf-8")
    orch.read_gate(out, spec)
    return rig


# ------------------------------------------------- matrix generalization


def test_matrix_generalization_single_arm():
    manifest = [{"crop_id": "c0001"}, {"crop_id": "c0002"}]
    assert rm.expected_pairs(manifest, ("arm-a",)) == {
        ("c0001", "arm-a"), ("c0002", "arm-a")}
    rows = [{"crop_id": "c0001", "arm": "arm-a"}]
    report = rm.matrix_report(manifest, (), rows, ("arm-a",), "held_crops")
    assert report["held_crops"] == 2
    assert report["arms"] == ["arm-a"]
    assert report["expected_pairs"] == 2
    assert report["remaining_pairs"] == 1
    assert not report["complete"]
    default = rm.matrix_report(manifest, (), rows)
    assert default["working_crops"] == 2
    assert default["arms"] == list(dry_run.ARMS)


# ------------------------------------------------------------- preconditions


def test_preflight_read_only_zero_sends(srig, capsys):
    out = srig["out"]
    before = {p.name for p in out.iterdir()}
    assert rsc.preflight(srig["ctx"]) == 0
    captured = capsys.readouterr()
    assert "arm-a" in captured.out and "dial 0.0" in captured.out
    assert "ZERO SENDS" in captured.out
    assert {p.name for p in out.iterdir()} == before


def test_preflight_refuses_unanswered_gate(srig):
    gd = orch.gate_dir_for(srig["out"], rsc.SEALED_GO_GATE)
    meta = json.loads((gd / "gate.json").read_text(encoding="utf-8"))
    meta["status"] = "waiting"
    (gd / "gate.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="not answered"):
        rsc.preflight(srig["ctx"])


def test_preflight_refuses_answers_hash_drift(srig):
    gd = orch.gate_dir_for(srig["out"], rsc.SEALED_GO_GATE)
    (gd / "answers.txt").write_text("tampered", encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="answers.txt hash"):
        rsc.preflight(srig["ctx"])


def test_preflight_refuses_missing_freeze(srig):
    (srig["out"] / "hitl" / "freeze.json").unlink()
    with pytest.raises(rsc.SealedError, match="freeze"):
        rsc.preflight(srig["ctx"])


def test_preflight_refuses_card_hash_drift(srig):
    vdir = srig["out"] / "hitl" / "cards" / "v02"
    prompts = json.loads((vdir / "prompts.json").read_text(encoding="utf-8"))
    p = vdir / prompts["arm_a"]["file"]
    p.write_bytes(p.read_bytes() + b"drift")
    with pytest.raises(rsc.SealedError, match="hash drift"):
        rsc.preflight(srig["ctx"])


def test_preflight_refuses_when_already_opened(srig):
    (srig["out"] / rsc.MARKER_NAME).write_text("{}", encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="once"):
        rsc.preflight(srig["ctx"])


# --------------------------------------------------------------- the opening


def test_run_opens_once_arm_a_only(srig):
    out, ctx = srig["out"], srig["ctx"]
    client = _client()
    assert rsc.run(ctx, client=client) == 0
    held = _split(out)["held_back"]["boxes"]
    rows = _rows(out)
    assert len(rows) == held == len(client.requests)
    assert all(r["arm"] == "arm-a" for r in rows)
    assert all(r["n_images"] == 1 for r in rows)      # definition-only arm
    assert all(r["temperature"] == 0.1 and r["image_max_side"] == 0
               for r in rows)
    marker = json.loads((out / "box_opened.json").read_text(encoding="utf-8"))
    assert marker["owner_decision"] == {"Q1": OWNER_Q1, "Q2": OWNER_Q2}
    assert marker["arm"] == "arm-a" and marker["dial"] == 0.0
    assert marker["verdict"] == "REFUSED"
    assert marker["records"] == held
    meta = json.loads((out / "sealed_run.json").read_text(encoding="utf-8"))
    assert meta["matrix"]["complete"] and meta["records"] == held
    assert meta["held_back_boxes"] == held
    assert "working_boxes" not in meta
    scores = json.loads((out / "sealed_scores.json").read_text(encoding="utf-8"))
    assert scores["verdict"] == "REFUSED"
    assert scores["diagnostic_only"] is True
    assert scores["headline"]["provisional"] is True
    assert scores["arm"] == "arm-a" and scores["dial"] == 0.0


def test_run_resume_never_resends(srig):
    out, ctx = srig["out"], srig["ctx"]
    held = _split(out)["held_back"]["boxes"]
    failing = MeasClient(raw='{"verdict": "bad", "confidence": 0.9}',
                         fail_after=3)
    assert rsc.run(ctx, client=failing) == 1
    assert not (out / "box_opened.json").exists()
    assert len(failing.requests) == 3
    client = _client()
    assert rsc.run(ctx, client=client) == 0
    assert len(client.requests) == held - 3
    rows = _rows(out)
    assert len(rows) == held
    assert len({r["crop_id"] for r in rows}) == held


def test_reopen_refusal_is_fatal(srig, capsys):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    log_before = (out / "sealed.jsonl").read_bytes()
    rc = rsc.main(["run", "--class", CLASS, "--config", str(srig["config"]),
                   "--out-dir", str(out)])
    assert rc == 1
    captured = capsys.readouterr()
    assert "once" in captured.err and "REFUSED" in captured.err
    assert (out / "sealed.jsonl").read_bytes() == log_before


def test_marker_only_recovery_rescores_without_sending(srig):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    (out / "sealed_scores.json").unlink()
    log_before = (out / "sealed.jsonl").read_bytes()

    class NoSend:
        def create(self, *args, **kwargs):
            raise AssertionError("recovery tried to send")

    assert rsc.run(ctx, client=NoSend()) == 0
    assert (out / "sealed.jsonl").read_bytes() == log_before
    assert (out / "sealed_scores.json").is_file()


def test_marker_with_incomplete_log_is_fatal(srig):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    (out / "sealed_scores.json").unlink()
    lines = (out / "sealed.jsonl").read_text(encoding="utf-8").splitlines()
    (out / "sealed.jsonl").write_text("\n".join(lines[:-1]) + "\n",
                                      encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="incomplete"):
        rsc.run(ctx, client=_client())


def test_score_requires_marker(srig):
    with pytest.raises(rsc.SealedError, match="not been opened"):
        rsc.score(srig["ctx"])


# ---------------------------------------------------- identity + label firewall


def test_identity_rederivation_byte_equality(srig):
    out = srig["out"]
    split = _split(out)
    mapping = rsc._rederive(out, split)
    assert len(mapping) == split["held_back"]["boxes"]
    assert all(e["status"] in ("good", "bad") for e in mapping)
    path = out / "mapping_working.json"
    committed = json.loads(path.read_text(encoding="utf-8"))["entries"]
    committed[0]["status"] = ("good" if committed[0]["status"] == "bad"
                              else "bad")
    path.write_text(json.dumps({"entries": committed}), encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="byte-equal"):
        rsc._rederive(out, split)


def test_send_phase_never_reads_labels(srig):
    out, ctx = srig["out"], srig["ctx"]
    plan = rsc._build_plan(ctx)
    pf = out / "preflight.json"
    hidden = out / "preflight.hidden"
    pf.rename(hidden)
    try:
        result = rm.run_matrix(rsc._run_context(ctx, plan), ("arm-a",), (),
                               _client())
        assert result.success
    finally:
        hidden.rename(pf)


def test_hash_verified_join_refuses_tampered_crop(srig):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    p = out / _rows(out)[0]["file"]
    p.write_bytes(p.read_bytes() + b"tamper")
    with pytest.raises(rsc.SealedError, match="bytes drift"):
        rsc.score(ctx)


def test_held_example_box_overlap_is_fatal(srig):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    mapping = rsc._rederive(out, _split(out))
    ex_path = out / "mapping_examples.json"
    ex = json.loads(ex_path.read_text(encoding="utf-8"))
    ex["entries"][0]["box_id"] = mapping[0]["box_id"]
    ex_path.write_text(json.dumps(ex), encoding="utf-8")
    with pytest.raises(rsc.SealedError, match="example box"):
        rsc.score(ctx)


# ------------------------------------------------------------------ scoring


def test_downgrade_rules_verbatim_math():
    def rates(fa, flag):
        return {"false_accept": {"rate": fa}, "flag": {"rate": flag},
                "classification": "PASS"}

    rules, final = rsc.apply_downgrade_rules(rates(0.03, 0.0), rates(0.01, 0.0))
    assert rules["fa_rule"]["triggered"] is True      # >2% AND >2x working
    assert rules["flag_rule"]["triggered"] is False
    assert rules["levels_downgraded"] == 1 and final == "MARGINAL"

    rules, final = rsc.apply_downgrade_rules(rates(0.05, 0.25),
                                             rates(0.01, 0.10))
    assert rules["levels_downgraded"] == 2 and final == "FAIL"

    # boundaries: equality never triggers
    rules, final = rsc.apply_downgrade_rules(rates(0.02, 0.10), rates(0.01, 0.0))
    assert rules["levels_downgraded"] == 0 and final == "PASS"
    # >2x working but not >2%: no trigger
    rules, _ = rsc.apply_downgrade_rules(rates(0.015, 0.0), rates(0.01, 0.0))
    assert rules["fa_rule"]["triggered"] is False
    # missing denominators never trigger
    rules, final = rsc.apply_downgrade_rules(rates(None, None), rates(0.01, 0.0))
    assert rules["levels_downgraded"] == 0 and final == "PASS"


def test_forced_false_accepts_downgrade_one_level(srig):
    out, ctx = srig["out"], srig["ctx"]
    assert rsc.run(ctx, client=_client()) == 0
    mapping = {e["crop_id"]: e for e in rsc._rederive(out, _split(out))}
    rows = _rows(out)
    n_bad = 0
    for r in rows:
        if mapping[r["crop_id"]]["status"] == "bad":
            r["raw"] = json.dumps({"verdict": "good", "confidence": 0.9})
            n_bad += 1
    assert n_bad > 0
    (out / "sealed.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert rsc.score(ctx) == 0
    scores = json.loads((out / "sealed_scores.json").read_text(encoding="utf-8"))
    col = scores["columns"]["twins-allowed"]
    assert col["downgrade_rules"]["fa_rule"]["triggered"] is True
    assert col["downgrade_rules"]["levels_downgraded"] == 1
    assert col["final_classification"] == "MARGINAL"
    assert scores["verdict"] == "REFUSED"             # never promoted


def test_strict_column_drops_example_image_crops(srig):
    out, ctx, dataset = srig["out"], srig["ctx"], srig["dataset"]
    # give every example image a second eligible box so the strict column
    # has something to drop on whichever side the split assigns it
    pf = json.loads((out / "preflight.json").read_text(encoding="utf-8"))
    examples = json.loads(
        (out / "mapping_examples.json").read_text(encoding="utf-8"))["entries"]
    example_images = {e["image"] for e in examples}
    added = []
    for rec in pf["eligible"]:
        if rec["image"] in example_images:
            stem = Path(rec["image"]).stem
            crop = f"crops/bad/{CLASS}/{stem}__1.jpg"
            p = dataset / crop
            p.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (50, 40), (200, 30, 30)).save(p, quality=88)
            added.append({"box_id": f"{rec['image']}::1",
                          "image": rec["image"], "box_index": 1,
                          "status": "bad", "crop": crop})
    pf["eligible"].extend(added)
    pf["counts"]["eligible"] = len(pf["eligible"])
    (out / "preflight.json").write_text(json.dumps(pf), encoding="utf-8")
    for name in ("split.json", "manifest_working.jsonl", "manifest_held.jsonl"):
        (out / name).unlink()
    shutil.rmtree(out / "staged")
    shutil.rmtree(out / "staged_held")
    stage_split.run_stage(out, dataset, CLASS, "mixer_dataset", SEED)

    assert rsc.run(ctx, client=_client()) == 0
    scores = json.loads((out / "sealed_scores.json").read_text(encoding="utf-8"))
    mapping = rsc._rederive(out, _split(out))
    expected = sorted(e["crop_id"] for e in mapping
                      if e["image"] in example_images)
    assert scores["columns"]["strict"]["population"]["dropped_crop_ids"] == expected
    assert (scores["columns"]["strict"]["population"]["n_all"]
            == scores["columns"]["twins-allowed"]["population"]["n_all"]
            - len(expected))


# --------------------------------------------------------- orchestrator plug-in


def test_sealed_stage_wired_into_orchestrator():
    spec = orch.STAGES["sealed-open"]
    assert spec.wired and spec.manage_server
    assert spec.script == "scripts/run_sealed_confirmation.py"
    assert spec.subcommand == "run"
    assert spec.produces == ("sealed_run.json", "box_opened.json",
                             "sealed_scores.json")
    cmd = orch.build_stage_command(spec, CLASS, "confirmation")
    assert "run_sealed_confirmation.py" in " ".join(cmd)
    assert "run" in cmd
    wrapped = orch.build_wrapped_command(spec, CLASS, "confirmation", "out")
    assert "--manage-server" in wrapped


def test_dry_mode_simulates_the_sealed_open_stage(tmp_path):
    from test_orchestrator import _engine
    calls = []

    def runner(cmd, out_dir):
        calls.append(cmd)
        return 0

    engine = _engine(tmp_path, stage_runner=runner)   # dry=True by default
    state = engine._new_state()
    rc = engine._run_stage(state, orch.Step("stage", "sealed-open"))
    assert rc is None
    assert calls == []                                # --dry never sends
    assert state["steps"]["sealed-open"]["status"] == "simulated"
    assert state["steps"]["sealed-open"]["ticket"] == "14"
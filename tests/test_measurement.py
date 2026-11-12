"""Ticket 10a - measurement build: complete crop x arm matrix, no sends here.

Deterministic seams only: complete-matrix arithmetic (crop x arm completeness;
retries/failed/invalid counted, never skipped), arm-A seed hash-equality
validation (verbatim discovery records), resume/dedup logic, fail-closed
invalid JSON / window overflow / policy drift, and the read-only preflight.
No real sends, no model behaviour, no rates.
"""

import hashlib
import json

import pytest

import dry_run
import orchestrator as orch
import run_discovery as rd
import run_measurement as rm
from test_discovery import (DiscClient, DiscResponse, _answer_decision,  # noqa: F401
                            _answer_go, _prep)
from test_dry_run import CLASS, rig, _answer_server_go  # noqa: F401


class MeasClient(DiscClient):
    """DiscClient plus injectable request failure / invalid JSON on the Nth."""

    def __init__(self, raw='{"verdict": "bad"}', tokens=100, overflow=False,
                 fail_after=None, invalid_at=None):
        super().__init__(raw=raw, tokens=tokens, overflow=overflow)
        self.fail_after = fail_after
        self.invalid_at = invalid_at

    def create(self, model, messages, **kw):
        if self.fail_after is not None and len(self.requests) >= self.fail_after:
            raise RuntimeError("simulated connection reset")
        if self.invalid_at is not None and len(self.requests) + 1 == self.invalid_at:
            self.requests.append({"forced_invalid": True})
            return DiscResponse(self.tokens, "not json")
        return super().create(model, messages, **kw)


def _seeded(rig):
    """Discovery completed, owner proceeded, gate 03 answered: ready to measure."""
    out = _prep(rig)
    _answer_server_go(out)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    _answer_decision(out, "proceed")
    assert rd.record_decision(out) == 0
    return out


def _rows(out):
    return [json.loads(line) for line in
            (out / "measurement.jsonl").read_text(encoding="utf-8").splitlines()]


def _rewrite(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                    encoding="utf-8")


def _round_run_context(rig, output_dir):
    """Explicit inputs for a post-card, all-arm matrix run."""
    out = rig["out"]
    texts, prompts, prep = dry_run.load_prompt_texts(out)
    manifest, split = rd.load_working(rig["ctx"])
    return rm.MatrixRunContext(
        ctx=rig["ctx"],
        working_source_dir=out,
        output_dir=output_dir,
        manifest=manifest,
        split=split,
        manifest_sha256=hashlib.sha256(
            (out / "manifest_working.jsonl").read_bytes()).hexdigest(),
        prompt_sha256={
            arm: prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"]
            for arm in dry_run.ARMS
        },
        texts=texts,
        prompts=prompts,
        prep=prep,
        ticket="12c-hitl-round-1",
        purpose="HITL round 1 all-arm rerun",
        owner_decisions={},
    )


# ------------------------------------------------------- matrix arithmetic


def test_expected_pairs_is_the_complete_crop_x_arm_matrix():
    manifest = [{"crop_id": f"c{i:04d}"} for i in range(5)]
    pairs = rm.expected_pairs(manifest)
    assert pairs == {(f"c{i:04d}", arm) for i in range(5)
                     for arm in ("arm-a", "arm-b", "arm-c")}
    assert len(pairs) == 15


def test_matrix_report_counts_seed_send_remaining_and_completeness():
    manifest = [{"crop_id": f"c{i:04d}"} for i in range(3)]
    seed = [{"crop_id": f"c{i:04d}", "arm": "arm-a"} for i in range(3)]
    log = [dict(r) for r in seed] + [{"crop_id": "c0000", "arm": "arm-b"}]
    report = rm.matrix_report(manifest, seed, log)
    assert report["working_crops"] == 3
    assert report["expected_pairs"] == 9        # 3 crops x 3 arms
    assert report["seeded_pairs"] == 3
    assert report["to_send_pairs"] == 6         # arms B/C only
    assert report["logged_pairs"] == 4
    assert report["remaining_pairs"] == 5
    assert report["duplicate_rows"] == 0
    assert report["complete"] is False

    full = log + [{"crop_id": f"c{i:04d}", "arm": a}
                  for i in range(3) for a in ("arm-b", "arm-c")
                  if not (i == 0 and a == "arm-b")]
    assert rm.matrix_report(manifest, seed, full)["complete"] is True


def test_matrix_report_counts_retries_and_outside_pairs_never_skipped():
    manifest = [{"crop_id": "c0000"}, {"crop_id": "c0001"}]
    seed = [{"crop_id": c, "arm": "arm-a"} for c in ("c0000", "c0001")]
    log = seed + [{"crop_id": "c0000", "arm": "arm-b"},
                  {"crop_id": "c0000", "arm": "arm-b"},     # a retried pair
                  {"crop_id": "cZZZZ", "arm": "arm-c"}]     # outside the matrix
    report = rm.matrix_report(manifest, seed, log)
    assert report["duplicate_rows"] == 1
    assert report["pairs_outside_matrix"] == [("cZZZZ", "arm-c")]
    assert report["complete"] is False


# --------------------------------------------------------- seed validation


def test_build_plan_proves_hash_and_manifest_equality(rig):
    out = _seeded(rig)
    plan = rm.build_plan(rig["ctx"])
    disc = json.loads((out / "discovery_run.json").read_text(encoding="utf-8"))
    manifest_sha = hashlib.sha256(
        (out / "manifest_working.jsonl").read_bytes()).hexdigest()
    assert plan["manifest_sha256"] == disc["manifest_sha256"] == manifest_sha
    assert plan["prompt_sha256"]["arm-a"] == disc["prompt_sha256"]
    assert len(plan["seed"]) == 70                      # every working crop
    assert plan["discovery"]["discovery_decision"]["decision"] == "proceed"


def test_seed_refuses_working_manifest_drift(rig):
    out = _seeded(rig)
    mpath = out / "manifest_working.jsonl"
    rows = [json.loads(l) for l in mpath.read_text().splitlines()]
    rows[0]["bytes"] = 2          # manifest bytes drift after discovery
    _rewrite(mpath, rows)
    with pytest.raises(rm.MeasurementError, match="manifest"):
        rm.build_plan(rig["ctx"])


def test_seed_refuses_prompt_hash_drift(rig):
    out = _seeded(rig)
    rows = [json.loads(l) for l in (out / "discovery.jsonl").read_text().splitlines()]
    rows[0]["prompt_sha256"] = "f" * 64
    _rewrite(out / "discovery.jsonl", rows)
    with pytest.raises(rm.MeasurementError, match="prompt"):
        rm.build_plan(rig["ctx"])


def test_seed_refuses_policy_drift(rig):
    out = _seeded(rig)
    path = out / "discovery.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    rows[0]["image_max_side"] = 1024        # not the ticket-08 native policy
    _rewrite(path, rows)
    with pytest.raises(rm.MeasurementError, match="policy"):
        rm.build_plan(rig["ctx"])


def test_seed_refuses_invalid_or_overflow_rows(rig):
    out = _seeded(rig)
    path = out / "discovery.jsonl"
    for key, value in (("reply_json_ok", False), ("fits_context", False)):
        rows = [json.loads(l) for l in path.read_text().splitlines()]
        rows[3][key] = value
        _rewrite(path, rows)
        with pytest.raises(rm.MeasurementError):
            rm.build_plan(rig["ctx"])


def test_seed_refuses_crop_set_mismatch(rig):
    out = _seeded(rig)
    path = out / "discovery.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    rows.pop()                              # discovery incomplete vs manifest
    _rewrite(path, rows)
    with pytest.raises(rm.MeasurementError):
        rm.build_plan(rig["ctx"])


# ------------------------------------------------------------- preconditions


def test_refuses_when_gate_03_not_answered_yes(rig):
    out = _seeded(rig)
    meta_path = out / "gates" / "03-server-go" / "gate.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = "waiting"
    meta["elected"] = None
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(rm.MeasurementError, match="03-server-go"):
        rm.build_plan(rig["ctx"])

    meta["status"] = "answered"
    meta["elected"] = False                 # the owner said no
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(rm.MeasurementError, match="03-server-go"):
        rm.build_plan(rig["ctx"])


def test_refuses_when_discovery_decision_is_not_proceed(rig):
    out = _seeded(rig)
    meta_path = out / "discovery_run.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["discovery_decision"]["decision"] = "amend"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(rm.MeasurementError, match="proceed"):
        rm.build_plan(rig["ctx"])


def test_refuses_missing_discovery_run(rig):
    out = _seeded(rig)
    (out / "discovery_run.json").unlink()
    with pytest.raises(rm.MeasurementError):
        rm.build_plan(rig["ctx"])


def test_refuses_b_or_c_prompt_drift(rig):
    out = _seeded(rig)
    prompts = json.loads((out / "prompts.json").read_text(encoding="utf-8"))
    p = out / prompts["arm_b"]["file"]
    p.write_bytes(p.read_bytes() + b"drift")
    with pytest.raises(rm.MeasurementError):
        rm.build_plan(rig["ctx"])


def test_refuses_nonnative_ticket08_policy(rig):
    out = _seeded(rig)
    (out / "dry_run_summary.json").write_text(json.dumps({
        "context_window": 8192,
        "downscale_policy": {"max_side": 1024, "native": False},
    }), encoding="utf-8")
    with pytest.raises(rm.MeasurementError):
        rm.build_plan(rig["ctx"])


# ------------------------------------------------------------- the run


def test_measurement_pass_refuses_wrong_window_before_disk_preconditions(rig):
    with pytest.raises(rm.MeasurementError, match="confirmation window"):
        rm.measurement_pass(
            rig["ctx"], client=MeasClient(), server_window=4096)


def test_run_matrix_without_seed_sends_all_arms_to_versioned_outputs(rig):
    out = _prep(rig)
    round_dir = out / "hitl" / "round-01"
    client = MeasClient()

    result = rm.run_matrix(
        _round_run_context(rig, round_dir),
        send_arms=dry_run.ARMS,
        seed_rows=(),
        client=client,
    )

    assert result.success is True
    assert result.requests_this_invocation == 210
    assert result.matrix["complete"] is True
    assert result.matrix["seeded_pairs"] == 0
    assert result.matrix["expected_pairs"] == 210
    assert len(client.requests) == 210
    assert {row["arm"] for row in _rows(round_dir)} == set(dry_run.ARMS)
    assert {p.name for p in round_dir.iterdir()} == {
        "measurement.jsonl", "measurement_run.json"}
    assert not (out / "measurement.jsonl").exists()
    assert not (out / "measurement_run.json").exists()


def test_run_matrix_without_seed_resumes_only_missing_pairs(rig):
    out = _prep(rig)
    round_dir = out / "hitl" / "round-01"
    run_context = _round_run_context(rig, round_dir)

    first = MeasClient(fail_after=17)
    result = rm.run_matrix(
        run_context,
        send_arms=dry_run.ARMS,
        seed_rows=(),
        client=first,
    )
    assert result.success is False
    assert len(_rows(round_dir)) == 17
    assert not (round_dir / "measurement_run.json").exists()

    again = MeasClient()
    result = rm.run_matrix(
        run_context,
        send_arms=dry_run.ARMS,
        seed_rows=(),
        client=again,
    )
    assert result.success is True
    assert len(again.requests) == 210 - 17
    assert len(_rows(round_dir)) == 210


def test_seeds_arm_a_verbatim_and_sends_b_c_exactly_once(rig):
    out = _seeded(rig)
    disc_rows = [json.loads(l) for l in
                 (out / "discovery.jsonl").read_text().splitlines()]
    client = MeasClient()
    assert rm.measurement_pass(rig["ctx"], client=client) == 0

    rows = _rows(out)
    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    assert len(rows) == split["working"]["boxes"] * 3 == 210
    by_arm = {a: [r for r in rows if r["arm"] == a] for a in dry_run.ARMS}
    assert all(len(v) == 70 for v in by_arm.values())
    # arm A is the discovery record VERBATIM: exact dict equality, no re-send
    assert by_arm["arm-a"] == disc_rows
    assert {r["n_images"] for r in by_arm["arm-a"]} == {1}
    prompts = json.loads((out / "prompts.json").read_text(encoding="utf-8"))
    for arm in ("arm-b", "arm-c"):
        assert {r["n_images"] for r in by_arm[arm]} == {
            1 + len(prompts[dry_run.ARM_KEYS[arm]]["examples"])}
        assert all(r["prompt_sha256"]
                   == prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"]
                   for r in by_arm[arm])
        assert all(r["temperature"] == 0.1 for r in by_arm[arm])
        assert all(r["image_max_side"] == 0 for r in by_arm[arm])
        assert all(r["reply_json_ok"] and r["fits_context"] for r in by_arm[arm])
    # labels never in artifacts: opaque crop ids, arms, tokens only
    assert '"status"' not in (out / "measurement_run.json").read_text()

    meta = json.loads((out / "measurement_run.json").read_text(encoding="utf-8"))
    assert meta["ticket"] == "10b-measurement"
    assert meta["temperature"] == 0.1 and meta["max_model_len"] == 8192
    assert meta["image_policy"] == {"max_side": 0, "native": True,
                                    "fixed_by": "ticket 08 dry_run_summary.json"}
    assert meta["matrix"]["complete"] is True
    assert meta["matrix"]["expected_pairs"] == 210
    assert meta["matrix"]["seeded_pairs"] == 70
    assert meta["requests_this_invocation"] == 140
    assert meta["invalid_json_replies"] == 0
    assert meta["arm_a_seed"]["records"] == 70
    assert meta["arm_a_seed"]["verbatim"] is True
    assert meta["arm_a_seed"]["resent"] is False
    assert meta["owner_decisions"]["server_go"]["answers"]["Q1"] == "yes"
    assert meta["owner_decisions"]["discovery_go"]["gate"] == "03b-discovery-go"
    assert meta["owner_decisions"]["discovery_decision"]["decision"] == "proceed"
    assert set(meta["prompt_sha256"]) == {"arm-a", "arm-b", "arm-c"}

    # resume: a second invocation sends nothing new
    again = MeasClient()
    assert rm.measurement_pass(rig["ctx"], client=again) == 0
    assert again.requests == []


def test_resume_sends_only_missing_pairs(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    rows = _rows(out)
    # simulate an interruption: only the seed + ten arm-b rows survived
    keep = ([r for r in rows if r["arm"] == "arm-a"]
            + [r for r in rows if r["arm"] == "arm-b"][:10])
    _rewrite(out / "measurement.jsonl", keep)

    again = MeasClient()
    assert rm.measurement_pass(rig["ctx"], client=again) == 0
    assert len(again.requests) == 210 - 80          # nothing completed re-sent
    assert len(_rows(out)) == 210
    meta = json.loads((out / "measurement_run.json").read_text(encoding="utf-8"))
    assert meta["matrix"]["complete"] is True


def test_request_failure_is_fatal_and_resumable(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient(fail_after=30)) == 1
    assert not (out / "measurement_run.json").exists()
    logged = _rows(out)
    assert 70 <= len(logged) < 210          # the failing pair is not logged
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    assert len(_rows(out)) == 210


def test_invalid_json_quarantines_and_never_logs_complete(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient(invalid_at=5)) == 1
    q = [json.loads(l) for l in
         (out / "measurement_invalid.jsonl").read_text().splitlines()]
    assert len(q) == 1 and q[0]["raw"] == "not json"
    rows = _rows(out)
    assert all((r["crop_id"], r["arm"]) != (q[0]["crop_id"], q[0]["arm"])
               for r in rows)               # never logged as complete
    assert not (out / "measurement_run.json").exists()
    # resume with a valid client re-sends the pair and completes
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    assert len(_rows(out)) == 210


def test_window_overflow_is_fatal_and_logged(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient(overflow=True)) == 1
    rows = _rows(out)
    assert any(not r["fits_context"] for r in rows)   # the row is logged
    assert not (out / "measurement_run.json").exists()
    # fail-closed: an overflow row in the log refuses to resume
    with pytest.raises(rm.MeasurementError):
        rm.measurement_pass(rig["ctx"], client=MeasClient())


def test_refuses_mixed_image_policy_on_resume(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    rows = _rows(out)
    rows[0]["image_max_side"] = 1024
    _rewrite(out / "measurement.jsonl", rows)
    with pytest.raises(rm.MeasurementError):
        rm.measurement_pass(rig["ctx"], client=MeasClient())


def test_refuses_tampered_seed_row_in_log(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    rows = _rows(out)
    for r in rows:
        if r["arm"] == "arm-a":
            r["raw"] = '{"verdict": "tampered"}'       # not the discovery reply
            break
    _rewrite(out / "measurement.jsonl", rows)
    with pytest.raises(rm.MeasurementError, match="verbatim"):
        rm.measurement_pass(rig["ctx"], client=MeasClient())


def test_refuses_b_row_hash_drift_in_log(rig):
    out = _seeded(rig)
    assert rm.measurement_pass(rig["ctx"], client=MeasClient()) == 0
    rows = _rows(out)
    for r in rows:
        if r["arm"] == "arm-b":
            r["prompt_sha256"] = "f" * 64
            break
    _rewrite(out / "measurement.jsonl", rows)
    with pytest.raises(rm.MeasurementError):
        rm.measurement_pass(rig["ctx"], client=MeasClient())


# ------------------------------------------------------------- preflight


def test_preflight_is_read_only_and_reports_the_matrix(rig, capsys):
    out = _seeded(rig)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert rm.preflight(rig["ctx"]) == 0
    after = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert before == after            # zero writes, zero new files, zero sends

    text = capsys.readouterr().out
    assert "70" in text               # working crops
    assert "210 pairs" in text        # complete matrix
    assert "140 requests" in text     # arms B/C to send
    assert "zero sends" in text.lower()


def test_preflight_refuses_broken_preconditions(rig):
    out = _seeded(rig)
    (out / "discovery_run.json").unlink()
    with pytest.raises(rm.MeasurementError):
        rm.preflight(rig["ctx"])

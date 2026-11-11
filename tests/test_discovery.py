"""Ticket 09 - discovery pass (arm A), error analysis only.

Deterministic seams only: the discovery-go gate (pause/decline), send-exactly-
once + resume, fail-closed invalid JSON (quarantine, never logged complete),
fail-closed window overflow, the binding native image policy, prompt-hash drift,
and the amend-or-proceed record. No real sends, no model behaviour, no rates.
"""

import hashlib
import json
from dataclasses import replace

import pytest

import dry_run
import orchestrator as orch
import run_discovery as rd
from test_dry_run import CLASS, rig  # noqa: F401  (rig is a pytest fixture)


class DiscResponse:
    def __init__(self, tokens, raw):
        self.usage = type("U", (), {"prompt_tokens": tokens,
                                    "completion_tokens": 20,
                                    "total_tokens": tokens + 20})()
        self.choices = [type("C", (), {
            "message": type("M", (), {"content": raw})()})()]


class DiscClient:
    def __init__(self, raw='{"verdict": "bad"}', tokens=100, overflow=False):
        self.raw = raw
        self.tokens = tokens
        self.overflow = overflow
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, model, messages, **kw):
        content = messages[0]["content"]
        n_images = sum(1 for p in content if p["type"] == "image_url")
        self.requests.append({"n_images": n_images, **kw})
        return DiscResponse(9000 if self.overflow else self.tokens, self.raw)


def _prep(rig):
    out = rig["out"]
    dry_run.prepare(rig["ctx"])
    # the shared rig writes placeholder manifest hashes; discovery verifies the
    # staged bytes against the manifest, so make them real here
    mpath = out / "manifest_working.jsonl"
    rows = [json.loads(line) for line in mpath.read_text().splitlines()]
    for r in rows:
        r["sha256"] = hashlib.sha256((out / r["file"]).read_bytes()).hexdigest()
    mpath.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                     encoding="utf-8")
    # the shared rig omits the runtime block the real classes.yaml always has
    cfg = dict(rig["ctx"].config)
    cfg["runtime"] = {"model": "fake-model", "server_url": "http://fake/v1"}
    rig["ctx"] = replace(rig["ctx"], config=cfg)
    (out / "dry_run_summary.json").write_text(json.dumps({
        "context_window": 8192,
        "downscale_policy": {"max_side": 0, "native": True},
    }), encoding="utf-8")
    return out


def _answer_go(out, answer="yes"):
    spec = orch.GATES[rd.DISCOVERY_GO_GATE]
    orch.ensure_gate(out, spec, CLASS, dry=False)
    gd = out / orch.GATE_DIR / rd.DISCOVERY_GO_GATE
    text = (gd / "answers.txt").read_text(encoding="utf-8")
    text = text.replace("\nAnswer:\n", f"\nAnswer: {answer}\n", 1)
    (gd / "answers.txt").write_text(text, encoding="utf-8")
    return orch.read_gate(out, spec)


def _answer_decision(out, choice="proceed"):
    # zero false accepts -> no contact sheet required
    (out / "discovery_false_accepts.json").write_text(
        json.dumps({"n_false_accepts": 0}), encoding="utf-8")
    spec = orch.GATES[rd.DECISION_GATE]
    orch.ensure_gate(out, spec, CLASS, dry=False)
    gd = out / orch.GATE_DIR / rd.DECISION_GATE
    text = (gd / "answers.txt").read_text(encoding="utf-8")
    text = text.replace("\nAnswer:\n", f"\nAnswer: {choice}\n", 1)
    text = text.replace("\nAnswer:\n", "\nAnswer: none\n", 1)
    (gd / "answers.txt").write_text(text, encoding="utf-8")
    return orch.read_gate(out, spec)


def _rows(out):
    return [json.loads(line) for line in
            (out / "discovery.jsonl").read_text(encoding="utf-8").splitlines()]


# ------------------------------------------------------------------- the gate


def test_pauses_when_discovery_go_unanswered(rig):
    out = _prep(rig)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == orch.EXIT_GATE
    assert not (out / "discovery.jsonl").exists()
    assert not (out / "discovery_run.json").exists()


def test_refuses_declined_discovery_go(rig):
    out = _prep(rig)
    _answer_go(out, "no")
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 1
    assert not (out / "discovery.jsonl").exists()


# --------------------------------------------------------------- the send


def test_sends_every_working_crop_once_arm_a_native(rig):
    out = _prep(rig)
    _answer_go(out)
    client = DiscClient()
    assert rd.discovery_pass(rig["ctx"], client=client) == 0
    rows = _rows(out)
    split = json.loads((out / "split.json").read_text())
    assert len(rows) == split["working"]["boxes"]
    assert len({r["crop_id"] for r in rows}) == len(rows)   # exactly once
    assert all(r["arm"] == "arm-a" for r in rows)           # arm A only
    assert all(r["n_images"] == 1 for r in rows)
    assert all(r["image_max_side"] == 0 for r in rows)      # native policy
    assert all(not r["downscaled"] and not r["reencoded"] for r in rows)
    assert all(r["temperature"] == 0.1 for r in rows)
    assert all(r["reply_json_ok"] and r["fits_context"] for r in rows)
    meta = json.loads((out / "discovery_run.json").read_text())
    assert meta["records"] == len(rows)
    assert meta["owner_decision"]["answers"]["Q1"] == "yes"  # recorded verbatim
    assert meta["discovery_decision"] is None
    assert meta["invalid_json_replies"] == 0
    # resume: a second invocation sends nothing new
    again = DiscClient()
    assert rd.discovery_pass(rig["ctx"], client=again) == 0
    assert again.requests == []


def test_invalid_json_halts_quarantines_and_never_logs_complete(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient(raw="not json")) == 1
    assert not (out / "discovery_run.json").exists()
    q = [json.loads(line) for line in
         (out / "discovery_invalid.jsonl").read_text().splitlines()]
    assert len(q) == 1 and q[0]["raw"] == "not json"
    # the failed pair is NOT a completed record
    assert not (out / "discovery.jsonl").exists()
    # resume with a valid client re-sends and completes
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    assert len(_rows(out)) == json.loads((out / "split.json").read_text())["working"]["boxes"]


def test_window_overflow_is_fatal_and_logged(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient(overflow=True)) == 1
    rows = _rows(out)
    assert rows and rows[0]["fits_context"] is False
    assert not (out / "discovery_run.json").exists()


def test_refuses_window_mismatch(rig):
    _prep(rig)
    _answer_go(rig["out"])
    with pytest.raises(rd.DiscoveryError):
        rd.discovery_pass(rig["ctx"], client=DiscClient(), server_window=4096)


def test_refuses_nonnative_downscale_policy(rig):
    out = _prep(rig)
    _answer_go(out)
    (out / "dry_run_summary.json").write_text(json.dumps({
        "context_window": 8192,
        "downscale_policy": {"max_side": 1024, "native": False},
    }), encoding="utf-8")
    with pytest.raises(rd.DiscoveryError):
        rd.discovery_pass(rig["ctx"], client=DiscClient())


def test_refuses_arm_a_prompt_drift(rig):
    out = _prep(rig)
    _answer_go(out)
    prompts = json.loads((out / "prompts.json").read_text())
    p = out / prompts["arm_a"]["file"]
    p.write_bytes(p.read_bytes() + b"drift")
    with pytest.raises(rd.DiscoveryError):
        rd.discovery_pass(rig["ctx"], client=DiscClient())


def test_refuses_mixed_image_policy_on_resume(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    rows = _rows(out)
    rows[0]["image_max_side"] = 1024
    (out / "discovery.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    with pytest.raises(rd.DiscoveryError):
        rd.discovery_pass(rig["ctx"], client=DiscClient())


# ------------------------------------------------------- amend-or-proceed


def test_record_decision_proceed_is_verbatim(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    read = _answer_decision(out, "proceed")
    assert read.status == "answered" and read.choice == "proceed"
    assert rd.record_decision(out) == 0
    meta = json.loads((out / "discovery_run.json").read_text())
    assert meta["discovery_decision"]["decision"] == "proceed"
    assert meta["discovery_decision"]["answers"]["Q1"] == "proceed"


def test_record_decision_amend_is_verbatim(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    _answer_decision(out, "amend")
    assert rd.record_decision(out) == 0
    meta = json.loads((out / "discovery_run.json").read_text())
    assert meta["discovery_decision"]["decision"] == "amend"


def test_record_decision_pauses_when_gate_unanswered(rig):
    out = _prep(rig)
    _answer_go(out)
    assert rd.discovery_pass(rig["ctx"], client=DiscClient()) == 0
    (out / "discovery_false_accepts.json").write_text(
        json.dumps({"n_false_accepts": 0}), encoding="utf-8")
    orch.ensure_gate(out, orch.GATES[rd.DECISION_GATE], CLASS, dry=False)
    assert rd.record_decision(out) == orch.EXIT_GATE
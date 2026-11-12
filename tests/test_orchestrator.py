"""Ticket 03 - one-command orchestrator: disk-file gates + resumable state machine.

Deterministic seams only: answer-sheet render/parse, gate file layout and naming,
state transitions (pause, resume, retry), missing-stage messages, election skips,
frozen-setup skips, and the wrapped-command plumbing. No sends, no model calls.
"""

import json
from dataclasses import replace

import pytest

import orchestrator as orch

CLASS = "concrete_mixer_truck"
EXPERIMENT = "confirmation"


def _engine(tmp_path, **kw):
    kw.setdefault("dry", True)
    kw.setdefault("frozen_setup", False)
    return orch.Orchestrator(tmp_path, CLASS, EXPERIMENT, **kw)


def _fill_answers(gate_dir, answers):
    """Simulate the owner editing answers.txt by hand: one Answer: per slot."""
    path = gate_dir / "answers.txt"
    text = path.read_text(encoding="utf-8")
    for answer in answers:
        assert "\nAnswer:\n" in text
        text = text.replace("\nAnswer:\n", f"\nAnswer: {answer}\n", 1)
    path.write_text(text, encoding="utf-8")


def _answer_gate(engine, gate_id, answers):
    gate_dir = engine.out_dir / orch.GATE_DIR / gate_id
    assert gate_dir.is_dir(), f"gate {gate_id} was not created"
    _fill_answers(gate_dir, answers)
    return engine.run(resume=True)


# --------------------------------------------------------------- answer sheets


def test_answer_sheet_roundtrip_preserves_owner_words():
    spec = orch.GATES["01-design-screening"]
    text = orch.render_answers(spec, CLASS)
    assert "Q1." in text and "Answer:" in text
    parsed = orch.parse_answers(text)
    assert parsed == {1: "", 2: ""}

    text = text.replace("\nAnswer:\n", "\nAnswer: yes, every crop is spent\n", 1)
    text = text.replace("\nAnswer:\n", "\nAnswer: none\n", 1)
    assert orch.parse_answers(text) == {
        1: "yes, every crop is spent",
        2: "none",
    }


def test_gate_folder_uses_the_fixed_name_and_holds_the_three_artifacts(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    gate_dir = tmp_path / "gates" / "01-design-screening"
    assert gate_dir.is_dir()
    assert (gate_dir / "answers.txt").is_file()

    meta = json.loads((gate_dir / "gate.json").read_text(encoding="utf-8"))
    assert meta["gate"] == "01-design-screening"
    assert meta["ticket"] == "05"
    assert meta["status"] == "waiting"
    assert meta["answer_file"] == "answers.txt"
    assert meta["answer_file_sha256"] == meta["template_sha256"]
    assert meta["contact_sheet"] == []  # dry mode: stage 05 is simulated
    assert meta["created"] and meta["updated"]


# ------------------------------------------------------------------ pause/resume


def test_dry_run_pauses_at_gate_one_and_records_state(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "blocked-on-owner"
    assert state["gate"]["id"] == "01-design-screening"
    assert state["steps"]["preflight"]["status"] == "simulated"
    assert state["steps"]["design-screening"]["status"] == "simulated"


def test_resume_with_untouched_template_stays_waiting(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert engine.run(resume=True) == orch.EXIT_GATE

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "blocked-on-owner"
    assert state["gate"]["status"] == "waiting"
    meta = json.loads(
        (tmp_path / "gates" / "01-design-screening" / "gate.json").read_text()
    )
    assert meta["status"] == "waiting"


def test_resume_ingests_hand_written_answers_verbatim_then_pauses_at_gate_two(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    rc = _answer_gate(engine, "01-design-screening",
                      ["yes, all spent", "none"])
    assert rc == orch.EXIT_GATE

    meta = json.loads(
        (tmp_path / "gates" / "01-design-screening" / "gate.json").read_text()
    )
    assert meta["status"] == "answered"
    assert meta["answers"] == {"Q1": "yes, all spent", "Q2": "none"}
    assert meta["answered"]
    assert meta["answer_file_sha256"] != meta["template_sha256"]

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["gate"]["id"] == "02-definition"
    assert state["steps"]["01-design-screening"]["status"] == "answered"


def test_agent_answer_command_writes_the_same_sheet_format(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    rc = engine.record_answers(["owner said yes", "owner said none"])
    assert rc == 0

    meta = json.loads(
        (tmp_path / "gates" / "01-design-screening" / "gate.json").read_text()
    )
    assert meta["answer_channel"] == "agent"
    assert engine.run(resume=True) == orch.EXIT_GATE
    meta = json.loads(
        (tmp_path / "gates" / "01-design-screening" / "gate.json").read_text()
    )
    assert meta["status"] == "answered"
    assert meta["answers"] == {"Q1": "owner said yes", "Q2": "owner said none"}


# --------------------------------------------------------------- missing stages


def test_real_mode_missing_stage_fails_and_names_the_ticket(tmp_path, capsys, monkeypatch):
    # Preflight is wired as of ticket 04; exercise the still-unwired path by
    # unwiring it here so the missing-stage halt stays covered.
    monkeypatch.setitem(orch.STAGES, "preflight",
                        __import__("dataclasses").replace(
                            orch.STAGES["preflight"], wired=False))
    engine = _engine(tmp_path, dry=False)
    assert engine.run() == orch.EXIT_MISSING

    captured = capsys.readouterr()
    assert "ticket 04" in captured.out + captured.err
    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "blocked-on-missing-stage"
    assert state["step_index"] == 0


def test_dry_mode_never_calls_the_stage_runner(tmp_path, monkeypatch):
    calls = []

    def runner(cmd, out_dir):
        calls.append(cmd)
        return 0

    # measurement is a fully wired stage as of ticket 10a; it must stay
    # simulated in --dry mode.
    engine = _engine(tmp_path, stage_runner=runner)
    assert engine.run() == orch.EXIT_GATE
    assert calls == []


def test_agent_answer_refuses_to_overwrite_owner_words(tmp_path, capsys):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    gate_dir = tmp_path / "gates" / "01-design-screening"
    _fill_answers(gate_dir, ["owner wrote this by hand", "and this"])
    before = (gate_dir / "answers.txt").read_bytes()

    rc = engine.record_answers(["agent guess", "agent guess"])
    assert rc == orch.EXIT_CONFIG
    assert (gate_dir / "answers.txt").read_bytes() == before
    assert "refusing to overwrite" in capsys.readouterr().out


# ------------------------------------------------------- stage invocation plumbing


def test_stage_command_goes_through_run_safety_and_committed_script(tmp_path):
    spec = orch.STAGES["measurement"]
    cmd = orch.build_wrapped_command(spec, CLASS, EXPERIMENT, tmp_path)

    assert cmd[0] == orch.sys.executable
    assert cmd[1].endswith("run_safety.py")
    assert cmd[2:5] == ["run", "--out-dir", str(tmp_path)]
    assert "--manage-server" in cmd
    tail_at = cmd.index("--")
    assert cmd[tail_at + 1] == orch.sys.executable
    assert cmd[tail_at + 2].endswith("run_measurement.py")
    assert cmd[tail_at + 3:] == [
        "measurement", "--class", CLASS, "--experiment", EXPERIMENT,
    ]


def test_dry_run_stages_are_wired_to_the_committed_script(tmp_path):
    prepare = orch.STAGES["dry-run-prepare"]
    assert prepare.wired and prepare.ticket == "08"
    assert prepare.script == "scripts/dry_run.py"
    assert prepare.extra_args == ("--prepare-only",)
    assert prepare.produces == ("dry_run_prep.json",)
    assert not prepare.manage_server

    dry = orch.STAGES["dry-run"]
    assert dry.wired and dry.ticket == "08"
    assert dry.script == "scripts/dry_run.py"
    assert dry.manage_server
    assert dry.produces == ("dry_run_summary.json",)

    cmd = orch.build_wrapped_command(dry, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" in cmd
    tail = cmd[cmd.index("--") + 1:]
    assert tail[1].endswith("dry_run.py")
    assert tail[2:] == ["--class", CLASS, "--experiment", EXPERIMENT]

    keys = [s.key for s in orch.FLOW]
    assert keys.index("dry-run-prepare") < keys.index("03-server-go") < keys.index("dry-run")


def test_real_stage_failure_halts_then_resume_retries_the_same_step(
    tmp_path, monkeypatch, capsys
):
    calls = []

    def failing(cmd, out_dir):
        calls.append("fail")
        return 7

    engine = _engine(tmp_path, dry=False, stage_runner=failing)
    monkeypatch.setitem(orch.STAGES, "preflight",
                        replace(orch.STAGES["preflight"], wired=True))
    monkeypatch.setitem(orch.STAGES, "design-screening",
                        replace(orch.STAGES["design-screening"], wired=False))
    assert engine.run() == orch.EXIT_FAILED
    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "failed"
    assert state["steps"]["preflight"]["status"] == "failed"
    assert state["steps"]["preflight"]["exit_code"] == 7
    assert state["step_index"] == 0

    def succeeding(cmd, out_dir):
        calls.append("ok")
        (out_dir / "preflight.json").write_text("{}", encoding="utf-8")
        return 0

    engine.stage_runner = succeeding
    assert engine.run(resume=True) == orch.EXIT_MISSING  # next stage: ticket 05
    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["steps"]["preflight"]["status"] == "done"
    assert state["step_index"] == 1
    assert "ticket 05" in capsys.readouterr().out


def test_interrupt_saves_state_and_resume_retries_the_step(tmp_path, monkeypatch):
    def interrupted(cmd, out_dir):
        raise KeyboardInterrupt

    engine = _engine(tmp_path, dry=False, stage_runner=interrupted)
    monkeypatch.setitem(orch.STAGES, "preflight",
                        replace(orch.STAGES["preflight"], wired=True))
    assert engine.run() == orch.EXIT_INTERRUPTED

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "interrupted"
    assert state["steps"]["preflight"]["status"] == "interrupted"
    assert state["step_index"] == 0


def test_wrapper_exit_130_is_recorded_as_interrupted(tmp_path, monkeypatch):
    def wrapper_interrupted(cmd, out_dir):
        return 130

    engine = _engine(tmp_path, dry=False, stage_runner=wrapper_interrupted)
    monkeypatch.setitem(orch.STAGES, "preflight",
                        replace(orch.STAGES["preflight"], wired=True))
    assert engine.run() == orch.EXIT_INTERRUPTED

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "interrupted"
    assert state["steps"]["preflight"]["status"] == "interrupted"
    assert state["steps"]["preflight"]["exit_code"] == 130
    assert state["step_index"] == 0


def test_stage_artifact_check_is_fail_closed(tmp_path):
    spec = replace(orch.STAGES["preflight"], wired=True,
                   produces=("preflight.json",))
    missing = orch.missing_artifacts(spec, tmp_path)
    assert missing == ["preflight.json"]
    (tmp_path / "preflight.json").write_text("{}", encoding="utf-8")
    assert orch.missing_artifacts(spec, tmp_path) == []


# ------------------------------------------------------------- election / frozen


def test_round_election_no_skips_rounds_and_reaches_the_sealed_gate(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    assert _answer_gate(engine, "01-design-screening", ["yes", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "02-definition", ["approved", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03-server-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03b-discovery-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03c-discovery-decision", ["proceed", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "04-round-1", ["no", ""]) == orch.EXIT_GATE

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["gate"]["id"] == "06-sealed-go"
    assert state["steps"]["dry-run-prepare"]["status"] == "simulated"
    assert state["steps"]["dry-run"]["status"] == "simulated"
    assert state["steps"]["discovery"]["status"] == "simulated"
    assert state["steps"]["discovery-analysis"]["status"] == "simulated"
    assert state["steps"]["measurement"]["status"] == "simulated"  # --dry covers it
    assert state["steps"]["round-1"]["status"] == "skipped"
    assert state["steps"]["05-round-2"]["status"] == "skipped"
    assert state["steps"]["round-2"]["status"] == "skipped"
    assert not (tmp_path / "gates" / "05-round-2").exists()


def test_round_election_no_from_one_agent_answer_skips_the_rounds(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert _answer_gate(engine, "01-design-screening", ["yes", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "02-definition", ["approved", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03-server-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03b-discovery-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03c-discovery-decision", ["proceed", "none"]) == orch.EXIT_GATE

    # A declined round needs only the one word; the detail slot is padded.
    assert engine.record_answers(["no"]) == 0
    meta = json.loads(
        (tmp_path / "gates" / "04-round-1" / "gate.json").read_text()
    )
    assert meta["answer_channel"] == "agent"

    assert engine.run(resume=True) == orch.EXIT_GATE
    meta = json.loads(
        (tmp_path / "gates" / "04-round-1" / "gate.json").read_text()
    )
    assert meta["status"] == "answered"
    assert meta["elected"] is False
    assert meta["answers"]["Q1"] == "no"
    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["gate"]["id"] == "06-sealed-go"
    assert state["steps"]["round-1"]["status"] == "skipped"


def test_declined_server_go_halts_the_run_and_resume_refuses(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert _answer_gate(engine, "01-design-screening", ["yes", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "02-definition", ["approved", "none"]) == orch.EXIT_GATE

    assert _answer_gate(engine, "03-server-go", ["no"]) == orch.EXIT_FAILED
    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "declined"
    assert state["declined_gate"] == "03-server-go"
    assert "dry-run" not in state["steps"]
    assert engine.run(resume=True) == orch.EXIT_CONFIG


def test_frozen_setup_keeps_the_server_go_gate(tmp_path):
    engine = _engine(tmp_path, frozen_setup=True)
    assert engine.run() == orch.EXIT_GATE

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["gate"]["id"] == "03-server-go"
    gate_dirs = sorted(p.name for p in (tmp_path / "gates").iterdir())
    assert gate_dirs == ["03-server-go"]
    assert state["steps"]["design-screening"]["status"] == "skipped"
    assert state["steps"]["definition"]["status"] == "skipped"


# ------------------------------------------------------------------- mode safety


def test_resume_refuses_a_mode_change(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE

    other = orch.Orchestrator(tmp_path, CLASS, EXPERIMENT,
                              dry=False, frozen_setup=False)
    assert other.run(resume=True) == orch.EXIT_CONFIG


def test_status_reports_waiting_gate_without_advancing(tmp_path, capsys):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert engine.status() == 0
    out = capsys.readouterr().out
    assert "01-design-screening" in out
    assert "answers.txt" in out
    # step_index counts completed steps: the waiting gate is at index 2.
    assert json.loads(engine.state_path.read_text())["step_index"] == 2


# ----------------------------------------------------- discovery (ticket 09)


def test_discovery_stages_are_wired_to_committed_scripts(tmp_path):
    disc = orch.STAGES["discovery"]
    assert disc.wired and disc.ticket == "09"
    assert disc.script == "scripts/run_discovery.py"
    assert disc.subcommand == "discovery"
    assert disc.manage_server
    assert disc.produces == ("discovery_run.json",)

    ana = orch.STAGES["discovery-analysis"]
    assert ana.wired and ana.ticket == "09"
    assert ana.script == "scripts/discovery_analysis.py"
    assert not ana.manage_server
    assert "discovery_false_accepts.json" in ana.produces

    keys = [s.key for s in orch.FLOW]
    assert keys.index("dry-run") < keys.index("03b-discovery-go") < keys.index("discovery")
    assert (keys.index("discovery") < keys.index("discovery-analysis")
            < keys.index("03c-discovery-decision") < keys.index("measurement"))

    cmd = orch.build_wrapped_command(disc, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" in cmd
    tail = cmd[cmd.index("--") + 1:]
    assert tail[1].endswith("run_discovery.py")
    assert tail[2] == "discovery"


# --------------------------------------------------------- HITL rounds (12a)


def test_hitl_prepare_and_run_stages_have_exact_commands_and_artifacts(tmp_path):
    round_one_prepare = orch.STAGES["round-1-prepare"]
    assert round_one_prepare.wired and round_one_prepare.ticket == "12a"
    assert round_one_prepare.script == "scripts/hitl_round.py"
    assert round_one_prepare.subcommand == "prepare"
    assert round_one_prepare.extra_args == ("--round", "1")
    assert round_one_prepare.produces == (
        "hitl_round1_queue.csv",
        "hitl/round-01/card-draft.json",
        "hitl/round-01/confusions-sheet-01.jpg",
    )
    assert not round_one_prepare.manage_server

    round_one = orch.STAGES["round-1"]
    assert round_one.wired and round_one.ticket == "12a"
    assert round_one.script == "scripts/hitl_round.py"
    assert round_one.subcommand == "run"
    assert round_one.extra_args == ("--round", "1")
    assert round_one.manage_server
    assert round_one.produces == (
        "hitl/round-01/measurement.jsonl",
        "hitl/round-01/measurement_run.json",
        "hitl/round-01/scores.json",
        "hitl/round-01/curve.csv",
        "hitl/round-01/round.json",
    )

    round_two_prepare = orch.STAGES["round-2-prepare"]
    assert round_two_prepare.extra_args == ("--round", "2")
    assert round_two_prepare.produces == (
        "hitl_round2_queue.csv",
        "hitl/round-02/card-draft.json",
        "hitl/round-02/confusions-sheet-02.jpg",
    )
    round_two = orch.STAGES["round-2"]
    assert round_two.extra_args == ("--round", "2")
    assert round_two.manage_server
    assert round_two.produces[-2:] == (
        "hitl/round-02/round.json", "hitl/freeze.json")

    cmd = orch.build_wrapped_command(
        round_one_prepare, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" not in cmd
    tail = cmd[cmd.index("--") + 1:]
    assert tail[1].endswith("hitl_round.py")
    assert tail[2:] == [
        "prepare", "--class", CLASS, "--experiment", EXPERIMENT,
        "--round", "1",
    ]

    run_cmd = orch.build_wrapped_command(
        round_one, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" in run_cmd
    run_tail = run_cmd[run_cmd.index("--") + 1:]
    assert run_tail[1].endswith("hitl_round.py")
    assert run_tail[2:] == [
        "run", "--class", CLASS, "--experiment", EXPERIMENT,
        "--round", "1",
    ]


def test_hitl_flow_prepares_before_each_narrow_round_gate():
    keys = [step.key for step in orch.FLOW]
    assert keys[keys.index("score"):] == [
        "score",
        "round-1-prepare", "04-round-1", "round-1",
        "round-2-prepare", "05-round-2", "round-2",
        "06-sealed-go", "sealed-open", "report", "07-verdict",
    ]
    assert orch.GATES["04-round-1"].sheet_glob == \
        "hitl/round-01/*sheet*.jpg"
    assert orch.GATES["05-round-2"].sheet_glob == \
        "hitl/round-02/*sheet*.jpg"


def _write_answered_round_gate(out_dir, gate_id, elected):
    gate_dir = out_dir / "gates" / gate_id
    gate_dir.mkdir(parents=True)
    answers = b"owner answer bytes\n"
    (gate_dir / "answers.txt").write_bytes(answers)
    (gate_dir / "contact_sheet.jpg").write_bytes(b"sheet")
    (gate_dir / "gate.json").write_text(json.dumps({
        "schema": 1,
        "gate": gate_id,
        "ticket": orch.GATES[gate_id].ticket,
        "class": CLASS,
        "status": "answered",
        "answers": {"Q1": "no" if not elected else "yes"},
        "answer_file": "answers.txt",
        "answer_file_sha256": orch.sha256_bytes(answers),
        "contact_sheet": ["contact_sheet.jpg"],
        "elected": elected,
    }), encoding="utf-8")


def test_declined_round_election_delegates_owner_skip_freeze(tmp_path):
    calls = []

    def freezer(out_dir, class_name, experiment, round_number, reason):
        calls.append((out_dir, class_name, experiment, round_number, reason))
        path = out_dir / "hitl" / "freeze.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}", encoding="utf-8")
        return path

    engine = _engine(tmp_path, dry=False, round_freezer=freezer)
    _write_answered_round_gate(tmp_path, "04-round-1", elected=False)
    state = engine._new_state()

    assert engine._run_gate(state, orch.Step("gate", "04-round-1")) is None
    assert calls == [(tmp_path, CLASS, EXPERIMENT, 1, "owner-skip")]
    assert state["steps"]["04-round-1"]["freeze_artifact"] == \
        "hitl/freeze.json"
    assert set(state["skip"]) == {
        "round-1", "round-2-prepare", "05-round-2", "round-2",
    }


def test_dry_declined_round_never_calls_freezer_or_stage_runner(tmp_path):
    stage_calls = []
    freeze_calls = []
    engine = _engine(
        tmp_path,
        stage_runner=lambda *args: stage_calls.append(args),
        round_freezer=lambda *args: freeze_calls.append(args),
    )
    _write_answered_round_gate(tmp_path, "04-round-1", elected=False)
    state = engine._new_state()

    assert engine._run_gate(state, orch.Step("gate", "04-round-1")) is None
    assert stage_calls == []
    assert freeze_calls == []
    assert state["steps"]["04-round-1"]["freeze_artifact"] == "simulated"


# --------------------------------------------------------- measurement (10a)


def test_measurement_stage_is_wired_to_committed_script(tmp_path):
    meas = orch.STAGES["measurement"]
    assert meas.wired and meas.ticket == "10a"
    assert meas.script == "scripts/run_measurement.py"
    assert meas.subcommand == "measurement"
    assert meas.manage_server
    assert meas.produces == ("measurement_run.json",)

    keys = [s.key for s in orch.FLOW]
    assert (keys.index("03c-discovery-decision") < keys.index("measurement")
            < keys.index("score"))

    cmd = orch.build_wrapped_command(meas, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" in cmd
    tail = cmd[cmd.index("--") + 1:]
    assert tail[1].endswith("run_measurement.py")
    assert tail[2:] == ["measurement", "--class", CLASS,
                        "--experiment", EXPERIMENT]


def test_report_stage_is_wired_to_committed_script(tmp_path):
    rep = orch.STAGES["report"]
    assert rep.wired and rep.ticket == "15"
    assert rep.script == "scripts/build_report.py"
    assert rep.produces == ("REPORT.md",)
    assert not rep.manage_server

    keys = [s.key for s in orch.FLOW]
    assert keys.index("sealed-open") < keys.index("report") < keys.index("07-verdict")

    cmd = orch.build_wrapped_command(rep, CLASS, EXPERIMENT, tmp_path)
    assert "--manage-server" not in cmd
    tail = cmd[cmd.index("--") + 1:]
    assert tail[1].endswith("build_report.py")
    assert tail[2:] == ["--class", CLASS, "--experiment", EXPERIMENT]


def test_dry_mode_simulates_the_report_stage(tmp_path):
    calls = []

    def runner(cmd, out_dir):
        calls.append(cmd)
        return 0

    engine = _engine(tmp_path, stage_runner=runner)  # dry=True by default
    state = engine._new_state()
    rc = engine._run_stage(state, orch.Step("stage", "report"))
    assert rc is None
    assert calls == []  # --dry never invokes the report script
    assert state["steps"]["report"]["status"] == "simulated"
    assert state["steps"]["report"]["ticket"] == "15"


def test_declined_discovery_go_halts_the_run(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert _answer_gate(engine, "01-design-screening", ["yes", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "02-definition", ["approved", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03-server-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03b-discovery-go", ["no"]) == orch.EXIT_FAILED

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "declined"
    assert state["declined_gate"] == "03b-discovery-go"
    assert "discovery" not in state["steps"]
    assert engine.run(resume=True) == orch.EXIT_CONFIG


def test_discovery_amend_halts_before_measurement(tmp_path):
    engine = _engine(tmp_path)
    assert engine.run() == orch.EXIT_GATE
    assert _answer_gate(engine, "01-design-screening", ["yes", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "02-definition", ["approved", "none"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03-server-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03b-discovery-go", ["yes"]) == orch.EXIT_GATE
    assert _answer_gate(engine, "03c-discovery-decision", ["amend", "none"]) == orch.EXIT_FAILED

    state = json.loads(engine.state_path.read_text(encoding="utf-8"))
    assert state["status"] == "amend-required"
    assert state["amend_gate"] == "03c-discovery-decision"
    assert state["steps"]["discovery"]["status"] == "simulated"
    assert state["steps"]["discovery-analysis"]["status"] == "simulated"
    assert "measurement" not in state["steps"]
    assert engine.run(resume=True) == orch.EXIT_CONFIG

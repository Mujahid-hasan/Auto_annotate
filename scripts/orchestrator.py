#!/usr/bin/env python3
"""One-command orchestrator (confirmation ticket 03, conductor first).

Point at a class + dataset folder; the orchestrator walks the confirmation plan
as a resumable state machine. It owns no stage logic: every mechanical step is
invoked through the committed scripts, under the ticket-02 safety wrapper:

    python scripts/run_safety.py run --out-dir <out> [--manage-server] -- <stage>

Human gates pause to disk, never to a chat session:

    reports/confirmation/<class>/gates/<NN>-<name>/
        answers.txt        pre-created slots; the owner fills them in plain words
        contact_sheet.jpg  (or _01, _02, ...) wherever pictures are needed
        gate.json          state, timestamps, answer-file hash

`--resume` reads only those files. `answer` records chat answers into the same
sheet format, so supervised and agent-free runs produce identical artifacts.

Stages that have not landed yet fail closed and name the ticket that provides
them. `--dry` simulates stages (never sends, never invokes a stage) and exercises
the pause/resume cycle end to end. `--frozen-setup` omits the design/definition
gates and round elections for a transfer run whose definition, examples and dial
are already approved; the server go-ahead gate still applies.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pipeline
import run_safety as safety

REPO = Path(__file__).resolve().parent.parent
SCHEMA = 1
GATE_DIR = "gates"
STATE_REL = Path("orchestrator") / "state.json"
EVENTS_REL = Path("orchestrator") / "events.jsonl"

EXIT_OK = 0
EXIT_FAILED = 1       # a stage ran and failed, or produced no artifact
EXIT_MISSING = 2      # a stage is not wired yet / configuration refuses
EXIT_GATE = 3         # paused, waiting for the owner's file
EXIT_CONFIG = 4       # state/mode mismatch, bad invocation
EXIT_INTERRUPTED = 130  # Ctrl-C: state saved, resume retries the step
INTERRUPT_CODES = set(safety.INTERRUPT_CODES) | {EXIT_INTERRUPTED}

Q_RE = re.compile(r"^Q(\d+)\.\s*(.*)$")
ANSWER_RE = re.compile(r"^\s*answer:\s*(.*)$", re.IGNORECASE)
ELECTION_RE = re.compile(r"^(yes|no)\b", re.IGNORECASE)
CHOICE_RE = re.compile(r"^(proceed|amend)\b", re.IGNORECASE)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------- catalogue
#
# Every stage names the committed script it will call and the ticket that wires
# it. `wired=False` is the conductor-first state: ticket 04-15 flip their own
# entry after proving the step, and nothing else in this file needs to move.


@dataclass(frozen=True)
class StageSpec:
    key: str
    ticket: str
    script: str | None
    subcommand: str | None = None
    extra_args: tuple[str, ...] = ()
    manage_server: bool = False
    wired: bool = False
    produces: tuple[str, ...] = ()


@dataclass(frozen=True)
class GateSpec:
    id: str
    ticket: str
    questions: tuple[str, ...]
    election: bool = False
    choice: bool = False           # Q1 must start with proceed or amend
    requires_sheet: bool = False
    sheet_glob: str = ""
    allow_empty_sheet: bool = False  # zero false accepts: no sheet is legitimate


@dataclass(frozen=True)
class Step:
    kind: str   # "stage" | "gate"
    key: str


STAGES = {
    "preflight": StageSpec(
        "preflight", "04", "scripts/preflight.py", produces=("preflight.json",),
        wired=True),
    "design-screening": StageSpec(
        "design-screening", "05", "scripts/design_set.py",
        extra_args=("--screen",),
        produces=("design_screen.json",), wired=True),
    "definition": StageSpec("definition", "06", None),
    "staging-split": StageSpec(
        "staging-split", "07", "scripts/stage_split.py",
        produces=("split.json", "manifest_working.jsonl", "manifest_held.jsonl"),
        wired=True),
    "dry-run-prepare": StageSpec(
        "dry-run-prepare", "08", "scripts/dry_run.py",
        extra_args=("--prepare-only",), produces=("dry_run_prep.json",),
        wired=True),
    "dry-run": StageSpec(
        "dry-run", "08", "scripts/dry_run.py", manage_server=True,
        produces=("dry_run_summary.json",), wired=True),
    "discovery": StageSpec(
        "discovery", "09", "scripts/run_discovery.py", subcommand="discovery",
        manage_server=True, produces=("discovery_run.json",), wired=True),
    "discovery-analysis": StageSpec(
        "discovery-analysis", "09", "scripts/discovery_analysis.py",
        produces=("discovery_false_accepts.json",
                  "discovery_false_accepts_by_category.csv"),
        wired=True),
    "measurement": StageSpec(
        "measurement", "10a", "scripts/run_measurement.py",
        subcommand="measurement", manage_server=True,
        produces=("measurement_run.json",), wired=True),
    "score": StageSpec(
        "score", "11", "scripts/score_measurement.py",
        produces=("scores.json", "curve.csv", "carry_forward.json"), wired=True),
    "round-1-prepare": StageSpec(
        "round-1-prepare", "12a", "scripts/hitl_round.py",
        subcommand="prepare", extra_args=("--round", "1"),
        produces=(
            "hitl_round1_queue.csv",
            "hitl/round-01/card-draft.json",
            "hitl/round-01/confusions-sheet-01.jpg",
        ), wired=True),
    "round-1": StageSpec(
        "round-1", "12a", "scripts/hitl_round.py", subcommand="run",
        extra_args=("--round", "1"), manage_server=True,
        produces=(
            "hitl/round-01/measurement.jsonl",
            "hitl/round-01/measurement_run.json",
            "hitl/round-01/scores.json",
            "hitl/round-01/curve.csv",
            "hitl/round-01/round.json",
        ), wired=True),
    "round-2-prepare": StageSpec(
        "round-2-prepare", "12a", "scripts/hitl_round.py",
        subcommand="prepare", extra_args=("--round", "2"),
        produces=(
            "hitl_round2_queue.csv",
            "hitl/round-02/card-draft.json",
            "hitl/round-02/confusions-sheet-02.jpg",
        ), wired=True),
    "round-2": StageSpec(
        "round-2", "12a", "scripts/hitl_round.py", subcommand="run",
        extra_args=("--round", "2"), manage_server=True,
        produces=(
            "hitl/round-02/measurement.jsonl",
            "hitl/round-02/measurement_run.json",
            "hitl/round-02/scores.json",
            "hitl/round-02/curve.csv",
            "hitl/round-02/round.json",
            "hitl/freeze.json",
        ), wired=True),
    "sealed-open": StageSpec(
        "sealed-open", "14", "scripts/run_sealed_confirmation.py",
        subcommand="run", manage_server=True,
        produces=("sealed_run.json", "box_opened.json", "sealed_scores.json"),
        wired=True),
    "report": StageSpec("report", "15", "scripts/build_report.py",
                        produces=("REPORT.md",), wired=True),
}

GATES = {
    "01-design-screening": GateSpec(
        "01-design-screening", "05",
        ("Confirm the screening pool is complete: every screened crop is recorded "
         "as spent, and each bad crop carries its 'because X' reason.",
         "List any crop to add or drop before the definition is drafted "
         "(or write 'none')."),
        requires_sheet=True, sheet_glob="**/*sheet*.jpg"),
    "02-definition": GateSpec(
        "02-definition", "06",
        ("Approve the mixer definition exactly as drafted (must-have / accept / "
         "reject / confusable)? Write 'approved' or describe the change.",
         "Confirm the reject list covers the confusions seen in the screened set "
         "(or write 'none').")),
    "03-server-go": GateSpec(
        "03-server-go", "08",
        ("Authorise starting the inference server (GPUs 1,2 only, port 9013, "
         "MAXLEN=8192) and sending the dry-run sample plus the B/C example "
         "sets through arms A/B/C? Answer yes or no.",),
        election=True),
    "03b-discovery-go": GateSpec(
        "03b-discovery-go", "09",
        ("Authorise the discovery pass with these settings: arm A only (the "
         "locked definition-only prompt), temperature 0.1, native image bytes "
         "(max_side=0), every working crop exactly once, the 8192-token window "
         "fail-closed, GPUs 1,2 only? Answer yes or no. Any change to these "
         "settings requires your explicit word.",),
        election=True),
    "03c-discovery-decision": GateSpec(
        "03c-discovery-decision", "09",
        ("Record the discovery decision: 'proceed' (the arm-A discovery "
         "records seed the measurement verbatim) or 'amend' (ticket 06 "
         "re-opens: the definition is re-approved, re-hashed, and discovery "
         "re-runs). The contact sheets show every false accept; clusters are "
         "the model's seen_class self-report, never ground truth. Discovery "
         "reports no rate.",
         "Any instruction for the measurement stage (or write 'none')."),
        choice=True, requires_sheet=True,
        sheet_glob="inspect/discovery-fa/*sheet*.jpg", allow_empty_sheet=True),
    "04-round-1": GateSpec(
        "04-round-1", "12",
        ("Run HITL round 1? Answer yes or no.",
         "If yes: list the working-set confusions to fix and the wording you want "
         "in the card (plain language; recorded verbatim)."),
        election=True, requires_sheet=True,
        sheet_glob="hitl/round-01/*sheet*.jpg"),
    "05-round-2": GateSpec(
        "05-round-2", "13",
        ("Run the final HITL round 2? Answer yes or no.",
         "If yes: the confusions to fix in this last round."),
        election=True, requires_sheet=True,
        sheet_glob="hitl/round-02/*sheet*.jpg"),
    "06-sealed-go": GateSpec(
        "06-sealed-go", "14",
        ("Authorise opening the sealed box once with the pre-registered winning "
         "arm and fixed dial? Write your decision in plain words.",
         "Confirm the dial and arm recorded by the score stage are the ones you "
         "intend (or name the correction).")),
    "07-verdict": GateSpec(
        "07-verdict", "15",
        ("Record your read of the verdict (plain language, recorded verbatim).",
         "Confirm the report is ready for your review addendum "
         "(or list what is missing).")),
}

FLOW = (
    Step("stage", "preflight"),
    Step("stage", "design-screening"),
    Step("gate", "01-design-screening"),
    Step("stage", "definition"),
    Step("gate", "02-definition"),
    Step("stage", "staging-split"),
    Step("stage", "dry-run-prepare"),
    Step("gate", "03-server-go"),
    Step("stage", "dry-run"),
    Step("gate", "03b-discovery-go"),
    Step("stage", "discovery"),
    Step("stage", "discovery-analysis"),
    Step("gate", "03c-discovery-decision"),
    Step("stage", "measurement"),
    Step("stage", "score"),
    Step("stage", "round-1-prepare"),
    Step("gate", "04-round-1"),
    Step("stage", "round-1"),
    Step("stage", "round-2-prepare"),
    Step("gate", "05-round-2"),
    Step("stage", "round-2"),
    Step("gate", "06-sealed-go"),
    Step("stage", "sealed-open"),
    Step("stage", "report"),
    Step("gate", "07-verdict"),
)

FROZEN_SKIP_STAGES = {
    "design-screening", "definition", "round-1-prepare", "round-1",
    "round-2-prepare", "round-2",
}
FROZEN_SKIP_GATES = {"01-design-screening", "02-definition",
                     "04-round-1", "05-round-2"}

ROUND_SKIPS = {
    "04-round-1": {"round-1", "round-2-prepare", "05-round-2", "round-2"},
    "05-round-2": {"round-2"},
}

ROUND_GATE_NUMBERS = {
    "04-round-1": 1,
    "05-round-2": 2,
}

# A declined go-ahead ends the run; there is no server-free path past it.
HALT_ON_DECLINE = {"03-server-go", "03b-discovery-go"}


# --------------------------------------------------------------- answer sheets


def render_answers(spec: GateSpec, class_name: str, answers=None,
                   resume_command: str | None = None) -> str:
    """The one answer-sheet format: hand-edited and agent-recorded are identical."""
    hint = (resume_command
            or f"python scripts/orchestrator.py resume --class {class_name}")
    lines = [
        f"# Gate {spec.id} - {class_name}",
        f"# Ticket {spec.ticket}. Fill in every response slot below, in plain words.",
        "# The text is recorded verbatim. Save the file, then run:",
        f"#   {hint}",
        "# Do not edit the Q lines. Nothing here is written inside a dataset folder.",
        "",
    ]
    for n, question in enumerate(spec.questions, 1):
        value = answers[n - 1] if answers and n <= len(answers) else ""
        lines.append(f"Q{n}. {question}")
        lines.append(f"Answer: {value}".rstrip())
        lines.append("")
    return "\n".join(lines)


def parse_answers(text: str) -> dict[int, str]:
    """Read the owner's words back; no interpretation beyond joining wrapped lines."""
    answers: dict[int, str] = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        match = Q_RE.match(lines[i])
        if not match:
            i += 1
            continue
        number = int(match.group(1))
        i += 1
        parts: list[str] = []
        seen_answer = False
        while i < len(lines):
            line = lines[i]
            if Q_RE.match(line) or line.startswith("#"):
                break
            answer_match = ANSWER_RE.match(line)
            if answer_match:
                seen_answer = True
                if answer_match.group(1).strip():
                    parts.append(answer_match.group(1).strip())
            elif seen_answer:
                if not line.strip():
                    break
                parts.append(line.strip())
            i += 1
        answers[number] = " ".join(parts).strip()
    return answers


def parse_election(text: str):
    match = ELECTION_RE.match(text.strip())
    if not match:
        return None
    return match.group(1).lower() == "yes"


def parse_choice(text: str):
    match = CHOICE_RE.match(text.strip())
    if not match:
        return None
    return match.group(1).lower()


# ------------------------------------------------------------ stage invocation


def build_stage_command(spec: StageSpec, class_name: str,
                        experiment: str) -> list[str]:
    """The committed script, exactly as its own CLI expects it."""
    if spec.script is None:
        raise ValueError(f"stage {spec.key} has no committed script")
    cmd = [sys.executable, str(REPO / spec.script)]
    if spec.subcommand:
        cmd.append(spec.subcommand)
    cmd += ["--class", class_name, "--experiment", experiment]
    cmd += list(spec.extra_args)
    return cmd


def build_wrapped_command(spec: StageSpec, class_name: str, experiment: str,
                          out_dir) -> list[str]:
    """All stage work goes through ticket 02's lock + GPU-release wrapper."""
    cmd = [sys.executable, str(REPO / "scripts" / "run_safety.py"), "run",
           "--out-dir", str(out_dir)]
    if spec.manage_server:
        cmd.append("--manage-server")
    cmd += ["--"] + build_stage_command(spec, class_name, experiment)
    return cmd


def missing_artifacts(spec: StageSpec, out_dir) -> list[str]:
    return [p for p in spec.produces if not (Path(out_dir) / p).exists()]


def run_stage(cmd, out_dir) -> int:
    print("Stage command: " + subprocess.list2cmdline(cmd))
    proc = subprocess.Popen(cmd, cwd=str(REPO))
    try:
        return proc.wait()
    except KeyboardInterrupt:
        # The wrapper shares this console, so it received Ctrl-C too and is in
        # its finally path (stop the server, prove the GPU release). Give it
        # time to finish before this process records state and exits.
        try:
            return proc.wait(timeout=180)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise


def freeze_declined_round(out_dir, class_name: str, experiment: str,
                          round_number: int, reason: str) -> Path:
    """Delegate owner-skip freeze derivation to the HITL artifact authority."""
    import hitl_round

    args = argparse.Namespace(
        class_name=class_name,
        experiment=experiment,
        config=pipeline.DEFAULT_CONFIG,
        out_dir=Path(out_dir),
    )
    scope = hitl_round.WorkingScope(pipeline.context_from_args(args))
    return hitl_round.freeze_round(scope, round_number, reason)


# ---------------------------------------------------------------------- gates


class GateError(RuntimeError):
    """A gate cannot be created safely; fail closed, never auto-approve."""


@dataclass
class GateRead:
    status: str                  # waiting | invalid | answered
    answers: dict[str, str]
    sha: str
    detail: str = ""
    elected: bool | None = None
    choice: str | None = None    # proceed | amend (choice gates)


def gate_dir_for(out_dir, gate_id: str) -> Path:
    return Path(out_dir) / GATE_DIR / gate_id


def _zero_false_accepts(out_dir) -> bool:
    """True only when the discovery analysis ran and found zero false accepts.

    Fail-closed: a missing or unreadable details file is NOT zero — the gate
    then still demands a contact sheet.
    """
    details = Path(out_dir) / "discovery_false_accepts.json"
    try:
        return json.loads(details.read_text(encoding="utf-8")).get(
            "n_false_accepts") == 0
    except (OSError, ValueError):
        return False


def _write_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def ensure_gate(out_dir, spec: GateSpec, class_name: str, dry: bool,
                resume_command: str | None = None) -> dict:
    """Create the folder once; never overwrite an owner's work."""
    gate_dir = gate_dir_for(out_dir, spec.id)
    gate_dir.mkdir(parents=True, exist_ok=True)
    meta_path = gate_dir / "gate.json"
    answers_path = gate_dir / "answers.txt"

    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        meta = {
            "schema": SCHEMA,
            "gate": spec.id,
            "ticket": spec.ticket,
            "class": class_name,
            "status": "waiting",
            "created": now(),
            "updated": now(),
            "questions": list(spec.questions),
            "answer_file": "answers.txt",
            "answers": {},
            "template_sha256": None,
            "answer_file_sha256": None,
            "answer_channel": "disk",
            "contact_sheet": [],
            "answered": None,
        }

    if not answers_path.exists():
        text = render_answers(spec, class_name, resume_command=resume_command)
        raw = text.encode("utf-8")
        answers_path.write_bytes(raw)
        meta["template_sha256"] = sha256_bytes(raw)
        meta["answer_file_sha256"] = meta["template_sha256"]

    if spec.requires_sheet and not meta.get("contact_sheet"):
        sources = sorted(Path(out_dir).glob(spec.sheet_glob)) if spec.sheet_glob else []
        if sources:
            copied = []
            for n, source in enumerate(sources, 1):
                name = ("contact_sheet.jpg" if len(sources) == 1
                        else f"contact_sheet_{n:02d}.jpg")
                shutil.copyfile(source, gate_dir / name)
                copied.append(name)
            meta["contact_sheet"] = copied
        elif not dry:
            if spec.allow_empty_sheet and _zero_false_accepts(out_dir):
                meta["sheet_note"] = ("zero false accepts in discovery: no "
                                      "contact sheet to attach")
            else:
                raise GateError(
                    f"gate {spec.id} needs a contact sheet, but none matched "
                    f"{spec.sheet_glob!r} under {Path(out_dir)}. Run the stage that "
                    f"ticket {spec.ticket} provides first; nothing was auto-approved.")
        else:
            meta["dry_note"] = ("contact sheet not produced: stages are simulated "
                                "in --dry mode")

    meta["updated"] = now()
    _write_json(meta_path, meta)
    return meta


def read_gate(out_dir, spec: GateSpec) -> GateRead:
    gate_dir = gate_dir_for(out_dir, spec.id)
    meta_path = gate_dir / "gate.json"
    answers_path = gate_dir / "answers.txt"
    if not meta_path.exists() or not answers_path.exists():
        return GateRead("waiting", {}, "", "gate files are incomplete")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("status") == "answered":
        return GateRead("answered", meta.get("answers", {}),
                        meta.get("answer_file_sha256") or "",
                        "already ingested", meta.get("elected"),
                        meta.get("choice"))

    raw = answers_path.read_bytes()
    digest = sha256_bytes(raw)
    answers = parse_answers(raw.decode("utf-8"))

    if digest == meta.get("template_sha256"):
        return GateRead(
            "waiting", {}, digest,
            "answers.txt is unchanged - fill every Answer: line, save, then resume")

    missing = [n for n in range(1, len(spec.questions) + 1) if not answers.get(n)]
    elected = None
    choice = None
    if spec.election:
        elected = parse_election(answers.get(1, ""))
        if elected is None:
            return GateRead("invalid", {}, digest,
                            "Q1 must start with yes or no")
        if not elected:
            missing = []  # the round is declined; its detailed answers are moot
    if spec.choice:
        choice = parse_choice(answers.get(1, ""))
        if choice is None:
            return GateRead("invalid", {}, digest,
                            "Q1 must start with proceed or amend")

    if missing:
        slots = ", ".join(f"Q{n}" for n in missing)
        return GateRead("invalid", {}, digest, f"unanswered slot(s): {slots}")

    stored = {f"Q{n}": answers.get(n, "")
              for n in range(1, len(spec.questions) + 1)}
    meta["status"] = "answered"
    meta["answered"] = now()
    meta["updated"] = meta["answered"]
    meta["answers"] = stored
    meta["answer_file_sha256"] = digest
    if spec.election:
        meta["elected"] = elected
    if spec.choice:
        meta["choice"] = choice
    _write_json(meta_path, meta)
    return GateRead("answered", stored, digest, "ingested", elected, choice)


# -------------------------------------------------------------------- engine


class Orchestrator:
    def __init__(self, out_dir, class_name: str, experiment: str = "confirmation",
                 dry: bool = False, frozen_setup: bool = False,
                 dataset: str | None = None, stage_runner=None,
                 round_freezer=None, printer=print):
        self.out_dir = Path(out_dir)
        self.class_name = class_name
        self.experiment = experiment
        self.dry = dry
        self.frozen_setup = frozen_setup
        self.dataset = dataset
        self.stage_runner = stage_runner or run_stage
        self.round_freezer = round_freezer or freeze_declined_round
        self.print = printer
        self.state_path = self.out_dir / STATE_REL
        self.events_path = self.out_dir / EVENTS_REL

    # -- state -------------------------------------------------------------
    def _new_state(self) -> dict:
        stamp = now()
        return {
            "schema": SCHEMA,
            "class": self.class_name,
            "experiment": self.experiment,
            "dataset": self.dataset,
            "dry": self.dry,
            "frozen_setup": self.frozen_setup,
            "status": "running",
            "step_index": 0,
            "created": stamp,
            "updated": stamp,
            "gate": None,
            "skip": [],
            "steps": {},
        }

    def load_state(self) -> dict | None:
        if not self.state_path.exists():
            return None
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def save_state(self, state: dict) -> None:
        state["updated"] = now()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(self.state_path, state)

    def event(self, kind: str, **fields) -> None:
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": now(), "event": kind, **fields}
        with open(self.events_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")

    def _mark(self, state, step: Step, status: str, **fields) -> None:
        entry = state["steps"].setdefault(
            step.key, {"kind": step.kind, "status": "pending"})
        entry["status"] = status
        entry["updated"] = now()
        entry.update(fields)

    def _check_mode(self, state: dict) -> list[str]:
        problems = []
        if state.get("class") != self.class_name:
            problems.append(f"class {state.get('class')!r} != {self.class_name!r}")
        if state.get("experiment") != self.experiment:
            problems.append(
                f"experiment {state.get('experiment')!r} != {self.experiment!r}")
        if bool(state.get("dry")) != self.dry:
            problems.append(f"dry mode {state.get('dry')} != {self.dry}")
        if bool(state.get("frozen_setup")) != self.frozen_setup:
            problems.append(
                f"frozen_setup {state.get('frozen_setup')} != {self.frozen_setup}")
        if state.get("dataset") and self.dataset \
                and Path(state["dataset"]) != Path(self.dataset):
            problems.append(f"dataset {state['dataset']!r} != {self.dataset!r}")
        return problems

    # -- run loop ----------------------------------------------------------
    def run(self, resume: bool = False) -> int:
        state = self.load_state()
        if state is None:
            if resume:
                self.print(f"FATAL: no orchestrator state at {self.state_path}; "
                           "start with `run`.")
                return EXIT_CONFIG
            state = self._new_state()
            self.event("run-created", class_name=self.class_name,
                       dry=self.dry, frozen_setup=self.frozen_setup)
            self.save_state(state)
            self.print(f"Orchestrator start: class={self.class_name} "
                       f"dry={self.dry} frozen_setup={self.frozen_setup}")
            if self.dataset:
                self.print(f"Dataset: {self.dataset}")

        problems = self._check_mode(state)
        if problems:
            self.print("FATAL: this state was created with different settings: "
                       + "; ".join(problems) + ". Refusing to change mode mid-run.")
            return EXIT_CONFIG

        if state.get("status") == "complete":
            self.print("Run already complete; nothing to do.")
            return EXIT_OK

        if state.get("status") == "declined":
            self.print("FATAL: the owner declined gate "
                       f"{state.get('declined_gate')}; this run cannot continue. "
                       "To re-ask, remove that gate folder and the orchestrator "
                       "state, then run again.")
            return EXIT_CONFIG

        if state.get("status") == "amend-required":
            self.print("FATAL: the owner chose 'amend' at gate "
                       f"{state.get('amend_gate')}. Ticket 06 re-opens: the "
                       "definition must be re-approved and re-hashed, then "
                       "discovery re-runs. This run cannot continue as-is.")
            return EXIT_CONFIG

        flow = list(FLOW)
        index = int(state.get("step_index", 0))
        if index > len(flow):
            self.print(f"FATAL: step_index {index} is past the plan.")
            return EXIT_CONFIG

        while index < len(flow):
            step = flow[index]
            if step.key in set(state.get("skip", [])):
                self._mark(state, step, "skipped", reason="owner election")
                self.event("step-skipped", key=step.key)
                index += 1
                state["step_index"] = index
                self.save_state(state)
                continue

            if step.kind == "stage":
                halt = self._run_stage(state, step)
            else:
                halt = self._run_gate(state, step)
            if halt is not None:
                return halt

            index += 1
            state["step_index"] = index
            state["gate"] = None
            self.save_state(state)

        state["status"] = "complete"
        self.save_state(state)
        self.event("run-complete")
        self.print("Orchestrator complete: all steps are done or recorded as skipped.")
        return EXIT_OK

    # -- stages ------------------------------------------------------------
    def _resume_hint(self) -> str:
        hint = f"python scripts/orchestrator.py resume --class {self.class_name}"
        if self.dry:
            hint += " --dry"
        if self.frozen_setup:
            hint += " --frozen-setup"
        default_out = REPO / "reports" / self.experiment / self.class_name
        if self.out_dir.resolve() != default_out.resolve():
            hint += f' --out-dir "{self.out_dir}"'
        return hint

    def _fail_stage(self, state: dict, step: Step, status: str, detail: str,
                    rc=None, **fields) -> None:
        self._mark(state, step, status, exit_code=rc, detail=detail,
                   finished=now(), **fields)
        state["status"] = "interrupted" if status == "interrupted" else "failed"
        self.save_state(state)
        self.event(f"stage-{status}", key=step.key, detail=detail)

    def _run_stage(self, state: dict, step: Step) -> int | None:
        spec = STAGES[step.key]
        if self.frozen_setup and step.key in FROZEN_SKIP_STAGES:
            self._mark(state, step, "skipped", reason="frozen setup")
            self.save_state(state)
            self.print(f"SKIP: stage {step.key} (frozen setup: already approved)")
            return None

        # Dry is dry even after tickets 04-15 wire their stages: simulate, never
        # invoke. This is what keeps --dry incapable of sending anything.
        if self.dry:
            self._mark(state, step, "simulated", ticket=spec.ticket)
            self.save_state(state)
            self.print(f"DRY: stage {step.key} simulated "
                       f"(ticket {spec.ticket}; no sends)")
            return None

        if not spec.wired:
            self._mark(state, step, "missing", ticket=spec.ticket)
            state["status"] = "blocked-on-missing-stage"
            self.save_state(state)
            where = f" ({spec.script})" if spec.script else ""
            self.print(f"FATAL: stage {step.key} is not wired yet - ticket "
                       f"{spec.ticket} provides it{where}. Nothing was run; "
                       f"state is recorded at {self.state_path}.")
            return EXIT_MISSING

        if not spec.produces:
            self._fail_stage(state, step, "failed",
                             "is wired but declares no artifact contract "
                             "(produces=); refusing to advance blind")
            self.print(f"FATAL: stage {step.key} is wired without a fail-closed "
                       "artifact contract (produces=). Halted.")
            return EXIT_FAILED

        self._mark(state, step, "running", started=now(), ticket=spec.ticket)
        self.save_state(state)
        self.event("stage-start", key=step.key, ticket=spec.ticket)
        cmd = build_wrapped_command(spec, self.class_name, self.experiment,
                                    self.out_dir)
        try:
            rc = self.stage_runner(cmd, self.out_dir)
        except KeyboardInterrupt:
            self._fail_stage(state, step, "interrupted",
                             "Ctrl-C while the stage was running")
            self.print("Interrupted: state saved; resume retries this step. "
                       "The wrapper finishes its own release path first.")
            return EXIT_INTERRUPTED
        except OSError as exc:
            self._fail_stage(state, step, "failed", f"cannot start: {exc}")
            self.print(f"FATAL: cannot start stage {step.key}: {exc}. "
                       "State saved; resume retries this step.")
            return EXIT_FAILED

        if rc in INTERRUPT_CODES:
            self._fail_stage(state, step, "interrupted", "interrupted", rc=rc)
            self.print("Interrupted: state saved; resume retries this step.")
            return EXIT_INTERRUPTED

        if rc != 0:
            self._fail_stage(state, step, "failed",
                             f"exited {rc}", rc=rc)
            self.print(f"FATAL: stage {step.key} exited {rc}; halted exactly as "
                       "its own ticket would. Resume retries this step.")
            return EXIT_FAILED

        absent = missing_artifacts(spec, self.out_dir)
        if absent:
            self._fail_stage(state, step, "failed",
                             f"exited 0 but did not produce {absent}",
                             rc=rc, missing=absent)
            self.print(f"FATAL: stage {step.key} exited 0 but did not produce "
                       f"{absent}; halting (fail-closed).")
            return EXIT_FAILED

        self._mark(state, step, "done", exit_code=rc, finished=now())
        self.save_state(state)
        self.event("stage-done", key=step.key, exit_code=rc)
        self.print(f"OK: stage {step.key} (ticket {spec.ticket})")
        return None

    # -- gates -------------------------------------------------------------
    def _run_gate(self, state: dict, step: Step) -> int | None:
        spec = GATES[step.key]
        if self.frozen_setup and step.key in FROZEN_SKIP_GATES:
            self._mark(state, step, "skipped", reason="frozen setup")
            self.save_state(state)
            self.print(f"SKIP: gate {step.key} (frozen setup: already approved)")
            return None

        gate_dir = gate_dir_for(self.out_dir, spec.id)
        try:
            ensure_gate(self.out_dir, spec, self.class_name, self.dry,
                        resume_command=self._resume_hint())
        except GateError as exc:
            self._mark(state, step, "failed", detail=str(exc))
            state["status"] = "failed"
            self.save_state(state)
            self.print(f"FATAL: {exc}")
            return EXIT_FAILED

        read = read_gate(self.out_dir, spec)
        if read.status == "answered":
            self._mark(state, step, "answered",
                       answer_file_sha256=read.sha,
                       elected=read.elected)
            if spec.election and read.elected is False:
                if spec.id in HALT_ON_DECLINE:
                    state["status"] = "declined"
                    state["declined_gate"] = spec.id
                    self.save_state(state)
                    self.event("gate-declined", gate=spec.id)
                    self.print(f"Election recorded at {spec.id}: no. The run "
                               "cannot continue without this go-ahead; halted.")
                    return EXIT_FAILED
                extra = ROUND_SKIPS.get(spec.id, set())
                round_number = ROUND_GATE_NUMBERS.get(spec.id)
                if round_number is not None:
                    if self.dry:
                        freeze_artifact = "simulated"
                    else:
                        try:
                            freeze_path = self.round_freezer(
                                self.out_dir, self.class_name, self.experiment,
                                round_number, "owner-skip")
                        except Exception as exc:
                            self._mark(
                                state, step, "failed",
                                detail=f"owner-skip freeze failed: {exc}")
                            state["status"] = "failed"
                            self.save_state(state)
                            self.event(
                                "round-freeze-failed", gate=spec.id,
                                detail=str(exc))
                            self.print(
                                f"FATAL: declined round {round_number} could not "
                                f"be frozen: {exc}. Halted.")
                            return EXIT_FAILED
                        try:
                            freeze_artifact = Path(freeze_path).resolve().relative_to(
                                self.out_dir.resolve()).as_posix()
                        except ValueError:
                            self._mark(
                                state, step, "failed",
                                detail="freeze artifact is outside the run output")
                            state["status"] = "failed"
                            self.save_state(state)
                            self.print(
                                "FATAL: declined-round freeze artifact is outside "
                                "the run output; halted.")
                            return EXIT_FAILED
                    self._mark(
                        state, step, "answered",
                        answer_file_sha256=read.sha, elected=False,
                        freeze_artifact=freeze_artifact)
                state["skip"] = sorted(set(state.get("skip", [])) | extra)
                self.print(f"Election recorded at {spec.id}: no round; "
                           f"skipping {', '.join(sorted(extra))}.")
            if spec.choice:
                self._mark(state, step, "answered",
                           answer_file_sha256=read.sha, choice=read.choice)
                if spec.id == "03c-discovery-decision" and not self.dry:
                    import run_discovery
                    if run_discovery.record_decision(self.out_dir) != 0:
                        self._mark(state, step, "failed",
                                   detail="discovery decision not recorded")
                        state["status"] = "failed"
                        self.save_state(state)
                        self.print("FATAL: could not record the discovery "
                                   "decision into discovery_run.json; halted.")
                        return EXIT_FAILED
                if read.choice == "amend":
                    state["status"] = "amend-required"
                    state["amend_gate"] = spec.id
                    self.save_state(state)
                    self.event("gate-amend", gate=spec.id)
                    self.print("Discovery decision recorded: amend. Ticket 06 "
                               "re-opens (definition re-approved, re-hashed); "
                               "discovery re-runs. Halted before measurement.")
                    return EXIT_FAILED
            self.save_state(state)
            self.event("gate-answered", gate=spec.id,
                       answer_file_sha256=read.sha)
            self.print(f"Gate {spec.id}: answers ingested verbatim.")
            return None

        self._mark(state, step, "waiting" if read.status == "waiting" else "invalid")
        state["status"] = "blocked-on-owner"
        state["gate"] = {
            "id": spec.id,
            "ticket": spec.ticket,
            "dir": str(gate_dir),
            "answer_file": str(gate_dir / "answers.txt"),
            "status": read.status,
            "detail": read.detail,
        }
        self.save_state(state)
        self.event("gate-waiting", gate=spec.id, detail=read.detail)
        self.print("")
        self.print(f"PAUSED at gate {spec.id} (ticket {spec.ticket}): {read.detail}")
        self.print(f"  Fill in: {gate_dir / 'answers.txt'}")
        self.print(f"  Then:    {self._resume_hint()}")
        self.print("  No gate is auto-approved; nothing advances until the file "
                   "changes.")
        return EXIT_GATE

    # -- agent supervision -------------------------------------------------
    def record_answers(self, texts: list[str]) -> int:
        state = self.load_state()
        if not state or not state.get("gate"):
            self.print("FATAL: no gate is waiting; nothing to record.")
            return EXIT_CONFIG
        spec = GATES[state["gate"]["id"]]
        texts = list(texts)
        if spec.election:
            elected = parse_election(texts[0]) if texts else None
            if elected is None:
                self.print(f"FATAL: gate {spec.id} Q1 must start with yes or no.")
                return EXIT_CONFIG
            if elected is False:
                # A declined round needs one word; its detailed answers are moot.
                texts = texts[:1] + ["round declined"] * (len(spec.questions) - 1)
        if spec.choice:
            if not texts or parse_choice(texts[0]) is None:
                self.print(f"FATAL: gate {spec.id} Q1 must start with proceed "
                           "or amend.")
                return EXIT_CONFIG
        if len(texts) != len(spec.questions):
            self.print(f"FATAL: gate {spec.id} has {len(spec.questions)} "
                       f"question(s); got {len(texts)} answer(s).")
            return EXIT_CONFIG

        gate_dir = gate_dir_for(self.out_dir, spec.id)
        answers_path = gate_dir / "answers.txt"
        meta_path = gate_dir / "gate.json"
        if not answers_path.exists() or not meta_path.exists():
            self.print(f"FATAL: gate {spec.id} has no sheet yet; run the "
                       "orchestrator first so the owner's files exist.")
            return EXIT_CONFIG
        text = render_answers(spec, self.class_name, answers=texts)
        raw = text.encode("utf-8")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        current = answers_path.read_bytes()
        pristine = meta.get("template_sha256")
        if current != raw and pristine and sha256_bytes(current) != pristine:
            # The owner may already have written here by hand. Never clobber it.
            self.print(f"FATAL: {answers_path} already holds un-ingested owner "
                       "words; refusing to overwrite. Run `resume` to ingest "
                       "them, or delete the gate folder to start over.")
            return EXIT_CONFIG
        answers_path.write_bytes(raw)
        meta["answer_channel"] = "agent"
        meta["answer_file_sha256"] = sha256_bytes(raw)
        meta["updated"] = now()
        _write_json(meta_path, meta)
        self.event("gate-answers-recorded", gate=spec.id, channel="agent")
        self.print(f"Recorded {len(texts)} answer(s) for {spec.id} into "
                   f"{gate_dir / 'answers.txt'}. Run `resume` to ingest them.")
        return EXIT_OK

    # -- status ------------------------------------------------------------
    def status(self) -> int:
        state = self.load_state()
        if not state:
            self.print(f"No orchestrator state at {self.state_path}.")
            return EXIT_OK
        self.print(f"class={state.get('class')} experiment={state.get('experiment')} "
                   f"dry={state.get('dry')} frozen_setup={state.get('frozen_setup')}")
        self.print(f"status={state.get('status')} step="
                   f"{state.get('step_index')}/{len(FLOW)}")
        for step in FLOW:
            entry = state.get("steps", {}).get(step.key)
            if entry:
                self.print(f"  {step.key:20s} {entry.get('status')}")
        gate = state.get("gate")
        if gate:
            self.print(f"waiting gate: {gate['id']} ({gate['status']})")
            self.print(f"  answers.txt: {gate['answer_file']}")
        return EXIT_OK


# ------------------------------------------------------------------------ CLI


def _add_common(parser: argparse.ArgumentParser) -> None:
    pipeline.add_class_args(parser)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="start or continue a run")
    _add_common(p_run)
    p_run.add_argument("--dataset", type=Path, default=None,
                       help="dataset folder; must match configs/classes.yaml")
    p_run.add_argument("--dry", action="store_true",
                       help="simulate stages; never send or invoke them")
    p_run.add_argument("--frozen-setup", action="store_true",
                       help="definition/examples/dial already approved: "
                            "design/definition/round gates absent")

    p_resume = sub.add_parser("resume", help="continue; ingest a waiting gate's answers")
    _add_common(p_resume)
    p_resume.add_argument("--dataset", type=Path, default=None)
    p_resume.add_argument("--dry", action="store_true")
    p_resume.add_argument("--frozen-setup", action="store_true")

    p_status = sub.add_parser("status", help="show state and the waiting gate")
    _add_common(p_status)

    p_answer = sub.add_parser(
        "answer", help="agent supervision: record chat answers into answers.txt")
    _add_common(p_answer)
    p_answer.add_argument("--gate", required=True, choices=sorted(GATES))
    p_answer.add_argument("--text", action="append", default=[], required=True,
                          help="one answer per question, in order (repeat --text)")

    args = ap.parse_args(argv)
    if args.cmd in {"run", "resume", "status", "answer"}:
        ctx = pipeline.context_from_args(args)
        dataset = None
        if args.cmd in {"run", "resume"}:
            dataset = (args.dataset or ctx.dataset_dir).resolve()
            if not dataset.is_dir():
                print(f"FATAL: dataset folder not found: {dataset}")
                return EXIT_CONFIG
            if dataset != ctx.dataset_dir.resolve():
                print(f"FATAL: {dataset} is not the configured dataset for "
                      f"{args.class_name} ({ctx.dataset_dir}). Update "
                      "configs/classes.yaml instead of pointing elsewhere, so "
                      "every stage reads the same folder.")
                return EXIT_CONFIG

        engine = Orchestrator(
            ctx.out_dir, args.class_name, args.experiment,
            dry=getattr(args, "dry", False),
            frozen_setup=getattr(args, "frozen_setup", False),
            dataset=str(dataset) if dataset else None,
        )
    else:
        ap.error(f"unknown command {args.cmd!r}")

    if args.cmd == "run":
        return engine.run(resume=False)
    if args.cmd == "resume":
        return engine.run(resume=True)
    if args.cmd == "status":
        return engine.status()
    if args.cmd == "answer":
        state = engine.load_state()
        if not state or not state.get("gate"):
            print("FATAL: no gate is waiting; nothing to record.")
            return EXIT_CONFIG
        if state["gate"]["id"] != args.gate:
            print(f"FATAL: the waiting gate is {state['gate']['id']}, "
                  f"not {args.gate}.")
            return EXIT_CONFIG
        return engine.record_answers(args.text)
    return EXIT_CONFIG


if __name__ == "__main__":
    raise SystemExit(main())

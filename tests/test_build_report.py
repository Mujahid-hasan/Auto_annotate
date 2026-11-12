"""Ticket 15: the report renderer is a deterministic seam over committed artifacts.

No sends, no model calls, no duplicated rate math: render_report assembles the
scorer's committed numbers, and run_spot_checks re-derives a handful independently
from the raw log to verify them. The CLI fallback writes REPORT.md without touching
the committed source dir (--source-dir read, --out-dir write).
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import build_report as br

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "reports" / "confirmation" / "concrete_mixer_truck"
FIXED_DATE = "2026-11-12"


@pytest.fixture(scope="module")
def artifacts():
    return br.load_artifacts(BASE)


@pytest.fixture(scope="module")
def rendered(artifacts):
    checks = br.run_spot_checks(artifacts)
    return br.render_report(artifacts, checks, FIXED_DATE), checks


def test_render_report_interface_exists():
    assert callable(br.render_report)
    assert callable(br.load_artifacts)
    assert callable(br.run_spot_checks)


def test_load_artifacts_fails_closed_on_missing_file(tmp_path):
    with pytest.raises(br.ReportError):
        br.load_artifacts(tmp_path)


def test_spot_checks_all_pass_on_committed(artifacts):
    checks = br.run_spot_checks(artifacts)
    assert len(checks) >= 5
    assert all(c["ok"] for c in checks), [c for c in checks if not c["ok"]]


def test_render_report_is_deterministic(artifacts):
    checks = br.run_spot_checks(artifacts)
    a = br.render_report(artifacts, checks, FIXED_DATE)
    b = br.render_report(artifacts, checks, FIXED_DATE)
    assert a == b


def test_render_report_contains_verdict_facts(rendered):
    text, _ = rendered
    for needle in (
        "REFUSED at the round cap",
        "no configuration carried forward",
        "sealed box stays shut",
        "not confirmed transferable",
        "arm-a",
        "t=0.0",
        "c0127@0.85",
        "round-cap",
        "never read or sent",
        "One site, one scene, one class",
    ):
        assert needle in text, f"missing verdict fact: {needle}"


def test_render_report_numbers_match_committed_scores(artifacts, rendered):
    """No duplicated math: the headline numbers are the scorer's committed values."""
    text, _ = rendered
    sc = artifacts["rounds"]["round-02"]["scores"]
    dd = sc["arms"]["arm-a"]["twins-allowed"]["dial"]["decision_1pct"]
    frg = sc["arms"]["arm-a"]["twins-allowed"]["gates_at_dial"]["false_rejects"]
    assert f"{dd['touches']['numerator']}/{dd['touches']['denominator']}" in text
    assert f"{dd['false_accept']['numerator']}/{dd['false_accept']['denominator']}" in text
    assert f"{frg['numerator']}/{frg['denominator']}" in text
    # the freeze refusal is quoted verbatim from the committed record
    refusal = artifacts["freeze"]["final_carry_forward"]["refusals"][0]
    assert refusal in text


def test_render_report_has_all_sections(rendered):
    text, _ = rendered
    for heading in (
        "## 1. Verdict", "## 2. The curves", "## 3. Arms A / B / C",
        "## 4. Twins vs strict", "## 5. Baselines", "## 6. False accepts by category",
        "## 7. False rejects at the dial", "## 8. Confidence separation gate",
        "## 9. HITL round log", "## 10. What this could not conclude",
        "## 11. Integrity", "## 12. Spot-checks",
    ):
        assert heading in text, f"missing section: {heading}"


def test_render_report_embeds_every_curve_row(artifacts, rendered):
    text, _ = rendered
    curves = (artifacts["base_curve"]
              + artifacts["rounds"]["round-01"]["curve"]
              + artifacts["rounds"]["round-02"]["curve"])
    # curve rows are the only table lines whose 2nd cell is a column name;
    # the twins-vs-strict table also starts "| arm-" but its 2nd cell is a dial.
    curve_rows = []
    for ln in text.splitlines():
        if not (ln.startswith("| arm-") or ln.startswith("| baseline-")):
            continue
        cells = [c.strip() for c in ln.strip("|").split("|")]
        if cells[1] in ("twins-allowed", "strict"):
            curve_rows.append((cells[0], cells[1], cells[2]))
    expected = [(r["arm"], r["column"], r["threshold"]) for r in curves]
    assert len(curve_rows) == len(curves)
    assert sorted(curve_rows) == sorted(expected)


def test_cli_fallback_writes_report_without_touching_source(tmp_path):
    before = (BASE / "REPORT.md").read_bytes() if (BASE / "REPORT.md").exists() else None
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "build_report.py"),
         "--class", "concrete_mixer_truck",
         "--source-dir", str(BASE), "--out-dir", str(tmp_path),
         "--date", FIXED_DATE],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = tmp_path / "REPORT.md"
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "REFUSED at the round cap" in text
    assert "spot-checks" in proc.stdout.lower()
    # the committed source dir was not mutated by the fallback run
    after = (BASE / "REPORT.md").read_bytes() if (BASE / "REPORT.md").exists() else None
    assert before == after


def test_cli_fails_closed_on_empty_source(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    out = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "build_report.py"),
         "--class", "concrete_mixer_truck",
         "--source-dir", str(empty), "--out-dir", str(out),
         "--date", FIXED_DATE],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 1
    assert "FATAL" in proc.stdout
    assert not (out / "REPORT.md").exists()
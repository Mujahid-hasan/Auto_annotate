"""TDD seam: collapse lossless duplicate verification rows by (image, box).

The tiled proposer can emit the same drawn box twice with different claimed
labels; verify.py then writes one verification row per proposal occurrence.
Those extra rows are exact duplicates of a verdict the merged set already has,
but they break the one-row-per-key integrity invariant. Collapse only groups
whose verdict and status agree; a real disagreement must fail closed.
"""

import json
from pathlib import Path

from conftest import run_script

REPO = Path(__file__).resolve().parent.parent
DEDUPE = REPO / "scripts" / "annotation" / "dedupe_verify.py"


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def read_jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def row(image, box, verdict, status="ok", **extra):
    rec = {"image": image, "box": box, "verdict": verdict, "status": status,
           "confidence": 0.5}
    rec.update(extra)
    return rec


def dedupe(tmp_path, rows, name="in.jsonl"):
    src = write_jsonl(tmp_path / name, rows)
    out = tmp_path / "deduped.jsonl"
    quarantine = tmp_path / "dupes.jsonl"
    proc = run_script(DEDUPE, "--input", str(src), "--out", str(out),
                      "--quarantine", str(quarantine))
    return proc, out, quarantine


def test_identical_duplicate_rows_collapse_to_one_keeping_first(tmp_path):
    first = row("img.jpg", [1, 2, 3, 4], True, confidence=0.9)
    second = row("img.jpg", [1, 2, 3, 4], True, confidence=0.4)
    proc, out, quarantine = dedupe(tmp_path, [first, second])

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert read_jsonl(out) == [first]
    assert read_jsonl(quarantine) == [second]


def test_conflicting_verdicts_fail_closed(tmp_path):
    rows = [row("img.jpg", [1, 2, 3, 4], True),
            row("img.jpg", [1, 2, 3, 4], False)]
    proc, _, _ = dedupe(tmp_path, rows)

    assert proc.returncode != 0
    assert "conflict" in (proc.stdout + proc.stderr).lower()


def test_conflicting_statuses_fail_closed(tmp_path):
    rows = [row("img.jpg", [1, 2, 3, 4], True, status="ok"),
            row("img.jpg", [1, 2, 3, 4], True, status="error")]
    proc, _, _ = dedupe(tmp_path, rows)

    assert proc.returncode != 0
    assert "conflict" in (proc.stdout + proc.stderr).lower()


def test_distinct_keys_are_all_preserved_in_first_seen_order(tmp_path):
    rows = [row("b.jpg", [5, 6, 7, 8], False),
            row("a.jpg", [1, 2, 3, 4], True)]
    proc, out, quarantine = dedupe(tmp_path, rows)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert read_jsonl(out) == rows
    assert read_jsonl(quarantine) == []


def test_basename_keying_matches_the_scorer(tmp_path):
    rows = [row("ds_a/img.jpg", [1, 2, 3, 4], True),
            row("ds_b/img.jpg", [1, 2, 3, 4], True)]
    proc, out, quarantine = dedupe(tmp_path, rows)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(read_jsonl(out)) == 1
    assert len(read_jsonl(quarantine)) == 1

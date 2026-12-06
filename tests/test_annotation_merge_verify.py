"""TDD seam for merging per-class verification runs into one accepted set.

Step B verifies every proposal against each class's feature config. The same
(image, box) therefore appears in several JSONLs with different verdicts. The
scorer reads a single verdict per box, so the merge must resolve conflicts:
a box is accepted if ANY class config accepts it (the rescue semantics), and
error rows are rejections, never acceptances.
"""

import json
import shutil
from pathlib import Path

from conftest import run_script

REPO = Path(__file__).resolve().parent.parent
MERGER = REPO / "scripts" / "annotation" / "merge_verify.py"


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def read_jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def merge(tmp_path, inputs, name="merged.jsonl"):
    out = tmp_path / name
    proc = run_script(MERGER, *(["--inputs"] + [str(p) for p in inputs] +
                                ["--out", str(out)]))
    return proc, out


def row(image, box, verdict, name, **extra):
    rec = {"arm": "feat_pad150", "image": image, "box": box,
           "verdict": verdict, "discriminators_sha256": name}
    rec.update(extra)
    return rec


def test_conflicting_verdicts_are_or_merged_and_keep_accepting_provenance(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [
        row("img.jpg", [1, 2, 3, 4], False, "tele_hash")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("img.jpg", [1, 2, 3, 4], True, "mixer_hash")])

    proc, out = merge(tmp_path, [a, b])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = read_jsonl(out)
    assert len(rows) == 1
    assert rows[0]["verdict"] is True
    assert rows[0]["discriminators_sha256"] == "mixer_hash"
    assert rows[0]["merge_sources"] == ["a.jsonl", "b.jsonl"]


def test_all_false_verdicts_stay_false(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [
        row("img.jpg", [1, 2, 3, 4], False, "tele_hash")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("img.jpg", [1, 2, 3, 4], False, "mixer_hash")])

    proc, out = merge(tmp_path, [a, b])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = read_jsonl(out)
    assert len(rows) == 1
    assert rows[0]["verdict"] is False


def test_disjoint_keys_all_survive(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [
        row("img_a.jpg", [1, 2, 3, 4], True, "tele_hash")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("img_b.jpg", [5, 6, 7, 8], True, "person_hash")])

    proc, out = merge(tmp_path, [a, b])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = read_jsonl(out)
    assert {(r["image"], tuple(r["box"])) for r in rows} == {
        ("img_a.jpg", (1, 2, 3, 4)), ("img_b.jpg", (5, 6, 7, 8))}


def test_error_row_is_a_rejection_and_does_not_override_an_accept(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [row(
        "img.jpg", [1, 2, 3, 4], None, "error_hash", status="error")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("img.jpg", [1, 2, 3, 4], True, "tele_hash", status="ok")])

    proc, out = merge(tmp_path, [a, b])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    rows = read_jsonl(out)
    assert len(rows) == 1
    assert rows[0]["verdict"] is True
    assert rows[0]["discriminators_sha256"] == "tele_hash"


def test_full_paths_merge_on_basename_like_the_scorer(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [
        row("ds_a/img.jpg", [1, 2, 3, 4], True, "tele_hash")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("ds_b/img.jpg", [1, 2, 3, 4], True, "mixer_hash")])

    proc, out = merge(tmp_path, [a, b])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert len(read_jsonl(out)) == 1


def test_output_is_byte_identical_regardless_of_input_order(tmp_path):
    a = write_jsonl(tmp_path / "a.jsonl", [
        row("img.jpg", [1, 2, 3, 4], False, "tele_hash")])
    b = write_jsonl(tmp_path / "b.jsonl", [
        row("img.jpg", [1, 2, 3, 4], True, "mixer_hash")])

    proc, out = merge(tmp_path, [a, b], name="merged_ab.jsonl")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    proc, out_rev = merge(tmp_path, [b, a], name="merged_ba.jsonl")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert out.read_bytes() == out_rev.read_bytes()

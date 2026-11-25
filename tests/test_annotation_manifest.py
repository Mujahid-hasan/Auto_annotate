"""Issue #3 — frame-set manifest with label states.

Tests stay at the public CLI boundary of the manifest builder. The datasets are
tiny synthetic annotations.json files made in tmp_path: no real imagery, no raw
logs, no GPU, and no assertions about internal functions.
"""

import json
from pathlib import Path

from conftest import REPO, run_script

BUILDER = REPO / "scripts" / "annotation" / "build_manifest.py"
MIXER = "concrete_mixer_truck_all_all_20261103_172908"
TELE = "telehandler_all_all_20261107_122637"
PERSON = "person_rawp23_all_20261113_210759"


def write_dataset(root, name, entries):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "annotations.json").write_text(
        json.dumps(entries), encoding="utf-8")


def entry(image, boxes):
    return {"image": "images/inf/cv2/" + image, "source": "inf", "group": "cv2",
            "width": 100, "height": 100, "boxes": boxes}


def box(status="good", drawn=True):
    return {"status": status, "drawn": drawn, "class": "test",
            "box_xyxy": [0, 0, 1, 1]}


def write_state_fixture(root):
    """Four selected frames that exercise all three label states."""
    write_dataset(root, MIXER, [entry("both.jpg", [box()]),
                                entry("both2.jpg", [box()])])
    write_dataset(root, TELE, [entry("both.jpg", [box()]),
                               entry("both2.jpg", [box()])])
    write_dataset(root, PERSON, [
        entry("both.jpg", [box("bad", drawn=True)]),
        entry("both2.jpg", [box("bad", drawn=False)]),
        entry("p1.jpg", [box()]),
        entry("p2.jpg", [box()]),
    ])


def build(tmp_path, out_name="manifest.json", **overrides):
    root = tmp_path / "datasets"
    out = tmp_path / out_name
    args = ["--datasets-root", str(root), "--out", str(out)]
    args += [part for flag, value in overrides.items() for part in (flag, str(value))]
    proc = run_script(BUILDER, *args)
    return proc, out


def test_shared_frames_have_a_good_box_in_both_vehicle_datasets(tmp_path):
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry("both.jpg", [box()]),
                                entry("mixer_only.jpg", [box()])])
    write_dataset(root, TELE, [entry("both.jpg", [box()]),
                               entry("tele_only.jpg", [box()])])
    write_dataset(root, PERSON, [entry("p.jpg", [box()])])

    proc, out = build(tmp_path, **{"--shared-count": 1, "--person-count": 1})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["shared_frames"] == ["both.jpg"]


def test_person_frames_are_fully_judged_and_have_a_good_box(tmp_path):
    """The 492 rule: `good` is a human verdict; `drawn` does not gate it."""
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry("m.jpg", [box()])])
    write_dataset(root, TELE, [entry("m.jpg", [box()])])
    write_dataset(root, PERSON, [
        entry("drawn_good.jpg", [box("good", drawn=True)]),
        entry("model_good.jpg", [box("good", drawn=False)]),
        entry("unjudged.jpg", [box("good"), box("unjudged")]),
        entry("bad_only.jpg", [box("bad", drawn=True)]),
    ])

    proc, out = build(tmp_path, **{"--shared-count": 1, "--person-count": 2})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["person_frames"] == [
        "drawn_good.jpg", "model_good.jpg"]


def test_tie_break_is_lexicographic_and_candidate_counts_are_recorded(tmp_path):
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry(f, [box()]) for f in
                                ("c.jpg", "a.jpg", "d.jpg", "b.jpg")])
    write_dataset(root, TELE, [entry(f, [box()]) for f in
                               ("c.jpg", "a.jpg", "d.jpg", "b.jpg")])
    write_dataset(root, PERSON, [entry(f, [box()]) for f in
                                 ("z.jpg", "y.jpg", "x.jpg", "w.jpg")])

    proc, out = build(tmp_path, **{"--shared-count": 2, "--person-count": 2})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert manifest["shared_frames"] == ["a.jpg", "b.jpg"]
    assert manifest["person_frames"] == ["w.jpg", "x.jpg"]
    for set_name in ("shared", "person"):
        rule = manifest["selection"][set_name]
        assert rule["candidate_count"] == 4
        assert rule["selected_count"] == 2
        assert "lexicographic" in rule["tie_break"]


def test_every_experiment_frame_has_a_state_for_each_class(tmp_path):
    root = tmp_path / "datasets"
    write_state_fixture(root)

    proc, out = build(tmp_path, **{"--shared-count": 2, "--person-count": 2})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    frames = json.loads(out.read_text(encoding="utf-8"))["frames"]
    states = {row["image"]: row["states"] for row in frames}
    assert states == {
        "both.jpg": {"mixer": "present", "telehandler": "present",
                     "person": "verified absent"},
        "both2.jpg": {"mixer": "present", "telehandler": "present",
                      "person": "unannotated"},
        "p1.jpg": {"mixer": "unannotated", "telehandler": "unannotated",
                   "person": "present"},
        "p2.jpg": {"mixer": "unannotated", "telehandler": "unannotated",
                   "person": "present"},
    }
    assert {row["image"]: row["sets"] for row in frames} == {
        "both.jpg": ["shared"], "both2.jpg": ["shared"],
        "p1.jpg": ["person"], "p2.jpg": ["person"],
    }


def test_counts_match_the_frame_lists_and_state_totals(tmp_path):
    root = tmp_path / "datasets"
    write_state_fixture(root)

    proc, out = build(tmp_path, **{"--shared-count": 2, "--person-count": 2})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    manifest = json.loads(out.read_text(encoding="utf-8"))
    counts = manifest["counts"]
    assert counts["shared_frames"] == len(manifest["shared_frames"]) == 2
    assert counts["person_frames"] == len(manifest["person_frames"]) == 2
    assert counts["experiment_frames"] == len(manifest["frames"]) == 4
    assert counts["state_totals"] == {"present": 6, "verified absent": 1,
                                      "unannotated": 5}
    assert counts["by_class"]["person"]["verified absent"] == 1


def test_duplicate_basename_records_are_merged(tmp_path):
    """Two annotations.json rows for one image must not hide a good box."""
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry("dup.jpg", [box("good")]),
                                entry("dup.jpg", [box("bad")])])
    write_dataset(root, TELE, [entry("dup.jpg", [box()])])
    write_dataset(root, PERSON, [entry("dup.jpg", [box()])])

    proc, out = build(tmp_path, **{"--shared-count": 1, "--person-count": 1})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert manifest["shared_frames"] == ["dup.jpg"]
    assert manifest["frames"][0]["states"]["mixer"] == "present"


def test_repeated_builds_are_byte_identical(tmp_path):
    write_state_fixture(tmp_path / "datasets")
    counts = {"--shared-count": 2, "--person-count": 2}
    first_proc, first = build(tmp_path, out_name="one.json", **counts)
    second_proc, second = build(tmp_path, out_name="two.json", **counts)
    assert first_proc.returncode == 0, first_proc.stderr
    assert second_proc.returncode == 0, second_proc.stderr
    assert first.read_bytes() == second.read_bytes()


def test_missing_dataset_fails_closed(tmp_path):
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry("m.jpg", [box()])])
    write_dataset(root, TELE, [entry("t.jpg", [box()])])

    proc, out = build(tmp_path, **{"--shared-count": 1, "--person-count": 1})
    assert proc.returncode != 0
    assert "annotations.json" in proc.stderr
    assert not out.exists()


def test_too_few_candidates_fails_closed(tmp_path):
    """The manifest must never silently hold fewer than the requested frames."""
    root = tmp_path / "datasets"
    write_dataset(root, MIXER, [entry("only.jpg", [box()])])
    write_dataset(root, TELE, [entry("only.jpg", [box()])])
    write_dataset(root, PERSON, [entry("only.jpg", [box()])])

    proc, out = build(tmp_path, **{"--shared-count": 2, "--person-count": 2})
    assert proc.returncode != 0
    assert "fewer than" in proc.stderr
    assert not out.exists()

"""Ticket 07 — staging + 75/25 image-level split (confirmation flow).

Deterministic seams only: pool arithmetic against the committed preflight and
spent set, the split math (reused from scripts/stage.py, never duplicated),
label hygiene, the hash locks, and verify-mode round trips. No model behaviour.
"""

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from PIL import Image

import orchestrator as orch
import pipeline
import preflight
import stage
import stage_split


# --------------------------------------------------------------------- fixtures


def make_crop(path: Path, size=(24, 16)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 90, 60)).save(path, format="JPEG")


def make_fixture(tmp_path, n_images=12, boxes_per=2, spent_every=5):
    """A tiny dataset + committed preflight/spent artifacts in an out dir."""
    dataset = tmp_path / "dataset"
    out = tmp_path / "out"
    out.mkdir()
    entries = []
    spent_ids = []
    for i in range(n_images):
        image = f"images/group/img_{i:03d}.jpg"
        boxes = []
        for j in range(boxes_per):
            status = "good" if (i + j) % 3 == 0 else "bad"
            boxes.append({"key": f"k{j}", "class": "mixer", "status": status,
                          "box_xyxy": [0, 0, 8, 8]})
            crop = dataset / "crops" / status / "mixer" / f"img_{i:03d}__{j}.jpg"
            make_crop(crop)
            if i % spent_every == 0 and j == 0:
                spent_ids.append(f"{image}::{j}")
        entries.append({"image": image, "boxes": boxes})
    (dataset / "annotations.json").write_text(
        json.dumps(entries), encoding="utf-8")

    boxes = preflight.load_boxes(entries)
    # preflight runs BEFORE screening (ticket 04 precedes 05): spent ids are
    # still inside the eligible pool here, exactly as in the real mixer run.
    partition = preflight.partition_boxes(boxes)
    report = preflight.build_report(
        dataset / "annotations.json", dataset / "crops", boxes, partition, [])
    (out / "preflight.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")

    spent_raw = (json.dumps({"crops": spent_ids}, indent=2) + "\n").encode("utf-8")
    (out / "spent_set.json").write_bytes(spent_raw)
    (out / "spent_set.sha256").write_text(
        hashlib.sha256(spent_raw).hexdigest() + "\n", encoding="utf-8")
    return dataset, out, entries, spent_ids


# ----------------------------------------------------------------- pool + locks


def test_pool_excludes_spent(tmp_path):
    dataset, out, entries, spent_ids = make_fixture(tmp_path)
    pf, spent, spent_sha = stage_split.load_inputs(out)
    pool = stage_split.pool_from_preflight(pf, spent)
    ids = {b.box_id for b in pool}
    assert not (ids & set(spent_ids))
    assert len(pool) == len(pf["eligible"]) - len(spent_ids)
    assert spent_sha == hashlib.sha256(
        (out / "spent_set.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_spent_sha_mismatch_fails_closed(tmp_path):
    _, out, _, _ = make_fixture(tmp_path)
    (out / "spent_set.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
    with pytest.raises(preflight.IntegrityError, match="spent"):
        stage_split.load_inputs(out)


def test_spent_id_outside_eligible_fails(tmp_path):
    _, out, _, _ = make_fixture(tmp_path)
    pf, spent, _ = stage_split.load_inputs(out)
    pf["eligible"] = [r for r in pf["eligible"]
                      if r["box_id"] not in spent]
    with pytest.raises(preflight.IntegrityError):
        stage_split.pool_from_preflight(pf, spent)


def test_eligibility_sha_order_independent(tmp_path):
    _, out, _, _ = make_fixture(tmp_path)
    pf, spent, _ = stage_split.load_inputs(out)
    pool = stage_split.pool_from_preflight(pf, spent)
    forward = stage_split.eligibility_sha(pool)
    backward = stage_split.eligibility_sha(list(reversed(pool)))
    assert forward == backward
    assert forward == hashlib.sha256(
        ("\n".join(sorted(b.box_id for b in pool)) + "\n").encode()).hexdigest()


# ------------------------------------------------------------------ split math


def test_split_is_image_level_and_near_25_percent(tmp_path):
    _, out, _, _ = make_fixture(tmp_path, n_images=20, boxes_per=3, spent_every=7)
    pf, spent, _ = stage_split.load_inputs(out)
    pool = stage_split.pool_from_preflight(pf, spent)
    working, held, units = stage_split.compute_split(pool, "testseed")
    by_image = {}
    for box in pool:
        by_image.setdefault(box.image, set()).add(
            "working" if box.image in working else "held")
    assert all(len(sides) == 1 for sides in by_image.values())
    target = round(len(pool) * 0.25)
    held_boxes = sum(1 for b in pool if b.image in held)
    max_unit = max(sum(1 for b in pool if b.image in images)
                   for _, images in units)
    assert abs(held_boxes - target) <= max_unit
    assert working | held == {b.image for b in pool}
    assert not (working & held)


def test_split_deterministic_seed(tmp_path):
    _, out, _, _ = make_fixture(tmp_path, n_images=20, boxes_per=2)
    pf, spent, _ = stage_split.load_inputs(out)
    pool = stage_split.pool_from_preflight(pf, spent)
    a = stage_split.compute_split(pool, "seed-a")
    b = stage_split.compute_split(pool, "seed-a")
    c = stage_split.compute_split(pool, "seed-b")
    assert (a[0], a[1]) == (b[0], b[1])
    assert (a[0], a[1]) != (c[0], c[1])


def test_colliding_basenames_stay_on_one_side(tmp_path):
    _, out, _, _ = make_fixture(tmp_path, n_images=4)
    pf, spent, _ = stage_split.load_inputs(out)
    pool = stage_split.pool_from_preflight(pf, spent)
    twin_a = preflight.Box("images/one/shared_stem.jpg", 0, "good", "mixer")
    twin_b = preflight.Box("images/two/shared_stem.jpg", 0, "bad", "mixer")
    pool = pool + [twin_a, twin_b]
    for seed in ("s1", "s2", "s3", "s4", "s5"):
        working, held, _ = stage_split.compute_split(pool, seed)
        assert (twin_a.image in working) == (twin_b.image in working)
        assert (twin_a.image in held) == (twin_b.image in held)


def test_label_scan_catches_leak():
    with pytest.raises(preflight.IntegrityError):
        stage.assert_label_free(["c0001_good.jpg"], [])
    with pytest.raises(preflight.IntegrityError):
        stage.assert_label_free([], [{"crop_id": "c0001", "file": "staged/bad.jpg"}])
    stage.assert_label_free(["c0001.jpg"], [{"crop_id": "c0001", "sha256": "goodbad"}])


# ------------------------------------------------------- end-to-end + verify


def test_stage_then_verify_round_trip(tmp_path, monkeypatch):
    dataset, out, _, spent_ids = make_fixture(tmp_path)
    monkeypatch.setattr(pipeline, "REPO", tmp_path)
    cfg = tmp_path / "classes.yaml"
    cfg.write_text(yaml.safe_dump({
        "datasets_root": "",
        "classes": {"mixer": {"dataset_dir": "dataset"}},
    }), encoding="utf-8")
    argv = ["--class", "mixer", "--config", str(cfg), "--out-dir", str(out),
            "--seed", "testseed"]
    assert stage_split.main(argv) == 0

    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    assert split["seed"] == "testseed"
    assert split["eligible"]["boxes"] + split["spent_boxes"] == \
        split["preflight_eligible_boxes"]
    assert split["working"]["boxes"] + split["held_back"]["boxes"] == \
        split["eligible"]["boxes"]
    assert split["eligible"]["box_ids_sha256"] == stage_split.eligibility_sha(
        stage_split.pool_from_preflight(*stage_split.load_inputs(out)[:2]))

    working = [json.loads(line) for line in
               (out / "manifest_working.jsonl").read_text().splitlines()]
    held = [json.loads(line) for line in
            (out / "manifest_held.jsonl").read_text().splitlines()]
    assert all(set(r) == stage.MANIFEST_KEYS for r in working + held)
    wids = {r["crop_id"] for r in working}
    hids = {r["crop_id"] for r in held}
    assert not (wids & hids)
    assert len(wids) + len(hids) == split["eligible"]["boxes"]
    assert not (out / "mapping_held.json").exists()
    assert not any("held" in p.name for p in out.glob("mapping*"))
    mapping = json.loads((out / "mapping_working.json").read_text())["entries"]
    assert {e["crop_id"] for e in mapping} == wids
    assert all("::" in e["box_id"] for e in mapping)
    for record in working + held:
        staged = out / record["file"]
        assert staged.is_file()
        assert hashlib.sha256(staged.read_bytes()).hexdigest() == record["sha256"]

    # verify from committed artifacts + staged bytes, dataset present
    assert stage_split.main(argv + ["--verify"]) == 0
    # verify with the dataset gone: committed artifacts alone suffice
    assert stage_split.verify(out, dataset_dir=None) == 0

    # re-staging is refused once split.json exists
    with pytest.raises(preflight.IntegrityError, match="already staged"):
        stage_split.main(argv)


def test_verify_detects_tampered_bytes(tmp_path, monkeypatch):
    dataset, out, _, _ = make_fixture(tmp_path)
    monkeypatch.setattr(pipeline, "REPO", tmp_path)
    cfg = tmp_path / "classes.yaml"
    cfg.write_text(yaml.safe_dump({
        "datasets_root": "",
        "classes": {"mixer": {"dataset_dir": "dataset"}},
    }), encoding="utf-8")
    argv = ["--class", "mixer", "--config", str(cfg), "--out-dir", str(out)]
    assert stage_split.main(argv) == 0
    victim = next((out / "staged").glob("*.jpg"))
    victim.write_bytes(victim.read_bytes() + b"tampered")
    with pytest.raises(preflight.IntegrityError):
        stage_split.verify(out, dataset_dir=dataset)


def test_verify_detects_split_drift(tmp_path, monkeypatch):
    dataset, out, _, _ = make_fixture(tmp_path)
    monkeypatch.setattr(pipeline, "REPO", tmp_path)
    cfg = tmp_path / "classes.yaml"
    cfg.write_text(yaml.safe_dump({
        "datasets_root": "",
        "classes": {"mixer": {"dataset_dir": "dataset"}},
    }), encoding="utf-8")
    argv = ["--class", "mixer", "--config", str(cfg), "--out-dir", str(out)]
    assert stage_split.main(argv) == 0
    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    split["working"]["boxes"] += 1
    (out / "split.json").write_text(json.dumps(split), encoding="utf-8")
    with pytest.raises(preflight.IntegrityError):
        stage_split.verify(out, dataset_dir=None)


# ------------------------------------------------------------- orchestrator


def test_staging_split_stage_is_wired_with_contract():
    spec = orch.STAGES["staging-split"]
    assert spec.wired and spec.ticket == "07"
    assert spec.script and Path(orch.REPO / spec.script).is_file()
    assert spec.produces
    cmd = orch.build_stage_command(spec, "mixer", "confirmation")
    assert "--class" in cmd and "mixer" in cmd
    assert not spec.manage_server
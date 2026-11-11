"""Ticket 08 - dry run + token measurement, three arms.

Deterministic seams only: percentage sample arithmetic, largest+median
selection, example derivation/composition, window fit (fail-closed), the
arm-A hash lock, prepare artifact round-trip, the server-go gate check and
the measure loop against a fake client. No real sends, no model behaviour.
"""

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from PIL import Image

import dry_run
import orchestrator as orch
import pipeline
import stage

CLASS = "concrete_mixer_truck"


# --------------------------------------------------------------- sample math


def test_sample_size_is_percentage_of_eligible_pool():
    # plan §8 ~2%, plan §2 convention: percentages of the eligible pool
    assert dry_run.sample_size(386, 2.0) == 8      # round(7.72)
    assert dry_run.sample_size(100, 2.0) == 2
    assert dry_run.sample_size(10, 2.0) == 0


def _entries(areas):
    return [{"crop_id": f"c{i:04d}", "width": w, "height": h,
             "file": f"staged/c{i:04d}.jpg"}
            for i, (w, h) in enumerate(areas)]


def test_select_samples_takes_largest_and_median_window_deduplicated():
    # areas 1..20 ascending; largest 2 = c0019, c0018; median window of 2
    # around index 10 (areas 10, 11 -> c0009, c0010)
    entries = _entries([(i, i) for i in range(1, 21)])
    selected = dry_run.select_samples(entries, n_largest=2, n_median=2)
    ids = [e["crop_id"] for e in selected]
    assert ids == ["c0019", "c0018", "c0009", "c0010"]


def test_select_samples_deduplicates_overlap():
    entries = _entries([(i, i) for i in range(1, 7)])  # 6 crops
    # largest 4 covers the median window entirely
    selected = dry_run.select_samples(entries, n_largest=4, n_median=4)
    ids = [e["crop_id"] for e in selected]
    assert len(ids) == len(set(ids)) == 4
    assert ids == ["c0005", "c0004", "c0003", "c0002"]


def test_select_samples_is_deterministic_with_area_ties():
    entries = _entries([(5, 5)] * 10)
    a = dry_run.select_samples(entries, 3, 3)
    b = dry_run.select_samples(list(reversed(entries)), 3, 3)
    assert [e["crop_id"] for e in a] == [e["crop_id"] for e in b]


# ------------------------------------------------------------ example math


def test_example_counts_are_percentages_of_eligible():
    assert dry_run.example_counts(386) == (10, 19)  # round(9.65), round(19.3)
    assert dry_run.example_counts(100) == (2, 5)    # odd B: bad takes the extra
    assert dry_run.example_counts(1000) == (25, 50)


def _kept(n_good, n_bad):
    records = []
    tile = 1
    for _ in range(n_good):
        records.append({"tile": tile, "image": f"images/g/{tile}.jpg",
                        "box_index": 0, "reason": "concrete mixer truck"})
        tile += 1
    for _ in range(n_bad):
        records.append({"tile": tile, "image": f"images/b/{tile}.jpg",
                        "box_index": 0, "reason": "concrete pump truck"})
        tile += 1
    return records


def _statuses(kept, n_good):
    return {f"{r['image']}::{r['box_index']}":
            ("good" if r["tile"] <= n_good else "bad") for r in kept}


def test_select_examples_good_first_slots_and_c_nests_b():
    kept = _kept(5, 15)
    entries, b_slots = dry_run.select_examples(kept, _statuses(kept, 5), 10, 19)
    assert len(entries) == 19
    assert [e["slot"] for e in entries] == [f"x{i:02d}" for i in range(1, 20)]
    assert b_slots == [f"x{i:02d}" for i in range(1, 11)]
    by_slot = {e["slot"]: e for e in entries}
    assert all(by_slot[s]["status"] == "good" for s in b_slots[:5])
    assert all(by_slot[s]["status"] == "bad" for s in b_slots[5:])
    # C keeps every B slot and adds only bad examples (kept set has 5 good)
    assert all(by_slot[s]["status"] == "bad" for s in
               [e["slot"] for e in entries][10:])
    # bad examples are in tile order
    bad_tiles = [e["tile"] for e in entries if e["status"] == "bad"]
    assert bad_tiles == sorted(bad_tiles)


def test_select_examples_fails_closed_when_kept_set_too_small():
    kept = _kept(2, 3)
    with pytest.raises(dry_run.DryRunError):
        dry_run.select_examples(kept, _statuses(kept, 2), 10, 19)
    kept = _kept(5, 5)
    with pytest.raises(dry_run.DryRunError):
        dry_run.select_examples(kept, _statuses(kept, 5), 10, 19)


def test_select_examples_rejects_unlabelled_or_unknown_status():
    kept = _kept(1, 1)
    statuses = _statuses(kept, 1)
    statuses[next(iter(statuses))] = "unjudged"
    with pytest.raises(dry_run.DryRunError):
        dry_run.select_examples(kept, statuses, 2, 2)


# ------------------------------------------------------------- window / policy


def test_fits_window_is_fail_closed_at_the_boundary():
    assert dry_run.fits_window(7680, 512, 8192) is True
    assert dry_run.fits_window(7681, 512, 8192) is False
    assert dry_run.fits_window(8192, 512, 8192) is False


def test_encode_image_native_sends_raw_bytes(tmp_path):
    path = tmp_path / "crop.jpg"
    Image.new("RGB", (300, 200), (120, 60, 30)).save(path, quality=90)
    raw = path.read_bytes()
    b64, original, sent, meta = dry_run.encode_image(path, max_side=0)
    import base64
    assert base64.b64decode(b64) == raw
    assert original == sent == (300, 200)
    assert meta == {"downscaled": False, "reencoded": False}


def test_encode_image_downscale_flags_and_caps(tmp_path):
    path = tmp_path / "crop.jpg"
    Image.new("RGB", (2400, 1200), (10, 100, 200)).save(path, quality=90)
    _, original, sent, meta = dry_run.encode_image(path, max_side=1024)
    assert original == (2400, 1200)
    assert max(sent) == 1024
    assert meta == {"downscaled": True, "reencoded": True}


# ------------------------------------------------------------------ fixture


@pytest.fixture()
def rig(tmp_path):
    """A miniature but structurally real confirmation out-dir + dataset."""
    repo = tmp_path
    dataset = repo / "Datasets" / "mixer_dataset"
    out = repo / "reports" / "confirmation" / CLASS
    out.mkdir(parents=True)
    (dataset / "crops").mkdir(parents=True)

    real = yaml.safe_load(
        (pipeline.REPO / "configs" / "classes.yaml").read_text(encoding="utf-8"))
    cfg = dict(real["classes"][CLASS])
    cfg["dataset_dir"] = "mixer_dataset"
    config = {"schema_version": 1, "datasets_root": "Datasets",
              "templates": real["templates"], "classes": {CLASS: cfg}}
    config_path = repo / "classes.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    # 100 eligible boxes: 10 good / 90 bad; 8 spent (2 good + 6 bad kept)
    eligible = []
    for i in range(100):
        status = "good" if i < 10 else "bad"
        image = f"images/g/img{i:03d}.jpg"
        crop = f"crops/{status}/{CLASS}/img{i:03d}__0.jpg"
        eligible.append({"box_id": f"{image}::0", "image": image,
                         "box_index": 0, "status": status, "crop": crop})
        p = dataset / crop
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (40 + i, 30 + i), (i, 80, 160)).save(p, quality=88)

    kept = [{"tile": t + 1, "image": eligible[i]["image"], "box_index": 0,
             "reason": ("concrete mixer truck" if i < 10
                        else "concrete pump truck")}
            for t, i in enumerate([0, 1, 10, 11, 12, 13, 14, 15])]
    spent_ids = [f"{r['image']}::0" for r in kept]
    (out / "design_set.json").write_text(
        json.dumps({"crops": kept}), encoding="utf-8")
    spent_bytes = (json.dumps({"crops": spent_ids}, indent=2) + "\n").encode()
    (out / "spent_set.json").write_bytes(spent_bytes)
    (out / "spent_set.sha256").write_text(
        hashlib.sha256(spent_bytes.replace(b"\r\n", b"\n")).hexdigest() + "\n",
        encoding="utf-8")

    preflight = {"counts": {"eligible": 100}, "eligible": eligible}
    (out / "preflight.json").write_text(json.dumps(preflight), encoding="utf-8")

    pool = [r for r in eligible if r["box_id"] not in set(spent_ids)]
    working = pool[:70]
    split = {"preflight_eligible_boxes": 100,
             "working": {"boxes": len(working), "images": len(working)},
             "held_back": {"boxes": len(pool) - len(working)}}
    (out / "split.json").write_text(json.dumps(split), encoding="utf-8")
    manifest = []
    for n, record in enumerate(working, 3):
        cid = f"c{n:04d}"
        manifest.append({"crop_id": cid, "file": f"staged/{cid}.jpg",
                         "width": 40 + n, "height": 30 + n,
                         "sha256": "0" * 64, "bytes": 1})
    (out / "manifest_working.jsonl").write_text(
        "\n".join(json.dumps(r) for r in manifest) + "\n", encoding="utf-8")
    for row in manifest:
        p = out / row["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (row["width"], row["height"]), (30, 90, 150)).save(p, quality=88)

    # definition doc: approved + the true arm-A hash of the fixture config
    rendered = stage.render_prompt(cfg, real["templates"], None)
    digest = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
    definition = repo / "docs" / "verification" / f"{CLASS}-definition.md"
    definition.parent.mkdir(parents=True)
    definition.write_text(
        f"# definition\n\nStatus: **approved** by the owner.\n\n"
        f"## Prompt hash (arm A)\n\n`{digest}`\n", encoding="utf-8")

    ctx = pipeline.resolve(CLASS, config=config_path)
    from dataclasses import replace
    ctx = replace(ctx, out_dir=out, dataset_dir=dataset,
                  definition_file=definition)
    return {"ctx": ctx, "out": out, "dataset": dataset, "digest": digest,
            "config": config_path}


# ------------------------------------------------------------------- prepare


def test_prepare_writes_locked_three_arm_artifacts(rig):
    prep = dry_run.prepare(rig["ctx"])
    out = rig["out"]
    assert (out / "dry_run_prep.json").is_file()
    prompts = json.loads((out / "prompts.json").read_text())
    assert set(prompts) >= {"arm_a", "arm_b", "arm_c"}
    assert prompts["arm_a"]["prompt_sha256"] == rig["digest"]
    assert len(prompts["arm_b"]["examples"]) == 2   # round(100 x 2.5%)
    assert len(prompts["arm_c"]["examples"]) == 5   # round(100 x 5%)
    for arm in ("arm_a", "arm_b", "arm_c"):
        raw = (out / prompts[arm]["file"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == prompts[arm]["prompt_sha256"]
    mapping = json.loads((out / "mapping_examples.json").read_text())
    assert "LOCAL ONLY" in mapping["note"]
    assert len(mapping["entries"]) == 5
    for entry in mapping["entries"]:
        staged = out / entry["staged"]
        assert staged.is_file()
        assert hashlib.sha256(staged.read_bytes()).hexdigest() == entry["sha256"]
        assert staged.name.startswith("x")          # opaque slot name
    # prep is label-free per crop: slots + tiles + box ids + counts only
    text = (out / "dry_run_prep.json").read_text()
    assert '"status"' not in text
    assert prep["examples"]["b_count"] == 2
    assert prep["examples"]["c_count"] == 5
    assert prep["sample"]["n_largest"] == 2         # round(100 x 2%)
    assert prep["sample"]["n_median"] == 2


def test_prepare_is_idempotent_and_refuses_drift(rig):
    dry_run.prepare(rig["ctx"])
    before = (rig["out"] / "prompts.json").read_bytes()
    dry_run.prepare(rig["ctx"])
    assert (rig["out"] / "prompts.json").read_bytes() == before
    # tamper with a prompt file -> re-prepare must refuse, not re-lock
    prompts = json.loads(before)
    p = rig["out"] / prompts["arm_b"]["file"]
    p.write_bytes(p.read_bytes() + b"drift")
    with pytest.raises(dry_run.DryRunError):
        dry_run.prepare(rig["ctx"])


def test_prepare_refuses_wrong_arm_a_lock(rig):
    definition = rig["ctx"].definition_file
    definition.write_text(
        definition.read_text().replace(rig["digest"], "f" * 64),
        encoding="utf-8")
    with pytest.raises(dry_run.DryRunError):
        dry_run.prepare(rig["ctx"])


def test_prepare_refuses_unapproved_definition(rig):
    definition = rig["ctx"].definition_file
    definition.write_text(
        definition.read_text().replace("**approved**", "draft"),
        encoding="utf-8")
    with pytest.raises(dry_run.DryRunError):
        dry_run.prepare(rig["ctx"])


def test_prepare_refuses_example_outside_spent_set(rig):
    design = json.loads((rig["out"] / "design_set.json").read_text())
    design["crops"][0]["image"] = "images/g/img050.jpg"  # eligible, not spent
    (rig["out"] / "design_set.json").write_text(json.dumps(design),
                                                encoding="utf-8")
    with pytest.raises(dry_run.DryRunError):
        dry_run.prepare(rig["ctx"])


# ------------------------------------------------------------- gate + measure


class FakeUsage:
    def __init__(self, prompt_tokens):
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = 20
        self.total_tokens = prompt_tokens + 20


class FakeResponse:
    def __init__(self, prompt_tokens):
        self.usage = FakeUsage(prompt_tokens)
        self.choices = [type("C", (), {
            "message": type("M", (), {"content": '{"verdict": "bad"}'})()})()]


class FakeClient:
    """Tokens grow with image count and crop area; overflow injectable."""

    def __init__(self, base=100, per_image=50, overflow=False):
        self.base = base
        self.per_image = per_image
        self.overflow = overflow
        self.requests = []
        self.chat = self
        self.completions = self

    def create(self, model, messages, **kw):
        content = messages[0]["content"]
        n_images = sum(1 for part in content if part["type"] == "image_url")
        self.requests.append({"n_images": n_images, **kw})
        tokens = self.base + self.per_image * n_images
        if self.overflow:
            tokens = 9000
        return FakeResponse(tokens)


def _answer_server_go(out, answer="yes"):
    spec = orch.GATES[dry_run.SERVER_GO_GATE]
    orch.ensure_gate(out, spec, CLASS, dry=False)
    gate_dir = out / orch.GATE_DIR / dry_run.SERVER_GO_GATE
    text = (gate_dir / "answers.txt").read_text()
    text = text.replace("\nAnswer:\n", f"\nAnswer: {answer}\n", 1)
    (gate_dir / "answers.txt").write_text(text, encoding="utf-8")
    return orch.read_gate(out, spec)


def test_measure_pauses_when_server_go_unanswered(rig, capsys):
    dry_run.prepare(rig["ctx"])
    rc = dry_run.measure(rig["ctx"], client=FakeClient())
    assert rc == orch.EXIT_GATE
    assert (rig["out"] / "dry_run.jsonl").exists() is False
    assert "PAUSED" in capsys.readouterr().out


def test_measure_refuses_declined_go(rig):
    dry_run.prepare(rig["ctx"])
    _answer_server_go(rig["out"], "no")
    rc = dry_run.measure(rig["ctx"], client=FakeClient())
    assert rc == 1
    assert not (rig["out"] / "dry_run.jsonl").exists()


def test_measure_sends_three_arms_and_writes_summary(rig):
    dry_run.prepare(rig["ctx"])
    read = _answer_server_go(rig["out"])
    assert read.status == "answered" and read.elected is True
    client = FakeClient()
    rc = dry_run.measure(rig["ctx"], client=client, server_window=8192)
    assert rc == 0
    rows = [json.loads(line) for line in
            (rig["out"] / "dry_run.jsonl").read_text().splitlines()]
    prep = json.loads((rig["out"] / "dry_run_prep.json").read_text())
    n_crops = len(prep["sample"]["crop_ids"])
    assert len(rows) == n_crops * 3
    assert {r["arm"] for r in rows} == {"arm-a", "arm-b", "arm-c"}
    assert all(r["fits_context"] for r in rows)
    assert all(r["image_max_side"] == 0 for r in rows)      # native policy
    assert all(r["temperature"] == 0.1 for r in rows)
    # arm B carries 1 crop + 2 examples; arm C 1 + 5; arm A just the crop
    by_arm = {a: [r for r in rows if r["arm"] == a]
              for a in ("arm-a", "arm-b", "arm-c")}
    assert {r["n_images"] for r in by_arm["arm-a"]} == {1}
    assert {r["n_images"] for r in by_arm["arm-b"]} == {3}
    assert {r["n_images"] for r in by_arm["arm-c"]} == {6}
    summary = json.loads((rig["out"] / "dry_run_summary.json").read_text())
    assert summary["downscale_policy"]["max_side"] == 0
    assert summary["context_window"] == 8192
    assert "5 percentage points" in summary["c_arm_decision_rule"]
    assert summary["examples"]["b_count"] == 2
    assert summary["examples"]["c_count"] == 5
    assert summary["examples"]["b_overhead_avg"] == 100.0  # 2 x 50
    assert summary["examples"]["c_overhead_avg"] == 150.0  # 3 x 50
    # resume: second invocation sends nothing new
    again = FakeClient()
    assert dry_run.measure(rig["ctx"], client=again, server_window=8192) == 0
    assert again.requests == []


def test_measure_overflow_is_fatal_and_logged(rig):
    dry_run.prepare(rig["ctx"])
    _answer_server_go(rig["out"])
    rc = dry_run.measure(rig["ctx"], client=FakeClient(overflow=True),
                        server_window=8192)
    assert rc == 1
    rows = [json.loads(line) for line in
            (rig["out"] / "dry_run.jsonl").read_text().splitlines()]
    assert rows and rows[0]["fits_context"] is False
    assert not (rig["out"] / "dry_run_summary.json").exists()


def test_measure_refuses_mixed_downscale_policy_on_resume(rig):
    dry_run.prepare(rig["ctx"])
    _answer_server_go(rig["out"])
    assert dry_run.measure(rig["ctx"], client=FakeClient(),
                           server_window=8192) == 0
    with pytest.raises(dry_run.DryRunError):
        dry_run.measure(rig["ctx"], client=FakeClient(), max_side=1024,
                        server_window=8192)


def test_measure_refuses_window_mismatch(rig):
    dry_run.prepare(rig["ctx"])
    _answer_server_go(rig["out"])
    with pytest.raises(dry_run.DryRunError):
        dry_run.measure(rig["ctx"], client=FakeClient(), server_window=4096)
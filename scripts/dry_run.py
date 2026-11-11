#!/usr/bin/env python3
"""Confirmation dry run + token measurement, three arms (ticket 08).

Consumes the committed ticket-04/05/07 artifacts (preflight.json, spent_set.json
+ sha256 lock, split.json, manifest_working.jsonl, design_set.json) — never
re-derives eligibility. Sizes are percentages of the eligible pool
(CONFIRMATION-PLAN.md §2): sample ~2% largest + ~2% median, examples B ~2.5%
(half good / half bad) and C ~5%, drawn from the kept design set.

  --prepare-only   render + hash-lock arms A/B/C, stage the example bytes,
                   write dry_run_prep.json. No server, no GPU, no sends.
  (default)        prepare, then pause at the owner's server-go gate
                   (gates/03-server-go). Only an answered "yes" starts sends:
                   the sample through all three arms, real usage.prompt_tokens
                   per request to dry_run.jsonl, summary to dry_run_summary.json.

Fail-closed: the arm-A render must equal the hash locked in the approved
definition doc; any prompt/example/manifest drift refuses; any request over the
8192-token window logs its row and stops FATAL (no summary, never a silent
truncation). The downscale policy (default native bytes, --max-side 0) is
recorded per row and in the summary, and must stay identical across resumes.

Sends run only under the ticket-02 wrapper, which releases the GPUs on every
exit path:

  python scripts/run_safety.py run --out-dir reports/confirmation/<class> \
      --manage-server -- python scripts/dry_run.py --class <class>
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path

import httpx
from PIL import Image
from openai import OpenAI

import orchestrator as orch
import pipeline
import run_safety as safety
import stage
import stage_split
from preflight import IntegrityError, assert_outside_dataset

SAMPLE_PCT = 2.0
EXAMPLE_B_PCT = 2.5
EXAMPLE_C_PCT = 5.0
MAX_TOKENS = 512
DEFAULT_WINDOW = 8192
TEMPERATURE = 0.1
SERVER_GO_GATE = "03-server-go"
ARMS = ("arm-a", "arm-b", "arm-c")
ARM_KEYS = {"arm-a": "arm_a", "arm-b": "arm_b", "arm-c": "arm_c"}

C_ARM_DECISION_RULE = (
    "C carries forward only if, at its own FA <= 1% dial, it reduces touches "
    "by >= 5 percentage points vs B (CONFIRMATION-PLAN.md section 4, "
    "pre-registered; ticket 11 applies this verbatim)."
)


class DryRunError(RuntimeError):
    """Fail-closed: the dry run cannot proceed safely."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DryRunError(message)


# ------------------------------------------------------------- percentage math


def sample_size(eligible: int, pct: float) -> int:
    return round(eligible * pct / 100.0)


def example_counts(eligible: int) -> tuple[int, int]:
    return sample_size(eligible, EXAMPLE_B_PCT), sample_size(eligible, EXAMPLE_C_PCT)


def select_samples(entries: list[dict], n_largest: int, n_median: int) -> list[dict]:
    """Largest by area + a window around the median, deduplicated.

    Ties break on crop_id, so the sample is identical on every checkout.
    """
    desc = sorted(entries, key=lambda e: (-(e["width"] * e["height"]), e["crop_id"]))
    asc = sorted(entries, key=lambda e: (e["width"] * e["height"], e["crop_id"]))
    start = max(0, len(asc) // 2 - 1)
    window = asc[start:start + n_median]
    seen: set[str] = set()
    selected = []
    for e in desc[:n_largest] + window:
        if e["crop_id"] not in seen:
            seen.add(e["crop_id"])
            selected.append(e)
    return selected


def select_examples(kept: list[dict], statuses: dict[str, str],
                    n_b: int, n_c: int) -> tuple[list[dict], list[str]]:
    """Good-first slots x01..; B half good/half bad; C nests B, adding bad.

    The kept design set bounds what exists: with only a few good crops, C's
    extra slots are all bad (the confusion direction the plan cares about).
    """
    good: list[dict] = []
    bad: list[dict] = []
    for record in sorted(kept, key=lambda r: r["tile"]):
        box_id = f"{record['image']}::{record['box_index']}"
        status = statuses.get(box_id)
        require(status in ("good", "bad"),
                f"design tile {record['tile']} has no good/bad status: {status!r}")
        entry = {**record, "box_id": box_id, "status": status}
        (good if status == "good" else bad).append(entry)

    b_good, b_bad = n_b // 2, n_b - n_b // 2
    c_good = min(len(good), 2 * b_good)
    c_bad = n_c - c_good
    require(len(good) >= b_good and len(bad) >= b_bad,
            f"kept set too small for B: need {b_good} good + {b_bad} bad, "
            f"have {len(good)} good + {len(bad)} bad")
    require(n_c >= n_b and c_good >= b_good and c_bad >= b_bad
            and c_good <= len(good) and c_bad <= len(bad),
            f"kept set too small for C: need {c_good} good + {c_bad} bad, "
            f"have {len(good)} good + {len(bad)} bad")

    chosen = good[:c_good] + bad[:c_bad]
    entries = [{"slot": f"x{i:02d}", **r} for i, r in enumerate(chosen, 1)]
    b_slots = sorted(
        [f"x{i:02d}" for i in range(1, b_good + 1)]
        + [f"x{c_good + j:02d}" for j in range(1, b_bad + 1)]
    )
    return entries, b_slots


# ------------------------------------------------------------ window / images


def fits_window(prompt_tokens: int, max_tokens: int, window: int) -> bool:
    return prompt_tokens + max_tokens <= window


def encode_image(path: Path, max_side: int = 0):
    """max_side=0 sends the file's raw bytes; >0 caps the long side and re-encodes."""
    path = Path(path)
    with Image.open(path) as img:
        original = img.size
        if max_side <= 0:
            raw = path.read_bytes()
            return (base64.b64encode(raw).decode("utf-8"), original, original,
                    {"downscaled": False, "reencoded": False})
        img = img.convert("RGB")
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        sent = img.size
        return (base64.b64encode(buf.getvalue()).decode("utf-8"), original, sent,
                {"downscaled": original != sent, "reencoded": True})


def image_part(b64: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def build_content(arm: str, prompt_text: str, crop_b64: str,
                  example_b64: dict[str, str], slots: list[str]) -> list[dict]:
    if arm == "arm-a":
        return [image_part(crop_b64), {"type": "text", "text": prompt_text}]
    content = [{"type": "text", "text": prompt_text}]
    for slot in slots:
        content.append({"type": "text", "text": f"Example {slot}:"})
        content.append(image_part(example_b64[slot]))
    content.append({"type": "text", "text": "Crop to judge:"})
    content.append(image_part(crop_b64))
    return content


# -------------------------------------------------------------------- prepare


def locked_arm_a_hash(definition_file: Path) -> str:
    text = Path(definition_file).read_text(encoding="utf-8")
    require("approved" in text.lower(),
            f"definition is not approved: {definition_file}")
    matches = re.findall(r"`([0-9a-f]{64})`", text)
    require(bool(matches), f"no arm-A prompt hash locked in {definition_file}")
    return matches[0]


def load_manifest(out: Path) -> list[dict]:
    path = Path(out) / "manifest_working.jsonl"
    require(path.is_file(), f"missing staged manifest: {path}; run ticket 07 first")
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


PROMPT_FILES = {
    "arm_a": "prompts/arm-a-definition-only.txt",
    "arm_b": "prompts/arm-b-definition-plus-examples.txt",
    "arm_c": "prompts/arm-c-definition-plus-more-examples.txt",
}
PROMPT_NAMES = {
    "arm_a": "definition_only",
    "arm_b": "definition_plus_examples",
    "arm_c": "definition_plus_more_examples",
}


def prepare(ctx) -> dict:
    """Render + lock the three arms and the example sets; idempotent, drift-refusing."""
    out = ctx.out_dir
    assert_outside_dataset(out, ctx.dataset_dir)
    split_path = out / "split.json"
    require(split_path.is_file(),
            f"missing {split_path}; run ticket 07 (stage_split) first")
    split = json.loads(split_path.read_text(encoding="utf-8"))
    try:
        pf, spent, spent_sha = stage_split.load_inputs(out)
    except IntegrityError as exc:
        raise DryRunError(str(exc)) from exc
    if split.get("spent_set_sha256"):
        require(split["spent_set_sha256"] == spent_sha,
                "split.json spent-set lock differs from spent_set.json")
    eligible = pf["counts"]["eligible"]
    require(split.get("preflight_eligible_boxes") == eligible,
            "split.json preflight count differs from preflight.json")
    manifest = load_manifest(out)
    require(len(manifest) == split["working"]["boxes"],
            f"manifest has {len(manifest)} rows, split says {split['working']['boxes']}")

    n = sample_size(eligible, SAMPLE_PCT)
    sample = select_samples(manifest, n, n)
    require(bool(sample), "the dry-run sample is empty")

    status_by_id = {r["box_id"]: r["status"] for r in pf["eligible"]}
    crop_by_id = {r["box_id"]: r["crop"] for r in pf["eligible"]}
    design_path = out / "design_set.json"
    require(design_path.is_file(), f"missing kept design set: {design_path}")
    kept = json.loads(design_path.read_text(encoding="utf-8"))["crops"]
    display = ctx.cfg["display_name"].strip().lower()
    for record in kept:
        box_id = f"{record['image']}::{record['box_index']}"
        require(box_id in spent,
                f"design tile {record['tile']} is not in the spent set: {box_id}")
        status = status_by_id.get(box_id)
        require(status in ("good", "bad"),
                f"design tile {record['tile']} has no eligible good/bad status")
        reason = record.get("reason", "").strip().lower()
        require((status == "good") == (reason == display),
                f"design tile {record['tile']}: reason {record.get('reason')!r} "
                f"disagrees with status {status!r}")

    n_b, n_c = example_counts(eligible)
    entries, b_slots = select_examples(kept, status_by_id, n_b, n_c)
    for entry in entries:
        entry["source_crop"] = crop_by_id[entry["box_id"]]
        entry["staged"] = f"examples/{entry['slot']}.jpg"
        source = ctx.dataset_dir / entry["source_crop"]
        require(source.is_file(), f"missing example source crop: {source}")
        entry["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    by_slot = {e["slot"]: e for e in entries}

    templates = ctx.config["templates"]
    b_examples = [{"slot": s, "status": by_slot[s]["status"]} for s in b_slots]
    c_examples = [{"slot": e["slot"], "status": e["status"]} for e in entries]
    texts = {
        "arm_a": stage.render_prompt(ctx.cfg, templates, None),
        "arm_b": stage.render_prompt(ctx.cfg, templates, b_examples),
        "arm_c": stage.render_prompt(ctx.cfg, templates, c_examples),
    }
    hashes = {k: hashlib.sha256(t.encode("utf-8")).hexdigest()
              for k, t in texts.items()}
    locked = locked_arm_a_hash(ctx.definition_file)
    require(hashes["arm_a"] == locked,
            f"arm A renders to {hashes['arm_a']} but the approved definition "
            f"locks {locked}; definition/config drift — refusing to proceed")

    prompts_payload = {
        "generated_by": "scripts/dry_run.py",
        "class": ctx.class_name,
        "definition": ctx.cfg.get(
            "definition_file", f"docs/verification/{ctx.class_name}-definition.md"),
        "template_source": "configs/classes.yaml",
    }
    for key in PROMPT_FILES:
        if key == "arm_a":
            ex = []
        elif key == "arm_b":
            ex = [{"slot": e["slot"], "sha256": by_slot[e["slot"]]["sha256"]}
                  for e in b_examples]
        else:
            ex = [{"slot": e["slot"], "sha256": e["sha256"]} for e in entries]
        prompts_payload[key] = {
            "name": PROMPT_NAMES[key], "file": PROMPT_FILES[key],
            "prompt_sha256": hashes[key], "examples": ex,
        }
    mapping_payload = {
        "generated_by": "scripts/dry_run.py",
        "note": "LOCAL ONLY. Never send this file to the inference server.",
        "entries": [
            {"slot": e["slot"], "tile": e["tile"], "box_id": e["box_id"],
             "image": e["image"], "box_index": e["box_index"],
             "status": e["status"], "source_crop": e["source_crop"],
             "staged": e["staged"], "sha256": e["sha256"]}
            for e in entries
        ],
    }
    prep_payload = {
        "generated_by": "scripts/dry_run.py",
        "class": ctx.class_name,
        "eligible_pool": eligible,
        "working_boxes": split["working"]["boxes"],
        "sample": {
            "pct": SAMPLE_PCT,
            "n_largest": n,
            "n_median": n,
            "arithmetic": (f"round({eligible} x {SAMPLE_PCT}%) = {n} largest "
                           f"+ {n} median, deduplicated"),
            "crop_ids": [e["crop_id"] for e in sample],
        },
        "examples": {
            "b_pct": EXAMPLE_B_PCT, "c_pct": EXAMPLE_C_PCT,
            "b_count": n_b, "c_count": n_c,
            "good_count": sum(1 for e in entries if e["status"] == "good"),
            "bad_count": sum(1 for e in entries if e["status"] == "bad"),
            "b_slots": b_slots,
            "c_slots": [e["slot"] for e in entries],
            "tiles": [e["tile"] for e in entries],
            "box_ids": [e["box_id"] for e in entries],
        },
        "prompt_sha256": hashes,
        "spent_set_sha256": spent_sha,
        "initial_image_policy": {"max_side": 0, "native": True},
    }

    prep_path = out / "dry_run_prep.json"
    if prep_path.exists():
        existing = json.loads(prep_path.read_text(encoding="utf-8"))
        require(existing == prep_payload,
                "dry-run prep drift: committed inputs changed since prepare; "
                "refusing to re-lock. Quarantine the prep artifacts first.")
        recorded = json.loads((out / "prompts.json").read_text(encoding="utf-8"))
        require(recorded == prompts_payload, "prompts.json drift since prepare")
        for key in PROMPT_FILES:
            path = out / PROMPT_FILES[key]
            require(path.is_file(), f"missing locked prompt file: {path}")
            require(hashlib.sha256(path.read_bytes()).hexdigest() == hashes[key],
                    f"{key} prompt file drift since prepare")
        recorded_mapping = json.loads(
            (out / "mapping_examples.json").read_text(encoding="utf-8"))
        require(recorded_mapping == mapping_payload,
                "mapping_examples.json drift since prepare")
        for e in entries:
            staged = out / e["staged"]
            require(staged.is_file()
                    and hashlib.sha256(staged.read_bytes()).hexdigest() == e["sha256"],
                    f"staged example drift: {staged}")
        return existing

    for key in PROMPT_FILES:
        stage.write_text(out / PROMPT_FILES[key], texts[key])
    for e in entries:
        digest, _ = stage.stage_file(ctx.dataset_dir / e["source_crop"],
                                     out / e["staged"])
        require(digest == e["sha256"], f"example staging hash mismatch: {e['slot']}")
    stage.write_json(out / "prompts.json", prompts_payload)
    stage.write_json(out / "mapping_examples.json", mapping_payload)
    stage.write_json(out / "dry_run_prep.json", prep_payload)
    return prep_payload


# -------------------------------------------------------------- gate + measure


def check_server_go(out: Path, class_name: str) -> int:
    """The owner's disk gate must say yes before any server lifecycle begins."""
    spec = orch.GATES[SERVER_GO_GATE]
    orch.ensure_gate(out, spec, class_name, dry=False)
    read = orch.read_gate(out, spec)
    if read.status == "answered" and read.elected:
        return 0
    if read.status == "answered":
        print(f"FATAL: gate {SERVER_GO_GATE} was declined; the server must not start.")
        return 1
    gate_dir = orch.gate_dir_for(out, SERVER_GO_GATE)
    print(f"PAUSED at gate {SERVER_GO_GATE} (ticket 08): {read.detail}")
    print(f"  Fill in: {gate_dir / 'answers.txt'}")
    print("  Then re-run this command (or orchestrator resume).")
    return orch.EXIT_GATE


def load_prompt_texts(out: Path) -> tuple[dict, dict, dict]:
    """The three arm texts + lock records; every hash over raw bytes.

    Each prompt file must match prompts.json AND dry_run_prep.json, so the
    send path can never drift from what ticket 08 locked.
    """
    prep = json.loads((out / "dry_run_prep.json").read_text(encoding="utf-8"))
    prompts = json.loads((out / "prompts.json").read_text(encoding="utf-8"))
    texts = {}
    for arm in ARMS:
        key = ARM_KEYS[arm]
        path = out / prompts[key]["file"]
        require(path.is_file(), f"missing prompt file: {path}")
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        require(sha == prompts[key]["prompt_sha256"] == prep["prompt_sha256"][key],
                f"{arm} prompt hash drift")
        texts[arm] = raw.decode("utf-8")
    return texts, prompts, prep


def load_locked_examples(out: Path, prompts: dict, prep: dict,
                         max_side: int = 0):
    """B/C example images with every lock verified: slots against the prep,
    image hashes against prompts.json, staged bytes against the mapping.

    Returns (b64_by_slot, downscaled_slots, b_slots, c_slots).
    """
    mapping = json.loads(
        (out / "mapping_examples.json").read_text(encoding="utf-8"))["entries"]
    by_slot = {e["slot"]: e for e in mapping}
    b_slots = prep["examples"]["b_slots"]
    c_slots = prep["examples"]["c_slots"]
    require([e["slot"] for e in mapping] == c_slots, "mapping/prep slot drift")
    for arm, slots in (("arm-b", b_slots), ("arm-c", c_slots)):
        recorded = prompts[ARM_KEYS[arm]]["examples"]
        require([r["slot"] for r in recorded] == slots,
                f"{arm} example slots differ from the locked prep")
        for r in recorded:
            require(r["sha256"] == by_slot[r["slot"]]["sha256"],
                    f"{arm} example image hash drift: {r['slot']}")

    example_b64: dict[str, str] = {}
    example_downscaled: list[str] = []
    for slot in c_slots:
        path = out / by_slot[slot]["staged"]
        require(path.is_file(), f"missing staged example: {path}")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == by_slot[slot]["sha256"],
                f"staged example bytes drift: {path}")
        b64, original, sent, meta = encode_image(path, max_side)
        example_b64[slot] = b64
        if meta["downscaled"]:
            example_downscaled.append(slot)
            print(f"  example {slot} downscaled {original} -> {sent}")
    return example_b64, example_downscaled, b_slots, c_slots


def run_inference(client, content: list[dict]) -> dict:
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=client.model_name,
        messages=[{"role": "user", "content": content}],
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
        response_format={"type": "json_object"},
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    dt = time.perf_counter() - t0
    usage = resp.usage
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
        "latency_s": round(dt, 4),
        "raw": resp.choices[0].message.content,
    }


def _real_client(ctx, server_window: int):
    runtime = ctx.config["runtime"]
    base_url = runtime["server_url"]
    # trust_env=False: a bare "::1" in NO_PROXY breaks this httpx version
    resp = httpx.get(f"{base_url}/models", timeout=30, trust_env=False)
    resp.raise_for_status()
    models = resp.json()["data"]
    match = [m for m in models if m.get("id") == runtime["model"]]
    require(bool(match),
            f"server does not serve {runtime['model']}: {[m.get('id') for m in models]}")
    live_window = match[0].get("max_model_len")
    require(live_window == server_window,
            f"server max_model_len={live_window}, expected {server_window}; "
            "launch with MAXLEN=8192 (QUICKSTART section 2)")
    client = OpenAI(base_url=base_url, api_key="not-needed",
                    http_client=httpx.Client(trust_env=False, timeout=180))
    client.model_name = runtime["model"]
    return client


def measure(ctx, client=None, max_side: int = 0,
            server_window: int = DEFAULT_WINDOW) -> int:
    out = ctx.out_dir
    require(server_window == DEFAULT_WINDOW,
            f"the confirmation window is {DEFAULT_WINDOW} (plan section 8); "
            f"got {server_window}")
    rc = check_server_go(out, ctx.class_name)
    if rc != 0:
        return rc

    texts, prompts, prep = load_prompt_texts(out)

    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    manifest = load_manifest(out)
    require(len(manifest) == split["working"]["boxes"],
            "manifest/split count drift since prepare")
    sample = select_samples(manifest, prep["sample"]["n_largest"],
                            prep["sample"]["n_median"])
    require([e["crop_id"] for e in sample] == prep["sample"]["crop_ids"],
            "sample re-derivation differs from the locked prep; staging drifted")

    example_b64, example_downscaled, b_slots, c_slots = load_locked_examples(
        out, prompts, prep, max_side)

    log_path = out / "dry_run.jsonl"
    rows = safety.read_log(log_path)
    done, earliest, duplicates = safety.completed_pairs(rows)
    require(not duplicates,
            f"{len(duplicates)} duplicate (crop, arm) rows in {log_path}; "
            "run scripts/run_safety.py dedupe first")
    unknown = sorted({r["crop_id"] for r in rows}
                     - {e["crop_id"] for e in sample})
    require(not unknown,
            f"log holds crops outside the locked sample: {unknown[:5]}; "
            "quarantine the log")
    if rows:
        mixed = sorted({r.get("image_max_side") for r in rows} - {max_side})
        require(not mixed,
                f"log holds rows with image_max_side {mixed}, invoked with "
                f"{max_side}; the downscale policy must be identical across "
                "resumes. Quarantine the log to change policy.")
        print(f"Resuming: {len(done)} requests already logged")

    if client is None:
        client = _real_client(ctx, server_window)
    elif not hasattr(client, "model_name"):
        client.model_name = "fake"

    slots_for = {"arm-a": [], "arm-b": b_slots, "arm-c": c_slots}
    results = list(earliest)
    n_requests = 0
    for i, e in enumerate(sample):
        crop_path = out / e["file"]
        require(crop_path.is_file(), f"missing staged crop: {crop_path}")
        b64, original, sent, meta = encode_image(crop_path, max_side)
        if meta["downscaled"]:
            print(f"  {e['crop_id']} downscaled {original} -> {sent}")
        for arm in ARMS:
            if (e["crop_id"], arm) in done:
                continue
            content = build_content(arm, texts[arm], b64, example_b64,
                                    slots_for[arm])
            try:
                info = run_inference(client, content)
            except Exception as exc:
                print(f"FATAL: request failed for {e['crop_id']} {arm}: "
                      f"{type(exc).__name__}: {exc}", file=sys.stderr)
                print("Dry run stopped; fix the cause and rerun "
                      "(completed pairs are skipped).", file=sys.stderr)
                return 1
            fits = fits_window(info["prompt_tokens"], MAX_TOKENS, server_window)
            row = {
                "crop_id": e["crop_id"], "file": e["file"],
                "width": e["width"], "height": e["height"],
                "area": e["width"] * e["height"],
                "arm": arm, "prompt_sha256": prompts[ARM_KEYS[arm]]["prompt_sha256"],
                "n_images": 1 + len(slots_for[arm]),
                "original_size": list(original), "sent_size": list(sent),
                "downscaled": meta["downscaled"], "reencoded": meta["reencoded"],
                "image_max_side": max_side,
                "prompt_tokens": info["prompt_tokens"],
                "completion_tokens": info["completion_tokens"],
                "total_tokens": info["total_tokens"],
                "latency_s": info["latency_s"],
                "max_model_len": server_window, "max_tokens": MAX_TOKENS,
                "temperature": TEMPERATURE, "fits_context": fits,
                "raw": info["raw"],
            }
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")
            results.append(row)
            done.add((e["crop_id"], arm))
            n_requests += 1
            print(f"  {i + 1}/{len(sample)} {e['crop_id']} {arm}: "
                  f"prompt={info['prompt_tokens']} "
                  f"completion={info['completion_tokens']} "
                  f"latency={info['latency_s']}s "
                  f"{'fits' if fits else 'EXCEEDS CONTEXT'}")
            if not fits:
                print(f"FATAL: {arm} exceeds the {server_window}-token window "
                      f"(prompt {info['prompt_tokens']} + max_tokens "
                      f"{MAX_TOKENS}). Stopping; no summary written. Decide the "
                      "downscale policy, quarantine this log, and re-run.",
                      file=sys.stderr)
                return 1

    by_arm = {a: [r for r in results if r["arm"] == a] for a in ARMS}
    require(all(by_arm[a] for a in ARMS), "an arm has no completed rows")
    summary = {
        "context_window": server_window, "max_tokens": MAX_TOKENS,
        "temperature": TEMPERATURE,
        "working_boxes": split["working"]["boxes"],
        "requests_this_invocation": n_requests,
        "prompt_sha256": prep["prompt_sha256"],
        "sample": prep["sample"],
        "arms": {},
    }
    print("\n=== SUMMARY ===")
    for arm in ARMS:
        arm_rows = by_arm[arm]
        pt = [r["prompt_tokens"] for r in arm_rows]
        lat = [r["latency_s"] for r in arm_rows]
        s = {
            "n": len(arm_rows),
            "prompt_tokens_max": max(pt),
            "prompt_tokens_avg": round(sum(pt) / len(pt), 1),
            "latency_avg_s": round(sum(lat) / len(lat), 2),
            "latency_max_s": max(lat),
            "all_fit": all(r["fits_context"] for r in arm_rows),
            "any_downscaled": any(r["downscaled"] for r in arm_rows),
        }
        summary["arms"][arm] = s
        print(f"{arm}: n={s['n']} prompt_tokens max={s['prompt_tokens_max']} "
              f"avg={s['prompt_tokens_avg']} latency avg={s['latency_avg_s']}s "
              f"max={s['latency_max_s']}s all_fit={s['all_fit']} "
              f"downscaled={s['any_downscaled']}")

    pt_by_pair = {(r["crop_id"], r["arm"]): r["prompt_tokens"] for r in results}
    crops = [e["crop_id"] for e in sample]
    b_deltas = [pt_by_pair[(c, "arm-b")] - pt_by_pair[(c, "arm-a")] for c in crops]
    c_deltas = [pt_by_pair[(c, "arm-c")] - pt_by_pair[(c, "arm-b")] for c in crops]
    summary["examples"] = {
        "b_count": prep["examples"]["b_count"],
        "c_count": prep["examples"]["c_count"],
        "b_overhead_avg": round(sum(b_deltas) / len(b_deltas), 1),
        "c_overhead_avg": round(sum(c_deltas) / len(c_deltas), 1),
        "downscaled_slots": example_downscaled,
    }
    print(f"examples: B={summary['examples']['b_count']} "
          f"(+{summary['examples']['b_overhead_avg']} tokens vs A), "
          f"C={summary['examples']['c_count']} "
          f"(+{summary['examples']['c_overhead_avg']} tokens vs B)")
    summary["downscale_policy"] = {
        "max_side": max_side,
        "native": max_side == 0,
        "applies_to": ("every later confirmation run for this class "
                       "(discovery, measurement, rounds, sealed)"),
        "decided_from": ("dry_run.jsonl real usage.prompt_tokens on the largest "
                         "+ median working sample, all three arms"),
    }
    summary["c_arm_decision_rule"] = C_ARM_DECISION_RULE
    all_lat = [r["latency_s"] for r in results]
    avg_lat = sum(all_lat) / len(all_lat)
    max_lat = max(all_lat)
    total = split["working"]["boxes"] * len(ARMS)
    summary["full_run"] = {
        "requests": total,
        "arms": list(ARMS),
        "avg_latency_s": round(avg_lat, 2),
        "est_wall_clock_avg_s": round(total * avg_lat),
        "est_wall_clock_max_s": round(total * max_lat),
    }
    print(f"Full run: {total} requests ({split['working']['boxes']} working "
          f"crops x {len(ARMS)} arms); estimated ~{total * avg_lat / 60:.1f} min "
          f"at avg latency, worst case ~{total * max_lat / 60:.1f} min")
    stage.write_json(out / "dry_run_summary.json", summary)
    print(f"\nLog: {log_path}\nSummary: {out / 'dry_run_summary.json'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--prepare-only", action="store_true",
                    help="render + lock prompts/examples; no server, no sends")
    ap.add_argument("--max-side", type=int, default=0,
                    help="downscale cap in px (0 = native bytes, the default)")
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    try:
        prep = prepare(ctx)
        if args.prepare_only:
            print(f"Prepared {ctx.class_name}: "
                  f"sample {len(prep['sample']['crop_ids'])} crops "
                  f"({prep['sample']['arithmetic']}), "
                  f"B {prep['examples']['b_count']} / "
                  f"C {prep['examples']['c_count']} examples")
            print(f"  {ctx.out_dir / 'dry_run_prep.json'}")
            return 0
        return measure(ctx, max_side=args.max_side)
    except (DryRunError, IntegrityError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
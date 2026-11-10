#!/usr/bin/env python3
"""Ticket 09: send the sealed 274 once — arm B only, unchanged prompt.

Reuses the ticket-07 runner machinery (prompt/example hash verification, image
encoding, retries, per-row metadata). The held-back manifest is label-free; the
label join happens locally afterwards in score_sealed.py. The dial is NOT
applied here — replies are stored raw; scoring applies exactly the threshold
recorded in scores.json -> carry_forward_dial.

The box opens once: a complete sealed_run.json makes this script refuse to run
again. An incomplete opening may be resumed (missing pairs only).
"""
import argparse
import json
import sys

import pipeline
from run_phase0 import (
    load_examples,
    run_pass,
    sha256_bytes,
    verify_prompts,
)


def load_held_manifest(ctx):
    base = ctx.out_dir
    manifest_held = base / "manifest_held_back.jsonl"
    opened = json.loads((base / "box_opened.json").read_text())
    held_boxes = opened["held_back_boxes"]
    entries = [json.loads(line) for line in manifest_held.read_text().splitlines()
               if line.strip()]
    if len(entries) != held_boxes:
        sys.exit(f"FATAL: held-back manifest has {len(entries)} entries, expected {held_boxes}")
    if sha256_bytes(manifest_held.read_bytes()) != opened["manifest_sha256"]:
        sys.exit("FATAL: held-back manifest hash differs from box_opened.json")
    ids = [e["crop_id"] for e in entries]
    if len(set(ids)) != len(ids):
        sys.exit("FATAL: duplicate crop_id in held-back manifest")
    for e in entries:
        if not e["file"].startswith("staged_held/"):
            sys.exit(f"FATAL: manifest file outside staged_held/: {e['file']}")
    split = json.loads((base / "split.json").read_text())
    if split["held_back"]["boxes"] != held_boxes:
        sys.exit(f"FATAL: split.json held-back count differs from {held_boxes}")
    return entries, opened


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    base = ctx.out_dir
    sealed_run = base / "sealed_run.json"
    scores_path = base / "scores.json"

    if sealed_run.exists():
        meta = json.loads(sealed_run.read_text())
        if not meta.get("missing_pairs"):
            sys.exit("FATAL: sealed_run.json records a complete opening — the sealed box "
                     "opens once. Refusing to re-send.")
        print(f"Resuming the single incomplete opening: {len(meta['missing_pairs'])} "
              f"missing pairs will be retried; nothing already logged is re-sent.")

    entries, opened = load_held_manifest(ctx)
    print(f"Held-back manifest: {len(entries)} crops; box opened {opened['opened_at']}")

    scores = json.loads(scores_path.read_text())
    dial = scores["carry_forward_dial"]
    if dial["arm"] != "arm-b" or dial["column"] != "twins-allowed":
        sys.exit(f"FATAL: carry-forward dial is not arm-b twins-allowed: {dial}")
    print(f"Fixed dial from scores.json (applied at scoring, unchanged): "
          f"arm={dial['arm']} column={dial['column']} t={dial['threshold']} "
          f"-> {dial['classification']}")

    measurement = json.loads((base / "measurement_run.json").read_text())
    if sha256_bytes(ctx.decision_bar.read_bytes()) != measurement["decision_bar"]["sha256"]:
        sys.exit("FATAL: decision bar file changed since the measurement run")

    prompts, prompts_meta = verify_prompts(ctx, ("arm-b",))
    if prompts["arm-b"][1] != measurement["prompt_sha256"]["arm-b"]:
        sys.exit("FATAL: arm-B prompt differs from the measurement run — the sealed box "
                 "must be opened with the unchanged prompt")
    print(f"Arm-B prompt matches the measurement run: {prompts['arm-b'][1]}")
    examples = load_examples(ctx, prompts_meta)

    out = base / "raw_sealed.jsonl"
    failures = base / "failures_sealed.jsonl"
    rc = run_pass(ctx, "sealed", ("arm-b",), out, failures, entries, prompts, prompts_meta,
                  examples, seed_discovery=False)

    meta = json.loads(sealed_run.read_text())
    meta["ticket"] = "09-open-the-sealed-box"
    meta["scope"] = "held-back (sealed) set only; arm B; the box opens once"
    meta.pop("working_boxes", None)
    meta.pop("held_back_boxes_never_read", None)
    meta["sealed_boxes"] = len(entries)
    meta["box_opened"] = opened
    meta["carry_forward_dial"] = dial
    meta["measurement_prompt_sha256_arm_b"] = measurement["prompt_sha256"]["arm-b"]
    meta["held_back_manifest_sha256"] = sha256_bytes((base / "manifest_held_back.jsonl").read_bytes())
    meta["scores_sha256"] = sha256_bytes(scores_path.read_bytes())
    sealed_run.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Sealed run metadata updated: {sealed_run}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
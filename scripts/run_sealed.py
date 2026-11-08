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
import json
import sys

from run_phase0 import (
    BASE,
    DECISION_BAR,
    SPLIT,
    load_examples,
    run_pass,
    sha256_bytes,
    verify_prompts,
)

MANIFEST_HELD = BASE / "manifest_held_back.jsonl"
BOX_OPENED = BASE / "box_opened.json"
OUT = BASE / "raw_sealed.jsonl"
FAILURES = BASE / "failures_sealed.jsonl"
SEALED_RUN = BASE / "sealed_run.json"
SCORES = BASE / "scores.json"
MEASUREMENT_RUN = BASE / "measurement_run.json"
HELD_BOXES = 274


def load_held_manifest():
    opened = json.loads(BOX_OPENED.read_text())
    entries = [json.loads(line) for line in MANIFEST_HELD.read_text().splitlines()
               if line.strip()]
    if len(entries) != HELD_BOXES:
        sys.exit(f"FATAL: held-back manifest has {len(entries)} entries, expected {HELD_BOXES}")
    if sha256_bytes(MANIFEST_HELD.read_bytes()) != opened["manifest_sha256"]:
        sys.exit("FATAL: held-back manifest hash differs from box_opened.json")
    ids = [e["crop_id"] for e in entries]
    if len(set(ids)) != len(ids):
        sys.exit("FATAL: duplicate crop_id in held-back manifest")
    for e in entries:
        if not e["file"].startswith("staged_held/"):
            sys.exit(f"FATAL: manifest file outside staged_held/: {e['file']}")
    split = json.loads(SPLIT.read_text())
    if split["held_back"]["boxes"] != HELD_BOXES:
        sys.exit("FATAL: split.json held-back count differs from 274")
    return entries, opened


def main():
    if SEALED_RUN.exists():
        meta = json.loads(SEALED_RUN.read_text())
        if not meta.get("missing_pairs"):
            sys.exit("FATAL: sealed_run.json records a complete opening — the sealed box "
                     "opens once. Refusing to re-send.")
        print(f"Resuming the single incomplete opening: {len(meta['missing_pairs'])} "
              f"missing pairs will be retried; nothing already logged is re-sent.")

    entries, opened = load_held_manifest()
    print(f"Held-back manifest: {len(entries)} crops; box opened {opened['opened_at']}")

    scores = json.loads(SCORES.read_text())
    dial = scores["carry_forward_dial"]
    if dial["arm"] != "arm-b" or dial["column"] != "twins-allowed":
        sys.exit(f"FATAL: carry-forward dial is not arm-b twins-allowed: {dial}")
    print(f"Fixed dial from scores.json (applied at scoring, unchanged): "
          f"arm={dial['arm']} column={dial['column']} t={dial['threshold']} "
          f"-> {dial['classification']}")

    measurement = json.loads(MEASUREMENT_RUN.read_text())
    if sha256_bytes(DECISION_BAR.read_bytes()) != measurement["decision_bar"]["sha256"]:
        sys.exit("FATAL: decision bar file changed since the measurement run")

    prompts, prompts_meta = verify_prompts(("arm-b",))
    if prompts["arm-b"][1] != measurement["prompt_sha256"]["arm-b"]:
        sys.exit("FATAL: arm-B prompt differs from the measurement run — the sealed box "
                 "must be opened with the unchanged prompt")
    print(f"Arm-B prompt matches the measurement run: {prompts['arm-b'][1]}")
    examples = load_examples(prompts_meta)

    rc = run_pass("sealed", ("arm-b",), OUT, FAILURES, entries, prompts, prompts_meta,
                  examples, seed_discovery=False)

    meta = json.loads(SEALED_RUN.read_text())
    meta["ticket"] = "09-open-the-sealed-box"
    meta["scope"] = "held-back (sealed) set only; arm B; the box opens once"
    meta.pop("working_boxes", None)
    meta.pop("held_back_boxes_never_read", None)
    meta["sealed_boxes"] = len(entries)
    meta["box_opened"] = opened
    meta["carry_forward_dial"] = dial
    meta["measurement_prompt_sha256_arm_b"] = measurement["prompt_sha256"]["arm-b"]
    meta["held_back_manifest_sha256"] = sha256_bytes(MANIFEST_HELD.read_bytes())
    meta["scores_sha256"] = sha256_bytes(SCORES.read_bytes())
    SEALED_RUN.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Sealed run metadata updated: {SEALED_RUN}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
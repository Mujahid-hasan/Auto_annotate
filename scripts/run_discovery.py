#!/usr/bin/env python3
"""Mixer confirmation discovery pass, arm A only (ticket 09).

Sends every working crop exactly once through the locked arm-A prompt
(definition only) to find which rejection categories the definition misses.
Error analysis only: this stage produces NO reported rate — ticket 11 reports
numbers. The send machinery is ticket 08's (dry_run): native bytes max_side=0,
8192-token window, temperature 0.1, fail-closed on any drift.

  discovery        pause at the owner's gate 03b-discovery-go until answered
                   yes, then send under the ticket-02 wrapper. Any invalid
                   JSON reply is quarantined and halts FATAL (never skipped,
                   never logged as complete); any window overflow logs its row
                   and halts FATAL. On completion writes discovery_run.json
                   with the owner decision recorded verbatim.
  record-decision  read the answered gate 03c-discovery-decision and record
                   the owner's amend-or-proceed word into discovery_run.json.

Sends run only under the ticket-02 wrapper, which releases the GPUs on every
exit path:

  python scripts/run_safety.py run --out-dir reports/confirmation/<class> \
      --manage-server -- python scripts/run_discovery.py discovery --class <class>

The held-back side is never read: only manifest_working.jsonl is consumed.
Human labels are never read here; the join happens locally in
scripts/discovery_analysis.py after the replies exist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import dry_run
import orchestrator as orch
import pipeline
import run_safety as safety
import stage
from preflight import IntegrityError, assert_outside_dataset

DISCOVERY_GO_GATE = "03b-discovery-go"
DECISION_GATE = "03c-discovery-decision"
ARM = "arm-a"
MAX_SIDE = 0          # ticket 08 fixed policy: native bytes, binding
NO_RATES_NOTE = ("error analysis only; discovery reports no rate — "
                 "ticket 11 reports numbers")


class DiscoveryError(RuntimeError):
    """Fail-closed: the discovery pass cannot proceed safely."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DiscoveryError(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check_discovery_go(out: Path, class_name: str) -> int:
    """The owner's disk gate must say yes before any send (Phase 0 pattern:
    the decision is recorded before sending, verbatim, in run metadata)."""
    spec = orch.GATES[DISCOVERY_GO_GATE]
    orch.ensure_gate(out, spec, class_name, dry=False)
    read = orch.read_gate(out, spec)
    if read.status == "answered" and read.elected:
        return 0
    if read.status == "answered":
        print(f"FATAL: gate {DISCOVERY_GO_GATE} was declined; nothing is sent.")
        return 1
    gate_dir = orch.gate_dir_for(out, DISCOVERY_GO_GATE)
    print(f"PAUSED at gate {DISCOVERY_GO_GATE} (ticket 09): {read.detail}")
    print(f"  Fill in: {gate_dir / 'answers.txt'}")
    print("  Then re-run this command (or orchestrator resume).")
    return orch.EXIT_GATE


def locked_arm_a_prompt(ctx) -> tuple[str, str]:
    """The arm-A text, verified against prompts.json AND the definition lock."""
    out = ctx.out_dir
    prompts_path = out / "prompts.json"
    require(prompts_path.is_file(),
            f"missing {prompts_path}; run ticket 08 (dry_run --prepare-only) first")
    prompts = json.loads(prompts_path.read_text(encoding="utf-8"))
    path = out / prompts["arm_a"]["file"]
    require(path.is_file(), f"missing arm-A prompt file: {path}")
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    require(sha == prompts["arm_a"]["prompt_sha256"],
            "arm-A prompt hash drift against prompts.json")
    locked = dry_run.locked_arm_a_hash(ctx.definition_file)
    require(sha == locked,
            f"arm A renders to {sha} but the approved definition locks {locked}; "
            "definition/config drift — refusing to send")
    return raw.decode("utf-8"), sha


def verify_fixed_policy(out: Path) -> dict:
    """Ticket 08's downscale policy is binding on every later mixer run."""
    summary_path = out / "dry_run_summary.json"
    require(summary_path.is_file(),
            f"missing {summary_path}; ticket 08 fixes the image policy before "
            "any discovery send")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    policy = summary.get("downscale_policy", {})
    require(policy.get("max_side") == 0 and policy.get("native") is True,
            f"ticket-08 downscale policy is not native/max_side=0: {policy}")
    require(summary.get("context_window") == dry_run.DEFAULT_WINDOW,
            f"ticket-08 window is {summary.get('context_window')}, "
            f"expected {dry_run.DEFAULT_WINDOW}")
    return policy


def load_working(ctx):
    out = ctx.out_dir
    manifest = dry_run.load_manifest(out)
    split = json.loads((out / "split.json").read_text(encoding="utf-8"))
    require(len(manifest) == split["working"]["boxes"],
            "manifest/split count drift")
    ids = [e["crop_id"] for e in manifest]
    require(len(set(ids)) == len(ids), "duplicate crop_id in working manifest")
    for e in manifest:
        require(e["file"].startswith("staged/"),
                f"manifest file outside staged/: {e['file']}")
    return manifest, split


def discovery_pass(ctx, client=None, server_window: int = dry_run.DEFAULT_WINDOW) -> int:
    out = ctx.out_dir
    assert_outside_dataset(out, ctx.dataset_dir)
    require(server_window == dry_run.DEFAULT_WINDOW,
            f"the confirmation window is {dry_run.DEFAULT_WINDOW} (plan section 8); "
            f"got {server_window}")
    rc = check_discovery_go(out, ctx.class_name)
    if rc != 0:
        return rc

    text, prompt_sha = locked_arm_a_prompt(ctx)
    verify_fixed_policy(out)
    manifest, split = load_working(ctx)

    log_path = out / "discovery.jsonl"
    rows = safety.read_log(log_path)
    done, earliest, duplicates = safety.completed_pairs(rows)
    require(not duplicates,
            f"{len(duplicates)} duplicate (crop, arm) rows in {log_path}; "
            "run scripts/run_safety.py dedupe first")
    unknown = sorted({r["crop_id"] for r in rows}
                     - {e["crop_id"] for e in manifest})
    require(not unknown,
            f"log holds crops outside the working manifest: {unknown[:5]}; "
            "quarantine the log")
    if rows:
        mixed = sorted({r.get("image_max_side") for r in rows} - {MAX_SIDE})
        require(not mixed,
                f"log holds rows with image_max_side {mixed}; the native policy "
                "(max_side=0) is binding. Quarantine the log to change policy.")
        bad = [r["crop_id"] for r in rows
               if not r.get("reply_json_ok", True) or not r.get("fits_context", True)]
        require(not bad,
                f"log holds invalid/overflow rows: {bad[:5]}; quarantine the log")
        print(f"Resuming: {len(done)} requests already logged")

    if client is None:
        client = dry_run._real_client(ctx, server_window)
    elif not hasattr(client, "model_name"):
        client.model_name = "fake"

    gate_meta = json.loads(
        (orch.gate_dir_for(out, DISCOVERY_GO_GATE) / "gate.json").read_text(
            encoding="utf-8"))
    started = now()
    results = list(earliest)
    n_requests = 0
    downscaled = []
    for i, e in enumerate(manifest):
        if (e["crop_id"], ARM) in done:
            continue
        crop_path = out / e["file"]
        require(crop_path.is_file(), f"missing staged crop: {crop_path}")
        require(hashlib.sha256(crop_path.read_bytes()).hexdigest() == e["sha256"],
                f"staged crop bytes do not match manifest hash: {e['crop_id']}")
        b64, original, sent, meta = dry_run.encode_image(crop_path, MAX_SIDE)
        if meta["downscaled"]:
            downscaled.append(e["crop_id"])
        content = dry_run.build_content(ARM, text, b64, {}, [])
        try:
            info = dry_run.run_inference(client, content)
        except Exception as exc:
            print(f"FATAL: request failed for {e['crop_id']} {ARM}: "
                  f"{type(exc).__name__}: {exc}", file=sys.stderr)
            print("Discovery stopped; fix the cause and rerun "
                  "(completed pairs are skipped).", file=sys.stderr)
            return 1
        fits = dry_run.fits_window(info["prompt_tokens"], dry_run.MAX_TOKENS,
                                   server_window)
        try:
            json.loads(info["raw"])
        except (ValueError, TypeError):
            qpath = out / "discovery_invalid.jsonl"
            with open(qpath, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "ts": now(), "crop_id": e["crop_id"], "arm": ARM,
                    "prompt_sha256": prompt_sha,
                    "prompt_tokens": info["prompt_tokens"],
                    "raw": info["raw"],
                }) + "\n")
            print(f"FATAL: invalid JSON reply for {e['crop_id']} (quarantined in "
                  f"{qpath.name}; the pair is NOT logged as complete). Zero invalid "
                  "JSON is tolerated: discovery halts and is reported, never "
                  "skipped. Raw reply:", file=sys.stderr)
            print(info["raw"], file=sys.stderr)
            return 1
        row = {
            "crop_id": e["crop_id"], "file": e["file"],
            "width": e["width"], "height": e["height"],
            "area": e["width"] * e["height"],
            "arm": ARM, "prompt_sha256": prompt_sha, "n_images": 1,
            "original_size": list(original), "sent_size": list(sent),
            "downscaled": meta["downscaled"], "reencoded": meta["reencoded"],
            "image_max_side": MAX_SIDE,
            "prompt_tokens": info["prompt_tokens"],
            "completion_tokens": info["completion_tokens"],
            "total_tokens": info["total_tokens"],
            "latency_s": info["latency_s"],
            "max_model_len": server_window, "max_tokens": dry_run.MAX_TOKENS,
            "temperature": dry_run.TEMPERATURE, "fits_context": fits,
            "reply_json_ok": True, "ts": now(), "raw": info["raw"],
        }
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        results.append(row)
        done.add((e["crop_id"], ARM))
        n_requests += 1
        if n_requests % 50 == 0:
            print(f"  {len(done)}/{len(manifest)} sent "
                  f"(latest {e['crop_id']}: prompt={info['prompt_tokens']} "
                  f"latency={info['latency_s']}s)")
        if not fits:
            print(f"FATAL: {e['crop_id']} exceeds the {server_window}-token window "
                  f"(prompt {info['prompt_tokens']} + max_tokens "
                  f"{dry_run.MAX_TOKENS}). Stopping; no run metadata written. "
                  "The native policy is fixed — quarantine this log and report; "
                  "never a silent downscale or truncation.", file=sys.stderr)
            return 1

    expected = {(e["crop_id"], ARM) for e in manifest}
    require(done == expected,
            f"incomplete: {len(expected - done)} pairs missing; rerun to resume")
    pt = [r["prompt_tokens"] for r in results]
    lat = [r["latency_s"] for r in results]
    meta = {
        "ticket": "09-discovery",
        "class": ctx.class_name,
        "purpose": NO_RATES_NOTE,
        "started_at": started,
        "finished_at": now(),
        "model": ctx.config["runtime"]["model"],
        "url": ctx.config["runtime"]["server_url"],
        "arm": ARM,
        "temperature": dry_run.TEMPERATURE,
        "max_tokens": dry_run.MAX_TOKENS,
        "max_model_len": server_window,
        "image_policy": {"max_side": MAX_SIDE, "native": True,
                         "fixed_by": "ticket 08 dry_run_summary.json"},
        "owner_decision": {
            "gate": DISCOVERY_GO_GATE,
            "answers": gate_meta.get("answers", {}),
            "answer_file_sha256": gate_meta.get("answer_file_sha256"),
            "answer_channel": gate_meta.get("answer_channel"),
            "answered": gate_meta.get("answered"),
            "note": "recorded before sending; any change needs the owner's "
                    "explicit word (R7)",
        },
        "discovery_decision": None,
        "working_boxes": split["working"]["boxes"],
        "held_back_boxes_never_read": split["held_back"]["boxes"],
        "manifest_sha256": hashlib.sha256(
            (out / "manifest_working.jsonl").read_bytes()).hexdigest(),
        "prompt_sha256": prompt_sha,
        "records": len(results),
        "requests_this_invocation": n_requests,
        "invalid_json_replies": 0,
        "downscaled": downscaled,
        "all_fit": all(r["fits_context"] for r in results),
        "prompt_tokens_max": max(pt),
        "prompt_tokens_avg": round(sum(pt) / len(pt), 1),
        "latency_avg_s": round(sum(lat) / len(lat), 2),
        "latency_max_s": max(lat),
        "log": log_path.name,
    }
    stage.write_json(out / "discovery_run.json", meta)
    print("\n=== DISCOVERY SUMMARY (no rates — error analysis only) ===")
    print(f"Records: {len(results)}/{len(manifest)} working crops, arm A only, "
          f"each sent exactly once")
    print(f"Requests this invocation: {n_requests}; invalid JSON: 0; "
          f"downscaled: {len(downscaled)}")
    print(f"prompt_tokens max={meta['prompt_tokens_max']} "
          f"avg={meta['prompt_tokens_avg']}; latency avg={meta['latency_avg_s']}s "
          f"max={meta['latency_max_s']}s; all_fit={meta['all_fit']}")
    print(f"Owner decision recorded verbatim from gate {DISCOVERY_GO_GATE}")
    print(f"Metadata: {out / 'discovery_run.json'}")
    print("Next: scripts/discovery_analysis.py (contact sheets + seen_class "
          "clusters), then gate 03c-discovery-decision (amend or proceed).")
    return 0


def record_decision(out_dir) -> int:
    """Record the owner's amend-or-proceed word into discovery_run.json."""
    out_dir = Path(out_dir)
    meta_path = out_dir / "discovery_run.json"
    if not meta_path.is_file():
        print(f"FATAL: {meta_path} does not exist; run the discovery pass first.")
        return 1
    spec = orch.GATES[DECISION_GATE]
    read = orch.read_gate(out_dir, spec)
    if read.status != "answered":
        gate_dir = orch.gate_dir_for(out_dir, DECISION_GATE)
        print(f"PAUSED at gate {DECISION_GATE} (ticket 09): {read.detail}")
        print(f"  Fill in: {gate_dir / 'answers.txt'}")
        return orch.EXIT_GATE
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["discovery_decision"] = {
        "decision": read.choice,
        "gate": DECISION_GATE,
        "answers": read.answers,
        "answer_file_sha256": read.sha,
        "recorded_at": now(),
        "meaning": ("proceed: arm-A discovery records seed the measurement "
                    "verbatim (ticket 10); amend: ticket 06 re-opens, the "
                    "definition is re-approved and re-hashed, discovery re-runs"),
    }
    stage.write_json(meta_path, meta)
    print(f"Discovery decision recorded: {read.choice} "
          f"(gate {DECISION_GATE}, verbatim answers in discovery_run.json)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("discovery", help="send the working set, arm A only")
    pipeline.add_class_args(p_run)
    p_dec = sub.add_parser("record-decision",
                           help="record gate 03c's amend-or-proceed into run metadata")
    pipeline.add_class_args(p_dec)
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    try:
        if args.cmd == "discovery":
            return discovery_pass(ctx)
        return record_decision(ctx.out_dir)
    except (DiscoveryError, dry_run.DryRunError, IntegrityError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
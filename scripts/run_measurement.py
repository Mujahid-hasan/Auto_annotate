#!/usr/bin/env python3
"""Mixer confirmation measurement pass, complete crop x arm matrix (ticket 10a).

Sends every working crop through arms B and C exactly once and seeds arm A
VERBATIM from the discovery records (the owner chose proceed at gate
03c-discovery-decision, so arm A is never re-sent). Together that is the
complete matrix: working crops x arms A/B/C, every pair exactly once by
construction, counted and proven, never skipped.

Ticket 10a BUILDS and dry-proves this runner with zero sends; ticket 10b
performs the live run. Error analysis only: this stage produces NO reported
rate - ticket 11 reports numbers. The send machinery is ticket 08's
(dry_run): native bytes max_side=0, 8192-token window, temperature 0.1,
fail-closed on any drift.

  measurement  check every precondition by code (gate 03 answered yes,
               discovery decided proceed, ticket-08 policy binding, prompt
               hashes over raw bytes, arm-A seed hash-equality), then seed
               arm A verbatim and send arms B/C. Any invalid JSON reply is
               quarantined and halts FATAL (never skipped, never logged as
               complete); any window overflow logs its row and halts FATAL.
               Only a complete matrix writes measurement_run.json.
  preflight    the same precondition check, strictly read-only: zero sends,
               zero writes. The real-dir dry proof for this ticket.

Sends run only under the ticket-02 wrapper, which releases the GPUs on every
exit path:

  python scripts/run_safety.py run --out-dir reports/confirmation/<class> \
      --manage-server -- python scripts/run_measurement.py measurement \
      --class <class>

The held-back side is never read: only manifest_working.jsonl is consumed.
Human labels are never read here; the join happens locally in scoring
(ticket 11) after the replies exist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple

import dry_run
import orchestrator as orch
import pipeline
import run_discovery as rd
import run_safety as safety
import stage
from preflight import IntegrityError, assert_outside_dataset

MAX_SIDE = rd.MAX_SIDE      # ticket 08 fixed policy: native bytes, binding
SEND_ARMS = ("arm-b", "arm-c")
TICKET = "10b-measurement"  # the live run belongs to 10b; 10a builds it
NO_RATES_NOTE = ("error analysis only; measurement reports no rate — "
                 "ticket 11 reports numbers")


class MeasurementError(RuntimeError):
    """Fail-closed: the measurement pass cannot proceed safely."""


@dataclass(frozen=True)
class MatrixRunContext:
    """Every path and lock required by the reusable matrix sender."""

    ctx: Any
    working_source_dir: Path
    output_dir: Path
    manifest: list[dict]
    split: dict
    manifest_sha256: str
    prompt_sha256: dict[str, str]
    texts: dict[str, str]
    prompts: dict
    prep: dict
    ticket: str
    purpose: str
    owner_decisions: dict
    seed_metadata: dict | None = None
    # Ticket 14a: the same sender serves the sealed diagnostic opening
    # (held manifest, one arm, its own log/meta names). Defaults keep every
    # working-matrix caller byte-identical.
    matrix_arms: tuple = dry_run.ARMS
    manifest_name: str = "manifest_working.jsonl"
    split_side: str = "working"
    log_name: str = "measurement.jsonl"
    meta_name: str = "measurement_run.json"
    crops_key: str = "working_crops"


class RunResult(NamedTuple):
    success: bool
    matrix: dict
    requests_this_invocation: int
    metadata: dict | None


def require(condition: bool, message: str) -> None:
    if not condition:
        raise MeasurementError(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------- matrix arithmetic


def expected_pairs(manifest, arms=dry_run.ARMS) -> set:
    """The complete matrix: every crop x every arm, exactly once."""
    return {(e["crop_id"], arm) for e in manifest for arm in arms}


def matrix_report(manifest, seed_rows, log_rows, arms=dry_run.ARMS,
                  crops_key="working_crops") -> dict:
    """Count the matrix: seeded, to send, logged, remaining, retries, outsiders.

    Retried pairs (duplicate rows) and pairs outside the matrix are counted,
    never skipped: completeness means exactly the expected pairs, no
    duplicates, no outsiders.
    """
    expected = expected_pairs(manifest, arms)
    seeded = {(r["crop_id"], r["arm"]) for r in seed_rows} & expected
    logged: set = set()
    duplicates = 0
    outside: set = set()
    for r in log_rows:
        key = (r["crop_id"], r["arm"])
        if key not in expected:
            outside.add(key)
        elif key in logged:
            duplicates += 1
        else:
            logged.add(key)
    return {
        crops_key: len(manifest),
        "arms": list(arms),
        "expected_pairs": len(expected),
        "seeded_pairs": len(seeded),
        "to_send_pairs": len(expected - seeded),
        "logged_pairs": len(logged),
        "remaining_pairs": len(expected - logged),
        "missing_pairs": len(expected - logged),
        "duplicate_rows": duplicates,
        "pairs_outside_matrix": sorted(outside),
        "complete": (not (expected - logged) and not outside
                     and duplicates == 0),
    }


# ---------------------------------------------------------- seed validation


def validate_seed(out: Path, disc: dict, manifest, manifest_sha: str,
                  arm_a_sha: str) -> list[dict]:
    """The arm-A seed is discovery.jsonl itself, proven against every lock.

    The discovery run must hash-match the current working manifest, every
    record must be arm A under the locked prompt and the ticket-08 policy,
    and the crop set must be exactly the working set.
    """
    require(disc.get("manifest_sha256") == manifest_sha,
            f"the working manifest hashes to {manifest_sha} but discovery "
            f"recorded {disc.get('manifest_sha256')} (manifest drift since "
            "discovery); the arm-A seed cannot be proven against a different "
            "working set — quarantine and re-run discovery")
    require(disc.get("prompt_sha256") == arm_a_sha,
            f"discovery recorded arm-A prompt {disc.get('prompt_sha256')} but "
            f"the locked prompt hashes to {arm_a_sha} (prompt drift since "
            "discovery); refusing to seed")
    seed_path = out / "discovery.jsonl"
    require(seed_path.is_file(),
            f"missing {seed_path}; the arm-A seed is the discovery log")
    seed = safety.read_log(seed_path)
    require(len(seed) == disc.get("records"),
            f"discovery.jsonl holds {len(seed)} rows but discovery_run.json "
            f"records {disc.get('records')}; the seed is incomplete — "
            "quarantine")
    ids = {e["crop_id"] for e in manifest}
    require({r["crop_id"] for r in seed} == ids,
            "the discovery crop set differs from the working manifest; the "
            "seed must cover every working crop exactly once")
    pairs = [(r["crop_id"], r["arm"]) for r in seed]
    require(len(set(pairs)) == len(pairs),
            "duplicate (crop, arm) rows in discovery.jsonl")
    for r in seed:
        require(r.get("arm") == rd.ARM,
                f"discovery.jsonl row {r['crop_id']} is {r.get('arm')!r}; the "
                "seed must be arm A only")
        require(r.get("prompt_sha256") == arm_a_sha,
                f"discovery.jsonl row {r['crop_id']} carries prompt hash "
                f"{r.get('prompt_sha256')} != locked {arm_a_sha} "
                "(prompt drift)")
        require(r.get("image_max_side") == MAX_SIDE,
                f"discovery.jsonl row {r['crop_id']} has image_max_side "
                f"{r.get('image_max_side')} != {MAX_SIDE}; the ticket-08 "
                "native policy is binding (policy drift)")
        require(r.get("temperature") == dry_run.TEMPERATURE,
                f"discovery.jsonl row {r['crop_id']} temperature "
                f"{r.get('temperature')} != {dry_run.TEMPERATURE}")
        require(r.get("max_model_len") == dry_run.DEFAULT_WINDOW,
                f"discovery.jsonl row {r['crop_id']} max_model_len "
                f"{r.get('max_model_len')} != {dry_run.DEFAULT_WINDOW}")
        require(r.get("reply_json_ok") is True
                and r.get("fits_context") is True,
                f"discovery.jsonl row {r['crop_id']} is invalid or overflows "
                "the window; a broken record cannot seed the matrix")
        require("raw" in r,
                f"discovery.jsonl row {r['crop_id']} has no raw reply")
    return seed


# ---------------------------------------------------------------- preconditions


def _build_plan(ctx) -> dict:
    """Every precondition, checked by code before any send can happen.

    Read-only: no gate is created or ingested here, nothing is written.
    """
    out = ctx.out_dir
    assert_outside_dataset(out, ctx.dataset_dir)

    # The owner's server go-ahead (gate 03) must already be answered yes.
    # Read directly from disk: measurement never creates or re-ingests gates.
    gate_path = orch.gate_dir_for(out, dry_run.SERVER_GO_GATE) / "gate.json"
    require(gate_path.is_file(),
            f"missing {gate_path}; the owner's server go-ahead "
            f"(gate {dry_run.SERVER_GO_GATE}) is a precondition for "
            "measurement")
    gate_meta = json.loads(gate_path.read_text(encoding="utf-8"))
    require(gate_meta.get("status") == "answered"
            and gate_meta.get("elected") is True,
            f"gate {dry_run.SERVER_GO_GATE} is not answered yes "
            f"(status={gate_meta.get('status')!r}, "
            f"elected={gate_meta.get('elected')!r}); measurement refuses "
            "to send anything")

    disc_path = out / "discovery_run.json"
    require(disc_path.is_file(),
            f"missing {disc_path}; run ticket 09 (discovery) first")
    disc = json.loads(disc_path.read_text(encoding="utf-8"))
    decision = (disc.get("discovery_decision") or {}).get("decision")
    require(decision == "proceed",
            f"the discovery decision is {decision!r}, not proceed; arm A "
            "cannot be seeded and nothing is sent (amend re-opens ticket 06)")

    rd.verify_fixed_policy(out)                # ticket-08 policy is binding
    texts, prompts, prep = dry_run.load_prompt_texts(out)  # all three arms
    _, arm_a_sha = rd.locked_arm_a_prompt(ctx)  # the definition lock (06)

    manifest, split = rd.load_working(ctx)
    manifest_sha = hashlib.sha256(
        (out / "manifest_working.jsonl").read_bytes()).hexdigest()
    seed = validate_seed(out, disc, manifest, manifest_sha, arm_a_sha)

    prompt_shas = {"arm-a": arm_a_sha}
    for arm in SEND_ARMS:
        prompt_shas[arm] = prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"]
    return {
        "manifest": manifest, "split": split,
        "manifest_sha256": manifest_sha,
        "prompt_sha256": prompt_shas,
        "seed": seed, "discovery": disc, "gate": gate_meta,
        "texts": texts, "prompts": prompts, "prep": prep,
    }


def build_plan(ctx) -> dict:
    """_build_plan with every fail-closed refusal folded into one seam."""
    try:
        return _build_plan(ctx)
    except (dry_run.DryRunError, rd.DiscoveryError, IntegrityError) as exc:
        raise MeasurementError(str(exc)) from exc


# ------------------------------------------------------------ resume validation


def _validate_log(run_context: MatrixRunContext, send_arms, seed_rows,
                  rows) -> set:
    """Fail-closed resume validation for seeded and unseeded matrices."""
    expected = expected_pairs(run_context.manifest, run_context.matrix_arms)
    log_name = run_context.log_name
    done, _earliest, duplicates = safety.completed_pairs(rows)
    require(not duplicates,
            f"{len(duplicates)} duplicate (crop, arm) rows in "
            f"{log_name}; run scripts/run_safety.py dedupe first")
    outside = sorted({(r["crop_id"], r["arm"]) for r in rows} - expected)
    require(not outside,
            f"{log_name} holds pairs outside the matrix: "
            f"{outside[:5]}; quarantine the log")

    seed_by_pair = {(r["crop_id"], r["arm"]): r for r in seed_rows}
    for row in rows:
        arm = row.get("arm")
        pair = (row["crop_id"], arm)
        source = seed_by_pair.get(pair)
        if source is not None:
            require(row == source,
                    f"{log_name} seeded row {row['crop_id']} {arm} is "
                    "not the verbatim source record; quarantine the log")
        else:
            require(arm in send_arms,
                    f"{log_name} row {row['crop_id']} has unknown arm "
                    f"{arm!r}; quarantine the log")
            require(row.get("prompt_sha256")
                    == run_context.prompt_sha256[arm],
                    f"{log_name} {arm} row {row['crop_id']} does not "
                    "match the locked prompt hash; quarantine the log")
            require(row.get("temperature") == dry_run.TEMPERATURE,
                    f"{log_name} {arm} row {row['crop_id']} "
                    f"temperature {row.get('temperature')} != "
                    f"{dry_run.TEMPERATURE}")
        require(row.get("image_max_side") == MAX_SIDE,
                f"{log_name} row {row['crop_id']} has image_max_side "
                f"{row.get('image_max_side')} != {MAX_SIDE}; the native "
                "policy is binding. Quarantine the log to change policy.")
        require(row.get("reply_json_ok") is True
                and row.get("fits_context") is True,
                f"{log_name} row {row['crop_id']} {arm} is invalid or "
                "overflows the window; quarantine the log")

    missing = set(seed_by_pair) - done
    require(not missing,
            f"{log_name} is missing {len(missing)} seeded rows; "
            "seeding is append-only — quarantine the log")
    return done


# ------------------------------------------------------------------- the run


def run_matrix(run_context: MatrixRunContext, send_arms, seed_rows,
               client=None,
               server_window: int = dry_run.DEFAULT_WINDOW) -> RunResult:
    """Run or resume one complete working-crop x A/B/C matrix.

    Baseline callers supply the immutable discovery arm-A seed and send B/C.
    HITL callers supply no seed and send A/B/C into a versioned output dir.
    """
    ctx = run_context.ctx
    source_dir = Path(run_context.working_source_dir)
    out = Path(run_context.output_dir)
    manifest = list(run_context.manifest)
    split = run_context.split
    seed = list(seed_rows)
    send_arms = tuple(send_arms)
    texts = run_context.texts
    prompts = run_context.prompts
    prep = run_context.prep

    require(server_window == dry_run.DEFAULT_WINDOW,
            f"the confirmation window is {dry_run.DEFAULT_WINDOW} "
            f"(plan section 8); got {server_window}")
    assert_outside_dataset(out, ctx.dataset_dir)
    require(len(send_arms) == len(set(send_arms)),
            f"duplicate send arms: {send_arms}")
    require(set(send_arms) <= set(dry_run.ARMS),
            f"unknown send arms: {sorted(set(send_arms) - set(dry_run.ARMS))}")
    arms = tuple(run_context.matrix_arms)
    expected = expected_pairs(manifest, arms)
    seed_pairs = [(r.get("crop_id"), r.get("arm")) for r in seed]
    require(len(seed_pairs) == len(set(seed_pairs)),
            "duplicate (crop, arm) rows in seed_rows")
    require(set(seed_pairs) <= expected,
            "seed_rows contain pairs outside the working matrix")
    covered = set(seed_pairs) | {
        (entry["crop_id"], arm) for entry in manifest for arm in send_arms}
    require(covered == expected,
            "send_arms plus seed_rows do not cover the complete matrix "
            f"({', '.join(arms)})")

    manifest_path = source_dir / run_context.manifest_name
    require(manifest_path.is_file(),
            f"missing matrix manifest: {manifest_path}")
    require(hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            == run_context.manifest_sha256,
            "matrix manifest hash differs from the matrix run context")
    require(len(manifest) == split[run_context.split_side]["boxes"],
            "manifest/split count drift")
    rd.verify_fixed_policy(source_dir)
    for arm in sorted(run_context.prompt_sha256):
        raw = texts[arm].encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == run_context.prompt_sha256[arm],
                f"{arm} prompt text hash drift")
        require(prompts[dry_run.ARM_KEYS[arm]]["prompt_sha256"] == digest,
                f"{arm} prompt manifest hash drift")

    example_b64, example_downscaled, b_slots, c_slots = \
        dry_run.load_locked_examples(source_dir, prompts, prep, MAX_SIDE)
    slots_for = {"arm-a": [], "arm-b": b_slots, "arm-c": c_slots}

    out.mkdir(parents=True, exist_ok=True)
    log_path = out / run_context.log_name
    rows = safety.read_log(log_path)
    if rows:
        done = _validate_log(run_context, send_arms, seed, rows)
        print(f"Resuming: {len(done)}/"
              f"{len(manifest) * len(arms)} pairs already logged")
    elif seed:
        # Seed rows are written FIRST and verbatim. One write prevents a crash
        # from splicing half a record (read_log drops an unterminated tail).
        with open(log_path, "w", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(r) + "\n" for r in seed))
        rows = safety.read_log(log_path)
        done = _validate_log(run_context, send_arms, seed, rows)
        print(f"Seeded {len(seed)} rows VERBATIM, zero requests")
    else:
        done = set()

    if client is None:
        client = dry_run._real_client(ctx, server_window)
    elif not hasattr(client, "model_name"):
        client.model_name = "fake"

    started = now()
    n_requests = 0
    expected_total = len(manifest) * len(arms)
    for e in manifest:
        for arm in send_arms:
            if (e["crop_id"], arm) in done:
                continue
            crop_path = source_dir / e["file"]
            require(crop_path.is_file(),
                    f"missing staged crop: {crop_path}")
            require(hashlib.sha256(crop_path.read_bytes()).hexdigest()
                    == e["sha256"],
                    f"staged crop bytes do not match manifest hash: "
                    f"{e['crop_id']}")
            b64, original, sent, meta = dry_run.encode_image(crop_path,
                                                             MAX_SIDE)
            content = dry_run.build_content(arm, texts[arm], b64, example_b64,
                                            slots_for[arm])
            try:
                info = dry_run.run_inference(client, content)
            except Exception as exc:
                print(f"FATAL: request failed for {e['crop_id']} {arm}: "
                      f"{type(exc).__name__}: {exc}", file=sys.stderr)
                print("Measurement stopped; fix the cause and rerun "
                      "(completed pairs are skipped).", file=sys.stderr)
                return RunResult(False, matrix_report(manifest, seed,
                                                       safety.read_log(log_path),
                                                       arms,
                                                       run_context.crops_key),
                                 n_requests, None)
            fits = dry_run.fits_window(info["prompt_tokens"],
                                       dry_run.MAX_TOKENS, server_window)
            try:
                json.loads(info["raw"])
            except (ValueError, TypeError):
                qpath = out / f"{Path(run_context.log_name).stem}_invalid.jsonl"
                with open(qpath, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps({
                        "ts": now(), "crop_id": e["crop_id"], "arm": arm,
                        "prompt_sha256": run_context.prompt_sha256[arm],
                        "prompt_tokens": info["prompt_tokens"],
                        "raw": info["raw"],
                    }) + "\n")
                print(f"FATAL: invalid JSON reply for {e['crop_id']} {arm} "
                      f"(quarantined in {qpath.name}; the pair is NOT logged "
                      "as complete). Zero invalid JSON is tolerated: "
                      "measurement halts and is reported, never skipped. "
                      "Raw reply:", file=sys.stderr)
                print(info["raw"], file=sys.stderr)
                return RunResult(False, matrix_report(manifest, seed,
                                                       safety.read_log(log_path),
                                                       arms,
                                                       run_context.crops_key),
                                 n_requests, None)
            row = {
                "crop_id": e["crop_id"], "file": e["file"],
                "width": e["width"], "height": e["height"],
                "area": e["width"] * e["height"],
                "arm": arm,
                "prompt_sha256": run_context.prompt_sha256[arm],
                "n_images": 1 + len(slots_for[arm]),
                "original_size": list(original), "sent_size": list(sent),
                "downscaled": meta["downscaled"],
                "reencoded": meta["reencoded"],
                "image_max_side": MAX_SIDE,
                "prompt_tokens": info["prompt_tokens"],
                "completion_tokens": info["completion_tokens"],
                "total_tokens": info["total_tokens"],
                "latency_s": info["latency_s"],
                "max_model_len": server_window,
                "max_tokens": dry_run.MAX_TOKENS,
                "temperature": dry_run.TEMPERATURE,
                "fits_context": fits, "reply_json_ok": True,
                "ts": now(), "raw": info["raw"],
            }
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")
            done.add((e["crop_id"], arm))
            n_requests += 1
            if n_requests % 50 == 0:
                print(f"  {n_requests} requests this invocation "
                      f"({len(done)}/{expected_total} pairs logged; latest "
                      f"{e['crop_id']} {arm}: prompt={info['prompt_tokens']} "
                      f"latency={info['latency_s']}s)")
            if not fits:
                print(f"FATAL: {e['crop_id']} {arm} exceeds the "
                      f"{server_window}-token window (prompt "
                      f"{info['prompt_tokens']} + max_tokens "
                      f"{dry_run.MAX_TOKENS}). Stopping; no run metadata "
                      "written. The native policy is fixed — quarantine this "
                      "log and report; never a silent downscale or "
                      "truncation.", file=sys.stderr)
                return RunResult(False, matrix_report(manifest, seed,
                                                       safety.read_log(log_path),
                                                       arms,
                                                       run_context.crops_key),
                                 n_requests, None)

    # Completion proof over the final log, not the loop counter.
    final_rows = safety.read_log(log_path)
    report = matrix_report(manifest, seed, final_rows, arms,
                           run_context.crops_key)
    require(report["complete"],
            f"measurement matrix incomplete: {report['missing_pairs']} "
            f"pairs missing, {report['duplicate_rows']} duplicate rows, "
            f"{report['pairs_outside_matrix']} pairs outside the matrix; "
            "rerun to resume (nothing completed is ever re-sent)")

    pt = [r["prompt_tokens"] for r in final_rows]
    lat = [r["latency_s"] for r in final_rows]
    if run_context.split_side == "working":
        side_counts = {
            "working_boxes": split["working"]["boxes"],
            "held_back_boxes_never_read": split["held_back"]["boxes"],
        }
    else:
        side_counts = {
            "held_back_boxes": split["held_back"]["boxes"],
            "working_boxes_not_resent": split["working"]["boxes"],
        }
    meta = {
        "ticket": run_context.ticket,
        "class": ctx.class_name,
        "purpose": run_context.purpose,
        "started_at": started,
        "finished_at": now(),
        "model": ctx.config["runtime"]["model"],
        "url": ctx.config["runtime"]["server_url"],
        "temperature": dry_run.TEMPERATURE,
        "max_tokens": dry_run.MAX_TOKENS,
        "max_model_len": server_window,
        "image_policy": {"max_side": MAX_SIDE, "native": True,
                         "fixed_by": "ticket 08 dry_run_summary.json"},
        "owner_decisions": run_context.owner_decisions,
        "arm_a_seed": run_context.seed_metadata or {
            "source": None,
            "records": 0,
            "verbatim": False,
            "resent": True,
            "prompt_sha256_matches_locked": True,
            "manifest_sha256_matches_current": True,
            "note": "no seed; arm A was sent under this run's prompt bundle",
        },
        **side_counts,
        "manifest_sha256": run_context.manifest_sha256,
        "prompt_sha256": dict(run_context.prompt_sha256),
        "matrix": report,
        "records": len(final_rows),
        "requests_this_invocation": n_requests,
        "invalid_json_replies": 0,
        "downscaled": sorted(example_downscaled),
        "all_fit": all(r["fits_context"] for r in final_rows),
        "prompt_tokens_max": max(pt),
        "prompt_tokens_avg": round(sum(pt) / len(pt), 1),
        "latency_avg_s": round(sum(lat) / len(lat), 2),
        "latency_max_s": max(lat),
        "log": log_path.name,
    }
    stage.write_json(out / run_context.meta_name, meta)
    crops_label = ("working crops" if run_context.split_side == "working"
                   else "held crops")
    print("\n=== MEASUREMENT SUMMARY (no rates — error analysis only) ===")
    print(f"Matrix complete: {report['expected_pairs']}/"
          f"{report['expected_pairs']} pairs ({report[run_context.crops_key]} "
          f"{crops_label} x {len(arms)} arms)")
    if seed:
        print(f"Arm A: {report['seeded_pairs']} rows seeded VERBATIM from "
              "discovery.jsonl (never re-sent)")
    else:
        print("Seeded rows: 0; all arms sent under this prompt bundle")
    print(f"Requests this invocation: {n_requests}; invalid JSON: 0; "
          f"downscaled: {len(meta['downscaled'])}")
    print(f"prompt_tokens max={meta['prompt_tokens_max']} "
          f"avg={meta['prompt_tokens_avg']}; latency "
          f"avg={meta['latency_avg_s']}s max={meta['latency_max_s']}s; "
          f"all_fit={meta['all_fit']}")
    if run_context.split_side == "working":
        print("Owner decisions recorded verbatim (server_go, discovery_go, "
              "discovery_decision)")
        print(f"Metadata: {out / run_context.meta_name}")
        print("Next: scripts/score_phase0.py (ticket 11) joins labels locally "
              "and reports the numbers.")
    else:
        print("Owner decisions recorded verbatim (sealed_go override)")
        print(f"Metadata: {out / run_context.meta_name}")
        print("Next: local sealed scoring joins labels hash-verified and "
              "reports the diagnostic numbers (verdict stays REFUSED).")
    return RunResult(True, report, n_requests, meta)


def measurement_pass(ctx, client=None,
                     server_window: int = dry_run.DEFAULT_WINDOW) -> int:
    """Baseline Ticket 10 wrapper: immutable arm-A seed, send arms B/C."""
    require(server_window == dry_run.DEFAULT_WINDOW,
            f"the confirmation window is {dry_run.DEFAULT_WINDOW} "
            f"(plan section 8); got {server_window}")
    out = ctx.out_dir
    plan = build_plan(ctx)
    gate_meta = plan["gate"]
    disc = plan["discovery"]
    run_context = MatrixRunContext(
        ctx=ctx,
        working_source_dir=out,
        output_dir=out,
        manifest=plan["manifest"],
        split=plan["split"],
        manifest_sha256=plan["manifest_sha256"],
        prompt_sha256=dict(plan["prompt_sha256"]),
        texts=plan["texts"],
        prompts=plan["prompts"],
        prep=plan["prep"],
        ticket=TICKET,
        purpose=NO_RATES_NOTE,
        owner_decisions={
            "server_go": {
                "gate": dry_run.SERVER_GO_GATE,
                "answers": gate_meta.get("answers", {}),
                "answer_file_sha256": gate_meta.get("answer_file_sha256"),
                "answer_channel": gate_meta.get("answer_channel"),
                "answered": gate_meta.get("answered"),
                "note": "read directly from the gate file before any send; "
                        "recorded verbatim (R7)",
            },
            "discovery_go": disc["owner_decision"],
            "discovery_decision": disc["discovery_decision"],
        },
        seed_metadata={
            "source": "discovery.jsonl",
            "records": len(plan["seed"]),
            "verbatim": True,
            "resent": False,
            "prompt_sha256_matches_locked": True,
            "manifest_sha256_matches_current": True,
            "note": "the owner chose proceed at 03c: every record is "
                    "appended byte-for-byte (json round-trip of the "
                    "discovery dict, no added fields); hash equality "
                    "against the locked arm-A prompt and the current "
                    "working manifest was proven by code before any send",
        },
    )
    result = run_matrix(run_context, SEND_ARMS, plan["seed"], client,
                        server_window)
    return 0 if result.success else 1


# ----------------------------------------------------------------- preflight


def preflight(ctx) -> int:
    """Strictly read-only, zero-send check of every measurement precondition.

    The real-dir dry proof for ticket 10a: nothing is written, no gate is
    created or ingested, the server stays stopped.
    """
    plan = build_plan(ctx)
    out = ctx.out_dir
    gate_meta = plan["gate"]
    disc = plan["discovery"]
    log_rows = safety.read_log(out / "measurement.jsonl")
    report = matrix_report(plan["manifest"], plan["seed"], log_rows)

    print("=== MEASUREMENT PREFLIGHT (ticket 10a build; read-only, "
          "zero sends) ===")
    print(f"Gate {dry_run.SERVER_GO_GATE}: {gate_meta.get('status')}, "
          f"elected={gate_meta.get('elected')} "
          f"(answers: {gate_meta.get('answers')})")
    print(f"Discovery decision: {disc['discovery_decision']['decision']} at "
          "gate 03c-discovery-decision (arm A seeds verbatim, never re-sent)")
    for arm in dry_run.ARMS:
        print(f"Prompt {arm}: sha256 {plan['prompt_sha256'][arm]} "
              "(hash over raw bytes, locked by ticket 08)")
    print(f"Image policy: max_side={MAX_SIDE}, native bytes (ticket 08 "
          "dry_run_summary.json, binding)")
    print(f"Settings: temperature {dry_run.TEMPERATURE}, max_model_len "
          f"{dry_run.DEFAULT_WINDOW}, max_tokens {dry_run.MAX_TOKENS}")
    print(f"Working crops: {report['working_crops']}")
    print(f"Complete matrix: {report['expected_pairs']} pairs "
          f"({report['working_crops']} crops x {len(dry_run.ARMS)} arms)")
    print(f"Arm A: {report['seeded_pairs']} rows seeded VERBATIM from "
          "discovery.jsonl (hash equality proven; never re-sent)")
    print(f"To send (arms B/C): {report['to_send_pairs']} requests "
          f"({report['working_crops']} crops x 2 arms)")
    print(f"Logged so far: {report['logged_pairs']} pairs; remaining: "
          f"{report['remaining_pairs']} requests")
    print("ZERO SENDS in this ticket; the server stays stopped.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser(
        "measurement",
        help="seed arm A verbatim, send arms B/C, prove the complete matrix")
    pipeline.add_class_args(p_run)
    p_pf = sub.add_parser(
        "preflight",
        help="read-only, zero-send check of every measurement precondition")
    pipeline.add_class_args(p_pf)
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    try:
        if args.cmd == "measurement":
            return measurement_pass(ctx)
        return preflight(ctx)
    except (MeasurementError, dry_run.DryRunError, rd.DiscoveryError,
            IntegrityError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Ticket 14a/14b: the mixer sealed-box DIAGNOSTIC opening (owner §7 override).

The owner authorized opening the sealed 82 ONCE as a DIAGNOSTIC, not a
certification (2026-11-12): abundant unannotated data remains and the next
card will be validated on fresh data, so the 82 are expendable. This
consciously overrides plan §7 ("no sealed opening on separation failure").
The carry-forward verdict stays REFUSED; the sealed number is informational
and can never promote it. Scored: the refused CANDIDATE arm and dial kept as
evidence in hitl/freeze.json (there is no carry_forward.json).

The held side is manifest_held.jsonl — label-free, no mapping file. Identity
is re-derived from the split seed (ticket 07) and PROVEN by byte-equality of
the re-derived working mapping against mapping_working.json; labels join
LOCALLY in the score phase only, after the replies exist, hash-verified.
Human labels never appear in a prompt, filename, directory name, or server
log. The send machinery is run_measurement.run_matrix (native bytes
max_side=0, 8192-token window, temperature 0.1, fail-closed on any drift).

  preflight  every precondition by code, strictly read-only: zero sends,
             zero writes.
  run        open once: preconditions -> send the held crops through the
             candidate arm exactly once -> box_opened.json (create-once) ->
             local score. Marker + scores present -> re-open refusal FATAL.
             Marker only -> finish the local score, zero sends (recovery).
  score      local-only re-score of an already-opened box (no sends).

Sends run only under the ticket-02 wrapper, which releases the GPUs on every
exit path:

  python scripts/run_safety.py run --out-dir reports/confirmation/<class> \
      --manage-server -- python scripts/run_sealed_confirmation.py run \
      --class <class>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path, PurePosixPath

import dry_run
import orchestrator as orch
import pipeline
import run_discovery as rd
import run_measurement as rm
import run_safety as safety
import score_measurement
import score_sealed
import scoring
import stage
import stage_split
from preflight import IntegrityError, assert_outside_dataset

SEALED_GO_GATE = "06-sealed-go"
TICKET = "14b-sealed-run"      # the live opening belongs to 14b; 14a builds it
MANIFEST_NAME = "manifest_held.jsonl"
LOG_NAME = "sealed.jsonl"      # committed evidence (raw*.jsonl is gitignored)
META_NAME = "sealed_run.json"
MARKER_NAME = "box_opened.json"
SCORES_NAME = "sealed_scores.json"
COLUMNS = score_measurement.COLUMNS
CARRIED_COLUMN = score_measurement.CARRIED_COLUMN
METRICS = ("false_accept", "false_reject", "flag", "coverage", "touches")


class SealedError(RuntimeError):
    """Fail-closed: the sealed opening cannot proceed safely."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SealedError(message)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _safe_rel(rel_value: str) -> Path:
    rel = PurePosixPath(rel_value)
    require(not rel.is_absolute() and ".." not in rel.parts,
            f"path traversal is forbidden: {rel_value!r}")
    return Path(*rel.parts)


# ------------------------------------------------------------- preconditions


def _load_freeze(out: Path, class_name: str):
    path = out / "hitl" / "freeze.json"
    require(path.is_file(), f"missing {path}; the card must be frozen first")
    freeze = json.loads(path.read_text(encoding="utf-8"))
    require(freeze.get("schema") == 1, "unsupported freeze schema")
    require(freeze.get("class") == class_name, "freeze class differs")
    require(freeze.get("reason") == "round-cap",
            f"freeze reason is {freeze.get('reason')!r}, not round-cap; the "
            "diagnostic opening is defined for the refused round-cap freeze")
    carry = freeze.get("final_carry_forward") or {}
    require(carry.get("status") == "refused",
            "the frozen carry-forward is not refused; this runner scores the "
            "refused candidate as a diagnostic, nothing else")
    require(carry.get("arm") is None and carry.get("dial") is None,
            "a refused carry-forward must not carry an elected arm/dial")
    candidate = carry.get("candidate_selection") or {}
    arm = candidate.get("arm")
    require(arm in dry_run.ARMS, f"candidate arm {arm!r} is not a known arm")
    dial = candidate.get("threshold")
    require(isinstance(dial, (int, float)), "candidate dial is not a number")
    return freeze, candidate


def _verify_card(out: Path, freeze: dict, class_name: str):
    """The frozen card bundle: every hash over raw bytes, pinned by freeze."""
    card = freeze["final_card"]
    card_path = out / _safe_rel(card["file"])
    require(card_path.is_file(), f"missing frozen card: {card_path}")
    require(sha256(card_path) == card["sha256"], "frozen card hash drift")
    head = freeze["card_chain_head"]
    record_path = out / _safe_rel(head["file"])
    require(record_path.is_file(), f"missing card chain record: {record_path}")
    require(sha256(record_path) == head["sha256"], "card chain record hash drift")

    version_dir = card_path.parent
    prompts = json.loads((version_dir / "prompts.json").read_text(encoding="utf-8"))
    require(prompts.get("class") == class_name, "card prompt manifest class differs")
    texts, hashes = {}, {}
    for arm in dry_run.ARMS:
        entry = prompts.get(dry_run.ARM_KEYS[arm]) or {}
        rel = entry.get("file")
        require(isinstance(rel, str) and rel, f"card manifest has no file for {arm}")
        path = version_dir / _safe_rel(rel)
        require(path.is_file(), f"missing card prompt for {arm}: {path}")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        frozen = freeze["final_prompts"][arm]
        require(out / _safe_rel(frozen["file"]) == path,
                f"{arm} prompt path differs from the freeze record")
        require(digest == entry.get("prompt_sha256") == frozen["sha256"],
                f"{arm} prompt hash drift against the frozen card")
        texts[arm] = raw.decode("utf-8")
        hashes[arm] = digest
    return texts, prompts, hashes


def _read_gate(out: Path) -> dict:
    """The owner's sealed-go override, read from disk and hash-verified.

    This runner never creates or re-ingests a gate: the words must already
    be recorded (R7) before any send can happen.
    """
    gate_dir = orch.gate_dir_for(out, SEALED_GO_GATE)
    meta_path = gate_dir / "gate.json"
    require(meta_path.is_file(),
            f"missing {meta_path}; the owner's sealed-go override "
            f"(gate {SEALED_GO_GATE}) is a precondition for opening")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    require(meta.get("status") == "answered",
            f"gate {SEALED_GO_GATE} is not answered "
            f"(status={meta.get('status')!r}); refusing to open the box")
    answers = meta.get("answers") or {}
    for key in ("Q1", "Q2"):
        require(isinstance(answers.get(key), str) and answers[key].strip(),
                f"gate {SEALED_GO_GATE} answer {key} is empty; the owner's "
                "decision must be recorded in plain words")
    answers_path = gate_dir / "answers.txt"
    require(answers_path.is_file(), f"missing {answers_path}")
    require(hashlib.sha256(answers_path.read_bytes()).hexdigest()
            == meta.get("answer_file_sha256"),
            "answers.txt hash differs from the ingested gate record")
    return meta


def _held_manifest(out: Path, split: dict):
    path = out / MANIFEST_NAME
    require(path.is_file(), f"missing held manifest: {path}")
    entries = [json.loads(line) for line in
               path.read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(entries) == split["held_back"]["boxes"],
            "held manifest count differs from split.json")
    require(len({e["crop_id"] for e in entries}) == len(entries),
            "duplicate crop_id in the held manifest")
    for e in entries:
        require(set(e) == stage.MANIFEST_KEYS,
                "the held manifest grew a field outside the label-free schema")
        rel = PurePosixPath(e["file"])
        require(not rel.is_absolute() and ".." not in rel.parts
                and rel.parts[0] == "staged_held",
                f"held crop path is outside staged_held/: {e['file']!r}")
    return entries, sha256(path)


def _build_plan(ctx, require_unopened: bool = True) -> dict:
    """Every precondition, checked by code before any send. Read-only."""
    out = ctx.out_dir
    assert_outside_dataset(out, ctx.dataset_dir)
    split_path = out / "split.json"
    require(split_path.is_file(), f"missing {split_path}; run ticket 07 first")
    split = json.loads(split_path.read_text(encoding="utf-8"))
    require(split.get("seed"), "split.json records no seed")

    freeze, candidate = _load_freeze(out, ctx.class_name)
    texts, prompts, hashes = _verify_card(out, freeze, ctx.class_name)
    gate = _read_gate(out)
    rd.verify_fixed_policy(out)               # ticket-08 policy is binding
    manifest, manifest_sha = _held_manifest(out, split)
    prep = json.loads((out / "dry_run_prep.json").read_text(encoding="utf-8"))

    if require_unopened:
        require(not (out / MARKER_NAME).exists(),
                "box_opened.json exists: the sealed box opens once and never "
                "again; re-open refused (zero sends)")
        require(not (out / SCORES_NAME).exists(),
                "sealed_scores.json exists without a box_opened marker — "
                "inconsistent state; quarantine, never re-send")
    return {
        "split": split, "freeze": freeze, "candidate": candidate,
        "freeze_sha": sha256(out / "hitl" / "freeze.json"),
        "texts": texts, "prompts": prompts, "prompt_hashes": hashes,
        "gate": gate, "manifest": manifest, "manifest_sha": manifest_sha,
        "prep": prep,
    }


def _run_context(ctx, plan: dict) -> rm.MatrixRunContext:
    candidate = plan["candidate"]
    gate = plan["gate"]
    return rm.MatrixRunContext(
        ctx=ctx,
        working_source_dir=ctx.out_dir,
        output_dir=ctx.out_dir,
        manifest=plan["manifest"],
        split=plan["split"],
        manifest_sha256=plan["manifest_sha"],
        prompt_sha256=dict(plan["prompt_hashes"]),
        texts=plan["texts"],
        prompts=plan["prompts"],
        prep=plan["prep"],
        ticket=TICKET,
        purpose="diagnostic sealed opening (owner plan-§7 override); the "
                "verdict stays REFUSED and the sealed number is informational",
        owner_decisions={
            "sealed_go": {
                "gate": SEALED_GO_GATE,
                "answers": gate.get("answers", {}),
                "answer_file_sha256": gate.get("answer_file_sha256"),
                "answer_channel": gate.get("answer_channel"),
                "answered": gate.get("answered"),
                "note": "the owner's §7 override, read from the gate file and "
                        "hash-verified before any send; recorded verbatim (R7)",
            },
        },
        seed_metadata={
            "source": None,
            "records": 0,
            "verbatim": False,
            "resent": False,
            "prompt_sha256_matches_locked": True,
            "manifest_sha256_matches_current": True,
            "note": "no seed; the refused candidate arm is sent once per held "
                    "crop under the frozen card bundle",
        },
        matrix_arms=(candidate["arm"],),
        manifest_name=MANIFEST_NAME,
        split_side="held_back",
        log_name=LOG_NAME,
        meta_name=META_NAME,
        crops_key="held_crops",
    )


# ------------------------------------------------------------------- marker


def _create_once(path: Path, payload: bytes) -> None:
    require(not path.exists(), f"created once and never overwritten: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".box-opened-", suffix=".json", dir=path.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        temporary.write_bytes(payload)
        require(temporary.read_bytes() == payload,
                "temporary marker write did not verify")
        os.replace(temporary, path)
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise


def _write_marker(out: Path, plan: dict, result: rm.RunResult) -> None:
    candidate = plan["candidate"]
    payload = {
        "ticket": TICKET,
        "class": plan["freeze"]["class"],
        "opened_at": rm.now(),
        "opened_by": "scripts/run_sealed_confirmation.py",
        "owner_decision": plan["gate"].get("answers", {}),
        "answer_file_sha256": plan["gate"].get("answer_file_sha256"),
        "arm": candidate["arm"],
        "dial": candidate["threshold"],
        "card_version": plan["freeze"]["final_card"]["version"],
        "freeze_sha256": plan["freeze_sha"],
        "manifest_sha256": plan["manifest_sha"],
        "held_back_boxes": len(plan["manifest"]),
        "held_back_images": plan["split"]["held_back"]["images"],
        "records": result.matrix["logged_pairs"],
        "requests_this_invocation": result.requests_this_invocation,
        "verdict": "REFUSED",
        "note": "The sealed box opens once. This record is the timestamp; "
                "never re-open. Diagnostic only by the owner's plan-§7 "
                "override (2026-11-12); the sealed number is informational.",
    }
    _create_once(out / MARKER_NAME,
                 (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    print(f"Wrote {MARKER_NAME} (create-once): the box is open, exactly once.")


# ------------------------------------------------- identity re-derivation


def _rederive(out: Path, split: dict) -> list[dict]:
    """Re-derive the held identity from the split seed; prove it by bytes.

    LOCAL ONLY, in the score phase after the replies exist. The proof is
    byte-equality of the re-derived working mapping against the committed
    mapping_working.json, and of the re-derived held manifest against
    manifest_held.jsonl. Labels come from the preflight status, never from
    anything the server saw.
    """
    pf, spent, spent_sha = stage_split.load_inputs(out)
    require(spent_sha == split["spent_set_sha256"], "spent set lock drift")
    require(stage_split.canonical_sha(out / "preflight.json")
            == split["preflight_sha256"], "preflight hash lock drift")
    pool = stage_split.pool_from_preflight(pf, spent)
    require(len(pool) == split["eligible"]["boxes"]
            and stage_split.eligibility_sha(pool)
            == split["eligible"]["box_ids_sha256"],
            "eligible pool differs from the split record")
    working, held, _units = stage_split.compute_split(pool, split["seed"])
    require((len(working), len(held))
            == (split["working"]["images"], split["held_back"]["images"]),
            "the recorded seed does not reproduce the split")
    ids = stage.allocate_crop_ids(pool)
    require(not any(out.glob("mapping_held*")),
            "a held mapping file exists — sealed hygiene violation")

    def side_entries(images, rel_dir):
        for box in sorted((b for b in pool if b.image in images),
                          key=lambda b: ids[b.box_id]):
            cid = ids[box.box_id]
            staged = out / rel_dir / f"{cid}.jpg"
            require(staged.is_file(),
                    f"missing staged crop for the identity proof: {staged}")
            yield box, cid, staged.read_bytes()

    working_entries = []
    for box, cid, data in side_entries(working, stage_split.WORKING_DIR):
        working_entries.append({
            "crop_id": cid, "box_id": box.box_id, "image": box.image,
            "box_index": box.index, "status": box.status,
            "source_crop": box.crop_display,
            "staged": f"{stage_split.WORKING_DIR}/{cid}.jpg",
            "sha256": hashlib.sha256(data).hexdigest(),
        })
    committed = json.loads(
        (out / "mapping_working.json").read_text(encoding="utf-8"))["entries"]
    require(working_entries == committed,
            "the re-derived working mapping is not byte-equal to "
            "mapping_working.json — held identity cannot be proven; FATAL")

    held_mapping, held_manifest = [], []
    for box, cid, data in side_entries(held, stage_split.HELD_DIR):
        digest = hashlib.sha256(data).hexdigest()
        width, height = stage.image_size(out / stage_split.HELD_DIR / f"{cid}.jpg")
        held_mapping.append({
            "crop_id": cid, "box_id": box.box_id, "image": box.image,
            "box_index": box.index, "status": box.status,
            "source_crop": box.crop_display,
            "staged": f"{stage_split.HELD_DIR}/{cid}.jpg",
            "sha256": digest,
        })
        held_manifest.append({
            "crop_id": cid, "file": f"{stage_split.HELD_DIR}/{cid}.jpg",
            "sha256": digest, "bytes": len(data),
            "width": width, "height": height,
        })
    committed_manifest = [json.loads(line) for line in
                          (out / MANIFEST_NAME).read_text(encoding="utf-8")
                          .splitlines() if line.strip()]
    require(held_manifest == committed_manifest,
            "the re-derived held manifest differs from manifest_held.jsonl "
            "— held identity cannot be proven; FATAL")
    return held_mapping


# ------------------------------------------------------------------ scoring


def apply_downgrade_rules(sealed: dict, working: dict):
    """Plan §11.1, verbatim from the Phase 0 scorer (score_sealed.py)."""
    w_fa = working["false_accept"]["rate"]
    s_fa = sealed["false_accept"]["rate"]
    fa_rule = {
        "rule": "sealed FA > 2x working FA AND sealed FA > 2%",
        "working_fa": w_fa,
        "sealed_fa": s_fa,
        "triggered": bool(s_fa is not None and w_fa is not None
                          and s_fa > 2 * w_fa and s_fa > 0.02),
    }
    w_flag = working["flag"]["rate"]
    s_flag = sealed["flag"]["rate"]
    flag_rule = {
        "rule": "sealed flag rate > working flag rate + 10 points",
        "working_flag_rate": w_flag,
        "sealed_flag_rate": s_flag,
        "delta_points": None if s_flag is None or w_flag is None
        else round((s_flag - w_flag) * 100, 2),
        "triggered": bool(s_flag is not None and w_flag is not None
                          and s_flag > w_flag + 0.10),
    }
    n_down = int(fa_rule["triggered"]) + int(flag_rule["triggered"])
    final = score_sealed.downgrade(working["classification"], n_down)
    return {"fa_rule": fa_rule, "flag_rule": flag_rule,
            "levels_downgraded": n_down}, final


def _score(ctx, plan: dict, scored_at: str | None = None) -> dict:
    """Local-only scoring at the frozen candidate dial. No sweep, no tuning."""
    out = ctx.out_dir
    require((out / MARKER_NAME).is_file(),
            "the sealed box has not been opened; nothing to score")
    candidate = plan["candidate"]
    arm, dial = candidate["arm"], candidate["threshold"]

    run_meta = json.loads((out / META_NAME).read_text(encoding="utf-8"))
    require(run_meta.get("ticket") == TICKET,
            "sealed_run.json is not the ticket-14 diagnostic opening")
    require(run_meta["matrix"]["complete"],
            "the sealed run is incomplete; scoring refuses")
    require(run_meta["manifest_sha256"] == plan["manifest_sha"],
            "held manifest hash differs from the sealed run metadata")

    rows = safety.read_log(out / LOG_NAME)
    manifest_by_id = {e["crop_id"]: e for e in plan["manifest"]}
    require(len(rows) == len(manifest_by_id),
            f"expected {len(manifest_by_id)} sealed records, got {len(rows)}")
    require({r["crop_id"] for r in rows} == set(manifest_by_id),
            "sealed log crop set differs from the held manifest")
    items = []
    for r in sorted(rows, key=lambda r: r["crop_id"]):
        require(r["arm"] == arm, f"non-candidate arm in the sealed log: {r['crop_id']}")
        require(r["prompt_sha256"] == plan["prompt_hashes"][arm],
                f"prompt hash mismatch at {r['crop_id']}")
        require(r["temperature"] == dry_run.TEMPERATURE,
                f"temperature mismatch at {r['crop_id']}")
        require(r["max_model_len"] == dry_run.DEFAULT_WINDOW,
                f"window mismatch at {r['crop_id']}")
        require(r["image_max_side"] == 0,
                f"native-bytes policy violated at {r['crop_id']}")
        require(r["reply_json_ok"] is True and r["fits_context"] is True,
                f"invalid or overflowing record at {r['crop_id']}")
        entry = manifest_by_id[r["crop_id"]]
        require(sha256(out / entry["file"]) == entry["sha256"],
                f"staged held bytes drift at {r['crop_id']}")
        reply = json.loads(r["raw"])
        require(reply["verdict"] in ("good", "bad", "uncertain"),
                f"unknown verdict at {r['crop_id']}")
        require(0.0 <= reply["confidence"] <= 1.0,
                f"confidence out of range at {r['crop_id']}")
        items.append({"crop_id": r["crop_id"], "file": r["file"],
                      "reply": reply})

    # Labels join HERE, locally, after the replies exist — hash-verified.
    held_mapping = _rederive(out, plan["split"])
    mapping_by_id = {e["crop_id"]: e for e in held_mapping}
    require(set(mapping_by_id) == set(manifest_by_id),
            "re-derived held identity differs from the manifest crop set")
    examples = json.loads(
        (out / "mapping_examples.json").read_text(encoding="utf-8"))["entries"]
    example_images = {e["image"] for e in examples}
    example_box_ids = {e["box_id"] for e in examples}
    require(not ({e["box_id"] for e in held_mapping} & example_box_ids),
            "a held-back box is an example box — FATAL")
    for item in items:
        entry = mapping_by_id[item["crop_id"]]
        require(entry["status"] in ("good", "bad"),
                f"unscorable status at {item['crop_id']}")
        reply = item.pop("reply")
        item.update({
            "image": entry["image"], "box_index": entry["box_index"],
            "status": entry["status"], "verdict": reply["verdict"],
            "confidence": reply["confidence"],
            "seen_class": reply.get("seen_class"),
            "reason": reply.get("reason"), "checklist": reply.get("checklist"),
        })

    ss = plan["freeze"]["source_scores"]
    scores_path = out / _safe_rel(ss["file"])
    require(sha256(scores_path) == ss["sha256"],
            "the frozen source scores changed — the dial is frozen")
    working_scores = json.loads(scores_path.read_text(encoding="utf-8"))
    require(working_scores.get("class") == ctx.class_name,
            "source scores class differs")

    print(f"Validated: {len(items)} sealed {arm} records; prompt/manifest/"
          "freeze hashes match.")
    print(f"Fixed dial applied unchanged: t={dial} ({arm}, {CARRIED_COLUMN}). "
          "No sweep, no re-tuning.")
    print(f"Identity re-derived from split seed {plan['split']['seed']}: "
          f"working mapping byte-equal ({plan['split']['working']['boxes']} "
          f"entries), held manifest byte-equal ({len(held_mapping)} entries). "
          "Labels joined locally after replies, hash-verified.")

    columns = {}
    for column in COLUMNS:
        working = working_scores["arms"][arm][column]["dial"]["decision_1pct"]
        require(working["threshold"] == dial,
                f"working {column} decision dial differs from the frozen "
                "candidate dial")
        col_items = score_measurement.column_items(items, column, example_images)
        dropped = sorted(i["crop_id"] for i in items
                         if i["image"] in example_images)
        sealed = scoring.score(col_items, dial)
        sealed_class = score_sealed.classify_at_dial(sealed)
        rules, final = apply_downgrade_rules(sealed, working)
        columns[column] = {
            "population": {"n_all": sealed["n_all"],
                           "n_good": sealed["n_good"],
                           "n_bad": sealed["n_bad"],
                           "dropped_crop_ids": dropped if column == "strict" else []},
            "sealed_at_dial": {**sealed, "classification": sealed_class},
            "working_at_dial": working,
            "comparison": {m: {"working": working[m], "sealed": sealed[m]}
                           for m in METRICS},
            "downgrade_rules": rules,
            "final_classification": final,
            "uncertain": score_measurement.uncertain_split(col_items, ctx.class_name),
            "fr_at_dial": scoring.fr_at_dial(col_items, dial),
            "raw_false_accepts": score_measurement.raw_false_accepts(col_items),
        }
        print(f"\n=== {column}: working vs sealed at t={dial} "
              "(Wilson 95% both sides) ===")
        if column == "strict":
            print(f"Strict column drops {len(dropped)} crops from example "
                  f"images: {dropped}")
        for metric in METRICS:
            print(f"{metric:>13}: working {score_sealed.fmt_rate(working[metric])} "
                  f"| sealed {score_sealed.fmt_rate(sealed[metric])}")
        print(f"population: working n={working['n_all']} "
              f"(good {working['n_good']} / bad {working['n_bad']}) | "
              f"sealed n={sealed['n_all']} (good {sealed['n_good']} / "
              f"bad {sealed['n_bad']})")
        print(f"bar at the dial: working -> {working['classification']} "
              f"(provisional) | sealed -> {sealed_class}")
        print(f"FA rule  : {rules['fa_rule']['rule']} -> "
              f"triggered={rules['fa_rule']['triggered']}")
        print(f"flag rule: {rules['flag_rule']['rule']} -> "
              f"triggered={rules['flag_rule']['triggered']}")
        print(f"Downgrades: {rules['levels_downgraded']}; working "
              f"{working['classification']} (provisional) -> final {final} "
              "(provisional, informational)")
        fr = columns[column]["fr_at_dial"]
        print(f"FR at the dial: {score_sealed.fmt_rate(fr)} vs ceiling "
              f"{fr['ceiling']} -> breach={fr['breach']} (informational)")

    carried = columns[CARRIED_COLUMN]
    payload = {
        "schema": 1,
        "generated_by": "scripts/run_sealed_confirmation.py",
        "ticket": TICKET,
        "class": ctx.class_name,
        "scored_at": scored_at or rm.now(),
        "diagnostic_only": True,
        "owner_override": plan["gate"].get("answers", {}),
        "verdict": "REFUSED",
        "verdict_note": "the carry-forward refused at the round cap stands; "
                        "the sealed number is informational (owner plan-§7 "
                        "override, 2026-11-12) and can never promote the verdict",
        "arm": arm,
        "dial": dial,
        "retuned": False,
        "card_version": plan["freeze"]["final_card"]["version"],
        "freeze_sha256": plan["freeze_sha"],
        "source_scores": ss,
        "inputs": {
            "sealed_log_sha256": sha256(out / LOG_NAME),
            "manifest_held_sha256": plan["manifest_sha"],
            "sealed_run": META_NAME,
            "box_opened": MARKER_NAME,
        },
        "identity_proof": {
            "method": "split seed re-derivation (stage_split), byte-equal",
            "seed": plan["split"]["seed"],
            "working_mapping_entries": plan["split"]["working"]["boxes"],
            "held_manifest_entries": len(held_mapping),
        },
        "columns": columns,
        "headline": {
            "column": CARRIED_COLUMN,
            "working_classification": carried["working_at_dial"]["classification"],
            "sealed_final_classification": carried["final_classification"],
            "provisional": True,
            "note": "the headline stays the working-set number, labelled "
                    "provisional; the sealed box is a diagnostic, not a "
                    "certification",
        },
        "honest_limit": f"{len(items)} held crops detect gross overfitting "
                        "only; they cannot certify 1% (plan §5).",
    }
    stage.write_json(out / SCORES_NAME, payload)
    print(f"\nVerdict: REFUSED (unchanged). Sealed diagnostic final: "
          f"{carried['final_classification']} (provisional, informational).")
    print(f"Wrote {SCORES_NAME}")
    return payload


# ----------------------------------------------------------------- commands


def preflight(ctx) -> int:
    """Strictly read-only, zero-send proof of every opening precondition."""
    plan = _build_plan(ctx)
    candidate = plan["candidate"]
    print("=== SEALED OPENING PREFLIGHT (ticket 14a build; read-only, "
          "zero sends) ===")
    print(f"Freeze: round-cap, carry-forward REFUSED; candidate "
          f"{candidate['arm']} @ dial {candidate['threshold']} "
          "(evidence only — there is no carry_forward.json)")
    print(f"Owner override (gate {SEALED_GO_GATE}, verbatim): "
          f"{plan['gate'].get('answers')}")
    print(f"Card {plan['freeze']['final_card']['version']} hash-verified "
          "against the freeze; prompt hashes over raw bytes:")
    for arm in dry_run.ARMS:
        print(f"  {arm}: {plan['prompt_hashes'][arm]}")
    print(f"Image policy: max_side=0, native bytes; window "
          f"{dry_run.DEFAULT_WINDOW}; temperature {dry_run.TEMPERATURE}")
    print(f"Held crops to send: {len(plan['manifest'])} "
          f"({plan['split']['held_back']['images']} images), "
          f"{candidate['arm']} only, exactly once each")
    print("box_opened.json absent: the box has never been opened.")
    print("ZERO SENDS in this ticket; the server stays stopped.")
    return 0


def run(ctx, client=None) -> int:
    out = ctx.out_dir
    marker, scores = out / MARKER_NAME, out / SCORES_NAME
    if marker.exists() and scores.exists():
        raise SealedError(
            "the sealed box opens once and never again: box_opened.json and "
            "sealed_scores.json both exist; re-open REFUSED (zero sends)")
    if marker.exists():
        plan = _build_plan(ctx, require_unopened=False)
        rows = safety.read_log(out / LOG_NAME)
        report = rm.matrix_report(plan["manifest"], (), rows,
                                  (plan["candidate"]["arm"],), "held_crops")
        require(report["complete"],
                "box_opened.json exists but the sealed log is incomplete — "
                "tampered or corrupted; quarantine, never re-send")
        require((out / META_NAME).is_file(),
                "missing sealed_run.json after the opening")
        print("Box already opened once; finishing the local score only "
              "(zero sends).")
        _score(ctx, plan)
        return 0
    plan = _build_plan(ctx)
    result = rm.run_matrix(_run_context(ctx, plan),
                           (plan["candidate"]["arm"],), (), client)
    if not result.success:
        return 1
    _write_marker(out, plan, result)
    _score(ctx, plan)
    return 0


def score(ctx, scored_at: str | None = None) -> int:
    require((ctx.out_dir / MARKER_NAME).is_file(),
            "the sealed box has not been opened; run the opening first")
    plan = _build_plan(ctx, require_unopened=False)
    _score(ctx, plan, scored_at)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="open the sealed box once, then score")
    pipeline.add_class_args(p_run)
    p_pf = sub.add_parser("preflight",
                          help="read-only, zero-send precondition proof")
    pipeline.add_class_args(p_pf)
    p_score = sub.add_parser("score", help="local-only re-score (no sends)")
    pipeline.add_class_args(p_score)
    p_score.add_argument("--scored-at", default=None,
                         help="override the scored_at timestamp")
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    try:
        if args.cmd == "run":
            return run(ctx)
        if args.cmd == "preflight":
            return preflight(ctx)
        return score(ctx, args.scored_at)
    except (SealedError, rm.MeasurementError, dry_run.DryRunError,
            rd.DiscoveryError, IntegrityError, ValueError, KeyError) as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
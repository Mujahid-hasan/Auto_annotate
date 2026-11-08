#!/usr/bin/env python3
"""Phase 0 telehandler ticket 07: discovery pass, then measurement, working set only.

Discovery runs arm A on all 823 working crops. Measurement runs both arms; with
--seed-discovery the arm-A discovery records become the arm-A measurement records
(nothing is re-sent) and only arm B is requested. --fresh runs both arms from
scratch (used only if the definition was amended after discovery).

One crop per request. Every raw reply is stored verbatim with prompt hash, arm,
crop identity and token usage. Failures are retried (3 attempts) and counted in
a failures log; pairs still missing at the end are reported and exit non-zero.
Resumable: (crop_id, arm) pairs already in the log are skipped.

The held-back set is never read: only manifest_working.jsonl is consumed, and its
823 entries are checked against split.json. Human labels are never read here.
"""
import argparse
import base64
import hashlib
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from PIL import Image
from openai import OpenAI

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "reports" / "phase0" / "telehandler"
MANIFEST = BASE / "manifest_working.jsonl"
SPLIT = BASE / "split.json"
EXAMPLES_MAPPING = BASE / "mapping_examples.json"
PROMPTS_JSON = BASE / "prompts.json"
DECISION_BAR = REPO / "docs" / "verification" / "telehandler-decision-bar.md"

URL = "http://192.168.55.23:9013/v1"
MODEL = "qwen3-vl-verification"
MAX_MODEL_LEN = 4096
MAX_TOKENS = 512
MAX_SIDE = 1024
TEMPERATURE = 0.1  # owner decision 2026-11-08: matches tickets 02/06
WORKING_BOXES = 823
ATTEMPTS = 3

OWNER_DECISIONS = {
    "date": "2026-11-08",
    "discovery_arm": "arm-a only; if no cluster, discovery arm-A records seed measurement",
    "temperature": TEMPERATURE,
    "note": "Plan §7 says 0.0; owner chose 0.1 for consistency with resolved tickets 02/06.",
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load_manifest():
    with open(MANIFEST) as f:
        entries = [json.loads(line) for line in f if line.strip()]
    split = json.loads(SPLIT.read_text())
    if len(entries) != WORKING_BOXES or split["working"]["boxes"] != WORKING_BOXES:
        sys.exit(f"FATAL: manifest has {len(entries)} entries, split says "
                 f"{split['working']['boxes']}, expected {WORKING_BOXES}")
    ids = [e["crop_id"] for e in entries]
    if len(set(ids)) != len(ids):
        sys.exit("FATAL: duplicate crop_id in working manifest")
    for e in entries:
        if not e["file"].startswith("staged/"):
            sys.exit(f"FATAL: manifest file outside staged/: {e['file']}")
    return entries, split


def verify_prompts(arms):
    meta = json.loads(PROMPTS_JSON.read_text())
    prompts = {}
    for arm in arms:
        key = arm.replace("-", "_")
        raw = (BASE / meta[key]["file"]).read_bytes()
        actual = sha256_bytes(raw)
        if actual != meta[key]["prompt_sha256"]:
            sys.exit(f"FATAL: {arm} prompt hash mismatch: {actual} != staged {meta[key]['prompt_sha256']}")
        prompts[arm] = (raw.decode("utf-8"), actual)
    print(f"Prompt hashes verified against prompts.json: {', '.join(arms)}")
    return prompts, meta


def encode_image(path):
    with Image.open(path) as img:
        original = img.size
        img = img.convert("RGB")
        if max(img.size) > MAX_SIDE:
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return base64.b64encode(buf.getvalue()).decode("utf-8"), original, img.size


def image_part(b64):
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def load_examples(prompts_meta):
    entries = json.loads(EXAMPLES_MAPPING.read_text())["entries"]
    entries.sort(key=lambda e: e["slot"])
    staged_hashes = {e["slot"]: e["sha256"] for e in prompts_meta["arm_b"]["examples"]}
    if len(entries) != 10 or set(staged_hashes) != {e["slot"] for e in entries}:
        sys.exit("FATAL: expected 10 example slots matching prompts.json")
    examples = []
    for e in entries:
        data = (BASE / e["staged"]).read_bytes()
        if sha256_bytes(data) != staged_hashes[e["slot"]]:
            sys.exit(f"FATAL: example {e['slot']} staged bytes do not match prompts.json hash")
        b64, original, sent = encode_image(BASE / e["staged"])
        examples.append((e["slot"], b64))
    print("Loaded and hash-verified 10 example images for arm B")
    return examples


def build_content(arm, prompt_text, crop_b64, examples):
    if arm == "arm-a":
        return [image_part(crop_b64), {"type": "text", "text": prompt_text}], 1
    content = [{"type": "text", "text": prompt_text}]
    for slot, ex_b64 in examples:
        content.append({"type": "text", "text": f"Example {slot}:"})
        content.append(image_part(ex_b64))
    content.append({"type": "text", "text": "Crop to judge:"})
    content.append(image_part(crop_b64))
    return content, 1 + len(examples)


def request_with_retries(client, content, crop_id, arm, pass_name, failures_path):
    errors = []
    for attempt in range(1, ATTEMPTS + 1):
        t0 = time.perf_counter()
        try:
            resp = client.chat.completions.create(
                model=MODEL,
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
                "response_id": resp.id,
                "raw": resp.choices[0].message.content,
            }, attempt, errors
        except Exception as exc:
            err = {"ts": now(), "pass": pass_name, "crop_id": crop_id, "arm": arm,
                   "attempt": attempt, "error": f"{type(exc).__name__}: {exc}"}
            errors.append(err)
            with open(failures_path, "a") as f:
                f.write(json.dumps(err) + "\n")
            print(f"  RETRY {crop_id} {arm} attempt {attempt}/{ATTEMPTS}: {err['error']}",
                  file=sys.stderr)
            if attempt < ATTEMPTS:
                time.sleep(2 * attempt)
    return None, ATTEMPTS, errors


def load_done(out_path):
    done = set()
    rows = []
    if out_path.exists():
        with open(out_path) as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    done.add((r["crop_id"], r["arm"]))
                    rows.append(r)
    return done, rows


def decision_bar_record():
    raw = DECISION_BAR.read_bytes()
    return {
        "file": "docs/verification/telehandler-decision-bar.md",
        "date": "2026-11-08",
        "sha256": sha256_bytes(raw),
        "text": raw.decode("utf-8"),
    }


def seed_from_discovery(raw_path, done, rows, arm_a_sha):
    disc_path = BASE / "discovery.jsonl"
    if not disc_path.exists():
        sys.exit("FATAL: --seed-discovery given but discovery.jsonl does not exist")
    disc_rows = []
    with open(disc_path) as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                if r["arm"] == "arm-a":
                    disc_rows.append(r)
    ids = [r["crop_id"] for r in disc_rows]
    if len(disc_rows) != WORKING_BOXES or len(set(ids)) != WORKING_BOXES:
        sys.exit(f"FATAL: discovery log has {len(disc_rows)} arm-A rows "
                 f"({len(set(ids))} unique), expected {WORKING_BOXES}; cannot seed")
    for r in disc_rows:
        if r["prompt_sha256"] != arm_a_sha:
            sys.exit("FATAL: discovery arm-A prompt hash differs from current prompts.json; "
                     "the definition changed — use --fresh instead of --seed-discovery")
        if r.get("temperature") != TEMPERATURE:
            sys.exit("FATAL: discovery temperature differs from the measurement setting")
    seeded = 0
    with open(raw_path, "a") as f:
        for r in disc_rows:
            if (r["crop_id"], "arm-a") in done:
                continue
            f.write(json.dumps(r) + "\n")
            done.add((r["crop_id"], "arm-a"))
            rows.append(r)
            seeded += 1
    print(f"Seeded {seeded} arm-A records from discovery.jsonl (not re-sent)")
    return seeded


def run_pass(pass_name, arms, out_path, failures_path, entries, prompts, prompts_meta,
             examples, seed_discovery):
    done, rows = load_done(out_path)
    seeded = 0
    if seed_discovery:
        seeded = seed_from_discovery(out_path, done, rows, prompts["arm-a"][1])
    if done:
        print(f"Resuming: {len(done)} records already in {out_path.name}")

    # trust_env=False: LAN server; a bare "::1" in NO_PROXY breaks this httpx version
    client = OpenAI(base_url=URL, api_key="not-needed",
                    http_client=httpx.Client(trust_env=False, timeout=180))

    started = now()
    n_requests = 0
    n_retries = 0
    n_failed_pairs = 0
    downscaled = []
    expected = {(e["crop_id"], arm) for e in entries for arm in arms}

    for i, e in enumerate(entries):
        crop_path = BASE / e["file"]
        data = crop_path.read_bytes()
        if sha256_bytes(data) != e["sha256"]:
            sys.exit(f"FATAL: staged crop bytes do not match manifest hash: {e['crop_id']}")
        b64, original, sent = encode_image(crop_path)
        if original != sent:
            downscaled.append({"crop_id": e["crop_id"], "original": list(original),
                               "sent": list(sent)})
            print(f"  {e['crop_id']} downscaled {original} -> {sent}")

        for arm in arms:
            if (e["crop_id"], arm) in done:
                continue
            prompt_text, prompt_sha = prompts[arm]
            content, n_images = build_content(arm, prompt_text, b64, examples)
            info, attempts, errors = request_with_retries(
                client, content, e["crop_id"], arm, pass_name, failures_path)
            n_retries += attempts - 1
            if info is None:
                n_failed_pairs += 1
                print(f"  FAILED {e['crop_id']} {arm} after {ATTEMPTS} attempts; "
                      f"pair left unlogged, rerun to retry", file=sys.stderr)
                continue

            fits = info["prompt_tokens"] + MAX_TOKENS <= MAX_MODEL_LEN
            try:
                json.loads(info["raw"])
                reply_json_ok = True
            except (ValueError, TypeError):
                reply_json_ok = False
            row = {
                "crop_id": e["crop_id"],
                "file": e["file"],
                "width": e["width"],
                "height": e["height"],
                "arm": arm,
                "pass": pass_name,
                "prompt_sha256": prompt_sha,
                "n_images": n_images,
                "original_size": list(original),
                "sent_size": list(sent),
                "downscaled": original != sent,
                "prompt_tokens": info["prompt_tokens"],
                "completion_tokens": info["completion_tokens"],
                "total_tokens": info["total_tokens"],
                "latency_s": info["latency_s"],
                "attempts": attempts,
                "response_id": info["response_id"],
                "reply_json_ok": reply_json_ok,
                "temperature": TEMPERATURE,
                "max_tokens": MAX_TOKENS,
                "max_model_len": MAX_MODEL_LEN,
                "ts": now(),
                "raw": info["raw"],
            }
            with open(out_path, "a") as f:
                f.write(json.dumps(row) + "\n")
            rows.append(row)
            done.add((e["crop_id"], arm))
            n_requests += 1
            if not fits:
                print(f"FATAL: {arm} exceeds the {MAX_MODEL_LEN}-token context window "
                      f"(prompt {info['prompt_tokens']} + max_tokens {MAX_TOKENS}). Stopping.",
                      file=sys.stderr)
                return 1
            if n_requests % 50 == 0 or not reply_json_ok:
                print(f"  {i+1}/{len(entries)} {e['crop_id']} {arm}: "
                      f"prompt={info['prompt_tokens']} completion={info['completion_tokens']} "
                      f"latency={info['latency_s']}s json_ok={reply_json_ok}")

    missing = expected - done
    by_arm = {}
    for arm in arms:
        arm_rows = [r for r in rows if r["arm"] == arm]
        pt = [r["prompt_tokens"] for r in arm_rows]
        lat = [r["latency_s"] for r in arm_rows]
        by_arm[arm] = {
            "records": len(arm_rows),
            "prompt_tokens_max": max(pt) if pt else None,
            "prompt_tokens_avg": round(sum(pt) / len(pt), 1) if pt else None,
            "latency_avg_s": round(sum(lat) / len(lat), 2) if lat else None,
            "invalid_json_replies": sum(1 for r in arm_rows if not r.get("reply_json_ok", True)),
        }

    meta = {
        "ticket": "07-discovery-then-full-run",
        "pass": pass_name,
        "started_at": started,
        "finished_at": now(),
        "model": MODEL,
        "url": URL,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        "max_model_len": MAX_MODEL_LEN,
        "max_side": MAX_SIDE,
        "owner_decisions": OWNER_DECISIONS,
        "decision_bar": decision_bar_record(),
        "working_boxes": WORKING_BOXES,
        "held_back_boxes_never_read": json.loads(SPLIT.read_text())["held_back"]["boxes"],
        "manifest_sha256": sha256_bytes(MANIFEST.read_bytes()),
        "prompt_sha256": {arm: prompts[arm][1] for arm in arms},
        "example_sha256": prompts_meta["arm_b"]["examples"] if "arm-b" in arms else [],
        "arms_requested": list(arms),
        "seeded_arm_a_from_discovery": seeded,
        "requests_this_invocation": n_requests,
        "retries_this_invocation": n_retries,
        "failed_pairs_this_invocation": n_failed_pairs,
        "missing_pairs": sorted([list(p) for p in missing]),
        "downscaled": downscaled,
        "arms": by_arm,
        "log": out_path.name,
        "failures_log": failures_path.name,
    }
    meta_path = BASE / f"{pass_name}_run.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")

    print(f"\n=== {pass_name.upper()} SUMMARY ===")
    print(f"Records: {len(done)}/{len(expected)} expected pairs")
    for arm, s in by_arm.items():
        print(f"{arm}: records={s['records']} prompt_tokens max={s['prompt_tokens_max']} "
              f"avg={s['prompt_tokens_avg']} latency avg={s['latency_avg_s']}s "
              f"invalid_json={s['invalid_json_replies']}")
    print(f"Requests this invocation: {n_requests}; retries: {n_retries}; "
          f"failed pairs: {n_failed_pairs}; still missing: {len(missing)}")
    print(f"Decision bar recorded: {meta['decision_bar']['file']} "
          f"(dated {meta['decision_bar']['date']}, sha256 {meta['decision_bar']['sha256'][:12]}...)")
    print(f"Metadata: {meta_path}")
    if missing:
        print("INCOMPLETE: rerun to retry the missing pairs.", file=sys.stderr)
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pass_name", choices=["discovery", "measurement"])
    ap.add_argument("--seed-discovery", action="store_true",
                    help="measurement only: reuse discovery arm-A records, send arm B only")
    ap.add_argument("--fresh", action="store_true",
                    help="measurement only: run both arms from scratch (after an amend)")
    args = ap.parse_args()

    entries, split = load_manifest()
    print(f"Working manifest: {len(entries)} crops; held-back {split['held_back']['boxes']} "
          f"boxes are never read or sent")

    if args.pass_name == "discovery":
        if args.seed_discovery or args.fresh:
            sys.exit("FATAL: --seed-discovery/--fresh apply to measurement only")
        arms = ("arm-a",)
        out = BASE / "discovery.jsonl"
        failures = BASE / "failures_discovery.jsonl"
        seed = False
    else:
        if args.seed_discovery == args.fresh:
            sys.exit("FATAL: measurement requires exactly one of --seed-discovery / --fresh")
        arms = ("arm-a", "arm-b")
        out = BASE / "raw.jsonl"
        failures = BASE / "failures_measurement.jsonl"
        seed = args.seed_discovery

    prompts, prompts_meta = verify_prompts(arms)
    examples = load_examples(prompts_meta) if "arm-b" in arms else []
    return run_pass(args.pass_name, arms, out, failures, entries, prompts, prompts_meta,
                    examples, seed)


if __name__ == "__main__":
    raise SystemExit(main())
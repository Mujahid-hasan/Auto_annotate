#!/usr/bin/env python3
"""Phase 0 telehandler dry run: 20 crops x 2 arms through Qwen3-VL at :9013.

Arm A sends the crop + definition prompt. Arm B sends the definition prompt,
the 10 labelled example images, then the crop (docs/verification/PHASE-0-PLAN.md §6).
Logs real prompt token usage and latency per request to dry_run.jsonl.
Resumable: (crop_id, arm) pairs already in the log are skipped.
"""
import argparse
import base64
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import httpx
from PIL import Image
from openai import OpenAI

import pipeline

REPO = Path(__file__).resolve().parent.parent

URL = "http://192.168.55.23:9013/v1"
MODEL = "qwen3-vl-verification"
MAX_MODEL_LEN = 4096
MAX_TOKENS = 512
MAX_SIDE = 1024
TEMPERATURE = 0.1

N_LARGEST = 10
N_MEDIAN = 10


def load_manifest(base):
    with open(base / "manifest_working.jsonl") as f:
        return [json.loads(line) for line in f if line.strip()]


def select_crops(entries, n_largest, n_median):
    """n_largest by area + n_median centered on the median, deduplicated."""
    sorted_e = sorted(entries, key=lambda e: e["width"] * e["height"], reverse=True)
    n = len(sorted_e)
    median_idx = n // 2
    half = n_median // 2
    median_set = sorted_e[max(0, median_idx - half):min(n, median_idx + half)]
    seen = set()
    selected = []
    for e in sorted_e[:n_largest] + median_set:
        if e["crop_id"] not in seen:
            seen.add(e["crop_id"])
            selected.append(e)
    return selected


def encode_image(path):
    with Image.open(path) as img:
        original = img.size
        img = img.convert("RGB")
        if max(img.size) > MAX_SIDE:
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return b64, original, img.size


def image_part(b64):
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}


def run_inference(client, content):
    t0 = time.perf_counter()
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
        "raw": resp.choices[0].message.content,
    }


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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--n-largest", type=int, default=N_LARGEST)
    ap.add_argument("--n-median", type=int, default=N_MEDIAN)
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    base = ctx.out_dir
    out = base / "dry_run.jsonl"
    summary_path = base / "dry_run_summary.json"

    prompts_meta = json.loads((base / "prompts.json").read_text())
    prompts = {}
    for arm, key in (("arm-a", "arm_a"), ("arm-b", "arm_b")):
        raw = (base / prompts_meta[key]["file"]).read_bytes()
        text = raw.decode("utf-8")
        actual = hashlib.sha256(raw).hexdigest()
        if actual != prompts_meta[key]["prompt_sha256"]:
            sys.exit(f"FATAL: {arm} prompt hash mismatch: {actual} != staged {prompts_meta[key]['prompt_sha256']}")
        prompts[arm] = (text, actual)
    print("Prompt hashes verified against prompts.json")

    entries = load_manifest(base)
    working_boxes = json.loads((base / "split.json").read_text())["working"]["boxes"]
    if len(entries) != working_boxes:
        sys.exit(f"FATAL: manifest has {len(entries)} entries, expected {working_boxes}")
    selected = select_crops(entries, args.n_largest, args.n_median)
    print(f"Selected {len(selected)} of {len(entries)} working crops "
          f"({args.n_largest} largest + {args.n_median} median)")

    example_entries = json.loads((base / "mapping_examples.json").read_text())["entries"]
    example_entries.sort(key=lambda e: e["slot"])
    examples = []
    for e in example_entries:
        b64, original, sent = encode_image(base / e["staged"])
        if original != sent:
            print(f"  example {e['slot']} downscaled {original} -> {sent}")
        examples.append((e["slot"], b64, original, sent))
    print(f"Loaded {len(examples)} example images for arm B")

    done, results = load_done(out)
    if done:
        print(f"Resuming: {len(done)} requests already logged")

    # trust_env=False: LAN server; a bare "::1" in NO_PROXY breaks this httpx version
    client = OpenAI(base_url=URL, api_key="not-needed",
                    http_client=httpx.Client(trust_env=False, timeout=180))

    n_requests = 0
    for i, e in enumerate(selected):
        crop_path = base / e["file"]
        if not crop_path.exists():
            sys.exit(f"FATAL: missing crop {crop_path}")
        b64, original, sent = encode_image(crop_path)
        if original != sent:
            print(f"  {e['crop_id']} downscaled {original} -> {sent}")

        for arm in ("arm-a", "arm-b"):
            if (e["crop_id"], arm) in done:
                continue
            prompt_text, prompt_sha = prompts[arm]
            if arm == "arm-a":
                content = [image_part(b64), {"type": "text", "text": prompt_text}]
                n_images = 1
            else:
                content = [{"type": "text", "text": prompt_text}]
                for slot, ex_b64, _, _ in examples:
                    content.append({"type": "text", "text": f"Example {slot}:"})
                    content.append(image_part(ex_b64))
                content.append({"type": "text", "text": "Crop to judge:"})
                content.append(image_part(b64))
                n_images = 1 + len(examples)

            try:
                info = run_inference(client, content)
            except Exception as exc:
                print(f"FATAL: request failed for {e['crop_id']} {arm}: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
                print("Dry run stopped; fix the cause and rerun (completed requests are skipped).",
                      file=sys.stderr)
                return 1

            fits = info["prompt_tokens"] + MAX_TOKENS <= MAX_MODEL_LEN
            row = {
                "crop_id": e["crop_id"],
                "file": e["file"],
                "width": e["width"],
                "height": e["height"],
                "area": e["width"] * e["height"],
                "arm": arm,
                "prompt_sha256": prompt_sha,
                "n_images": n_images,
                "original_size": list(original),
                "sent_size": list(sent),
                "downscaled": original != sent,
                "prompt_tokens": info["prompt_tokens"],
                "completion_tokens": info["completion_tokens"],
                "total_tokens": info["total_tokens"],
                "latency_s": info["latency_s"],
                "max_model_len": MAX_MODEL_LEN,
                "max_tokens": MAX_TOKENS,
                "temperature": TEMPERATURE,
                "fits_context": fits,
                "raw": info["raw"],
            }
            with open(out, "a") as f:
                f.write(json.dumps(row) + "\n")
            results.append(row)
            done.add((e["crop_id"], arm))
            n_requests += 1
            print(f"  {i+1}/{len(selected)} {e['crop_id']} {arm}: "
                  f"prompt={info['prompt_tokens']} completion={info['completion_tokens']} "
                  f"latency={info['latency_s']}s {'fits' if fits else 'EXCEEDS CONTEXT'}")
            if not fits:
                print(f"FATAL: {arm} exceeds the {MAX_MODEL_LEN}-token context window "
                      f"(prompt {info['prompt_tokens']} + max_tokens {MAX_TOKENS}). Stopping.",
                      file=sys.stderr)
                return 1

    # Summary over the full log (including resumed rows)
    by_arm = {a: [r for r in results if r["arm"] == a] for a in ("arm-a", "arm-b")}
    summary = {"context_window": MAX_MODEL_LEN, "max_tokens": MAX_TOKENS,
               "working_boxes": working_boxes, "requests_this_invocation": n_requests,
               "arms": {}}
    print("\n=== SUMMARY ===")
    for arm, rows in by_arm.items():
        pt = [r["prompt_tokens"] for r in rows]
        lat = [r["latency_s"] for r in rows]
        s = {
            "n": len(rows),
            "prompt_tokens_max": max(pt),
            "prompt_tokens_avg": round(sum(pt) / len(pt), 1),
            "latency_avg_s": round(sum(lat) / len(lat), 2),
            "latency_max_s": max(lat),
            "all_fit": all(r["fits_context"] for r in rows),
            "any_downscaled": any(r["downscaled"] for r in rows),
        }
        summary["arms"][arm] = s
        print(f"{arm}: n={s['n']} prompt_tokens max={s['prompt_tokens_max']} avg={s['prompt_tokens_avg']} "
              f"latency avg={s['latency_avg_s']}s max={s['latency_max_s']}s "
              f"all_fit={s['all_fit']} downscaled={s['any_downscaled']}")

    larger = max(summary["arms"], key=lambda a: summary["arms"][a]["prompt_tokens_avg"])
    summary["larger_arm"] = larger
    print(f"Larger prompt: {larger}")

    all_lat = [r["latency_s"] for r in results]
    avg_lat = sum(all_lat) / len(all_lat)
    max_lat = max(all_lat)
    total_requests = working_boxes * 2
    summary["full_run"] = {
        "requests": total_requests,
        "avg_latency_s": round(avg_lat, 2),
        "est_wall_clock_avg_s": round(total_requests * avg_lat),
        "est_wall_clock_max_s": round(total_requests * max_lat),
    }
    print(f"Full run: {total_requests} requests ({working_boxes} working crops x 2 arms)")
    print(f"Estimated wall-clock: ~{total_requests * avg_lat / 60:.1f} min at avg latency "
          f"({avg_lat:.2f}s), worst case ~{total_requests * max_lat / 60:.1f} min at max latency "
          f"({max_lat:.2f}s)")

    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\nLog: {out}\nSummary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

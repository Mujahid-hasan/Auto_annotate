"""Context-length stress probe for a vLLM OpenAI-compatible endpoint.

Runs as the inner command of run_safety.py. Sends a small, deterministic set of
vision-language requests at increasing context sizes and records status,
latency and the *measured* token counts as JSON. The wrapper owns the server
lifecycle; this process never touches the GPU.
"""
import argparse
import base64
import io
import json
import time
import urllib.error
import urllib.request

from PIL import Image

DEFAULT_RESERVE = 2048  # tokens held back for a 2048px image plus the reply
DEFAULT_CHARS_PER_TOKEN = 4
DEFAULT_TARGETS = (4096, 32768, 65536)


def image_data_uri(side=2048):
    img = Image.new("RGB", (side, side), (118, 132, 108))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_pad(target, reserve=DEFAULT_RESERVE, chars_per_token=DEFAULT_CHARS_PER_TOKEN):
    """Text padding for a requested context, reserving room for image + reply."""
    return "site image tile " * max(0, (target - reserve) // chars_per_token)


def post(url, payload, timeout=900):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode("utf-8"))
        usage = body.get("usage", {})
        return {
            "status": r.status, "elapsed_s": round(time.monotonic() - t0, 2),
            "usage": usage,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "reply_head": (body["choices"][0]["message"]["content"] or "")[:120]
            if body.get("choices") else "",
        }
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "elapsed_s": round(time.monotonic() - t0, 2),
                "prompt_tokens": None, "completion_tokens": None,
                "error": exc.read().decode("utf-8", "replace")[:500]}
    except Exception as exc:  # noqa: BLE001 - the probe must record the failure
        return {"status": None, "elapsed_s": round(time.monotonic() - t0, 2),
                "prompt_tokens": None, "completion_tokens": None,
                "error": repr(exc)[:500]}


def probe(base, out, targets=DEFAULT_TARGETS, side=2048,
          reserve=DEFAULT_RESERVE, chars_per_token=DEFAULT_CHARS_PER_TOKEN,
          maxlen=65536):
    uri = image_data_uri(side)
    results = {"base": base, "image_side": side, "maxlen": maxlen,
               "reserve_tokens": reserve, "requests": []}
    for target in targets:
        pad = build_pad(target, reserve, chars_per_token)
        payload = {
            "model": "qwen3-vl-verification",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": "Describe the machinery in this tile. " + pad},
                {"type": "image_url", "image_url": {"url": uri}},
            ]}],
            "max_tokens": 256, "temperature": 0,
        }
        row = post(base + "/chat/completions", payload)
        row["target_tokens"] = target
        row["pad_chars"] = len(pad)
        measured = row["prompt_tokens"]
        row["within_window"] = isinstance(measured, int) and measured <= maxlen
        results["requests"].append(row)
        if row["status"] != 200:
            results["stopped_early"] = target
            break
    results["ok"] = (
        all(r["status"] == 200 and r["within_window"] for r in results["requests"])
        and not results.get("stopped_early")
    )
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
        f.write("\n")
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="http://192.168.55.22:9013/v1")
    ap.add_argument("--out", required=True)
    ap.add_argument("--side", type=int, default=2048)
    ap.add_argument("--targets", default=",".join(str(t) for t in DEFAULT_TARGETS))
    ap.add_argument("--reserve", type=int, default=DEFAULT_RESERVE)
    ap.add_argument("--chars-per-token", type=int, default=DEFAULT_CHARS_PER_TOKEN)
    ap.add_argument("--maxlen", type=int, default=65536)
    args = ap.parse_args()
    result = probe(
        args.base, args.out,
        targets=tuple(int(t) for t in args.targets.split(",") if t.strip()),
        side=args.side, reserve=args.reserve,
        chars_per_token=args.chars_per_token, maxlen=args.maxlen)
    for row in result["requests"]:
        print("target=%d status=%s elapsed=%.2fs prompt_tokens=%s within_window=%s"
              % (row["target_tokens"], row["status"], row["elapsed_s"],
                 row["prompt_tokens"], row["within_window"]), flush=True)
    print("STRESS_PROBE", "PASS" if result["ok"] else "FAIL", flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

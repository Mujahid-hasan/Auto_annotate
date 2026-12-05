"""Measure the real three-class proposal prompt's token cost on vLLM.

Sends ONE request built from the renderer's prompt text and a representative
tile image, then records the server's measured prompt_tokens. No GPU access
from this process; run it as the inner command of run_safety.py.
"""
import argparse
import base64
import io
import json
import time
import urllib.error
import urllib.request

from PIL import Image


def image_data_uri(side=2048):
    img = Image.new("RGB", (side, side), (118, 132, 108))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def measure(base, prompt, side=2048, maxlen=8192, out=None,
            model="qwen3-vl-verification"):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_data_uri(side)}},
        ]}],
        "max_tokens": 256, "temperature": 0,
    }
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            body = json.loads(r.read().decode("utf-8"))
        usage = body.get("usage", {})
        row = {"status": r.status, "usage": usage,
               "prompt_tokens": usage.get("prompt_tokens"),
               "completion_tokens": usage.get("completion_tokens"),
               "reply_head": (body["choices"][0]["message"]["content"] or "")[:120]
               if body.get("choices") else ""}
    except urllib.error.HTTPError as exc:
        row = {"status": exc.code, "prompt_tokens": None,
               "completion_tokens": None,
               "error": exc.read().decode("utf-8", "replace")[:500]}
    except Exception as exc:  # noqa: BLE001 - record the failure, never invent a number
        row = {"status": None, "prompt_tokens": None,
               "completion_tokens": None, "error": repr(exc)[:500]}
    row["elapsed_s"] = round(time.monotonic() - t0, 2)
    row["prompt_chars"] = len(prompt)
    row["side"] = side
    row["maxlen"] = maxlen
    tokens = row["prompt_tokens"]
    row["within_window"] = isinstance(tokens, int) and tokens <= maxlen
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(row, f, indent=2)
            f.write("\n")
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", default="http://192.168.55.22:9013/v1")
    ap.add_argument("--prompt-file", required=True,
                    help="UTF-8 file with the exact rendered proposal prompt")
    ap.add_argument("--out", required=True)
    ap.add_argument("--side", type=int, default=2048)
    ap.add_argument("--maxlen", type=int, default=8192)
    args = ap.parse_args()
    prompt = open(args.prompt_file, encoding="utf-8").read()
    row = measure(args.base, prompt, side=args.side, maxlen=args.maxlen,
                  out=args.out)
    print("prompt_chars=%d prompt_tokens=%s completion_tokens=%s "
          "within_window=%s status=%s"
          % (row["prompt_chars"], row["prompt_tokens"],
             row["completion_tokens"], row["within_window"], row["status"]),
          flush=True)
    return 0 if row["within_window"] and row["status"] == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())

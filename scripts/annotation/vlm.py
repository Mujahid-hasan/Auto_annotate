"""Shared plumbing for the VLM annotation thread.

Extracted from `.scratch/full_annotate_measure.py` so that the recipe behind
every number in this thread is versioned (open decision O1b in
HANDOFF-ANNOTATION.md §9).

Nothing in here knows anything about a class. The model-facing text lives in
`configs/`, the geometry lives here, and every call is hash-stamped so a run
can be tied to the exact prompt that produced it.
"""
import base64
import hashlib
import io
import json
import math
import os
import socket
import threading
import time
import urllib.error
import urllib.request

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATASETS = os.path.join(ROOT, "Datasets")

SERVER = os.environ.get("VLM_SERVER",
                        "http://192.168.55.23:9013/v1/chat/completions")
MODEL = os.environ.get("VLM_MODEL", "qwen3-vl-verification")

FACTOR = 32                 # Qwen3-VL: 32x32 px per visual token
MAX_PIXELS = 16_777_216     # the model's per-image cap (16,384 tokens)
MIN_PIXELS = 65_536

DEFAULT_DATASET = "telehandler_all_all_20261107_122637"
TARGET = "telehandler"

_write_lock = threading.Lock()


# --------------------------------------------------------------------------
# hashing
# --------------------------------------------------------------------------
def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------
def iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    aa = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ab = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / (aa + ab - inter)


def inter_area(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)


def area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def aspect(b):
    w = max(1.0, b[2] - b[0])
    h = max(1.0, b[3] - b[1])
    return max(w / h, h / w)


def nms(boxes, thr=0.5):
    """Standard greedy NMS over a list of boxes (a list of (box, payload))."""
    keep = []
    for b, payload in boxes:
        if all(iou(b, k[0]) < thr for k in keep):
            keep.append((b, payload))
    return keep


def tiles(W, H, size, overlap):
    step = max(1, int(size * (1.0 - overlap)))
    out = []
    y = 0
    while y < H:
        x = 0
        while x < W:
            out.append((x, y, min(W, x + size), min(H, y + size)))
            x += step
        y += step
    return out


def to_pixels(b, ow, oh):
    x1, y1, x2, y2 = b
    return [x1 / 1000 * ow, y1 / 1000 * oh, x2 / 1000 * ow, y2 / 1000 * oh]


# --------------------------------------------------------------------------
# images
# --------------------------------------------------------------------------
def encode_jpeg(im, quality=92):
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode()


def crop_b64(src, box, zoom=1, pad=0.0, resample="NEAREST", quality=95):
    """Cut `box` out of `src` at native resolution.

    pad > 0 expands the crop by that fraction of the box size on EVERY side.
    Margin adds real context (the ground around the machine, its neighbours).
    Zoom alone adds pixels, not information - the measured result was that
    4x zoom loses true positives and does not reduce false accepts, while
    padding keeps both (design doc 2.14).

    The resampler is never smooth: LANCZOS/BICUBIC invent edge information the
    source does not have and the model reads that blur as structure
    (design doc 2.8).
    """
    W, H = src.size
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    if pad:
        x0, x1 = x0 - int(bw * pad), x1 + int(bw * pad)
        y0, y1 = y0 - int(bh * pad), y1 + int(bh * pad)
    c = src.crop((max(0, int(x0)), max(0, int(y0)),
                  min(W, int(x1)), min(H, int(y1))))
    if zoom != 1:
        c = c.resize((c.width * zoom, c.height * zoom), getattr(Image, resample))
    return encode_jpeg(c, quality)


# --------------------------------------------------------------------------
# the model call
# --------------------------------------------------------------------------
# A dropped TCP connection is not an answer, but it is not a model verdict
# either. Retry only the transient transport failures; a deterministic HTTP
# error (e.g. 400 on an oversized crop) must stay a rejection. After the last
# retry the exception propagates, so propose.py's fail-closed guard still
# aborts the frame instead of writing an empty tile (error rule E1).
_TRANSIENT_CONNECTION_ERRORS = (
    ConnectionResetError, ConnectionAbortedError, BrokenPipeError,
    TimeoutError, socket.timeout,
)


def _is_transient_connection_error(exc):
    if isinstance(exc, _TRANSIENT_CONNECTION_ERRORS):
        return True
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, _TRANSIENT_CONNECTION_ERRORS)
    return False


def call_vlm(image_b64, prompt, max_tokens=2048, timeout=900,
             retries=2, retry_backoff=0.5):
    body = {
        "model": MODEL, "temperature": 0.0, "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + image_b64}},
            {"type": "text", "text": prompt}]}],
    }
    req = urllib.request.Request(
        SERVER, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.loads(r.read())
            return out, time.time() - t0
        except Exception as exc:
            if _is_transient_connection_error(exc) and attempt < retries:
                time.sleep(retry_backoff * (attempt + 1))
                continue
            raise


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------
def parse_boxes(text):
    """Return (boxes, status). status in {ok, empty, truncated, unparseable}.

    A truncated reply must NEVER read as 'empty' - that is a silent failure
    that looks like 'there is nothing here' (error rule E1).
    """
    t = (text or "").strip()
    if not t:
        return [], "unparseable"
    if t.lower().strip(" .!`\"'") in ("none", "there are none", "no instances"):
        return [], "empty"
    body = t
    if body.startswith("```"):
        body = body.split("```")[1] if "```" in body[3:] else body[3:]
        if body.lstrip().lower().startswith("json"):
            body = body.lstrip()[4:]
    body = body.strip()
    i, j = body.find("["), body.rfind("]")
    cand = body[i:j + 1] if (i != -1 and j > i) else body

    boxes = []
    truncated = False
    depth = 0
    start = None
    for k, ch in enumerate(cand):
        if ch == "{":
            if depth == 0:
                start = k
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                obj = None
                try:
                    obj = json.loads(cand[start:k + 1])
                except Exception:
                    try:
                        import ast
                        obj = ast.literal_eval(cand[start:k + 1])
                    except Exception:
                        obj = None
                if isinstance(obj, dict) and "bbox_2d" in obj:
                    boxes.append(obj)
                start = None
    if depth > 0:
        truncated = True
    if boxes:
        return boxes, ("truncated" if truncated else "ok")
    if truncated:
        return [], "truncated"
    for c in (cand, body):
        try:
            o = json.loads(c)
        except Exception:
            try:
                import ast
                o = ast.literal_eval(c)
            except Exception:
                continue
        if isinstance(o, dict):
            o = [o]
        if isinstance(o, list):
            for x in o:
                if isinstance(x, dict) and "bbox_2d" in x:
                    boxes.append(x)
            if boxes:
                return boxes, "ok"
            if o == []:
                return [], "empty"
    # A prose reply that plainly denies any machine is a legitimate ZERO.
    # A prose reply that does NOT deny machines stays 'unparseable' (human
    # queue): it may be describing a machine it never gave coordinates for.
    low = t.lower()
    negatives = ("no machines", "no machine", "there are no", "there is no",
                 "no vehicle", "no vehicles", "no equipment", "nothing",
                 "not any", "no object")
    if "bbox_2d" not in low and any(p in low for p in negatives):
        return [], "empty"
    return [], "unparseable"


def parse_json_object(text):
    """Parse a single JSON object out of a reply. Returns (obj, status)."""
    t = (text or "").strip()
    if not t:
        return None, "empty"
    body = t
    if body.startswith("```"):
        body = body.split("```")[1] if "```" in body[3:] else body[3:]
        if body.lstrip().lower().startswith("json"):
            body = body.lstrip()[4:]
    i, j = body.find("{"), body.rfind("}")
    if i == -1 or j <= i:
        return None, "unparseable"
    try:
        obj = json.loads(body[i:j + 1])
    except Exception:
        try:
            import ast
            obj = ast.literal_eval(body[i:j + 1])
        except Exception:
            return None, "unparseable"
    if not isinstance(obj, dict):
        return None, "unparseable"
    return obj, "ok"


# --------------------------------------------------------------------------
# jsonl output
# --------------------------------------------------------------------------
def open_jsonl_append(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return open(path, "a", encoding="utf-8")


def write_jsonl(fh, rec):
    with _write_lock:
        fh.write(json.dumps(rec) + "\n")
        fh.flush()


def read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out

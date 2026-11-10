#!/usr/bin/env python3
"""Batch smoke test for the Qwen3-VL verification model.

Compares model good/bad verdicts against the existing human labels in
crops/good and crops/bad. Uses the strict prompt (rejects other vehicle
types), which is required for correct behaviour on this dataset.

Usage:
  python scripts/probe_batch.py --limit 6
  python scripts/probe_batch.py --limit 20 --good 10 --bad 10
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from openai import OpenAI

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_one_crop import DEFAULT_CLASS, DEFAULT_MODEL, DEFAULT_URL, encode, verify  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / \
    "Datasets" / "concrete_mixer_truck_all_all_20261103_172908" / "crops"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--predicted-class", default=DEFAULT_CLASS)
    ap.add_argument("--good", type=int, default=6)
    ap.add_argument("--bad", type=int, default=6)
    ap.add_argument("--limit", type=int, default=None,
                    help="Override --good/--bad with this many total per label")
    ap.add_argument("--lenient", action="store_true",
                    help="Use the original lenient prompt instead of the strict one")
    args = ap.parse_args()

    n = args.limit if args.limit is not None else None
    good_n = n or args.good
    bad_n = n or args.bad

    jobs = [(p, label) for label, count in (("good", good_n), ("bad", bad_n))
            for p in sorted((ROOT / label / DEFAULT_CLASS).glob("*.jpg"))[:count]]

    client = OpenAI(base_url=args.url, api_key="not-needed", timeout=180)
    counts = Counter()

    for crop, label in jobs:
        b64, original, sent = encode(crop)
        try:
            result, _ = verify(client, args.model, b64, args.predicted_class,
                               None, [args.predicted_class],
                               strict=not args.lenient)
        except Exception as e:  # noqa: BLE001
            print(f"{label:4} {crop.name:42} ERROR {type(e).__name__}: {e}")
            counts["error"] += 1
            continue

        validity = str(result.get("validity", "")).lower()
        agree = validity == label
        counts["agree" if agree else "disagree"] += 1
        print(f"{label:4} {crop.name:42} -> {validity:5} "
              f"{'AGREE' if agree else 'DISAGREE':9} "
              f"seen={result.get('predicted_class')!r} "
              f"{(result.get('reason') or '')[:80]}")

    total = len(jobs)
    acc = counts["agree"] / total if total else 0
    print(f"\nagreement: {counts['agree']}/{total} ({acc:.1%})")
    print(f"disagree={counts['disagree']} errors={counts['error']}")
    return 0 if acc >= 0.9 else 1


if __name__ == "__main__":
    raise SystemExit(main())

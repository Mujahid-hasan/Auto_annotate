#!/usr/bin/env python3
"""Read-only GPU telemetry agent for the GPU box.

GET /status returns nvidia-smi values as JSON. It writes nothing, honours no
request parameters and the only subprocess it runs is nvidia-smi.

Run on the GPU box:  python3 gpu_agent.py --port 9014
"""

import argparse
import json
import socket
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NVIDIA_SMI = [
    "nvidia-smi",
    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,"
    "utilization.memory,power.draw,temperature.gpu",
    "--format=csv,noheader,nounits",
]

FIELDS = ("index", "name", "total_mib", "used_mib", "util_pct",
          "util_mem_pct", "power_w", "temp_c")
_INT_FIELDS = ("index", "total_mib", "used_mib", "util_pct", "util_mem_pct", "temp_c")
_FLOAT_FIELDS = ("power_w",)


def _number(text, kind):
    """One numeric cell; N/A and blanks stay None. Never guesses."""
    value = str(text).strip()
    if not value or value.upper() in ("N/A", "NA", "-", "[N/A]"):
        return None
    try:
        return kind(float(value))
    except ValueError:
        return None


def parse_csv(stdout):
    """nvidia-smi CSV -> card dicts in the dashboard's stored sample schema."""
    cards = []
    for line in (stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != len(FIELDS):
            continue
        row = dict(zip(FIELDS, parts))
        index = _number(row["index"], int)
        if index is None:
            continue
        card = {"index": index, "name": row["name"] or None}
        for field in _INT_FIELDS[1:]:
            card[field] = _number(row[field], int)
        for field in _FLOAT_FIELDS:
            card[field] = _number(row[field], float)
        card["mib"] = card["used_mib"]  # legacy field name, same measurement
        cards.append(card)
    return cards

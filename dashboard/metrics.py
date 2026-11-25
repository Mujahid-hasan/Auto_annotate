import csv
import json
from pathlib import Path

METRIC_FIELDS = ("numerator", "denominator", "rate", "wilson95")


def load_scores(path: Path) -> list[dict]:
    """Flatten committed scores.json into points; never recomputes a rate."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    points = []

    def walk(node, trail):
        if isinstance(node, dict):
            if all(field in node for field in METRIC_FIELDS):
                arm = next((p for p in trail if p.startswith("arm-")), None)
                column = next((p for p in trail if p in ("twins-allowed", "strict")), None)
                points.append({
                    "path": "/".join(trail), "arm": arm, "column": column,
                    "numerator": node["numerator"], "denominator": node["denominator"],
                    "rate": node["rate"], "wilson95": node["wilson95"],
                })
                return
            for key, value in node.items():
                walk(value, trail + [str(key)])
        elif isinstance(node, list):
            for item in node:
                walk(item, trail)

    walk(data, [])
    return points


def load_curve(path: Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def metric_index(points: list[dict]) -> dict[str, dict]:
    return {p["path"]: p for p in points}

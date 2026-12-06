"""Pure feature parsing for per-class verification (no GPU, no model call).

verify.py used to hard-code the telehandler feature keys. The three-class
experiment drives the same CLI with per-class configs, so the keys must come
from the selected config's feature rule instead.
"""

import json
import sys
from pathlib import Path

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))
from verify import parse_features, verdict_from_features  # noqa: E402


def test_feature_keys_come_from_the_selected_rule():
    rule = {
        "require_all": ["drum_visible", "chassis_visible"],
        "veto_flags": ["pump_boom_visible"],
    }
    text = json.dumps({"drum_visible": True, "chassis_visible": True,
                       "pump_boom_visible": False})
    feats, status = parse_features(text, rule)
    assert status == "ok"
    assert feats["drum_visible"] is True
    assert feats["chassis_visible"] is True
    assert feats["pump_boom_visible"] is False
    assert verdict_from_features(feats, rule) is True

    feats["pump_boom_visible"] = True
    assert verdict_from_features(feats, rule) is False


def test_telehandler_rule_still_parses_its_seven_keys():
    rule = {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm", "pivot_low_at_rear"],
        "veto_flags": ["front_mast", "wide_bucket_at_front"],
        "veto_tips": ["railed platform for people", "hook on a cable"],
        "allowed_tips": ["forks", "container", "not visible"],
    }
    text = json.dumps({"chassis_visible": True,
                       "arm_attached_to_vehicle": True,
                       "telescopic_arm": True, "pivot_low_at_rear": True,
                       "front_mast": False, "wide_bucket_at_front": False,
                       "tip": "forks"})
    feats, status = parse_features(text, rule)
    assert status == "ok"
    assert verdict_from_features(feats, rule) is True
    feats["tip"] = "railed platform for people"
    assert verdict_from_features(feats, rule) is False

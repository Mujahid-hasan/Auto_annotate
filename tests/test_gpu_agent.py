"""Hermetic tests for the read-only GPU agent."""

import gpu_agent

CSV8 = ("0, NVIDIA RTX A5000, 24564, 1, 0, 2, 24.15, 32\n"
        "1, NVIDIA RTX A5000, 24564, 22446, 100, 95, 145.60, [N/A]\n"
        "2, only, three\n"
        "3, NVIDIA RTX A5000, N/A, N/A, N/A, N/A, N/A, N/A\n")


def test_parse_csv_maps_the_eight_columns():
    cards = gpu_agent.parse_csv(CSV8)
    assert [c["index"] for c in cards] == [0, 1, 3]
    assert cards[0] == {"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                        "used_mib": 1, "util_pct": 0, "util_mem_pct": 2,
                        "power_w": 24.15, "temp_c": 32, "mib": 1}
    assert cards[1]["temp_c"] is None   # [N/A] stays null, never guessed
    assert cards[2]["used_mib"] is None


def test_parse_csv_skips_rows_with_a_bad_shape():
    assert gpu_agent.parse_csv("0, only, three\n") == []
    assert gpu_agent.parse_csv("") == []

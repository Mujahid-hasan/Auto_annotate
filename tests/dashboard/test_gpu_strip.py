"""Unit tests for the shell GPU strip formatter (dashboard/gpu_strip.py).

Every state the strip can meet is a fixture here: no host, a disconnected
host, a host with no GPUs, a card with no sample, multiple GPUs, partial
fields. The banned strings (null / not_measured / MiB / W) are asserted for
every fixture, not just the happy path.
"""

import json

from dashboard import gpu_strip


def host(**overrides):
    row = {"id": "bigbeast", "name": "bigbeast", "connected": True,
           "latest": None, "sample_age_s": None, "stale": True, "selected": None}
    row.update(overrides)
    return row


def card(index=0, total=24564, used=1, temp=33, **overrides):
    row = {"index": index, "name": "NVIDIA RTX A5000", "total_mib": total,
           "used_mib": used, "mib": used, "util_pct": 0, "util_mem_pct": 0,
           "power_w": 20.42, "temp_c": temp}
    row.update(overrides)
    return row


def sample(*cards, error=None):
    row = {"ts": "2026-12-10T00:00:00+00:00", "host": "bigbeast",
           "gpus": list(cards)}
    if error is not None:
        row["error"] = error
    return row


def test_gib_is_one_decimal():
    assert gpu_strip.gib(24564) == "24.0"
    assert gpu_strip.gib(1024) == "1.0"
    assert gpu_strip.gib(0) == "0.0"


def test_no_hosts_means_no_lines():
    assert gpu_strip.strip_lines([]) == []
    assert gpu_strip.strip_lines(None) == []


def test_disconnected_host_is_unreachable_and_lists_no_gpus():
    line = gpu_strip.host_line(host(connected=False, latest=sample(card())))
    assert line == {"name": "bigbeast", "state": "unreachable", "detail": ""}


def test_connected_host_with_no_sample_is_reachable_without_detail():
    assert gpu_strip.host_line(host()) == {
        "name": "bigbeast", "state": "reachable", "detail": ""}


def test_failed_probe_is_unreachable_and_hides_its_error():
    line = gpu_strip.host_line(host(latest=sample(
        error="no nvidia-smi rows found in gpu_status stdout")))
    assert line["state"] == "unreachable"
    assert line["detail"] == ""


def test_failed_probe_keeps_the_last_measurement_as_last_known():
    line = gpu_strip.host_line(host(
        latest=sample(error="agent unreachable"),
        last_measurement=sample(card(0, total=24564, used=1, temp=33)),
        probe_failed=True))
    assert line["state"] == "unreachable"
    assert line["detail"] == "last GPU0 free 24.0/24.0 GiB · 33°C"


def test_host_with_no_gpus_has_no_detail():
    assert gpu_strip.host_line(host(latest=sample()))["detail"] == ""


def test_gpu_with_no_sample_is_omitted_not_nulled():
    line = gpu_strip.host_line(host(latest=sample(
        card(total=None, used=None, temp=None))))
    assert line["detail"] == ""


def test_two_gpus_read_as_free_over_total_in_gib():
    line = gpu_strip.host_line(host(latest=sample(
        card(0, total=24564, used=1, temp=33),
        card(1, total=24564, used=14336, temp=38))))
    assert line["state"] == "reachable"
    assert line["detail"] == ("GPU0 free 24.0/24.0 GiB · GPU1 free 10.0/24.0 GiB · 38°C")


def test_many_gpus_keep_the_most_free_two_and_count_the_rest():
    cards = [card(i, total=24564, used=20000, temp=30) for i in range(6)]
    cards[4] = card(4, total=24564, used=1, temp=30)
    cards[5] = card(5, total=24564, used=2, temp=30)
    detail = gpu_strip.host_line(host(latest=sample(*cards)))["detail"]
    assert detail == ("GPU4 free 24.0/24.0 GiB · GPU5 free 24.0/24.0 GiB "
                      "· +4 more · 30°C")


def test_partial_fields_are_omitted():
    # No total: the card cannot be expressed, so it is left out.
    line = gpu_strip.host_line(host(latest=sample(
        card(total=None, used=1, temp=None))))
    assert line["detail"] == ""
    # Used missing but the legacy field present: the legacy field is the same
    # measurement and is used.
    line = gpu_strip.host_line(host(latest=sample(
        card(used=None, mib=1024, temp=None))))
    assert line["detail"] == "GPU0 free 23.0/24.0 GiB"


def test_strip_lines_follow_registry_order_for_connected_hosts():
    hosts = [
        host(id="bigbeast", name="bigbeast", connected=True,
             latest=sample(card(0), card(1))),
        host(id="megabeast", name="megabeast", connected=False),
        host(id="third", name="third", connected=True),
    ]
    lines = gpu_strip.strip_lines(hosts)
    assert [line["name"] for line in lines] == ["bigbeast", "third"]


def test_decorate_adds_the_strip_and_keeps_every_other_field():
    rows = gpu_strip.decorate([host(connected=False)])
    assert rows[0]["id"] == "bigbeast"
    assert rows[0]["strip"] == {"name": "bigbeast",
                                "state": "unreachable", "detail": ""}


def test_banned_strings_never_appear_in_any_state():
    states = [
        host(), host(connected=False),
        host(latest=sample(error="probe failed")),
        host(latest=sample(error="probe failed"),
             last_measurement=sample(card()), probe_failed=True),
        host(latest=sample(card())),
        host(latest=sample(card(total=None, used=None, temp=None))),
        host(latest=sample(*[card(i, used=20000) for i in range(6)])),
    ]
    for row in states:
        text = json.dumps(gpu_strip.host_line(row), ensure_ascii=False)
        for banned in ("null", "not_measured", "MiB", " W", "None"):
            assert banned not in text, (banned, text)

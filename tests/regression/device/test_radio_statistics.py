"""What the reception counted since the start (GET /rest/cc1101/statistics): the counters an administrator
sees on the radio page. Nothing is transmitted - what the counters do with radio packets is in
rf/test_reception_counters.py."""
import time

import pytest

pytestmark = pytest.mark.device

STATISTICS = "/rest/cc1101/statistics"
COUNTERS = ["packets", "repetitions", "checksumErrors", "fifoOverflows", "receiverRestarts", "notHandled",
            "notLogged"]


def test_counters_are_whole_numbers_and_nothing_else(dev_gg):
    found = dev_gg.get(STATISTICS)
    assert sorted(found) == sorted(COUNTERS + ["uptime"])
    for name in COUNTERS + ["uptime"]:
        assert isinstance(found[name], int) and not isinstance(found[name], bool) and found[name] >= 0, name


def test_repetitions_are_among_the_packets(dev_gg):
    found = dev_gg.get(STATISTICS)
    assert found["repetitions"] <= found["packets"]


def test_counters_never_go_back_and_the_time_goes_on(dev_gg):
    first = dev_gg.get(STATISTICS)
    time.sleep(3)
    second = dev_gg.get(STATISTICS)
    assert second["uptime"] >= first["uptime"] + 2
    for name in COUNTERS:
        assert second[name] >= first[name], name


def test_time_is_the_time_since_the_start(dev_gg):
    """The counters start with the gateway: their time is its uptime."""
    assert abs(dev_gg.get(STATISTICS)["uptime"] - dev_gg.system_status()["uptime"]) <= 3


def test_guest_does_not_get_them(dev_gg, guest_gg):
    assert guest_gg.request("GET", STATISTICS).status_code in (401, 403)

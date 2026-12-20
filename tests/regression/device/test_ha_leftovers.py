"""Smoke detectors and alarm lines that were removed while the broker could not be told stay in Home Assistant:
their discovery configs and states are retained. After every full publish - every MQTT connect, every change
of the Home Assistant settings - the gateway looks for what the broker retains for sub-devices it does not
have, and clears it.

The leftovers are planted below gg-test/, where Dev-GG's discovery prefix is moved for the test (as in
test_ha_settings_change.py): the suite publishes nowhere else, and Home Assistant never sees them.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.broker import TEST_PREFIX
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.ha, pytest.mark.slow]

HA_SETTINGS = "/rest/haSettings"
PREFIX = TEST_PREFIX + "leftovers/"
KNOWN_DEVICE, GHOST_DEVICE = 900260, 900261
KNOWN_LINE, GHOST_LINE = testdata.TEST_LINE + 6, testdata.TEST_LINE + 7
OTHER_GATEWAY = "genius-gateway-decaf0000001"


def wait(condition, timeout=30):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def planted(mac):
    """(leftovers the gateway has to clear, topics it has to leave alone)"""
    base = PREFIX + "genius-gateway-%s/" % mac
    # The names of the state topics, which were the ids towards Home Assistant up to v1.7.0 as well
    device, line = haid.old_detector(GHOST_DEVICE), haid.old_line(GHOST_LINE)
    ghosts = {
        base + device + "/diagnostics/state": json.dumps({"battery_low": False}),
        base + device + "/smoke/state": "OFF",
        PREFIX + "binary_sensor/" + haid.detector(GHOST_DEVICE, mac) + "/smoke/config":
            json.dumps({"~": base + device, "name": "Smoke", "state_topic": "~/smoke/state"}),
        # a config that names its state topic in full - and one a release up to v1.7.0 left
        PREFIX + "sensor/" + device + "/battery/config":
            json.dumps({"name": "Battery", "state_topic": base + device + "/diagnostics/state"}),
        base + line + "/tx/state": "idle",
        PREFIX + "button/" + haid.line(GHOST_LINE, mac) + "/line_test/config":
            json.dumps({"~": base + line, "name": "Line test"}),
    }
    foreign = {
        # Another gateway announces a detector with the same ID: its config points to its own topics
        PREFIX + "binary_sensor/" + device + "/smoke_elsewhere/config":
            json.dumps({"~": PREFIX + OTHER_GATEWAY + "/" + device, "name": "Smoke"}),
        PREFIX + OTHER_GATEWAY + "/" + device + "/smoke/state": "OFF",
        # Below Dev-GG, but not a smoke detector or an alarm line
        base + "something-else/value/state": "1",
        base + "genius-not-a-number/value/state": "1",
    }
    return ghosts, foreign


def still_there(broker, topics):
    retained = broker.retained(PREFIX + "#", 3)
    return sorted(t for t in topics if retained.get(t))


@pytest.fixture
def ha_settings(dev_gg, broker):
    """The Home Assistant settings of Dev-GG, put back afterwards; nothing of the test stays below gg-test/."""
    settings = dev_gg.get(HA_SETTINGS)
    if not settings["enabled"]:
        pytest.skip("the Home Assistant integration of Dev-GG is off")
    yield settings
    if dev_gg.get(HA_SETTINGS) != settings:
        dev_gg.post(HA_SETTINGS, settings)
        time.sleep(10)
    ghosts, foreign = planted(dev_gg.mac_id)
    broker.plant({topic: "" for topic in list(ghosts) + list(foreign)})


@pytest.fixture
def made_up(dev_gg, ha_or_none, register_lines):
    """A made-up smoke detector and a made-up alarm line of the gateway on Dev-GG: with an empty list the
    gateway clears nothing, as it cannot tell an emptied list from a lost one."""
    dev_gg.put_device(testdata.detector(KNOWN_DEVICE, "Regression leftovers", line_id=KNOWN_LINE))
    lines = dev_gg.lines()
    if not any(line["id"] == KNOWN_LINE for line in lines):
        register_lines(lines + [testdata.alarm_line("Regression leftovers", KNOWN_LINE)])
    yield
    remove_test_data(dev_gg, ha_or_none, ["Regression leftovers"])


def test_leftovers_are_cleared_after_a_full_publish(dev_gg, broker, ha_settings, made_up):
    ghosts, foreign = planted(dev_gg.mac_id)
    broker.plant({**ghosts, **foreign})
    assert still_there(broker, ghosts) == sorted(ghosts), "the leftovers are planted"

    # Another discovery prefix: everything is published again, the search follows
    dev_gg.post(HA_SETTINGS, dict(ha_settings, discovery_prefix=PREFIX))
    own = PREFIX + "genius-gateway-%s/genius-%d/" % (dev_gg.mac_id, KNOWN_DEVICE)
    assert wait(lambda: any(t.startswith(own) for t in broker.retained(own + "#", 2)), 60),         "the made-up detector Dev-GG has is published below the test prefix"

    assert wait(lambda: not still_there(broker, ghosts), 60) is True,         "left on the broker: %s" % still_there(broker, ghosts)
    assert still_there(broker, foreign) == sorted(foreign), "what is not Dev-GG's leftover is left alone"
    assert any(t.startswith(own) for t in broker.retained(own + "#", 2)), "the detector Dev-GG has keeps its topics"


def test_nothing_is_cleared_while_the_detector_list_is_empty(dev_gg, broker, ha_settings):
    if dev_gg.devices():
        pytest.skip("Dev-GG has smoke detectors - the test does not empty a list")
    ghosts, _ = planted(dev_gg.mac_id)
    of_the_detector = {t: p for t, p in ghosts.items() if haid.old_detector(GHOST_DEVICE) in t}
    broker.plant(of_the_detector)

    dev_gg.post(HA_SETTINGS, dict(ha_settings, discovery_prefix=PREFIX))
    time.sleep(30)  # publish, five seconds of looking, three of collecting - and nothing to follow

    assert still_there(broker, of_the_detector) == sorted(of_the_detector),         "an empty list is not taken for 'all detectors removed'"

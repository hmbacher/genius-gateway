"""The alarm line of a smoke detector in Home Assistant: "Alarm Line ID" and "Alarm Line" have their value as
soon as the gateway knows it - from a readout or from the radio packets of the module - and not only after an
acoustic readout. A value the gateway does not know leaves its entity unavailable; nothing is made up.

Made-up detectors that were never read out; a line "taken from a packet" is set over REST, standing for one
the gateway learned. Nothing is transmitted.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.ha]

KNOWN, ONLY_ID, UNKNOWN = 900276, 900277, 900278
LOCATIONS = {KNOWN: "Regression Line Known", ONLY_ID: "Regression Line Only ID", UNKNOWN: "Regression Line Unknown"}
ENTITIES = ("alarm_line_id", "alarm_line", "deinstallation_count")


def never_read_out(device_id, line_id, rotary=None):
    device = testdata.detector(device_id, LOCATIONS[device_id], line_id=line_id)
    if rotary:
        device["radioModule"].update({"lineCharacter": rotary[0], "lineNumber": rotary[1]})
    return device


@pytest.fixture(scope="module")
def detectors(dev_gg, broker, ha):
    """{device id: {"state": the diagnostics state, "config": {entity: discovery config}, "ha": {entity: state}}}"""
    if not dev_gg.get("/rest/mqttStatus")["connected"] or not dev_gg.get("/rest/haSettings")["enabled"]:
        pytest.skip("Dev-GG does not announce to Home Assistant right now")
    dev_gg.put_device(never_read_out(KNOWN, testdata.TEST_LINE, rotary=("C", 4)))
    time.sleep(1)
    dev_gg.put_device(never_read_out(ONLY_ID, testdata.TEST_LINE))
    time.sleep(1)
    dev_gg.put_device(never_read_out(UNKNOWN, 0))
    time.sleep(12)  # announced, and Home Assistant has taken the states
    seen = {}
    for device_id in LOCATIONS:
        retained = broker.retained("homeassistant/sensor/%s/+/config" % haid.detector(device_id), 3)
        configs = {topic.split("/")[-2]: json.loads(payload) for topic, payload in retained.items() if payload}
        base = configs["alarm_line_id"]["~"]
        state_topic = base + configs["alarm_line_id"]["state_topic"][1:]
        state = json.loads(broker.retained(state_topic, 3)[state_topic])
        shown = {}
        for name in ENTITIES:
            entity = ha.entity_by_unique_id(configs[name]["unique_id"])
            shown[name] = ha.state(entity["entity_id"])["state"] if entity else None
        seen[device_id] = {"state": state, "config": configs, "ha": shown}
    yield seen
    remove_test_data(dev_gg, ha, list(LOCATIONS.values()))


def test_detectors_were_never_read_out(detectors):
    for device_id, seen in detectors.items():
        assert seen["state"]["available"] is False, device_id
        assert seen["ha"]["deinstallation_count"] == "unavailable", "a readout value stays unavailable"


def test_line_known_from_packets_is_published_without_a_readout(detectors):
    state = detectors[KNOWN]["state"]
    assert state["alarm_line_id"] == testdata.TEST_LINE
    assert state["alarm_line"] == "C.4"


def test_home_assistant_shows_the_line_without_a_readout(detectors):
    shown = detectors[KNOWN]["ha"]
    assert shown["alarm_line_id"] == str(testdata.TEST_LINE)
    assert shown["alarm_line"] == "C.4"


def test_each_value_is_available_on_its_own(detectors):
    """The ID is known, the rotary position is not: one entity has its value, the other is unavailable."""
    state, shown = detectors[ONLY_ID]["state"], detectors[ONLY_ID]["ha"]
    assert state["alarm_line_id"] == testdata.TEST_LINE and "alarm_line" not in state
    assert shown["alarm_line_id"] == str(testdata.TEST_LINE)
    assert shown["alarm_line"] == "unavailable"


def test_unknown_line_stays_unavailable(detectors):
    state, shown = detectors[UNKNOWN]["state"], detectors[UNKNOWN]["ha"]
    assert "alarm_line_id" not in state and "alarm_line" not in state
    assert (shown["alarm_line_id"], shown["alarm_line"]) == ("unavailable", "unavailable")


def test_availability_follows_the_value_not_the_readout(detectors):
    config = detectors[KNOWN]["config"]
    assert config["alarm_line_id"]["availability"][0]["value_template"] == \
        "{{ 'online' if value_json.alarm_line_id is defined else 'offline' }}"
    assert config["alarm_line"]["availability"][0]["value_template"] == \
        "{{ 'online' if value_json.alarm_line is defined else 'offline' }}"
    assert config["deinstallation_count"]["availability"][0]["value_template"] == \
        "{{ 'online' if value_json.available else 'offline' }}"

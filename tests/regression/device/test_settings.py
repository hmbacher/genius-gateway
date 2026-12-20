"""Settings over REST: MQTT topics are checked by the firmware too (not only by the web interface), report
settings keep their limits, the Packet Visualizer settings are stored. Every setting is put back.
"""
import json

import pytest

pytestmark = pytest.mark.device

PUBLISHING, HA, REPORT, VISUALIZER = "/rest/alarm-publishing", "/rest/haSettings", "/rest/report-settings", \
    "/rest/packet-visualizer"

INVALID_TOPICS = ["", "#", "gg-test/#", "gg-test/+/alarm", "/gg-test/alarm", "gg-test/alarm/", "gg-test//alarm",
                  "gg test/alarm", "gg-test/älarm", "g" * 65]
VALID_TOPICS = ["a", "gg-test/alarm-1_x.y", "g" * 64]


@pytest.fixture
def publishing(dev_gg):
    found = dev_gg.get(PUBLISHING)
    yield found
    if dev_gg.get(PUBLISHING) != found:
        dev_gg.post(PUBLISHING, found)


# -- MQTT topics -------------------------------------------------------------------------------------------


INVALID_TOPIC_IDS = ["empty", "hash", "hash-level", "plus", "leading-slash", "trailing-slash", "double-slash", "space",
                     "umlaut", "65-chars"]


@pytest.mark.parametrize("key, topic", [
    pytest.param(key, topic, id="%s-%s" % (name, key))
    for topic, name in zip(INVALID_TOPICS, INVALID_TOPIC_IDS) for key in ("alarmTopic", "faultTopic", "treeBaseTopic")
    if not (key == "treeBaseTopic" and topic == "")])  # empty is the default root of the value tree: valid there
def test_invalid_topic_is_refused(dev_gg, publishing, key, topic):
    """A wildcard topic would cost the MQTT connection: the broker drops a client that publishes to one (seen
    on Dev-GG up to v1.6.2: the connection went down every few seconds)."""
    r = dev_gg.request("POST", PUBLISHING, json=dict(publishing, **{key: topic}))
    assert r.status_code == 400
    assert dev_gg.get(PUBLISHING) == publishing, "nothing changed"


@pytest.mark.parametrize("topic", VALID_TOPICS, ids=["one-char", "all-allowed-chars", "64-chars"])
def test_valid_topic_is_taken(dev_gg, publishing, topic):
    assert dev_gg.request("POST", PUBLISHING, json=dict(publishing, faultTopic=topic)).status_code == 200
    assert dev_gg.get(PUBLISHING)["faultTopic"] == topic


def test_invalid_topic_changes_none_of_the_other_settings(dev_gg, publishing):
    changed = dict(publishing, faultEnabled=not publishing["faultEnabled"], alarmTopic="gg-test/#")
    assert dev_gg.request("POST", PUBLISHING, json=changed).status_code == 400
    assert dev_gg.get(PUBLISHING) == publishing


@pytest.mark.parametrize("prefix", ["#/", "home/+/", "/homeassistant/", "home//assistant/", "home assistant/",
                                    "h" * 65 + "/"])
def test_invalid_discovery_prefix_is_refused(dev_gg, prefix):
    """Refusals only: a valid new prefix would move every entity of Dev-GG in Home Assistant."""
    found = dev_gg.get(HA)
    try:
        assert dev_gg.request("POST", HA, json=dict(found, discovery_prefix=prefix)).status_code == 400
        assert dev_gg.get(HA) == found
    finally:
        if dev_gg.get(HA) != found:
            dev_gg.post(HA, found)


# -- gateway settings --------------------------------------------------------------------------------------


GATEWAY_SETTINGS = "/rest/gateway-settings"


REMOVED_WITH_1_8_0 = ["add_alarm_line_from_commissioning_packet", "add_alarm_line_from_alarm_packet",
                      "add_alarm_line_from_line_test_packet"]


def test_gateway_settings_no_longer_add_alarm_lines(dev_gg):
    """Up to v1.7.0 three switches made a line the gateway heard in a packet a line of its own. They are gone:
    a line becomes one of the gateway by adoption only. A request that still names them changes what is left."""
    found = dev_gg.get(GATEWAY_SETTINGS)
    assert list(found) == ["alert_on_unknown_detectors"]
    changed = {"alert_on_unknown_detectors": not found["alert_on_unknown_detectors"]}
    try:
        dev_gg.post(GATEWAY_SETTINGS, dict(changed, **{key: True for key in REMOVED_WITH_1_8_0}))
        assert dev_gg.get(GATEWAY_SETTINGS) == changed
    finally:
        dev_gg.post(GATEWAY_SETTINGS, found)
    assert dev_gg.get(GATEWAY_SETTINGS) == found


def test_empty_gateway_settings_change_nothing(dev_gg):
    """Up to v1.6.2 a field left out fell back to its default."""
    found = dev_gg.get(GATEWAY_SETTINGS)
    try:
        dev_gg.post(GATEWAY_SETTINGS, {"alert_on_unknown_detectors": not found["alert_on_unknown_detectors"]})
        dev_gg.post(GATEWAY_SETTINGS, {})
        assert dev_gg.get(GATEWAY_SETTINGS) == {"alert_on_unknown_detectors": not found["alert_on_unknown_detectors"]}
    finally:
        dev_gg.post(GATEWAY_SETTINGS, found)


# -- report settings ---------------------------------------------------------------------------------------


@pytest.fixture
def report(dev_gg):
    found = dev_gg.get(REPORT)
    yield found
    dev_gg.post(REPORT, found)


def test_report_settings_are_stored_and_read_by_every_user(dev_gg, guest_gg, report):
    values = {"propertyName": "Regression Property", "propertyAddress": "Line one\nLine two",
              "customerName": "Regression Customer"}
    dev_gg.post(REPORT, values)
    assert dev_gg.get(REPORT) == values
    assert guest_gg.get(REPORT) == values, "the report of a non-admin user shows them too"


@pytest.mark.parametrize("key, limit", [("propertyName", 80), ("propertyAddress", 200), ("customerName", 80)])
def test_report_setting_is_cut_to_its_limit(dev_gg, report, key, limit):
    dev_gg.post(REPORT, {key: "x" * (limit + 20)})
    assert dev_gg.get(REPORT)[key] == "x" * limit


@pytest.mark.parametrize("key, limit", [("propertyName", 80), ("propertyAddress", 200)])
def test_report_setting_is_not_cut_inside_a_character(dev_gg, report, key, limit):
    """The limit is in bytes; a two-byte character on the limit is left out as a whole (up to v1.6.2 it was
    cut in half, which is no valid UTF-8)."""
    value = "x" * (limit - 1) + "ä" + "yz"
    r = dev_gg.request("POST", REPORT, json={key: value})
    assert r.status_code == 200
    stored = json.loads(dev_gg.request("GET", REPORT).content.decode("utf-8"))  # decode raises on broken UTF-8
    assert stored[key] == "x" * (limit - 1)


# -- Packet Visualizer settings ----------------------------------------------------------------------------


def test_visualizer_settings_are_stored(dev_gg):
    found = dev_gg.get(VISUALIZER)
    try:
        for details in (True, False):
            for meta in (True, False):
                dev_gg.post(VISUALIZER, {"showDetails": details, "showMetadata": meta})
                assert dev_gg.get(VISUALIZER) == {"showDetails": details, "showMetadata": meta}
    finally:
        dev_gg.post(VISUALIZER, found)

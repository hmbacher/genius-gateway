"""The controls of the gateway in Home Assistant: the configuration switch and the restart button. The three
switches that added alarm lines from packets went with v1.8.0; their entities are taken out of Home Assistant.

Home Assistant sends the commands - the suite itself never publishes on a command topic of a real gateway.
Every switch is put back to the value it had; the restart button restarts Dev-GG once.
"""
import json
import time

import pytest

pytestmark = [pytest.mark.device, pytest.mark.ha]

SETTINGS = "/rest/gateway-settings"
# switch object id -> key in the gateway settings
SWITCHES = {"alert_unknown": "alert_on_unknown_detectors"}
NAMES = {"alert_unknown": "Alert on Unknown Detectors"}
RETIRED = ("line_commissioning", "line_alarm", "line_test")


@pytest.fixture(scope="module")
def watch(broker, dev_gg):
    with broker.watch("homeassistant/+/genius-gateway-%s/#" % dev_gg.mac_id,
                      "homeassistant/genius-gateway-%s/#" % dev_gg.mac_id) as w:
        time.sleep(3)  # the retained configs arrive
        yield w


def _config(watch, component, object_id):
    message = watch.wait_suffix("/%s/config" % object_id, timeout=5)
    assert message is not None and message.retained, "discovery config of %s %s" % (component, object_id)
    assert message.topic.split("/")[1] == component
    return json.loads(message.payload)


@pytest.fixture(scope="module")
def found_settings(dev_gg):
    found = dev_gg.get(SETTINGS)
    yield found
    dev_gg.wait_until_answering(timeout=180)  # the restart test may have just restarted it
    if dev_gg.get(SETTINGS) != found:
        dev_gg.post(SETTINGS, found)


def _entity(ha, config):
    entity = ha.entity_by_unique_id(config["unique_id"])
    assert entity is not None, "Home Assistant has %s" % config["unique_id"]
    return entity["entity_id"]


def _wait_switch_state(watch, topic, object_id, value, since, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        for m in watch.since(since):
            if m.topic == topic and m.payload and json.loads(m.payload).get(object_id) == value:
                return True
        time.sleep(0.1)
    return False


@pytest.mark.parametrize("object_id", SWITCHES)
def test_switch_is_announced(watch, dev_gg, object_id):
    config = _config(watch, "switch", object_id)
    assert config["name"] == NAMES[object_id]
    assert config["entity_category"] == "config"
    assert config["state_topic"] == "~/gateway/state"
    assert config["command_topic"] == "~/gateway/%s/set" % object_id
    assert config["value_template"] == "{{ value_json.%s }}" % object_id
    assert config["unique_id"] == "genius-gateway-%s_main_%s" % (dev_gg.mac_id, object_id)


@pytest.mark.parametrize("object_id", SWITCHES)
def test_switch_in_home_assistant_changes_the_setting(watch, ha, dev_gg, found_settings, object_id):
    config = _config(watch, "switch", object_id)
    entity = _entity(ha, config)
    state_topic = config["~"] + "/gateway/state"
    key = SWITCHES[object_id]
    found = found_settings[key]
    try:
        for value in (not found, found):
            t = time.time()
            ha.call_service("switch", "turn_on" if value else "turn_off", entity)
            assert _wait_switch_state(watch, state_topic, object_id, "ON" if value else "OFF", t), \
                "state topic shows the switch %s" % ("on" if value else "off")
            assert dev_gg.get(SETTINGS)[key] is value
            assert ha.wait_state(entity, "on" if value else "off", timeout=15) == ("on" if value else "off")
        others = {k: v for k, v in dev_gg.get(SETTINGS).items() if k != key}
        assert others == {k: v for k, v in found_settings.items() if k != key}, "the other settings stayed"
    finally:
        dev_gg.post(SETTINGS, found_settings)


@pytest.mark.parametrize("object_id", RETIRED)
def test_retired_switch_is_taken_out_of_home_assistant(broker, ha, dev_gg, object_id):
    """A gateway that ran v1.7.0 left the discovery of the switch on the broker: the firmware clears it with an
    empty retained message, and Home Assistant drops the entity. Dev-GG announced these switches up to the
    build before; the upgrade stage checks the same after a real v1.7.0."""
    topic = "homeassistant/switch/genius-gateway-%s/%s/config" % (dev_gg.mac_id, object_id)
    assert not broker.retained(topic), "nothing of the switch is on the broker"
    unique_id = "genius-gateway-%s_main_%s" % (dev_gg.mac_id, object_id)
    assert ha.entity_by_unique_id(unique_id) is None, "Home Assistant has no such switch"


def test_change_in_the_web_interface_reaches_home_assistant(watch, ha, dev_gg, found_settings):
    object_id = "alert_unknown"
    config = _config(watch, "switch", object_id)
    entity = _entity(ha, config)
    key = SWITCHES[object_id]
    try:
        changed = dict(found_settings, **{key: not found_settings[key]})
        t = time.time()
        dev_gg.post(SETTINGS, changed)
        expected = "ON" if changed[key] else "OFF"
        assert _wait_switch_state(watch, config["~"] + "/gateway/state", object_id, expected, t)
        assert ha.wait_state(entity, expected.lower(), timeout=15) == expected.lower()
    finally:
        dev_gg.post(SETTINGS, found_settings)
    assert ha.wait_state(entity, "on" if found_settings[key] else "off", timeout=15) == \
        ("on" if found_settings[key] else "off")


def test_restart_button_is_announced(watch, dev_gg):
    config = _config(watch, "button", "restart")
    assert config["name"] == "Restart"
    assert config["command_topic"].startswith("~/")
    assert config["payload_press"] == "PRESS"
    assert config["unique_id"] == "genius-gateway-%s_main_restart" % dev_gg.mac_id


def test_restart_button_restarts_the_gateway(watch, ha, dev_gg, broker):
    entity = _entity(ha, _config(watch, "button", "restart"))
    pressed = time.time()
    ha.call_service("button", "press", entity)
    dev_gg.wait_for_restart(pressed, timeout=180)
    assert dev_gg.system_status()["cpu_reset_reason"] == "Software reset via esp_restart"
    end = time.time() + 60
    while broker.gateway_status(dev_gg.mac_id) != "online" and time.time() < end:
        time.sleep(2)
    assert broker.gateway_status(dev_gg.mac_id) == "online", "back online on the broker"

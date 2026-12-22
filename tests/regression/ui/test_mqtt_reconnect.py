"""MQTT switched off and on again in the web interface (the settings hold the password: the suite never reads
them, it only flips the switch on the page). Off: the status topic says offline, Home Assistant shows Dev-GG
unavailable. On: online again, everything published again. A made-up detector with an alarm-topic state.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.broker import TEST_PREFIX
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.ui, pytest.mark.ha, pytest.mark.slow]

DEVICE, LOCATION = 900238, "Regression Reconnect"
ALARM_TOPIC = TEST_PREFIX + "reconnect/alarm"
PUBLISHING = "/rest/alarm-publishing"


def set_mqtt(webui, page, enabled):
    webui.goto(page, "/connections/mqtt", "text=General Settings")
    toggle = page.locator("label", has_text="Enable MQTT").locator("input[type=checkbox]")
    if toggle.count() == 0:  # the card shows its content only when open
        page.locator("xpath=//span[normalize-space()='General Settings']/ancestor::*[.//button[contains(@class,"
                     "'btn-circle')]][1]//button[contains(@class,'btn-circle')]").first.click()
        toggle.wait_for(state="attached", timeout=5000)
    if toggle.is_checked() != enabled:
        toggle.set_checked(enabled)
        toggle.locator("xpath=ancestor::form").get_by_role("button", name="Apply", exact=True).click()
        page.wait_for_timeout(2000)


def connected(dev_gg):
    return dev_gg.get("/rest/mqttStatus").get("connected")


def wait(condition, timeout=40):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


@pytest.fixture(scope="module")
def reconnect(webui, admin, dev_gg, ha, broker):
    if not connected(dev_gg):
        pytest.skip("Dev-GG is not connected to MQTT")
    found = dev_gg.get(PUBLISHING)
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION))
    dev_gg.post(PUBLISHING, dict(found, alarmEnabled=True, alarmTopic=ALARM_TOPIC))
    time.sleep(3)
    status_topic = "genius-gateway/%s/status" % dev_gg.mac_id
    with broker.watch(status_topic, ALARM_TOPIC, "homeassistant/+/%s/+/config" % haid.detector(DEVICE)) as watch:
        time.sleep(2)
        off_at = time.time()
        set_mqtt(webui, admin, False)
        went_off = wait(lambda: not connected(dev_gg), timeout=20)
        unavailable = wait(lambda: (ha.state(ha.entity_by_unique_id(haid.detector(DEVICE) + "_smoke")["entity_id"]) or {})
                           .get("state") == "unavailable", timeout=20)
        on_at = time.time()
        set_mqtt(webui, admin, True)
        came_back = wait(lambda: connected(dev_gg), timeout=60)
        time.sleep(10)  # everything is published again
        yield {"watch": watch, "off_at": off_at, "on_at": on_at, "went_off": went_off, "unavailable": unavailable,
               "came_back": came_back, "status_topic": status_topic}
    if not connected(dev_gg):
        set_mqtt(webui, admin, True)
    dev_gg.post(PUBLISHING, found)
    webui.close()
    remove_test_data(dev_gg, ha, [LOCATION])
    broker.plant({ALARM_TOPIC: ""})


def test_switching_off_says_offline(reconnect):
    assert reconnect["went_off"]
    watch = reconnect["watch"]
    off = [m.payload for m in watch.since(reconnect["off_at"]) if m.topic == reconnect["status_topic"]]
    assert "offline" in off, "a clean disconnect announces offline itself"


def test_home_assistant_shows_dev_gg_unavailable_meanwhile(reconnect):
    assert reconnect["unavailable"]


def test_switching_on_brings_everything_back(reconnect, ha):
    assert reconnect["came_back"]
    watch = reconnect["watch"]
    since = reconnect["on_at"]
    assert watch.last(reconnect["status_topic"], since=since) == "online"
    assert json.loads(watch.last(ALARM_TOPIC, since=since)) == {"isAlarming": False, "numAlarmingDevices": 0}, \
        "the alarm topic is published again on the connect"
    assert any(m.topic.endswith("/smoke/config") for m in watch.since(since)), "the detector's discovery again"
    entity = ha.entity_by_unique_id(haid.detector(DEVICE) + "_smoke")["entity_id"]
    assert ha.wait_state(entity, "off", timeout=30) == "off", "available again in Home Assistant"


def test_no_page_errors(webui):
    assert webui.errors == []

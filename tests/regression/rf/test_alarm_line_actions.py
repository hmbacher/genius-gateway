"""Alarm line actions as other systems see them: the events of the web interface, the "Current Transmission"
sensor and the buttons of the alarm line in Home Assistant, and a second action while one is being sent.

Dev-GG transmits here: line test start and stop, on one made-up alarm line, every start followed by a stop -
from the REST API and from the buttons in Home Assistant. Fire alarm and commissioning are never sent.
"""
import json
import re
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data
from bench.events import EventStream
from conftest import wait_for

ACTIONS = "/rest/alarm-lines/do"
LINE = testdata.TEST_LINE + 0x0E
ALLOWED = ("line-test-start", "line-test-stop")
BUTTONS = {"linetest-start": "Start Line Test", "linetest-stop": "Stop Line Test",
           "firealarm-start": "Start Fire Alarm", "firealarm-stop": "Stop Fire Alarm",
           "commissioning-start": "Start Commissioning"}
PRESSABLE = ("linetest-start", "linetest-stop")
STATES = {"line-test-start": "Line Test Start", "line-test-stop": "Line Test Stop"}
IDLE = "Nothing"
SENDING_S = 3.1  # the transmission window of a line test action
# What the gateway logs when its transmitter task does not go on or cannot take an order
TX_TASK_TROUBLE = ("not handed over to the transmitter task", "Transmitter task stuck")


@pytest.fixture(scope="module")
def line(dev_gg, broker, ha_or_none, register_lines):
    """The made-up alarm line, its discovery and state topics on the broker, the event stream."""
    with broker.watch("homeassistant/+/%s/#" % haid.line(LINE),
                      "homeassistant/genius-gateway-%s/genius-alarmline-%d/#" % (dev_gg.mac_id, LINE)) as watch, \
            EventStream(dev_gg, "alarm-line-action-started", "alarm-line-action-finished") as events:
        register_lines(dev_gg.lines() + [testdata.alarm_line("Regression Actions", LINE)])
        assert watch.wait_suffix("/linetest-stop/config", timeout=20) is not None, "the line is announced"
        time.sleep(2)
        yield watch, events
        idle(dev_gg, events)
        remove_test_data(dev_gg, ha_or_none)


def idle(dev_gg, events, timeout=20):
    """Wait until no action is being sent any more."""
    end = time.time() + timeout
    while time.time() < end:
        started = events.since(time.time() - timeout, "alarm-line-action-started")
        finished = events.since(time.time() - timeout, "alarm-line-action-finished")
        if not started or (finished and finished[-1].time >= started[-1].time):
            return
        time.sleep(0.3)


def send(dev_gg, action):
    assert action in ALLOWED, "only line test start and stop are sent"
    return dev_gg.request("POST", ACTIONS, json={"lineId": LINE, "action": action})


def log_position(dev_gg):
    return dev_gg.get("/rest/log/status")["newest"]


def log_texts(dev_gg, after):
    """The texts of the log lines after number `after`."""
    texts = []
    for _ in range(50):
        answer = dev_gg.get("/rest/log", params={"after": after})
        texts += [line[3] for line in answer["lines"]]
        after = answer["next"]
        if not answer["more"]:
            break
    return texts


def configs(watch):
    return {m.topic.split("/")[-2]: json.loads(m.payload) for m in watch.messages
            if m.topic.endswith("/config") and m.payload}


def state_topic(watch):
    sensor = configs(watch)["transmission"]
    return sensor["~"] + "/" + sensor["state_topic"][2:] if sensor["state_topic"].startswith("~/") \
        else sensor["state_topic"]


def states(watch, since):
    topic = state_topic(watch)
    return [m.payload for m in watch.since(since) if m.topic == topic]


def test_line_is_announced_with_its_sensor_and_buttons(line, dev_gg):
    watch, _ = line
    found = configs(watch)
    assert set(BUTTONS) <= set(found), "five buttons"
    assert found["transmission"]["name"] == "Current Transmission"
    assert found["transmission"]["entity_category"] == "diagnostic"
    for object_id, name in BUTTONS.items():
        button = found[object_id]
        assert button["name"] == name
        assert button["device"]["identifiers"] == [haid.line(LINE)], "a button of the alarm line device"
        topics = [a["topic"] for a in button["availability"]]
        assert state_topic(watch) in topics, "a button is unavailable while something is being sent"
        assert button["availability_mode"] == "all"


def test_transmission_state_is_idle_and_retained(line, broker):
    watch, _ = line
    topic = state_topic(watch)
    assert watch.last(topic) == IDLE
    assert broker.retained(topic).get(topic) == IDLE, "retained: Home Assistant gets it after a restart"


@pytest.mark.parametrize("action", ALLOWED)
def test_action_is_reported_while_it_is_sent(line, dev_gg, action):
    watch, events = line
    idle(dev_gg, events)
    t = time.time()
    start = log_position(dev_gg)
    r = send(dev_gg, action)
    assert r.status_code == 200 and r.json() == {"success": True}
    started = events.wait("alarm-line-action-started", since=t, timeout=5)
    assert started is not None and started.data == {"lineId": LINE, "action": action}
    finished = events.wait("alarm-line-action-finished", since=t, timeout=15)
    assert finished is not None and finished.data == {"timedOut": False}
    assert finished.time - started.time >= SENDING_S - 0.5, "finished after the transmission window"
    time.sleep(1)
    assert states(watch, t) == [STATES[action], IDLE]
    texts = log_texts(dev_gg, start)
    assert any("Transmission finished." in text for text in texts), "the transmitter task got to its end"
    assert not [text for text in texts if any(trouble in text for trouble in TX_TASK_TROUBLE)]


def test_second_action_while_one_is_sent_is_refused(line, dev_gg):
    watch, events = line
    idle(dev_gg, events)
    t = time.time()
    start = log_position(dev_gg)
    assert send(dev_gg, "line-test-start").status_code == 200
    try:
        time.sleep(0.5)
        r = send(dev_gg, "line-test-stop")
        assert r.status_code == 503
        assert r.json() == {"success": False, "reason": "Previous action is still performed."}
        assert len(events.since(t, "alarm-line-action-started")) == 1, "the refused action did not start"
        busy = [text for text in log_texts(dev_gg, start) if "Previous action is still performed" in text]
        assert busy and re.search(r"\(step 'burst' for \d+ ms\)", busy[-1]), "the log names the step: %s" % busy
    finally:
        idle(dev_gg, events)
        assert send(dev_gg, "line-test-stop").status_code == 200
        idle(dev_gg, events)


def test_unknown_action_is_refused(line, dev_gg):
    """A misspelt action - nothing is sent."""
    _, events = line
    t = time.time()
    r = dev_gg.request("POST", ACTIONS, json={"lineId": LINE, "action": "line-test"})
    assert r.status_code == 500
    time.sleep(1)
    assert not events.since(t, "alarm-line-action-started")


@pytest.mark.ha
def test_buttons_in_home_assistant_send_the_line_test(line, dev_gg, ha):
    watch, events = line
    found = configs(watch)
    entities = {}
    for object_id in ("transmission",) + PRESSABLE:
        entity = ha.entity_by_unique_id(found[object_id]["unique_id"])
        assert entity is not None, "Home Assistant has %s" % object_id
        entities[object_id] = entity["entity_id"]
    assert ha.wait_state(entities["transmission"], IDLE, timeout=15) == IDLE

    def available(object_id):
        return ha.state(entities[object_id])["state"] != "unavailable"

    for object_id, action in zip(PRESSABLE, ALLOWED):  # start, then stop
        idle(dev_gg, events)
        assert wait_for(lambda: available(object_id)), "the button is there while nothing is sent"
        t = time.time()
        ha.call_service("button", "press", entities[object_id])
        started = events.wait("alarm-line-action-started", since=t, timeout=10)
        assert started is not None and started.data == {"lineId": LINE, "action": action}
        assert ha.wait_state(entities["transmission"], STATES[action], timeout=5) == STATES[action]
        assert wait_for(lambda: not available(object_id), timeout=3), "the button is unavailable while it sends"
        finished = events.wait("alarm-line-action-finished", since=t, timeout=15)
        assert finished is not None and finished.data == {"timedOut": False}
        assert ha.wait_state(entities["transmission"], IDLE, timeout=10) == IDLE
        assert wait_for(lambda: available(object_id)), "the button is back after the transmission"

"""The MQTT value tree with frames over the air: faults, alarms, last seen and signal, the supervision status -
and that an alarm is not held up by a full publish of the tree.

The tree runs below gg-test/ during these tests; its settings are put back afterwards.
"""
import time

import pytest

from bench import simulator as sim
from bench import haid, testdata
from conftest import wait_for

DEVICE = 900201
REPORTER = sim.module_of(900202)  # a made-up module, not registered
ROOT = "gg-test/tree-rf"
SETTINGS = "/rest/alarm-publishing"


@pytest.fixture(scope="module")
def tree(dev_gg, broker, made_up, register_lines):
    found = dev_gg.get(SETTINGS)
    made_up(testdata.detector(DEVICE, "Regression Tree Radio"))
    # the tree has the sums of a registered alarm line only
    register_lines([line for line in dev_gg.lines() if line["id"] != testdata.TEST_LINE]
                   + [testdata.alarm_line("Regression Tree Radio line")])
    with broker.watch("gg-test/#", "homeassistant/+/%s/#" % haid.detector(DEVICE),
                      "homeassistant/genius-gateway-%s/genius-%d/#" % (dev_gg.mac_id, DEVICE)) as watch:
        started = time.time()
        dev_gg.post(SETTINGS, dict(found, treeEnabled=True, treeBaseTopic=ROOT))
        assert watch.wait(ROOT + "/alarming_count", since=started, timeout=20), "the tree is published"
        watch.quiet(ROOT + "/", since=started)
        yield watch
    dev_gg.post(SETTINGS, found)
    time.sleep(8)
    left = broker.retained("gg-test/#")
    if left:
        broker.plant({topic: "" for topic in left})


def topic(name):
    return "%s/%s" % (ROOT, name)


DEVICE_TOPIC = "devices/%d/" % DEVICE
LINE_TOPIC = "lines/%d/" % testdata.TEST_LINE


def test_fault_over_the_air(tree, simulator):
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW), "Battery low (tree)")
    assert tree.wait(topic(DEVICE_TOPIC + "battery_low"), "true", since=sent), "battery_low true"
    assert tree.wait(topic("fault_count"), "1", since=sent), "faults of the gateway"
    assert tree.wait(topic(LINE_TOPIC + "fault_count"), "1", since=sent), "faults of the line"


def first_value(tree, name, timeout=10):
    """The first message with a payload on a topic of the tree (a clear has none)."""
    found = wait_for(lambda: [m for m in tree.since(0, topic(name)) if m.payload], timeout=timeout)
    return found[0] if found else None


def test_first_frame_gives_last_seen_and_signal(tree):
    seen = first_value(tree, DEVICE_TOPIC + "last_seen")
    assert seen and seen.payload.startswith("20") and seen.payload.endswith("Z") and "T" in seen.payload
    rssi = first_value(tree, DEVICE_TOPIC + "rssi")
    assert rssi and rssi.payload.lstrip("-").isdigit() and -120 <= int(rssi.payload) < 0


def test_fault_cleared_over_the_air(tree, simulator):
    time.sleep(3)
    sent = simulator.send(sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW), "Battery OK (tree)")
    assert tree.wait(topic(DEVICE_TOPIC + "battery_low"), "false", since=sent)
    assert tree.wait(topic("fault_count"), "0", since=sent)


def test_alarm_within_seconds(tree, simulator):
    time.sleep(3)
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start (tree)")
    message = tree.wait(topic(DEVICE_TOPIC + "alarm"), "true", since=sent, timeout=10)
    assert message and message.time - sent < 4, "alarm of the detector within 4 s"
    assert tree.wait(topic("alarm"), "true", since=sent)
    assert tree.wait(topic("alarming_count"), "1", since=sent)
    assert tree.wait(topic(LINE_TOPIC + "alarm"), "true", since=sent)


def test_alarm_ends(tree, simulator):
    time.sleep(3)
    sent = simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop (tree)")
    assert tree.wait(topic(DEVICE_TOPIC + "alarm"), "false", since=sent)
    assert tree.wait(topic("alarm"), "false", since=sent)


def test_last_seen_at_most_once_a_minute(tree, simulator):
    """More frames within a minute do not publish last seen again; a minute after the first one the
    newest follows by itself."""
    first = [m for m in tree.since(0, topic(DEVICE_TOPIC + "last_seen")) if m.payload][0]
    simulator.send(sim.supervision_series(sim.module_of(DEVICE)), "Supervision series (tree)", settle=4)
    seen = [m for m in tree.since(0, topic(DEVICE_TOPIC + "last_seen")) if m.payload]
    if time.time() - first.time < 55:
        assert len(seen) == 1, "not published again within the minute"
    later = wait_for(lambda: [m for m in tree.since(0, topic(DEVICE_TOPIC + "last_seen")) if m.payload][1:],
                     timeout=max(5, 75 - (time.time() - first.time)), interval=1)
    assert later, "the newest last seen follows"
    assert 55 <= later[0].time - first.time <= 75
    assert later[0].payload > first.payload


def test_supervision_status(tree, simulator, dev_gg):
    sent = simulator.send(sim.module_missing(REPORTER, sim.module_of(DEVICE)), "Module missing (tree)")
    assert tree.wait(topic(DEVICE_TOPIC + "reported_missing"), "true", since=sent)
    assert tree.wait(topic("fault_count"), "1", since=sent)
    reset = time.time()
    dev_gg.post("/rest/gateway-devices/device/reset-status", {"id": DEVICE})
    assert tree.wait(topic(DEVICE_TOPIC + "reported_missing"), "false", since=reset - 1)
    assert tree.wait(topic(DEVICE_TOPIC + "battery_low"), "", since=reset - 1, timeout=4) is None, \
        "the battery keeps its reported OK"


def test_alarm_is_not_held_up_by_a_full_publish(tree, simulator, dev_gg):
    """Changing the root clears the old topics and publishes everything anew - an alarm meanwhile goes
    ahead, to the tree and to Home Assistant."""
    other = ROOT + "-2"
    dev_gg.post(SETTINGS, dict(dev_gg.get(SETTINGS), treeBaseTopic=other))
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start during a full publish")
    in_tree = tree.wait("%s/%s" % (other, DEVICE_TOPIC + "alarm"), "true", since=sent, timeout=25)
    smoke = "homeassistant/genius-gateway-%s/genius-%d/smoke/state" % (dev_gg.mac_id, DEVICE)
    in_ha = tree.wait(smoke, since=sent, timeout=8)
    time.sleep(4)
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop", settle=5)
    dev_gg.post(SETTINGS, dict(dev_gg.get(SETTINGS), treeBaseTopic=ROOT))
    assert in_ha and in_ha.time - sent < 4, "the Home Assistant alarm is not delayed by the tree"
    assert in_tree and in_tree.time - sent < 3, "the alarm overtakes the tree's own full publish"

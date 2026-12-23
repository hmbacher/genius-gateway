"""MQTT value tree: every value of every smoke detector and alarm line on a topic of its own.

The tests of this file build on each other, in the order they are written: the tree is switched on, its
root changed, a made-up smoke detector added, edited and deleted, the gateway restarted, the tree
switched off. Nothing is transmitted - what the tree shows of radio packets is covered by the radio tests.
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.slow]

CUSTOM_ROOT = "gg-test/tree"
DEVICE_ID = 900201
BROADCAST_LINE = 0xFFFFFFFF
SETTINGS = "/rest/alarm-publishing"

# Change whenever a real radio module is heard - they say nothing about what a test did
VOLATILE = ("/last_seen", "/rssi")

# Retained topics as the tree would have left them for a detector and a line that do not exist any more ...
GHOST = {"devices/%d/alarm": "false", "devices/%d/location": "Ghost", "devices/%d/serial/detector": "1",
         "lines/2119672225/name": "Ghost line", "lines/2119672225/device_count": "1"}
# ... and topics that are not of the tree's layout: the gateway must leave them alone
FOREIGN = {"devices/900299/custom": "x", "devices/007/alarm": "x", "devices/abc/alarm": "x", "other/topic": "x",
           "note": "x"}


def ghost(device_id):
    return {(key % device_id if "%d" in key else key): value for key, value in GHOST.items()}


def stable(values):
    return {k: v for k, v in values.items() if not k.endswith(VOLATILE)}


class Tree:
    """The value tree of Dev-GG as a test drives and reads it."""

    def __init__(self, dev_gg, broker):
        self.gg, self.broker = dev_gg, broker
        self.default_root = "genius-gateway/%s" % dev_gg.mac_id
        self.found = {k: dev_gg.get(SETTINGS)[k] for k in ("treeEnabled", "treeBaseTopic")}
        self.root = None
        self.values = {}  # what the full publish under the default root contained

    def set(self, enabled, root):
        """Returns the time before the request: the gateway may publish the first topics of the tree before
        its answer is here (with no smoke detectors the whole tree is three topics)."""
        asked = time.time()
        self.gg.post(SETTINGS, {"treeEnabled": enabled, "treeBaseTopic": root})
        if enabled:
            self.root = root or self.default_root
        return asked

    def retained(self, root=None):
        """What a new subscriber gets under the root, relative to it. The status topic of the gateway
        (online / offline) sits next to the default root's topics and is not part of the tree."""
        root = root or self.root
        got = self.broker.retained(root + "/#")
        return {t[len(root) + 1:]: p for t, p in got.items() if t[len(root) + 1:] != "status"}

    def wait_retained(self, condition, root=None, timeout=50):
        """Poll the retained topics until condition(them) holds; returns them as last seen."""
        end = time.time() + timeout
        while True:
            now = self.retained(root)
            if condition(now) or time.time() >= end:
                return now
            time.sleep(2)

    def plant(self, root, topics):
        self.broker.plant({root + "/" + k: v for k, v in topics.items()})

    def purge(self, root, topics):
        self.broker.plant({root + "/" + k: "" for k in topics})


@pytest.fixture(scope="module")
def tree(dev_gg, broker, ha_or_none):
    # the test file before may have restarted Dev-GG: its republish after boot would hold the tree up
    dev_gg.wait_settled()
    t = Tree(dev_gg, broker)
    if t.found["treeEnabled"]:
        t.set(False, "")
        t.wait_retained(lambda r: not r, root=t.found["treeBaseTopic"] or t.default_root)
    yield t
    remove_test_data(dev_gg, ha_or_none, ["Regression Tree", "Regression Tree 2"])
    dev_gg.post(SETTINGS, t.found)
    time.sleep(3)
    left = broker.retained("gg-test/#")
    if left:
        broker.plant({topic: "" for topic in left})


@pytest.fixture(scope="module")
def watch(broker, tree):
    with broker.watch(tree.default_root + "/#", "gg-test/#") as w:
        time.sleep(2)
        yield w


def relative(watch, root, since):
    """Last payload per topic below `root` since `since`, relative to the root."""
    return {m.topic[len(root) + 1:]: m.payload for m in watch.since(since, root + "/")
            if m.topic[len(root) + 1:] != "status"}


def test_switched_off_nothing_is_retained(tree):
    assert tree.retained(tree.default_root) == {}
    assert tree.retained(CUSTOM_ROOT) == {}


def test_switching_on_publishes_every_value(tree, watch, dev_gg):
    t0 = tree.set(True, "")
    assert watch.wait(tree.default_root + "/alarming_count", since=t0, timeout=15) is not None, \
        "the tree appears under genius-gateway/<mac>"
    watch.quiet(tree.default_root + "/", idle=5, since=t0)
    values = tree.values = relative(watch, tree.default_root, t0)

    devices, lines = dev_gg.devices(), dev_gg.lines()
    alarming = [d for d in devices if d.get("isAlarming")]
    assert values["alarm"] == ("true" if alarming else "false")
    assert values["alarming_count"] == str(len(alarming))
    assert values["fault_count"].isdigit()

    for d in devices:
        p = "devices/%d/" % d["id"]
        assert values[p + "location"] == d["location"]
        assert values[p + "serial/detector"] == str(d["smokeDetector"]["sn"])
        assert values[p + "alarm"] == ("true" if d.get("isAlarming") else "false")
        radio = d.get("radioModule") or {}
        if radio.get("sn"):
            assert values[p + "serial/radio"] == str(radio["sn"])
        if radio.get("lineId"):
            assert values[p + "line_id"] == str(radio["lineId"])

    for line in lines:
        if line["id"] == BROADCAST_LINE:
            continue
        p = "lines/%d/" % line["id"]
        on_line = [d for d in devices if (d.get("radioModule") or {}).get("lineId") == line["id"]]
        if not line["registered"]:  # nothing is published, with or without smoke detectors of the gateway on it
            assert not [topic for topic in values if topic.startswith(p)], line["id"]
            continue
        assert values.get(p + "name", "") == line["name"]
        assert values[p + "device_count"] == str(len(on_line)), "every registered line is published, also an empty one"
        assert values[p + "alarm"] == ("true" if any(d.get("isAlarming") for d in on_line) else "false")


def test_status_topics_follow_the_reported_status(tree, dev_gg):
    """A flag has a value once it was reported, and none before - no OK that nobody confirmed."""
    flags = {"battery_low": 4, "device_fault": 2, "radio_fault": 8, "dismounted": 32}
    for d in dev_gg.devices():
        known = {s["flag"]: s["active"] for s in d.get("status", [])}
        for topic, flag in flags.items():
            expected = "" if flag not in known else ("true" if known[flag] else "false")
            assert tree.values["devices/%d/%s" % (d["id"], topic)] == expected, (d["id"], topic)


def test_new_subscriber_gets_exactly_the_values(tree):
    filled = {k: v for k, v in tree.values.items() if v != ""}
    assert stable(tree.retained()) == stable(filled)


def test_nothing_is_published_without_a_change(tree, watch):
    since = time.time()
    time.sleep(10)
    assert stable(relative(watch, tree.root, since)) == {}


def test_changing_the_root_moves_the_tree(tree, watch):
    ghosts = ghost(900299)
    tree.plant(CUSTOM_ROOT, {**ghosts, **FOREIGN})
    planted = tree.retained(CUSTOM_ROOT)
    assert all(k in planted for k in list(ghosts) + list(FOREIGN)), "leftovers and foreign topics are planted"

    old_root = tree.root
    t0 = tree.set(True, CUSTOM_ROOT)
    watch.quiet(CUSTOM_ROOT + "/", idle=5, since=t0)

    assert tree.wait_retained(lambda r: not r, root=old_root, timeout=45) == {}, "nothing is left under the old root"
    now = tree.wait_retained(lambda r: not any(k in r for k in ghosts))
    assert [k for k in ghosts if k in now] == [], "leftovers of a detector and a line that do not exist are cleared"
    assert {k: now.get(k) for k in FOREIGN} == FOREIGN, "topics that are not of the tree's layout are left alone"

    tree.purge(CUSTOM_ROOT, FOREIGN)
    time.sleep(1)
    filled = {k: v for k, v in tree.values.items() if v != ""}
    assert stable(tree.retained()) == stable(filled), "the same values are under the new root"


def test_added_detector_appears(tree, watch, dev_gg):
    t0 = time.time()
    dev_gg.put_device(testdata.detector(DEVICE_ID, "Regression Tree"))
    device = "%s/devices/%d/" % (tree.root, DEVICE_ID)
    line = "%s/lines/%d/" % (tree.root, testdata.TEST_LINE)

    assert watch.wait(device + "location", "Regression Tree", since=t0) is not None
    time.sleep(4)
    assert not [m for m in watch.since(t0, line) if m.payload], "its alarm line is not registered: no topic of it"
    assert watch.last(device + "reported_missing", t0) == "false"
    assert watch.last(device + "battery_low", t0) is None, "no status yet: the topic is not published at all"
    assert watch.last(device + "last_seen", t0) is None, "not heard yet: the topic is not published at all"


def test_edited_detector_changes_one_topic(tree, watch, dev_gg):
    t0 = time.time()
    dev_gg.put_device(testdata.detector(DEVICE_ID, "Regression Tree 2"))
    assert watch.wait("%s/devices/%d/location" % (tree.root, DEVICE_ID), "Regression Tree 2", since=t0) is not None
    time.sleep(3)
    assert sorted(stable(relative(watch, tree.root, t0))) == ["devices/%d/location" % DEVICE_ID]


def test_renamed_alarm_line_changes_one_topic(tree, watch, dev_gg, register_lines):
    line = "%s/lines/%d/" % (tree.root, testdata.TEST_LINE)
    name_topic = line + "name"
    t0 = time.time()
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression line")])
    time.sleep(4)
    assert not [m for m in watch.since(t0, line) if m.payload], \
        "a line that is not registered is not in the tree, also with a smoke detector of the gateway on it"
    register_lines(dev_gg.lines())
    assert watch.wait(name_topic, "Regression line", since=t0, timeout=30) is not None, \
        "the adopted line appears with its name"
    assert watch.wait(line + "device_count", "1", since=t0) is not None, "and with its smoke detector"
    time.sleep(3)

    t0 = time.time()
    dev_gg.set_lines([dict(line, name="Regression line renamed") if line["id"] == testdata.TEST_LINE else line
                      for line in dev_gg.lines()])
    assert watch.wait(name_topic, "Regression line renamed", since=t0) is not None
    time.sleep(3)
    assert sorted(stable(relative(watch, tree.root, t0))) == ["lines/%d/name" % testdata.TEST_LINE]


def test_restart_publishes_everything_again(tree, watch, dev_gg):
    ghosts = ghost(900298)
    tree.plant(CUSTOM_ROOT, {**ghosts, **FOREIGN})
    time.sleep(8)
    assert all(k in tree.retained() for k in ghosts), "without a full publish nothing is swept"

    t0 = time.time()
    dev_gg.restart()
    # the tree starts once MQTT is connected again - that can be after the web server answers
    assert watch.wait("%s/alarming_count" % tree.root, since=t0 + 3, timeout=90) is not None
    watch.quiet(tree.root + "/", idle=4, timeout=60, since=t0 + 3)
    again = relative(watch, tree.root, t0 + 3)

    assert again["devices/%d/location" % DEVICE_ID] == "Regression Tree 2"
    assert len(again) >= len(tree.values), "after the restart everything is published again"
    assert again["devices/%d/last_seen" % DEVICE_ID] == "", "nothing heard since the restart: cleared"
    assert again["devices/%d/rssi" % DEVICE_ID] == ""
    settings = dev_gg.get(SETTINGS)
    assert settings["treeEnabled"] is True and settings["treeBaseTopic"] == CUSTOM_ROOT, "the settings survived"

    now = tree.wait_retained(lambda r: not any(k in r for k in ghosts))
    assert [k for k in ghosts if k in now] == [], "the full publish after the restart clears the leftovers"
    assert {k: now.get(k) for k in FOREIGN} == FOREIGN
    tree.purge(CUSTOM_ROOT, FOREIGN)


def test_deleted_detector_is_cleared(tree, watch, dev_gg):
    device = "%s/devices/%d/" % (tree.root, DEVICE_ID)
    t0 = time.time()
    dev_gg.delete_device(DEVICE_ID)
    assert watch.wait(device + "location", "", since=t0) is not None
    assert watch.wait(device + "alarm", "", since=t0) is not None

    dev_gg.set_lines([line for line in dev_gg.lines() if line["id"] != testdata.TEST_LINE])
    mine = (str(DEVICE_ID), str(testdata.TEST_LINE))
    now = tree.wait_retained(lambda r: not [k for k in r if any(m in k for m in mine)], timeout=30)
    assert [k for k in now if any(m in k for m in mine)] == [], "nothing of the detector and its line is left"
    filled = {k: v for k, v in tree.values.items() if v != ""}
    assert stable(now) == stable(filled), "the tree is back to the values of the installation"


def test_switching_off_clears_the_tree(tree):
    tree.set(False, "")
    assert tree.wait_retained(lambda r: not r, root=CUSTOM_ROOT, timeout=45) == {}
    assert tree.retained(tree.default_root) == {}

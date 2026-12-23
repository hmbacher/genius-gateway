"""Several gateways on one broker: every gateway has devices of its own in Home Assistant.

Up to v1.7.0 smoke detectors and alarm lines were announced as genius-<id> / genius-alarmline-<id>: two gateways
that had the same one shared its Home Assistant device, and it followed whichever published last. From v1.8.0
on a gateway announces them as genius-<id>-<its MAC> - node of the discovery topics, device identifier and
start of the unique ids. The topics the states are published on are as before, below the gateway. A gateway
clears its entries under the ids of before at its first connect after every start - it keeps no record of
it, as an older firmware may have run in between. Here such entries are planted; the upgrade stage
(upgrade/test_upgrade.py) tries it with a real v1.7.0.

The broker part runs below gg-test/, where Dev-GG's discovery prefix is moved (as in test_ha_leftovers.py):
the configs "of another gateway" are planted there, and Home Assistant never sees them. The Home Assistant
tests run under the real prefix, with a made-up smoke detector and a gateway that does not exist; the
settings are put back.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.broker import TEST_PREFIX
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.ha, pytest.mark.slow]

HA_SETTINGS = "/rest/haSettings"
PREFIX = TEST_PREFIX + "own-devices/"
DEVICE, LATER, GHOST = 900227, 900228, 900229
LINE = testdata.TEST_LINE + 8
LOCATION, LATER_LOCATION, LINE_NAME = "Regression Own Ids", "Regression Own Ids Later", "Regression own ids line"
OTHER_MAC = "decaf0000002"
OTHER_GATEWAY = "genius-gateway-" + OTHER_MAC
# The names of the state topics, and the ids of v1.7.0
DETECTOR, LINE_SUB = haid.old_detector(DEVICE), haid.old_line(LINE)


def wait(condition, timeout=60):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def settled(read, timeout=90):
    """What `read` gives once it gave the same twice in a row. The gateway publishes its configs one after the
    other: a reading in between holds only some of them."""
    end, last = time.time() + timeout, None
    while True:
        now = read()
        if (now and now == last) or time.time() > end:
            return now
        last = now
        time.sleep(2)


def configs_of(broker, prefix, node):
    """{(component, object): config} the broker retains for one node of the discovery tree."""
    found = broker.retained(prefix + "+/%s/+/config" % node, 3)
    return {tuple(t[len(prefix):].split("/")[::2]): json.loads(p) for t, p in found.items() if p}


def foreign_config(sub, node):
    """A config as another gateway publishes it for the same sub-device: it reads from that gateway's topics."""
    return json.dumps({"~": PREFIX + OTHER_GATEWAY + "/" + sub, "name": "Smoke", "state_topic": "~/smoke/state",
                       "unique_id": node + "_smoke", "device": {"identifiers": [node]}}, separators=(",", ":"))


@pytest.fixture(scope="module")
def bench(dev_gg, broker, ha_or_none, register_lines):
    """Dev-GG with its discovery below gg-test/, a made-up smoke detector and a made-up alarm line. Afterwards
    the made-up data is removed, the settings are put back and gg-test/ is emptied."""
    settings = dev_gg.get(HA_SETTINGS)
    if not settings["enabled"]:
        pytest.skip("the Home Assistant integration of Dev-GG is off")
    mac = dev_gg.mac_id
    lines = dev_gg.lines()
    if not any(line["id"] == LINE for line in lines):
        register_lines(lines + [testdata.alarm_line(LINE_NAME, LINE)])
    dev_gg.post(HA_SETTINGS, dict(settings, discovery_prefix=PREFIX))
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION, line_id=LINE))
    gateway = settled(lambda: configs_of(broker, PREFIX, "genius-gateway-" + mac))
    assert gateway, "Dev-GG publishes below the test prefix"
    state = {"settings": settings, "mac": mac, "gateway": gateway, "own": {}, "foreign": {},
             "status": broker.watch("genius-gateway/%s/status" % mac), "restarts": []}
    time.sleep(3)
    state["since"] = time.time()
    try:
        yield state
    finally:
        state["status"].stop()
        dev_gg.wait_until_answering(timeout=300)
        remove_test_data(dev_gg, ha_or_none, [LOCATION, LATER_LOCATION, LINE_NAME])
        time.sleep(3)
        if dev_gg.get(HA_SETTINGS) != settings:
            dev_gg.post(HA_SETTINGS, settings)
            time.sleep(15)
        broker.plant({topic: "" for topic in broker.retained(PREFIX + "#", 4)})


def test_smoke_detectors_and_alarm_lines_are_announced_under_ids_of_this_gateway(dev_gg, broker, bench):
    mac = bench["mac"]
    own = {sub: wait(lambda sub=sub: configs_of(broker, PREFIX, sub + "-" + mac)) for sub in (DETECTOR, LINE_SUB)}
    assert own[DETECTOR] and own[LINE_SUB], "the made-up detector and line are published"
    time.sleep(5)  # all of them
    own = {sub: configs_of(broker, PREFIX, sub + "-" + mac) for sub in own}
    assert (haid.detector(DEVICE), haid.line(LINE)) == (DETECTOR + "-" + mac, LINE_SUB + "-" + mac)
    for sub, configs in own.items():
        node = sub + "-" + mac
        for key, config in configs.items():
            assert config["unique_id"].startswith(node + "_"), key
            assert config["device"]["identifiers"] == [node], key
            assert config["device"]["via_device"] == "genius-gateway-" + mac, key
            assert config["~"] == PREFIX + "genius-gateway-%s/%s" % (mac, sub), "%s: the states are where they were" % (key,)
            assert mac not in config.get("default_entity_id", ""), "%s: the entity ID does not name the gateway" % (key,)
        assert configs_of(broker, PREFIX, sub) == {}, "nothing under the id of v1.7.0"
    bench["own"] = own
    tree = PREFIX + "genius-gateway-%s/%s/" % (mac, DETECTOR)
    assert broker.retained(tree + "#", 3), "the made-up detector has its states"
    assert "own_devices" not in dev_gg.get(HA_SETTINGS), "there is nothing to choose"


def test_what_another_gateway_announces_for_the_same_ones_is_left_alone(dev_gg, broker, bench):
    """Another gateway has the same smoke detector and the same alarm line: one of v1.7.0 under the plain id,
    one of v1.8.0 under an id of its own. Whatever this gateway publishes or looks for, those stay."""
    mac, own = bench["mac"], bench["own"]
    assert own, "needs the test before"
    foreign = {
        PREFIX + "binary_sensor/%s/smoke/config" % DETECTOR: foreign_config(DETECTOR, DETECTOR),
        PREFIX + "binary_sensor/%s/smoke/config" % haid.detector(DEVICE, OTHER_MAC):
            foreign_config(DETECTOR, haid.detector(DEVICE, OTHER_MAC)),
        PREFIX + "button/%s/line_test/config" % LINE_SUB: foreign_config(LINE_SUB, LINE_SUB),
    }
    broker.plant(foreign)
    own_node = "/%s/" % haid.detector(DEVICE)
    with broker.watch(PREFIX + "#") as watch:
        time.sleep(4)
        started = time.time()
        dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX))  # everything is published again
        assert wait(lambda: [m for m in watch.since(started) if own_node in m.topic and m.payload], 60), \
            "the detector is published again"
        time.sleep(20)  # ... and the search for leftovers that follows is over
        messages = watch.since(started)
    # the switches of the three gateway settings that went with v1.8.0 are cleared whenever the gateway
    # publishes its own - they were its own
    retired = tuple("/switch/genius-gateway-%s/%s/config" % (mac, name)
                    for name in ("line_commissioning", "line_alarm", "line_test"))
    cleared = [m.topic for m in messages if m.topic.endswith("/config") and not m.payload]
    assert [topic for topic in cleared if not topic.endswith(retired)] == [], "nothing else is cleared"
    retained = broker.retained(PREFIX + "#", 3)
    assert {topic: retained.get(topic) for topic in foreign} == foreign, "what another gateway published stays"
    for sub, configs in own.items():
        assert configs_of(broker, PREFIX, sub + "-" + mac) == configs, "%s is announced as before" % sub
    assert configs_of(broker, PREFIX, "genius-gateway-" + mac) == bench["gateway"], "the gateway itself as well"
    bench["foreign"] = foreign


def test_a_detector_added_later_has_an_id_of_this_gateway_and_takes_it_along(dev_gg, broker, bench):
    mac = bench["mac"]
    later, node = haid.old_detector(LATER), haid.detector(LATER)
    dev_gg.put_device(testdata.detector(LATER, LATER_LOCATION, line_id=LINE))
    own = wait(lambda: configs_of(broker, PREFIX, node))
    assert own, "published with the id of this gateway"
    assert all(c["device"]["identifiers"] == [node] for c in own.values())
    assert configs_of(broker, PREFIX, later) == {}, "and not with the id of v1.7.0"

    dev_gg.delete_device(LATER)
    assert wait(lambda: not configs_of(broker, PREFIX, node)), "its entries go with it"
    tree = PREFIX + "genius-gateway-%s/%s/#" % (mac, later)
    assert wait(lambda: not [t for t, p in broker.retained(tree, 2).items() if p]), "and so do its states"


def test_a_restart_changes_nothing_and_leftovers_of_both_forms_are_cleared(dev_gg, broker, bench):
    """A smoke detector the gateway no longer has may have left entries of v1.7.0 and of v1.8.0: both go."""
    mac, own, foreign = bench["mac"], bench["own"], bench["foreign"]
    assert own and foreign, "needs the tests before"
    ghost = haid.old_detector(GHOST)
    base = PREFIX + "genius-gateway-%s/%s" % (mac, ghost)
    ghosts = {
        PREFIX + "binary_sensor/%s/smoke/config" % haid.detector(GHOST): json.dumps({"~": base, "name": "Smoke"}),
        PREFIX + "sensor/%s/battery/config" % ghost: json.dumps({"~": base, "name": "Battery"}),
        base + "/smoke/state": "OFF",
    }
    elsewhere = {
        PREFIX + "binary_sensor/%s/smoke/config" % haid.detector(GHOST, OTHER_MAC):
            json.dumps({"~": PREFIX + OTHER_GATEWAY + "/" + ghost, "name": "Smoke"}),
    }
    broker.plant({**ghosts, **elsewhere})

    own_node = "/%s/" % haid.detector(DEVICE)
    with broker.watch(PREFIX + "#") as watch:
        time.sleep(4)
        started = time.time()
        dev_gg.restart()
        assert wait(lambda: [m for m in watch.since(started) if own_node in m.topic and m.payload], 120), \
            "the detector is published with the id of this gateway after the restart"
        bench["restarts"].append((started, time.time()))
        left = wait(lambda: not [t for t in ghosts if broker.retained(PREFIX + "#", 3).get(t)], 90)
        messages = watch.since(started)
    assert left, "left on the broker: %s" % [t for t in ghosts if broker.retained(PREFIX + "#", 3).get(t)]
    assert [m.topic for m in messages if own_node in m.topic and m.topic.endswith("/config") and not m.payload] == [], \
        "nothing of the detector is cleared"
    retained = broker.retained(PREFIX + "#", 3)
    assert [t for t in {**elsewhere, **foreign} if not retained.get(t)] == [], \
        "what another gateway published is left alone"
    for sub, configs in own.items():
        assert configs_of(broker, PREFIX, sub + "-" + mac) == configs, "%s is announced as before the restart" % sub


def test_what_an_older_firmware_announced_goes_at_the_next_start__before_the_new_ones_come(dev_gg, broker, bench):
    """Back to v1.7.0 and on to v1.8.0 again: v1.7.0 announced the smoke detectors and alarm lines under its
    ids, next to those of v1.8.0. The gateway looks for them after every start, clears them first and
    announces its own a few seconds later, so that Home Assistant has dropped the old entities by then."""
    mac, own, foreign = bench["mac"], bench["own"], bench["foreign"]
    assert own and foreign, "needs the tests before"
    old = {}
    for sub, configs in own.items():
        for (component, obj), config in configs.items():
            topic = PREFIX + "%s/%s/%s/config" % (component, sub, obj)
            if topic not in foreign:  # those are another gateway's
                old[topic] = json.dumps(config, separators=(",", ":")).replace(sub + "-" + mac, sub)
    assert len(old) >= 4 and all(json.loads(p)["device"]["identifiers"][0] in (DETECTOR, LINE_SUB) for p in old.values())
    broker.plant(old)

    new_nodes = ("/%s/" % haid.detector(DEVICE), "/%s/" % haid.line(LINE))
    with broker.watch(PREFIX + "#") as watch:
        time.sleep(4)
        started = time.time()
        dev_gg.restart()
        assert wait(lambda: [m for m in watch.since(started) if new_nodes[0] in m.topic and m.payload], 120), \
            "the detector is published with the id of this gateway after the restart"
        bench["restarts"].append((started, time.time()))
        time.sleep(15)  # all of them, and the search for leftovers
        messages = watch.since(started)
    cleared = {m.topic: m.time for m in messages if m.topic in old and not m.payload}
    assert sorted(set(old) - set(cleared)) == [], "not cleared"
    announced = [m.time for m in messages if m.topic.endswith("/config") and m.payload
                 and any(node in m.topic for node in new_nodes)]
    assert min(announced) - max(cleared.values()) >= 2.5, "Home Assistant gets time to drop the old entities"
    # (the gateway also clears topics of its own from before v1.6.0 at every start - not looked at here)
    assert [m.topic for m in messages if m.topic.endswith("/config") and not m.payload and m.topic not in old
            and ("/%s" % DETECTOR in m.topic or "/%s" % LINE_SUB in m.topic)] == [], \
        "nothing else of the detector and the line is cleared - not the new ones, not another gateway's"
    retained = broker.retained(PREFIX + "#", 3)
    assert [t for t in old if retained.get(t)] == [], "nothing of the older firmware is left"
    assert [t for t in foreign if retained.get(t) != foreign[t]] == [], "what another gateway published is left alone"
    for sub, configs in own.items():
        assert configs_of(broker, PREFIX, sub + "-" + mac) == configs, "%s is announced as before the restart" % sub


def _in_home_assistant(ha, node):
    """(device, {unique_id: entity_id}) Home Assistant has for one node of the discovery tree."""
    device = next((d for d in ha.devices() if ["mqtt", node] in d.get("identifiers", [])), None)
    entities = {e["unique_id"]: e["entity_id"] for e in ha.entities()
                if str(e.get("unique_id", "")).startswith(node + "_")}
    return device, entities


def test_home_assistant_has_them_as_devices_of_this_gateway(dev_gg, broker, ha, bench):
    settings, mac = bench["settings"], bench["mac"]
    dev_gg.post(HA_SETTINGS, settings)  # the real prefix: Home Assistant gets the made-up detector
    node = haid.detector(DEVICE)
    assert wait(lambda: len(_in_home_assistant(ha, node)[1]) >= 3), "the made-up detector is in Home Assistant"
    time.sleep(5)
    device, ids = _in_home_assistant(ha, node)
    assert device["name"] == LOCATION, "its name is the location"
    gateway = next(d for d in ha.devices() if ["mqtt", "genius-gateway-" + mac] in d.get("identifiers", []))
    assert device["via_device_id"] == gateway["id"]
    assert [entity_id for entity_id in ids.values() if mac in entity_id] == [], "no entity ID names the gateway"
    assert _in_home_assistant(ha, DETECTOR) == (None, {}), "no device under the id of v1.7.0"
    real = [haid.detector(d["id"]) for d in dev_gg.devices() if not testdata.is_made_up(d)] + \
           [haid.line(line["id"]) for line in dev_gg.lines()
            if line["registered"] and not testdata.is_test_line(line["id"])]
    for sub in real:
        assert wait(lambda sub=sub: _in_home_assistant(ha, sub)[1], 30), "%s is in Home Assistant" % sub
    bench["in_ha"] = ids


def test_the_same_detector_on_another_gateway_is_a_second_device_in_home_assistant(dev_gg, broker, ha, bench):
    """What the ids of their own are for. The other gateway does not exist: its configs are those of Dev-GG
    with a made-up MAC, and they are cleared again."""
    mac, mine = bench["mac"], bench.get("in_ha")
    assert mine, "needs the test before"
    node, other_node = haid.detector(DEVICE), haid.detector(DEVICE, OTHER_MAC)
    twin = {}
    for topic, payload in broker.retained("homeassistant/+/%s/+/config" % node, 4).items():
        if payload:
            config = json.loads(payload.replace(mac, OTHER_MAC))
            config["device"].pop("via_device", None)  # that gateway is not in Home Assistant
            twin[topic.replace(mac, OTHER_MAC)] = json.dumps(config)
    assert len(twin) == len(mine), "the configs of the made-up detector"
    try:
        broker.publish_for_made_up_gateway(twin, OTHER_MAC)
        assert wait(lambda: len(_in_home_assistant(ha, other_node)[1]) == len(mine), 30), \
            "Home Assistant has the detector of the other gateway: %s" % (_in_home_assistant(ha, other_node),)
        time.sleep(3)
        other_device, theirs = _in_home_assistant(ha, other_node)
        device, now = _in_home_assistant(ha, node)
        assert other_device["id"] != device["id"], "two devices"
        assert now == mine, "the entities of this gateway keep their entity IDs"
        assert {uid[len(other_node):]: entity_id for uid, entity_id in theirs.items()} == \
            {uid[len(node):]: entity_id + "_2" for uid, entity_id in mine.items()}, \
            "Home Assistant numbers the entity IDs that are taken"
    finally:
        broker.publish_for_made_up_gateway({topic: "" for topic in twin}, OTHER_MAC)
    assert wait(lambda: _in_home_assistant(ha, other_node) == (None, {}), 30), "the device of the other gateway is gone"
    assert _in_home_assistant(ha, node)[1] == mine, "and this gateway's is as it was"


def test_the_mqtt_connection_stays_through_all_of_it(bench):
    """Every publish above is followed by a search that brings the retained topics of the gateway back from
    the broker in one burst. Up to v1.7.0 the MQTT client gave a message 20 ms to arrive in full and ended
    the connection otherwise (src/MqttMidMessageWait.cpp); the broker then publishes the last will."""
    assert bench["own"], "needs the tests before"
    offline = [m.time for m in bench["status"].since(bench["since"]) if m.payload == "offline"]
    assert [time.strftime("%H:%M:%S", time.localtime(t)) for t in offline
            if not any(started <= t <= ended for started, ended in bench["restarts"])] == [], \
        "the gateway lost its MQTT connection at these times"

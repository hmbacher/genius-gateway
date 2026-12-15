"""Several gateways on one broker: separate devices per gateway in Home Assistant.

Up to v1.7.0 smoke detectors and alarm lines are announced as genius-<id> / genius-alarmline-<id>: two gateways
that have the same one share its Home Assistant device, and it follows whichever published last. A gateway
that is new to Home Assistant announces them as genius-<id>-<its MAC> - a device of its own per gateway; one
that is there already keeps the shared ids, so that Home Assistant does not create its devices anew. The
gateway finds out which of the two it is by what the broker holds (own_devices in /rest/haSettings is null
until then). The topics the states are published on are the same in both forms. With the shared ids a gateway
tells when somebody else publishes one of its sub-devices (/rest/haConflicts), and
/rest/haConflicts/separate gives it devices of its own.

The broker part runs below gg-test/, where Dev-GG's discovery prefix is moved (as in test_ha_leftovers.py):
the configs "of another gateway" are planted there, and Home Assistant never sees them. The last test runs
under the real prefix, with made-up data and the sub-devices Dev-GG has; the settings are put back.
"""
import copy
import json
import re
import time

import pytest

from bench import testdata
from bench.broker import TEST_PREFIX
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.ha, pytest.mark.slow]

HA_SETTINGS = "/rest/haSettings"
CONFLICTS = "/rest/haConflicts"
PREFIX = TEST_PREFIX + "own-devices/"
DEVICE, LATER, GHOST = 900227, 900228, 900229
LINE = testdata.TEST_LINE + 8
LOCATION, LATER_LOCATION, LINE_NAME = "Regression Own Ids", "Regression Own Ids Later", "Regression own ids line"
OTHER_GATEWAY = "genius-gateway-decaf00000002"
DETECTOR_ID, LINE_ID = "genius-%d" % DEVICE, "genius-alarmline-%d" % LINE
# With the detector above, the one Dev-GG has and the two alarm lines: 16 sub-devices, two groups of the change
MANY = [900209, 900210, 900230, 900239, 900244, 900249, 900250, 900257, 900258, 900259, 900270, 900279]
MANY_LOCATION = "Regression Own Ids Many"


def wait(condition, timeout=60):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def configs_of(broker, prefix, node):
    """{(component, object): config} the broker retains for one node of the discovery tree."""
    found = broker.retained(prefix + "+/%s/+/config" % node, 3)
    return {tuple(t[len(prefix):].split("/")[::2]): json.loads(p) for t, p in found.items() if p}


def differences(expected, found):
    """What differs between two sets of configs, for the message of a failed comparison."""
    return {key: {field: (expected.get(key, {}).get(field), found.get(key, {}).get(field))
                  for field in set(expected.get(key, {})) | set(found.get(key, {}))
                  if expected.get(key, {}).get(field) != found.get(key, {}).get(field)}
            for key in set(expected) | set(found) if expected.get(key) != found.get(key)}


def foreign_config(sub_id):
    """A config as another gateway publishes it for the same sub-device: it reads from that gateway's topics."""
    return json.dumps({"~": PREFIX + OTHER_GATEWAY + "/" + sub_id, "name": "Smoke", "state_topic": "~/smoke/state",
                       "unique_id": sub_id + "_smoke", "device": {"identifiers": [sub_id]}}, separators=(",", ":"))


def as_own(config, sub_id, mac):
    """What a config of the shared form has to look like with the ids of this gateway: the unique id and the
    device identifier name the gateway, nothing else changes - the entity IDs asked for are the same."""
    own = copy.deepcopy(config)
    assert own["unique_id"].startswith(sub_id + "_"), own["unique_id"]
    own["unique_id"] = sub_id + "-" + mac + own["unique_id"][len(sub_id):]
    assert own["device"]["identifiers"] == [sub_id]
    own["device"]["identifiers"] = [sub_id + "-" + mac]
    return own


def form(dev_gg):
    """own_devices as the gateway reports it: True, False, or None while it has not found out."""
    return dev_gg.get(HA_SETTINGS)["own_devices"]


def own_shared_configs(broker, mac, sub):
    """The configs under the shared id of a sub-device that Dev-GG published - not those of another gateway."""
    return {key: config for key, config in configs_of(broker, PREFIX, sub).items()
            if config.get("~", "").startswith(PREFIX + "genius-gateway-%s/" % mac)}


@pytest.fixture(scope="module")
def bench(dev_gg, broker, ha_or_none):
    """Dev-GG with its discovery below gg-test/, the shared ids, a made-up smoke detector and a made-up alarm
    line. Afterwards the made-up data is removed, the settings are put back and gg-test/ is emptied."""
    settings = dev_gg.get(HA_SETTINGS)
    if not settings["enabled"]:
        pytest.skip("the Home Assistant integration of Dev-GG is off")
    mac = dev_gg.mac_id
    lines = dev_gg.lines()
    if not any(line["id"] == LINE for line in lines):
        dev_gg.set_lines(lines + [testdata.alarm_line(LINE_NAME, LINE)])
    dev_gg.post(HA_SETTINGS, dict(settings, discovery_prefix=PREFIX, own_devices=False))
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION, line_id=LINE))
    gateway = wait(lambda: configs_of(broker, PREFIX, "genius-gateway-" + mac))
    assert gateway, "Dev-GG publishes below the test prefix"
    state = {"settings": settings, "mac": mac, "gateway": gateway, "shared": {},
             "status": broker.watch("genius-gateway/%s/status" % mac), "restarts": []}
    time.sleep(3)
    state["since"] = time.time()
    try:
        yield state
    finally:
        state["status"].stop()
        dev_gg.wait_until_answering(timeout=300)
        remove_test_data(dev_gg, ha_or_none, [LOCATION, LATER_LOCATION, LINE_NAME, MANY_LOCATION])
        time.sleep(3)
        if dev_gg.get(HA_SETTINGS) != settings:
            dev_gg.post(HA_SETTINGS, settings)
            time.sleep(15)
        broker.plant({topic: "" for topic in broker.retained(PREFIX + "#", 4)})


def test_ids_of_this_gateway_replace_the_shared_ones(dev_gg, broker, bench):
    mac = bench["mac"]
    shared = {sub: wait(lambda sub=sub: configs_of(broker, PREFIX, sub)) for sub in (DETECTOR_ID, LINE_ID)}
    assert shared[DETECTOR_ID] and shared[LINE_ID], "the made-up detector and line are published"
    time.sleep(5)  # all of them
    shared = {sub: configs_of(broker, PREFIX, sub) for sub in shared}
    for sub, configs in shared.items():
        for key, config in configs.items():
            assert config["unique_id"].startswith(sub + "_") and config["device"]["identifiers"] == [sub], key
            assert config["~"] == PREFIX + "genius-gateway-%s/%s" % (mac, sub), key
    bench["shared"] = shared
    tree = PREFIX + "genius-gateway-%s/%s/" % (mac, DETECTOR_ID)
    states = sorted(broker.retained(tree + "#", 3))
    assert states, "the made-up detector has its states"

    # Another gateway has the same detector: its entry is not this gateway's to clear
    elsewhere = PREFIX + "binary_sensor/%s/smoke_elsewhere/config" % DETECTOR_ID
    broker.plant({elsewhere: foreign_config(DETECTOR_ID)})

    with broker.watch(PREFIX + "#") as watch:
        time.sleep(4)
        started = time.time()
        dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=True))
        own = {}
        for sub, configs in shared.items():
            own[sub] = wait(lambda sub=sub, n=len(configs): len(configs_of(broker, PREFIX, sub + "-" + mac)) >= n and
                            configs_of(broker, PREFIX, sub + "-" + mac))
            assert own[sub], "%s is published as %s-%s" % (sub, sub, mac)
        time.sleep(3)
        messages = watch.since(started)

    for sub, configs in shared.items():
        assert sorted(own[sub]) == sorted(configs), sub
        for key, config in configs.items():
            assert own[sub][key] == as_own(config, sub, mac), (sub, key)
    assert configs_of(broker, PREFIX, LINE_ID) == {}, "the entries of the shared form are cleared"
    assert sorted(configs_of(broker, PREFIX, DETECTOR_ID)) == [("binary_sensor", "smoke_elsewhere")], \
        "cleared - but for what another gateway published"

    # Home Assistant drops the old entities before the new ones ask for their entity IDs
    shape = re.compile(re.escape(PREFIX) + r"[^/]+/genius-(?:alarmline-)?\d+(-[0-9a-f]{12})?/[^/]+/config$")
    cleared = [m.time for m in messages if not m.payload and shape.match(m.topic) and not shape.match(m.topic).group(1)]
    published = [m.time for m in messages if m.payload and shape.match(m.topic) and shape.match(m.topic).group(1)]
    assert cleared and published and max(cleared) < min(published), "first cleared, then published"

    assert sorted(broker.retained(tree + "#", 3)) == states, "the states stay on their topics"
    assert configs_of(broker, PREFIX, "genius-gateway-" + mac) == bench["gateway"], "the gateway itself is as before"
    assert dev_gg.get(HA_SETTINGS)["own_devices"] is True


def test_a_detector_added_later_has_an_id_of_this_gateway_and_takes_it_along(dev_gg, broker, bench):
    mac = bench["mac"]
    later = "genius-%d" % LATER
    dev_gg.put_device(testdata.detector(LATER, LATER_LOCATION, line_id=LINE))
    own = wait(lambda: configs_of(broker, PREFIX, later + "-" + mac))
    assert own, "published with the id of this gateway"
    assert all(c["device"]["identifiers"] == [later + "-" + mac] for c in own.values())
    assert configs_of(broker, PREFIX, later) == {}, "and not with the shared id"

    dev_gg.delete_device(LATER)
    assert wait(lambda: not configs_of(broker, PREFIX, later + "-" + mac)), "its entries go with it"
    tree = PREFIX + "genius-gateway-%s/%s/#" % (mac, later)
    assert wait(lambda: not [t for t, p in broker.retained(tree, 2).items() if p]), "and so do its states"


def test_no_conflict_is_reported_with_ids_of_its_own(dev_gg, broker, bench):
    """Whatever another gateway publishes under the shared id is nothing this gateway takes part in."""
    assert bench["shared"], "needs the test before"
    broker.plant({PREFIX + "%s/%s/%s/config" % (key[0], DETECTOR_ID, key[1]): foreign_config(DETECTOR_ID)
                  for key in bench["shared"][DETECTOR_ID]})
    time.sleep(6)
    assert dev_gg.get(CONFLICTS) == {"unseen": False, "conflicts": []}


def test_a_restart_keeps_the_ids_and_leftovers_of_both_forms_are_cleared(dev_gg, broker, bench):
    mac = bench["mac"]
    assert bench["shared"], "needs the tests before"
    ghost = "genius-%d" % GHOST
    base = PREFIX + "genius-gateway-%s/%s" % (mac, ghost)
    ghosts = {
        PREFIX + "binary_sensor/%s-%s/smoke/config" % (ghost, mac): json.dumps({"~": base, "name": "Smoke"}),
        PREFIX + "sensor/%s/battery/config" % ghost: json.dumps({"~": base, "name": "Battery"}),
        base + "/smoke/state": "OFF",
    }
    foreign = {
        PREFIX + "binary_sensor/%s-%s/smoke/config" % (ghost, OTHER_GATEWAY[-12:]):
            json.dumps({"~": PREFIX + OTHER_GATEWAY + "/" + ghost, "name": "Smoke"}),
    }
    broker.plant({**ghosts, **foreign})

    own_node = "/%s-%s/" % (DETECTOR_ID, mac)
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
        "nothing of the detector is cleared: the form did not change"
    retained = broker.retained(PREFIX + "#", 3)
    assert [t for t in foreign if not retained.get(t)] == [], "what another gateway published is left alone"
    for key in bench["shared"][DETECTOR_ID]:
        config = json.loads(retained[PREFIX + "%s/%s/%s/config" % (key[0], DETECTOR_ID, key[1])])
        assert config["~"].startswith(PREFIX + OTHER_GATEWAY), "the shared id belongs to the other gateway: %s" % (key,)
    assert dev_gg.get(HA_SETTINGS)["own_devices"] is True


def test_back_to_the_shared_ids_and_the_other_gateway_is_reported(dev_gg, broker, bench):
    """The other gateway's configs under the shared id (planted two tests ago) are what the broker retains
    when this gateway comes back to it: it publishes its own - and tells that somebody else does, too."""
    mac, shared = bench["mac"], bench["shared"]
    assert shared, "needs the tests before"
    dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=False))
    for sub, configs in shared.items():
        expected = dict(configs)
        if sub == DETECTOR_ID:  # the entry of the other gateway this one has no entity for
            expected[("binary_sensor", "smoke_elsewhere")] = json.loads(foreign_config(sub))
        assert wait(lambda sub=sub, expected=expected: configs_of(broker, PREFIX, sub) == expected), \
            "%s is published as before: %s" % (sub, differences(expected, configs_of(broker, PREFIX, sub)))
        assert wait(lambda sub=sub: not configs_of(broker, PREFIX, sub + "-" + mac)), "%s-%s is cleared" % (sub, mac)

    found = wait(lambda: dev_gg.get(CONFLICTS)["conflicts"] and dev_gg.get(CONFLICTS), 30)
    assert found, "the conflict is reported"
    assert found["unseen"] is True
    assert [c["id"] for c in found["conflicts"]] == [DETECTOR_ID]
    conflict = found["conflicts"][0]
    device = next(iter(shared[DETECTOR_ID].values()))["device"]
    assert conflict["other"] == OTHER_GATEWAY
    assert conflict["name"] == device["name"] and conflict["area"] == device.get("suggested_area", "")
    assert isinstance(conflict["seconds"], int) and 0 <= conflict["seconds"] < 120


def test_the_report_is_acknowledged_and_a_new_one_shows_again(dev_gg, broker, bench):
    shared = bench["shared"]
    assert shared, "needs the tests before"
    assert dev_gg.post(CONFLICTS + "/acknowledge") == {"success": True}
    seen = dev_gg.get(CONFLICTS)
    assert seen["unseen"] is False and [c["id"] for c in seen["conflicts"]] == [DETECTOR_ID], \
        "acknowledged, and still listed"

    # The other gateway publishes while this one is connected: the alarm line this time
    broker.plant({PREFIX + "%s/%s/%s/config" % (key[0], LINE_ID, key[1]): foreign_config(LINE_ID)
                  for key in shared[LINE_ID]})
    found = wait(lambda: dev_gg.get(CONFLICTS)["unseen"] and dev_gg.get(CONFLICTS), 30)
    assert found, "the new conflict shows"
    assert sorted(c["id"] for c in found["conflicts"]) == sorted([DETECTOR_ID, LINE_ID])
    line = next(c for c in found["conflicts"] if c["id"] == LINE_ID)
    assert line["other"] == OTHER_GATEWAY and line["name"] == next(iter(shared[LINE_ID].values()))["device"]["name"]

    # A sub-device that is removed takes its report along
    dev_gg.delete_device(DEVICE)
    assert wait(lambda: [c["id"] for c in dev_gg.get(CONFLICTS)["conflicts"]] == [LINE_ID], 30)
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION, line_id=LINE))


def test_separating_gives_ids_of_this_gateway_and_ends_the_report(dev_gg, guest_gg, anonymous_gg, broker, bench):
    """The way out of a conflict that the web interface offers. Only for administrators."""
    mac, shared = bench["mac"], bench["shared"]
    assert shared, "needs the tests before"
    assert form(dev_gg) is False and dev_gg.get(CONFLICTS)["conflicts"], "shared ids, and a conflict is reported"
    for gateway in (anonymous_gg, guest_gg):
        assert gateway.request("POST", CONFLICTS + "/separate").status_code in (401, 403)
    time.sleep(2)
    assert form(dev_gg) is False, "refused, and nothing changed"

    assert dev_gg.post(CONFLICTS + "/separate") == {"success": True}
    assert form(dev_gg) is True
    assert dev_gg.get(CONFLICTS) == {"unseen": False, "conflicts": []}, "nothing to report with ids of its own"
    for sub, configs in shared.items():
        own = wait(lambda sub=sub, n=len(configs): len(configs_of(broker, PREFIX, sub + "-" + mac)) >= n)
        assert own, "%s is published as %s-%s" % (sub, sub, mac)
        assert wait(lambda sub=sub: not own_shared_configs(broker, mac, sub)), "its own entries under %s are cleared" % sub
    # What the other gateway published under the shared ids is not this gateway's to clear
    foreign = configs_of(broker, PREFIX, LINE_ID)
    assert foreign and all(c["~"].startswith(PREFIX + OTHER_GATEWAY) for c in foreign.values())
    assert dev_gg.post(CONFLICTS + "/separate") == {"success": True}, "a second time changes nothing"
    assert form(dev_gg) is True

    dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=False))
    for sub, configs in shared.items():
        assert wait(lambda sub=sub, n=len(configs): len(own_shared_configs(broker, mac, sub)) == n), \
            "%s is back under the shared id" % sub
        assert wait(lambda sub=sub: not configs_of(broker, PREFIX, sub + "-" + mac)), "%s-%s is cleared" % (sub, mac)


def test_a_gateway_that_is_in_home_assistant_keeps_the_shared_ids(dev_gg, broker, bench):
    """What an update from v1.7.0 meets: nobody has set the form, and the broker holds the smoke detectors and
    alarm lines of this gateway under the shared ids. They stay as they are - nothing is cleared, nothing is
    created anew in Home Assistant."""
    mac, shared = bench["mac"], bench["shared"]
    assert shared, "needs the tests before"
    time.sleep(5)
    before = {sub: own_shared_configs(broker, mac, sub) for sub in shared}
    assert all(sorted(before[sub]) == sorted(shared[sub]) for sub in shared), "the shared form, complete"
    with broker.watch(PREFIX + "#") as watch:
        time.sleep(4)
        started = time.time()
        dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=None))
        assert wait(lambda: form(dev_gg) is not None, 60), "the gateway has found out"
        time.sleep(8)
        messages = watch.since(started)
    assert form(dev_gg) is False, "it is in Home Assistant with the shared ids, and keeps them"
    assert [m.topic for m in messages if m.topic == PREFIX + "genius-gateway-%s/probe" % mac], \
        "it asked the broker (the marker that ends the question)"
    configs = [m for m in messages if m.topic.endswith("/config")]
    assert [m.topic for m in configs if not m.payload] == [], "nothing is cleared"
    assert [m.topic for m in configs if "-%s/" % mac in m.topic.split("/genius-gateway-")[0]] == [], \
        "nothing is published with an id of this gateway"
    assert {sub: own_shared_configs(broker, mac, sub) for sub in shared} == before
    assert broker.retained(PREFIX + "genius-gateway-%s/probe" % mac, 2) == {}, "the marker is not retained"

    # A request that does not know the setting - a client of v1.7.0 - changes nothing about it
    without = {key: value for key, value in bench["settings"].items() if key != "own_devices"}
    answer = dev_gg.post(HA_SETTINGS, dict(without, discovery_prefix=PREFIX))
    assert answer["own_devices"] is False


def test_a_gateway_that_is_new_to_home_assistant_gets_ids_of_its_own(dev_gg, broker, bench):
    """Nobody has set the form, and the broker holds nothing of this gateway's smoke detectors and alarm lines:
    a gateway that is set up now. It starts with devices of its own - whatever another gateway holds there."""
    mac, shared = bench["mac"], bench["shared"]
    assert shared, "needs the tests before"
    off = dict(bench["settings"], discovery_prefix=PREFIX, enabled=False, own_devices=None)
    assert dev_gg.post(HA_SETTINGS, off)["own_devices"] is None
    assert wait(lambda: not any(own_shared_configs(broker, mac, sub) for sub in shared), 60), \
        "switched off: its entries are cleared"
    # The other gateway has the same smoke detector there
    elsewhere = configs_of(broker, PREFIX, DETECTOR_ID)
    assert sorted(elsewhere) == [("binary_sensor", "smoke_elsewhere")], "left from the first test: %s" % sorted(elsewhere)
    time.sleep(3)
    assert form(dev_gg) is None, "nothing to find out while the integration is off"

    # Switched on by a request without the setting: still for the gateway to find out
    on = {key: value for key, value in bench["settings"].items() if key != "own_devices"}
    dev_gg.post(HA_SETTINGS, dict(on, discovery_prefix=PREFIX, enabled=True))
    assert wait(lambda: form(dev_gg) is not None, 60), "the gateway has found out"
    assert form(dev_gg) is True, "new to Home Assistant: ids of its own"
    for sub, configs in shared.items():
        own = wait(lambda sub=sub, n=len(configs): len(configs_of(broker, PREFIX, sub + "-" + mac)) >= n and
                   configs_of(broker, PREFIX, sub + "-" + mac))
        assert own, "%s is published as %s-%s" % (sub, sub, mac)
        for key, config in shared[sub].items():
            assert own[key] == as_own(config, sub, mac), (sub, key)
        assert own_shared_configs(broker, mac, sub) == {}, "and not under the shared id"
    assert configs_of(broker, PREFIX, DETECTOR_ID) == elsewhere, "the entry of the other gateway is untouched"

    started = time.time()
    dev_gg.restart()
    dev_gg.wait_until_answering(timeout=300)
    bench["restarts"].append((started, time.time()))
    time.sleep(20)
    assert form(dev_gg) is True, "found out once: kept over a restart"

    dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=False))
    for sub, configs in shared.items():
        assert wait(lambda sub=sub, n=len(configs): len(own_shared_configs(broker, mac, sub)) == n, 90), \
            "%s is back under the shared id" % sub
        assert wait(lambda sub=sub: not configs_of(broker, PREFIX, sub + "-" + mac)), "%s-%s is cleared" % (sub, mac)


def _config_counts(broker, mac):
    """({shared id: number of configs}, {id of this gateway: number of configs}) of the many detectors."""
    retained = [t for t, p in broker.retained(PREFIX + "+/+/+/config", 6).items() if p]
    shared = {device: sum(1 for t in retained if "/genius-%d/" % device in t) for device in MANY}
    own = {device: sum(1 for t in retained if "/genius-%d-%s/" % (device, mac) in t) for device in MANY}
    return shared, own


def test_many_sub_devices_change_their_ids_in_groups(dev_gg, broker, bench):
    """The entries of the other form are looked up for eight sub-devices at a time. Twelve more smoke
    detectors make it two groups - and some 100 KB of retained configs coming back per group."""
    mac = bench["mac"]
    assert bench["shared"], "needs the tests before"
    per_detector = len(bench["shared"][DETECTOR_ID])
    full, none = {device: per_detector for device in MANY}, {device: 0 for device in MANY}
    for device in MANY:
        dev_gg.put_device(testdata.detector(device, MANY_LOCATION, line_id=LINE))
    assert wait(lambda: _config_counts(broker, mac) == (full, none), 120), _config_counts(broker, mac)

    dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=True))
    assert wait(lambda: _config_counts(broker, mac) == (none, full), 120), \
        "(shared ids left, ids of this gateway): %s" % (_config_counts(broker, mac),)

    dev_gg.post(HA_SETTINGS, dict(bench["settings"], discovery_prefix=PREFIX, own_devices=False))
    assert wait(lambda: _config_counts(broker, mac) == (full, none), 120), \
        "(shared ids, ids of this gateway left): %s" % (_config_counts(broker, mac),)

    for device in MANY:
        dev_gg.delete_device(device)
        time.sleep(0.5)
    assert wait(lambda: _config_counts(broker, mac) == (none, none), 60), _config_counts(broker, mac)


def _in_home_assistant(ha, node):
    """(device, {unique_id: entity_id}) Home Assistant has for one node of the discovery tree."""
    device = next((d for d in ha.devices() if ["mqtt", node] in d.get("identifiers", [])), None)
    entities = {e["unique_id"]: e["entity_id"] for e in ha.entities()
                if str(e.get("unique_id", "")).startswith(node + "_")}
    return device, entities


def test_home_assistant_has_a_device_of_this_gateway_and_the_ids_of_before_afterwards(dev_gg, broker, ha, bench):
    settings, mac = bench["settings"], bench["mac"]
    if settings["own_devices"] is not False:
        pytest.skip("Dev-GG has ids of its own already - the test would end with the shared ones")
    real = ["genius-%d" % d["id"] for d in dev_gg.devices() if not testdata.is_made_up(d)] + \
           ["genius-alarmline-%d" % line["id"] for line in dev_gg.lines() if not testdata.is_test_line(line["id"])]
    before = {uid: eid for uid, eid in ha.found["entities"].items() if any(uid.startswith(sub + "_") for sub in real)}

    # The shared form first, as Home Assistant had it: the made-up detector as well
    dev_gg.post(HA_SETTINGS, dict(settings, own_devices=False))
    assert wait(lambda: len(_in_home_assistant(ha, DETECTOR_ID)[1]) >= 3), "the made-up detector is in Home Assistant"
    time.sleep(5)
    shared_device, shared_ids = _in_home_assistant(ha, DETECTOR_ID)
    assert shared_device and shared_device["name"] == LOCATION

    dev_gg.post(HA_SETTINGS, dict(settings, own_devices=True))
    own_node = "%s-%s" % (DETECTOR_ID, mac)
    assert wait(lambda: len(_in_home_assistant(ha, own_node)[1]) >= len(shared_ids)), "the device of this gateway"
    time.sleep(5)
    device, ids = _in_home_assistant(ha, own_node)
    assert device["name"] == LOCATION, "its name is the location, as before"
    gateway = next(d for d in ha.devices() if ["mqtt", "genius-gateway-" + mac] in d.get("identifiers", []))
    assert device["via_device_id"] == gateway["id"]
    assert sorted(uid[len(own_node):] for uid in ids) == sorted(uid[len(DETECTOR_ID):] for uid in shared_ids)
    assert {uid[len(own_node):]: entity_id for uid, entity_id in ids.items()} == \
        {uid[len(DETECTOR_ID):]: entity_id for uid, entity_id in shared_ids.items()}, \
        "the entities of the new device took over the entity IDs of the old one"
    assert _in_home_assistant(ha, DETECTOR_ID) == (None, {}), "the shared device is gone"
    for sub in real:
        assert wait(lambda sub=sub: _in_home_assistant(ha, "%s-%s" % (sub, mac))[1], 30), sub

    dev_gg.post(HA_SETTINGS, settings)
    assert wait(lambda: _in_home_assistant(ha, DETECTOR_ID)[1] == shared_ids), "the made-up detector as before"
    assert wait(lambda: _in_home_assistant(ha, own_node) == (None, {})), "the device of this gateway is gone"
    after = wait(lambda: {uid: eid for uid, eid in ha.genius_inventory()["entities"].items()
                          if any(uid.startswith(sub + "_") for sub in real)} == before)
    assert after, "the smoke detectors and alarm lines of Dev-GG have the entity IDs of before"
    assert [uid for uid in ha.genius_inventory()["entities"] if uid.startswith("genius-") and
            re.match(r"genius-(?:alarmline-)?\d+-%s_" % mac, uid)] == [], "nothing with an id of this gateway is left"


def test_the_mqtt_connection_stays_through_all_of_it(bench):
    """Every change above brings a burst of retained configs from the broker - 30 KB and more. Up to
    v1.7.0 the MQTT client gave a message 20 ms to arrive in full and ended the connection otherwise
    (src/MqttMidMessageWait.cpp); the broker then publishes the last will of the gateway."""
    assert bench["shared"], "needs the tests before"
    offline = [m.time for m in bench["status"].since(bench["since"]) if m.payload == "offline"]
    assert [time.strftime("%H:%M:%S", time.localtime(t)) for t in offline
            if not any(started <= t <= ended for started, ended in bench["restarts"])] == [], \
        "the gateway lost its MQTT connection at these times"

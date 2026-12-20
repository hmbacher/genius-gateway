"""Upgrade from an old release to the firmware under test: the configuration is migrated, the MQTT topics
are tidied up, and Home Assistant ends up with the entity IDs it builds from device and entity name -
whatever it has seen of the gateway before.

The device under test really runs the old release and is upgraded by an OTA upload (see bench/upgrade.py).
Every start version (--upgrade-from) runs the tests of this file; a few only apply to some of them and are
left out for the others (@pytest.mark.starts).
"""
import json
import re

import pytest

from bench.testdata import TEST_LINE
from bench.upgrade import DISCOVERY_PREFIX, OLD_DEVICES, OLD_GATEWAY_SETTINGS, version_tuple

pytestmark = pytest.mark.upgrade

ALARM, READOUT = 5, 1  # event types of the activity log
BATTERY_LOW, DEVICE_FAULT, RADIO_FAULT = 4, 2, 8


def devices(state):
    return {d["id"]: d for d in state["devices"]["devices"]}


# -- the upgrade itself ----------------------------------------------------------------------------------


def test_old_release_ran_with_its_own_files(upgrade):
    assert upgrade.old_state["system"]["firmware_version"] == upgrade.old_version
    assert sorted(devices(upgrade.old_state)) == [d["id"] for d in OLD_DEVICES]


def test_ota_upload_installs_the_firmware_under_test(upgrade):
    assert upgrade.new_state["system"]["firmware_version"] == upgrade.new_version
    assert upgrade.new_state["system"]["cpu_reset_reason"] == "Software reset via esp_restart"


def test_no_migration_failed(upgrade):
    states = {m["id"]: m["state"] for m in upgrade.new_state["migrations"]["migrations"]}
    assert [name for name, state in states.items() if state not in ("done", "notApplicable")] == []


# -- configuration ---------------------------------------------------------------------------------------


def test_smoke_detectors_keep_their_identity(upgrade):
    old, new = devices(upgrade.old_state), devices(upgrade.new_state)
    assert sorted(new) == sorted(old)
    for device_id, before in old.items():
        after = new[device_id]
        assert after["location"] == before["location"]
        assert after["registration"] == before["registration"]
        for key in ("model", "sn", "productionDate"):
            assert after["smokeDetector"][key] == before["smokeDetector"][key], (device_id, key)
        for key in ("model", "sn"):
            assert after["radioModule"][key] == before["radioModule"][key], (device_id, key)


def test_readout_values_survive(upgrade):
    before, after = devices(upgrade.old_state)[900201], devices(upgrade.new_state)[900201]
    assert after["readoutTime"] == before["readoutTime"]
    for key in ("lastSelftest", "deinstallationCount", "alarmCountTotal", "alarmCountLast3Months",
                "hoursInStorageMode", "driftState"):
        assert after["smokeDetector"][key] == before["smokeDetector"][key], key
    assert after["radioModule"]["lineId"] == TEST_LINE
    assert after["radioModule"]["radioInterference"] == 5


def test_detector_without_readout_gets_no_status(upgrade):
    """Nothing was ever reported for it - no status may be made up."""
    after = devices(upgrade.new_state)[900202]
    assert not after.get("status")
    assert not [e for e in after.get("events", []) if e["type"] != 0], "no entry but 'added'"


@pytest.mark.starts(since="1.4.1")
def test_rotary_position_entered_by_hand_survives(upgrade):
    radio = devices(upgrade.new_state)[900203]["radioModule"]
    assert (radio["lineCharacter"], radio["lineNumber"], radio["lineManual"]) == ("B", 2, True)
    assert radio["lineId"] == TEST_LINE


@pytest.mark.starts(before="1.4.1")
def test_line_of_an_old_module_from_a_readout_is_dropped(upgrade):
    """Up to v1.4.0 an old radio module got its alarm line from the acoustic readout, which does not carry
    it reliably. That line is not taken over - and not passed off as entered by hand."""
    assert devices(upgrade.old_state)[900203]["radioModule"].get("lineCharacter") == "B", "v1.4.0 held the line"
    radio = devices(upgrade.new_state)[900203]["radioModule"]
    assert not radio.get("lineId")
    assert not radio.get("lineCharacter") and not radio.get("lineNumber")
    assert not radio.get("lineManual")


def test_devices_file_is_not_downgraded(upgrade):
    assert upgrade.new_state["devices"]["version"] >= upgrade.old_state["devices"]["version"]


def test_alarm_lines_survive(upgrade):
    old, new = upgrade.old_state["lines"]["lines"], upgrade.new_state["lines"]["lines"]
    assert [(line["id"], line["name"], line["acquisition"], line.get("lineCodeSource", 0)) for line in new] == \
        [(line["id"], line["name"], line["acquisition"], line.get("lineCodeSource", 0)) for line in old]


def test_alarm_lines_of_the_old_release_are_taken_over_as_registered(upgrade):
    """From v1.8.0 on a line becomes one of the gateway by adoption. The lines a gateway has at the update are
    its lines already: they stay registered, with their actions and their entities, and each gets a colour."""
    new = upgrade.new_state["lines"]["lines"]
    assert new and all(line["registered"] is True for line in new)
    colours = [line["color"] for line in new]
    assert all(re.match(r"^#[0-9a-f]{6}$", c) for c in colours) and len(set(colours)) == len(colours)


def test_settings_survive(upgrade):
    """The three settings that added alarm lines from packets went with v1.8.0."""
    assert upgrade.new_state["gateway-settings"] == \
        {"alert_on_unknown_detectors": OLD_GATEWAY_SETTINGS["alert_on_unknown_detectors"]}
    for name in ("haSettings", "alarm-publishing"):
        old, new = upgrade.old_state[name], upgrade.new_state[name]
        assert {key: new[key] for key in old} == old, name


# -- configuration: from releases before v1.6.0 (devices file version 1 or 2) -----------------------------


@pytest.mark.starts(before="1.6.0")
def test_devices_file_is_converted(upgrade):
    assert upgrade.old_state["devices"]["version"] < upgrade.new_state["devices"]["version"]


@pytest.mark.starts(before="1.6.0")
def test_alarms_move_into_the_activity_log(upgrade):
    before, after = devices(upgrade.old_state)[900201], devices(upgrade.new_state)[900201]
    assert "alarms" not in after
    alarms = [e for e in after["events"] if e["type"] == ALARM]
    assert [(e["time"], e["end"], e["endingReason"]) for e in alarms] == \
        [(a["startTime"], a["endTime"], a["endingReason"]) for a in before["alarms"]]


@pytest.mark.starts(before="1.6.0")
def test_faults_of_the_readout_become_the_status(upgrade):
    """The readout said battery low: that is the status now, confirmed by the readout and dated with it."""
    after = devices(upgrade.new_state)[900201]
    status = {s["flag"]: s for s in after["status"]}
    assert status[BATTERY_LOW]["active"] is True
    assert status[DEVICE_FAULT]["active"] is False
    assert status[RADIO_FAULT]["active"] is False
    assert {s["since"] for s in after["status"]} == {after["readoutTime"]}
    readouts = [e for e in after["events"] if e["type"] == READOUT]
    assert len(readouts) == 1 and readouts[0]["time"] == after["readoutTime"]


@pytest.mark.starts(before="1.6.0")
def test_new_options_start_switched_off(upgrade):
    assert upgrade.new_state["haSettings"]["rename_entity_ids"] is False
    assert upgrade.new_state["alarm-publishing"]["faultEnabled"] is False
    assert upgrade.new_state["alarm-publishing"]["treeEnabled"] is False


# -- configuration: from v1.6.0 on (same file format) ------------------------------------------------------


@pytest.mark.starts(since="1.6.0")
def test_activity_log_and_status_are_taken_over_unchanged(upgrade):
    old, new = devices(upgrade.old_state), devices(upgrade.new_state)
    for device_id in old:
        for key in ("events", "status", "alarmCount"):
            assert new[device_id].get(key) == old[device_id].get(key), (device_id, key)


# -- MQTT ------------------------------------------------------------------------------------------------


def own_configs(upgrade, retained):
    """Discovery configs of the gateway's own entities: {topic below the prefix: config}."""
    pattern = re.compile(r"/genius-gateway-[0-9a-f-]*%s/" % upgrade.mac)
    return {topic[len(DISCOVERY_PREFIX):]: json.loads(payload) for topic, payload in retained.items()
            if topic.endswith("/config") and pattern.search(topic)}


GONE = ("line_commissioning", "line_alarm", "line_test")  # switches of the three settings v1.8.0 removed


def gone(topic):
    """Whether this is the config topic of a switch that is gone."""
    return topic.endswith(tuple("/%s/config" % switch for switch in GONE))


def test_switches_of_the_removed_settings_leave_home_assistant(upgrade):
    """The old release announced a switch for each of the three settings that are gone: nothing of them is
    left on the broker, so Home Assistant removes the entities - also where the old release announced them
    under the topics of before v1.6.0."""
    old, new = own_configs(upgrade, upgrade.old_retained), own_configs(upgrade, upgrade.new_retained)
    assert len([t for t in old if gone(t)]) == 3, "the old release announced them"
    assert [t for t in new if gone(t)] == []
    assert [t for t in new if t.endswith("/alert_unknown/config")], "the switch that stays is announced"


@pytest.mark.starts(before="1.6.1")
def test_configs_of_the_old_release_are_replaced(upgrade):
    old, new = own_configs(upgrade, upgrade.old_retained), own_configs(upgrade, upgrade.new_retained)
    assert old, "the old release announced the gateway's entities"
    for topic, config in old.items():
        # gone, or - where the topic is still in use - taken over by the entity with the new unique_id
        assert topic not in new or new[topic]["unique_id"] != config["unique_id"], topic
    states_left = [t for t in upgrade.new_retained if t in upgrade.old_retained and not t.endswith("/config")
                   and "%s-%s" % (upgrade.mac, upgrade.mac) in t]
    assert states_left == [], "retained states below the old topic tree of v1.3 - v1.5"


@pytest.mark.starts(since="1.6.1")
def test_gateway_entities_are_not_created_anew(upgrade):
    """Since v1.6.1 the gateway entities have the unique IDs they keep. An upgrade must not clear their
    configs: Home Assistant would drop the entities and create them anew - display names, icons and areas
    set there would be lost with every update."""
    old, new = own_configs(upgrade, upgrade.old_retained), own_configs(upgrade, upgrade.new_retained)
    assert old, "the old release announced the gateway's entities"
    old = {topic: config for topic, config in old.items() if not gone(topic)}  # a test of their own
    for topic, config in old.items():
        assert topic in new and new[topic]["unique_id"] == config["unique_id"], topic
    cleared = [m["topic"] for m in upgrade.traffic
               if m["payload"] == "" and m["topic"][len(DISCOVERY_PREFIX):] in old]
    assert cleared == [], "no config of a gateway entity is cleared during the upgrade"


def test_gateway_entities_get_unique_ids_of_their_own(upgrade):
    new = own_configs(upgrade, upgrade.new_retained)
    assert len(new) >= len([t for t in own_configs(upgrade, upgrade.old_retained) if not gone(t)])
    for topic, config in new.items():
        assert config["unique_id"].startswith("genius-gateway-%s_main_" % upgrade.mac), topic
        assert config["device"]["identifiers"] == ["genius-gateway-%s" % upgrade.mac], topic


@pytest.mark.starts(before="1.6.1")
def test_every_entity_is_cleared_before_it_is_announced_again(upgrade):
    """Home Assistant ignores a new unique_id on a topic whose old entity still exists: the gateway clears
    the topic first and gives Home Assistant time to drop the entity."""
    pattern = re.compile(r"/genius-gateway-%s/[a-z_]+/config$" % upgrade.mac)
    cleared, announced = {}, {}
    for message in upgrade.traffic:
        if not pattern.search(message["topic"]):
            continue
        if message["payload"] == "":
            cleared.setdefault(message["topic"], message["t"])
        else:
            announced.setdefault(message["topic"], message["t"])
    assert announced, "the gateway's entities were announced"
    for topic, at in announced.items():
        assert topic in cleared, "%s was not cleared first" % topic
        assert at - cleared[topic] >= 2.5, "%s: only %.1f s between clearing and announcing" % (topic, at - cleared[topic])


# From v1.8.0 on smoke detectors and alarm lines are announced as genius-<id>-<mac>: the same detector on two
# gateways is two devices in Home Assistant. Up to v1.7.0 it was genius-<id>, whoever announced it.
SUB_DEVICES = ["genius-%d" % d["id"] for d in OLD_DEVICES] + ["genius-alarmline-%d" % TEST_LINE]
OLD_SUB_CONFIG = re.compile(r"/genius-(?:alarmline-)?\d+/[^/]+/config$")


def new_sub_config(upgrade):
    return re.compile(r"/genius-(?:alarmline-)?\d+-%s/[^/]+/config$" % upgrade.mac)


def test_smoke_detectors_and_alarm_lines_are_announced_under_ids_of_this_gateway(upgrade):
    for sub in SUB_DEVICES:
        node = "%s-%s" % (sub, upgrade.mac)
        configs = {t: json.loads(p) for t, p in upgrade.new_retained.items()
                   if p and "/%s/" % node in t and t.endswith("/config")}
        assert configs, node
        for topic, config in configs.items():
            assert config["unique_id"].startswith(node + "_"), topic
            assert config["device"]["identifiers"] == [node], topic
            assert config["~"].endswith("/genius-gateway-%s/%s" % (upgrade.mac, sub)), "%s: the states are below the gateway" % topic
    assert "own_devices" not in upgrade.new_state["haSettings"], "there is nothing to choose"


def test_what_the_old_release_announced_of_them_is_gone(upgrade):
    old = [t for t, p in upgrade.old_retained.items() if p and OLD_SUB_CONFIG.search(t)]
    assert old, "the old release announced the smoke detectors"
    assert [t for t, p in upgrade.new_retained.items() if p and OLD_SUB_CONFIG.search(t)] == []
    assert [m["topic"] for m in upgrade.traffic if m["payload"] and OLD_SUB_CONFIG.search(m["topic"])] == [], \
        "and nothing is announced under such an id any more"


def test_the_old_ones_are_cleared_before_the_new_ones_are_announced(upgrade):
    """Home Assistant drops the devices and entities of the old ids and creates those of the new ones. The new
    entities get the entity IDs of the old only if those are gone by then: the gateway clears first and gives
    Home Assistant time."""
    new = new_sub_config(upgrade)
    cleared = [m["t"] for m in upgrade.traffic if m["payload"] == "" and OLD_SUB_CONFIG.search(m["topic"])]
    announced = [m["t"] for m in upgrade.traffic if m["payload"] and new.search(m["topic"])]
    assert cleared and announced
    assert min(announced) - max(cleared) >= 2.5, \
        "only %.1f s between clearing and announcing" % (min(announced) - max(cleared))


def test_the_gateway_stays_connected_while_it_changes_the_ids(upgrade):
    """The gateway asks the broker for what it announced under the old ids: the configs come back in one
    burst. Up to v1.7.0 the MQTT client ended the connection when a message did not arrive in full within
    20 ms (src/MqttMidMessageWait.cpp) - the broker then publishes the last will, and the status goes offline."""
    said = [m["payload"] for m in upgrade.status]
    evidence = "%s - seconds after the start of the upload; log of the gateway: %s" % (
        ["%s at %.1f" % (m["payload"], m["t"]) for m in upgrade.status], upgrade.gateway_log)
    assert "online" in said, "the upgraded gateway reported online: %s" % evidence
    assert "offline" not in said[said.index("online"):], "connected once, and it stayed: %s" % evidence


# -- Home Assistant: the entity IDs are those of device and entity name, whatever it has seen before ----------


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def expected_entity_ids(history, upgrade):
    """What Home Assistant builds from device and entity name for the gateway's entities after the upgrade:
    {end of the unique_id: entity_id}, e.g. {"status": "sensor.genius_gateway_decaf1234567_status"}."""
    expected = {}
    for topic, config in own_configs(upgrade, upgrade.new_retained).items():
        component = topic.split("/")[0]
        device = config["device"]["name"].replace(upgrade.mac, history.mac)
        expected[config["unique_id"].split("_main_", 1)[1]] = "%s.%s" % (component, slug(device + " " + config["name"]))
    return expected


def assert_entity_ids_after_the_upgrade(history, upgrade):
    history.replay(upgrade.traffic)
    after = history.by_object("_main_")
    assert after == expected_entity_ids(history, upgrade)


@pytest.mark.ha
def test_entity_ids__gateway_only_known_from_the_old_release(history, upgrade):
    """Set up with the old release: the entity IDs stay as they are."""
    history.announce_recorded(upgrade.old_retained)
    before = history.by_object("")
    assert before, "Home Assistant registered the entities of the old release"
    assert_entity_ids_after_the_upgrade(history, upgrade)
    after = history.by_object("_main_")
    assert set(GONE) <= set(before) and not set(GONE) & set(after), "the three switches that are gone left"
    stay = {obj: entity_id for obj, entity_id in before.items() if obj not in GONE}
    assert {obj: after.get(obj) for obj in stay} == stay


@pytest.mark.ha
def test_entity_ids__smoke_detectors_and_alarm_lines_are_built_anew_and_none_is_numbered(history, upgrade):
    """Home Assistant creates their devices and entities anew and builds the entity IDs from the names it is
    given now. The entities of the old release are gone by then - that is what the pause before the new
    configs is for - so no new entity finds its ID taken and gets a number (_2).

    Whether an ID is the one of before is Home Assistant's matter and not tried: it depends on the names the
    old entity was registered under, and here Home Assistant even brings back IDs it remembers from earlier
    runs for the old unique IDs of the made-up smoke detectors (docs: Several gateways on one Home Assistant)."""
    history.announce_recorded(upgrade.old_retained, sub_devices=True)
    before = history.sub_entities()
    assert before and not any(own for _, own in before.values()), "Home Assistant registered those of the old release"
    history.replay(upgrade.traffic, sub_devices=True)
    after = history.sub_entities()
    assert after and all(own for _, own in after.values()), "all of them are devices of this gateway now"
    assert set(before) <= set(after), "every entity of the old release is there again"
    assert {key: entity_id for key, (entity_id, _) in after.items() if re.search(r"_[2-9]$", entity_id)} == {}, \
        "no entity ID had to be numbered"


@pytest.mark.ha
def test_entity_ids__gateway_known_since_v1_2_and_its_old_entities_deleted(history, upgrade):
    history.announce_v1_2()
    history.forget_v1_2()
    history.announce_recorded(upgrade.old_retained)
    assert_entity_ids_after_the_upgrade(history, upgrade)


@pytest.mark.ha
@pytest.mark.starts(before="1.6.1")
def test_entity_ids__gateway_known_since_v1_2_and_its_old_configs_still_there(history, upgrade):
    history.announce_v1_2()
    history.announce_recorded(upgrade.old_retained)
    assert_entity_ids_after_the_upgrade(history, upgrade)

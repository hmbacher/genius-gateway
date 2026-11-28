"""Upgrade from an old release to the firmware under test: the configuration is migrated, the MQTT topics
are tidied up, and Home Assistant keeps the entity IDs - whatever it has seen of the gateway before.

The device under test really runs the old release and is upgraded by an OTA upload (see bench/upgrade.py).
"""
import json
import re

import pytest

from bench.testdata import TEST_LINE
from bench.upgrade import DISCOVERY_PREFIX, OLD_DEVICES, OLD_GATEWAY_SETTINGS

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


def test_alarms_move_into_the_activity_log(upgrade):
    before, after = devices(upgrade.old_state)[900201], devices(upgrade.new_state)[900201]
    assert "alarms" not in after
    alarms = [e for e in after["events"] if e["type"] == ALARM]
    assert [(e["time"], e["end"], e["endingReason"]) for e in alarms] == \
        [(a["startTime"], a["endTime"], a["endingReason"]) for a in before["alarms"]]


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


def test_detector_without_readout_gets_no_status(upgrade):
    """Nothing was ever reported for it - no status may be made up."""
    after = devices(upgrade.new_state)[900202]
    assert not after.get("status")
    assert not after.get("events")


def test_rotary_position_entered_by_hand_survives(upgrade):
    radio = devices(upgrade.new_state)[900203]["radioModule"]
    assert (radio["lineCharacter"], radio["lineNumber"], radio["lineManual"]) == ("B", 2, True)
    assert radio["lineId"] == TEST_LINE


def test_devices_file_is_converted(upgrade):
    assert upgrade.old_state["devices"]["version"] < upgrade.new_state["devices"]["version"]


def test_alarm_lines_survive(upgrade):
    old, new = upgrade.old_state["lines"]["lines"], upgrade.new_state["lines"]["lines"]
    assert [(line["id"], line["name"], line["acquisition"]) for line in new] == \
        [(line["id"], line["name"], line["acquisition"]) for line in old]
    assert all(line.get("lineCodeSource", 0) == 0 for line in new), "the line setting starts on automatic"


def test_settings_survive(upgrade):
    assert upgrade.new_state["gateway-settings"] == OLD_GATEWAY_SETTINGS
    for name in ("haSettings", "alarm-publishing"):
        old, new = upgrade.old_state[name], upgrade.new_state[name]
        assert {key: new[key] for key in old} == old, name


def test_new_options_start_switched_off(upgrade):
    assert upgrade.new_state["haSettings"]["rename_entity_ids"] is False
    assert upgrade.new_state["alarm-publishing"]["faultEnabled"] is False
    assert upgrade.new_state["alarm-publishing"]["treeEnabled"] is False


# -- MQTT ------------------------------------------------------------------------------------------------


def own_configs(upgrade, retained):
    """Discovery configs of the gateway's own entities: {topic below the prefix: config}."""
    pattern = re.compile(r"/genius-gateway-[0-9a-f-]*%s/" % upgrade.mac)
    return {topic[len(DISCOVERY_PREFIX):]: json.loads(payload) for topic, payload in retained.items()
            if topic.endswith("/config") and pattern.search(topic)}


def test_topics_of_the_old_release_are_cleared(upgrade):
    old, new = own_configs(upgrade, upgrade.old_retained), own_configs(upgrade, upgrade.new_retained)
    assert old, "the old release announced the gateway's entities"
    for topic, config in old.items():
        # gone, or - where the topic is still in use - taken over by the entity with the new unique_id
        assert topic not in new or new[topic]["unique_id"] != config["unique_id"], topic
    states_left = [t for t in upgrade.new_retained if t in upgrade.old_retained and not t.endswith("/config")
                   and "%s-%s" % (upgrade.mac, upgrade.mac) in t]
    assert states_left == [], "retained states below the old topic tree"


def test_gateway_entities_get_unique_ids_of_their_own(upgrade):
    new = own_configs(upgrade, upgrade.new_retained)
    assert len(new) >= len(own_configs(upgrade, upgrade.old_retained))
    for topic, config in new.items():
        assert config["unique_id"].startswith("genius-gateway-%s_main_" % upgrade.mac), topic
        assert config["device"]["identifiers"] == ["genius-gateway-%s" % upgrade.mac], topic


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


def test_smoke_detectors_and_alarm_lines_are_announced_again(upgrade):
    for kind in ("genius-900201", "genius-900202", "genius-900203", "genius-alarmline-%d" % TEST_LINE):
        assert [t for t in upgrade.new_retained if "/%s/" % kind in t and t.endswith("/config")], kind


# -- Home Assistant: the entity IDs survive, whatever it has seen of the gateway before ---------------------


def assert_entity_ids_kept(history, upgrade, before):
    assert before, "Home Assistant registered the entities of the old release"
    history.replay(upgrade.traffic)
    after = history.by_object("_main_")
    assert {obj: after.get(obj) for obj in before} == before
    assert not [entity_id for entity_id in history.entity_ids().values() if re.search(r"_\d+$", entity_id)], \
        "no entity ID with a counter"


@pytest.mark.ha
def test_entity_ids_survive__gateway_only_known_from_the_old_release(history, upgrade):
    history.announce_recorded(upgrade.old_retained)
    assert_entity_ids_kept(history, upgrade, history.by_object("%s-%s_" % (history.mac, history.mac)))


@pytest.mark.ha
def test_entity_ids_survive__gateway_known_since_v1_2_and_its_old_entities_deleted(history, upgrade):
    history.announce_v1_2()
    history.forget_v1_2()
    history.announce_recorded(upgrade.old_retained)
    assert_entity_ids_kept(history, upgrade, history.by_object("%s-%s_" % (history.mac, history.mac)))


@pytest.mark.ha
def test_entity_ids_survive__gateway_known_since_v1_2_and_its_old_configs_still_there(history, upgrade):
    history.announce_v1_2()
    history.announce_recorded(upgrade.old_retained)
    assert_entity_ids_kept(history, upgrade, history.by_object("%s-%s_" % (history.mac, history.mac)))

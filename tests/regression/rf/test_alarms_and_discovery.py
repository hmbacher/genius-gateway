"""Alarms and faults over the air as other systems see them - the simple alarm and fault topics, the event
stream, Home Assistant - ending alarms with a blocking time, and what the gateway registers by itself:
detectors it does not know and alarm lines it has not heard of.

Simple alarm and fault publishing run below gg-test/ during these tests; the settings are put back.
"""
import json
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.events import EventStream
from conftest import ha_entity, status_of, wait_for

DEVICE = 900251             # registered, FM Pro X, on the made-up line
OTHER = 900256              # registered as well: not alarming when the alarms are ended
UNKNOWN_ON, UNKNOWN_OFF, UNKNOWN_STATUS = 900252, 900253, 900254  # never registered by the test
ON_NEW_LINE = 900255        # registered, on an alarm line the gateway does not list
NEW_LINE, NEW_LINE_OFF = testdata.TEST_LINE + 0x1E, testdata.TEST_LINE + 0x1D
ALARM_TOPIC, FAULT_TOPIC = "gg-test/alarm", "gg-test/fault"
PUBLISHING, GATEWAY_SETTINGS = "/rest/alarm-publishing", "/rest/gateway-settings"
EVENTS = ("alarm", "device-status", "rem-alarm-block-time", "new-alarm-line")
REGISTRATION_FROM_PACKET, ACQUISITION_PACKET = 1, 1
ALARM_ENTRY, ENDED_BY_DETECTOR, ENDED_BY_HAND = 5, 0, 1  # activity log


@pytest.fixture(scope="module")
def bench(dev_gg, broker, made_up, ha_or_none):
    """Two detectors, the made-up line, publishing below gg-test/, a watch on the topics and the event stream."""
    found_publishing, found_settings = dev_gg.get(PUBLISHING), dev_gg.get(GATEWAY_SETTINGS)
    made_up(testdata.detector(DEVICE, "Regression Alarms"))
    made_up(testdata.detector(OTHER, "Regression Alarms Other"))
    made_up(testdata.detector(ON_NEW_LINE, "Regression New Line", line_id=NEW_LINE))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression alarms")])
    with broker.watch("gg-test/#") as watch, EventStream(dev_gg, *EVENTS) as events:
        time.sleep(1)
        dev_gg.post(PUBLISHING, dict(found_publishing, alarmEnabled=True, alarmTopic=ALARM_TOPIC,
                                     faultEnabled=True, faultTopic=FAULT_TOPIC))
        yield {"watch": watch, "events": events}
    dev_gg.post(PUBLISHING, found_publishing)
    dev_gg.post(GATEWAY_SETTINGS, found_settings)
    dev_gg.post("/rest/end-alarmblocking", {})
    # a detector registered from a packet is named "Unknown location": Home Assistant made an area of that
    remove_test_data(dev_gg, ha_or_none, ["Unknown location"])
    time.sleep(3)
    left = broker.retained("gg-test/#")
    if left:
        broker.plant({topic: "" for topic in left})


def payload(watch, topic, condition, since, timeout=15):
    """The first JSON payload on `topic` after `since` that meets `condition`, or None."""
    end = time.time() + timeout
    while True:
        for message in watch.since(since, topic):
            if message.topic == topic and message.payload:
                data = json.loads(message.payload)
                if condition(data):
                    return data
        if time.time() >= end:
            return None
        time.sleep(0.1)


def alarming_now(dev_gg):
    return sum(1 for d in dev_gg.devices() if d.get("isAlarming"))


def faults_now(dev_gg):
    """(faulty, battery low) as the gateway counts them from the status of its detectors."""
    faulty = battery = 0
    for d in dev_gg.devices():
        active = {s["flag"] for s in d.get("status", []) if s.get("active")}
        if active & {sim.DEVICE_FAULT, sim.BATTERY_LOW, sim.RADIO_FAULT, sim.DISMOUNTED, sim.REPORTED_MISSING}:
            faulty += 1
        if sim.BATTERY_LOW in active:
            battery += 1
    return faulty, battery


def by_serial(dev_gg, serial):
    return next((d for d in dev_gg.devices() if (d.get("smokeDetector") or {}).get("sn") == serial), None)


# -- the fault topic -----------------------------------------------------------------------------------------


def test_fault_topic_is_published_when_switched_on(bench, dev_gg):
    faulty, battery = faults_now(dev_gg)
    data = payload(bench["watch"], FAULT_TOPIC, lambda d: True, since=0)
    assert data is not None, "published when the settings change"
    assert (data["numFaulty"], data["numBatteryLow"]) == (faulty, battery)


def test_battery_low_reaches_fault_topic_and_events(bench, dev_gg, simulator):
    faulty, battery = faults_now(dev_gg)
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW), "Battery low (alarm tests)")
    data = payload(bench["watch"], FAULT_TOPIC, lambda d: d["numBatteryLow"] == battery + 1, since=sent)
    assert data, "the fault topic counts the detector"
    assert data["numFaulty"] == faulty + 1
    entry = next(x for x in data["devices"] if x["sn"] == sim.detector_of(DEVICE))
    assert entry == {"sn": sim.detector_of(DEVICE), "location": "Regression Alarms", "status": ["battery_low"]}
    event = bench["events"].wait("device-status", lambda d: d["numBatteryLow"] == battery + 1, since=sent)
    assert event and event.data["numFaulty"] == faulty + 1


def test_dismounted_and_muted(bench, dev_gg, simulator, ha_or_none):
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.DISMOUNTED | sim.MUTED), "Dismounted and muted")
    data = payload(bench["watch"], FAULT_TOPIC, lambda d: any(
        x["sn"] == sim.detector_of(DEVICE) and "dismounted" in x["status"] for x in d["devices"]), since=sent)
    entry = next(x for x in data["devices"] if x["sn"] == sim.detector_of(DEVICE))
    assert sorted(entry["status"]) == ["battery_low", "dismounted"]
    assert entry.get("info") == ["fault_muted"], "a muted fault is information, not a fault"
    assert status_of(dev_gg, DEVICE)[sim.DISMOUNTED]["active"] is True
    if ha_or_none is not None:
        assert ha_or_none.wait_state(ha_entity(ha_or_none, DEVICE, "dismounted"), "on", timeout=20) == "on"


def test_faults_cleared(bench, dev_gg, simulator):
    faulty, battery = faults_now(dev_gg)
    sent = simulator.send(sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW | sim.DISMOUNTED | sim.MUTED),
                          "Faults cleared (alarm tests)")
    data = payload(bench["watch"], FAULT_TOPIC, lambda d: d["numFaulty"] == faulty - 1, since=sent)
    assert data and data["numBatteryLow"] == battery - 1
    assert not [x for x in data["devices"] if x["sn"] == sim.detector_of(DEVICE)]
    assert sim.MUTED not in {f for f, s in status_of(dev_gg, DEVICE).items() if s.get("active")}, \
        "a mute ends with the faults it refers to"


# -- alarms --------------------------------------------------------------------------------------------------


def last_alarm_entry(dev_gg, device_id):
    entries = [e for e in dev_gg.device(device_id).get("events", []) if e["type"] == ALARM_ENTRY]
    return entries[-1] if entries else None


def test_alarm_reaches_alarm_topic_and_events(bench, dev_gg, simulator):
    before = alarming_now(dev_gg)
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start (alarm tests)")
    data = payload(bench["watch"], ALARM_TOPIC, lambda d: d["isAlarming"], since=sent)
    assert data == {"isAlarming": True, "numAlarmingDevices": before + 1}
    # the firmware sends {"isAlarming": ...} only - see the findings of the coverage matrix
    assert bench["events"].wait("alarm", lambda d: d["isAlarming"], since=sent), "event 'alarm' with isAlarming true"


def test_alarm_ended_by_the_detector(bench, dev_gg, simulator):
    time.sleep(3)
    sent = simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop (alarm tests)")
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: not d["isAlarming"], since=sent) ==         {"isAlarming": False, "numAlarmingDevices": alarming_now(dev_gg)}
    assert bench["events"].wait("alarm", lambda d: not d["isAlarming"], since=sent)
    entry = last_alarm_entry(dev_gg, DEVICE)
    assert entry["end"] and entry["endingReason"] == ENDED_BY_DETECTOR


def test_end_all_alarms_with_a_blocking_time(bench, dev_gg, simulator):
    time.sleep(3)
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start before ending all")
    assert wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=10)
    ended = time.time()
    dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": 30})
    assert not dev_gg.device(DEVICE)["isAlarming"]
    assert last_alarm_entry(dev_gg, DEVICE)["endingReason"] == ENDED_BY_HAND
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: not d["isAlarming"], since=ended)
    assert bench["events"].wait("alarm", lambda d: not d["isAlarming"], since=ended)
    time.sleep(3)
    blocking = [e.data for e in bench["events"].since(ended, "rem-alarm-block-time") if e.data["isBlocked"]]
    counts = [d["remainingBlockingTimeS"] for d in blocking]
    assert counts and counts[0] <= 30 and counts == sorted(counts, reverse=True), "the blocking time counts down"
    assert all(d["detectors"] == 1 for d in blocking), "the detector that was alarming is blocked"


def test_alarm_during_the_blocking_time_is_blocked(bench, dev_gg, simulator):
    """Only the detector whose alarm was ended is blocked (since v1.6.2; up to v1.6.1 nothing was)."""
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start while blocked")
    alarmed = wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=8)
    assert not alarmed, "no alarm of the blocked detector"
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: d["isAlarming"], since=sent, timeout=1) is None


def test_other_detector_alarms_during_the_blocking_time(bench, dev_gg, simulator):
    sent = simulator.send(sim.status_change(OTHER, set_mask=sim.ALARM), "Alarm start of another detector, blocked")
    assert wait_for(lambda: dev_gg.device(OTHER)["isAlarming"], timeout=8), "its alarm is processed"
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: d["isAlarming"], since=sent)
    simulator.send(sim.status_change(OTHER, cleared_mask=sim.ALARM), "Alarm stop of the other detector", settle=4)
    assert not dev_gg.device(OTHER)["isAlarming"]


@pytest.fixture(scope="module")
def blocking_ended(bench, dev_gg):
    ended = time.time()
    dev_gg.post("/rest/end-alarmblocking", {})
    time.sleep(3)
    return ended


def test_blocked_alarm_that_lasts_is_raised_when_the_blocking_is_ended(bench, dev_gg, blocking_ended):
    """The detector announces its alarm start once: an alarm that still lasts must not get lost."""
    assert wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=5), "raised at the end of the blocking"
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: d["isAlarming"], since=blocking_ended)
    assert bench["events"].wait("alarm", lambda d: d["isAlarming"], since=blocking_ended)


def test_ending_the_blocking_time_stops_the_countdown(bench, dev_gg, simulator, blocking_ended):
    later = [e for e in bench["events"].since(blocking_ended + 1.5, "rem-alarm-block-time") if e.data["isBlocked"]]
    assert later == []
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop after blocking", settle=4)
    assert not dev_gg.device(DEVICE)["isAlarming"]


def test_end_of_the_blocking_time_is_announced(bench, blocking_ended):
    """Other open pages stop their countdown (up to v1.6.1 they kept showing it)."""
    assert bench["events"].wait("rem-alarm-block-time", lambda d: not d["isBlocked"], since=blocking_ended, timeout=1)


def _alarm_and_end_it(dev_gg, simulator, blocking_time):
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start before ending all")
    assert wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=10)
    dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": blocking_time})
    assert not dev_gg.device(DEVICE)["isAlarming"]


def test_blocked_alarm_that_ended_meanwhile_is_not_raised(bench, dev_gg, simulator):
    _alarm_and_end_it(dev_gg, simulator, 30)
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start while blocked", settle=2)
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop while blocked", settle=2)
    ended = time.time()
    dev_gg.post("/rest/end-alarmblocking", {})
    time.sleep(3)
    assert not dev_gg.device(DEVICE)["isAlarming"]
    assert payload(bench["watch"], ALARM_TOPIC, lambda d: d["isAlarming"], since=ended, timeout=1) is None


def test_blocked_alarm_that_lasts_is_raised_when_the_time_is_up(bench, dev_gg, simulator):
    t = time.time()
    _alarm_and_end_it(dev_gg, simulator, 10)
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start while blocked", settle=1)
    assert not dev_gg.device(DEVICE)["isAlarming"], "blocked"
    assert wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=20), "raised when the 10 s are up"
    assert bench["events"].wait("rem-alarm-block-time", lambda d: not d["isBlocked"], since=t, timeout=1)
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop after blocking", settle=4)
    assert not dev_gg.device(DEVICE)["isAlarming"]


def test_alarms_ended_without_alarming_detectors_block_nothing(bench, dev_gg):
    assert not any(d["isAlarming"] for d in dev_gg.devices() if d["id"] in (DEVICE, OTHER))
    t = time.time()
    dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": 60})
    time.sleep(2.5)
    assert not [e for e in bench["events"].since(t, "rem-alarm-block-time") if e.data["isBlocked"]], \
        "no countdown when no detector was alarming"


def test_blocking_time_has_a_maximum(dev_gg, bench):
    assert dev_gg.request("POST", "/rest/end-alarms", json={"alarmBlockingTime": 3601}).status_code == 400
    assert dev_gg.request("POST", "/rest/end-alarms", json={}).status_code == 400


# -- detectors the gateway does not know ------------------------------------------------------------------------


def set_gateway(dev_gg, **changes):
    dev_gg.post(GATEWAY_SETTINGS, dict(dev_gg.get(GATEWAY_SETTINGS), **changes))


def test_unknown_detector_is_ignored_when_switched_off(bench, dev_gg, simulator):
    set_gateway(dev_gg, alert_on_unknown_detectors=False)
    before = alarming_now(dev_gg)
    sent = simulator.send(sim.status_change(UNKNOWN_OFF, set_mask=sim.ALARM), "Alarm of an unknown detector (off)")
    time.sleep(6)
    assert by_serial(dev_gg, sim.detector_of(UNKNOWN_OFF)) is None
    assert alarming_now(dev_gg) == before
    assert not [e for e in bench["events"].since(sent, "alarm") if e.data["isAlarming"]], "no alarm"
    time.sleep(2)
    simulator.send(sim.status_change(UNKNOWN_OFF, cleared_mask=sim.ALARM), "Alarm stop (off)", settle=4)
    set_gateway(dev_gg, alert_on_unknown_detectors=True)


def test_status_change_of_an_unknown_detector_registers_nothing(bench, dev_gg, simulator):
    simulator.send(sim.status_change(UNKNOWN_STATUS, set_mask=sim.BATTERY_LOW), "Battery low, unknown detector",
                   settle=6)
    assert by_serial(dev_gg, sim.detector_of(UNKNOWN_STATUS)) is None
    simulator.send(sim.status_change(UNKNOWN_STATUS, cleared_mask=sim.BATTERY_LOW), "Battery OK, unknown", settle=4)


# -- alarm lines the gateway has not heard of -------------------------------------------------------------------


def test_alarm_on_an_unknown_line_adds_the_line(bench, dev_gg, simulator):
    set_gateway(dev_gg, add_alarm_line_from_alarm_packet=True)
    sent = simulator.send(sim.status_change(ON_NEW_LINE, set_mask=sim.ALARM, line=NEW_LINE, code=testdata.line_code("C", 6)),
                          "Alarm on a line the gateway does not list")
    line = wait_for(lambda: next((x for x in dev_gg.lines() if x["id"] == NEW_LINE), None), timeout=10)
    assert line, "the alarm line is added"
    assert line["name"] == "%d (automatically added)" % NEW_LINE
    assert line["acquisition"] == ACQUISITION_PACKET
    assert (line["lineCodeSource"], line["lineCode"]) == (testdata.LINE_FROM_PACKET, testdata.line_code("C", 6))
    assert bench["events"].wait("new-alarm-line", lambda d: d.get("newAlarmLineId") == NEW_LINE, since=sent),         "event new-alarm-line (the firmware sends the ID only)"
    time.sleep(3)
    simulator.send(sim.status_change(ON_NEW_LINE, cleared_mask=sim.ALARM, line=NEW_LINE, code=testdata.line_code("C", 6)),
                   "Alarm stop on the new line", settle=4)


def test_alarm_on_an_unknown_line_adds_nothing_when_switched_off(bench, dev_gg, simulator):
    set_gateway(dev_gg, add_alarm_line_from_alarm_packet=False)
    dev_gg.put_device(testdata.detector(ON_NEW_LINE, "Regression New Line", line_id=NEW_LINE_OFF))
    time.sleep(1)
    simulator.send(sim.status_change(ON_NEW_LINE, set_mask=sim.ALARM, line=NEW_LINE_OFF), "Alarm, line not added (off)",
                   settle=6)
    assert NEW_LINE_OFF not in [x["id"] for x in dev_gg.lines()]
    simulator.send(sim.status_change(ON_NEW_LINE, cleared_mask=sim.ALARM, line=NEW_LINE_OFF), "Alarm stop (off)", settle=4)
    set_gateway(dev_gg, add_alarm_line_from_alarm_packet=True)


# -- last: what crashes the gateway -------------------------------------------------------------------------


def _quiet(call):
    """call(), or None while the gateway does not answer."""
    try:
        return call()
    except Exception:  # noqa: BLE001 - restarting
        return None


def test_unknown_detector_is_registered_by_its_alarm(bench, dev_gg, simulator, broker, ha_or_none):
    """Last in this file: up to v1.6.1 the gateway crashed here (the receive task published the Home Assistant
    configs of the new detector and overflowed its stack) and restarted. The detector takes its alarm line
    from the packet - also in Home Assistant."""
    set_gateway(dev_gg, alert_on_unknown_detectors=True)
    uptime = dev_gg.system_status()["uptime"]
    simulator.send(sim.status_change(UNKNOWN_ON, set_mask=sim.ALARM), "Alarm of an unknown detector")
    device = wait_for(lambda: _quiet(lambda: by_serial(dev_gg, sim.detector_of(UNKNOWN_ON))), timeout=30)
    assert device, "registered from the alarm packet"
    assert device["registration"] == REGISTRATION_FROM_PACKET
    assert device["location"] == "Unknown location"
    assert device["radioModule"]["sn"] == sim.module_of(UNKNOWN_ON)
    try:
        assert dev_gg.system_status()["uptime"] >= uptime, "no restart"
        assert wait_for(lambda: by_serial(dev_gg, sim.detector_of(UNKNOWN_ON))["isAlarming"], timeout=8), \
            "its alarm is processed at once"
        configs = wait_for(lambda: {t: p for t, p in broker.retained("homeassistant/+/genius-%d/#" % device["id"],
                                                                      2).items() if t.endswith("/smoke/config")},
                           timeout=20)
        assert configs, "its Home Assistant device is announced"
        smoke = json.loads(next(iter(configs.values())))
        topic = smoke["state_topic"].replace("~", smoke.get("~", ""), 1)
        assert broker.retained(topic).get(topic) == "ON", "with its alarm"
        assert by_serial(dev_gg, sim.detector_of(UNKNOWN_ON))["radioModule"]["lineId"] == testdata.TEST_LINE, \
            "its alarm line, taken from the packet"
        if ha_or_none is not None:
            entity = wait_for(lambda: ha_entity(ha_or_none, device["id"], "alarm_line_id"), timeout=20)
            assert entity, "Home Assistant has its alarm line ID entity"
            assert ha_or_none.wait_state(entity, str(testdata.TEST_LINE), timeout=20) == str(testdata.TEST_LINE)
    finally:
        dev_gg.wait_until_answering(timeout=120)
        time.sleep(3)
        simulator.send(sim.status_change(UNKNOWN_ON, cleared_mask=sim.ALARM), "Alarm stop, unknown detector", settle=4)
        registered = by_serial(dev_gg, sim.detector_of(UNKNOWN_ON))
        if registered:
            dev_gg.delete_device(registered["id"])

"""Alarm and faults over the air: a made-up smoke detector announces them with status change frames.

The tests build on each other: battery low is set and cleared, then an alarm starts and ends.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from conftest import device_events, ha_entity, status_of, wait_for

DEVICE = 900201
STATUS_PACKET, ALARM_EVENT = 2, 5


@pytest.fixture(scope="module")
def detector(made_up):
    return made_up(testdata.detector(DEVICE, "Regression Radio"))


def test_battery_low_over_the_air(dev_gg, simulator, detector):
    events_before = len(device_events(dev_gg, DEVICE))
    simulator.send(sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW), "Battery low (made-up 900201)")

    state = wait_for(lambda: status_of(dev_gg, DEVICE).get(sim.BATTERY_LOW, {}).get("active"))
    assert state is True, "battery low is active"
    flag = status_of(dev_gg, DEVICE)[sim.BATTERY_LOW]
    assert flag["source"] == STATUS_PACKET
    new = device_events(dev_gg, DEVICE)[events_before:]
    assert [(e["type"], e.get("set")) for e in new] == [(STATUS_PACKET, sim.BATTERY_LOW)], "one log entry"


def test_other_flags_stay_unknown(dev_gg, detector):
    """Only what was announced has a state - no OK that nobody confirmed."""
    assert set(status_of(dev_gg, DEVICE)) == {sim.BATTERY_LOW}


@pytest.mark.ha
def test_battery_low_reaches_home_assistant(ha, detector):
    entity = wait_for(lambda: ha_entity(ha, DEVICE, "battery_low"), timeout=20)
    assert entity, "Home Assistant has the battery entity"
    assert ha.wait_state(entity, "on", timeout=20) == "on"


def test_the_same_frame_twice_counts_once(dev_gg, simulator, detector):
    frame = sim.status_change(DEVICE, set_mask=sim.DEVICE_FAULT)
    events_before = len(device_events(dev_gg, DEVICE))
    simulator.send(frame, "Device fault (made-up 900201)")
    wait_for(lambda: status_of(dev_gg, DEVICE).get(sim.DEVICE_FAULT, {}).get("active"))
    simulator.send(frame, "Device fault again, same frame", settle=6)
    assert len(device_events(dev_gg, DEVICE)) == events_before + 1


def test_cleared_over_the_air(dev_gg, simulator, detector):
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW | sim.DEVICE_FAULT),
                   "Battery and device OK (made-up 900201)")
    status = wait_for(lambda: (lambda s: s if s.get(sim.BATTERY_LOW, {}).get("active") is False else None)(
        status_of(dev_gg, DEVICE)))
    assert status, "battery low cleared"
    assert status[sim.BATTERY_LOW]["active"] is False and status[sim.DEVICE_FAULT]["active"] is False


@pytest.mark.ha
def test_cleared_reaches_home_assistant(ha, detector):
    assert ha.wait_state(ha_entity(ha, DEVICE, "battery_low"), "off", timeout=20) == "off"


def test_alarm_starts(dev_gg, simulator, detector):
    sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start (made-up 900201)")
    assert wait_for(lambda: dev_gg.device(DEVICE)["isAlarming"], timeout=10), "the detector is alarming"
    assert time.time() - sent < 10
    alarm = [e for e in device_events(dev_gg, DEVICE) if e["type"] == ALARM_EVENT]
    assert alarm and alarm[-1].get("end") is None, "an open alarm entry in the activity log"
    assert sim.ALARM not in status_of(dev_gg, DEVICE), "the alarm is no stored status"


@pytest.mark.ha
def test_alarm_reaches_home_assistant(ha, detector):
    assert ha.wait_state(ha_entity(ha, DEVICE, "smoke"), "on", timeout=15) == "on"


def test_alarm_ends(dev_gg, simulator, detector):
    time.sleep(3)
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop (made-up 900201)")
    assert wait_for(lambda: not dev_gg.device(DEVICE)["isAlarming"], timeout=10), "the alarm ended"
    alarm = [e for e in device_events(dev_gg, DEVICE) if e["type"] == ALARM_EVENT][-1]
    assert alarm.get("end"), "the alarm entry has its end"


@pytest.mark.ha
def test_alarm_end_reaches_home_assistant(ha, detector):
    assert ha.wait_state(ha_entity(ha, DEVICE, "smoke"), "off", timeout=15) == "off"

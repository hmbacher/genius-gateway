"""A radio that is switched off (POST /rest/cc1101/radio): frames in the air do not reach the gateway, it
sends nothing itself, and it cannot be switched off while a smoke detector is alarming.

The refusals of the transmissions are radio tests although nothing must go out: if the gateway did
transmit, the frame - a line test on a made-up line, a Signal Probe - would be in the air.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from conftest import wait_for

DEVICE = 900221
RADIO, STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"
ACTIONS, PROBE = "/rest/alarm-lines/do", "/rest/config-check-probe"
ON = {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}


@pytest.fixture(scope="module")
def detector(dev_gg, made_up, register_lines):
    made_up(testdata.detector(DEVICE, "Regression Radio Off"))
    register_lines(dev_gg.lines() + [testdata.alarm_line("Regression radio off")])
    time.sleep(2)
    yield DEVICE
    dev_gg.post(RADIO, {"on": True})
    dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": 0})


@pytest.fixture(autouse=True)
def radio_on_afterwards(dev_gg):
    yield
    dev_gg.post(RADIO, {"on": True})
    assert dev_gg.get(STATUS) == ON


def alarming(dev_gg):
    return dev_gg.device(DEVICE)["isAlarming"]


def test_alarm_is_not_heard_while_the_radio_is_off(dev_gg, detector, simulator):
    with EventStream(dev_gg, "alarm", "device-runtime") as events:
        time.sleep(1)
        dev_gg.post(RADIO, {"on": False, "seconds": 120})
        sent = simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start, radio off", settle=6)
        assert not alarming(dev_gg), "the alarm did not come in"
        assert events.since(sent, "alarm") == [], "no alarm event"
        assert events.since(sent, "device-runtime") == [], "the module was not heard at all"
        assert dev_gg.get(STATUS)["mode"] == "off", "frames in the air do not wake the radio"


def test_the_same_alarm_is_heard_when_the_radio_is_on_again(dev_gg, detector, simulator):
    assert dev_gg.get(STATUS) == ON
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Alarm start, radio on again")
    assert wait_for(lambda: alarming(dev_gg), timeout=10), "the gateway listens again"


def test_radio_is_not_switched_off_during_an_alarm(dev_gg, detector):
    assert alarming(dev_gg), "the detector alarms (the test before)"
    r = dev_gg.request("POST", RADIO, json={"on": False, "seconds": 60})
    assert r.status_code == 409
    assert r.json() == {"success": False, "reason": "A smoke detector is alarming."}
    assert dev_gg.get(STATUS) == ON


def test_end_of_the_alarm_is_heard_and_then_it_can_be_switched_off(dev_gg, detector, simulator):
    time.sleep(3)
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Alarm stop, radio on")
    assert wait_for(lambda: not alarming(dev_gg), timeout=10)
    assert dev_gg.post(RADIO, {"on": False, "seconds": 60})["mode"] == "off"


def test_time_can_be_renewed_whatever_the_detectors_say(dev_gg, detector):
    """Off, no alarm can come in: more time is not refused."""
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    assert 118 <= dev_gg.post(RADIO, {"on": False, "seconds": 120})["offRemaining"] <= 120


def test_line_action_is_refused_while_off(dev_gg, detector, serial_log):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    t = time.time()
    r = dev_gg.request("POST", ACTIONS, json={"lineId": testdata.TEST_LINE, "action": "line-test-start"})
    assert r.status_code == 409
    assert r.json() == {"success": False, "reason": "Radio is switched off."}
    time.sleep(2)
    assert dev_gg.get(STATUS)["mode"] == "off"
    if serial_log.available:
        assert not [line for line in serial_log.lines_since(t) if "Starting transmission" in line], "nothing was sent"


def test_signal_probe_is_refused_while_off(dev_gg, detector, serial_log):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    t = time.time()
    r = dev_gg.request("POST", PROBE)
    assert r.status_code == 409
    assert r.json() == {"success": False, "reason": "Radio is switched off."}
    time.sleep(2)
    if serial_log.available:
        assert not [line for line in serial_log.lines_since(t) if "Starting transmission" in line], "nothing was sent"


def test_radio_cannot_be_switched_off_while_transmitting(dev_gg, detector):
    """A line test on the made-up line is being sent: off is refused until it is through."""
    assert dev_gg.get(STATUS) == ON
    dev_gg.post(ACTIONS, {"lineId": testdata.TEST_LINE, "action": "line-test-start"})
    assert wait_for(lambda: dev_gg.get(STATUS)["mode"] == "tx", timeout=3, interval=0.05), "it transmits"
    r = dev_gg.request("POST", RADIO, json={"on": False, "seconds": 60})
    assert r.status_code == 409 and r.json()["reason"] == "Radio busy transmitting."
    assert wait_for(lambda: dev_gg.get(STATUS) == ON, timeout=15), "back to listening after the transmission"
    time.sleep(1)
    dev_gg.post(ACTIONS, {"lineId": testdata.TEST_LINE, "action": "line-test-stop"})
    assert wait_for(lambda: dev_gg.get(STATUS)["mode"] == "tx", timeout=3, interval=0.05)
    assert wait_for(lambda: dev_gg.get(STATUS) == ON, timeout=15)

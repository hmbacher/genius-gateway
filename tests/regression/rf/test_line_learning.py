"""What the gateway learns from radio packets: the alarm line of a detector with an old radio module, the
rotary position (line setting) of an FM Pro X, the line setting of a line without detectors.

Status changes only (battery low set and cleared) - no alarm, no commissioning.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.testdata import LINE_AUTOMATIC, LINE_FROM_PACKET, line_code
from conftest import wait_for

LINE_A, LINE_B = testdata.TEST_LINE, testdata.TEST_LINE + 1
OLD = 900201                      # detector with an old FM Basis module, alarm line not known
FORWARDER = sim.module_of(900202)  # a made-up module that forwards a frame of the old one
UNREGISTERED = 900203             # a detector the gateway does not know
PRO_X = 900204                    # FM Pro X, rotary position not known
LINE_NO_DETECTORS, LINE_OF_PRO_X = testdata.TEST_LINE + 0x1B, testdata.TEST_LINE + 0x1C


def battery(simulator, device_id, line, code=0, sender=None, what=""):
    """Battery low and OK again - a status change the gateway applies anyway."""
    simulator.send(sim.status_change(device_id, set_mask=sim.BATTERY_LOW, line=line, code=code, sender=sender),
                   "Battery low %s" % what, settle=4)
    simulator.send(sim.status_change(device_id, cleared_mask=sim.BATTERY_LOW, line=line, code=code, sender=sender),
                   "Battery OK %s" % what, settle=4)


def radio(dev_gg, device_id):
    return dev_gg.device(device_id)["radioModule"]


def line(dev_gg, line_id):
    return next(x for x in dev_gg.lines() if x["id"] == line_id)


# -- the alarm line of an old module -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def old_module(made_up, dev_gg):
    made_up(testdata.detector(OLD, "Regression Old Radio", radio_model=testdata.RM_FM_BASIS, line_id=0))
    return dev_gg.lines()


def test_old_module_takes_the_alarm_line_of_its_packet(dev_gg, simulator, old_module):
    assert not radio(dev_gg, OLD).get("lineId")
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_A), "Battery low, old module, line A")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_A, timeout=15)
    module = radio(dev_gg, OLD)
    assert module["model"] == testdata.RM_FM_BASIS
    assert not module.get("lineManual") and not module.get("lineCharacter"), "the rotary position stays unknown"
    status = {s["flag"]: s for s in dev_gg.device(OLD).get("status", [])}
    assert status[sim.BATTERY_LOW]["active"] is True, "the status change itself is applied"
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_A), "Battery OK, old module", settle=4)


def test_a_forwarded_copy_does_not_move_the_detector(dev_gg, simulator, old_module):
    battery(simulator, OLD, LINE_B, sender=FORWARDER, what="forwarded, line B")
    assert radio(dev_gg, OLD)["lineId"] == LINE_A


def test_a_packet_of_its_own_module_moves_the_detector(dev_gg, simulator, old_module):
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_B), "Battery low, own module, line B")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_B, timeout=15)
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_B), "Battery OK, line B", settle=4)


def test_a_new_module_follows_its_packets_as_well(dev_gg, simulator, old_module):
    """After a new commissioning an FM Basis X module turns up on another line."""
    dev_gg.put_device(testdata.detector(OLD, "Regression Old Radio", radio_model=testdata.RM_FM_BASIS_X, line_id=LINE_B))
    time.sleep(2)
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_A), "Battery low, X module, line A")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_A, timeout=15)
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_A), "Battery OK, X module", settle=4)


def test_status_changes_add_no_alarm_line(dev_gg, old_module):
    assert dev_gg.lines() == old_module


# -- the line setting -----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def lines(made_up, dev_gg):
    made_up(testdata.detector(PRO_X, "Regression Pro X Learns", line_id=LINE_OF_PRO_X))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression: no detectors", LINE_NO_DETECTORS),
                                       testdata.alarm_line("Regression: Pro X learns", LINE_OF_PRO_X)])
    time.sleep(2)


def test_line_without_detectors_takes_the_line_setting_of_a_packet(dev_gg, simulator, lines):
    assert line(dev_gg, LINE_NO_DETECTORS)["lineCodeSource"] == LINE_AUTOMATIC
    battery(simulator, UNREGISTERED, LINE_NO_DETECTORS, code=line_code("C", 6), what="unregistered detector, C.6")
    learned = wait_for(lambda: (lambda x: x if x.get("lineCodeSource") == LINE_FROM_PACKET else None)(
        line(dev_gg, LINE_NO_DETECTORS)), timeout=10)
    assert learned and learned["lineCode"] == line_code("C", 6)


def test_fm_pro_x_learns_its_rotary_position(dev_gg, simulator, lines):
    assert not radio(dev_gg, PRO_X).get("lineCharacter")
    battery(simulator, PRO_X, LINE_OF_PRO_X, code=line_code("E", 2), what="FM Pro X on E.2")
    module = wait_for(lambda: (lambda m: m if m.get("lineCharacter") else None)(radio(dev_gg, PRO_X)), timeout=10)
    assert module and (module["lineCharacter"], module["lineNumber"]) == ("E", 2)
    assert line(dev_gg, LINE_OF_PRO_X)["lineCodeSource"] == LINE_AUTOMATIC, "its line stays automatic and follows it"

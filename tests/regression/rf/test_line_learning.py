"""What the gateway learns from radio packets: the alarm line and the rotary position of a detector with an old
radio module (also over a position entered by hand), the rotary position (line setting) of an FM Pro X, the line
setting of a line without detectors.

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
OLD_BY_HAND = 900205              # old FM Pro, rotary position entered by hand - wrongly
OLD_CONFIRMED = 900206            # old FM Basis, rotary position entered by hand - as it is set
BASIS_X = 900207                  # FM Basis X: no rotary switches, always A.0
OLD_VIA_COPY = 900208             # old FM Pro, nothing known yet - only a forwarded copy reaches the gateway
A1 = line_code("A", 1)            # the rotary position of the old modules, as in #33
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
    module = radio(dev_gg, OLD)
    assert not module.get("lineId") and not module.get("lineCharacter")
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_A, code=A1),
                   "Battery low, old module, line A, A.1")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_A, timeout=15)
    module = wait_for(lambda: (lambda m: m if m.get("lineCharacter") else None)(radio(dev_gg, OLD)), timeout=10)
    assert module and module["model"] == testdata.RM_FM_BASIS
    assert (module["lineCharacter"], module["lineNumber"]) == ("A", 1), "the rotary position comes with the packet"
    assert not module.get("lineManual")
    status = {s["flag"]: s for s in dev_gg.device(OLD).get("status", [])}
    assert status[sim.BATTERY_LOW]["active"] is True, "the status change itself is applied"
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_A, code=A1), "Battery OK, old module",
                   settle=4)


def test_a_forwarded_copy_does_not_move_the_detector(dev_gg, simulator, old_module):
    battery(simulator, OLD, LINE_B, code=A1, sender=FORWARDER, what="forwarded, line B")
    assert radio(dev_gg, OLD)["lineId"] == LINE_A


def test_a_packet_of_its_own_module_moves_the_detector(dev_gg, simulator, old_module):
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_B, code=A1),
                   "Battery low, own module, line B")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_B, timeout=15)
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_B, code=A1), "Battery OK, line B",
                   settle=4)


def test_a_new_module_follows_its_packets_as_well(dev_gg, simulator, old_module):
    """After a new commissioning an FM Basis X module turns up on another line."""
    dev_gg.put_device(testdata.detector(OLD, "Regression Old Radio", radio_model=testdata.RM_FM_BASIS_X, line_id=LINE_B))
    time.sleep(2)
    simulator.send(sim.status_change(OLD, set_mask=sim.BATTERY_LOW, line=LINE_A), "Battery low, X module, line A")
    assert wait_for(lambda: radio(dev_gg, OLD).get("lineId") == LINE_A, timeout=15)
    simulator.send(sim.status_change(OLD, cleared_mask=sim.BATTERY_LOW, line=LINE_A), "Battery OK, X module", settle=4)


def test_status_changes_list_their_alarm_lines_as_heard(dev_gg, old_module):
    """Every line the gateway hears is listed - none of them is registered by a packet."""
    before = {x["id"] for x in old_module}
    heard = {x["id"]: x for x in dev_gg.lines() if x["id"] not in before}
    assert set(heard) == {LINE_A, LINE_B}
    assert all(x["registered"] is False and x["name"] == "Line %d" % x["id"] for x in heard.values())


# -- a rotary position entered by hand ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def entered_by_hand(made_up):
    made_up(testdata.read_out_detector(OLD_BY_HAND, "Regression Old Entered Wrongly", testdata.RM_FM_PRO, LINE_A,
                                       "A", 0, manual=True))
    made_up(testdata.read_out_detector(OLD_CONFIRMED, "Regression Old Entered Right", testdata.RM_FM_BASIS, LINE_A,
                                       "A", 1, manual=True))


def test_a_packet_replaces_a_rotary_position_entered_by_hand(dev_gg, simulator, entered_by_hand):
    module = radio(dev_gg, OLD_BY_HAND)
    assert module.get("lineManual") and (module["lineCharacter"], module["lineNumber"]) == ("A", 0)
    battery(simulator, OLD_BY_HAND, LINE_A, code=A1, what="old FM Pro on A.1, entered as A.0")
    module = wait_for(lambda: (lambda m: m if not m.get("lineManual") else None)(radio(dev_gg, OLD_BY_HAND)), timeout=10)
    assert module, "the packet replaced the entry by hand"
    assert (module["lineCharacter"], module["lineNumber"]) == ("A", 1)


def test_a_matching_packet_confirms_an_entry_by_hand(dev_gg, simulator, entered_by_hand):
    assert radio(dev_gg, OLD_CONFIRMED).get("lineManual")
    battery(simulator, OLD_CONFIRMED, LINE_A, code=A1, what="old FM Basis on A.1, entered as A.1")
    module = wait_for(lambda: (lambda m: m if not m.get("lineManual") else None)(radio(dev_gg, OLD_CONFIRMED)),
                      timeout=10)
    assert module, "the entry by hand is marked as confirmed by the module"
    assert (module["lineCharacter"], module["lineNumber"]) == ("A", 1)
    assert module["lineId"] == LINE_A


# -- what a packet does not change, and what a copy tells ----------------------------------------------------


@pytest.fixture(scope="module")
def more_modules(made_up):
    made_up(testdata.detector(BASIS_X, "Regression Basis X Stays A.0", radio_model=testdata.RM_FM_BASIS_X,
                              line_id=LINE_A))
    made_up(testdata.detector(OLD_VIA_COPY, "Regression Old Via Copy", radio_model=testdata.RM_FM_PRO, line_id=0))


def test_fm_basis_x_keeps_a0(dev_gg, simulator, more_modules):
    """An FM Basis X has no rotary switches: a line code in its packets does not give it a line setting."""
    battery(simulator, BASIS_X, LINE_A, code=A1, what="FM Basis X, packet with A.1")
    time.sleep(2)
    module = radio(dev_gg, BASIS_X)
    assert not module.get("lineCharacter") and not module.get("lineManual"), "stays at its fixed A.0"
    assert module["lineId"] == LINE_A


def test_old_module_learns_from_a_forwarded_copy(dev_gg, simulator, more_modules):
    """The originator's line code is not changed by forwarding, so a copy tells the rotary position; a detector
    without an alarm line takes the line from it as well."""
    battery(simulator, OLD_VIA_COPY, LINE_A, code=line_code("A", 2), sender=FORWARDER,
            what="old FM Pro on A.2, forwarded copy")
    module = wait_for(lambda: (lambda m: m if m.get("lineCharacter") else None)(radio(dev_gg, OLD_VIA_COPY)),
                      timeout=10)
    assert module and (module["lineCharacter"], module["lineNumber"]) == ("A", 2)
    assert module["lineId"] == LINE_A and not module.get("lineManual")


# -- the line setting -----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def lines(made_up, dev_gg, register_lines):
    made_up(testdata.detector(PRO_X, "Regression Pro X Learns", line_id=LINE_OF_PRO_X))
    register_lines(dev_gg.lines() + [testdata.alarm_line("Regression: no detectors", LINE_NO_DETECTORS),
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

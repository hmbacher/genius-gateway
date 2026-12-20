"""Alarm lines the gateway hears in line test and commissioning packets: listed with the line setting of the
packet, as lines that are not registered - up to v1.7.0 the gateway settings add_alarm_line_from_* made them
lines of the gateway. The line of an alarm is covered in test_alarms_and_discovery.py, the adoption in
test_adoption.py.

Frames of made-up modules on made-up lines only (Hans 2026-11-29: everything may be sent in tests); a
commissioning names a made-up new line.
"""
import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.events import EventStream
from conftest import wait_for

MODULE = 900296                       # a made-up module that is not registered
TESTED = 0x7E57A1A4
OLD_LINE, NEW_LINE = 0x7E57A1A6, 0x7E57A1A7
ACQUISITION_PACKET = 1
CODE = testdata.line_code("B", 4)


@pytest.fixture(scope="module", autouse=True)
def tidy(dev_gg, ha_or_none):
    yield
    remove_test_data(dev_gg, ha_or_none)


def line(dev_gg, line_id):
    return next((x for x in dev_gg.lines() if x["id"] == line_id), None)


def assert_heard(found_line, line_id):
    assert found_line is not None, "the line is listed"
    assert found_line["name"] == "Line %d" % line_id
    assert found_line["registered"] is False, "heard, not a line of the gateway"
    assert found_line["acquisition"] == ACQUISITION_PACKET
    assert (found_line["lineCodeSource"], found_line["lineCode"]) == (testdata.LINE_FROM_PACKET, CODE), \
        "the line setting of the packet"


def test_line_test_lists_its_line(dev_gg, simulator):
    assert line(dev_gg, TESTED) is None
    with EventStream(dev_gg, "new-alarm-line") as events:
        sent = simulator.send(sim.line_test(MODULE, TESTED, code=CODE), "Line test start (made-up line)", settle=1)
        assert_heard(wait_for(lambda: line(dev_gg, TESTED), timeout=15), TESTED)
        assert events.wait("new-alarm-line", lambda d: d.get("newAlarmLineId") == TESTED, since=sent, timeout=10)
    simulator.send(sim.line_test(MODULE, TESTED, sim.LINE_TEST_STOP, code=CODE), "Line test stop (made-up line)",
                   settle=2)
    assert len([x for x in dev_gg.lines() if x["id"] == TESTED]) == 1, "the stop lists it no second time"


def test_commissioning_lists_the_new_line(dev_gg, simulator):
    """A commissioning puts the modules on a new line: the gateway lists that one, not the line the frame came
    on - its line field is not the line of the module that sent it."""
    simulator.send(sim.commissioning(MODULE, OLD_LINE, NEW_LINE, code=CODE), "Commissioning (made-up lines)", settle=1)
    assert_heard(wait_for(lambda: line(dev_gg, NEW_LINE), timeout=15), NEW_LINE)
    assert line(dev_gg, OLD_LINE) is None, "the line the commissioning came on is not listed"


def test_heard_lines_get_colours_of_their_own(dev_gg):
    colours = [x["color"] for x in dev_gg.lines() if x["id"] in (TESTED, NEW_LINE)]
    assert len(colours) == 2 and len(set(colours)) == 2, "each line is proposed a colour no other line has"


def test_no_detector_is_registered(dev_gg):
    modules = [(d.get("radioModule") or {}).get("sn") for d in dev_gg.devices()]
    assert sim.module_of(MODULE) not in modules, "line test and commissioning register no detector"

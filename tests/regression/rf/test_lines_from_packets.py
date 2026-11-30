"""Alarm lines the gateway takes over from line test and commissioning packets, as the gateway settings say
(add_alarm_line_from_line_test_packet / _commissioning_packet): added with their line setting while the
option is on, not added while it is off. The line from an alarm is covered in test_alarms_and_discovery.py.

Frames of made-up modules on made-up lines only (Hans 2026-11-29: everything may be sent in tests); a
commissioning names a made-up new line. Settings are put back.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from conftest import wait_for

SETTINGS = "/rest/gateway-settings"
LINE_TEST, COMMISSIONING = "add_alarm_line_from_line_test_packet", "add_alarm_line_from_commissioning_packet"
MODULE = 900296                       # a made-up module that is not registered
TESTED, TESTED_OFF = 0x7E57A1A4, 0x7E57A1A5
OLD_LINE, NEW_LINE, NEW_LINE_OFF = 0x7E57A1A6, 0x7E57A1A7, 0x7E57A1A8
ACQUISITION_PACKET = 1
CODE = testdata.line_code("B", 4)


@pytest.fixture(scope="module")
def settings(dev_gg):
    found = dev_gg.get(SETTINGS)
    yield found
    dev_gg.post(SETTINGS, found)
    dev_gg.set_lines([line for line in dev_gg.lines() if not testdata.is_test_line(line["id"])])


def set_option(dev_gg, found, key, value):
    dev_gg.post(SETTINGS, dict(found, **{key: value}))
    assert dev_gg.get(SETTINGS)[key] is value


def line(dev_gg, line_id):
    return next((x for x in dev_gg.lines() if x["id"] == line_id), None)


def assert_learned(found_line, line_id):
    assert found_line is not None, "the line was added"
    assert found_line["name"] == "%d (automatically added)" % line_id
    assert found_line["acquisition"] == ACQUISITION_PACKET
    assert (found_line["lineCodeSource"], found_line["lineCode"]) == (testdata.LINE_FROM_PACKET, CODE), \
        "the line setting of the packet"


def test_line_test_adds_its_line(dev_gg, simulator, settings):
    set_option(dev_gg, settings, LINE_TEST, True)
    assert line(dev_gg, TESTED) is None
    with EventStream(dev_gg, "new-alarm-line") as events:
        sent = simulator.send(sim.line_test(MODULE, TESTED, code=CODE), "Line test start (made-up line)", settle=1)
        assert_learned(wait_for(lambda: line(dev_gg, TESTED), timeout=15), TESTED)
        assert events.wait("new-alarm-line", lambda d: d.get("newAlarmLineId") == TESTED, since=sent, timeout=10)
    simulator.send(sim.line_test(MODULE, TESTED, sim.LINE_TEST_STOP, code=CODE), "Line test stop (made-up line)",
                   settle=2)
    assert len([x for x in dev_gg.lines() if x["id"] == TESTED]) == 1, "the stop adds it no second time"


def test_line_test_adds_nothing_while_the_option_is_off(dev_gg, simulator, settings):
    set_option(dev_gg, settings, LINE_TEST, False)
    simulator.send(sim.line_test(MODULE, TESTED_OFF, code=CODE), "Line test start (option off)", settle=4)
    simulator.send(sim.line_test(MODULE, TESTED_OFF, sim.LINE_TEST_STOP, code=CODE), "Line test stop (option off)",
                   settle=4)
    assert line(dev_gg, TESTED_OFF) is None


def test_commissioning_adds_the_new_line(dev_gg, simulator, settings):
    """A commissioning puts the modules on a new line: the gateway adds that one, not the line the frame came on."""
    set_option(dev_gg, settings, COMMISSIONING, True)
    simulator.send(sim.commissioning(MODULE, OLD_LINE, NEW_LINE, code=CODE), "Commissioning (made-up lines)", settle=1)
    assert_learned(wait_for(lambda: line(dev_gg, NEW_LINE), timeout=15), NEW_LINE)


def test_commissioning_adds_nothing_while_the_option_is_off(dev_gg, simulator, settings):
    set_option(dev_gg, settings, COMMISSIONING, False)
    simulator.send(sim.commissioning(MODULE, OLD_LINE, NEW_LINE_OFF, code=CODE), "Commissioning (option off)", settle=5)
    assert line(dev_gg, NEW_LINE_OFF) is None


def test_only_the_new_line_and_no_detector(dev_gg, settings):
    time.sleep(1)
    assert line(dev_gg, OLD_LINE) is None, "the line the commissioning came on is not added"
    modules = [(d.get("radioModule") or {}).get("sn") for d in dev_gg.devices()]
    assert sim.module_of(MODULE) not in modules, "line test and commissioning register no detector"

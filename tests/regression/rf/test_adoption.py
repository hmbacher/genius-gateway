"""Adoption of alarm lines (v1.8.0): a line becomes a registered one of the gateway only after the start of
a line test or network test was heard that one of its smoke detectors sent - within the time the gateway waits
after `POST /rest/alarm-lines/adopt`. Every line the gateway hears is listed, as a line that was heard: no
actions, nothing in Home Assistant.

The simulator sends as made-up radio modules on made-up lines. Dev-GG transmits one line test stop per adoption,
on the made-up line: it ends the test that proved the adoption.
"""
import time

import pytest

from bench import adoption, haid, testdata
from bench import simulator as sim
from bench.cleanup import remove_test_data
from bench.events import EventStream
from conftest import wait_for

MODULE = 900297                      # a made-up radio module that is not registered
HEARD = testdata.TEST_LINE + 0x0B    # only ever heard
BY_LINE_TEST = testdata.TEST_LINE + 0x0F
BY_NETWORK_TEST = testdata.TEST_LINE + 0x11
WAITING, OTHER = testdata.TEST_LINE + 0x12, testdata.TEST_LINE + 0x13
CODE = testdata.line_code("C", 2)
ACQUISITION_PACKET, ACQUISITION_BY_HAND = 1, 2
EVENT = "alarm-line-adoption"
ACTION = "/rest/alarm-lines/do"
DISCOVERY_LINES = "/rest/radio-survey/discovery/lines"


def topics(dev_gg, line_id):
    """Everything the gateway publishes for an alarm line: its discovery and its states."""
    return ("homeassistant/+/%s/#" % haid.line(line_id),
            "homeassistant/genius-gateway-%s/genius-alarmline-%d/#" % (dev_gg.mac_id, line_id))


def line(dev_gg, line_id):
    return adoption.line_of(dev_gg, line_id)


@pytest.fixture(scope="module", autouse=True)
def tidy(dev_gg, ha_or_none):
    yield
    dev_gg.request("POST", adoption.CANCEL)
    adoption.wait_idle(dev_gg)
    remove_test_data(dev_gg, ha_or_none)


@pytest.fixture
def events(dev_gg):
    with EventStream(dev_gg, EVENT, "new-alarm-line", "alarm-line-action-started") as stream:
        yield stream


def manual(dev_gg, name, line_id):
    """A line as the dialog adds it."""
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line(name, line_id)])
    found = line(dev_gg, line_id)
    assert found is not None and found["registered"] is False, "a line that was added is not registered"
    return found


# -- lines that are only heard -------------------------------------------------------------------------


def test_a_heard_line_is_listed_as_not_registered(dev_gg, simulator, broker, events):
    assert line(dev_gg, HEARD) is None
    with broker.watch(*topics(dev_gg, HEARD)) as watch:
        sent = simulator.send(sim.status_change(MODULE, set_mask=sim.BATTERY_LOW, line=HEARD, code=CODE),
                              "Status change (made-up line, only heard)", settle=1)
        found = wait_for(lambda: line(dev_gg, HEARD), timeout=15)
        assert found is not None, "the line is listed"
        assert found["registered"] is False
        assert found["name"] == "Line %d" % HEARD
        assert found["acquisition"] == ACQUISITION_PACKET
        assert (found["lineCodeSource"], found["lineCode"]) == (testdata.LINE_FROM_PACKET, CODE), \
            "the line setting of the packet"
        assert found["color"].startswith("#") and len(found["color"]) == 7, "a colour was proposed"
        assert events.wait("new-alarm-line", lambda d: d.get("newAlarmLineId") == HEARD, since=sent, timeout=10)
        time.sleep(8)
        assert watch.since(sent) == [], "nothing is published for a line that is only heard"


def test_a_heard_line_takes_no_action(dev_gg):
    assert line(dev_gg, HEARD) is not None, "listed by the test before"
    r = dev_gg.request("POST", ACTION, json={"lineId": HEARD, "action": "line-test-stop"})
    assert r.status_code == 404
    assert r.json().get("reason", r.text) and "not registered" in r.text


def test_the_start_of_a_test_registers_nothing_by_itself(dev_gg, simulator):
    """Without an adoption waiting a line test is a packet like any other."""
    simulator.send(sim.line_test(MODULE, HEARD, code=CODE), "Line test start (no adoption waits)", settle=3)
    simulator.send(sim.line_test(MODULE, HEARD, sim.LINE_TEST_STOP, code=CODE), "Line test stop (no adoption waits)",
                   settle=2)
    assert line(dev_gg, HEARD)["registered"] is False
    assert adoption.state(dev_gg)["active"] is False


def test_the_discovery_does_not_test_a_heard_line(dev_gg):
    r = dev_gg.request("POST", DISCOVERY_LINES, json={"lines": [HEARD]})
    assert r.status_code == 409, r.text


# -- the adoption ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("line_id,mode,name", [
    (BY_LINE_TEST, sim.LINE_TEST_START, "Regression Adopted by line test"),
    (BY_NETWORK_TEST, sim.NETWORK_TEST_START, "Regression Adopted by network test"),
], ids=["line-test", "network-test"])
def test_a_test_started_at_a_detector_adopts_the_line(dev_gg, simulator, broker, events, line_id, mode, name):
    manual(dev_gg, name, line_id)
    with broker.watch(*topics(dev_gg, line_id)) as watch:
        began = time.time()
        started = dev_gg.post(adoption.ADOPT, {"lineId": line_id})
        assert (started["state"], started["lineId"]) == ("waiting", line_id)
        assert 290 <= started["secondsLeft"] <= 300
        assert events.wait(EVENT, lambda d: d == {"lineId": line_id, "state": "waiting", "secondsLeft": 300},
                           since=began, timeout=10)
        time.sleep(3)
        assert watch.since(began) == [], "nothing is published while the adoption waits"

        sent = adoption.prove(simulator, line_id, MODULE, CODE, mode)
        assert events.wait(EVENT, lambda d: d.get("lineId") == line_id and d.get("state") == "adopted", since=sent,
                           timeout=15), "the event stream tells that the line was adopted"
        found = line(dev_gg, line_id)
        assert found["registered"] is True
        assert (found["name"], found["acquisition"]) == (name, ACQUISITION_BY_HAND), "name and source stay"
        assert (found["lineCodeSource"], found["lineCode"]) == (testdata.LINE_FROM_PACKET, CODE), \
            "the line setting of the smoke detector that started the test"
        assert watch.wait_suffix("/linetest-stop/config", since=sent, timeout=20) is not None, \
            "the line is announced to Home Assistant now"

    # The gateway ends the test that proved the adoption
    stop = events.wait("alarm-line-action-started",
                       lambda d: d.get("lineId") == line_id and d.get("action") == "line-test-stop", since=sent,
                       timeout=25)
    assert stop is not None, "the gateway sends the stop of the test"
    assert stop.time - sent >= adoption.STOP_AFTER_S - 1.5, "not before the copies of the start are off the air"
    adoption.wait_idle(dev_gg)
    assert adoption.state(dev_gg) == {"active": False, "state": "idle", "lineId": 0, "secondsLeft": 0}

    r = dev_gg.request("POST", adoption.ADOPT, json={"lineId": line_id})
    assert r.status_code == 409, "a registered line is not adopted again"


def test_an_adopted_line_takes_actions(dev_gg, events):
    assert line(dev_gg, BY_LINE_TEST)["registered"] is True, "adopted by the test before"
    began = time.time()
    r = dev_gg.request("POST", ACTION, json={"lineId": BY_LINE_TEST, "action": "line-test-stop"})
    assert r.status_code == 200, r.text
    assert events.wait("alarm-line-action-started", lambda d: d.get("lineId") == BY_LINE_TEST, since=began, timeout=10)
    time.sleep(4)


def test_a_test_of_another_line_or_a_stop_is_no_proof(dev_gg, simulator, events):
    manual(dev_gg, "Regression Waiting", WAITING)
    began = time.time()
    dev_gg.post(adoption.ADOPT, {"lineId": WAITING})
    simulator.send(sim.line_test(MODULE, OTHER, code=CODE), "Line test start (another made-up line)", settle=3)
    simulator.send(sim.line_test(MODULE, OTHER, sim.LINE_TEST_STOP, code=CODE), "Line test stop (another line)",
                   settle=2)
    simulator.send(sim.line_test(MODULE, WAITING, sim.LINE_TEST_STOP, code=CODE), "Line test stop (waiting line)",
                   settle=3)
    simulator.send(sim.status_change(MODULE, set_mask=sim.BATTERY_LOW, line=WAITING, code=CODE), "Status change (waiting line)",
                   settle=3)
    assert adoption.state(dev_gg)["state"] == "waiting"
    assert line(dev_gg, WAITING)["registered"] is False
    assert line(dev_gg, OTHER)["registered"] is False, "the other line is listed as heard"
    assert events.wait(EVENT, lambda d: d.get("state") == "adopted", since=began, timeout=1) is None


def test_one_adoption_at_a_time(dev_gg):
    """Continues the adoption the test before left waiting."""
    assert adoption.state(dev_gg)["lineId"] == WAITING
    r = dev_gg.request("POST", adoption.ADOPT, json={"lineId": OTHER})
    assert r.status_code == 409 and "Another alarm line" in r.text
    time.sleep(3)
    again = dev_gg.post(adoption.ADOPT, {"lineId": WAITING})
    assert again["secondsLeft"] >= 299, "asked again for the same line, its time starts anew"


def test_ending_the_adoption_leaves_the_line_as_it_is(dev_gg, simulator, events):
    began = time.time()
    assert dev_gg.request("POST", adoption.CANCEL).status_code == 200
    assert events.wait(EVENT, lambda d: d.get("lineId") == WAITING and d.get("state") == "cancelled", since=began,
                       timeout=10)
    assert adoption.state(dev_gg)["active"] is False
    # A test that comes too late proves nothing
    simulator.send(sim.line_test(MODULE, WAITING, code=CODE), "Line test start (adoption ended)", settle=3)
    simulator.send(sim.line_test(MODULE, WAITING, sim.LINE_TEST_STOP, code=CODE), "Line test stop (adoption ended)",
                   settle=2)
    assert line(dev_gg, WAITING)["registered"] is False


# -- what "registered" is bound to ---------------------------------------------------------------------


def test_registered_cannot_be_written(dev_gg):
    """Neither a request nor an imported file makes a line a registered one, or takes that away."""
    lines = dev_gg.lines()
    flipped = [dict(x, registered=not x["registered"]) if testdata.is_test_line(x["id"]) else x for x in lines]
    dev_gg.set_lines(flipped)
    after = {x["id"]: x["registered"] for x in dev_gg.lines()}
    assert after == {x["id"]: x["registered"] for x in lines}


@pytest.mark.slow
def test_adopted_lines_stay_registered_over_a_restart(dev_gg):
    before = {x["id"]: x["registered"] for x in dev_gg.lines() if testdata.is_test_line(x["id"])}
    assert before[BY_LINE_TEST] is True and before[HEARD] is False
    dev_gg.restart()
    after = {x["id"]: x["registered"] for x in dev_gg.lines() if testdata.is_test_line(x["id"])}
    assert after == before


def test_a_removed_line_has_to_be_adopted_again(dev_gg):
    lines = dev_gg.lines()
    removed = next(x for x in lines if x["id"] == BY_NETWORK_TEST)
    assert removed["registered"] is True
    dev_gg.set_lines([x for x in lines if x["id"] != BY_NETWORK_TEST])
    dev_gg.set_lines(dev_gg.lines() + [removed])
    assert line(dev_gg, BY_NETWORK_TEST)["registered"] is False

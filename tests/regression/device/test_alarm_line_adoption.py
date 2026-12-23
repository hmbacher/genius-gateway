"""Adoption of an alarm line over REST, as far as it goes without radio: what is refused, who may ask, what a
waiting adoption answers and holds up, and that it ends by itself after five minutes.

Nothing is transmitted and nothing is adopted here: no test of the made-up line is in the air, so the gateway
only waits. The adoption itself - with the test start that proves it - is in rf/test_adoption.py.
"""
import time

import pytest

from bench import adoption, testdata
from bench.events import EventStream

pytestmark = pytest.mark.device

RADIO, RADIO_STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"
DISCOVERY = "/rest/radio-survey/discovery"
EVENT = "alarm-line-adoption"
LISTED, OTHER, NO_LINE = 0x7E57A1B4, 0x7E57A1B5, 0x7E57A1B6
WINDOW_S = 300
REFUSED = (401, 403)


@pytest.fixture(scope="module", autouse=True)
def listed(dev_gg):
    """Two made-up lines as the dialog adds them: listed, not registered."""
    found = dev_gg.lines()
    dev_gg.set_lines(found + [testdata.alarm_line("Regression adoption", LISTED),
                              testdata.alarm_line("Regression adoption other", OTHER)])
    yield
    dev_gg.request("POST", adoption.CANCEL)
    adoption.wait_idle(dev_gg)
    dev_gg.set_lines([line for line in dev_gg.lines() if line["id"] not in (LISTED, OTHER)])


@pytest.fixture(autouse=True)
def nothing_waits_afterwards(dev_gg):
    yield
    dev_gg.request("POST", adoption.CANCEL)
    adoption.wait_idle(dev_gg)


def registered(dev_gg, line_id):
    return adoption.line_of(dev_gg, line_id)["registered"]


# -- what is refused --------------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [{}, {"lineId": "x"}, {"lineId": -1}, {"line": LISTED}, []],
                         ids=["empty", "text", "negative", "other key", "no object"])
def test_request_without_an_alarm_line_is_refused(dev_gg, body):
    r = dev_gg.request("POST", adoption.ADOPT, json=body)
    assert r.status_code == 400
    assert adoption.state(dev_gg)["active"] is False


def test_alarm_line_the_gateway_does_not_list_is_refused(dev_gg):
    assert adoption.line_of(dev_gg, NO_LINE) is None
    r = dev_gg.request("POST", adoption.ADOPT, json={"lineId": NO_LINE})
    assert r.status_code == 404 and "not known" in r.text
    assert adoption.state(dev_gg)["active"] is False


@pytest.mark.parametrize("method,path,body", [
    ("POST", adoption.ADOPT, {"lineId": LISTED}), ("GET", adoption.ADOPT, None), ("POST", adoption.CANCEL, None)],
    ids=["start", "state", "end"])
def test_only_an_administrator_adopts(dev_gg, guest_gg, anonymous_gg, method, path, body):
    for other in (guest_gg, anonymous_gg):
        assert other.request(method, path, json=body).status_code in REFUSED
    assert adoption.state(dev_gg)["active"] is False, "nothing was started"


def test_no_adoption_while_the_radio_is_off(dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    try:
        r = dev_gg.request("POST", adoption.ADOPT, json={"lineId": LISTED})
        assert r.status_code == 409 and "Radio is switched off" in r.text
        assert adoption.state(dev_gg)["active"] is False
    finally:
        dev_gg.post(RADIO, {"on": True})
        end = time.time() + 5
        while dev_gg.get(RADIO_STATUS)["mode"] != "rx" and time.time() < end:
            time.sleep(0.2)
    assert dev_gg.get(RADIO_STATUS)["mode"] == "rx"


# -- an adoption that waits -------------------------------------------------------------------------------


def test_waiting_adoption_tells_its_line_and_its_time(dev_gg):
    with EventStream(dev_gg, EVENT) as events:
        began = time.time()
        started = dev_gg.post(adoption.ADOPT, {"lineId": LISTED})
        assert started == {"success": True, "active": True, "state": "waiting", "lineId": LISTED,
                           "secondsLeft": WINDOW_S}
        assert events.wait(EVENT, lambda d: d == {"lineId": LISTED, "state": "waiting", "secondsLeft": WINDOW_S},
                           since=began, timeout=10)
        time.sleep(3)
        now = adoption.state(dev_gg)
        assert now["active"] is True and now["state"] == "waiting" and now["lineId"] == LISTED
        assert WINDOW_S - 8 <= now["secondsLeft"] <= WINDOW_S - 2, "the time runs"
        assert registered(dev_gg, LISTED) is False, "waiting registers nothing"

        ended = time.time()
        assert dev_gg.post(adoption.CANCEL) == {"success": True}
        assert events.wait(EVENT, lambda d: d.get("lineId") == LISTED and d.get("state") == "cancelled",
                           since=ended, timeout=10)
    assert adoption.state(dev_gg) == {"active": False, "state": "idle", "lineId": 0, "secondsLeft": 0}
    assert registered(dev_gg, LISTED) is False


def test_asked_again_for_the_same_line_the_time_starts_anew(dev_gg):
    dev_gg.post(adoption.ADOPT, {"lineId": LISTED})
    time.sleep(4)
    assert adoption.state(dev_gg)["secondsLeft"] <= WINDOW_S - 3
    assert dev_gg.post(adoption.ADOPT, {"lineId": LISTED})["secondsLeft"] == WINDOW_S
    assert adoption.state(dev_gg)["secondsLeft"] >= WINDOW_S - 2


def test_second_alarm_line_has_to_wait(dev_gg):
    dev_gg.post(adoption.ADOPT, {"lineId": LISTED})
    r = dev_gg.request("POST", adoption.ADOPT, json={"lineId": OTHER})
    assert r.status_code == 409 and "Another alarm line is being adopted" in r.text
    assert adoption.state(dev_gg)["lineId"] == LISTED


def test_no_discovery_while_an_adoption_waits(dev_gg):
    """A discovery sends line tests of its own - the gateway could not tell them from the proof it waits for."""
    before = dev_gg.get("/rest/radio-survey")["discovery"]
    dev_gg.post(adoption.ADOPT, {"lineId": LISTED})
    r = dev_gg.request("POST", DISCOVERY, json={"lines": []})
    assert r.status_code == 409 and "An alarm line is being adopted" in r.text
    assert dev_gg.get("/rest/radio-survey")["discovery"] == before
    assert adoption.state(dev_gg)["state"] == "waiting", "the adoption goes on waiting"


def test_ending_an_adoption_that_does_not_wait_changes_nothing(dev_gg):
    assert adoption.state(dev_gg)["active"] is False
    assert dev_gg.post(adoption.CANCEL) == {"success": True}
    assert adoption.state(dev_gg)["active"] is False
    assert registered(dev_gg, LISTED) is False and registered(dev_gg, OTHER) is False


@pytest.mark.slow
def test_adoption_ends_by_itself_after_five_minutes(dev_gg):
    """Nobody starts a test at a smoke detector of the line: the gateway stops waiting, the line stays listed."""
    with EventStream(dev_gg, EVENT) as events:
        began = time.time()
        dev_gg.post(adoption.ADOPT, {"lineId": LISTED})
        time.sleep(WINDOW_S - 20)
        now = adoption.state(dev_gg)
        assert now["state"] == "waiting" and 5 <= now["secondsLeft"] <= 25
        assert events.wait(EVENT, lambda d: d.get("lineId") == LISTED and d.get("state") == "expired",
                           since=began, timeout=45)
        assert WINDOW_S - 3 <= time.time() - began <= WINDOW_S + 15
    assert adoption.state(dev_gg)["active"] is False
    assert registered(dev_gg, LISTED) is False
    assert dev_gg.post(adoption.ADOPT, {"lineId": LISTED})["state"] == "waiting", "and may be asked for again"

"""The radio can be switched off for a limited time (POST /rest/cc1101/radio): the gateway then neither
receives nor transmits. It comes back by itself - when the time is up and with a restart - so a gateway
cannot stay deaf by mistake.

Nothing is transmitted here. What a switched-off radio does with frames in the air, and that it refuses
to send, is in rf/test_radio_off_radio.py.
"""
import json
import time

import pytest

from bench.events import EventStream

RADIO, STATUS, STATE = "/rest/cc1101/radio", "/rest/cc1101/status", "/rest/cc1101/state"
ON = {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}
MARCSTATE_IDLE, MARCSTATE_RX = 1, 13


def status(dev_gg):
    return dev_gg.get(STATUS)


def marcstate(dev_gg):
    """State register of the radio chip; read again while a packet is passing (the read is refused then)."""
    end = time.time() + 5
    while True:
        state = dev_gg.get(STATE)
        if state["state_success"] or time.time() >= end:
            return state["state"]
        time.sleep(0.2)


def wait_on(dev_gg, timeout=5):
    end = time.time() + timeout
    while status(dev_gg) != ON and time.time() < end:
        time.sleep(0.2)
    return status(dev_gg)


@pytest.fixture(autouse=True)
def radio_on_afterwards(dev_gg):
    assert status(dev_gg) == ON, "the radio listens before the test"
    yield
    dev_gg.post(RADIO, {"on": True})
    assert wait_on(dev_gg) == ON


def test_off_holds_the_radio_in_idle(dev_gg):
    answer = dev_gg.post(RADIO, {"on": False, "seconds": 60})
    assert answer["mode"] == "off" and answer["state"] == "ok" and answer["configured"] is True
    assert 58 <= answer["offRemaining"] <= 60
    now = status(dev_gg)
    assert now["mode"] == "off" and 55 <= now["offRemaining"] <= 60
    assert marcstate(dev_gg) == MARCSTATE_IDLE
    time.sleep(3)
    assert marcstate(dev_gg) == MARCSTATE_IDLE, "nothing brings it back to RX meanwhile"


def test_on_again_listens(dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    assert dev_gg.post(RADIO, {"on": True}) == ON
    assert marcstate(dev_gg) == MARCSTATE_RX


def test_on_while_on_changes_nothing(dev_gg):
    assert dev_gg.post(RADIO, {"on": True}) == ON
    assert marcstate(dev_gg) == MARCSTATE_RX


def test_time_left_out_is_half_an_hour(dev_gg):
    answer = dev_gg.post(RADIO, {"on": False})
    assert 1798 <= answer["offRemaining"] <= 1800


def test_off_again_starts_the_time_anew(dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    time.sleep(2)
    assert 118 <= dev_gg.post(RADIO, {"on": False, "seconds": 120})["offRemaining"] <= 120
    assert 28 <= dev_gg.post(RADIO, {"on": False, "seconds": 30})["offRemaining"] <= 30, "a shorter time too"


def test_radio_comes_back_when_the_time_is_up(dev_gg):
    with EventStream(dev_gg, "cc1101_status") as events:
        time.sleep(1)
        t = time.time()
        dev_gg.post(RADIO, {"on": False, "seconds": 10})
        assert events.wait("cc1101_status", lambda d: d["mode"] == "off", since=t, timeout=5), "off is announced"
        time.sleep(6)
        assert status(dev_gg)["mode"] == "off", "not before the time is up"
        back = events.wait("cc1101_status", lambda d: d["mode"] == "rx", since=t, timeout=10)
        assert back is not None, "the return is announced"
        assert 9 <= back.time - t <= 13
    assert status(dev_gg) == ON
    assert marcstate(dev_gg) == MARCSTATE_RX


def test_events_carry_the_time_that_is_left(dev_gg):
    with EventStream(dev_gg, "cc1101_status") as events:
        first = events.wait("cc1101_status", timeout=5)
        assert first and first.data == ON, "a new subscriber is told the state"
        t = time.time()
        dev_gg.post(RADIO, {"on": False, "seconds": 90})
        off = events.wait("cc1101_status", lambda d: d["mode"] == "off", since=t, timeout=5)
        assert off and 88 <= off.data["offRemaining"] <= 90
    with EventStream(dev_gg, "cc1101_status") as later:
        told = later.wait("cc1101_status", timeout=5)
        assert told and told.data["mode"] == "off" and told.data["offRemaining"] <= 90, \
            "a page opened while the radio is off learns it at once"


@pytest.mark.parametrize("seconds", [0, 9, 14401, -60, 12.5, "60", True, [60]])
def test_time_out_of_range_is_refused(dev_gg, seconds):
    r = dev_gg.request("POST", RADIO, json={"on": False, "seconds": seconds})
    assert r.status_code == 400, r.text
    assert r.json()["success"] is False
    assert status(dev_gg) == ON, "the radio stays on"


@pytest.mark.parametrize("seconds", [10, 14400])
def test_limits_of_the_time_are_accepted(dev_gg, seconds):
    assert seconds - 2 <= dev_gg.post(RADIO, {"on": False, "seconds": seconds})["offRemaining"] <= seconds


@pytest.mark.parametrize("body", [{}, {"seconds": 60}, {"on": "false"}, {"on": 0}, {"on": None}, [], "off"])
def test_without_a_clear_on_or_off_nothing_happens(dev_gg, body):
    r = dev_gg.request("POST", RADIO, data=json.dumps(body), headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert status(dev_gg) == ON


def test_forcing_rx_is_refused_while_off(dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    r = dev_gg.request("POST", "/rest/cc1101/rx")
    assert r.status_code == 409 and r.json()["reason"] == "Radio is switched off."
    assert marcstate(dev_gg) == MARCSTATE_IDLE
    assert status(dev_gg)["mode"] == "off"


def test_only_administrators_switch_the_radio(dev_gg, guest_gg, anonymous_gg):
    for body in ({"on": False, "seconds": 60}, {"on": True}):
        assert guest_gg.request("POST", RADIO, json=body).status_code in (401, 403)
        assert anonymous_gg.request("POST", RADIO, json=body).status_code in (401, 403)
    assert status(dev_gg) == ON
    dev_gg.post(RADIO, {"on": False, "seconds": 60})
    assert guest_gg.request("POST", RADIO, json={"on": True}).status_code in (401, 403)
    assert status(dev_gg)["mode"] == "off", "a guest does not switch it on either"
    assert guest_gg.get(STATUS)["mode"] == "off", "but sees that it is off"


def test_pin_test_leaves_the_radio_off(dev_gg):
    """The wiring test sets the radio up again. It must not start to listen by that."""
    pins = dev_gg.get("/rest/cc1101-pins")
    dev_gg.post(RADIO, {"on": False, "seconds": 120})
    wiring = {key: pins[key] for key in ("csn", "miso", "mosi", "sck", "gdo0", "spi_host")}
    assert dev_gg.post("/rest/cc1101/probe", wiring, timeout=30)["success"] is True
    end = time.time() + 15
    while status(dev_gg)["state"] != "ok" and time.time() < end:
        time.sleep(0.3)
    now = status(dev_gg)
    assert now["state"] == "ok" and now["mode"] == "off"
    assert marcstate(dev_gg) == MARCSTATE_IDLE
    assert dev_gg.post(RADIO, {"on": True}) == ON
    assert marcstate(dev_gg) == MARCSTATE_RX, "and it listens again when switched on"


def test_home_assistant_sensor_follows(dev_gg, broker):
    """The "Radio" sensor of the gateway in Home Assistant: off while switched off, listening again after."""
    state_topic = "/genius-gateway-%s/radio/state" % dev_gg.mac_id
    with broker.watch("homeassistant/#") as watch:
        time.sleep(1)
        t = time.time()
        dev_gg.post(RADIO, {"on": False, "seconds": 60})
        off = watch.wait_suffix(state_topic, since=t, timeout=10)
        if off is None:
            pytest.skip("Home Assistant integration is off on Dev-GG (or not below homeassistant/)")
        assert json.loads(off.payload) == {"radio": "off"}
        t = time.time()
        dev_gg.post(RADIO, {"on": True})
        on = watch.wait_suffix(state_topic, since=t, timeout=10)
        assert on is not None and json.loads(on.payload) == {"radio": "listening"}


def test_home_assistant_sensor_is_an_enum(dev_gg, broker):
    found = broker.retained("homeassistant/sensor/genius-gateway-%s/radio/config" % dev_gg.mac_id, 3)
    if not found:
        pytest.skip("Home Assistant integration is off on Dev-GG (or not below homeassistant/)")
    config = json.loads(next(iter(found.values())))
    assert config["name"] == "Radio"
    assert config["unique_id"] == "genius-gateway-%s_main_radio" % dev_gg.mac_id
    assert config["device_class"] == "enum" and config["options"] == ["listening", "off", "not ready"]
    assert config["entity_category"] == "diagnostic"
    assert config["state_topic"] == "~/radio/state"


def test_restart_ends_it(dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 3600})
    dev_gg.restart()
    assert wait_on(dev_gg, timeout=30) == ON, "nothing is stored: after a restart the gateway listens"
    assert marcstate(dev_gg) == MARCSTATE_RX

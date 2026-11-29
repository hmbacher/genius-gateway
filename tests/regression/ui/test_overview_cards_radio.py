"""The cards of the overview follow the status changes the smoke detectors send over the air - without a
reload: alarm, fault (named on the card), muted fault as a hint, back to OK, and "unknown" for a detector
nothing current confirms.

Radio frames of made-up smoke detectors on the made-up alarm line, sent by the simulator.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.testdata import RM_FM_PRO_X
from bench.webui import CARDS

pytestmark = [pytest.mark.ui, pytest.mark.rf]

READ_OUT, NO_READOUT = 900262, 900263
LOCATIONS = {READ_OUT: "Regression Card Read Out", NO_READOUT: "Regression Card No Readout"}


@pytest.fixture(scope="module")
def overview(webui, admin, dev_gg, simulator, ha_or_none):
    dev_gg.put_device(testdata.read_out_detector(READ_OUT, LOCATIONS[READ_OUT], RM_FM_PRO_X, testdata.TEST_LINE,
                                                 "A", 0))
    time.sleep(1)
    dev_gg.put_device(testdata.detector(NO_READOUT, LOCATIONS[NO_READOUT]))
    time.sleep(2)
    webui.goto(admin, "/", CARDS)
    yield admin
    for device_id in (READ_OUT, NO_READOUT):
        simulator.send(sim.status_change(device_id, cleared_mask=0x3F), "Regression cards: all clear", settle=2)
    webui.close()
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


def card(page, device_id):
    """(condition, status text, number of hint icons) of the card of a detector."""
    status = page.locator(CARDS, has_text=LOCATIONS[device_id]).locator("[data-condition]")
    return (status.get_attribute("data-condition"), " ".join(status.inner_text().split()),
            status.locator("[data-hints]").count())


def wait_card(page, device_id, condition, timeout=15):
    end = time.time() + timeout
    while True:
        seen = card(page, device_id)
        if seen[0] == condition or time.time() >= end:
            return seen
        time.sleep(0.3)


def send(simulator, device_id, set_mask=0, cleared_mask=0):
    simulator.send(sim.status_change(device_id, set_mask=set_mask, cleared_mask=cleared_mask),
                   "Regression cards", settle=1)


def test_current_readout_shows_ok(overview):
    condition, text, _ = card(overview, READ_OUT)
    assert condition == "ok"
    assert text.startswith("OK · readout ")


def test_detector_without_readout_is_unknown(overview):
    assert card(overview, NO_READOUT)[:2] == ("unknown", "No readout")


def test_battery_low_turns_the_card_into_a_fault(overview, simulator):
    send(simulator, READ_OUT, set_mask=sim.BATTERY_LOW)
    condition, text, _ = wait_card(overview, READ_OUT, "fault")
    assert condition == "fault"
    assert text.startswith("Battery low · since ")


def test_two_faults_are_named(overview, simulator):
    send(simulator, READ_OUT, set_mask=sim.DEVICE_FAULT)
    end = time.time() + 15
    while card(overview, READ_OUT)[1] != "Battery low, Device fault" and time.time() < end:
        time.sleep(0.3)
    assert card(overview, READ_OUT)[:2] == ("fault", "Battery low, Device fault")


def test_muted_fault_is_a_hint(overview, simulator):
    """A detector mutes a dismount or radio link fault - the mute comes with that fault."""
    send(simulator, READ_OUT, set_mask=sim.DISMOUNTED | sim.MUTED)
    end = time.time() + 15
    while card(overview, READ_OUT)[2] == 0 and time.time() < end:
        time.sleep(0.3)
    condition, text, hints = card(overview, READ_OUT)
    assert condition == "fault" and text == "Battery low, Device fault, Dismounted" and hints == 1
    title = overview.locator(CARDS, has_text=LOCATIONS[READ_OUT]).locator("[data-hints]").get_attribute("title")
    assert "Fault muted on detector" in title


def test_cleared_faults_bring_back_ok(overview, simulator):
    send(simulator, READ_OUT, cleared_mask=sim.BATTERY_LOW | sim.DEVICE_FAULT | sim.DISMOUNTED | sim.MUTED)
    condition, text, hints = wait_card(overview, READ_OUT, "ok")
    assert condition == "ok" and text.startswith("OK · readout ") and hints == 0


def test_alarm_turns_the_card_red_and_ends(overview, simulator):
    send(simulator, READ_OUT, set_mask=sim.ALARM)
    condition, text, _ = wait_card(overview, READ_OUT, "alarm")
    assert condition == "alarm"
    assert text.startswith("Smoke detected · since ")
    send(simulator, READ_OUT, cleared_mask=sim.ALARM)
    assert wait_card(overview, READ_OUT, "ok")[0] == "ok"


def test_dismounted_detector_without_readout_is_a_fault(overview, simulator):
    send(simulator, NO_READOUT, set_mask=sim.DISMOUNTED)
    condition, text, _ = wait_card(overview, NO_READOUT, "fault")
    assert condition == "fault" and text.startswith("Dismounted")
    send(simulator, NO_READOUT, cleared_mask=sim.DISMOUNTED)
    assert wait_card(overview, NO_READOUT, "unknown")[:2] == ("unknown", "No readout"), \
        "a cleared fault confirms nothing else"


def test_no_page_errors(webui):
    assert webui.errors == []

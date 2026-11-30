"""A smoke detector the gateway does not know raises an alarm: its card appears on the overview without a
reload, marked as registered from a radio packet, and shows the alarm (setting "Process alerts from unknown
smoke detectors" on; up to v1.6.1 this alarm crashed the gateway).

A made-up smoke detector that is not registered, on the made-up alarm line, sent by the simulator - and a
registered made-up one to compare with. Both are deleted afterwards, with the Home Assistant areas their
locations created.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import CARDS

pytestmark = [pytest.mark.ui, pytest.mark.rf]

FOREIGN, OWN = 900266, 900268
PLACEHOLDER, OWN_LOCATION = "Unknown location", "Regression Foreign Own"
SETTINGS = "/rest/gateway-settings"


def by_serial(dev_gg, serial):
    return next((d for d in dev_gg.devices() if d["smokeDetector"]["sn"] == serial), None)


@pytest.fixture(scope="module")
def overview(webui, admin, dev_gg, simulator, ha_or_none):
    found = dev_gg.get(SETTINGS)
    dev_gg.post(SETTINGS, dict(found, alert_on_unknown_detectors=True))
    assert by_serial(dev_gg, sim.detector_of(FOREIGN)) is None
    dev_gg.put_device(testdata.detector(OWN, OWN_LOCATION))  # a card to compare with, also on an empty Dev-GG
    time.sleep(2)
    webui.goto(admin, "/", CARDS)
    yield admin
    simulator.send(sim.status_change(FOREIGN, cleared_mask=sim.ALARM), "Regression foreign: alarm stop", settle=2)
    webui.close()
    dev_gg.post(SETTINGS, found)
    registered = by_serial(dev_gg, sim.detector_of(FOREIGN))
    if registered:
        dev_gg.delete_device(registered["id"])
    remove_test_data(dev_gg, ha_or_none, [PLACEHOLDER, OWN_LOCATION])


def card(page):
    return page.locator(CARDS, has_text=str(sim.detector_of(FOREIGN)))


def test_foreign_detector_appears_with_its_alarm(overview, simulator):
    simulator.send(sim.status_change(FOREIGN, set_mask=sim.ALARM), "Regression foreign: alarm", settle=1)
    card(overview).wait_for(timeout=20000)
    status = card(overview).locator("[data-condition]")
    end = time.time() + 10
    while status.get_attribute("data-condition") != "alarm" and time.time() < end:
        time.sleep(0.3)
    assert status.get_attribute("data-condition") == "alarm"
    assert PLACEHOLDER in card(overview).inner_text()


def test_foreign_detector_is_marked(overview):
    """The external-link icon in the top right corner: registered from a received packet."""
    assert card(overview).locator("div.absolute.top-4.right-4 svg").count() == 1


def test_registered_detectors_are_not_marked(overview):
    own = overview.locator(CARDS, has_text=OWN_LOCATION)
    assert own.count() == 1
    assert own.locator("div.absolute.top-4.right-4 svg").count() == 0


def test_end_of_the_alarm_is_shown(overview, simulator):
    simulator.send(sim.status_change(FOREIGN, cleared_mask=sim.ALARM), "Regression foreign: alarm stop", settle=1)
    status = card(overview).locator("[data-condition]")
    end = time.time() + 15
    while status.get_attribute("data-condition") == "alarm" and time.time() < end:
        time.sleep(0.3)
    assert status.get_attribute("data-condition") == "unknown", "no readout: nothing confirms the detector is OK"


def test_no_page_errors(webui):
    assert webui.errors == []

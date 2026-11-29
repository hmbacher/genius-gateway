"""The alarm blocking time in the web interface: the End alarms dialog says which detectors are ignored, the
countdown names how many are blocked, and only an administrator can end the blocking time from it.

A made-up smoke detector on the made-up alarm line raises an alarm (simulator); it is ended with a blocking
time and the blocking is ended again over REST.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import CARDS, DIALOG

pytestmark = [pytest.mark.ui, pytest.mark.rf]

DEVICE = 900267
LOCATION = "Regression Blocking"
TIMER = "button[aria-label^='Alarms of']"


@pytest.fixture(scope="module")
def alarming(webui, admin, dev_gg, simulator, test_detectors_module):
    test_detectors_module(DEVICE, LOCATION)
    time.sleep(2)
    simulator.send(sim.status_change(DEVICE, set_mask=sim.ALARM), "Regression blocking: alarm", settle=3)
    webui.goto(admin, "/", CARDS)
    yield admin
    dev_gg.post("/rest/end-alarmblocking", {})
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.ALARM), "Regression blocking: alarm stop", settle=3)
    if dev_gg.device(DEVICE) and dev_gg.device(DEVICE)["isAlarming"]:
        dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": 0})
    webui.close()


@pytest.fixture(scope="module")
def test_detectors_module(dev_gg, ha_or_none):
    added = []

    def add(device_id, location):
        dev_gg.put_device(testdata.detector(device_id, location))
        added.append(location)

    yield add
    remove_test_data(dev_gg, ha_or_none, added)


def test_dialog_explains_the_blocking(alarming):
    alarming.get_by_role("button", name="End all active alarms").click()
    dialog = alarming.locator(DIALOG)
    assert "smoke detectors alarming now" in dialog.locator("label").first.inner_text()
    assert dialog.locator("[data-testid=blocking-hint]").count() == 0, "no hint without a blocking time"
    dialog.locator("select").select_option(str(5 * 60))
    hint = " ".join(dialog.locator("[data-testid=blocking-hint]").inner_text().split())
    assert "Any other smoke detector alarms as usual" in hint
    assert "still alarming when the time is up raises its alarm" in hint
    box = dialog.locator("[data-testid=blocking-hint]").bounding_box()
    assert box and box["width"] <= 32 * 16 + 1, "the hint wraps inside the dialog (28rem)"
    dialog.get_by_role("button", name="End alarms").click()


def test_countdown_names_the_blocked_detectors(alarming):
    timer = alarming.locator(TIMER)
    timer.wait_for(timeout=10000)
    assert timer.get_attribute("aria-label") == "Alarms of 1 smoke detector blocked. End alarm blocking now."
    assert not timer.is_disabled()


def test_non_admin_user_sees_the_countdown_but_cannot_end_it(webui, guest, alarming):
    timer = guest.locator(TIMER)
    timer.wait_for(timeout=10000)
    assert timer.get_attribute("aria-label") == "Alarms of 1 smoke detector blocked."
    assert timer.is_disabled()


def test_countdown_disappears_when_the_blocking_ends(alarming, dev_gg):
    dev_gg.post("/rest/end-alarmblocking", {})
    alarming.locator(TIMER).wait_for(state="detached", timeout=5000)


def test_no_page_errors(webui):
    assert webui.errors == []

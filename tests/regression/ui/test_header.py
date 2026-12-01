"""The indicators in the header: smoke detector health, radio, WiFi and firmware update - what they show and
where they lead. Made-up detectors only; nothing is transmitted.
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data

pytestmark = pytest.mark.ui

OK, UNREAD, FAULTY = 900286, 900287, 900288
LOCATIONS = {OK: "Regression Header OK", UNREAD: "Regression Header Unread", FAULTY: "Regression Header Fault"}
HEART = "a[aria-label='Go to overview'], a[aria-label='Go to smoke detector configuration']"
RADIO = "a[aria-label='Radio status and configuration']"


def tip(page, selector):
    """The tooltip of an indicator (data-tip of the element around it)."""
    return page.locator(selector).first.evaluate("e => (e.closest('[data-tip]') || {dataset: {}}).dataset.tip")


def reload(webui, page):
    webui.goto(page, "/", HEART, settle=2500)


@pytest.fixture(scope="module")
def detectors(webui, dev_gg, ha_or_none):
    added = []

    def add(device_id, faulty=False, read_out=True):
        if read_out:
            device = testdata.read_out_detector(device_id, LOCATIONS[device_id], testdata.RM_FM_PRO_X,
                                                testdata.TEST_LINE, "A", 1)
            device["readoutTime"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
            device["smokeDetector"]["batteryLowFault"] = faulty
        else:
            device = testdata.detector(device_id, LOCATIONS[device_id])
        dev_gg.put_device(device)
        added.append(device_id)
        time.sleep(1)

    yield add
    webui.close()
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


def test_heart_without_detectors_leads_to_the_list(webui, admin, dev_gg):
    if dev_gg.devices():
        pytest.skip("Dev-GG has smoke detectors")
    reload(webui, admin)
    heart = admin.locator(HEART)
    assert heart.get_attribute("href") == "/gateway/smoke-detectors"
    assert tip(admin, HEART) == "No smoke detectors configured yet."


def test_heart_follows_the_detectors(webui, admin, dev_gg, detectors):
    if any(not testdata.is_made_up(d) for d in dev_gg.devices()):
        pytest.skip("Dev-GG has smoke detectors of its own: the heart counts them too")
    detectors(OK)
    reload(webui, admin)
    assert tip(admin, HEART) == "All smoke detectors in standby."
    assert admin.locator(HEART).get_attribute("href") == "/"

    detectors(UNREAD, read_out=False)
    reload(webui, admin)
    assert tip(admin, HEART) == "The status of 1 smoke detector is unknown."

    detectors(FAULTY, faulty=True)
    reload(webui, admin)
    assert tip(admin, HEART) == "1 smoke detector reports a fault.", "a fault outranks an unknown status"


def test_radio_indicator_shows_the_radio_status(webui, admin, dev_gg):
    status = dev_gg.get("/rest/cc1101/status")
    assert status == {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}
    assert tip(admin, RADIO) == "Radio listening (RX)"
    assert admin.locator(RADIO).get_attribute("href") == "/system/cc1101"


def test_wifi_indicator_names_the_network(admin, dev_gg):
    ssid = dev_gg.get("/rest/wifiStatus")["ssid"]
    # the name comes with the signal strength the gateway sends once a second
    admin.locator("div.navbar .indicator [data-tip='%s']" % ssid).first.wait_for(state="attached", timeout=15000)
    assert admin.locator("div.navbar .indicator [data-tip='%s']" % ssid).count() == 1


def test_update_indicator_tells_the_release_check(webui, admin, dev_gg):
    """Up to date, an update, or why the check failed - whatever the gateway answers (the page asked it when
    it loaded; GitHub's limit can be used up, see bench/github.py). The words for a check that failed are in
    test_release_check_messages.py."""
    release = dev_gg.get("/rest/github-release", timeout=30)
    admin.wait_for_function("() => !document.querySelector('[data-tip=\"Checking for updates...\"]')",
                            timeout=60000)
    if not release["success"]:
        assert admin.locator("[data-update-check-failed='%s']" % release["error_code"]).count() == 1
        return
    if release["update_available"]:
        expected = "Update to version %s" % release["tag_name"]
    else:
        expected = "Firmware up to date - click to check again"
    assert admin.locator("[data-tip='%s']" % expected).count() == 1


def test_guest_sees_no_endless_update_check(webui, guest):
    """The release check runs for administrators only. A non-admin user must not see its spinner
    ("Checking for updates...") for ever."""
    guest.wait_for_timeout(5000)
    assert guest.locator("[data-tip='Checking for updates...']").count() == 0


def test_guest_sees_the_other_indicators(guest):
    assert guest.locator(HEART).count() == 1 and guest.locator(RADIO).count() == 1


def test_no_page_errors(webui):
    assert webui.errors == []

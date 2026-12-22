"""The access point of the gateway, switched in the web interface: provided always instead of only without a
WiFi connection, and put back. The settings hold the access point password, so the suite never reads them
over REST - it changes the mode in the form of the page.
"""
import time

import pytest

pytestmark = [pytest.mark.ui, pytest.mark.slow]

STATUS = "/rest/apStatus"
ACTIVE, INACTIVE, LINGERING = 0, 1, 2   # status of the access point
ALWAYS, WHEN_DISCONNECTED, NEVER = "0", "1", "2"   # values of the mode select


def status(dev_gg):
    return dev_gg.get(STATUS)


def wait(condition, timeout=60):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def form(webui, page):
    webui.goto(page, "/wifi/ap", "#apmode")
    return page.locator("#apmode").locator("xpath=ancestor::form")


def set_mode(webui, page, mode):
    ap_form = form(webui, page)
    if page.locator("#apmode").input_value() != mode:
        page.locator("#apmode").select_option(mode)
        ap_form.get_by_role("button", name="Apply", exact=True).click()
        page.wait_for_timeout(2000)


@pytest.fixture(scope="module")
def found(webui, admin, dev_gg):
    """Mode and state before the tests; the mode is put back after them."""
    form(webui, admin)
    before = {"mode": admin.locator("#apmode").input_value(), "status": status(dev_gg)["status"],
              "local_ip": admin.locator("#localIP").input_value()}
    yield before
    set_mode(webui, admin, before["mode"])
    assert wait(lambda: status(dev_gg)["status"] == before["status"], timeout=90), "the access point is as found"


def test_access_point_is_off_while_wifi_is_connected(dev_gg, found):
    if found["mode"] != WHEN_DISCONNECTED:
        pytest.skip("Dev-GG does not provide its access point 'when WiFi is disconnected'")
    now = status(dev_gg)
    assert now["status"] == INACTIVE and now["station_num"] == 0
    assert dev_gg.get("/rest/wifiStatus")["status"] == 3, "connected to the WiFi"


def test_always_brings_the_access_point_up(webui, admin, dev_gg, found):
    if found["mode"] == ALWAYS:
        pytest.skip("Dev-GG provides its access point always")
    set_mode(webui, admin, ALWAYS)
    assert wait(lambda: status(dev_gg)["status"] == ACTIVE, timeout=60), "the access point is up"
    now = status(dev_gg)
    assert now["ip_address"] == found["local_ip"]
    assert now["station_num"] == 0
    assert len(now["mac_address"]) == 17 and now["mac_address"] != dev_gg.get("/rest/wifiStatus")["mac_address"]
    assert dev_gg.get("/rest/wifiStatus")["status"] == 3, "the WiFi connection stays"
    form(webui, admin)
    assert admin.locator("#apmode").input_value() == ALWAYS, "the mode was stored"


def test_back_to_the_mode_as_found_takes_it_down(webui, admin, dev_gg, found):
    if found["mode"] == ALWAYS:
        pytest.skip("Dev-GG provides its access point always")
    set_mode(webui, admin, found["mode"])
    assert wait(lambda: status(dev_gg)["status"] == found["status"], timeout=90), "the access point is down again"
    assert dev_gg.get("/rest/wifiStatus")["status"] == 3


def test_no_page_errors(webui):
    assert webui.errors == []

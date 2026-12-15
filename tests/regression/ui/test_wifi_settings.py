"""The WiFi settings changed in the web interface, and put back: a made-up network added, moved to the top
of the list with the connection mode "Priority", and removed again. The settings hold the WiFi passwords,
so the suite never reads them over REST - it works on the page. Every change makes the gateway reconnect;
it has to come back to the network it was in.
"""
import time

import pytest
import requests

from bench.gateway import forget_connections

pytestmark = [pytest.mark.ui, pytest.mark.slow]

NETWORK, PASSWORD = "gg-regression-net", "gg-regression-pw-1"   # made up: no such network anywhere
CONNECTED = 3
SIGNAL_STRENGTH, PRIORITY = "1", "2"   # values of the connection mode select
ROW = "div.rounded-box.bg-base-100:has(div.font-bold.truncate)"
MODE = "#apmode"


def wifi(dev_gg):
    try:
        return dev_gg.get("/rest/wifiStatus", timeout=5)
    except requests.RequestException:
        return {}


def open_settings(webui, page):
    webui.goto(page, "/wifi/sta", "text=Settings & Networks")
    page.locator(MODE).wait_for(state="visible", timeout=10000)
    return page.locator(MODE).locator("xpath=ancestor::*[.//span[normalize-space()='Apply Settings']][1]")


def networks(page):
    return [text.strip() for text in page.locator(ROW + " div.font-bold.truncate").all_inner_texts()]


def apply_and_reconnect(page, card, dev_gg, found):
    """Apply the settings and wait until the gateway is back in its network. Returns the seconds it took."""
    card.get_by_role("button", name="Apply Settings").click()
    t = time.time()
    time.sleep(8)  # it announces the reconnect and drops the connection a few seconds later
    end = time.time() + 120
    while time.time() < end:
        now = wifi(dev_gg)
        if now.get("status") == CONNECTED and now.get("ssid") == found["ssid"]:
            time.sleep(3)
            again = wifi(dev_gg)
            if again.get("status") == CONNECTED:
                forget_connections(dev_gg.base)  # the gateway started its WiFi anew
                return time.time() - t
        time.sleep(1)
    pytest.fail("Dev-GG did not come back to its WiFi network within two minutes", pytrace=False)


@pytest.fixture(scope="module")
def found(webui, admin, dev_gg):
    """Network, list and connection mode before the tests. Afterwards the made-up network is gone and the
    mode is as found - whatever a failed test left."""
    status = dev_gg.get("/rest/wifiStatus")
    assert status["status"] == CONNECTED
    open_settings(webui, admin)
    before = {"ssid": status["ssid"], "ip": status["local_ip"], "networks": networks(admin),
              "mode": admin.locator(MODE).input_value()}
    assert before["ssid"] in before["networks"], "the network Dev-GG is in is in its list"
    assert NETWORK not in before["networks"], "the made-up network is left from an earlier run - remove it by hand"
    yield before
    card = open_settings(webui, admin)
    changed = False
    if NETWORK in networks(admin):
        admin.locator(ROW, has_text=NETWORK).locator("button").nth(1).click()
        admin.get_by_role("dialog").get_by_role("button", name="Delete").click()
        admin.wait_for_timeout(500)
        changed = True
    if admin.locator(MODE).input_value() != before["mode"]:
        admin.locator(MODE).select_option(before["mode"])
        changed = True
    if changed:
        apply_and_reconnect(admin, card, dev_gg, before)
    open_settings(webui, admin)
    assert networks(admin) == before["networks"], "the list of networks is as found"
    assert admin.locator(MODE).input_value() == before["mode"]


def test_made_up_network_is_added(webui, admin, dev_gg, found):
    card = open_settings(webui, admin)
    card.locator("div.flex.justify-end.w-full.gap-x-2 button").first.click()
    dialog = admin.get_by_role("dialog")
    dialog.wait_for(state="visible", timeout=5000)
    assert "Add network" in dialog.inner_text()
    dialog.locator("#ssid").fill(NETWORK)
    dialog.locator("#pwd").fill(PASSWORD)
    dialog.locator("button[type=submit]").click()
    admin.wait_for_timeout(500)
    assert networks(admin) == found["networks"] + [NETWORK], "added at the end of the list"
    took = apply_and_reconnect(admin, card, dev_gg, found)
    assert took < 120
    assert wifi(dev_gg)["local_ip"] == found["ip"]
    open_settings(webui, admin)
    assert networks(admin) == found["networks"] + [NETWORK], "the gateway stored it"


def test_priority_skips_a_network_that_is_not_there(webui, admin, dev_gg, found):
    """Connection mode "Priority" with the made-up network first: the gateway takes the next one."""
    card = open_settings(webui, admin)
    assert networks(admin)[-1] == NETWORK, "the made-up network is in the list (the test before)"
    admin.locator(MODE).select_option(PRIORITY)
    handle = admin.locator(ROW, has_text=NETWORK).locator("div").first
    box, target = handle.bounding_box(), admin.locator(ROW).first.bounding_box()
    admin.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin.mouse.down()
    admin.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2 - 10, steps=5)
    admin.mouse.move(box["x"] + box["width"] / 2, target["y"] + 5, steps=25)
    admin.wait_for_timeout(300)
    admin.mouse.up()
    admin.wait_for_timeout(1500)
    assert networks(admin) == [NETWORK] + found["networks"], "dragged to the top"
    apply_and_reconnect(admin, card, dev_gg, found)
    now = wifi(dev_gg)
    assert now["ssid"] == found["ssid"] and now["local_ip"] == found["ip"]
    open_settings(webui, admin)
    assert networks(admin) == [NETWORK] + found["networks"], "the order was stored"
    assert admin.locator(MODE).input_value() == PRIORITY


def test_made_up_network_is_removed(webui, admin, dev_gg, found):
    card = open_settings(webui, admin)
    assert admin.locator("section[role=list][aria-disabled='true']").count() == 0, "the list is not announced as disabled"
    admin.locator(ROW, has_text=NETWORK).locator("button").nth(1).click()  # not forced: a user's click
    dialog = admin.get_by_role("dialog")
    assert "Are you sure you want to delete network '%s'?" % NETWORK in dialog.inner_text()
    dialog.get_by_role("button", name="Delete").click()
    admin.wait_for_timeout(500)
    admin.locator(MODE).select_option(found["mode"])
    assert networks(admin) == found["networks"]
    apply_and_reconnect(admin, card, dev_gg, found)
    open_settings(webui, admin)
    assert networks(admin) == found["networks"], "gone from the gateway"
    assert admin.locator(MODE).input_value() == found["mode"]
    assert wifi(dev_gg)["local_ip"] == found["ip"]


def test_no_page_errors(webui):
    # While the gateway reconnects, requests of the open page fail: those are no errors of the page
    assert [e for e in webui.errors if "fetch" not in e.lower() and "network" not in e.lower()] == []

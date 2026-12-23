"""Removing smoke detectors and alarm lines while Home Assistant cannot be told.

The gateway tells Home Assistant over MQTT that something is gone. With the integration on and MQTT switched
on but the broker not connected it cannot. It makes up for it after the next connect (test_ha_leftovers.py) -
unless nothing of the kind is left on the gateway: then the device stays in Home Assistant. So the pages warn
before the removal - they name what would stay behind and for how long, and the action can be aborted - and
the REST API says "haInformed": false in its answer.

Dev-GG gets a broker address nobody answers at for the time of the tests (on the MQTT page, as the suite
changes MQTT settings: the form is never read over REST, the host of the broker never printed) and its own
address back afterwards. The broker itself is not touched. Made-up smoke detectors and alarm lines; what Dev-GG
leaves of them on the broker - that is the point of the tests - is cleared at the end.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.cleanup import leftovers_of_made_up_devices, remove_test_data
from bench.env import Secret
from bench.webui import CLICK_IN_ROW, DIALOG, ROWS

pytestmark = [pytest.mark.ui, pytest.mark.slow]

LIST, LINES = "/gateway/smoke-detectors", "/gateway/alarm-lines"
ONE, TWO, THREE, FOUR, FIVE = 900271, 900272, 900273, 900274, 900275
LOCATIONS = {ONE: "Regression Cut Off One", TWO: "Regression Cut Off Two", THREE: "Regression Cut Off Three",
             FOUR: "Regression Cut Off Four", FIVE: "Regression Cut Off Five"}
LINE_A, LINE_B, LINE_C = 0x7E57A1B8, 0x7E57A1B9, 0x7E57A1BA
LINE_NAMES = {LINE_A: "Regression Cut Off Line A", LINE_B: "Regression Cut Off Line B",
              LINE_C: "Regression Cut Off Line C"}
FILE_VERSION = 3

UNREACHABLE = "192.0.2.1"  # TEST-NET-1: nobody answers there
HOST = "#mqtt-uri"
EXPAND = ("xpath=//span[normalize-space()='General Settings']/ancestor::*[.//button[contains(@class,"
          "'btn-circle')]][1]//button[contains(@class,'btn-circle')]")
WARNING = "[data-testid='ha-cut-off-warning']"


def connected(dev_gg):
    return dev_gg.get("/rest/mqttStatus")["connected"]


def wait(condition, timeout=60):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def mqtt_form(webui, page):
    webui.goto(page, "/connections/mqtt", "text=General Settings")
    uri = page.locator(HOST)
    if uri.count() == 0:  # the card shows its content only when open
        page.locator(EXPAND).first.click()
    uri.wait_for(state="visible", timeout=10000)
    return uri.locator("xpath=ancestor::form")


def set_host(webui, page, host):
    form = mqtt_form(webui, page)
    page.locator(HOST).fill(host)
    form.get_by_role("button", name="Apply", exact=True).click()
    page.wait_for_timeout(2000)


def clear_leftovers(broker, dev_gg):
    """What Dev-GG left on the broker of made-up devices it no longer has. Returns the topics cleared."""
    left = leftovers_of_made_up_devices(broker.retained("homeassistant/#", 5), dev_gg.mac_id)
    if left:
        broker.clear_leftovers(left, dev_gg.mac_id)
    return left


@pytest.fixture(scope="module")
def made_up(webui, admin, dev_gg, broker, ha_or_none, register_lines):
    """Made-up smoke detectors and alarm lines on a Dev-GG that is connected and announces to Home Assistant."""
    if not connected(dev_gg):
        pytest.skip("Dev-GG is not connected to MQTT")
    if not dev_gg.get("/rest/haSettings")["enabled"]:
        pytest.skip("the Home Assistant integration of Dev-GG is switched off")
    if any(not testdata.is_made_up(d) for d in dev_gg.devices()):
        pytest.skip("Dev-GG has real smoke detectors - the import in these tests would replace them")
    lines = dev_gg.lines()
    if any(line.get("registered") and not testdata.is_test_line(line["id"]) for line in lines):
        pytest.skip("Dev-GG has real registered alarm lines - the tests replace the lines of the gateway")
    for device_id, location in LOCATIONS.items():
        dev_gg.put_device(testdata.detector(device_id, location))
        time.sleep(1)
    register_lines(lines + [testdata.alarm_line(name, line_id) for line_id, name in LINE_NAMES.items()])
    time.sleep(10)  # announced to Home Assistant
    form = mqtt_form(webui, admin)
    state = {"host": Secret(admin.locator(HOST).input_value()), "lines": lines}
    del form
    yield state
    if not connected(dev_gg):  # a test broke off while Dev-GG was cut off
        set_host(webui, admin, state["host"])
    assert wait(lambda: connected(dev_gg), timeout=90), "Dev-GG is connected to its broker again"
    webui.close()
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))
    dev_gg.set_lines(state["lines"])
    time.sleep(5)
    clear_leftovers(broker, dev_gg)


@pytest.fixture(scope="module")
def cut_off(webui, admin, dev_gg, made_up):
    """Dev-GG with MQTT switched on, but without its broker."""
    set_host(webui, admin, UNREACHABLE)
    assert wait(lambda: not connected(dev_gg), timeout=40), "the connection is given up"
    time.sleep(3)
    return made_up


@pytest.fixture(scope="module")
def connected_again(webui, admin, dev_gg, cut_off):
    set_host(webui, admin, cut_off["host"])
    assert wait(lambda: connected(dev_gg), timeout=90), "connected to its broker again"
    time.sleep(12)  # everything Dev-GG still has is published again
    return cut_off


def open_list(webui, page):
    webui.goto(page, LIST, ROWS)


def ask_to_delete(page, location):
    """Click the delete button of a smoke detector: (dialog, its text)."""
    assert page.evaluate(CLICK_IN_ROW, [location, "Delete smoke detector"])
    dialog = page.locator(DIALOG, has_text="Confirm to delete Genius device")
    dialog.wait_for(timeout=10000)
    return dialog, " ".join(dialog.inner_text().split())


def write(tmp_path_factory, content):
    path = tmp_path_factory.mktemp("cut-off") / "file.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return str(path)


# -- connected: nothing to warn about -----------------------------------------------------------------------------


def test_connected_no_warning(webui, admin, dev_gg, made_up):
    open_list(webui, admin)
    dialog, text = ask_to_delete(admin, LOCATIONS[FIVE])
    assert dialog.locator(WARNING).count() == 0 and "Home Assistant" not in text
    dialog.get_by_role("button", name="Abort", exact=True).click()
    answer = dev_gg.request("POST", "/rest/gateway-devices/device/delete", json={"id": FIVE}).json()
    assert answer == {"success": True}, "Home Assistant was told: the answer does not mention it"


# -- cut off: smoke detectors ------------------------------------------------------------------------------------


def test_gateway_is_cut_off(dev_gg, cut_off):
    status = dev_gg.get("/rest/mqttStatus")
    assert status["enabled"] is True and status["connected"] is False


def test_delete_warns_names_the_detector_and_can_be_aborted(webui, admin, dev_gg, cut_off):
    open_list(webui, admin)
    dialog, text = ask_to_delete(admin, LOCATIONS[ONE])
    warning = " ".join(dialog.locator(WARNING).inner_text().split())
    assert warning == ("Home Assistant cannot be told right now - the MQTT connection is down. It keeps the "
                       "smoke detector %s until the gateway is connected again and removes it there. Abort and "
                       "try again once MQTT is connected, or go on." % LOCATIONS[ONE])
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_timeout(1500)
    assert dev_gg.device(ONE) is not None, "aborted: still there"


def test_delete_after_the_warning_goes_through_without_another_word(webui, admin, dev_gg, cut_off):
    open_list(webui, admin)
    dialog, _ = ask_to_delete(admin, LOCATIONS[ONE])
    dialog.get_by_role("button", name="Yes", exact=True).click()
    assert wait(lambda: dev_gg.device(ONE) is None, timeout=15)
    admin.wait_for_timeout(1500)
    assert admin.locator(DIALOG).count() == 0, "the user was warned before: nothing is said again"


def test_rest_answer_says_home_assistant_was_not_informed(dev_gg, cut_off):
    answer = dev_gg.request("POST", "/rest/gateway-devices/device/delete", json={"id": TWO}).json()
    assert answer == {"success": True, "haInformed": False}
    assert dev_gg.device(TWO) is None


def test_delete_all_names_every_detector(webui, admin, dev_gg, cut_off):
    open_list(webui, admin)
    admin.locator("button[aria-label='Delete all smoke detectors']").click(force=True)
    dialog = admin.locator(DIALOG, has_text="Delete all smoke detectors")
    dialog.wait_for(timeout=10000)
    warning = " ".join(dialog.locator(WARNING).inner_text().split())
    assert ("It keeps the smoke detectors %s, %s until you remove them there by hand - with no smoke detector "
            "left, the gateway clears nothing." % (LOCATIONS[THREE], LOCATIONS[FOUR])) in warning
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    admin.wait_for_timeout(1500)
    assert sorted(d["id"] for d in dev_gg.devices()) == [THREE, FOUR]


def test_import_that_drops_a_detector_asks_first(webui, admin, dev_gg, cut_off, tmp_path_factory):
    """An import replaces the list: a detector of the gateway that is not in the file is removed."""
    content = {"version": FILE_VERSION, "devices": [dev_gg.device(THREE)]}
    open_list(webui, admin)
    admin.locator("input#upload").set_input_files(write(tmp_path_factory, content))
    dialog = admin.locator(DIALOG, has_text="Import Removes Smoke Detectors")
    dialog.wait_for(timeout=10000)
    text = " ".join(dialog.inner_text().split())
    assert "The import removes 1 smoke detector of the gateway that is not in the file." in text
    assert ("It keeps the smoke detector %s until the gateway is connected again and removes it there"
            % LOCATIONS[FOUR]) in text
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    admin.wait_for_timeout(1500)
    assert sorted(d["id"] for d in dev_gg.devices()) == [THREE, FOUR], "cancelled: nothing was imported"


def test_rest_import_that_drops_a_detector_says_so(dev_gg, cut_off):
    kept = dev_gg.device(THREE)
    session = dev_gg.post("/rest/gateway-devices/import/begin")["sessionId"]
    dev_gg.post("/rest/gateway-devices/import/chunk", {"sessionId": session, "devices": [kept]}, timeout=20)
    answer = dev_gg.request("POST", "/rest/gateway-devices/import/commit", json={"sessionId": session},
                            timeout=30).json()
    assert answer == {"success": True, "haInformed": False}, "FOUR was dropped, Home Assistant not told"
    assert wait(lambda: [d["id"] for d in dev_gg.devices()] == [THREE], timeout=20)
    time.sleep(6)  # the import writes after it answered


def test_rest_import_that_drops_nothing_does_not_mention_home_assistant(dev_gg, cut_off):
    kept = dev_gg.device(THREE)
    session = dev_gg.post("/rest/gateway-devices/import/begin")["sessionId"]
    dev_gg.post("/rest/gateway-devices/import/chunk", {"sessionId": session, "devices": [kept]}, timeout=20)
    answer = dev_gg.request("POST", "/rest/gateway-devices/import/commit", json={"sessionId": session},
                            timeout=30).json()
    assert answer == {"success": True}
    time.sleep(6)


# -- cut off: alarm lines ------------------------------------------------------------------------------------------


def open_lines(webui, page):
    webui.goto(page, LINES, "button[aria-label='Add alarm line']")


def test_line_delete_warns_and_can_be_aborted(webui, admin, dev_gg, cut_off):
    open_lines(webui, admin)
    assert admin.evaluate(CLICK_IN_ROW, [LINE_A, "Delete alarm line"])
    dialog = admin.locator(DIALOG, has_text="Confirm deletion")
    dialog.wait_for(timeout=10000)
    warning = " ".join(dialog.locator(WARNING).inner_text().split())
    assert ("It keeps the alarm line %s until the gateway is connected again and removes it there"
            % LINE_NAMES[LINE_A]) in warning
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_timeout(1500)
    assert LINE_A in [line["id"] for line in dev_gg.lines()]


def test_lines_from_a_file_name_what_home_assistant_keeps(webui, admin, dev_gg, cut_off, tmp_path_factory):
    content = {"lines": [line for line in dev_gg.lines() if line["id"] != LINE_B]}
    open_lines(webui, admin)
    admin.locator("input#upload").set_input_files(write(tmp_path_factory, content))
    dialog = admin.locator(DIALOG, has_text="Replace alarm lines?")
    dialog.wait_for(timeout=10000)
    text = " ".join(dialog.inner_text().split())
    assert "Removed - not in the file: %s (%d)" % (LINE_NAMES[LINE_B], LINE_B) in text
    assert ("It keeps the alarm line %s until the gateway is connected again and removes it there"
            % LINE_NAMES[LINE_B]) in text
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_timeout(1500)
    assert LINE_B in [line["id"] for line in dev_gg.lines()]


def test_rest_answer_for_lines_says_home_assistant_was_not_informed(dev_gg, cut_off):
    lines = dev_gg.lines()
    answer = dev_gg.post("/rest/alarm-lines", {"lines": [line for line in lines if line["id"] != LINE_C]}, timeout=20)
    assert answer["haInformed"] is False, "LINE_C was removed, Home Assistant not told"
    assert LINE_C not in [line["id"] for line in answer["lines"]], "next to the list, which is the answer"
    again = dev_gg.post("/rest/alarm-lines", {"lines": answer["lines"]}, timeout=20)
    assert "haInformed" not in again, "nothing was removed this time"
    assert "haInformed" not in dev_gg.get("/rest/alarm-lines"), "and it is no part of the list"


# -- connected again: the gateway makes up for the removals - and where it does not, the advice of the warning works --


def test_gateway_clears_after_the_connect_what_was_removed_meanwhile(broker, dev_gg, connected_again):
    """One detector and two lines are left on the gateway: it clears on the broker what it no longer has."""
    def left():
        return leftovers_of_made_up_devices(broker.retained("homeassistant/#", 5), dev_gg.mac_id)
    # state topics (.../genius-<id>/...) and discovery configs (.../genius-<id>-<mac>/...)
    gone = [form % d for d in (ONE, TWO, FOUR) for form in ("/genius-%d/", "/genius-%d-")] + \
           ["/genius-alarmline-%d/" % LINE_C, "/genius-alarmline-%d-" % LINE_C]
    assert wait(lambda: not [t for t in left() if any(g in t for g in gone)], timeout=45), left()
    kept = broker.retained("homeassistant/+/%s/+/config" % haid.detector(THREE), 4)
    assert [t for t, payload in kept.items() if payload], "what the gateway still has stays announced"


@pytest.mark.ha
def test_home_assistant_drops_what_was_removed_meanwhile(ha, connected_again):
    for device_id in (ONE, TWO, FOUR):
        assert wait(lambda: ha.entity_by_unique_id(haid.detector(device_id) + "_smoke") is None, timeout=30), device_id
    assert ha.entity_by_unique_id(haid.detector(THREE) + "_smoke") is not None, "the detector still on the gateway stays"


def test_connected_again_no_warning(webui, admin, dev_gg, connected_again):
    open_list(webui, admin)
    dialog, text = ask_to_delete(admin, LOCATIONS[THREE])
    assert dialog.locator(WARNING).count() == 0 and "Home Assistant" not in text
    dialog.get_by_role("button", name="Abort", exact=True).click()
    assert dev_gg.request("POST", "/rest/gateway-devices/device/delete", json={"id": THREE}).json() == {"success": True}


@pytest.mark.ha
def test_with_no_detector_left_the_device_stays_until_removed_by_hand(webui, admin, ha, broker, dev_gg,
                                                                      connected_again):
    """The case the gateway does not make up for: the last smoke detector is removed while it is cut off. An
    emptied list cannot be told from a lost one, so nothing is cleared after the connect. What the warning
    advises works: the device is removed in Home Assistant - and does not come back, because Home Assistant
    clears the announcement on the broker with it."""
    assert dev_gg.devices() == [], "the test before removed the last smoke detector"
    smoke = haid.detector(FIVE) + "_smoke"
    dev_gg.put_device(testdata.detector(FIVE, LOCATIONS[FIVE]))
    assert wait(lambda: ha.entity_by_unique_id(smoke) is not None, timeout=30), "announced to Home Assistant"

    set_host(webui, admin, UNREACHABLE)
    assert wait(lambda: not connected(dev_gg), timeout=40), "the connection is given up"
    time.sleep(3)
    answer = dev_gg.request("POST", "/rest/gateway-devices/device/delete", json={"id": FIVE}).json()
    assert answer == {"success": True, "haInformed": False}
    set_host(webui, admin, connected_again["host"])
    assert wait(lambda: connected(dev_gg), timeout=90), "connected to its broker again"
    time.sleep(25)  # longer than the gateway takes to publish everything and to look for what is left

    assert ha.entity_by_unique_id(smoke) is not None, "with no smoke detector left the gateway clears nothing"
    device = next(d for d in ha.devices() if ["mqtt", haid.detector(FIVE)] in d.get("identifiers", []))
    for entry in device["config_entries"]:
        ha.call(type="config/device_registry/remove_config_entry", device_id=device["id"], config_entry_id=entry)
    assert wait(lambda: ha.entity_by_unique_id(smoke) is None, timeout=30)
    time.sleep(5)
    assert not [t for t, payload in broker.retained("homeassistant/+/%s/+/config" % haid.detector(FIVE), 4).items() if payload]
    assert not [d for d in ha.devices() if ["mqtt", haid.detector(FIVE)] in d.get("identifiers", [])]


def test_no_page_errors(webui):
    assert webui.errors == []
